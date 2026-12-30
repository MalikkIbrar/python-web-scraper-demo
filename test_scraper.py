import csv

from openpyxl import load_workbook
from playwright.sync_api import Error

import scraper
from scraper import Book, parse_price, save


def test_parse_price_handles_currency_symbols():
    assert parse_price("£51.77") == 51.77
    assert parse_price("Â£1,051.50") == 1051.50


def test_save_writes_csv_and_excel(tmp_path):
    book = Book("A, title", 10.5, 4, True, "https://example.com/a")
    save([book], tmp_path)
    with open(tmp_path / "books.csv", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["title"] == "A, title"
    assert rows[0]["price_gbp"] == "10.5"
    assert (tmp_path / "books.xlsx").stat().st_size > 0


def test_scraped_text_is_never_a_formula(tmp_path):
    save([Book("=1+1", 10.5, 4, True, "https://example.com/a")], tmp_path)
    with open(tmp_path / "books.csv", encoding="utf-8-sig") as handle:
        assert next(csv.DictReader(handle))["title"] == "'=1+1"
    cell = load_workbook(tmp_path / "books.xlsx")["books"]["A2"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")


class NextLink:
    def count(self):
        return 1

    def get_attribute(self, name):
        return "page-2.html"


class FakePage:
    url = scraper.START_URL

    def locator(self, selector):
        return NextLink()


def test_failed_later_page_keeps_rows_already_read(monkeypatch):
    book = Book("A", 10.5, 4, True, "https://example.com/a")

    def open_page(page, url):
        if url.endswith("page-2.html"):
            raise Error("HTTP 500")

    monkeypatch.setattr(scraper, "open_with_retry", open_page)
    monkeypatch.setattr(scraper, "read_page", lambda page: [book])
    failed = []
    assert scraper.scrape(FakePage(), 3, delay=0, failed=failed) == [book]
    assert failed == [scraper.START_URL + "page-2.html"]
