"""ربات تلگرام قیمت لحظه‌ای - کافی نت خوشبخت"""
import asyncio
import io
import logging
import math
import os
import time
from datetime import datetime, timedelta, timezone

from telegram import (InlineKeyboardButton, InlineKeyboardMarkup, InputFile, KeyboardButton,
                      ReplyKeyboardMarkup, Update)
from telegram.error import BadRequest, Forbidden, RetryAfter
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ConversationHandler,
                          MessageHandler, filters)

import alerts
import analysis
import prices
from formatting import price_decimals
from parsing import lookup_name, parse_asset, parse_price

logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s", level=logging.INFO)
# httpx آدرس کامل درخواست (شامل توکن ربات) را لاگ می‌کند
logging.getLogger("httpx").setLevel(logging.WARNING)
# هر ۱۰ ثانیه برای هر جاب «Running job / executed successfully» لاگ می‌کند و ژورنال را پر می‌کند
logging.getLogger("apscheduler").setLevel(logging.WARNING)
logger = logging.getLogger("bot")

FOOTER = "یار همیشگی شما ، کافی نت خوشبخت"
TEHRAN = timezone(timedelta(hours=3, minutes=30))
LIVE_INTERVAL = 30        # آپدیت خودکار پیام باز (ثانیه)
LIVE_DURATION = 600       # مدت آپدیت خودکار
ALERT_INTERVAL = 20       # هر چند ثانیه هشدارها بررسی شوند
ALERT_PENDING_TTL = 600   # چند ثانیه منتظر قیمت هدف هشدار می‌مانیم
ANALYSIS_COOLDOWN = 15    # فاصله مجاز بین دو «تحلیل کامل» در یک چت (ثانیه)
STALE_AFTER = prices.STALE_AFTER
WAITING_ASSET, WAITING_TARGET = range(2)
live_messages: dict = {}   # chat_id -> {message_id, symbol, since}
last_analysis: dict = {}   # chat_id -> زمان آخرین تحلیل

ASSETS = {  # نماد: (ایموجی, نام)
    # رمزارز
    "BTC": ("₿", "بیت‌کوین"), "ETH": ("⟠", "اتریوم"),
    "BNB": ("🟡", "بایننس کوین"), "SOL": ("◎", "سولانا"),
    "XRP": ("💧", "ریپل"), "ADA": ("🔵", "کاردانو"),
    "DOGE": ("🐶", "دوج‌کوین"), "TRX": ("🔷", "ترون"),
    "TON": ("💎", "تون‌کوین"), "LTC": ("Ł", "لایت‌کوین"),
    "USDT": ("💵", "تتر"), "USDC": ("💵", "یو‌اس‌دی‌سی"),
    "AVAX": ("🔺", "آوالانچ"), "LINK": ("🔗", "چین‌لینک"),
    "SHIB": ("🐕", "شیبا"), "DOT": ("🟣", "پولکادات"),
    "MATIC": ("🟣", "پالیگان"), "NEAR": ("🌐", "نیر"),
    "ATOM": ("⚛️", "اتم"), "UNI": ("🦄", "یونی‌سواپ"),
    "APT": ("🅰️", "آپتوس"), "ARB": ("🔵", "آربیتروم"),
    "OP": ("🔴", "اپتیمیسم"), "SUI": ("💧", "سویی"),
    "PEPE": ("🐸", "پپه"), "NOT": ("🪙", "نات‌کوین"),
    "BCH": ("₿", "بیت‌کوین کش"), "XLM": ("⭐", "استلار"),
    "FIL": ("📁", "فایل‌کوین"), "AAVE": ("👻", "آوه"),
    # ارز فیات
    "USD": ("🇺🇸", "دلار آمریکا"), "EUR": ("🇪🇺", "یورو"),
    "AED": ("🇦🇪", "درهم امارات"), "TRY": ("🇹🇷", "لیر ترکیه"),
    "GBP": ("🇬🇧", "پوند انگلیس"), "CAD": ("🇨🇦", "دلار کانادا"),
    "CNY": ("🇨🇳", "یوان چین"), "IQD": ("🇮🇶", "دینار عراق"),
    "AFN": ("🇦🇫", "افغانی"), "SAR": ("🇸🇦", "ریال عربستان"),
    "RUB": ("🇷🇺", "روبل روسیه"), "JPY": ("🇯🇵", "ین ژاپن"),
    "CHF": ("🇨🇭", "فرانک سوئیس"), "AUD": ("🇦🇺", "دلار استرالیا"),
    "INR": ("🇮🇳", "روپیه هند"), "PKR": ("🇵🇰", "روپیه پاکستان"),
    # طلا و سکه
    "GOLD24": ("🥇", "طلای ۲۴ عیار"), "GOLD18": ("🏅", "طلای ۱۸ عیار"),
    "SEKKE_EMAM": ("🪙", "سکه امام"), "SEKKE_BAHAR": ("🪙", "سکه تمام بهار آزادی"),
    "SILVER": ("🥈", "نقره"),
    # ویژه
    "STARS": ("⭐", "استارز تلگرام"), "FEAR_GREED": ("🧠", "شاخص ترس و طمع"),
}

