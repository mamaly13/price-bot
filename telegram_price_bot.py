"""
ربات تلگرام - قیمت لحظه‌ای ارز و رمزارز + نقره + ماشین‌حساب سود/ضرر قدم‌به‌قدم
نسخه بهبودیافته (با منوی جمع‌شونده + ConversationHandler)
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
    ConversationHandler,
)
from telegram.error import BadRequest

# ==================== تنظیمات ====================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
AUTO_UPDATE_INTERVAL = 300

_usd_toman_cache: float = 90000
_price_cache: dict = {}
_change_cache: dict = {}

_gold_cache: dict = {
    "gold24": None,
    "gold18": None,
    "sekke_emam": None,
    "sekke_bahar": None,
    "silver": None,
}

_last_update_time: dict = {
    "prices": 0.0,
    "toman": 0.0,
    "gold": 0.0,
}

_fear_greed_cache: dict = {
    "value": None,
    "label": None,
    "updated": 0.0,
}

_user_keyboard_state: dict = {}

# حالت‌های مکالمه ماشین‌حساب
WAITING_ASSET, WAITING_TARGET = range(2)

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
    "btc": "BTC", "بیت کوین": "BTC", "بیت‌کوین": "BTC", "بیتکوین": "BTC", "bitcoin": "BTC",
    "eth": "ETH", "اتریوم": "ETH", "اتریم": "ETH", "ethereum": "ETH",
    "bnb": "BNB", "بایننس": "BNB", "بایننس کوین": "BNB", "بایننس‌کوین": "BNB",
    "sol": "SOL", "سولانا": "SOL", "solana": "SOL",
    "xrp": "XRP", "ریپل": "XRP", "ripple": "XRP",
    "ada": "ADA", "کاردانو": "ADA", "cardano": "ADA",
    "doge": "DOGE", "دوج": "DOGE", "دوج کوین": "DOGE", "دوج‌کوین": "DOGE", "دوجکوین": "DOGE",
    "trx": "TRX", "ترون": "TRX", "tron": "TRX",
    "ton": "TON", "تون": "TON", "تون کوین": "TON", "تون‌کوین": "TON", "تونکوین": "TON",
    "ltc": "LTC", "لایت کوین": "LTC", "لایت‌کوین": "LTC", "لایتکوین": "LTC", "litecoin": "LTC",
    "usd": "USD", "دلار": "USD", "dollar": "USD",
    "eur": "EUR", "یورو": "EUR", "euro": "EUR",
    "gold24": "GOLD24", "طلا 24": "GOLD24", "طلای 24": "GOLD24", "طلا24": "GOLD24", "طلا": "GOLD24",
    "طلای ۲۴": "GOLD24", "طلا ۲۴": "GOLD24",
    "gold18": "GOLD18", "طلا 18": "GOLD18", "طلای 18": "GOLD18", "طلا18": "GOLD18",
    "طلای ۱۸": "GOLD18", "طلا ۱۸": "GOLD18",
    "sekke_emam": "SEKKE_EMAM", "سکه امام": "SEKKE_EMAM", "سکه‌امام": "SEKKE_EMAM", "سکه امامی": "SEKKE_EMAM",
    "sekke_bahar": "SEKKE_BAHAR", "سکه بهار": "SEKKE_BAHAR", "سکه تمام": "SEKKE_BAHAR",
    "بهار آزادی": "SEKKE_BAHAR", "سکه": "SEKKE_BAHAR",
    "silver": "SILVER", "نقره": "SILVER", "نقره 999": "SILVER", "نقره ۹۹۹": "SILVER",
    "نقره999": "SILVER", "نقره‌۹۹۹": "SILVER",
}

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)
active_messages: dict = {}
INACTIVE_TIMEOUT = 600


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
    value = _fear_greed_cache.get("value")
    if value is None:
        return ""
    if value <= 24:
        emoji, fa_label = "😱", "ترس شدید"
    elif value <= 44:
        emoji, fa_label = "😨", "ترس"
    elif value <= 55:
        emoji, fa_label = "😐", "خنثی"
    elif value <= 74:
        emoji, fa_label = "😊", "طمع"
    else:
        emoji, fa_label = "🤑", "طمع شدید"
    return "{} شاخص ترس و طمع: *{}/100* — {}".format(emoji, value, fa_label)


def fetch_gold_prices() -> dict:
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
        return True
    except Exception as e:
        logger.warning("خطا در دریافت BNB از OKX: {}".format(e))
        return False


def refresh_all_prices_coingecko() -> bool:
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
        _last_update_time["prices"] = time.time()
    except Exception as e:
        logger.error("خطا در CoinGecko: {}".format(e))
        return False

    try:
        r_ex = requests.get("https://api.exchangerate-api.com/v4/latest/USD", timeout=8)
        r_ex.raise_for_status()
        rate = r_ex.json()["rates"].get("EUR")
        if rate:
            _price_cache["eur"] = 1.0 / rate
    except Exception as e:
        logger.error("خطا در دریافت یورو: {}".format(e))
    return True


def refresh_all_prices():
    if not refresh_all_prices_kraken():
        refresh_all_prices_coingecko()
    fetch_bnb_price()
    if "eur" not in _price_cache or _price_cache.get("eur") is None:
        try:
            r_ex = requests.get("https://api.exchangerate-api.com/v4/latest/USD", timeout=8)
            r_ex.raise_for_status()
            rate = r_ex.json()["rates"].get("EUR")
            if rate:
                _price_cache["eur"] = 1.0 / rate
        except Exception:
            pass


def get_price_usd(symbol: str):
    info = CURRENCIES[symbol]
    if symbol == "USD":
        return 1.0
    elif symbol == "EUR":
        return _price_cache.get("eur")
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
        return usd * get_usd_to_toman() if usd else None
    if info["type"] == "crypto":
        usd = get_price_usd(symbol)
        return usd * get_usd_to_toman() if usd else None
    return None


def build_price_text(symbol: str) -> str:
    info = CURRENCIES[symbol]
    ts = get_timestamp()

    if symbol in ("GOLD24", "GOLD18", "SILVER"):
        key = {"GOLD24": "gold24", "GOLD18": "gold18", "SILVER": "silver"}[symbol]
        price = get_gold_price(key)
        if price is None:
            return info["emoji"] + " *" + info["name"] + "*\n\n❌ خطا در دریافت قیمت"
        stale = get_stale_label("gold", 600)
        unit = "هر گرم"
        return (
            f"{info['emoji']} *{info['name']}* ({unit})\n\n"
            f"🟢 قیمت: `{fmt_toman(price)}` تومان{stale}\n\n"
            f"{ts}\n\n"
            "یار همیشگی شما ، کافی نت خوشبخت"
        )

    if symbol in ("SEKKE_EMAM", "SEKKE_BAHAR"):
        key = "sekke_emam" if symbol == "SEKKE_EMAM" else "sekke_bahar"
        price = get_gold_price(key)
        if price is None:
            return info["emoji"] + " *" + info["name"] + "*\n\n❌ خطا در دریافت قیمت"
        stale = get_stale_label("gold", 600)
        return (
            f"{info['emoji']} *{info['name']}*\n\n"
            f"🟢 قیمت: `{fmt_toman(price)}` تومان{stale}\n\n"
            f"{ts}\n\n"
            "یار همیشگی شما ، کافی نت خوشبخت"
        )

    if symbol == "FEAR_GREED":
        value = _fear_greed_cache.get("value")
        if value is None:
            return "🧠 *شاخص ترس و طمع*\n\n❌ خطا در دریافت داده"
        if value <= 24:
            emoji_fg, fa_label, bar = "😱", "ترس شدید", "🟥🟥🟥🟥🟥"
        elif value <= 44:
            emoji_fg, fa_label, bar = "😨", "ترس", "🟧🟧🟧🟧⬜"
        elif value <= 55:
            emoji_fg, fa_label, bar = "😐", "خنثی", "🟨🟨🟨⬜⬜"
        elif value <= 74:
            emoji_fg, fa_label, bar = "😊", "طمع", "🟩🟩🟩🟩⬜"
        else:
            emoji_fg, fa_label, bar = "🤑", "طمع شدید", "🟩🟩🟩🟩🟩"
        return (
            "🧠 *شاخص ترس و طمع بازار کریپتو*\n\n"
            f"{emoji_fg} وضعیت: *{fa_label}*\n"
            f"📊 امتیاز: *{value}/100*\n"
            f"نمودار: {bar}\n\n"
            "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n"
            "📖 *راهنمای تفسیر:*\n"
            "😱 0-24: ترس شدید — احتمال کف قیمتی\n"
            "😨 25-44: ترس — فرصت خرید احتمالی\n"
            "😐 45-55: خنثی — بازار بلاتکلیف\n"
            "😊 56-74: طمع — احتیاط در خرید\n"
            "🤑 75-100: طمع شدید — احتمال سقف قیمتی\n\n"
            f"{ts}\n\n"
            "_⚠️ این شاخص آموزشیه، نه توصیه مالی_\n\n"
            "یار همیشگی شما ، کافی نت خوشبخت"
        )

    usd_price = get_price_usd(symbol)
    if usd_price is None:
        return f"{info['emoji']} *{info['name']} ({symbol})*\n\n❌ خطا در دریافت قیمت"
    toman = usd_price * get_usd_to_toman()

    if symbol == "USD":
        stale = get_stale_label("toman", 120)
        return (
            "🇺🇸 *دلار آمریکا (USD)*\n\n"
            f"💵 قیمت: `{fmt_toman(get_usd_to_toman())}` تومان{stale}\n\n"
            f"{ts}\n\n"
            "یار همیشگی شما ، کافی نت خوشبخت"
        )

    if symbol == "EUR":
        change_str = get_change_str("eur")
        stale = get_stale_label("prices", 90)
        return (
            "🇪🇺 *یورو (EUR)*\n\n"
            f"💵 به دلار: `{fmt(usd_price)}` USD{stale}\n"
            f"🟢 به تومان: `{fmt_toman(toman)}` تومان\n"
            + (change_str + "\n" if change_str else "")
            + f"\n{ts}\n\n"
            "یار همیشگی شما ، کافی نت خوشبخت"
        )

    gecko_id = info["gecko_id"]
    change_str = get_change_str(gecko_id)
    trend_text = get_trend_prediction(gecko_id)
    stale = get_stale_label("prices", 90)
    fear_greed = get_fear_greed_text()

    return (
        f"{info['emoji']} *{info['name']} ({symbol})*\n\n"
        f"💵 به دلار: `{fmt(usd_price)}` USD{stale}\n"
        f"🟢 به تومان: `{fmt_toman(toman)}` تومان\n"
        + (change_str + "\n" if change_str else "")
        + "\n〰️〰️〰️〰️〰️〰️〰️〰️〰️\n"
        + "📊 *تحلیل روند:*\n"
        + trend_text + "\n"
        + ("\n" + fear_greed + "\n" if fear_greed else "")
        + "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n\n"
        + f"{ts}\n\n"
        + "یار همیشگی شما ، کافی نت خوشبخت"
    )


# ==================== پارس اعداد فارسی ====================

def parse_amount(text: str):
    """
    تبدیل متن عددی به عدد (پشتیبانی از میلیون، میلیارد، هزار + تومان/دلار)
    خروجی: (مقدار به تومان, واحد اصلی)
    """
    t = text.strip().replace(",", "").replace("،", "").replace("٬", "")
    t = t.replace("تومن", "تومان").replace("تومانی", "تومان")

    is_dollar = False
    if "دلار" in t or "dollar" in t.lower() or "usd" in t.lower():
        is_dollar = True
        t = re.sub(r'(دلار|dollar|usd)', '', t, flags=re.IGNORECASE).strip()

    # حذف کلمه تومان اگر وجود داشت
    t = re.sub(r'تومان', '', t).strip()

    m = re.match(r'^([\d.]+)\s*(میلیون|میلیارد|هزار|م|ه)?$', t)
    if not m:
        # فقط عدد
        try:
            val = float(t)
            if is_dollar:
                return val * get_usd_to_toman(), "dollar"
            return val, "toman"
        except ValueError:
            return None, None

    num = float(m.group(1))
    unit = m.group(2) or ""

    if unit in ("میلیون", "م"):
        num *= 1_000_000
    elif unit == "میلیارد":
        num *= 1_000_000_000
    elif unit in ("هزار", "ه"):
        num *= 1_000

    if is_dollar:
        return num * get_usd_to_toman(), "dollar"
    return num, "toman"


def parse_asset_input(text: str):
    """
    پارس ورودی دارایی: مثلا «۳ میلیون طلا» یا «۰.۰۵ بیت‌کوین» یا «۵ میلیون نقره»
    خروجی: (مبلغ به تومان, نماد)
    """
    t = text.strip()

    # حالت ۱: عدد + واحد + ارز
    m = re.match(r'^([\d.,]+)\s*(میلیون|میلیارد|هزار|م|ه)?\s*(?:تومان\s+)?(.+)$', t)
    if m:
        num_str = m.group(1).replace(",", "")
        unit = m.group(2) or ""
        cur_str = m.group(3).strip().lower()

        try:
            amount = float(num_str)
        except ValueError:
            return None, None

        if unit in ("میلیون", "م"):
            amount *= 1_000_000
        elif unit == "میلیارد":
            amount *= 1_000_000_000
        elif unit in ("هزار", "ه"):
            amount *= 1_000

        symbol = CURRENCY_ALIASES.get(cur_str)
        if not symbol:
            for alias, sym in CURRENCY_ALIASES.items():
                if alias in cur_str or cur_str in alias:
                    symbol = sym
                    break
        if symbol and symbol != "FEAR_GREED":
            return amount, symbol

    # حالت ۲: ارز + عدد
    m2 = re.match(r'^(.+?)\s+([\d.,]+)\s*(میلیون|میلیارد|هزار|م|ه)?$', t)
    if m2:
        cur_str = m2.group(1).strip().lower()
        num_str = m2.group(2).replace(",", "")
        unit = m2.group(3) or ""
        try:
            amount = float(num_str)
        except ValueError:
            return None, None
        if unit in ("میلیون", "م"):
            amount *= 1_000_000
        elif unit == "میلیارد":
            amount *= 1_000_000_000
        elif unit in ("هزار", "ه"):
            amount *= 1_000

        symbol = CURRENCY_ALIASES.get(cur_str)
        if symbol and symbol != "FEAR_GREED":
            return amount, symbol

    return None, None


# ==================== کیبوردها ====================

def full_reply_keyboard() -> ReplyKeyboardMarkup:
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
        [KeyboardButton("📊 ماشین حساب سود و ضرر")],
        [KeyboardButton("📍 آدرس"), KeyboardButton("📖 راهنما")],
        [KeyboardButton("🔽 بستن منو"), KeyboardButton("🏠 منوی اصلی")],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True,
                               input_field_placeholder="ارز یا مبلغ مورد نظر را بنویسید...")


def collapsed_reply_keyboard() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton("🔼 باز کردن منو"), KeyboardButton("🏠 منوی اصلی")],
        [KeyboardButton("📊 ماشین حساب سود و ضرر"), KeyboardButton("📖 راهنما")],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True,
                               input_field_placeholder="منو بسته است")


def get_user_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    is_full = _user_keyboard_state.get(user_id, True)
    return full_reply_keyboard() if is_full else collapsed_reply_keyboard()


def cancel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[KeyboardButton("❌ انصراف")]],
        resize_keyboard=True,
        one_time_keyboard=True
    )


BUTTON_TEXT_TO_SYMBOL = {
    "₿ بیت‌کوین": "BTC", "⟠ اتریوم": "ETH", "🟡 بایننس کوین": "BNB",
    "◎ سولانا": "SOL", "💧 ریپل": "XRP", "🔵 کاردانو": "ADA",
    "🐶 دوج‌کوین": "DOGE", "🔷 ترون": "TRX", "💎 تون‌کوین": "TON",
    "Ł لایت‌کوین": "LTC", "🇺🇸 دلار آمریکا": "USD", "🇪🇺 یورو": "EUR",
    "🥇 طلای ۲۴ عیار": "GOLD24", "🏅 طلای ۱۸ عیار": "GOLD18",
    "🪙 سکه امام": "SEKKE_EMAM", "🪙 سکه تمام بهار آزادی": "SEKKE_BAHAR",
    "🥈 نقره ۹۹۹": "SILVER", "🧠 شاخص ترس و طمع": "FEAR_GREED",
}


# ==================== ماشین‌حساب سود/ضرر (Conversation) ====================

async def profit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """شروع ماشین‌حساب"""
    await update.message.reply_text(
        "📊 *ماشین حساب سود و ضرر*\n\n"
        "چقدر از چه ارزی داری؟\n\n"
        "مثال‌ها:\n"
        "• `۳ میلیون طلا`\n"
        "• `۵ میلیون نقره`\n"
        "• `۰.۰۵ بیت‌کوین`\n"
        "• `۲ میلیون سکه امام`\n"
        "• `۱۰ میلیون تومان اتریوم`\n\n"
        "برای انصراف دکمه «❌ انصراف» را بزن.",
        parse_mode="Markdown",
        reply_markup=cancel_keyboard()
    )
    return WAITING_ASSET


async def profit_asset_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دریافت دارایی کاربر"""
    text = update.message.text.strip()

    if text in ("❌ انصراف", "انصراف"):
        await update.message.reply_text(
            "عملیات لغو شد.",
            reply_markup=get_user_keyboard(update.effective_user.id)
        )
        return ConversationHandler.END

    amount, symbol = parse_asset_input(text)
    if amount is None or symbol is None:
        await update.message.reply_text(
            "متوجه نشدم 😕\n\n"
            "لطفاً اینطوری بنویس:\n"
            "• `۳ میلیون طلا`\n"
            "• `۵ میلیون نقره`\n"
            "• `۰.۰۱ بیت‌کوین`\n\n"
            "یا «❌ انصراف» را بزن.",
            parse_mode="Markdown",
            reply_markup=cancel_keyboard()
        )
        return WAITING_ASSET

    context.user_data["pl_amount"] = amount
    context.user_data["pl_symbol"] = symbol

    info = CURRENCIES[symbol]
    current_price = get_current_unit_price(symbol)
    price_text = f"`{fmt_toman(current_price)}` تومان" if current_price else "نامشخص"

    await update.message.reply_text(
        f"✅ ثبت شد: *{fmt_toman(amount)} تومان {info['name']}*\n"
        f"قیمت فعلی هر واحد: {price_text}\n\n"
        "حالا قیمت هدف رو بگو (هر واحد چند بشه؟)\n\n"
        "مثال‌ها:\n"
        "• `۴۰ میلیون`\n"
        "• `۴۰۰۰۰۰۰۰`\n"
        "• `۴۰ میلیون تومان`\n"
        "• `۱۵۰۰۰۰ دلار`\n"
        "• `۴ دلار`\n\n"
        "برای انصراف «❌ انصراف» را بزن.",
        parse_mode="Markdown",
        reply_markup=cancel_keyboard()
    )
    return WAITING_TARGET


