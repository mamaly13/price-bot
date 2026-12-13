"""ربات تلگرام قیمت لحظه‌ای - کافی نت خوشبخت"""
import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, KeyboardButton, ReplyKeyboardMarkup, Update
from telegram.error import BadRequest, Forbidden, RetryAfter
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          ConversationHandler, MessageHandler, filters)

import alerts
import analysis
import prices
from parsing import ALIASES, normalize, parse_asset, parse_price

logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s", level=logging.INFO)
# httpx آدرس کامل درخواست (شامل توکن ربات) را لاگ می‌کند
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("bot")

FOOTER = "یار همیشگی شما ، کافی نت خوشبخت"
TEHRAN = timezone(timedelta(hours=3, minutes=30))
LIVE_INTERVAL = 30       # آپدیت خودکار پیام باز (ثانیه)
LIVE_DURATION = 600      # مدت آپدیت خودکار
STALE_AFTER = 180
WAITING_ASSET, WAITING_TARGET, WAITING_ALERT = range(3)
last_analysis: dict = {}  # محدودیت درخواست هر کاربر
live_messages: dict = {}  # chat_id -> {message_id, symbol, since}

ASSETS = {  # نماد: (ایموجی, نام)
    "BTC": ("₿", "بیت‌کوین"), "ETH": ("⟠", "اتریوم"),
    "BNB": ("🟡", "بایننس کوین"), "SOL": ("◎", "سولانا"),
    "XRP": ("💧", "ریپل"), "ADA": ("🔵", "کاردانو"),
    "DOGE": ("🐶", "دوج‌کوین"), "TRX": ("🔷", "ترون"),
    "TON": ("💎", "تون‌کوین"), "LTC": ("Ł", "لایت‌کوین"),
    "USD": ("🇺🇸", "دلار آمریکا"), "EUR": ("🇪🇺", "یورو"),
    "GOLD24": ("🥇", "طلای ۲۴ عیار"), "GOLD18": ("🏅", "طلای ۱۸ عیار"),
    "SEKKE_EMAM": ("🪙", "سکه امام"), "SEKKE_BAHAR": ("🪙", "سکه تمام بهار آزادی"),
    "SILVER": ("🥈", "نقره"), "STARS": ("⭐", "استارز تلگرام"), "FEAR_GREED": ("🧠", "شاخص ترس و طمع"),
}
UNITS = {"GOLD24": "گرم", "GOLD18": "گرم", "SILVER": "گرم", "SEKKE_EMAM": "عدد", "SEKKE_BAHAR": "عدد", "STARS": "عدد"}

BTN_PROFIT = "📊 ماشین حساب سود و ضرر"
BTN_CANCEL = "❌ انصراف"
BTN_ADDRESS, BTN_HELP, BTN_HOME = "📍 آدرس", "📖 راهنما", "🏠 منوی اصلی"
BUTTONS = {f"{emoji} {name}": symbol for symbol, (emoji, name) in ASSETS.items()}
BUTTONS["🥈 نقره ۹۹۹"] = "SILVER"  # کیبورد قدیمیِ کاربران
BTN_ALERT, BTN_LIST, BTN_SUMMARY = "🔔 هشدار قیمت", "📝 هشدارهای من", "📋 خلاصه بازار"
MENU_TEXTS = [*BUTTONS, BTN_ADDRESS, BTN_HELP, BTN_HOME, BTN_LIST, BTN_SUMMARY]


# ---------- متن‌ها ----------

def fmt(n: float) -> str:
    if n >= 100:
        return f"{n:,.0f}"
    if n >= 1:
        return f"{n:,.2f}"
    return f"{n:.8f}".rstrip("0").rstrip(".")


def now_line() -> str:
    return f"🕐 زمان نمایش: `{datetime.now(TEHRAN):%H:%M:%S}`"


