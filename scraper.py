"""Scrape a paginated catalogue into CSV and Excel.

Demo target: https://books.toscrape.com, a public site made for scraping practice.
"""
import argparse
import csv
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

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


def load_robots(start_url: str) -> RobotFileParser:
    """The site's robots.txt rules; a site without the file allows everything."""
    robots = RobotFileParser(urljoin(start_url, "/robots.txt"))
    robots.read()
    return robots


def scrape(page, max_pages: int, delay: float = 1.0, failed: list | None = None,
           robots: RobotFileParser | None = None) -> list[Book]:
    """Read up to max_pages. A later page that keeps failing keeps the rows already read."""
    books, url = [], START_URL
    for number in range(1, max_pages + 1):
        if robots and not robots.can_fetch("*", url):
            print(f"robots.txt disallows {url}, stopping with {len(books)} books")
            if failed is not None:
                failed.append(url)
            break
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
        seen = {b.url for b in books}
        # a catalogue that changes mid-run can show the same item on two pages
        books.extend(b for b in found if b.url not in seen)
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


def load_prices(path: Path) -> dict[str, float]:
    """url -> price from a books.csv written by an earlier run."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return {row["url"]: float(row["price_gbp"]) for row in csv.DictReader(handle)}


def find_changes(old: dict[str, float], books: list[Book], complete: bool = True) -> list[dict]:
    """New items, price changes, and items the earlier run had that this one did not see."""
    changes = []
    for book in books:
        before = old.get(book.url)
        if before != book.price_gbp:
            changes.append({"change": "new" if before is None else "price",
                            "old_price": "" if before is None else before,
                            "new_price": book.price_gbp, "url": book.url})
    seen = {book.url for book in books}
    if not complete:  # a failed page would make every later item look missing
        return changes
    changes += [{"change": "not seen", "old_price": price, "new_price": "", "url": url}
                for url, price in old.items() if url not in seen]
    return changes


def save_changes(changes: list[dict], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "changes.csv", "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["change", "old_price", "new_price", "url"])
        writer.writeheader()
        writer.writerows({k: csv_safe(v) for k, v in row.items()} for row in changes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=3, help="catalogue pages to read")
    parser.add_argument("--out", type=Path, default=Path("output"))
    parser.add_argument("--compare", type=Path, help="books.csv from an earlier run; writes changes.csv")
    args = parser.parse_args()
    # read first: --compare may point at the file this run is about to overwrite
    old = load_prices(args.compare) if args.compare else None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        failed = []
        books = scrape(browser.new_page(), args.pages, failed=failed,
                       robots=load_robots(START_URL))
        browser.close()
    save(books, args.out)
    print(f"saved {len(books)} rows to {args.out}/books.csv and books.xlsx")
    if old is not None:
        changes = find_changes(old, books, complete=not failed)
        save_changes(changes, args.out)
        print(f"{len(changes)} changes written to {args.out}/changes.csv")
    if failed:
        raise SystemExit(f"incomplete: stopped at {failed[0]}")


if __name__ == "__main__":
    main()
