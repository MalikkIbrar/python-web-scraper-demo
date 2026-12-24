import csv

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