FIAT_ORDER = ("USD", "EUR", "AED", "TRY", "GBP", "CAD", "CNY", "IQD",
              "AFN", "SAR", "RUB", "JPY", "CHF", "AUD", "INR", "PKR")
GOLD_ORDER = ("GOLD24", "GOLD18", "SEKKE_EMAM", "SEKKE_BAHAR", "SILVER")
UNITS = {"GOLD24": "گرم", "GOLD18": "گرم", "SILVER": "گرم", "SEKKE_EMAM": "عدد", "SEKKE_BAHAR": "عدد"}

BTN_PROFIT = "📊 ماشین حساب سود و ضرر"
BTN_CANCEL = "❌ انصراف"
BTN_FIAT = "💵 ارزها"
BTN_CRYPTO = "₿ رمزارزها"
BTN_GOLD = "🥇 طلا و سکه"
BTN_ALERTS = "🔔 هشدارهای من"
BTN_ADDRESS, BTN_HELP, BTN_HOME = "📍 آدرس", "📖 راهنما", "🏠 منوی اصلی"
BUTTONS = {f"{emoji} {name}": symbol for symbol, (emoji, name) in ASSETS.items()}
BUTTONS["🥈 نقره ۹۹۹"] = "SILVER"
MENU_TEXTS = [*BUTTONS, BTN_ADDRESS, BTN_HELP, BTN_HOME, BTN_FIAT, BTN_CRYPTO, BTN_GOLD, BTN_PROFIT, BTN_ALERTS]
CANCEL_TEXTS = [BTN_CANCEL, "انصراف"]


# ---------- متن‌ها ----------

def fmt(n: float) -> str:
    if n >= 100:
        return f"{n:,.0f}"
    if n >= 1:
        return f"{n:,.2f}"
    # ارزهای خیلی ارزان (پپه، شیبا ...): حداقل ۴ رقم معنی‌دار
    return f"{n:.{price_decimals(n)}f}".rstrip("0").rstrip(".")


def now_line() -> str:
    return f"🕐 زمان نمایش: `{datetime.now(TEHRAN):%H:%M:%S}`"


def stale(item) -> str:
    age = time.time() - item["at"]
    return f"\n⚠️ _قیمت قدیمی است ({int(age // 60)} دقیقه پیش)_" if age > STALE_AFTER else ""


def stale_note(symbols) -> str:
    """هشدار قدیمی بودن قیمت‌ها برای پیام‌های تبدیل و ماشین‌حساب (که از کش می‌خوانند)."""
    ages = [a for s in symbols if (a := prices.data_age(s)) is not None]
    if ages and max(ages) > STALE_AFTER:
        return f"\n\n⚠️ _بعضی قیمت‌ها قدیمی هستند (تا {int(max(ages) // 60)} دقیقه پیش)_"
    return ""


def signed(x: float) -> str:
    return f"{'🟢' if x > 0 else '🔴' if x < 0 else '⚪️'} {x:+.2f}%"


def fear_greed_text() -> str:
    value = prices.fear_greed_value()
    if value is None:
        return ""
    for limit, label in ((24, "😱 ترس شدید"), (44, "😨 ترس"), (55, "😐 خنثی"), (74, "😊 طمع"), (100, "🤑 طمع شدید")):
        if value <= limit:
            return f"{label} — *{value}/100*"
    return ""


def trend_text(symbol: str, change: float) -> str:
    lines = [f"روند ۲۴ ساعته: {signed(change)}"]
    score = (change >= 1) - (change <= -1)
    short = prices.trend6h.get(symbol)
    if short and time.time() - short[1] < 1800:
        lines.append(f"روند ۶ ساعته: {signed(short[0])}")
        score += (short[0] >= 0.5) - (short[0] <= -0.5)
    verdict = "تمایل صعودی" if score > 0 else "تمایل نزولی" if score < 0 else "خنثی"
    lines.append(f"جمع‌بندی: *{verdict}*")
    lines.append("_⚠️ این حدس است، نه توصیه مالی_")
    return "\n".join(lines)


