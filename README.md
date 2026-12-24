# Python web scraper demo

Reads a paginated product catalogue with Playwright and saves clean CSV and Excel files.

![scraper demo](docs/demo.gif)

The demo target is [books.toscrape.com](https://books.toscrape.com), a public site made for scraping practice.
[Sample output](sample_output/) holds the files from the recorded run.

## What it does
- follows the "next" link until the page limit or the last page
- retries failed page loads with a growing delay
- waits between pages so the site is not hammered
- writes `books.csv` (UTF-8, opens cleanly in Excel) and a formatted `books.xlsx`

## Run it
```bash
pip install -r requirements.txt
playwright install chromium
python scraper.py --pages 3
```

## Test
```bash
pytest
```

## Adapting it to your site
The site-specific part is `read_page`: change the selectors and the fields in `Book`.
I only scrape public pages: no login or captcha bypass, and nothing against a site's terms.