async def profit_target_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دریافت قیمت هدف و محاسبه نهایی"""
    text = update.message.text.strip()
    user_id = update.effective_user.id

    if text in ("❌ انصراف", "انصراف"):
        await update.message.reply_text(
            "عملیات لغو شد.",
            reply_markup=get_user_keyboard(user_id)
        )
        return ConversationHandler.END

    target_toman, _ = parse_amount(text)
    if target_toman is None or target_toman <= 0:
        await update.message.reply_text(
            "قیمت هدف رو درست متوجه نشدم 😕\n\n"
            "مثال‌های درست:\n"
            "• `۴۰ میلیون`\n"
            "• `۴۰۰۰۰۰۰۰`\n"
            "• `۱۵۰۰۰۰ دلار`\n"
            "• `۴ دلار`\n\n"
            "دوباره بنویس یا «❌ انصراف» را بزن.",
            parse_mode="Markdown",
            reply_markup=cancel_keyboard()
        )
        return WAITING_TARGET

    amount = context.user_data.get("pl_amount")
    symbol = context.user_data.get("pl_symbol")

    if not amount or not symbol:
        await update.message.reply_text(
            "خطایی رخ داد. لطفاً دوباره از اول شروع کن.",
            reply_markup=get_user_keyboard(user_id)
        )
        return ConversationHandler.END

    info = CURRENCIES[symbol]
    current_price = get_current_unit_price(symbol)

    if current_price is None or current_price <= 0:
        await update.message.reply_text(
            "❌ خطا در دریافت قیمت فعلی. لطفاً چند لحظه بعد دوباره امتحان کن.",
            reply_markup=get_user_keyboard(user_id)
        )
        return ConversationHandler.END

    quantity = amount / current_price
    new_value = quantity * target_toman
    profit = new_value - amount
    percent = (profit / amount) * 100 if amount > 0 else 0

    unit = "گرم" if symbol in ("GOLD24", "GOLD18", "SILVER") else (
        "عدد" if symbol in ("SEKKE_EMAM", "SEKKE_BAHAR") else "واحد"
    )

    if profit > 0:
        result_emoji, result_text, color = "📈", "سود", "🟢"
    elif profit < 0:
        result_emoji, result_text, color = "📉", "ضرر", "🔴"
    else:
        result_emoji, result_text, color = "⚖️", "بدون تغییر", "⚪️"

    msg = (
        f"{result_emoji} *نتیجه محاسبه {info['name']}*\n\n"
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n\n"
        f"💰 سرمایه فعلی: `{fmt_toman(amount)}` تومان\n"
        f"📦 مقدار دارایی: `{quantity:.6f}` {unit}\n\n"
        f"📌 قیمت فعلی هر {unit}: `{fmt_toman(current_price)}` تومان\n"
        f"🎯 قیمت هدف هر {unit}: `{fmt_toman(target_toman)}` تومان\n\n"
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n\n"
        f"💵 ارزش جدید دارایی: `{fmt_toman(new_value)}` تومان\n"
        f"{color} {result_text}: `{fmt_toman(abs(profit))}` تومان ({percent:+.2f}%)\n\n"
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️\n\n"
        "_⚠️ این محاسبه صرفاً آموزشی است و توصیه مالی نیست._\n\n"
        "یار همیشگی شما ، کافی نت خوشبخت"
    )

    await update.message.reply_text(
        msg,
        parse_mode="Markdown",
        reply_markup=get_user_keyboard(user_id)
    )
    return ConversationHandler.END


async def profit_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "عملیات لغو شد.",
        reply_markup=get_user_keyboard(update.effective_user.id)
    )
    return ConversationHandler.END


# ==================== هندلرهای اصلی ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    _user_keyboard_state[user_id] = True
    await update.message.reply_text(
        "👋 سلام!\n\nاز دکمه‌های پایین صفحه یکی از ارزها رو انتخاب کن،\n"
        "یا مستقیم بنویس (مثل `2 بیت‌کوین` یا `500000 تومان`).\n\n"
        "برای محاسبه سود و ضرر از دکمه\n"
        "«📊 ماشین حساب سود و ضرر» استفاده کن.",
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
        "🧮 *محاسبه‌گر ارز:*",
        "• `2 بیت‌کوین`",
        "• `0.5 اتریوم`",
        "• `5 طلا 24`",
        "• `10 نقره`",
        "• `500000 تومان بیت‌کوین`",
        "• `100000 تومان`  ← معادل همه ارزها",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "📊 *ماشین حساب سود و ضرر:*",
        "دکمه «📊 ماشین حساب سود و ضرر» را بزن",
        "سپس قدم‌به‌قدم:",
        "۱. بگو چقدر از چه ارزی داری",
        "۲. قیمت هدف را وارد کن",
        "۳. نتیجه سود/ضرر را ببین",
        "",
        "قیمت هدف را هم می‌توانی عددی بنویسی هم حرفی:",
        "• `۴۰ میلیون`",
        "• `۴۰۰۰۰۰۰۰`",
        "• `۱۵۰۰۰۰ دلار`",
        "• `۴ دلار`",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "🔽 *منوی جمع‌شونده:*",
        "با «🔽 بستن منو» کیبورد کوچک می‌شود",
        "با «🔼 باز کردن منو» دوباره کامل می‌شود",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
        "📍 آدرس / 🧠 شاخص ترس و طمع / 📖 راهنما",
        "",
        "📌 دستورها: /start   /help",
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
        await query.edit_message_text(build_price_text(symbol), parse_mode="Markdown",
                                      reply_markup=InlineKeyboardMarkup([
                                          [InlineKeyboardButton("🔄 بروزرسانی", callback_data="refresh:" + symbol)],
                                          [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
                                      ]))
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
        await query.edit_message_text(build_price_text(symbol), parse_mode="Markdown",
                                      reply_markup=InlineKeyboardMarkup([
                                          [InlineKeyboardButton("🔄 بروزرسانی", callback_data="refresh:" + symbol)],
                                          [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
                                      ]))
    except BadRequest:
        pass


async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    active_messages.pop(query.message.chat_id, None)
    try:
        await query.edit_message_text(
            "👋 برگشتی به منو.\nاز دکمه‌های پایین صفحه استفاده کن.",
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
        try:
            amount = float(toman_pattern1.group(1).replace(",", ""))
        except ValueError:
            return None
        symbol = CURRENCY_ALIASES.get(toman_pattern1.group(2).strip().lower())
        if symbol:
            return amount, symbol, True

    if toman_pattern2:
        try:
            amount = float(toman_pattern2.group(2).replace(",", ""))
        except ValueError:
            return None
        symbol = CURRENCY_ALIASES.get(toman_pattern2.group(1).strip().lower())
        if symbol:
            return amount, symbol, True

    m = re.match(r'^([\d.,]+)\s+(.+)$', t)
    if m:
        try:
            amount = float(m.group(1).replace(",", ""))
        except ValueError:
            return None
        symbol = CURRENCY_ALIASES.get(m.group(2).strip().lower())
        if symbol:
            return amount, symbol, False
    return None


def build_all_currencies_msg1(toman_amount: float) -> str:
    lines = [f"💰 *با {fmt_toman(toman_amount)} تومان میتونی بخری:*", "", "〰️〰️〰️〰️〰️〰️〰️〰️〰️", "", "💵 *ارزهای فیات:*"]
    usd_rate = get_usd_to_toman()
    if usd_rate:
        lines.append(f"🇺🇸 دلار: `{toman_amount / usd_rate:.4f}` USD")
    eur_price = _price_cache.get("eur")
    if eur_price and usd_rate:
        lines.append(f"🇪🇺 یورو: `{toman_amount / (eur_price * usd_rate):.4f}` EUR")
    lines += ["", "〰️〰️〰️〰️〰️〰️〰️〰️〰️", "", "🥇 *طلا و سکه و نقره:*"]
    for key, label, unit in [
        ("gold24", "🥇 طلای ۲۴ عیار", "گرم"),
        ("gold18", "🏅 طلای ۱۸ عیار", "گرم"),
        ("sekke_emam", "🪙 سکه امامی", "عدد"),
        ("sekke_bahar", "🪙 سکه بهار آزادی", "عدد"),
        ("silver", "🥈 نقره ۹۹۹", "گرم"),
    ]:
        price = get_gold_price(key)
        if price:
            lines.append(f"{label}: `{toman_amount / price:.6f}` {unit}")
    return "\n".join(lines)


def build_all_currencies_msg2(toman_amount: float) -> str:
    usd_rate = get_usd_to_toman()
    lines = ["₿ *رمزارزها:*", ""]
    for sym in ["BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "DOGE", "TRX", "TON", "LTC"]:
        info = CURRENCIES[sym]
        price_usd = _price_cache.get(info["gecko_id"])
        if price_usd and usd_rate:
            amount = toman_amount / (price_usd * usd_rate)
            fmt_str = "{:.4f}" if amount >= 1 else "{:.8f}"
            lines.append(f"{info['emoji']} {info['name']}: `{fmt_str.format(amount)}`")
    return "\n".join(lines)


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    chat_id = update.message.chat_id
    user_id = update.effective_user.id

    # منوی جمع‌شونده
    if text in ("🔽 بستن منو", "بستن منو"):
        _user_keyboard_state[user_id] = False
        await update.message.reply_text("🔽 منو بسته شد.", reply_markup=collapsed_reply_keyboard())
        return

    if text in ("🔼 باز کردن منو", "باز کردن منو"):
        _user_keyboard_state[user_id] = True
        await update.message.reply_text("🔼 منو باز شد.", reply_markup=full_reply_keyboard())
        return

    if text in ("📖 راهنما", "راهنما"):
        await help_command(update, context)
        return

    if text in ("🏠 منوی اصلی", "منوی اصلی"):
        _user_keyboard_state[user_id] = True
        await update.message.reply_text(
            "👋 منوی اصلی\nاز دکمه‌ها استفاده کن یا مستقیم بنویس.",
            reply_markup=full_reply_keyboard()
        )
        return

    if text in ("📍 آدرس", "آدرس"):
        await update.message.reply_text(
            "[\U0001f5fa مسیریابی با نشان](https://nshn.ir/d1sb1VKlWJJNOT)",
            parse_mode="Markdown",
            reply_markup=get_user_keyboard(user_id)
        )
        return

    # دکمه‌های ارز
    if text in BUTTON_TEXT_TO_SYMBOL:
        symbol = BUTTON_TEXT_TO_SYMBOL[text]
        sent = await update.message.reply_text(
            build_price_text(symbol),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 بروزرسانی", callback_data="refresh:" + symbol)],
                [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
            ])
        )
        active_messages[chat_id] = {"message_id": sent.message_id, "symbol": symbol, "last_seen": time.time()}
        return

    # محاسبات متنی قدیمی
    toman_all = parse_toman_all(text)
    if toman_all is not None:
        await update.message.reply_text(build_all_currencies_msg1(toman_all), parse_mode="Markdown",
                                        reply_markup=get_user_keyboard(user_id))
        await update.message.reply_text(build_all_currencies_msg2(toman_all), parse_mode="Markdown",
                                        reply_markup=get_user_keyboard(user_id))
        return

    result = parse_calc(text)
    if result:
        amount, symbol, is_toman = result
        info = CURRENCIES[symbol]
        if is_toman:
            if symbol in ("GOLD24", "GOLD18", "SEKKE_EMAM", "SEKKE_BAHAR", "SILVER"):
                key = {"GOLD24": "gold24", "GOLD18": "gold18", "SEKKE_EMAM": "sekke_emam",
                       "SEKKE_BAHAR": "sekke_bahar", "SILVER": "silver"}[symbol]
                price = get_gold_price(key)
                if price:
                    unit = "گرم" if symbol in ("GOLD24", "GOLD18", "SILVER") else "عدد"
                    qty = amount / price
                    msg = (f"{info['emoji']} *{fmt_toman(amount)} تومان*\n\n"
                           f"🔸 معادل: `{qty:.4f}` {unit} {info['name']}\n\n"
                           f"_قیمت هر {unit}: {fmt_toman(price)} تومان_")
                    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
                    return
            elif symbol == "USD":
                msg = (f"🇺🇸 *{fmt_toman(amount)} تومان*\n\n"
                       f"💵 معادل: `{amount / get_usd_to_toman():.2f}` دلار")
                await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
                return
            else:
                usd_price = get_price_usd(symbol)
                if usd_price:
                    price_toman = usd_price * get_usd_to_toman()
                    coin_amount = amount / price_toman
                    msg = (f"{info['emoji']} *{fmt_toman(amount)} تومان*\n\n"
                           f"🔸 معادل: `{coin_amount:.6f}` {info['name']}\n"
                           f"_قیمت هر {symbol}: {fmt_toman(price_toman)} تومان_")
                    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
                    return
        else:
            # مقدار ارز → تومان
            if symbol in ("GOLD24", "GOLD18", "SEKKE_EMAM", "SEKKE_BAHAR", "SILVER"):
                key = {"GOLD24": "gold24", "GOLD18": "gold18", "SEKKE_EMAM": "sekke_emam",
                       "SEKKE_BAHAR": "sekke_bahar", "SILVER": "silver"}[symbol]
                price = get_gold_price(key)
                if price:
                    unit = "گرم" if symbol in ("GOLD24", "GOLD18", "SILVER") else "عدد"
                    total = price * amount
                    msg = (f"{info['emoji']} *{amount:g} {unit} {info['name']}*\n\n"
                           f"🟢 معادل: `{fmt_toman(total)}` تومان")
                    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
                    return
            else:
                usd_price = get_price_usd(symbol)
                if usd_price:
                    total_usd = usd_price * amount
                    total_toman = total_usd * get_usd_to_toman()
                    msg = (f"{info['emoji']} *{amount:g} {info['name']}*\n\n"
                           f"💵 معادل دلار: `{total_usd:,.2f}` USD\n"
                           f"🟢 معادل تومان: `{fmt_toman(total_toman)}` تومان")
                    await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=get_user_keyboard(user_id))
                    return

    # پیام خطا
    await update.message.reply_text(
        "❓ متوجه نشدم!\n\n"
        "می‌تونی بنویسی:\n"
        "• `2 بیت‌کوین`\n"
        "• `500000 تومان طلا`\n"
        "• یا از دکمه «📊 ماشین حساب سود و ضرر» استفاده کنی",
        parse_mode="Markdown",
        reply_markup=get_user_keyboard(user_id)
    )


# ==================== جاب‌های پس‌زمینه ====================

async def auto_update_job(context: ContextTypes.DEFAULT_TYPE):
    to_remove = []
    now = time.time()
    for chat_id, info in list(active_messages.items()):
        if now - info.get("last_seen", now) > INACTIVE_TIMEOUT:
            to_remove.append(chat_id)
            continue
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=info["message_id"],
                text=build_price_text(info["symbol"]),
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 بروزرسانی", callback_data="refresh:" + info["symbol"])],
                    [InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back_to_menu")]
                ])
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
        logger.error("❌ متغیر BOT_TOKEN تنظیم نشده!")
        return

    fetch_usd_to_toman()
    refresh_all_prices()
    fetch_gold_prices()
    fetch_fear_greed()

    app = Application.builder().token(BOT_TOKEN).build()

    # ConversationHandler برای ماشین‌حساب
    conv_handler = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^📊 ماشین حساب سود و ضرر$"), profit_start),
            CommandHandler("profit", profit_start),
        ],
        states={
            WAITING_ASSET: [MessageHandler(filters.TEXT & ~filters.COMMAND, profit_asset_received)],
            WAITING_TARGET: [MessageHandler(filters.TEXT & ~filters.COMMAND, profit_target_received)],
        },
        fallbacks=[
            MessageHandler(filters.Regex("^❌ انصراف$"), profit_cancel),
            CommandHandler("cancel", profit_cancel),
        ],
        allow_reentry=True,
    )

    app.add_handler(conv_handler)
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
