import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from parsing import lookup_name, parse_asset, parse_price  # noqa: E402


@pytest.mark.parametrize("text,expected", [
    ("2 بیت‌کوین", (2.0, "BTC", False)),
    ("0.05 بیتکوین", (0.05, "BTC", False)),
    ("۰.۰۵ بیت‌کوین", (0.05, "BTC", False)),
    ("100 درهم", (100.0, "AED", False)),
    ("1,500 تتر", (1500.0, "USDT", False)),
    ("5 گرم طلا 18", (5.0, "GOLD18", False)),
    ("طلای 18 عیار 5 گرم", (5.0, "GOLD18", False)),
    ("5 گرم طلا", (5.0, "GOLD24", False)),
    ("3 میلیون طلا", (3_000_000.0, "GOLD24", True)),
    ("3 میلیون طلا 18", (3_000_000.0, "GOLD18", True)),
    ("500000 تومان اتریوم", (500000.0, "ETH", True)),
    ("اتریوم 500000 تومان", (500000.0, "ETH", True)),
    ("10 میلیون تومان", (10_000_000.0, None, True)),
    ("2 sol", (2.0, "SOL", False)),
    ("10 pol", (10.0, "MATIC", False)),
    ("۱۰ پالیگان", (10.0, "MATIC", False)),
])
def test_parse_asset(text, expected):
    assert parse_asset(text) == expected


@pytest.mark.parametrize("text", ["طلا 18", "طلا 24", "نقره 999", "طلا 18 عیار", "طلا24", "2 گرم", "500", "0", "abc"])
def test_parse_asset_none(text):
    # «طلا 18» اسم دارایی است، نه ۱۸ گرم طلا
    assert parse_asset(text) is None


@pytest.mark.parametrize("text,expected", [
    ("طلا 18", "GOLD18"), ("بیت‌کوین", "BTC"), ("بیتکوین", "BTC"), ("ترس و طمع", "FEAR_GREED"),
    ("fng", "FEAR_GREED"), ("سکه", "SEKKE_BAHAR"), ("استارز", "STARS"), ("پالیگان", "MATIC"), ("pol", "MATIC"),
    ("not", None), ("سوی", None), ("xyz", None),
])
def test_lookup_bare(text, expected):
    assert lookup_name(text, bare=True) == expected


def test_parse_price():
    assert parse_price("۴۰ میلیون") == (40_000_000.0, "toman")
    assert parse_price("۱۵۰۰۰۰ دلار") == (150000.0, "usd")
    assert parse_price("abc") is None
    assert parse_price("0") is None