def stale(item) -> str:
    age = time.time() - item["at"]
    return f"\n⚠️ _قیمت قدیمی است ({int(age // 60)} دقیقه پیش)_" if age > STALE_AFTER else ""


def signed(x: float) -> str:
    return f"{'🟢' if x > 0 else '🔴' if x < 0 else '⚪️'} {x:+.2f}%"


def fear_greed_text() -> str:
    value = prices.fear_greed.get("value")
    if value is None:
        return ""
    for limit, label in ((24, "😱 ترس شدید"), (44, "😨 ترس"), (55, "😐 خنثی"), (74, "😊 طمع"), (100, "🤑 طمع شدید")):
        if value <= limit:
            return f"{label} — *{value}/100*"
    return ""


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
        usd = prices.market["USD"]
        examples = "\n".join(f"• {n} استارز ≈ `{fmt(n * toman)}` تومان" for n in (100, 500, 1000))
        body = (f"💵 هر استارز: `{prices.STARS_USD}` USD\n🟢 هر استارز: `{fmt(toman)}` تومان{stale(usd)}\n\n"
                f"📦 مثال:\n{examples}\n\n_نرخ تقریبی خرید از مسیر وب است؛ قیمت اپ ممکن است بیشتر باشد._")
    elif symbol in prices.CRYPTO:
        coin, usd = prices.crypto[symbol], prices.market["USD"]
        older = min(coin, usd, key=lambda i: i["at"])
        body = (f"💵 به دلار: `{fmt(coin['usd'])}` USD\n"
                f"🟢 به تومان: `{fmt(toman)}` تومان{stale(older)}\n\n"
                f"تغییر ۲۴ ساعته: {signed(coin['change'])}")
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
        for s, (emoji, name) in ASSETS.items():
            unit = prices.unit_toman(s)
            if unit:
                lines.append(f"{emoji} {name}: `{fmt(value / unit)}` {UNITS.get(s, '')}")
        return "\n".join(lines) if len(lines) > 2 else "❌ قیمت‌ها فعلاً در دسترس نیستند."
    emoji, name = ASSETS[symbol]
    unit = prices.unit_toman(symbol)
    if unit is None:
        return f"❌ قیمت {name} فعلاً در دسترس نیست."
    label = UNITS.get(symbol, "")
    if is_money:
        return f"{emoji} *{fmt(value)} تومان*\n\n🔸 معادل: `{fmt(value / unit)}` {label} {name}"
    amount = f"{value:,.8f}".rstrip("0").rstrip(".")
    return f"{emoji} *{' '.join(filter(None, [amount, label, name]))}*\n\n🟢 معادل: `{fmt(value * unit)}` تومان"


HELP = f"""📖 *راهنما*

📊 *ماشین حساب سود و ضرر:* دکمه اول منو را بزنید.
مقدار: `۰.۰۵ بیت‌کوین` یا `۵ گرم طلا`
مبلغ: `۳ میلیون طلا` یا `500000 تومان نقره`

🧮 *تبدیل سریع:*
`2 بیت‌کوین`
`10 گرم نقره`
`500000 تومان بیت‌کوین`
`100000 تومان`

📈 *تحلیل و نمودار:* قیمت یک رمزارز را باز کنید و «تحلیل و نمودار» را بزنید.
🔔 *هشدار قیمت:* وقتی قیمت به هدف برسد پیام می‌گیرید.

پیام قیمت تا ۱۰ دقیقه خودکار آپدیت می‌شود.

{FOOTER}"""


# ---------- کیبوردها ----------

def main_keyboard() -> ReplyKeyboardMarkup:
    names = [f"{e} {n}" for e, n in ASSETS.values()]
    rows = [[BTN_PROFIT], [BTN_ALERT, BTN_LIST], [BTN_SUMMARY]]
    rows += [names[i:i + 2] for i in range(0, len(names), 2)]
    rows += [[BTN_ADDRESS, BTN_HELP], [BTN_HOME]]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True,
                               input_field_placeholder="ارز یا مبلغ مورد نظر را بنویسید...")


