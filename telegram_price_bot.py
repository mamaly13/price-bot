"""
ربات تلگرام - قیمت لحظه‌ای ارز و رمزارز + نقره + ماشین‌حساب سود/ضرر
نسخه بهبودیافته (با منوی جمع‌شونده)
"""

import logging
import asyncio
import re
import os
import time
import requests
from bs4 import BeautifulSoup
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from telegram.error import BadRequest

# ==================== تنظیمات ====================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
AUTO_UPDATE_INTERVAL = 300
FIXED_ADDRESS = "YOUR_ADDRESS_HERE"

_usd_toman_cache: float = 90000
_price_cache: dict = {}
_change_cache: dict = {}

# ==================== کش طلا و نقره ====================
_gold_cache: dict = {
    "gold24": None,
    "gold18": None,
    "sekke_emam": None,
    "sekke_bahar": None,
    "silver": None,
}

# زمان آخرین آپدیت موفق هر کش
_last_update_time: dict = {
    "prices": 0.0,
    "toman": 0.0,
    "gold": 0.0,
}

# ==================== کش ترس و طمع ====================
_fear_greed_cache: dict = {
    "value": None,
    "label": None,
    "updated": 0.0,
}

# وضعیت کیبورد کاربران (True = کامل، False = جمع‌شده)
_user_keyboard_state: dict = {}

CURRENCIES = {
    "BTC":  {"name": "بیت‌کوین",    "emoji": "₿",  "type": "crypto", "gecko_id": "bitcoin"},
    "ETH":  {"name": "اتریوم",      "emoji": "⟠",  "type": "crypto", "gecko_id": "ethereum"},
    "BNB":  {"name": "بایننس کوین", "emoji": "🟡", "type": "crypto", "gecko_id": "binancecoin"},
    "SOL":  {"name": "سولانا",      "emoji": "◎",  "type": "crypto", "gecko_id": "solana"},
    "XRP":  {"name": "ریپل",        "emoji": "💧", "type": "crypto", "gecko_id": "ripple"},
    "ADA":  {"name": "کاردانو",     "emoji": "🔵", "type": "crypto", "gecko_id": "cardano"},
    "DOGE": {"name": "دوج‌کوین",    "emoji": "🐶", "type": "crypto", "gecko_id": "dogecoin"},
    "TRX":  {"name": "ترون",        "emoji": "🔷", "type": "crypto", "gecko_id": "tron"},
    "TON":  {"name": "تون‌کوین",    "emoji": "💎", "type": "crypto", "gecko_id": "the-open-network"},
    "LTC":  {"name": "لایت‌کوین",   "emoji": "Ł",  "type": "crypto", "gecko_id": "litecoin"},
    "USD":  {"name": "دلار آمریکا", "emoji": "🇺🇸", "type": "fiat"},
    "EUR":  {"name": "یورو",        "emoji": "🇪🇺", "type": "fiat", "gecko_id": "eur"},
    "GOLD24": {"name": "طلای ۲۴ عیار", "emoji": "🥇", "type": "gold"},
    "GOLD18": {"name": "طلای ۱۸ عیار", "emoji": "🏅", "type": "gold"},
    "SEKKE_EMAM": {"name": "سکه امام", "emoji": "🪙", "type": "gold"},
    "SEKKE_BAHAR": {"name": "سکه تمام بهار آزادی", "emoji": "🪙", "type": "gold"},
    "SILVER": {"name": "نقره ۹۹۹", "emoji": "🥈", "type": "gold"},
    "FEAR_GREED": {"name": "شاخص ترس و طمع", "emoji": "🧠", "type": "special"},
}

COINGECKO_IDS = [
    "bitcoin", "ethereum", "binancecoin", "solana", "ripple",
    "cardano", "dogecoin", "tron", "the-open-network", "litecoin",
]

KRAKEN_SYMBOLS = {
    "bitcoin": "XBTUSD",
    "ethereum": "ETHUSD",
    "binancecoin": None,
    "solana": "SOLUSD",
    "ripple": "XRPUSD",
    "cardano": "ADAUSD",
    "dogecoin": "XDGUSD",
    "tron": "TRXUSD",
    "the-open-network": "TONUSD",
    "litecoin": "XLTCZUSD",
    "eur": "EURUSD",
}

CURRENCY_ALIASES = {
    # بیت‌کوین
    "btc": "BTC", "بیت کوین": "BTC", "بیت‌کوین": "BTC", "بیتکوین": "BTC", "bitcoin": "BTC",
    # اتریوم
    "eth": "ETH", "اتریوم": "ETH", "اتریم": "ETH", "ethereum": "ETH",
    # بایننس کوین
    "bnb": "BNB", "بایننس": "BNB", "بایننس کوین": "BNB", "بایننس‌کوین": "BNB",
    # سولانا
    "sol": "SOL", "سولانا": "SOL", "solana": "SOL",
    # ریپل
    "xrp": "XRP", "ریپل": "XRP", "ripple": "XRP",
    # کاردانو
    "ada": "ADA", "کاردانو": "ADA", "cardano": "ADA",
    # دوج‌کوین
    "doge": "DOGE", "دوج": "DOGE", "دوج کوین": "DOGE", "دوج‌کوین": "DOGE", "دوجکوین": "DOGE",
    # ترون
    "trx": "TRX", "ترون": "TRX", "tron": "TRX",
    # تون‌کوین
    "ton": "TON", "تون": "TON", "تون کوین": "TON", "تون‌کوین": "TON", "تونکوین": "TON",
    # لایت‌کوین
    "ltc": "LTC", "لایت کوین": "LTC", "لایت‌کوین": "LTC", "لایتکوین": "LTC", "litecoin": "LTC",
    # دلار
    "usd": "USD", "دلار": "USD", "dollar": "USD",
    # یورو
    "eur": "EUR", "یورو": "EUR", "euro": "EUR",
    # طلا
    "gold24": "GOLD24", "طلا 24": "GOLD24", "طلای 24": "GOLD24", "طلا24": "GOLD24", "طلا": "GOLD24",
    "طلای ۲۴": "GOLD24", "طلا ۲۴": "GOLD24",
    "gold18": "GOLD18", "طلا 18": "GOLD18", "طلای 18": "GOLD18", "طلا18": "GOLD18",
    "طلای ۱۸": "GOLD18", "طلا ۱۸": "GOLD18",
    "sekke_emam": "SEKKE_EMAM", "سکه امام": "SEKKE_EMAM", "سکه‌امام": "SEKKE_EMAM", "سکه امامی": "SEKKE_EMAM",
    "sekke_bahar": "SEKKE_BAHAR", "سکه بهار": "SEKKE_BAHAR", "سکه تمام": "SEKKE_BAHAR",
    "بهار آزادی": "SEKKE_BAHAR", "سکه": "SEKKE_BAHAR",
    # نقره
    "silver": "SILVER", "نقره": "SILVER", "نقره 999": "SILVER", "نقره ۹۹۹": "SILVER",
    "نقره999": "SILVER", "نقره‌۹۹۹": "SILVER",
}

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)
active_messages: dict = {}
INACTIVE_TIMEOUT = 600  # ۱۰ دقیقه بی‌تحرکی → حذف از آپدیت


