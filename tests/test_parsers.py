import pytest

from app import parse_investing_date, parse_investing_price
from drivvo_sync import clean_plate, format_datetime
from scraping.scrape_engine import parse_date_it, parse_price
from wallet_taxonomy import CATEGORY_TO_GROUP, WALLET_TAXONOMY, get_category_group, get_macro_category


@pytest.mark.parametrize("parse", [parse_investing_date, parse_date_it])
@pytest.mark.parametrize("text, expected", [
    ("31.12.2025", "2025-12-31"),
    ("1/2/2025", "2025-02-01"),
    ("2025-02-01", "2025-02-01"),
    ("15 Mag 2025", "2025-05-15"),
    ("15 settembre 2025", "2025-09-15"),
    ("non una data", None),
    ("", None),
])
def test_dates(parse, text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("Dec 31, 2025", "2025-12-31"), ("May 1, 2025", "2025-05-01"),
])
def test_english_dates(text, expected):
    assert parse_investing_date(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("febbraio 2024", "2024-02-29"), ("02/2025", "2025-02-28"), ("dicembre 2025", "2025-12-31"),
])
def test_month_only_dates_resolve_to_month_end(text, expected):
    assert parse_date_it(text) == expected


@pytest.mark.parametrize("parse", [parse_investing_price, parse_price])
@pytest.mark.parametrize("text, expected", [
    ("12,345", 12.345), ("12.345", 12.345), ("1.234,56", 1234.56), ("1,234.56", 1234.56),
    ("1.234.567,89", 1234567.89), ("1,234,567.89", 1234567.89), ("-3,5", -3.5), ("", 0.0), ("n/d", 0.0),
])
def test_prices(parse, text, expected):
    assert parse(text) == expected


def test_price_with_currency():
    assert parse_price("€ 1.234,56") == 1234.56


def test_plates_and_drivvo_dates():
    assert clean_plate(" ab-123.cd ") == "AB123CD"
    assert clean_plate(None) == ""
    assert format_datetime("2025-01-02T03:04:05.678") == "2025-01-02 03:04:05"
    assert format_datetime("2025-01-02").startswith("2025-01-02 ")


def test_every_category_resolves_to_its_macro_and_group():
    for macro, subs in WALLET_TAXONOMY.items():
        assert get_macro_category(macro.upper()) == macro
        for sub in subs:
            name, children = (sub["name"], sub["children"]) if isinstance(sub, dict) else (sub, [])
            assert get_macro_category(f" {name} ") == macro
            for child in children:
                assert get_macro_category(child) == macro
                assert get_category_group(child) == name
    assert CATEGORY_TO_GROUP


def test_unknown_categories():
    assert get_macro_category("Inventata") == "Inventata"
    assert get_macro_category("Inventata", "Default") == "Default"
    assert get_macro_category("") == "Altro"
    assert get_category_group("Inventata") is None