CANCEL_KEYBOARD = ReplyKeyboardMarkup([[KeyboardButton(BTN_CANCEL)]], resize_keyboard=True)


def price_keyboard(symbol: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("🔄 بروزرسانی", callback_data=f"refresh:{symbol}")]]
    if symbol in prices.CRYPTO:
        rows.append([InlineKeyboardButton("📈 تحلیل و نمودار", callback_data=f"an:{symbol}:4H")])
    rows.append([InlineKeyboardButton("🔙 بستن", callback_data="back_to_menu")])
    return InlineKeyboardMarkup(rows)


async def reply(update: Update, text: str, keyboard=None):
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=keyboard or main_keyboard())


# ---------- ماشین حساب ----------

async def profit_start(update, context):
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
    context.user_data.update(symbol=symbol, quantity=quantity, capital=quantity * unit, price=unit)
    await reply(update, f"✅ ثبت شد: `{fmt(quantity)}` {UNITS.get(symbol, 'واحد')} *{ASSETS[symbol][1]}*\n"
                        f"ارزش فعلی: `{fmt(quantity * unit)}` تومان\n"
                        f"قیمت هر واحد: `{fmt(unit)}` تومان\n\n"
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
                        f"{result}: `{fmt(abs(profit))}` تومان ({profit / data['capital'] * 100:+.2f}%)\n\n"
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

def alert_value(symbol, unit):
    """قیمت تازه برای بررسی هشدار؛ داده قدیمی = None."""
    source = "USD" if symbol == "STARS" else symbol
    items = [prices.crypto.get(symbol)] if symbol in prices.CRYPTO else [prices.market.get(source)]
    if symbol in prices.CRYPTO and unit == "toman":
        items.append(prices.market.get("USD"))
    if any(not i or time.time() - i["at"] > STALE_AFTER for i in items):
        return None
    return items[0]["usd"] if unit == "usd" else prices.unit_toman(symbol)


def parse_alert(text):
    """«بیت‌کوین 70000 دلار» یا «طلای 18 30 میلیون» ← (نماد, هدف, واحد)."""
    words = normalize(text).split()
    for i in range(len(words) - 1, 0, -1):
        symbol = ALIASES.get(" ".join(words[:i]))
        price = parse_price(" ".join(words[i:]))
        if symbol and price:
            target, unit = price
            if unit == "usd" and symbol not in prices.CRYPTO:
                return None
            return symbol, target, unit
    return None


def unit_name(unit):
    return "دلار" if unit == "usd" else "تومان"


async def alert_start(update, context):
    await reply(update, "🔔 دارایی و قیمت هدف را بنویسید:\n`بیت‌کوین 70000 دلار`\n`دلار 300 هزار`\n"
                        "`طلای 18 30 میلیون`", CANCEL_KEYBOARD)
    return WAITING_ALERT


async def alert_save(update, context):
    parsed = parse_alert(update.message.text)
    if not parsed:
        await reply(update, "متوجه نشدم 😕 مثال: `بیت‌کوین 70000 دلار`", CANCEL_KEYBOARD)
        return WAITING_ALERT
    symbol, target, unit = parsed
    current = alert_value(symbol, unit)
    if current is None:
        await reply(update, "❌ قیمت فعلی در دسترس نیست. بعداً امتحان کنید.")
    elif not alerts.add(update.effective_chat.id, symbol, target, unit, target > current):
        await reply(update, f"حداکثر {alerts.LIMIT} هشدار می‌توانید داشته باشید.")
    else:
        await reply(update, f"✅ وقتی {ASSETS[symbol][1]} به `{fmt(target)}` {unit_name(unit)} برسد خبر می‌دهم.\n"
                            f"قیمت فعلی: `{fmt(current)}`")
    return ConversationHandler.END


async def alert_list(update, context):
    rows = alerts.of(update.effective_chat.id)
    if not rows:
        await reply(update, "هشدار فعالی ندارید.")
        return
    buttons = [[InlineKeyboardButton(f"❌ {ASSETS[s][1]} — {fmt(t)} {unit_name(u)}", callback_data=f"del:{i}")]
               for i, s, t, u in rows]
    await reply(update, "برای حذف، روی هشدار بزنید:", InlineKeyboardMarkup(buttons))


async def alert_job(context):
    for alert_id, chat, symbol, target, unit, above in alerts.every():
        current = alert_value(symbol, unit)
        if current is None or not (current >= target if above else current <= target):
            continue
        try:
            await context.bot.send_message(
                chat, f"🔔 {ASSETS[symbol][1]} به هدف رسید!\nقیمت: {fmt(current)} {unit_name(unit)}")
        except Forbidden:
            pass
        except Exception as e:
            logger.warning("ارسال هشدار ناموفق: %s", e)
            continue
        alerts.delete(alert_id, chat)


# ---------- تحلیل ----------

async def show_analysis(update, context):
    query = update.callback_query
    # دکمه‌های قدیمی: analyze:BTC
    _, symbol, tf = (query.data + ":4H").split(":")[:3]
    if symbol not in prices.CRYPTO or tf not in analysis.TIMEFRAMES:
        await query.answer()
        return
    user = query.from_user.id
    if time.time() - last_analysis.get(user, 0) < 4:
        await query.answer("چند ثانیه صبر کنید")
        return
    last_analysis[user] = time.time()
    await query.answer("⏳ در حال تحلیل...")
    try:
        image, text = await asyncio.to_thread(analysis.report, symbol, tf)
    except Exception as e:
        logger.warning("تحلیل ناموفق: %s", e)
        await query.message.reply_text("❌ داده تحلیل در دسترس نیست. بعداً امتحان کنید.")
        return
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f"an:{symbol}:{key}")
                                      for key, (label, _) in analysis.TIMEFRAMES.items()]])
    if query.message.photo:
        try:
            await query.edit_message_media(InputMediaPhoto(image, caption=text, parse_mode="Markdown"),
                                           reply_markup=keyboard)
        except BadRequest as e:
            if "not modified" not in str(e):
                raise
    else:
        await query.message.reply_photo(image, caption=text, parse_mode="Markdown", reply_markup=keyboard)