# ==================== توابع قیمت ====================

def fetch_usd_to_toman() -> float:
    global _usd_toman_cache
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
            "Referer": "https://www.tgju.org/"
        }
        r = requests.get("https://www.tgju.org/currency", headers=headers, timeout=10)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        row = soup.find("tr", {"data-market-nameslug": "price_dollar_rl"})
        if row:
            price_td = row.find("td", {"class": "nf"})
            if price_td:
                price_rial = float(price_td.get_text(strip=True).replace(",", ""))
                _usd_toman_cache = price_rial / 10
                logger.info("نرخ دلار آپدیت شد: {:,.0f} تومان".format(_usd_toman_cache))
                _last_update_time["toman"] = time.time()
    except Exception as e:
        logger.error("خطا در دریافت نرخ دلار: {}".format(e))
    return _usd_toman_cache


def get_usd_to_toman() -> float:
    return _usd_toman_cache


def fetch_fear_greed() -> dict:
    """دریافت شاخص ترس و طمع از alternative.me"""
    global _fear_greed_cache
    try:
        r = requests.get("https://api.alternative.me/fng/?limit=1", timeout=10)
        r.raise_for_status()
        data = r.json()["data"][0]
        _fear_greed_cache["value"] = int(data["value"])
        _fear_greed_cache["label"] = data["value_classification"]
        _fear_greed_cache["updated"] = time.time()
        logger.info("ترس و طمع: {} ({})".format(_fear_greed_cache["value"], _fear_greed_cache["label"]))
    except Exception as e:
        logger.error("خطا در دریافت ترس و طمع: {}".format(e))
    return _fear_greed_cache


def get_fear_greed_text() -> str:
    """متن نمایشی شاخص ترس و طمع"""
    value = _fear_greed_cache.get("value")
    label = _fear_greed_cache.get("label", "")
    if value is None:
        return ""
    if value <= 24:
        emoji = "😱"
        fa_label = "ترس شدید"
    elif value <= 44:
        emoji = "😨"
        fa_label = "ترس"
    elif value <= 55:
        emoji = "😐"
        fa_label = "خنثی"
    elif value <= 74:
        emoji = "😊"
        fa_label = "طمع"
    else:
        emoji = "🤑"
        fa_label = "طمع شدید"
    return "{} شاخص ترس و طمع: *{}/100* — {}".format(emoji, value, fa_label)


def fetch_gold_prices() -> dict:
    """
    دریافت قیمت طلا، سکه و نقره از tgju
    """
    global _gold_cache
    items = [
        ("gold24",      "geram24",     "طلای ۲۴ عیار"),
        ("gold18",      "geram18",     "طلای ۱۸ عیار"),
        ("sekke_emam",  "sekee",       "سکه امامی"),
        ("sekke_bahar", "sekeb",       "سکه بهار آزادی"),
        ("silver",      "silver_999",  "نقره ۹۹۹"),
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
        "Referer": "https://www.tgju.org/"
    }
    for key, slug, label in items:
        # روش اول: API تگجو
        try:
            url = "https://api.tgju.org/v1/market/indicator/summary-table-data/{}".format(slug)
            r = requests.get(url, headers=headers, timeout=10)
            r.raise_for_status()
            data = r.json()
            price_rial = float(str(data["data"][0][1]).replace(",", ""))
            _gold_cache[key] = price_rial / 10
            logger.info("{}: {:,.0f} تومان".format(label, _gold_cache[key]))
            continue
        except Exception as e:
            logger.warning("API tgju برای {} ناموفق: {}".format(label, e))

        # روش دوم: scraping صفحه tgju
        try:
            page = "coin" if key in ("sekke_emam", "sekke_bahar") else "gold"
            r2 = requests.get("https://www.tgju.org/{}".format(page), headers=headers, timeout=10)
            soup = BeautifulSoup(r2.text, "html.parser")
            row = soup.find("tr", {"data-market-nameslug": slug})
            if row:
                td = row.find("td", {"class": "nf"})
                if td:
                    _gold_cache[key] = float(td.get_text(strip=True).replace(",", "")) / 10
                    logger.info("{} (scrape): {:,.0f} تومان".format(label, _gold_cache[key]))
        except Exception as e2:
            logger.error("scrape tgju برای {} ناموفق: {}".format(label, e2))

    _last_update_time["gold"] = time.time()
    return _gold_cache


def get_gold_price(key: str):
    return _gold_cache.get(key)


def get_trend_prediction(gecko_id: str) -> str:
    change = _change_cache.get(gecko_id, 0.0)
    short_trend = None
    if gecko_id in KRAKEN_SYMBOLS:
        try:
            kraken_sym = KRAKEN_SYMBOLS.get(gecko_id)
            if kraken_sym:
                url = "https://api.kraken.com/0/public/OHLC?pair={}&interval=60&count=6".format(kraken_sym)
                r = requests.get(url, timeout=8)
                r.raise_for_status()
                result = r.json().get("result", {})
                ohlc = next((v for k, v in result.items() if k != "last"), None)
                if ohlc and len(ohlc) >= 2:
                    open_price = float(ohlc[0][1])
                    close_price = float(ohlc[-1][4])
                    if open_price > 0:
                        short_trend = ((close_price - open_price) / open_price) * 100
        except Exception as e:
            logger.warning("خطا در دریافت OHLC: {}".format(e))

    lines = []
    if change >= 3:
        lines.append("📈 روند ۲۴ساعته: صعودی قوی (+{:.2f}%)".format(change))
    elif change >= 0.5:
        lines.append("🔼 روند ۲۴ساعته: صعودی ملایم (+{:.2f}%)".format(change))
    elif change <= -3:
        lines.append("📉 روند ۲۴ساعته: نزولی قوی ({:.2f}%)".format(change))
    elif change <= -0.5:
        lines.append("🔽 روند ۲۴ساعته: نزولی ملایم ({:.2f}%)".format(change))
    else:
        lines.append("➡️ روند ۲۴ساعته: خنثی ({:.2f}%)".format(change))

    if short_trend is not None:
        if short_trend >= 1.5:
            lines.append("⚡️ روند ۶ساعته: صعودی (+{:.2f}%)".format(short_trend))
        elif short_trend >= 0.3:
            lines.append("🔼 روند ۶ساعته: صعودی ملایم (+{:.2f}%)".format(short_trend))
        elif short_trend <= -1.5:
            lines.append("⚡️ روند ۶ساعته: نزولی ({:.2f}%)".format(short_trend))
        elif short_trend <= -0.3:
            lines.append("🔽 روند ۶ساعته: نزولی ملایم ({:.2f}%)".format(short_trend))
        else:
            lines.append("➡️ روند ۶ساعته: خنثی ({:.2f}%)".format(short_trend))

    signals = []
    signals.append(1 if change >= 1 else (-1 if change <= -1 else 0))
    if short_trend is not None:
        signals.append(1 if short_trend >= 0.5 else (-1 if short_trend <= -0.5 else 0))

    total = sum(signals)
    if total >= 2:
        verdict = "✅ جمع‌بندی: احتمال ادامه روند *صعودی*"
    elif total <= -2:
        verdict = "🚨 جمع‌بندی: احتمال ادامه روند *نزولی*"
    elif total == 1:
        verdict = "🟡 جمع‌بندی: تمایل *صعودی* ملایم"
    elif total == -1:
        verdict = "🟡 جمع‌بندی: تمایل *نزولی* ملایم"
    else:
        verdict = "⚖️ جمع‌بندی: بازار *خنثی* است"

    lines.append(verdict)
    lines.append("_⚠️ این حدس است، نه توصیه مالی_")
    return "\n".join(lines)