def price_text(symbol: str) -> str:
    emoji, name = ASSETS[symbol]
    title = f"{emoji} *{name}*"
    if symbol == "FEAR_GREED":
        body = fear_greed_text() or "❌ داده‌ای دریافت نشده"
        return f"{title}\n\n{body}\n\n_این شاخص آموزشی است، نه توصیه مالی_\n\n{FOOTER}"

    toman = prices.unit_toman(symbol)
    if toman is None:
        return f"{title}\n\n❌ قیمت فعلاً در دسترس نیست. چند لحظه بعد دوباره امتحان کنید.\n\n{FOOTER}"

    if symbol == "STARS":
        usd_rate = prices.market["USD"]
        body = (f"💵 هر استارز (وب/Fragment): `{prices.STARS_USD:.4f}` USD\n"
                f"🟢 هر استارز: `{fmt(toman)}` تومان{stale(usd_rate)}\n\n"
                "📦 مثال:\n"
                f"• ۱۰۰ استارز ≈ `{fmt(100 * toman)}` تومان\n"
                f"• ۵۰۰ استارز ≈ `{fmt(500 * toman)}` تومان\n"
                f"• ۱۰۰۰ استارز ≈ `{fmt(1000 * toman)}` تومان\n\n"
                "_نرخ تقریبی خرید از مسیر وب است؛ قیمت اپ ممکن است بیشتر باشد._")
    elif symbol in prices.CRYPTO:
        coin, usd = prices.crypto[symbol], prices.market["USD"]
        older = min(coin, usd, key=lambda i: i["at"])
        body = (f"💵 به دلار: `{fmt(coin['usd'])}` USD\n"
                f"🟢 به تومان: `{fmt(toman)}` تومان{stale(older)}\n\n"
                f"📊 *تحلیل روند:*\n{trend_text(symbol, coin['change'])}")
        if fear_greed_text():
            body += f"\n\nترس و طمع: {fear_greed_text()}"
    else:
        item = prices.market[symbol]
        unit = f" (هر {UNITS[symbol]})" if symbol in UNITS else ""
        body = f"🟢 قیمت{unit}: `{fmt(toman)}` تومان{stale(item)}"
        if item["market_time"]:
            body += f"\n📅 آخرین تغییر بازار: {item['market_time'].replace('_', ' ')}"
    return f"{title}\n\n{body}\n\n{now_line()}\n\n{FOOTER}"


def conversion_text(value, symbol, is_money) -> str:
    """تبدیل متنی: «2 بیت‌کوین»، «500000 تومان طلا» یا «100000 تومان»."""
    if symbol is None:
        lines = [f"💰 *با {fmt(value)} تومان می‌توانید بخرید:*", ""]
        used = []
        for s, (emoji, name) in ASSETS.items():
            unit = prices.unit_toman(s)
            if unit:
                used.append(s)
                lines.append(f"{emoji} {name}: `{fmt(value / unit)}` {UNITS.get(s, '')}")
        if len(lines) <= 2:
            return "❌ قیمت‌ها فعلاً در دسترس نیستند."
        return "\n".join(lines) + stale_note(used)
    emoji, name = ASSETS[symbol]
    unit = prices.unit_toman(symbol)
    if unit is None:
        return f"❌ قیمت {name} فعلاً در دسترس نیست."
    label = UNITS.get(symbol, "")
    if is_money:
        text = f"{emoji} *{fmt(value)} تومان*\n\n🔸 معادل: `{fmt(value / unit)}` {label} {name}"
    else:
        amount = f"{value:,.{max(8, price_decimals(value))}f}".rstrip("0").rstrip(".")
        text = f"{emoji} *{' '.join(filter(None, [amount, label, name]))}*\n\n🟢 معادل: `{fmt(value * unit)}` تومان"
    return text + stale_note([symbol])


