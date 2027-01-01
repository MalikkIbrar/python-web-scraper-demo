import csv

from urllib.robotparser import RobotFileParser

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


def test_item_shown_on_two_pages_is_saved_once(monkeypatch):
    a = Book("A", 10.5, 4, True, "https://example.com/a")
    b = Book("B", 11.0, 3, True, "https://example.com/b")
    pages = iter([[a], [a, b]])
    monkeypatch.setattr(scraper, "open_with_retry", lambda page, url: None)
    monkeypatch.setattr(scraper, "read_page", lambda page: next(pages))
    assert scraper.scrape(FakePage(), 2, delay=0) == [a, b]


def test_changes_since_an_earlier_run(tmp_path):
    save([Book("A", 10.5, 4, True, "https://example.com/a"),
          Book("B", 11.0, 3, True, "https://example.com/b"),
          Book("C", 12.0, 2, True, "https://example.com/c")], tmp_path)
    old = scraper.load_prices(tmp_path / "books.csv")
    now = [Book("A", 10.5, 4, True, "https://example.com/a"),
           Book("B", 9.0, 3, True, "https://example.com/b"),
           Book("D", 5.0, 1, True, "https://example.com/d")]
    got = {(c["change"], c["url"][-1], c["old_price"], c["new_price"])
           for c in scraper.find_changes(old, now)}
    assert got == {("price", "b", 11.0, 9.0), ("new", "d", "", 5.0), ("not seen", "c", 12.0, "")}


def test_incomplete_run_does_not_report_items_as_not_seen():
    now = [Book("D", 5.0, 1, True, "https://example.com/d")]
    old = {"https://example.com/c": 12.0}
    got = scraper.find_changes(old, now, complete=False)
    assert [c["change"] for c in got] == ["new"]


def test_robots_disallow_stops_before_the_page_is_opened():
    robots = RobotFileParser()
    robots.parse(["User-agent: *", "Disallow: /"])
    failed = []
    # page is None: any attempt to open it would blow up
    assert scraper.scrape(None, 3, failed=failed, robots=robots) == []
    assert failed == [scraper.START_URL]
