"""
دریافت و کش قیمت‌ها.

توابع refresh_* در ترد جدا اجرا می‌شوند (refresh_job در ربات). هندلرهای ربات فقط از کش
می‌خوانند و هیچ‌وقت درخواست شبکه نمی‌زنند، تا ربات هنگام کندی منابع قفل نشود.
"""
import logging
import os
import time

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# نماد: کلید tgju
TGJU_KEYS = {
    # ارزها
    "USD": "price_dollar_rl",
    "EUR": "price_eur",
    "AED": "price_aed",
    "TRY": "price_try",
    "GBP": "price_gbp",
    "CAD": "price_cad",
    "CNY": "price_cny",
    "IQD": "price_iqd",
    "AFN": "price_afn",
    "SAR": "price_sar",
    "RUB": "price_rub",
    "JPY": "price_jpy",
    "CHF": "price_chf",
    "AUD": "price_aud",
    "INR": "price_inr",
    "PKR": "price_pkr",
    # طلا و سکه
    "GOLD24": "geram24",
    "GOLD18": "geram18",
    "SEKKE_EMAM": "sekee",
    "SEKKE_BAHAR": "sekeb",
    "SILVER": "silver_999",
}
CRYPTO = {
    "BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin", "SOL": "solana",
    "XRP": "ripple", "ADA": "cardano", "DOGE": "dogecoin", "TRX": "tron",
    "TON": "the-open-network", "LTC": "litecoin",
    "USDT": "tether", "USDC": "usd-coin", "AVAX": "avalanche-2", "LINK": "chainlink",
    "SHIB": "shiba-inu", "DOT": "polkadot", "MATIC": "polygon-ecosystem-token", "NEAR": "near",
    "ATOM": "cosmos", "UNI": "uniswap", "APT": "aptos", "ARB": "arbitrum",
    "OP": "optimism", "SUI": "sui", "PEPE": "pepe", "NOT": "notcoin",
    "BCH": "bitcoin-cash", "XLM": "stellar", "FIL": "filecoin", "AAVE": "aave",
}
# نماد ما ← نماد در صرافی‌ها. توکن MATIC پالیگان در سپتامبر ۲۰۲۴ به POL تبدیل شد و
# جفت‌ارز MATIC-USDT از OKX و Binance حذف شده است.
EXCHANGE_SYMBOL = {"MATIC": "POL"}
# قیمتشان ثابت است؛ تحلیل تکنیکال و نمودار برایشان معنی ندارد
STABLE = {"USDT", "USDC"}

HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.tgju.org/"}

STALE_AFTER = 180          # ثانیه: بعد از این، پیام «قیمت قدیمی است» نشان داده می‌شود
MAX_AGE = 1800             # ثانیه: قدیمی‌تر از این دیگر قیمت نامعتبر است و محاسبه نمی‌شود
FEAR_GREED_MAX_AGE = 6 * 3600
COINGECKO_COOLDOWN = 60    # حداقل فاصله بین دو درخواست CoinGecko (محدودیت نرخ API رایگان)
BINANCE_BLOCKED_BACKOFF = 1800  # اگر Binance از منطقه سرور بلاک باشد (451/403)
BINANCE_ERROR_BACKOFF = 60      # خطای موقت (قطعی شبکه، 5xx)


def _env_float(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, "").strip() or default)
        return value if value > 0 else default
    except ValueError:
        logger.warning("مقدار %s نامعتبر است؛ پیش‌فرض %s استفاده می‌شود", name, default)
        return default


# قیمت تقریبی خرید هر استارز از مسیر وب/Fragment (دلار). با متغیر STARS_USD قابل تغییر است.
STARS_USD = _env_float("STARS_USD", 0.015)

# هر مقدار فقط وقتی دریافتش موفق باشد ثبت می‌شود؛ هیچ قیمت پیش‌فرضی وجود ندارد.
market: dict = {}   # symbol -> {"toman", "at", "market_time"}
crypto: dict = {}   # symbol -> {"usd", "change", "at"}
trend6h: dict = {}  # symbol -> (درصد, زمان)
fear_greed: dict = {}
_last_coingecko = 0.0
_binance_down_until = 0.0
_okx_missing_logged: set = set()


def exchange_symbol(symbol: str) -> str:
    return EXCHANGE_SYMBOL.get(symbol, symbol)


def _get(url, **kwargs):
    r = requests.get(url, timeout=8, headers=HEADERS, **kwargs)
    r.raise_for_status()
    return r


def binance_available() -> bool:
    return time.time() >= _binance_down_until


