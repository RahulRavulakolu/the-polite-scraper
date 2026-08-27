#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field, ValidationError, field_validator

BASE_URL = "https://books.toscrape.com/"
REQUEST_TIMEOUT_SECONDS = 8
REQUEST_DELAY_SECONDS = 0.5
USER_AGENT = "FlyRankInternshipA9/1.0 (+https://github.com/example)"

PROJECT_DIR = Path(__file__).resolve().parents[1]
CACHE_DIR = PROJECT_DIR / "cache"
OUTPUT_DIR = PROJECT_DIR / "output"

HEADERS = {"User-Agent": USER_AGENT}


class BookRecord(BaseModel):
    title: str
    product_url: str
    price_text: str
    availability_text: str
    rating_text: str
    description: str | None
    source_page: str
    fetched_at: str
    price_gbp: float = Field(..., ge=0)

    @field_validator("product_url")
    @classmethod
    def must_be_absolute_url(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("product_url must start with https://")
        return value

    @field_validator("price_gbp")
    @classmethod
    def price_is_reasonable(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("price_gbp must be positive")
        return value


class FetchFailure(RuntimeError):
    pass


def ensure_directories() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def safe_text(node: Any) -> str:
    if node is None:
        return ""
    return node.get_text(" ", strip=True)


def slug_from_url(url: str) -> str:
    cleaned = url.replace(BASE_URL, "")
    cleaned = re.sub(r"https?://", "", cleaned)
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", cleaned).strip("-")
    return cleaned or "index"


def fetch_html(url: str, cache_key: str, *, force_refresh: bool = False) -> tuple[str, str]:
    cache_path = CACHE_DIR / cache_key
    if cache_path.exists() and not force_refresh:
        content = cache_path.read_text(encoding="utf-8")
        print(f"CACHE HIT {url} ({len(content)} bytes)")
        return content, "CACHE_HIT"

    time.sleep(REQUEST_DELAY_SECONDS)
    response = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
    if response.status_code != 200:
        raise FetchFailure(f"{url} returned status {response.status_code}")

    content = response.text
    cache_path.write_text(content, encoding="utf-8")
    print(f"FETCH {url} ({len(content)} bytes)")
    return content, "FETCH"


def parse_rating_text(soup: BeautifulSoup) -> str:
    rating_el = soup.select_one("p.star-rating")
    if rating_el is None:
        return "Unknown"
    classes = rating_el.get("class", [])
    label = next((item for item in classes if item.lower() in {"one", "two", "three", "four", "five"}), None)
    if label is None:
        return "Unknown"
    return label.capitalize()


def discover_catalogue_pages(cache_hits: list[int] | None = None) -> tuple[list[str], int]:
    current_url = urljoin(BASE_URL, "catalogue/page-1.html")
    discovered: list[str] = []
    page_count = 0

    for page_number in range(1, 4):
        page_count += 1
        cache_key = f"catalogue-page-{page_number}.html"
        html, status = fetch_html(current_url, cache_key)
        if cache_hits is not None and status == "CACHE_HIT":
            cache_hits.append(1)
        soup = BeautifulSoup(html, "html.parser")

        product_links = []
        for anchor in soup.select("article.product_pod h3 a"):
            href = anchor.get("href")
            if href:
                product_links.append(urljoin(current_url, href))

        discovered.extend(product_links)

        if page_number == 3:
            break

        next_link = soup.select_one("li.next a")
        if next_link is None:
            break
        current_url = urljoin(current_url, next_link.get("href", ""))

    unique_urls = list(dict.fromkeys(discovered))
    print(f"catalogue_pages={page_count}")
    print(f"discovered={len(discovered)}")
    print(f"unique_urls={len(unique_urls)}")
    return unique_urls, page_count


def extract_raw_record(book_url: str, source_page: str, cache_hits: list[int] | None = None) -> dict[str, Any]:
    cache_key = f"detail-{slug_from_url(book_url)}.html"
    html, status = fetch_html(book_url, cache_key)
    if cache_hits is not None and status == "CACHE_HIT":
        cache_hits.append(1)
    soup = BeautifulSoup(html, "html.parser")
    product = soup.select_one("article.product_page")
    if product is None:
        raise ValueError(f"No product container found for {book_url}")

    title = safe_text(product.select_one("h1"))
    price_text = safe_text(product.select_one("p.price_color"))
    availability_text = safe_text(product.select_one("p.availability"))
    rating_text = parse_rating_text(product)

    description_node = product.select_one("#product_description")
    description = None
    if description_node is not None:
        next_p = description_node.find_next_sibling("p")
        if next_p is not None:
            description = next_p.get_text(" ", strip=True)

    return {
        "title": title,
        "product_url": book_url,
        "price_text": price_text,
        "availability_text": availability_text,
        "rating_text": rating_text,
        "description": description,
        "source_page": source_page,
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def normalize_record(raw_record: dict[str, Any]) -> dict[str, Any]:
    price_match = re.search(r"£?\s*(\d+\.\d+)", raw_record["price_text"])
    if price_match is None:
        raise ValueError(f"Missing price value in {raw_record['product_url']}")
    normalized = dict(raw_record)
    normalized["price_gbp"] = float(price_match.group(1))
    return normalized


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape and validate Books to Scrape records.")
    parser.add_argument("--inject-bad-url", action="store_true", help="Add one fake URL to simulate a broken page.")
    args = parser.parse_args()

    ensure_directories()
    start_time = datetime.now(timezone.utc)
    failed_pages = 0
    page_requests = 0
    cache_hits: list[int] = []

    discovered_urls, _ = discover_catalogue_pages(cache_hits)
    if args.inject_bad_url:
        discovered_urls.append("https://books.toscrape.com/catalogue/this-book-does-not-exist_9999/index.html")

    valid_records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    unique_seen: set[str] = set()

    for index, book_url in enumerate(discovered_urls, start=1):
        source_page_number = min((index - 1) // 20 + 1, 3)
        source_url = urljoin(BASE_URL, f"catalogue/page-{source_page_number}.html")
        try:
            raw_record = extract_raw_record(book_url, source_url, cache_hits)
            page_requests += 1
            normalized = normalize_record(raw_record)
            validated = BookRecord.model_validate(normalized)
            product_url = validated.product_url
            if product_url not in unique_seen:
                unique_seen.add(product_url)
                valid_records.append(validated.model_dump())
        except Exception as exc:  # noqa: BLE001
            failed_pages += 1
            errors.append({"url": book_url, "reason": str(exc)})

    cache_hits_total = len(cache_hits)

    valid_records = sorted(valid_records, key=lambda item: item["product_url"])

    books_path = OUTPUT_DIR / "books.json"
    errors_path = OUTPUT_DIR / "errors.json"
    report_path = OUTPUT_DIR / "run-report.json"
    write_json(books_path, valid_records)
    write_json(errors_path, errors)

    duration_seconds = (datetime.now(timezone.utc) - start_time).total_seconds()
    report = {
        "start_time": start_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duration_seconds": round(duration_seconds, 2),
        "pages_fetched": page_requests,
        "cache_hits": cache_hits_total,
        "valid_records": len(valid_records),
        "invalid_records": len(errors),
        "failed_pages": failed_pages,
    }
    write_json(report_path, report)

    print(f"valid_records={len(valid_records)}")
    print(f"failed_pages={failed_pages}")
    print(f"books.json={len(valid_records)}")
    print(f"run-report.json={json.dumps(report, sort_keys=True)}")


if __name__ == "__main__":
    main()