def refresh_all_prices_kraken() -> bool:
    """دریافت قیمت از Kraken"""
    global _price_cache, _change_cache
    try:
        pairs = ",".join([v for v in KRAKEN_SYMBOLS.values() if v])
        r = requests.get("https://api.kraken.com/0/public/Ticker?pair=" + pairs, timeout=10)
        r.raise_for_status()
        data = r.json().get("result", {})
        for gecko_id, kraken_sym in KRAKEN_SYMBOLS.items():
            if not kraken_sym:
                continue
            found = None
            for k in data:
                if kraken_sym.replace("X", "").replace("Z", "") in k.replace("X", "").replace("Z", ""):
                    found = k
                    break
            if found:
                ticker = data[found]
                _price_cache[gecko_id] = float(ticker["c"][0])
                open_price = float(ticker["o"])
                last_price = float(ticker["c"][0])
                if open_price > 0:
                    _change_cache[gecko_id] = ((last_price - open_price) / open_price) * 100
        logger.info("کش قیمت‌ها از Kraken آپدیت شد")
        _last_update_time["prices"] = time.time()
        return True
    except Exception as e:
        logger.warning("Kraken در دسترس نیست: {}".format(e))
        return False


def fetch_bnb_price() -> bool:
    """دریافت قیمت BNB از OKX"""
    global _price_cache, _change_cache
    try:
        r = requests.get("https://www.okx.com/api/v5/market/ticker?instId=BNB-USDT", timeout=8)
        r.raise_for_status()
        data = r.json()["data"][0]
        _price_cache["binancecoin"] = float(data["last"])
        open_24h = float(data["open24h"])
        last = float(data["last"])
        if open_24h > 0:
            _change_cache["binancecoin"] = ((last - open_24h) / open_24h) * 100
        logger.info("قیمت BNB از OKX: {}".format(_price_cache["binancecoin"]))
        return True
    except Exception as e:
        logger.warning("خطا در دریافت BNB از OKX: {}".format(e))
        return False


def refresh_all_prices_coingecko() -> bool:
    """دریافت قیمت از CoinGecko (fallback)"""
    global _price_cache, _change_cache
    try:
        ids_str = ",".join(COINGECKO_IDS)
        url = "https://api.coingecko.com/api/v3/simple/price?ids={}&vs_currencies=usd&include_24hr_change=true".format(ids_str)
        r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        data = r.json()
        for gecko_id in COINGECKO_IDS:
            if gecko_id in data:
                _price_cache[gecko_id] = float(data[gecko_id]["usd"])
                change = data[gecko_id].get("usd_24h_change")
                _change_cache[gecko_id] = float(change) if change is not None else 0.0
        logger.info("کش قیمت‌ها از CoinGecko آپدیت شد")
        _last_update_time["prices"] = time.time()
    except Exception as e:
        logger.error("خطا در CoinGecko: {}".format(e))
        return False

    # یورو
    try:
        r_ex = requests.get("https://api.exchangerate-api.com/v4/latest/USD", timeout=8)
        r_ex.raise_for_status()
        rate = r_ex.json()["rates"].get("EUR")
        if rate:
            _price_cache["eur"] = 1.0 / rate
            logger.info("نرخ یورو از exchangerate-api آپدیت شد")
    except Exception as e:
        logger.error("خطا در دریافت یورو: {}".format(e))

    return True


def refresh_all_prices():
    """اول Kraken، اگه نشد CoinGecko"""
    if not refresh_all_prices_kraken():
        refresh_all_prices_coingecko()
    fetch_bnb_price()
    if "eur" not in _price_cache or _price_cache["eur"] is None:
        try:
            r_ex = requests.get("https://api.exchangerate-api.com/v4/latest/USD", timeout=8)
            r_ex.raise_for_status()
            rate = r_ex.json()["rates"].get("EUR")
            if rate:
                _price_cache["eur"] = 1.0 / rate
        except Exception as e:
            logger.error("خطا در fallback یورو: {}".format(e))


def get_price_usd(symbol: str):
    info = CURRENCIES[symbol]
    if symbol == "USD":
        return 1.0
    elif symbol == "EUR":
        price = _price_cache.get("eur")
        if price:
            return price
        try:
            r = requests.get("https://api.exchangerate-api.com/v4/latest/USD", timeout=8)
            r.raise_for_status()
            rate = r.json()["rates"].get("EUR")
            return (1.0 / rate) if rate else None
        except Exception:
            return None
    elif info["type"] == "crypto":
        return _price_cache.get(info["gecko_id"])
    return None


def fmt(n: float) -> str:
    return "{:,.2f}".format(n) if n >= 1 else "{:.6f}".format(n)


def fmt_toman(n: float) -> str:
    return "{:,.0f}".format(n)


def get_change_str(gecko_id: str) -> str:
    change = _change_cache.get(gecko_id)
    if change is None:
        return ""
    if change > 0:
        return "🟢 تغییر ۲۴ ساعته: +{:.2f}%".format(change)
    elif change < 0:
        return "🔴 تغییر ۲۴ ساعته: {:.2f}%".format(change)
    return "⚪️ تغییر ۲۴ ساعته: 0.00%"


def is_stale(cache_key: str, threshold: int = 300) -> bool:
    last = _last_update_time.get(cache_key, 0.0)
    return last > 0 and (time.time() - last) > threshold


def get_stale_label(cache_key: str, threshold: int = 300) -> str:
    if is_stale(cache_key, threshold):
        return " ⚠️ _(قیمت قدیمی)_"
    return ""


def get_timestamp() -> str:
    from datetime import datetime, timezone, timedelta
    tehran = timezone(timedelta(hours=3, minutes=30))
    now = datetime.now(tehran)
    return "🕐 آخرین آپدیت: `{:02d}:{:02d}:{:02d}`".format(now.hour, now.minute, now.second)