HELP = f"""📖 *راهنما*

منو بر اساس دسته است:
💵 ارزها · ₿ رمزارزها (شامل شاخص ترس و طمع) · 🥇 طلا و سکه

📊 *ماشین حساب سود و ضرر:* دکمه اول منو
مقدار: `۰.۰۵ بیت‌کوین` یا `۵ گرم طلا`
مبلغ: `۳ میلیون طلا` یا `500000 تومان نقره`

🧮 *تبدیل سریع:* مستقیم بنویسید
`2 بیت‌کوین` · `10 درهم` · `100000 تومان`

🔔 *هشدار قیمت:* زیر پیام قیمت هر دارایی دکمهٔ «هشدار قیمت» را بزنید، قیمت هدف را بنویسید؛ وقتی قیمت به آن رسید خبرتان می‌کنم. فهرست هشدارها: «{BTN_ALERTS}»

برای رمزارزها دکمه «📈 تحلیل کامل» تحلیل + نمودار می‌دهد.
پیام قیمت تا ۱۰ دقیقه خودکار آپدیت می‌شود.

{FOOTER}"""


# ---------- کیبوردها ----------

def main_keyboard() -> ReplyKeyboardMarkup:
    rows = [
        [BTN_PROFIT],
        [BTN_FIAT, BTN_CRYPTO],
        [BTN_GOLD, "⭐ استارز تلگرام"],
        [BTN_ALERTS, BTN_ADDRESS],
        [BTN_HELP, BTN_HOME],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True,
                               input_field_placeholder="دسته را انتخاب کنید یا نام ارز را بنویسید...")


def category_keyboard(symbols: list[str]) -> ReplyKeyboardMarkup:
    names = [f"{ASSETS[s][0]} {ASSETS[s][1]}" for s in symbols if s in ASSETS]
    rows = [names[i:i + 2] for i in range(0, len(names), 2)]
    rows.append([BTN_HOME])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True,
                               input_field_placeholder="یک گزینه را انتخاب کنید...")


def fiat_symbols():
    return [s for s in FIAT_ORDER if s in ASSETS]


def crypto_symbols():
    """رمزارزها + شاخص ترس و طمع (آخر لیست)."""
    return [*(s for s in ASSETS if s in prices.CRYPTO), "FEAR_GREED"]


def gold_symbols():
    return [s for s in GOLD_ORDER if s in ASSETS]


CANCEL_KEYBOARD = ReplyKeyboardMarkup([[KeyboardButton(BTN_CANCEL)]], resize_keyboard=True)


def price_keyboard(symbol: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"refresh:{symbol}")]]
    if symbol in prices.CRYPTO and symbol not in prices.STABLE:
        rows.append([InlineKeyboardButton("📈 تحلیل کامل", callback_data=f"analyze:{symbol}")])
    if symbol != "FEAR_GREED":
        rows.append([InlineKeyboardButton("🔔 هشدار قیمت", callback_data=f"alert:{symbol}")])
    rows.append([InlineKeyboardButton("🔙 بستن", callback_data="back_to_menu")])
    return InlineKeyboardMarkup(rows)


async def reply(update: Update, text: str, keyboard=None):
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=keyboard or main_keyboard())


# ---------- ماشین حساب ----------

async def profit_start(update, context):
    context.user_data.pop("alert_symbol", None)
    await reply(update, "📊 *ماشین حساب سود و ضرر*\n\nچقدر از چه چیزی دارید؟\n\n"
                        "مقدار: `۰.۰۵ بیت‌کوین` ، `۵ گرم طلا` ، `۲ سکه امام`\n"
                        "مبلغ: `۳ میلیون طلا` ، `۱۰ میلیون تومان اتریوم`", CANCEL_KEYBOARD)
    return WAITING_ASSET


async def profit_asset(update, context):
    parsed = parse_asset(update.message.text)
    if not parsed or parsed[1] is None:
        await reply(update, "متوجه نشدم 😕\nمثال: `۰.۰۵ بیت‌کوین` یا `۳ میلیون طلا`", CANCEL_KEYBOARD)
        return WAITING_ASSET
    value, symbol, is_money = parsed
    unit = prices.unit_toman(symbol)
    if unit is None:
        await reply(update, "❌ قیمت فعلی در دسترس نیست. بعداً دوباره امتحان کنید.")
        return ConversationHandler.END
    quantity = value / unit if is_money else value
    note = stale_note([symbol])
    context.user_data.update(symbol=symbol, quantity=quantity, capital=quantity * unit, price=unit, stale=note)
    await reply(update, f"✅ ثبت شد: `{fmt(quantity)}` {UNITS.get(symbol, 'واحد')} *{ASSETS[symbol][1]}*\n"
                        f"ارزش فعلی: `{fmt(quantity * unit)}` تومان\n"
                        f"قیمت هر واحد: `{fmt(unit)}` تومان{note}\n\n"
                        "قیمت هدف هر واحد چند؟\nمثال: `۴۰ میلیون` یا `۱۵۰۰۰۰ دلار`", CANCEL_KEYBOARD)
    return WAITING_TARGET


