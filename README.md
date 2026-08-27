# The polite scraper

This project follows the FlyRank Week 5 assignment for a polite, resilient scraper of the Books to Scrape sandbox.

## Target classification

- Target: Books to Scrape (`https://books.toscrape.com/`)
- Why this is appropriate: the site is a public sandbox built for scraping practice.
- Scope: the first three catalogue pages only, which yields 60 unique book URLs.
- Data collected: title, URL, raw price text, availability, star rating text, description, source page, fetch time, and a normalized `price_gbp` number.
- Robots result: `no robots file found` for `https://books.toscrape.com/robots.txt`.
- Rule: I will not reuse this code on another site without checking its rules and terms first.

## Install

```bash
cd scraper
python -m venv .venv
. .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install requests beautifulsoup4 pydantic
```

## Run

```bash
python src/main.py
```

To test resilience, append a deliberately broken URL to the run and keep the rest of the list intact:

```bash
python src/main.py --inject-bad-url
```

## Record schema

```json
{
  "title": "A Light in the Attic",
  "product_url": "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
  "price_text": "£51.77",
  "availability_text": "In stock (22 available)",
  "rating_text": "Three",
  "description": "A collection of poems...",
  "source_page": "https://books.toscrape.com/catalogue/page-1.html",
  "fetched_at": "2026-08-06T10:00:00Z",
  "price_gbp": 51.77
}
```

## Politeness rules

- Honest user-agent: `FlyRankInternshipA9/1.0 (+https://github.com/example)`
- Timeout: 8 seconds on every request
- Delay: at least 500 ms between real HTTP calls
- Cache: saved HTML files are reused during development so the site is hit once per page
- Status check: only HTTP 200 is treated as a successful fetch
- Idempotency: re-running the scraper produces the same 60 records without duplication

## Honest limitation

This scraper is intentionally scoped to the Books to Scrape sandbox and the first three catalogue pages. It does not crawl the wider site or process any login-protected or paywalled content.

## Ethics note

Use an official API when one exists. Never bypass logins, paywalls, or blocks. Collect only the fields needed for the job and respect the target site’s terms and robots guidance.

## Why no browser was needed

The data is already in the HTML that the server sends, so loading the page in a browser would only add rendering, memory, and time cost without changing the fact that the product data is present in the raw markup.

## Sample run report

```json
{
  "start_time": "2026-08-27T07:39:55Z",
  "duration_seconds": 7.65,
  "pages_fetched": 60,
  "cache_hits": 63,
  "valid_records": 60,
  "invalid_records": 1,
  "failed_pages": 1
}
```

## Outputs

Running the scraper creates:

- `output/books.json` — validated, deduplicated records
- `output/errors.json` — any invalid or failed records with reasons
- `output/run-report.json` — a short summary of the run
- `cache/*.html` — local HTML artifacts reused during development