def build_price_text(symbol: str) -> str:
    info = CURRENCIES[symbol]
    ts = get_timestamp()

    if symbol in ("GOLD24", "GOLD18"):
        key = "gold24" if symbol == "GOLD24" else "gold18"
        price = get_gold_price(key)
        if price is None:
            return info["emoji"] + " *" + info["name"] + "*\n\n❌ خطا در دریافت قیمت"
        stale = get_stale_label("gold", 600)
        return (
            info["emoji"] + " *" + info["name"] + "* (هر گرم)\n\n"
            + "🟢 قیمت: `" + fmt_toman(price) + "` تومان" + stale + "\n\n"
            + ts + "\n\n"
            + "یار همیشگی شما ، کافی نت خوشبخت"
        )

    if symbol in ("SEKKE_EMAM", "SEKKE_BAHAR"):
        key = "sekke_emam" if symbol == "SEKKE_EMAM" else "sekke_bahar"
        price = get_gold_price(key)
        if price is None:
            return info["emoji"] + " *" + info["name"] + "*\n\n❌ خطا در دریافت قیمت"
        stale = get_stale_label("gold", 600)
        return (
            info["emoji"] + " *" + info["name"] + "*\n\n"
            + "🟢 قیمت: `" + fmt_toman(price) + "` تومان" + stale + "\n\n"
            + ts + "\n\n"
            + "یار همیشگی شما ، کافی نت خوشبخت"
        )

    if symbol == "SILVER":
        price = get_gold_price("silver")
        if price is None:
            return info["emoji"] + " *" + info["name"] + "*\n\n❌ خطا در دریافت قیمت"
        stale = get_stale_label("gold", 600)
        return (
            info["emoji"] + " *" + info["name"] + "* (هر گرم)\n\n"
            + "🟢 قیمت: `" + fmt_toman(price) + "` تومان" + stale + "\n\n"
            + ts + "\n\n"
            + "یار همیشگی شما ، کافی نت خوشبخت"
        )

    if symbol == "FEAR_GREED":
        value = _fear_greed_cache.get("value")
        if value is None:
            return "🧠 *شاخص ترس و طمع*\n\n❌ خطا در دریافت داده"
        if value <= 24:
            emoji_fg = "😱"; fa_label = "ترس شدید"; bar = "🟥🟥🟥🟥🟥"
        elif value <= 44:
            emoji_fg = "😨"; fa_label = "ترس"; bar = "🟧🟧🟧🟧⬜"
        elif value <= 55:
            emoji_fg = "😐"; fa_label = "خنثی"; bar = "🟨🟨🟨⬜⬜"
        elif value <= 74:
            emoji_fg = "😊"; fa_label = "طمع"; bar = "🟩🟩🟩🟩⬜"
        else:
            emoji_fg = "🤑"; fa_label = "طمع شدید"; bar = "🟩🟩🟩🟩🟩"
        return (
            "🧠 *شاخص ترس و طمع بازار کریپتو*\n\n"
            + "{} وضعیت: *{}*\n".format(emoji_fg, fa_label)
            + "📊 امتیاز: *{}/100*\n".format(value)
            + "نمودار: {}\n\n".format(bar)
            + "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n"
            + "📖 *راهنمای تفسیر:*\n"
            + "😱 0-24: ترس شدید — احتمال کف قیمتی\n"
            + "😨 25-44: ترس — فرصت خرید احتمالی\n"
            + "😐 45-55: خنثی — بازار بلاتکلیف\n"
            + "😊 56-74: طمع — احتیاط در خرید\n"
            + "🤑 75-100: طمع شدید — احتمال سقف قیمتی\n\n"
            + "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n\n"
            + ts + "\n\n"
            + "_⚠️ این شاخص آموزشیه، نه توصیه مالی_\n\n"
            + "یار همیشگی شما ، کافی نت خوشبخت"
        )

    usd_price = get_price_usd(symbol)
    if usd_price is None:
        return info["emoji"] + " *" + info["name"] + " (" + symbol + ")*\n\n❌ خطا در دریافت قیمت"
    toman = usd_price * get_usd_to_toman()

    if symbol == "USD":
        stale = get_stale_label("toman", 120)
        return (
            "🇺🇸 *دلار آمریکا (USD)*\n\n"
            + "💵 قیمت: `" + fmt_toman(get_usd_to_toman()) + "` تومان" + stale + "\n\n"
            + ts + "\n\n"
            + "یار همیشگی شما ، کافی نت خوشبخت"
        )

    if symbol == "EUR":
        change_str = get_change_str("eur")
        stale = get_stale_label("prices", 90)
        return (
            "🇪🇺 *یورو (EUR)*\n\n"
            + "💵 به دلار: `" + fmt(usd_price) + "` USD" + stale + "\n"
            + "🟢 به تومان: `" + fmt_toman(toman) + "` تومان\n"
            + (change_str + "\n" if change_str else "")
            + "\n" + ts + "\n\n"
            + "یار همیشگی شما ، کافی نت خوشبخت"
        )

    gecko_id = info["gecko_id"]
    change_str = get_change_str(gecko_id)
    trend_text = get_trend_prediction(gecko_id)
    stale = get_stale_label("prices", 90)
    fear_greed = get_fear_greed_text()

    return (
        info["emoji"] + " *" + info["name"] + " (" + symbol + ")*\n\n"
        + "💵 به دلار: `" + fmt(usd_price) + "` USD" + stale + "\n"
        + "🟢 به تومان: `" + fmt_toman(toman) + "` تومان\n"
        + (change_str + "\n" if change_str else "")
        + "\n〰️〰️〰️〰️〰️〰️〰️〰️〰️\n"
        + "📊 *تحلیل روند:*\n"
        + trend_text + "\n"
        + ("\n" + fear_greed + "\n" if fear_greed else "")
        + "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n\n"
        + ts + "\n\n"
        + "یار همیشگی شما ، کافی نت خوشبخت"
    )


# ==================== کیبوردها ====================

def main_menu_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for symbol, info in CURRENCIES.items():
        row.append(InlineKeyboardButton(info["emoji"] + " " + info["name"], callback_data="show:" + symbol))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(buttons)