def summary_text():
    lines = ["📋 *خلاصه بازار*", ""]
    for symbol in ("USD", "EUR", "GOLD18", "SEKKE_EMAM", "SILVER", "STARS", "BTC", "ETH", "TON"):
        value = prices.unit_toman(symbol)
        if value:
            item = prices.crypto[symbol] if symbol in prices.CRYPTO else prices.market["USD" if symbol == "STARS" else symbol]
            mark = " ⚠️ قدیمی" if time.time() - item["at"] > STALE_AFTER else ""
            lines.append(f"{ASSETS[symbol][0]} {ASSETS[symbol][1]}: `{fmt(value)}` تومان{mark}")
    return "\n".join([*lines, "", now_line(), "", FOOTER])


# ---------- هندلرهای اصلی ----------

async def start(update, context):
    await reply(update, "👋 سلام!\nاز دکمه‌ها استفاده کنید یا مستقیم بنویسید (مثل `2 بیت‌کوین`).")
    return ConversationHandler.END


async def help_command(update, context):
    await reply(update, HELP)
    return ConversationHandler.END


async def text_handler(update, context):
    text = update.message.text.strip()
    if text in BUTTONS:
        symbol = BUTTONS[text]
        sent = await update.message.reply_text(price_text(symbol), parse_mode="Markdown",
                                               reply_markup=price_keyboard(symbol))
        live_messages[sent.chat_id] = {"message_id": sent.message_id, "symbol": symbol, "since": time.time()}
    elif text == BTN_SUMMARY:
        await reply(update, summary_text())
    elif text == BTN_LIST:
        await alert_list(update, context)
    elif text == BTN_HELP:
        await reply(update, HELP)
    elif text == BTN_HOME:
        await reply(update, "👋 منوی اصلی")
    elif text == BTN_ADDRESS:
        await reply(update, "[🗺 مسیریابی با نشان](https://nshn.ir/d1sb1VKlWJJNOT)")
    elif parsed := parse_asset(text):
        await reply(update, conversion_text(*parsed))
    else:
        await reply(update, "❓ متوجه نشدم!\nمثال: `2 بیت‌کوین` یا `500000 تومان طلا`")


