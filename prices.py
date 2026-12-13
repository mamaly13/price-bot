"""دریافت و کش قیمت‌ها. هندلرهای ربات فقط از کش می‌خوانند."""
import logging
import time

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# نماد: (کلید tgju, نام)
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
    "SHIB": "shiba-inu", "DOT": "polkadot", "MATIC": "matic-network", "NEAR": "near",
    "ATOM": "cosmos", "UNI": "uniswap", "APT": "aptos", "ARB": "arbitrum",
    "OP": "optimism", "SUI": "sui", "PEPE": "pepe", "NOT": "notcoin",
    "BCH": "bitcoin-cash", "XLM": "stellar", "FIL": "filecoin", "AAVE": "aave",
}

HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.tgju.org/"}

# هر مقدار فقط وقتی دریافتش موفق باشد ثبت می‌شود؛ هیچ قیمت پیش‌فرضی وجود ندارد.
market: dict = {}   # symbol -> {"toman", "at", "market_time"}
crypto: dict = {}   # symbol -> {"usd", "change", "at"}
trend6h: dict = {}  # symbol -> (درصد, زمان)
fear_greed: dict = {}
# قیمت تقریبی خرید هر استارز از مسیر وب/Fragment (دلار)
STARS_USD = 0.015


def _get(url, **kwargs):
    r = requests.get(url, timeout=8, headers=HEADERS, **kwargs)
    r.raise_for_status()
    return r


def _num(value) -> float:
    n = float(str(value).replace(",", "").strip())
    if n <= 0:
        raise ValueError("قیمت نامعتبر")
    return n


def _store_market(symbol, rial, market_time=""):
    market[symbol] = {"toman": _num(rial) / 10, "at": time.time(), "market_time": market_time}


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


def refresh_crypto():
    missing = set(CRYPTO)
    try:
        data = _get("https://www.okx.com/api/v5/market/tickers", params={"instType": "SPOT"}).json()["data"]
        tickers = {t["instId"]: t for t in data}
        for symbol in list(missing):
            try:
                t = tickers[f"{symbol}-USDT"]
                last, opened = _num(t["last"]), _num(t["open24h"])
                crypto[symbol] = {"usd": last, "change": (last - opened) / opened * 100, "at": time.time()}
                missing.discard(symbol)
            except (KeyError, ValueError):
                pass
    except Exception as e:
        logger.warning("OKX در دسترس نیست: %s", e)

    # Binance برای نمادهایی که OKX ندارد (مثل TON)
    if missing:
        try:
            data = _get("https://api.binance.com/api/v3/ticker/24hr").json()
            by_symbol = {t["symbol"]: t for t in data}
            for symbol in list(missing):
                t = by_symbol.get(f"{symbol}USDT")
                if not t:
                    continue
                try:
                    last, opened = _num(t["lastPrice"]), _num(t["openPrice"])
                    crypto[symbol] = {"usd": last, "change": (last - opened) / opened * 100, "at": time.time()}
                    missing.discard(symbol)
                except ValueError:
                    pass
        except Exception as e:
            logger.warning("Binance در دسترس نیست: %s", e)

    if not missing:
        return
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
    ensure_special_cryptos()


def refresh_trends():
    for symbol in CRYPTO:
        ok = False
        try:
            rows = _get("https://www.okx.com/api/v5/market/candles",
                        params={"instId": f"{symbol}-USDT", "bar": "1H", "limit": 6}).json()["data"]
            if rows and len(rows) >= 2:
                opened, close = _num(rows[-1][1]), _num(rows[0][4])
                trend6h[symbol] = ((close - opened) / opened * 100, time.time())
                ok = True
        except Exception:
            pass
        if not ok:
            try:
                # Binance: oldest first
                rows = _get("https://api.binance.com/api/v3/klines",
                            params={"symbol": f"{symbol}USDT", "interval": "1h", "limit": 6}).json()
                if rows and len(rows) >= 2:
                    opened, close = _num(rows[0][1]), _num(rows[-1][4])
                    trend6h[symbol] = ((close - opened) / opened * 100, time.time())
                    ok = True
            except Exception as e:
                logger.warning("روند %s دریافت نشد: %s", symbol, e)
        time.sleep(0.15)


def refresh_fear_greed():
    try:
        data = _get("https://api.alternative.me/fng/?limit=1").json()["data"][0]
        fear_greed.update(value=int(data["value"]), at=time.time())
    except Exception as e:
        logger.warning("ترس و طمع دریافت نشد: %s", e)


def unit_toman(symbol):
    """قیمت یک واحد به تومان، یا None."""
    if symbol == "STARS":
        usd = market.get("USD")
        return STARS_USD * usd["toman"] if usd else None
    if symbol in CRYPTO:
        if symbol not in crypto or time.time() - crypto[symbol]["at"] > 180:
            try:
                ensure_special_cryptos()
            except Exception:
                pass
        coin, usd = crypto.get(symbol), market.get("USD")
        return coin["usd"] * usd["toman"] if coin and usd else None
    item = market.get(symbol)
    return item["toman"] if item else None


def ensure_special_cryptos():
    """تضمین قیمت TON از CoinGecko وقتی در کش نیست."""
    need = [s for s in ("TON",) if s not in crypto or time.time() - crypto[s]["at"] > 120]
    if not need:
        return
    try:
        ids = ",".join(CRYPTO[s] for s in need)
        data = _get("https://api.coingecko.com/api/v3/simple/price", params={
            "ids": ids, "vs_currencies": "usd", "include_24hr_change": "true",
        }).json()
        for symbol in need:
            item = data.get(CRYPTO[symbol])
            if item and item.get("usd"):
                crypto[symbol] = {
                    "usd": float(item["usd"]),
                    "change": float(item.get("usd_24h_change") or 0),
                    "at": time.time(),
                }
    except Exception as e:
        logger.warning("ensure_special_cryptos: %s", e)
