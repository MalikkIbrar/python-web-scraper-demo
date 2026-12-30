"""Scrape a paginated catalogue into CSV and Excel.

Demo target: https://books.toscrape.com, a public site made for scraping practice.
"""
import argparse
import csv
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from urllib.parse import urljoin

from openpyxl import Workbook
from openpyxl.styles import Font
from playwright.sync_api import Error, sync_playwright

START_URL = "https://books.toscrape.com/"
RATINGS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}


@dataclass(frozen=True)
class Book:
    title: str
    price_gbp: float
    rating: int
    in_stock: bool
    url: str


def parse_price(text: str) -> float:
    return float("".join(c for c in text if c.isdigit() or c == "."))


def csv_safe(value):
    """Stop spreadsheet apps from running scraped text as a formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def read_page(page) -> list[Book]:
    books = []
    for card in page.locator("article.product_pod").all():
        link = card.locator("h3 a")
        rating_class = card.locator("p.star-rating").get_attribute("class") or ""
        books.append(Book(
            title=link.get_attribute("title"),
            price_gbp=parse_price(card.locator(".price_color").inner_text()),
            rating=RATINGS.get(rating_class.split()[-1], 0),
            in_stock="In stock" in card.locator(".availability").inner_text(),
            url=urljoin(page.url, link.get_attribute("href")),
        ))
    return books


def open_with_retry(page, url: str, attempts: int = 3) -> None:
    for attempt in range(1, attempts + 1):
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            if response and response.ok:
                return
            raise Error(f"HTTP {response.status if response else 'no response'}")
        except Error:
            if attempt == attempts:
                raise
            time.sleep(2 * attempt)


def scrape(page, max_pages: int, delay: float = 1.0, failed: list | None = None) -> list[Book]:
    """Read up to max_pages. A later page that keeps failing keeps the rows already read."""
    books, url = [], START_URL
    for number in range(1, max_pages + 1):
        try:
            open_with_retry(page, url)
        except Error as error:
            if not books:
                raise
            print(f"page {number} failed, keeping {len(books)} books: {error}")
            if failed is not None:
                failed.append(url)
            break
        found = read_page(page)
        books.extend(found)
        print(f"page {number}: {len(found)} books (total {len(books)})")
        next_link = page.locator("li.next a")
        if not next_link.count():
            break
        url = urljoin(page.url, next_link.get_attribute("href"))
        time.sleep(delay)  # be polite to the site
    return books


def save(books: list[Book], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    columns = [f.name for f in fields(Book)]
    with open(folder / "books.csv", "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows({k: csv_safe(v) for k, v in asdict(b).items()} for b in books)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "books"
    sheet.append(columns)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for book in books:
        sheet.append(list(asdict(book).values()))
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text, even if it starts with "="
    for letter, width in zip("ABCDE", (60, 12, 8, 10, 80)):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    workbook.save(folder / "books.xlsx")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=3, help="catalogue pages to read")
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        failed = []
        books = scrape(browser.new_page(), args.pages, failed=failed)
        browser.close()
    save(books, args.out)
    print(f"saved {len(books)} rows to {args.out}/books.csv and books.xlsx")
    if failed:
        raise SystemExit(f"incomplete: stopped at {failed[0]}")


if __name__ == "__main__":
    main()
