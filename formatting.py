"""قالب‌بندی قیمت با تعداد اعشار مناسب، مخصوصاً برای ارزهای خیلی ارزان (پپه، نات، شیبا ...)."""
import math

MAX_DECIMALS = 12


def price_decimals(x: float) -> int:
    """تعداد رقم اعشار لازم تا حداقل ۴ رقم معنی‌دار نشان داده شود (0.000003512 نه 0.0000)."""
    x = abs(x)
    if x >= 1000:
        return 2
    if x >= 1:
        return 4
    if x == 0 or not math.isfinite(x):
        return 2
    return min(MAX_DECIMALS, max(4, -math.floor(math.log10(x)) + 3))


def decimals_for(*values: float) -> int:
    """
    یک تعداد اعشار مشترک برای چند قیمت، طوری که قیمت‌های متفاوت هیچ‌وقت
    در نمایش یکسان نشوند (مثلاً حمایت، مقاومت و قیمت فعلی).
    """
    vals = [v for v in values if v]
    if not vals:
        return 2
    decimals = price_decimals(min(vals))
    distinct = len(set(vals))
    while decimals < MAX_DECIMALS and len({round(v, decimals) for v in vals}) < distinct:
        decimals += 1
    return decimals


def axis_decimals(x: float) -> int:
    """اعشار برچسب‌های محور قیمت نمودار (کوتاه‌تر از متن چون فاصله‌ی خط‌ها بیشتر است)."""
    x = abs(x)
    if x >= 1000:
        return 0
    if x >= 1:
        return 2
    return max(3, price_decimals(x) - 1)


def fmt_price(x: float, decimals: int | None = None) -> str:
    d = price_decimals(x) if decimals is None else decimals
    return f"{x:,.{d}f}"


def pct_from(price: float, ref: float) -> str:
    """فاصله‌ی `price` از `ref` به درصد، مثل +2.4٪ یا -3.1٪."""
    return f"{(price / ref - 1) * 100:+.1f}٪" if ref else ""