def back_keyboard(symbol: str = "") -> InlineKeyboardMarkup:
    buttons = []
    if symbol:
        buttons.append([InlineKeyboardButton("🔄 بروزرسانی", callback_data="refresh:" + symbol)])
    buttons.append([InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")])
    return InlineKeyboardMarkup(buttons)


def full_reply_keyboard() -> ReplyKeyboardMarkup:
    """کیبورد کامل"""
    rows = [
        [KeyboardButton("₿ بیت‌کوین"), KeyboardButton("⟠ اتریوم")],
        [KeyboardButton("🟡 بایننس کوین"), KeyboardButton("◎ سولانا")],
        [KeyboardButton("💧 ریپل"), KeyboardButton("🔵 کاردانو")],
        [KeyboardButton("🐶 دوج‌کوین"), KeyboardButton("🔷 ترون")],
        [KeyboardButton("💎 تون‌کوین"), KeyboardButton("Ł لایت‌کوین")],
        [KeyboardButton("🇺🇸 دلار آمریکا"), KeyboardButton("🇪🇺 یورو")],
        [KeyboardButton("🥇 طلای ۲۴ عیار"), KeyboardButton("🏅 طلای ۱۸ عیار")],
        [KeyboardButton("🪙 سکه امام"), KeyboardButton("🪙 سکه تمام بهار آزادی")],
        [KeyboardButton("🥈 نقره ۹۹۹"), KeyboardButton("🧠 شاخص ترس و طمع")],
        [KeyboardButton("📍 آدرس"), KeyboardButton("📖 راهنما")],
        [KeyboardButton("🔽 بستن منو"), KeyboardButton("🏠 منوی اصلی")],
    ]
    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="ارز یا مبلغ مورد نظر را بنویسید...",
    )


def collapsed_reply_keyboard() -> ReplyKeyboardMarkup:
    """کیبورد جمع‌شده (مینیمال)"""
    rows = [
        [KeyboardButton("🔼 باز کردن منو"), KeyboardButton("🏠 منوی اصلی")],
        [KeyboardButton("📖 راهنما"), KeyboardButton("📍 آدرس")],
    ]
    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="منو بسته است — برای باز کردن دکمه بالا را بزنید",
    )


def get_user_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    """بر اساس وضعیت کاربر، کیبورد مناسب را برمی‌گرداند"""
    is_full = _user_keyboard_state.get(user_id, True)  # پیش‌فرض کامل
    return full_reply_keyboard() if is_full else collapsed_reply_keyboard()


# مپ متن دکمه → نماد
BUTTON_TEXT_TO_SYMBOL = {
    "₿ بیت‌کوین": "BTC",
    "⟠ اتریوم": "ETH",
    "🟡 بایننس کوین": "BNB",
    "◎ سولانا": "SOL",
    "💧 ریپل": "XRP",
    "🔵 کاردانو": "ADA",
    "🐶 دوج‌کوین": "DOGE",
    "🔷 ترون": "TRX",
    "💎 تون‌کوین": "TON",
    "Ł لایت‌کوین": "LTC",
    "🇺🇸 دلار آمریکا": "USD",
    "🇪🇺 یورو": "EUR",
    "🥇 طلای ۲۴ عیار": "GOLD24",
    "🏅 طلای ۱۸ عیار": "GOLD18",
    "🪙 سکه امام": "SEKKE_EMAM",
    "🪙 سکه تمام بهار آزادی": "SEKKE_BAHAR",
    "🥈 نقره ۹۹۹": "SILVER",
    "🧠 شاخص ترس و طمع": "FEAR_GREED",
}