async def edit_price(bot, chat_id, message_id, symbol):
    try:
        await bot.edit_message_text(price_text(symbol), chat_id=chat_id, message_id=message_id,
                                    parse_mode="Markdown", reply_markup=price_keyboard(symbol))
    except BadRequest as e:
        if "not modified" not in str(e):
            live_messages.pop(chat_id, None)
    except Forbidden:
        live_messages.pop(chat_id, None)


async def on_button(update, context):
    query = update.callback_query
    chat_id = query.message.chat.id
    if query.data.startswith("del:"):
        alerts.delete(int(query.data[4:]), chat_id)
        await query.answer("حذف شد")
        await query.edit_message_text("✅ هشدار حذف شد.")
        return
    if query.data == "back_to_menu":
        await query.answer()
        live_messages.pop(chat_id, None)
        await query.edit_message_text("از دکمه‌های پایین صفحه استفاده کنید.")
        return
    symbol = query.data.split(":", 1)[1]
    if symbol not in ASSETS:
        await query.answer()
        return
    await query.answer("✅ بروز شد")
    live_messages[chat_id] = {"message_id": query.message.message_id, "symbol": symbol, "since": time.time()}
    await edit_price(context.bot, chat_id, query.message.message_id, symbol)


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
    alerts.init()
    app = builder.build()

    menu = filters.Text(MENU_TEXTS)
    cancel = filters.Text([BTN_CANCEL, "انصراف"])
    profit = filters.Text([BTN_PROFIT])
    alert = filters.Text([BTN_ALERT])
    typed = filters.TEXT & ~filters.COMMAND & ~menu & ~cancel & ~profit & ~alert
    app.add_handler(ConversationHandler(
        entry_points=[MessageHandler(profit, profit_start), CommandHandler("profit", profit_start),
                      MessageHandler(alert, alert_start)],
        states={WAITING_ASSET: [MessageHandler(typed, profit_asset)],
                WAITING_TARGET: [MessageHandler(typed, profit_target)],
                WAITING_ALERT: [MessageHandler(typed, alert_save)]},
        fallbacks=[MessageHandler(cancel, profit_cancel), CommandHandler("cancel", profit_cancel),
                   MessageHandler(menu, profit_leave), CommandHandler("start", start),
                   CommandHandler("help", help_command)],
        allow_reentry=True,
    ))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^(refresh:|del:|back_to_menu$)"))
    app.add_handler(CallbackQueryHandler(show_analysis, pattern=r"^(an|analyze):"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_error_handler(on_error)

    for func, interval in ((prices.refresh_market, 20), (prices.refresh_crypto, 10),
                           (prices.refresh_fear_greed, 3600)):
        app.job_queue.run_repeating(refresh_job, interval=interval, first=1, data=func, name=func.__name__)
    app.job_queue.run_repeating(live_update_job, interval=LIVE_INTERVAL, first=LIVE_INTERVAL)
    app.job_queue.run_repeating(alert_job, interval=20, first=15)
    return app


def main():
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("متغیر BOT_TOKEN تنظیم نشده است.")
    prices.refresh_market()
    prices.refresh_crypto()
    logger.info("ربات شروع به کار کرد")
    build_app(token).run_polling()


if __name__ == "__main__":
    main()