async def profit_target(update, context):
    parsed = parse_price(update.message.text)
    if not parsed:
        await reply(update, "قیمت هدف را متوجه نشدم 😕\nمثال: `۴۰ میلیون` یا `۴ دلار`", CANCEL_KEYBOARD)
        return WAITING_TARGET
    target, currency = parsed
    if currency == "usd":
        usd = prices.unit_toman("USD")
        if usd is None:
            await reply(update, "❌ نرخ دلار در دسترس نیست. قیمت هدف را به تومان بنویسید.", CANCEL_KEYBOARD)
            return WAITING_TARGET
        target *= usd
    data = context.user_data
    value = data["quantity"] * target
    profit = value - data["capital"]
    unit = UNITS.get(data["symbol"], "واحد")
    result = "🟢 سود" if profit > 0 else "🔴 ضرر" if profit < 0 else "⚪️ بدون تغییر"
    await reply(update, f"📊 *نتیجه محاسبه {ASSETS[data['symbol']][1]}*\n\n"
                        f"📦 مقدار: `{fmt(data['quantity'])}` {unit}\n"
                        f"💰 ارزش فعلی: `{fmt(data['capital'])}` تومان\n"
                        f"📌 قیمت فعلی هر {unit}: `{fmt(data['price'])}` تومان\n"
                        f"🎯 قیمت هدف هر {unit}: `{fmt(target)}` تومان\n\n"
                        f"💵 ارزش جدید: `{fmt(value)}` تومان\n"
                        f"{result}: `{fmt(abs(profit))}` تومان ({profit / data['capital'] * 100:+.2f}%)"
                        f"{data.get('stale', '')}\n\n"
                        f"_این محاسبه آموزشی است، نه توصیه مالی._\n\n{FOOTER}")
    return ConversationHandler.END


async def profit_cancel(update, context):
    await reply(update, "عملیات لغو شد.")
    return ConversationHandler.END


async def profit_leave(update, context):
    """زدن دکمه منو وسط ماشین حساب: خروج و اجرای همان دکمه."""
    await text_handler(update, context)
    return ConversationHandler.END


# ---------- هشدار قیمت ----------

def asset_title(symbol: str) -> str:
    emoji, name = ASSETS[symbol]
    return f"{emoji} {name}" + (f" (هر {UNITS[symbol]})" if symbol in UNITS else "")


def money_label(unit: str) -> str:
    return "دلار" if unit == "usd" else "تومان"


def render_alerts(chat_id):
    """متن و کیبورد حذف برای فهرست هشدارهای یک چت."""
    rows = [r for r in alerts.of(chat_id) if r[1] in ASSETS]
    if not rows:
        return ("🔔 هشدار فعالی ندارید.\n\nزیر پیام قیمت هر دارایی دکمهٔ «🔔 هشدار قیمت» را بزنید.", None)
    lines, buttons = ["🔔 *هشدارهای فعال شما*", ""], []
    for i, (alert_id, symbol, target, unit, above) in enumerate(rows, 1):
        direction = "بالاتر از" if above else "پایین‌تر از"
        lines.append(f"{i}. {asset_title(symbol)} — {direction} `{fmt(target)}` {money_label(unit)}")
        buttons.append([InlineKeyboardButton(f"🗑 حذف شماره {i}", callback_data=f"delalert:{alert_id}")])
    return "\n".join(lines), InlineKeyboardMarkup(buttons)


async def alerts_command(update, context):
    text, markup = render_alerts(update.effective_chat.id)
    await reply(update, text, markup)