def get_binance(url, **kwargs):
    """
    درخواست به Binance با backoff. بعضی سرورها (مثل AWS آمریکا) از Binance خطای 451 می‌گیرند؛
    در این حالت تا نیم ساعت دوباره امتحان نمی‌کنیم و هر ۱۰ ثانیه لاگ خطا نمی‌ریزیم.
    """
    global _binance_down_until
    if not binance_available():
        raise RuntimeError("Binance موقتاً کنار گذاشته شده")
    try:
        return _get(url, **kwargs)
    except requests.RequestException as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        wait = BINANCE_BLOCKED_BACKOFF if code in (403, 451) else BINANCE_ERROR_BACKOFF
        _binance_down_until = time.time() + wait
        reason = f"از این سرور بلاک است (HTTP {code})" if code in (403, 451) else f"در دسترس نیست: {e}"
        logger.warning("Binance %s؛ %d دقیقه کنار گذاشته می‌شود", reason, wait // 60)
        raise


def _num(value) -> float:
    n = float(str(value).replace(",", "").strip())
    if n <= 0:
        raise ValueError("قیمت نامعتبر")
    return n


def _store_market(symbol, rial, market_time=""):
    market[symbol] = {"toman": _num(rial) / 10, "at": time.time(), "market_time": market_time}


def _store_crypto(symbol, last, opened):
    crypto[symbol] = {"usd": last, "change": (last - opened) / opened * 100, "at": time.time()}


# ---------- ارز، طلا، سکه ----------

def _scrape_tgju(missing):
    """پشتیبان: خواندن جدول صفحات tgju."""
    for page in ("currency", "gold-chart", "coin", "gold"):
        if not missing:
            return
        try:
            soup = BeautifulSoup(_get(f"https://www.tgju.org/{page}").text, "html.parser")
        except Exception as e:
            logger.warning("صفحه %s در دسترس نیست: %s", page, e)
            continue
        for symbol in list(missing):
            row = soup.find("tr", {"data-market-nameslug": TGJU_KEYS[symbol]})
            cell = row.find("td", {"class": "nf"}) if row else None
            if cell:
                try:
                    _store_market(symbol, cell.get_text(strip=True))
                    missing.discard(symbol)
                except ValueError:
                    pass


def refresh_market():
    """دلار، یورو، طلا، سکه و نقره با یک درخواست."""
    missing = set(TGJU_KEYS)
    try:
        # پارامتر rev برای دور زدن کش
        current = _get("https://call1.tgju.org/ajax.json", params={"rev": int(time.time())}).json()["current"]
        for symbol, key in TGJU_KEYS.items():
            try:
                item = current[key]
                _store_market(symbol, item["p"], str(item.get("ts", "")))
                missing.discard(symbol)
            except (KeyError, TypeError, ValueError):
                pass
    except Exception as e:
        logger.warning("ajax.json در دسترس نیست: %s", e)
    if missing:
        _scrape_tgju(missing)
    if missing:
        logger.error("قیمت دریافت نشد: %s", ", ".join(sorted(missing)))


# ---------- رمزارز ----------

def refresh_crypto():
    """OKX ← Binance ← CoinGecko (فقط برای نمادهایی که منبع قبلی نداشت)."""
    global _last_coingecko
    missing = set(CRYPTO)
    try:
        data = _get("https://www.okx.com/api/v5/market/tickers", params={"instType": "SPOT"}).json()["data"]
        tickers = {t["instId"]: t for t in data}
        for symbol in list(missing):
            try:
                t = tickers[f"{exchange_symbol(symbol)}-USDT"]
                _store_crypto(symbol, _num(t["last"]), _num(t["open24h"]))
                missing.discard(symbol)
            except (KeyError, ValueError):
                pass
    except Exception as e:
        logger.warning("OKX در دسترس نیست: %s", e)

    if missing and not _okx_missing_logged:
        _okx_missing_logged.update(missing)
        logger.info("این نمادها در OKX پیدا نشدند و از منبع‌های دیگر گرفته می‌شوند: %s", ", ".join(sorted(missing)))

    # Binance برای نمادهایی که OKX ندارد (اگر از این سرور در دسترس باشد)
    if missing and binance_available():
        try:
            data = get_binance("https://api.binance.com/api/v3/ticker/24hr").json()
            by_symbol = {t["symbol"]: t for t in data}
            for symbol in list(missing):
                t = by_symbol.get(f"{exchange_symbol(symbol)}USDT")
                if not t:
                    continue
                try:
                    _store_crypto(symbol, _num(t["lastPrice"]), _num(t["openPrice"]))
                    missing.discard(symbol)
                except ValueError:
                    pass
        except Exception as e:
            logger.debug("Binance: %s", e)  # علتش را get_binance یک‌بار لاگ کرده

    if not missing:
        return
    # CoinGecko محدودیت نرخ دارد؛ هر ۱۰ ثانیه صدایش نمی‌زنیم
    if time.time() - _last_coingecko < COINGECKO_COOLDOWN:
        return
    _last_coingecko = time.time()
    try:
        data = _get("https://api.coingecko.com/api/v3/simple/price", params={
            "ids": ",".join(CRYPTO[s] for s in missing),
            "vs_currencies": "usd", "include_24hr_change": "true",
        }).json()
        for symbol in missing:
            item = data.get(CRYPTO[symbol])
            if item and item.get("usd"):
                crypto[symbol] = {"usd": float(item["usd"]),
                                  "change": float(item.get("usd_24h_change") or 0), "at": time.time()}
    except Exception as e:
        logger.error("CoinGecko در دسترس نیست: %s", e)


def _trend_okx(symbol):
    rows = _get("https://www.okx.com/api/v5/market/candles",
                params={"instId": f"{exchange_symbol(symbol)}-USDT", "bar": "1H", "limit": 6}).json()["data"]
    if rows and len(rows) >= 2:  # OKX: جدیدترین اول
        opened, close = _num(rows[-1][1]), _num(rows[0][4])
        return (close - opened) / opened * 100
    return None


def _trend_binance(symbol):
    rows = get_binance("https://api.binance.com/api/v3/klines",
                params={"symbol": f"{exchange_symbol(symbol)}USDT", "interval": "1h", "limit": 6}).json()
    if rows and len(rows) >= 2:  # Binance: قدیمی‌ترین اول
        opened, close = _num(rows[0][1]), _num(rows[-1][4])
        return (close - opened) / opened * 100
    return None


def refresh_trends():
    failures = 0
    for symbol in CRYPTO:
        pct = None
        for fetch in (_trend_okx, _trend_binance):
            if fetch is _trend_binance and not binance_available():
                continue
            try:
                pct = fetch(symbol)
            except Exception as e:
                logger.debug("روند %s (%s): %s", symbol, fetch.__name__, e)
            if pct is not None:
                break
        if pct is None:
            failures += 1
            if failures >= 3:  # منابع در دسترس نیستند؛ دور را زود تمام می‌کنیم
                logger.warning("روند ۶ ساعته دریافت نشد؛ این دور رها شد")
                return
        else:
            failures = 0
            trend6h[symbol] = (pct, time.time())
        time.sleep(0.15)


def refresh_fear_greed():
    try:
        data = _get("https://api.alternative.me/fng/?limit=1").json()["data"][0]
        fear_greed.update(value=int(data["value"]), at=time.time())
    except Exception as e:
        logger.warning("ترس و طمع دریافت نشد: %s", e)


def fear_greed_value():
    """عدد شاخص ترس و طمع، یا None اگر نیامده یا خیلی قدیمی است."""
    if "value" not in fear_greed or time.time() - fear_greed["at"] > FEAR_GREED_MAX_AGE:
        return None
    return fear_greed["value"]


# ---------- خواندن از کش (بدون شبکه) ----------

def _fresh(item) -> bool:
    return item is not None and time.time() - item["at"] <= MAX_AGE


def unit_toman(symbol):
    """قیمت یک واحد به تومان، یا None اگر موجود نیست یا خیلی قدیمی است."""
    usd = market.get("USD")
    if symbol == "STARS":
        return STARS_USD * usd["toman"] if _fresh(usd) else None
    if symbol in CRYPTO:
        coin = crypto.get(symbol)
        return coin["usd"] * usd["toman"] if _fresh(coin) and _fresh(usd) else None
    item = market.get(symbol)
    return item["toman"] if _fresh(item) else None


def price_in(symbol, unit):
    """قیمت یک واحد به «toman» یا «usd»، یا None."""
    if unit == "toman":
        return unit_toman(symbol)
    if symbol in CRYPTO:
        coin = crypto.get(symbol)
        return coin["usd"] if _fresh(coin) else None
    toman, usd = unit_toman(symbol), unit_toman("USD")
    return toman / usd if toman and usd else None


def data_age(symbol):
    """سن (ثانیه) قدیمی‌ترین داده‌ای که قیمت این نماد از آن ساخته می‌شود، یا None."""
    if symbol == "STARS":
        items = [market.get("USD")]
    elif symbol in CRYPTO:
        items = [crypto.get(symbol), market.get("USD")]
    else:
        items = [market.get(symbol)]
    if any(i is None for i in items):
        return None
    return time.time() - min(i["at"] for i in items)
