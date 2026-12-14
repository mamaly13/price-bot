import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from formatting import axis_decimals, decimals_for, fmt_price, pct_from, price_decimals  # noqa: E402


def test_fmt_price_scales_with_magnitude():
    assert fmt_price(100000.123) == "100,000.12"
    assert fmt_price(12.34567) == "12.3457"
    assert fmt_price(0.5) == "0.5000"
    assert fmt_price(0.0002134) == "0.0002134"
    assert fmt_price(0.000003512) == "0.000003512"   # پپه: ۴ رقم معنی‌دار، نه 0.0000


def test_close_prices_are_never_shown_identical():
    # مثال واقعی: حمایت، مقاومت و قیمت فعلی نات همگی «0.0002» نمایش داده می‌شدند
    values = (0.00020311, 0.00021874, 0.00023402)
    d = decimals_for(*values)
    assert len({fmt_price(v, d) for v in values}) == 3


def test_decimals_grow_until_values_differ():
    values = (1.00001, 1.00002, 1.00003)
    d = decimals_for(*values)
    assert len({fmt_price(v, d) for v in values}) == 3


def test_helpers():
    assert price_decimals(0) == 2
    assert axis_decimals(100000) == 0 and axis_decimals(5) == 2 and axis_decimals(3.5e-6) >= 8
    assert pct_from(105, 100) == "+5.0٪" and pct_from(1, 0) == ""