async def alert_target(update, context, symbol, text):
    """قیمت هدف هشدار را می‌گیرد و ثبت می‌کند."""
    parsed = parse_price(text)
    if not parsed:
        await reply(update, "قیمت هدف را متوجه نشدم 😕\nمثال: `۴۰ میلیون` یا `۱۰۰۰۰۰ دلار`", CANCEL_KEYBOARD)
        return
    target, unit = parsed
    if symbol == "USD" and unit == "usd":
        await reply(update, "برای دلار قیمت هدف را به تومان بنویسید. مثال: `۱۰۰ هزار`", CANCEL_KEYBOARD)
        return
    current = prices.price_in(symbol, unit)
    if current is None:
        context.user_data.pop("alert_symbol", None)
        await reply(update, "❌ قیمت فعلی در دسترس نیست. بعداً دوباره امتحان کنید.")
        return
    if math.isclose(target, current, rel_tol=1e-9):
        await reply(update, "قیمت هدف با قیمت فعلی یکی است 😅 یک قیمت دیگر بنویسید.", CANCEL_KEYBOARD)
        return
    above = target > current
    context.user_data.pop("alert_symbol", None)
    if not alerts.add(update.effective_chat.id, symbol, target, unit, above):
        await reply(update, f"⚠️ حداکثر {alerts.LIMIT} هشدار می‌توانید داشته باشید. "
                            f"از «{BTN_ALERTS}» یکی را حذف کنید.")
        return
    direction = "بالاتر" if above else "پایین‌تر"
    await reply(update, f"✅ هشدار ثبت شد\n\n{asset_title(symbol)}\n"
                        f"وقتی قیمت {direction} از `{fmt(target)}` {money_label(unit)} شد خبرتان می‌کنم.\n"
                        f"قیمت فعلی: `{fmt(current)}` {money_label(unit)}")


async def alert_job(context):
    """هشدارهایی که به قیمت هدف رسیده‌اند را می‌فرستد و پاک می‌کند."""
    for alert_id, chat_id, symbol, target, unit, above in alerts.every():
        current = prices.price_in(symbol, unit)
        if current is None or symbol not in ASSETS:
            continue
        if not (current >= target if above else current <= target):
            continue
        text = (f"🔔 *هشدار قیمت*\n\n{asset_title(symbol)} "
                f"{'بالاتر' if above else 'پایین‌تر'} از قیمت هدف شما شد.\n\n"
                f"🎯 هدف: `{fmt(target)}` {money_label(unit)}\n"
                f"💵 قیمت فعلی: `{fmt(current)}` {money_label(unit)}\n\n{FOOTER}")
        try:
            await context.bot.send_message(chat_id, text, parse_mode="Markdown")
            alerts.delete(alert_id, chat_id)
        except RetryAfter:
            return  # محدودیت تلگرام؛ دور بعد
        except Forbidden:  # کاربر ربات را بلاک کرده
            alerts.delete_chat(chat_id)
        except BadRequest as e:
            logger.warning("ارسال هشدار %s ناموفق: %s", alert_id, e)
            if "chat not found" in str(e).lower():
                alerts.delete_chat(chat_id)
            else:
                alerts.delete(alert_id, chat_id)  # جلوگیری از تکرار بی‌نهایت
        except Exception as e:  # خطای شبکه: دور بعد دوباره تلاش می‌شود
            logger.warning("ارسال هشدار %s ناموفق (دوباره تلاش می‌شود): %s", alert_id, e)
        await asyncio.sleep(0.05)


# ---------- هندلرهای اصلی ----------

async def start(update, context):
    await reply(update, "👋 سلام!\nاز دکمه‌ها استفاده کنید یا مستقیم بنویسید (مثل `2 بیت‌کوین`).")
    return ConversationHandler.END


async def help_command(update, context):
    await reply(update, HELP)
    return ConversationHandler.END


async def send_price(update, symbol):
    sent = await update.message.reply_text(price_text(symbol), parse_mode="Markdown",
                                           reply_markup=price_keyboard(symbol))
    live_messages[sent.chat_id] = {"message_id": sent.message_id, "symbol": symbol, "since": time.time()}