# ==================== هندلرها ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    _user_keyboard_state[user_id] = True  # منو را کامل باز کن
    await update.message.reply_text(
        "👋 سلام!\n\nاز دکمه‌های پایین صفحه یکی از ارزها رو انتخاب کن،\n"
        "یا مستقیم بنویس (مثل `2 بیت‌کوین` یا `500000 تومان`).\n\n"
        "برای محاسبه سود/ضرر دارایی:\n"
        "`3 میلیون طلا اگر بشه 40 میلیون`\n\n"
        "برای راهنمایی بیشتر دکمه «📖 راهنما» رو بزن.",
        reply_markup=full_reply_keyboard(),
        parse_mode="Markdown",
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    lines = [
        "📖 *راهنمای استفاده از ربات*",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "📈 *مشاهده قیمت لحظه‌ای:*",
        "از دکمه‌های پایین صفحه یکی از ارزها رو انتخاب کن",
        "• قیمت هر ۵ دقیقه خودکار آپدیت میشه",
        "• با دکمه 🔄 هر وقت خواستی قیمت لحظه‌ای بگیر",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "🧮 *محاسبه‌گر ارز به تومان/دلار:*",
        "• `2 بیت‌کوین`",
        "• `0.5 اتریوم`",
        "• `100 ریپل`",
        "• `5 سولانا`",
        "• `2 طلا 24` یا `طلای 18`",
        "• `1 سکه امام`",
        "• `10 نقره`",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "💰 *محاسبه‌گر تومان به ارز مشخص:*",
        "• `500000 تومان بیت‌کوین`",
        "• `1000000 تومان اتریوم`",
        "• `2000000 تومان طلا 24`",
        "• `50000000 تومان سکه امام`",
        "• `3000000 تومان نقره`",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "💎 *تبدیل تومان به همه ارزها:*",
        "فقط عدد و تومان بنویس:",
        "• `100000 تومان`",
        "• `5000000 تومان`",
        "ربات میگه با این مبلغ چقدر از هر ارز میتونی بخری!",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "📊 *ماشین‌حساب سود و ضرر دارایی:*",
        "می‌تونی بگی چقدر از یک ارز داری و قیمت فرضی رو بگی تا سود/ضررت حساب بشه:",
        "",
        "مثال‌ها:",
        "• `3 میلیون طلا اگر بشه 40 میلیون`",
        "• `5000000 نقره اگر بشه 600000`",
        "• `10 میلیون بیت‌کوین اگر بشه 150000`",
        "• `2 میلیون سکه امام اگر بشه 80000000`",
        "",
        "ربات محاسبه می‌کنه:",
        "• الان چقدر از اون ارز داری",
        "• با قیمت جدید ارزش داراییت چقدر می‌شه",
        "• چقدر سود یا ضرر می‌کنی",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "🔽 *منوی جمع‌شونده:*",
        "با دکمه «🔽 بستن منو» کیبورد کوچک می‌شه",
        "با دکمه «🔼 باز کردن منو» دوباره کامل می‌شه",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "📍 *مسیریابی:*",
        "دکمه «📍 آدرس» رو بزن یا کلمه `آدرس` رو بفرست",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "🧠 *شاخص ترس و طمع بازار:*",
        "دکمه «🧠 شاخص ترس و طمع» رو بزن",
        "• 0-24: ترس شدید 😱",
        "• 25-44: ترس 😨",
        "• 45-55: خنثی 😐",
        "• 56-74: طمع 😊",
        "• 75-100: طمع شدید 🤑",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "📌 *دستورها:*",
        "/start یا 🏠 منوی اصلی",
        "/help یا 📖 راهنما",
    ]
    await update.message.reply_text(
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=get_user_keyboard(user_id),
    )


async def show_currency(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    symbol = query.data.split(":")[1]
    chat_id = query.message.chat_id
    active_messages[chat_id] = {"message_id": query.message.message_id, "symbol": symbol, "last_seen": time.time()}
    try:
        await query.edit_message_text(build_price_text(symbol), parse_mode="Markdown", reply_markup=back_keyboard(symbol))
    except BadRequest:
        pass


async def refresh_currency(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("⏳ در حال بروزرسانی...")
    symbol = query.data.split(":")[1]
    chat_id = query.message.chat_id

    loop = asyncio.get_event_loop()
    if CURRENCIES[symbol]["type"] == "crypto" or symbol == "EUR":
        await loop.run_in_executor(None, refresh_all_prices)
    elif symbol == "USD":
        await loop.run_in_executor(None, fetch_usd_to_toman)
    elif CURRENCIES[symbol]["type"] == "gold":
        await loop.run_in_executor(None, fetch_gold_prices)

    active_messages[chat_id] = {"message_id": query.message.message_id, "symbol": symbol, "last_seen": time.time()}
    try:
        await query.edit_message_text(build_price_text(symbol), parse_mode="Markdown", reply_markup=back_keyboard(symbol))
    except BadRequest:
        pass


async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    active_messages.pop(query.message.chat_id, None)
    try:
        await query.edit_message_text(
            "👋 برگشتی به منو.\n\n"
            "از دکمه‌های پایین صفحه یکی از ارزها رو انتخاب کن،\n"
            "یا مستقیم بنویس (مثل `2 بیت‌کوین`).",
            parse_mode="Markdown",
        )
    except BadRequest:
        pass


def parse_toman_all(text: str):
    t = text.strip()
    m = re.match(r'^([\d.,]+)\s+تومان$', t)
    if m:
        try:
            return float(m.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


def parse_calc(text: str):
    t = text.strip()

    toman_pattern1 = re.match(r'^([\d.,]+)\s+تومان\s+(?:به\s+)?(.+)$', t)
    toman_pattern2 = re.match(r'^(.+?)\s+([\d.,]+)\s+تومان$', t)

    if toman_pattern1:
        amount_str = toman_pattern1.group(1)
        cur_str = toman_pattern1.group(2).strip().lower()
        try:
            amount = float(amount_str.replace(",", ""))
        except ValueError:
            return None
        symbol = CURRENCY_ALIASES.get(cur_str)
        if not symbol:
            return None
        return amount, symbol, True

    if toman_pattern2:
        cur_str = toman_pattern2.group(1).strip().lower()
        amount_str = toman_pattern2.group(2)
        try:
            amount = float(amount_str.replace(",", ""))
        except ValueError:
            return None
        symbol = CURRENCY_ALIASES.get(cur_str)
        if not symbol:
            return None
        return amount, symbol, True

    m = re.match(r'^([\d.,]+)\s+(.+)$', t)
    if m:
        amount_str, cur_str = m.group(1), m.group(2).strip().lower()
    else:
        m = re.match(r'^(.+?)\s+([\d.,]+)$', t)
        if m:
            cur_str, amount_str = m.group(1).strip().lower(), m.group(2)
        else:
            return None

    try:
        amount = float(amount_str.replace(",", ""))
    except ValueError:
        return None
    symbol = CURRENCY_ALIASES.get(cur_str)
    if not symbol:
        return None
    return amount, symbol, False


def parse_profit_loss(text: str):
    """
    پارس کردن جملات سود/ضرر
    مثال‌های پشتیبانی‌شده:
    - 3 میلیون طلا اگر بشه 40 میلیون
    - 5000000 نقره اگر بشه 600000
    - 10 میلیون بیت‌کوین اگر بشه 150000
    - دارایی 3 میلیون طلا اگر 40 میلیون
    """
    t = text.strip().replace("،", "").replace(",", "")

    # الگوهای مختلف
    patterns = [
        # 3 میلیون طلا اگر بشه 40 میلیون
        r'(?:دارایی\s+)?([\d.]+)\s*(میلیون|میلیارد|هزار)?\s*(?:تومان\s+)?(.+?)\s+اگر\s+(?:بشه|بشود|شود|برسه به|برسد به)\s+([\d.]+)\s*(میلیون|میلیارد|هزار)?',
        # 3 میلیون طلا اگر 40 میلیون
        r'(?:دارایی\s+)?([\d.]+)\s*(میلیون|میلیارد|هزار)?\s*(?:تومان\s+)?(.+?)\s+اگر\s+([\d.]+)\s*(میلیون|میلیارد|هزار)?',
    ]

    def to_number(num_str, unit):
        try:
            n = float(num_str)
        except ValueError:
            return None
        if unit == "میلیون":
            return n * 1_000_000
        elif unit == "میلیارد":
            return n * 1_000_000_000
        elif unit == "هزار":
            return n * 1_000
        return n

    for pat in patterns:
        m = re.search(pat, t, re.IGNORECASE)
        if m:
            groups = m.groups()
            amount = to_number(groups[0], groups[1])
            cur_str = groups[2].strip().lower()
            target = to_number(groups[3], groups[4] if len(groups) > 4 else None)

            if amount is None or target is None:
                continue

            symbol = CURRENCY_ALIASES.get(cur_str)
            if not symbol:
                # تلاش برای پیدا کردن نزدیک‌ترین
                for alias, sym in CURRENCY_ALIASES.items():
                    if alias in cur_str or cur_str in alias:
                        symbol = sym
                        break
            if symbol:
                return amount, symbol, target

    return None


def get_current_unit_price(symbol: str):
    """قیمت فعلی یک واحد از نماد را به تومان برمی‌گرداند"""
    info = CURRENCIES.get(symbol)
    if not info:
        return None

    if symbol in ("GOLD24", "GOLD18"):
        key = "gold24" if symbol == "GOLD24" else "gold18"
        return get_gold_price(key)
    if symbol in ("SEKKE_EMAM", "SEKKE_BAHAR"):
        key = "sekke_emam" if symbol == "SEKKE_EMAM" else "sekke_bahar"
        return get_gold_price(key)
    if symbol == "SILVER":
        return get_gold_price("silver")
    if symbol == "USD":
        return get_usd_to_toman()
    if symbol == "EUR":
        usd = get_price_usd("EUR")
        if usd:
            return usd * get_usd_to_toman()
        return None
    if info["type"] == "crypto":
        usd = get_price_usd(symbol)
        if usd:
            return usd * get_usd_to_toman()
    return None


def build_profit_loss_message(toman_amount: float, symbol: str, target_price: float) -> str:
    info = CURRENCIES[symbol]
    current_price = get_current_unit_price(symbol)

    if current_price is None or current_price <= 0:
        return "❌ خطا در دریافت قیمت فعلی. لطفاً چند لحظه بعد دوباره امتحان کن."

    # مقدار واحدی که کاربر دارد
    quantity = toman_amount / current_price

    # ارزش جدید
    new_value = quantity * target_price
    profit = new_value - toman_amount
    percent = (profit / toman_amount) * 100 if toman_amount > 0 else 0

    unit = "گرم" if symbol in ("GOLD24", "GOLD18", "SILVER") else ("عدد" if symbol in ("SEKKE_EMAM", "SEKKE_BAHAR") else "واحد")

    if profit > 0:
        result_emoji = "📈"
        result_text = "سود"
        color = "🟢"
    elif profit < 0:
        result_emoji = "📉"
        result_text = "ضرر"
        color = "🔴"
    else:
        result_emoji = "⚖️"
        result_text = "بدون تغییر"
        color = "⚪️"

    lines = [
        f"{result_emoji} *محاسبه سود و ضرر {info['name']}*",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        f"💰 سرمایه فعلی شما: `{fmt_toman(toman_amount)}` تومان",
        f"📦 مقدار دارایی: `{quantity:.6f}` {unit}",
        "",
        f"📌 قیمت فعلی هر {unit}: `{fmt_toman(current_price)}` تومان",
        f"🎯 قیمت فرضی هر {unit}: `{fmt_toman(target_price)}` تومان",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        f"💵 ارزش جدید دارایی: `{fmt_toman(new_value)}` تومان",
        f"{color} {result_text}: `{fmt_toman(abs(profit))}` تومان ({percent:+.2f}%)",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "_⚠️ این محاسبه صرفاً آموزشی است و توصیه مالی نیست._",
        "",
        "یار همیشگی شما ، کافی نت خوشبخت",
    ]
    return "\n".join(lines)


def build_all_currencies_msg1(toman_amount: float) -> str:
    lines = ["💰 *با {:,.0f} تومان میتونی بخری:*".format(toman_amount), ""]
    lines.append("〰️〰️〰️〰️〰️〰️〰️〰️〰️")
    lines.append("")
    lines.append("💵 *ارزهای فیات:*")

    usd_rate = get_usd_to_toman()
    if usd_rate:
        lines.append("🇺🇸 دلار: `{:.4f}` USD".format(toman_amount / usd_rate))

    eur_price = _price_cache.get("eur")
    if eur_price:
        eur_toman = eur_price * usd_rate
        lines.append("🇪🇺 یورو: `{:.4f}` EUR".format(toman_amount / eur_toman))

    lines.append("")
    lines.append("〰️〰️〰️〰️〰️〰️〰️〰️〰️")
    lines.append("")
    lines.append("🥇 *طلا و سکه و نقره:*")

    gold_items = [
        ("gold24",      "🥇 طلای ۲۴ عیار", "گرم"),
        ("gold18",      "🏅 طلای ۱۸ عیار", "گرم"),
        ("sekke_emam",  "🪙 سکه امامی",     "عدد"),
        ("sekke_bahar", "🪙 سکه بهار آزادی","عدد"),
        ("silver",      "🥈 نقره ۹۹۹",      "گرم"),
    ]
    for key, label, unit in gold_items:
        price = get_gold_price(key)
        if price:
            lines.append("{}: `{:.6f}` {}".format(label, toman_amount / price, unit))

    return "\n".join(lines)


def build_all_currencies_msg2(toman_amount: float) -> str:
    usd_rate = get_usd_to_toman()
    lines = ["₿ *رمزارزها:*", ""]

    crypto_symbols = ["BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "DOGE", "TRX", "TON", "LTC"]
    for sym in crypto_symbols:
        info = CURRENCIES[sym]
        price_usd = _price_cache.get(info["gecko_id"])
        if price_usd and usd_rate:
            price_toman = price_usd * usd_rate
            amount = toman_amount / price_toman
            if amount >= 1:
                lines.append("{} {}: `{:.4f}`".format(info["emoji"], info["name"], amount))
            else:
                lines.append("{} {}: `{:.8f}`".format(info["emoji"], info["name"], amount))

    return "\n".join(lines)


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    chat_id = update.message.chat_id
    user_id = update.effective_user.id

    # ---------- مدیریت منوی جمع‌شونده ----------
    if text in ("🔽 بستن منو", "بستن منو"):
        _user_keyboard_state[user_id] = False
        await update.message.reply_text(
            "🔽 منو بسته شد.\nبرای باز کردن دوباره دکمه «🔼 باز کردن منو» را بزنید.",
            reply_markup=collapsed_reply_keyboard(),
        )
        return

    if text in ("🔼 باز کردن منو", "باز کردن منو"):
        _user_keyboard_state[user_id] = True
        await update.message.reply_text(
            "🔼 منو باز شد.",
            reply_markup=full_reply_keyboard(),
        )
        return

    # ---------- دکمه‌های کیبورد ثابت ----------
    if text in ("📖 راهنما", "راهنما"):
        await help_command(update, context)
        return

    if text in ("🏠 منوی اصلی", "منوی اصلی"):
        _user_keyboard_state[user_id] = True
        await update.message.reply_text(
            "👋 سلام!\n\nاز دکمه‌های پایین صفحه یکی از ارزها رو انتخاب کن،\n"
            "یا مستقیم بنویس (مثل `2 بیت‌کوین` یا `500000 تومان`).\n\n"
            "برای محاسبه سود/ضرر:\n`3 میلیون طلا اگر بشه 40 میلیون`",
            reply_markup=full_reply_keyboard(),
            parse_mode="Markdown",
        )
        return

    if text in ("📍 آدرس", "آدرس") or text.lower() == "آدرس":
        msg = "[\U0001f5fa مسیریابی با نشان](https://nshn.ir/d1sb1VKlWJJNOT)"
        await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
        return

    # کلیک روی دکمه‌های ارز
    if text in BUTTON_TEXT_TO_SYMBOL:
        symbol = BUTTON_TEXT_TO_SYMBOL[text]
        sent = await update.message.reply_text(
            build_price_text(symbol),
            parse_mode="Markdown",
            reply_markup=back_keyboard(symbol),
        )
        active_messages[chat_id] = {
            "message_id": sent.message_id,
            "symbol": symbol,
            "last_seen": time.time(),
        }
        return

    # ---------- ماشین‌حساب سود/ضرر ----------
    pl_result = parse_profit_loss(text)
    if pl_result:
        amount, symbol, target = pl_result
        msg = build_profit_loss_message(amount, symbol, target)
        await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
        return

    # ---------- محاسبات متنی ----------
    toman_all = parse_toman_all(text)
    if toman_all is not None:
        msg1 = build_all_currencies_msg1(toman_all)
        msg2 = build_all_currencies_msg2(toman_all)
        await update.message.reply_text(msg1, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
        await update.message.reply_text(msg2, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
        return

    result = parse_calc(text)
    if not result:
        error_msg = (
            "❓ *متوجه نشدم!*\n\n"
            + "برای محاسبه می‌تونی بنویسی:\n"
            + "• `2 بیت‌کوین`\n"
            + "• `100 ریپل`\n"
            + "• `500000 تومان اتریوم`\n"
            + "• `2000000 تومان طلا 24`\n"
            + "• `10 نقره`\n\n"
            + "📊 *برای سود/ضرر:*\n"
            + "• `3 میلیون طلا اگر بشه 40 میلیون`\n"
            + "• `5 میلیون نقره اگر بشه 600000`\n\n"
            + "یا از دکمه‌های پایین صفحه استفاده کن 👇"
        )
        await update.message.reply_text(
            error_msg,
            parse_mode="Markdown",
            reply_markup=get_user_keyboard(user_id),
        )
        return

    amount, symbol, is_toman = result
    info = CURRENCIES[symbol]

    if is_toman:
        toman_amount = amount

        if symbol in ("GOLD24", "GOLD18", "SEKKE_EMAM", "SEKKE_BAHAR", "SILVER"):
            key_map = {
                "GOLD24": "gold24", "GOLD18": "gold18",
                "SEKKE_EMAM": "sekke_emam", "SEKKE_BAHAR": "sekke_bahar",
                "SILVER": "silver"
            }
            key = key_map[symbol]
            price = get_gold_price(key)
            if price is None:
                await update.message.reply_text("❌ خطا در دریافت قیمت، دوباره امتحان کن.")
                return
            unit = "گرم" if symbol in ("GOLD24", "GOLD18", "SILVER") else "عدد"
            qty = toman_amount / price
            msg = (
                info["emoji"] + " *" + "{:,.0f}".format(toman_amount) + " تومان*\n\n"
                + "🔸 معادل: `" + "{:.4f}".format(qty) + "` " + unit + " " + info["name"] + "\n\n"
                + "_قیمت هر " + unit + ": " + fmt_toman(price) + " تومان_"
            )
            await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
            return

        if symbol == "USD":
            usd_amount = toman_amount / get_usd_to_toman()
            msg = (
                "🇺🇸 *" + "{:,.0f}".format(toman_amount) + " تومان*\n\n"
                + "💵 معادل: `" + "{:.2f}".format(usd_amount) + "` دلار\n\n"
                + "_نرخ دلار: " + fmt_toman(get_usd_to_toman()) + " تومان_"
            )
            await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
            return

        usd_price = get_price_usd(symbol)
        if usd_price is None:
            await update.message.reply_text("❌ خطا در دریافت قیمت، دوباره امتحان کن.")
            return
        price_in_toman = usd_price * get_usd_to_toman()
        coin_amount = toman_amount / price_in_toman
        msg = (
            info["emoji"] + " *" + "{:,.0f}".format(toman_amount) + " تومان*\n\n"
            + "🔸 معادل: `" + "{:.6f}".format(coin_amount) + "` " + info["name"] + " (" + symbol + ")\n"
            + "💵 یا: `" + "{:.4f}".format(toman_amount / get_usd_to_toman()) + "` دلار\n\n"
            + "_قیمت هر " + symbol + ": " + fmt_toman(price_in_toman) + " تومان_"
        )
        await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
        return

    # حالت عادی: مقدار ارز → تومان
    if symbol in ("GOLD24", "GOLD18", "SEKKE_EMAM", "SEKKE_BAHAR", "SILVER"):
        key_map = {
            "GOLD24": ("gold24", "گرم"),
            "GOLD18": ("gold18", "گرم"),
            "SEKKE_EMAM": ("sekke_emam", "عدد"),
            "SEKKE_BAHAR": ("sekke_bahar", "عدد"),
            "SILVER": ("silver", "گرم"),
        }
        key, unit = key_map[symbol]
        price = get_gold_price(key)
        if price is None:
            await update.message.reply_text("❌ خطا در دریافت قیمت طلا/سکه/نقره، دوباره امتحان کن.")
            return
        total_toman = price * amount
        msg = (
            info["emoji"] + " *" + "{:g}".format(amount) + " " + unit + " " + info["name"] + "*\n\n"
            + "🟢 معادل تومان: `" + "{:,.0f}".format(total_toman) + "` تومان\n\n"
            + "_قیمت هر " + unit + ": " + fmt_toman(price) + " تومان_"
        )
        await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
        return

    usd_price = get_price_usd(symbol)
    if usd_price is None:
        await update.message.reply_text("❌ خطا در دریافت قیمت، دوباره امتحان کن.")
        return
    total_usd = usd_price * amount
    total_toman = total_usd * get_usd_to_toman()
    msg = (
        info["emoji"] + " *" + "{:g}".format(amount) + " " + info["name"] + " (" + symbol + ")*\n\n"
        + "💵 معادل دلار: `" + "{:,.2f}".format(total_usd) + "` USD\n"
        + "🟢 معادل تومان: `" + "{:,.0f}".format(total_toman) + "` تومان\n\n"
        + "_قیمت هر واحد: " + fmt(usd_price) + " دلار_"
    )
    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))


# ==================== آپدیت خودکار ====================

async def auto_update_job(context: ContextTypes.DEFAULT_TYPE):
    to_remove = []
    now = time.time()
    for chat_id, info in list(active_messages.items()):
        if now - info.get("last_seen", now) > INACTIVE_TIMEOUT:
            to_remove.append(chat_id)
            logger.info("کاربر {} به دلیل عدم فعالیت از آپدیت حذف شد".format(chat_id))
            continue
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=info["message_id"],
                text=build_price_text(info["symbol"]),
                parse_mode="Markdown",
                reply_markup=back_keyboard(info["symbol"])
            )
        except BadRequest as e:
            if "Message is not modified" not in str(e):
                to_remove.append(chat_id)
        except Exception:
            to_remove.append(chat_id)
        await asyncio.sleep(0.05)
    for chat_id in to_remove:
        active_messages.pop(chat_id, None)


async def refresh_prices_job(context: ContextTypes.DEFAULT_TYPE):
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, refresh_all_prices)


async def update_toman_rate_job(context: ContextTypes.DEFAULT_TYPE):
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, fetch_usd_to_toman)


async def update_gold_prices_job(context: ContextTypes.DEFAULT_TYPE):
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, fetch_gold_prices)


async def update_fear_greed_job(context: ContextTypes.DEFAULT_TYPE):
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, fetch_fear_greed)


# ==================== اجرا ====================

def main():
    if not BOT_TOKEN:
        logger.error("❌ متغیر BOT_TOKEN تنظیم نشده! در Variables اضافه کن.")
        return

    fetch_usd_to_toman()
    refresh_all_prices()
    fetch_gold_prices()
    fetch_fear_greed()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(show_currency, pattern=r"^show:"))
    app.add_handler(CallbackQueryHandler(refresh_currency, pattern=r"^refresh:"))
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern=r"^back_to_menu$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    app.job_queue.run_repeating(auto_update_job, interval=AUTO_UPDATE_INTERVAL, first=5)
    app.job_queue.run_repeating(refresh_prices_job, interval=30, first=15)
    app.job_queue.run_repeating(update_toman_rate_job, interval=60, first=10)
    app.job_queue.run_repeating(update_gold_prices_job, interval=300, first=20)
    app.job_queue.run_repeating(update_fear_greed_job, interval=3600, first=30)

    logger.info("ربات شروع به کار کرد ✅")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
