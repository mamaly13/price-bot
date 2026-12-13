"""تبدیل متن کاربر (فارسی یا انگلیسی) به عدد و نماد."""
import re

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك", "01234567890123456789یک")
_MULTIPLIERS = {"هزار": 1e3, "میلیون": 1e6, "ملیون": 1e6, "میلیارد": 1e9}
_NUMBER = r"(\d+(?:\.\d+)?)\s*(هزار|میلیون|ملیون|میلیارد)?"

_NAMES = {
    "BTC": "btc,bitcoin,بیت کوین,بیتکوین",
    "ETH": "eth,ethereum,اتریوم,اتریم",
    "BNB": "bnb,بایننس,بایننس کوین",
    "SOL": "sol,solana,سولانا",
    "XRP": "xrp,ripple,ریپل",
    "ADA": "ada,cardano,کاردانو",
    "DOGE": "doge,دوج,دوج کوین,دوجکوین",
    "TRX": "trx,tron,ترون",
    "TON": "ton,تون,تون کوین,تونکوین",
    "LTC": "ltc,litecoin,لایت کوین,لایتکوین",
    "USDT": "usdt,tether,تتر",
    "USDC": "usdc,usd coin,یو اس دی سی,یو‌اس‌دی‌سی",
    "AVAX": "avax,avalanche,آوالانچ,اوالانچ",
    "LINK": "link,chainlink,چین لینک,چین‌لینک",
    "SHIB": "shib,shiba,شیبا",
    "DOT": "dot,polkadot,پولکادات",
    "MATIC": "matic,polygon,پالیگان,پولیگان",
    "NEAR": "near,نیر",
    "ATOM": "atom,cosmos,اتم,کاسموس",
    "UNI": "uni,uniswap,یونی سواپ,یونی‌سواپ",
    "APT": "apt,aptos,آپتوس",
    "ARB": "arb,arbitrum,آربیتروم",
    "OP": "op,optimism,اپتیمیسم",
    "SUI": "sui,سویی,سوی",
    "PEPE": "pepe,پپه",
    "NOT": "not,notcoin,نات کوین,نات‌کوین,ناتکوین",
    "BCH": "bch,bitcoin cash,بیت کوین کش,بیت‌کوین کش",
    "XLM": "xlm,stellar,استلار",
    "FIL": "fil,filecoin,فایل کوین,فایل‌کوین",
    "AAVE": "aave,آوه",
    "USD": "usd,dollar,دلار,دلار آمریکا",
    "EUR": "eur,euro,یورو",
    "AED": "aed,dirham,درهم,درهم امارات",
    "TRY": "try,lira,لیر,لیر ترکیه",
    "GBP": "gbp,pound,پوند,پوند انگلیس",
    "CAD": "cad,دلار کانادا",
    "CNY": "cny,yuan,یوان,یوان چین",
    "IQD": "iqd,dinar,دینار,دینار عراق",
    "AFN": "afn,afghani,افغانی",
    "SAR": "sar,ریال عربستان,ریال سعودی",
    "RUB": "rub,ruble,روبل,روبل روسیه",
    "JPY": "jpy,yen,ین,ین ژاپن",
    "CHF": "chf,franc,فرانک,فرانک سوئیس",
    "AUD": "aud,دلار استرالیا",
    "INR": "inr,روپیه هند",
    "PKR": "pkr,روپیه پاکستان",
    "GOLD24": "gold24,طلا,طلا 24,طلای 24,طلا24,طلای 24 عیار,طلا 24 عیار",
    "GOLD18": "gold18,طلا 18,طلای 18,طلا18,طلای 18 عیار,طلا 18 عیار",
    "SEKKE_EMAM": "سکه امام,سکه امامی",
    "SEKKE_BAHAR": "سکه,سکه بهار,سکه تمام,بهار آزادی,سکه بهار آزادی,سکه تمام بهار آزادی",
    "SILVER": "silver,نقره,نقره 999",
    "STARS": "stars,star,استارز,استارز تلگرام,ستاره,ستاره تلگرام,telegram stars",
}
ALIASES = {name: symbol for symbol, names in _NAMES.items() for name in names.split(",")}


def normalize(text: str) -> str:
    t = text.translate(_DIGITS).lower().replace("\u200c", " ").replace("٫", ".")
    t = re.sub(r"(?<=\d)[,٬،](?=\d)", "", t)
    t = t.replace("تومن", "تومان")
    return " ".join(t.split())


def parse_price(text: str):
    """قیمت هدف. خروجی: (عدد, "toman" | "usd") یا None."""
    t = normalize(text)
    unit = "usd" if re.search(r"دلار|dollar|usd|\$", t) else "toman"
    t = re.sub(r"دلار|dollar|usd|\$|تومان", "", t).strip()
    m = re.fullmatch(_NUMBER, t)
    if not m:
        return None
    value = float(m.group(1)) * _MULTIPLIERS.get(m.group(2), 1)
    return (value, unit) if value > 0 else None


def parse_asset(text: str):
    """
    «۰.۰۵ بیت‌کوین» ← تعداد | «۳ میلیون طلا» / «500000 تومان اتریوم» ← مبلغ
    خروجی: (عدد, نماد, مبلغ_است) یا None. نماد None یعنی فقط مبلغ تومانی.
    """
    t = normalize(text)
    numbers = list(re.finditer(_NUMBER, t))
    if not numbers:
        return None
    # «24» و «18» و «999» جزو اسم دارایی‌اند؛ مقدار، اولین عدد متن یا آخرین آن است
    for m in (numbers[0], numbers[-1]):
        if m.start() != 0 and m.end() != len(t) and not t[m.end():].strip().startswith("تومان"):
            continue
        rest = f"{t[:m.start()]} {t[m.end():]}"
        is_money = "تومان" in rest or m.group(2) in ("هزار", "میلیون", "ملیون", "میلیارد")
        words = [w for w in rest.split() if w not in ("تومان", "به", "گرم", "عدد", "تا")]
        name = " ".join(words)
        value = float(m.group(1)) * _MULTIPLIERS.get(m.group(2), 1)
        if value <= 0:
            return None
        if not name and "تومان" in rest:
            return value, None, True
        if name in ALIASES:
            return value, ALIASES[name], is_money
    return None