async def text_handler(update, context):
    text = update.message.text.strip()

    # منتظر قیمت هدف هشدار هستیم؟
    pending = context.user_data.get("alert_symbol")
    if pending:
        expired = time.time() - context.user_data.get("alert_at", 0) > ALERT_PENDING_TTL
        if text in CANCEL_TEXTS:
            context.user_data.pop("alert_symbol", None)
            await reply(update, "عملیات لغو شد.")
            return
        if text not in MENU_TEXTS and not expired:
            await alert_target(update, context, pending, text)
            return
        context.user_data.pop("alert_symbol", None)  # دکمه منو یا وقت تمام شد: بقیه کار عادی

    if text == BTN_FIAT:
        await reply(update, "💵 *ارزهای رایج*\nیک ارز را انتخاب کنید:", category_keyboard(fiat_symbols()))
    elif text == BTN_CRYPTO:
        await reply(update, "₿ *رمزارزها*\nیک رمزارز را انتخاب کنید:", category_keyboard(crypto_symbols()))
    elif text == BTN_GOLD:
        await reply(update, "🥇 *طلا، سکه و نقره*\nیک گزینه را انتخاب کنید:", category_keyboard(gold_symbols()))
    elif text in BUTTONS:
        await send_price(update, BUTTONS[text])
    elif text == BTN_ALERTS:
        await alerts_command(update, context)
    elif text == BTN_HELP:
        await reply(update, HELP)
    elif text == BTN_HOME:
        await reply(update, "👋 منوی اصلی")
    elif text == BTN_ADDRESS:
        await reply(update, "[🗺 مسیریابی با نشان](https://nshn.ir/d1sb1VKlWJJNOT)")
    elif text in CANCEL_TEXTS:
        await reply(update, "عملیات لغو شد.")
    elif parsed := parse_asset(text):
        await reply(update, conversion_text(*parsed))
    elif (symbol := lookup_name(text, bare=True)) and symbol in ASSETS:
        await send_price(update, symbol)  # فقط نام دارایی بدون عدد → نمایش قیمت
    elif update.effective_chat.type == "private":  # در گروه‌ها به هر پیام نامربوط جواب نمی‌دهیم
        await reply(update, "❓ متوجه نشدم!\nمثال: `2 بیت‌کوین` یا `500000 تومان طلا`\nیا از دکمه‌های دسته‌بندی استفاده کنید.")


async def edit_price(bot, chat_id, message_id, symbol):
    try:
        await bot.edit_message_text(price_text(symbol), chat_id=chat_id, message_id=message_id,
                                    parse_mode="Markdown", reply_markup=price_keyboard(symbol))
    except BadRequest as e:
        if "not modified" not in str(e):
            live_messages.pop(chat_id, None)
    except Forbidden:
        live_messages.pop(chat_id, None)


async def send_markdown(bot, chat_id, text):
    """ارسال با Markdown؛ اگر تلگرام متن را نپذیرفت، ساده می‌فرستد."""
    try:
        await bot.send_message(chat_id, text, parse_mode="Markdown")
    except BadRequest:
        await bot.send_message(chat_id, text.replace("*", "").replace("`", "").replace("_", ""))


async def on_button(update, context):
    query = update.callback_query
    chat_id = query.message.chat.id
    data = query.data or ""

    if data == "back_to_menu":
        await query.answer()
        live_messages.pop(chat_id, None)
        await query.edit_message_text("از دکمه‌های پایین صفحه استفاده کنید.")
        return

    action, _, arg = data.partition(":")

    if action == "delalert":
        await query.answer("🗑 حذف شد")
        if arg.isdigit():
            alerts.delete(int(arg), chat_id)
        text, markup = render_alerts(chat_id)
        try:
            await query.edit_message_text(text, parse_mode="Markdown", reply_markup=markup)
        except BadRequest:
            pass
        return

    symbol = arg
    if symbol not in ASSETS:
        await query.answer()
        return

    if action == "alert":
        current = prices.unit_toman(symbol)
        if current is None:
            await query.answer("قیمت فعلاً در دسترس نیست", show_alert=True)
            return
        await query.answer()
        context.user_data.update(alert_symbol=symbol, alert_at=time.time())
        await context.bot.send_message(
            chat_id,
            f"🔔 *هشدار {ASSETS[symbol][1]}*\n\nقیمت فعلی: `{fmt(current)}` تومان\n\n"
            "قیمت هدف را بنویسید؛ وقتی قیمت به آن رسید خبرتان می‌کنم.\n"
            "مثال: `۴۰ میلیون` یا `۱۰۰۰۰۰ دلار`",
            parse_mode="Markdown", reply_markup=CANCEL_KEYBOARD)
        return

    if action == "analyze":
        if symbol not in prices.CRYPTO or symbol in prices.STABLE:
            await query.answer("تحلیل برای این دارایی فعال نیست", show_alert=True)
            return
        wait = ANALYSIS_COOLDOWN - (time.time() - last_analysis.get(chat_id, 0))
        if wait > 0:
            await query.answer(f"⏳ {int(wait) + 1} ثانیه صبر کنید", show_alert=True)
            return
        last_analysis[chat_id] = time.time()
        await query.answer("⏳ در حال آماده‌سازی تحلیل...")
        emoji, name = ASSETS[symbol]
        try:
            text = await asyncio.to_thread(analysis.analysis_text, symbol, name, emoji)
            await send_markdown(context.bot, chat_id, text)
            chart = await asyncio.to_thread(analysis.make_chart, symbol, name)
            if chart:
                await context.bot.send_photo(
                    chat_id, photo=InputFile(io.BytesIO(chart), filename=f"{symbol}_chart.png"),
                    caption=f"📊 نمودار {name} ({prices.exchange_symbol(symbol)}/USDT)")
        except RetryAfter:
            raise
        except Exception:
            logger.exception("تحلیل %s ناموفق", symbol)
            await context.bot.send_message(chat_id, "❌ تحلیل فعلاً ممکن نشد. چند دقیقه بعد دوباره امتحان کنید.")
        return

    # refresh
    await query.answer("✅ بروز شد")
    live_messages[chat_id] = {"message_id": query.message.message_id, "symbol": symbol, "since": time.time()}
    try:
        await edit_price(context.bot, chat_id, query.message.message_id, symbol)
    except RetryAfter:
        pass  # تلگرام فعلاً اجازه ویرایش نمی‌دهد؛ آپدیت خودکار بعداً انجام می‌شود


async def live_update_job(context):
    for chat_id, info in list(live_messages.items()):
        if time.time() - info["since"] > LIVE_DURATION:
            live_messages.pop(chat_id, None)
            continue
        try:
            await edit_price(context.bot, chat_id, info["message_id"], info["symbol"])
        except RetryAfter:
            return  # محدودیت تلگرام؛ دور بعد
        except Exception as e:
            logger.warning("آپدیت پیام ناموفق: %s", e)
        await asyncio.sleep(0.05)


async def refresh_job(context):
    """درخواست‌های شبکه در ترد جدا تا ربات قفل نشود."""
    await asyncio.to_thread(context.job.data)


async def on_error(update, context):
    logger.error("خطا در ربات", exc_info=context.error)


def build_app(token: str) -> Application:
    builder = Application.builder().token(token)
    proxy = os.environ.get("TELEGRAM_PROXY")
    if proxy:
        builder = builder.proxy(proxy).get_updates_proxy(proxy)
    app = builder.build()

    # پیام‌های ویرایش‌شده و پست کانال‌ها را نادیده می‌گیریم (update.message در آن‌ها None است)
    plain_text = filters.TEXT & filters.UpdateType.MESSAGE & ~filters.COMMAND
    menu = filters.Text(MENU_TEXTS)
    cancel = filters.Text(CANCEL_TEXTS)
    profit = filters.Text([BTN_PROFIT])
    typed = plain_text & ~menu & ~cancel & ~profit
    app.add_handler(ConversationHandler(
        entry_points=[MessageHandler(profit & filters.UpdateType.MESSAGE, profit_start),
                      CommandHandler("profit", profit_start)],
        states={WAITING_ASSET: [MessageHandler(typed, profit_asset)],
                WAITING_TARGET: [MessageHandler(typed, profit_target)]},
        fallbacks=[MessageHandler(cancel, profit_cancel), CommandHandler("cancel", profit_cancel),
                   MessageHandler(menu & filters.UpdateType.MESSAGE, profit_leave),
                   CommandHandler("start", start), CommandHandler("help", help_command),
                   CommandHandler("alerts", alerts_command)],
        allow_reentry=True,
    ))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("alerts", alerts_command))
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^(refresh:|analyze:|alert:|delalert:|back_to_menu$)"))
    app.add_handler(MessageHandler(plain_text, text_handler))
    app.add_error_handler(on_error)

    for func, interval in ((prices.refresh_market, 20), (prices.refresh_crypto, 10),
                           (prices.refresh_trends, 300), (prices.refresh_fear_greed, 3600)):
        app.job_queue.run_repeating(refresh_job, interval=interval, first=1, data=func, name=func.__name__)
    app.job_queue.run_repeating(live_update_job, interval=LIVE_INTERVAL, first=LIVE_INTERVAL)
    app.job_queue.run_repeating(alert_job, interval=ALERT_INTERVAL, first=ALERT_INTERVAL)
    return app


def main():
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("متغیر BOT_TOKEN تنظیم نشده است.")
    alerts.init()
    prices.refresh_market()
    prices.refresh_crypto()
    logger.info("ربات شروع به کار کرد")
    build_app(token).run_polling()


if __name__ == "__main__":
    main()
