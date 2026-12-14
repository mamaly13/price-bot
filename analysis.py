"""تحلیل تکنیکال + تولید نمودار کندلی برای رمزارزها."""
from __future__ import annotations

import io
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.ft2font
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import requests
from matplotlib import font_manager
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from formatting import axis_decimals, decimals_for, fmt_price, pct_from
from prices import CRYPTO, STABLE, exchange_symbol, get_binance

logger = logging.getLogger(__name__)

# ---------- متن فارسی در نمودار ----------
# matplotlib قدیمی حروف فارسی را خودش نمی‌چسباند و راست‌به‌چپ نمی‌کند؛ آنجا arabic-reshaper حروف
# را می‌چسباند و python-bidi جهت را درست می‌کند. matplotlib جدید (با libraqm) این کار را خودش
# می‌کند و اگر دوباره پردازشش کنیم خراب می‌شود؛ پس فقط وقتی لازم است پردازش می‌کنیم.
_NATIVE_SHAPING = bool(getattr(matplotlib.ft2font, "__libraqm_version__", None))
try:
    import arabic_reshaper
    try:
        from bidi import get_display
    except ImportError:  # نسخه‌های قدیمی python-bidi
        from bidi.algorithm import get_display
except ImportError:  # pragma: no cover
    arabic_reshaper = None
    if not _NATIVE_SHAPING:
        logger.warning("arabic-reshaper/python-bidi نصب نیست؛ متن فارسی نمودار درست نمایش داده نمی‌شود")


def fa(text: str) -> str:
    """آماده‌سازی متن فارسی برای matplotlib (فقط اگر matplotlib خودش شکل‌دهی نمی‌کند)."""
    if _NATIVE_SHAPING or arabic_reshaper is None:
        return text
    return get_display(arabic_reshaper.reshape(text))


# ---------- فونت ----------
_FONT_DIR = Path(__file__).resolve().parent / "fonts"
_FONT_CANDIDATES = [
    _FONT_DIR / "BNazanin.ttf",
    _FONT_DIR / "B-Nazanin.ttf",
    _FONT_DIR / "bnazanin.ttf",
    _FONT_DIR / "Vazirmatn-Regular.ttf",
    Path("/usr/share/fonts/truetype/nazanin/BNazanin.ttf"),
]


def _setup_font():
    """اول B Nazanin (اگر گذاشته باشید)، بعد Vazirmatn. خروجی: FontProperties یا None."""
    for path in _FONT_CANDIDATES:
        if path.is_file():
            font_manager.fontManager.addfont(str(path))
            props = font_manager.FontProperties(fname=str(path))
            matplotlib.rcParams["font.family"] = props.get_name()
            matplotlib.rcParams["axes.unicode_minus"] = False
            logger.info("فونت نمودار: %s (%s)", props.get_name(), path.name)
            return props
    logger.warning("فونت فارسی پیدا نشد؛ متن نمودار ممکن است مربع شود")
    return None


FONT = _setup_font()

HEADERS = {"User-Agent": "Mozilla/5.0"}
CANDLES = 300      # برای EMA200 حداقل ۲۰۰ کندل لازم است (OKX تا ۳۰۰ می‌دهد)
CACHE_TTL = 120    # ثانیه
CHART_CANDLES = 80
_BARS = {"1H": "1h", "4H": "4h", "1D": "1d"}  # نام Binance و قاعده resample
# کش: (symbol, bar) -> (df, fetched_at). همیشه CANDLES کندل نگه می‌دارد؛ مصرف‌کننده‌ها خودشان tail می‌گیرند.
_candle_cache: dict[tuple[str, str], tuple[pd.DataFrame, float]] = {}
_locks: dict[tuple[str, str], threading.Lock] = {}
_locks_guard = threading.Lock()



@dataclass
class Signal:
    name: str
    bullish: bool | None  # True صعودی، False نزولی، None خنثی
    detail: str


# ---------- دریافت کندل ----------

def _to_df(rows) -> pd.DataFrame:
    """rows: لیست (ts_ms, open, high, low, close, volume) از قدیمی به جدید."""
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"].astype("int64"), unit="ms")
    return df.set_index("ts").astype(float)


def _okx_candles(symbol: str, bar: str) -> pd.DataFrame | None:
    r = requests.get("https://www.okx.com/api/v5/market/candles",
                     params={"instId": f"{exchange_symbol(symbol)}-USDT", "bar": bar, "limit": str(CANDLES)},
                     headers=HEADERS, timeout=10)
    r.raise_for_status()
    rows = r.json().get("data") or []
    # OKX جدیدترین را اول می‌دهد
    return _to_df([(x[0], x[1], x[2], x[3], x[4], x[5]) for x in reversed(rows)]) if rows else None


def _binance_candles(symbol: str, bar: str) -> pd.DataFrame | None:
    r = get_binance("https://api.binance.com/api/v3/klines",
                    params={"symbol": f"{exchange_symbol(symbol)}USDT", "interval": _BARS[bar], "limit": CANDLES})
    rows = r.json() or []
    return _to_df([(x[0], x[1], x[2], x[3], x[4], x[5]) for x in rows]) if rows else None


def _coingecko_candles(coin_id: str, bar: str) -> pd.DataFrame | None:
    """
    OHLC تقریبی از market_chart کوین‌گکو (برای نمادهایی که صرافی‌های بالا ندارند).
    کوین‌گکو برای ۲ تا ۹۰ روز داده ساعتی و برای بیشتر داده روزانه می‌دهد؛ برای همین با
    resample به تایم‌فریم می‌رسیم، نه با گروه‌بندی تعداد ثابت نقطه. حجم تقریبی است.
    """
    days = {"1H": 14, "4H": 60, "1D": 365}[bar]
    r = requests.get(f"https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart",
                     params={"vs_currency": "usd", "days": days}, headers=HEADERS, timeout=15)
    r.raise_for_status()
    data = r.json()
    points = data.get("prices") or []
    if len(points) < 40:
        return None
    price = pd.Series([p[1] for p in points], index=pd.to_datetime([p[0] for p in points], unit="ms"))
    rule = _BARS[bar].replace("1d", "1D")
    ohlc = price.resample(rule).ohlc().dropna()
    volumes = data.get("total_volumes") or []
    if volumes:
        vol = pd.Series([v[1] for v in volumes], index=pd.to_datetime([v[0] for v in volumes], unit="ms"))
        ohlc["volume"] = vol.resample(rule).last().reindex(ohlc.index).ffill().fillna(0.0)
    else:
        ohlc["volume"] = 0.0
    ohlc.index.name = "ts"
    return ohlc.tail(CANDLES)


def get_candles(symbol: str, bar: str) -> pd.DataFrame | None:
    """کندل‌های `bar` (۱H/۴H/۱D): اول OKX، بعد Binance، بعد CoinGecko. نتیجه ۲ دقیقه کش می‌شود."""
    key = (symbol, bar)
    with _locks_guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:  # دو کاربر همزمان یک درخواست تکراری نمی‌زنند
        cached = _candle_cache.get(key)
        if cached and time.time() - cached[1] < CACHE_TTL:
            return cached[0].copy()

        df, errors = None, []
        providers = [("OKX", lambda: _okx_candles(symbol, bar)),
                     ("Binance", lambda: _binance_candles(symbol, bar))]
        if symbol in CRYPTO:
            providers.append(("CoinGecko", lambda: _coingecko_candles(CRYPTO[symbol], bar)))
        for name, fetch in providers:
            try:
                df = fetch()
            except Exception as e:
                errors.append(f"{name}: {e}")
                df = None
            else:
                if df is None or len(df) < 30:
                    errors.append(f"{name}: داده کافی نبود")
                    df = None
            if df is not None:
                break
        if df is None:
            logger.warning("کندل %s %s از هیچ منبعی دریافت نشد (%s)", symbol, bar, " | ".join(errors))
            return None
        _candle_cache[key] = (df, time.time())
        return df.copy()


# ---------- اندیکاتورها ----------

def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    # بدون هیچ ضرری RSI برابر ۱۰۰ است؛ بدون هیچ حرکتی ۵۰ (نه NaN)
    out = out.mask((avg_loss == 0) & (avg_gain > 0), 100.0)
    return out.mask((avg_loss == 0) & (avg_gain == 0), 50.0)


def macd(close: pd.Series, fast=12, slow=26, signal=9):
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    hist = line - sig
    return line, sig, hist


def find_levels(df: pd.DataFrame, lookback: int = 40) -> tuple[float | None, float | None]:
    """نزدیک‌ترین حمایت و مقاومت از سقف/کف‌های محلی."""
    if len(df) < lookback + 5:
        return None, None
    window = df.iloc[-lookback:]
    highs = window["high"].values
    lows = window["low"].values
    close = float(window["close"].iloc[-1])

    resistance_candidates = []
    support_candidates = []
    for i in range(2, len(window) - 2):
        if highs[i] >= highs[i - 1] and highs[i] >= highs[i - 2] and highs[i] >= highs[i + 1] and highs[i] >= highs[i + 2]:
            if highs[i] > close:
                resistance_candidates.append(highs[i])
        if lows[i] <= lows[i - 1] and lows[i] <= lows[i - 2] and lows[i] <= lows[i + 1] and lows[i] <= lows[i + 2]:
            if lows[i] < close:
                support_candidates.append(lows[i])

    resistance = min(resistance_candidates) if resistance_candidates else None
    support = max(support_candidates) if support_candidates else None
    return support, resistance


# ---------- تحلیل یک تایم‌فریم ----------

def analyze_tf(df: pd.DataFrame, label: str) -> list[Signal]:
    signals: list[Signal] = []
    close = df["close"]
    last = float(close.iloc[-1])

    e20 = ema(close, 20)
    e50 = ema(close, 50)
    last_e20, last_e50 = float(e20.iloc[-1]), float(e50.iloc[-1])

    if last > last_e20 > last_e50:
        signals.append(Signal("EMA", True, f"قیمت بالای EMA20 و EMA50 ({label})"))
    elif last < last_e20 < last_e50:
        signals.append(Signal("EMA", False, f"قیمت زیر EMA20 و EMA50 ({label})"))
    else:
        signals.append(Signal("EMA", None, f"EMAها در هم پیچیده ({label})"))

    if len(close) >= 200:
        last_e200 = float(ema(close, 200).iloc[-1])
        if last > last_e200:
            signals.append(Signal("EMA200", True, f"قیمت بالای EMA200 — روند بلندمدت صعودی ({label})"))
        else:
            signals.append(Signal("EMA200", False, f"قیمت زیر EMA200 — روند بلندمدت نزولی ({label})"))

    last_rsi = float(rsi(close).iloc[-1])
    if np.isnan(last_rsi):
        signals.append(Signal("RSI", None, f"RSI محاسبه نشد ({label})"))
    elif last_rsi >= 70:
        signals.append(Signal("RSI", False, f"RSI={last_rsi:.0f} اشباع خرید ({label})"))
    elif last_rsi <= 30:
        signals.append(Signal("RSI", True, f"RSI={last_rsi:.0f} اشباع فروش ({label})"))
    elif last_rsi >= 55:
        signals.append(Signal("RSI", True, f"RSI={last_rsi:.0f} مومنتوم صعودی ({label})"))
    elif last_rsi <= 45:
        signals.append(Signal("RSI", False, f"RSI={last_rsi:.0f} مومنتوم نزولی ({label})"))
    else:
        signals.append(Signal("RSI", None, f"RSI={last_rsi:.0f} خنثی ({label})"))

    _, _, hist = macd(close)
    h0, h1 = float(hist.iloc[-1]), float(hist.iloc[-2])
    if h0 > 0 and h0 > h1:
        signals.append(Signal("MACD", True, f"MACD صعودی و در حال تقویت ({label})"))
    elif h0 < 0 and h0 < h1:
        signals.append(Signal("MACD", False, f"MACD نزولی و در حال تضعیف ({label})"))
    elif h0 > 0:
        signals.append(Signal("MACD", True, f"MACD بالای صفر ({label})"))
    elif h0 < 0:
        signals.append(Signal("MACD", False, f"MACD زیر صفر ({label})"))
    else:
        signals.append(Signal("MACD", None, f"MACD خنثی ({label})"))

    vol = df["volume"]
    last_vol, last_vol_ma = float(vol.iloc[-1]), float(vol.rolling(20).mean().iloc[-1])
    if last_vol_ma > 0:
        ratio = last_vol / last_vol_ma
        if ratio >= 1.5:
            price_up = last > float(close.iloc[-2])  # حجم بالا همراه با جهت قیمت
            signals.append(Signal("حجم", price_up, f"حجم {ratio:.1f}× میانگین — تأیید حرکت ({label})"))
        else:
            signals.append(Signal("حجم", None, f"حجم عادی ({ratio:.1f}× میانگین) ({label})"))

    return signals


def full_analysis(symbol: str) -> dict | None:
    """تحلیل کامل سه تایم‌فریم + سطوح."""
    tfs = [("1H", "۱ ساعته"), ("4H", "۴ ساعته"), ("1D", "روزانه")]
    all_signals: list[Signal] = []
    dfs = {}
    for bar, label in tfs:
        df = get_candles(symbol, bar)
        if df is None or len(df) < 40:
            continue
        dfs[bar] = df
        all_signals.extend(analyze_tf(df, label))

    if not all_signals:
        return None

    # سطوح از تایم‌فریم ۴ ساعته (یا ۱ ساعته)
    support = resistance = None
    for bar in ("4H", "1H", "1D"):
        if bar in dfs:
            support, resistance = find_levels(dfs[bar])
            break

    bull = sum(1 for s in all_signals if s.bullish is True)
    bear = sum(1 for s in all_signals if s.bullish is False)
    neutral = sum(1 for s in all_signals if s.bullish is None)

    if bull > bear + 1:
        bias, bias_emoji = "صعودی", "📈"
    elif bear > bull + 1:
        bias, bias_emoji = "نزولی", "📉"
    else:
        bias, bias_emoji = "خنثی / مختلط", "⚖️"

    return {
        "signals": all_signals,
        "bull": bull,
        "bear": bear,
        "neutral": neutral,
        "total": bull + bear + neutral,
        "bias": bias,
        "bias_emoji": bias_emoji,
        "support": support,
        "resistance": resistance,
        "last_price": float(dfs[next(iter(dfs))]["close"].iloc[-1]),
    }


def analysis_text(symbol: str, name: str, emoji: str) -> str:
    if symbol in STABLE:
        return (f"{emoji} *تحلیل {name}*\n\nاین یک استیبل‌کوین است و قیمتش تقریباً ثابت می‌ماند؛ "
                "تحلیل تکنیکال برای آن معنی ندارد.")
    data = full_analysis(symbol)
    if not data:
        return f"{emoji} *تحلیل {name}*\n\n❌ داده کافی برای تحلیل دریافت نشد. چند دقیقه بعد دوباره امتحان کنید."

    lines = [
        f"{emoji} *تحلیل تکنیکال {name}*",
        "",
        f"{data['bias_emoji']} جمع‌بندی: *{data['bias']}*",
        f"از {data['total']} معیار → {data['bull']} صعودی · {data['bear']} نزولی · {data['neutral']} خنثی",
        "",
        "〰️〰️〰️〰️〰️〰️〰️〰️〰️",
        "",
    ]

    for s in data["signals"]:
        icon = "🟢" if s.bullish is True else "🔴" if s.bullish is False else "⚪️"
        lines.append(f"{icon} {s.detail}")

    lines += ["", "〰️〰️〰️〰️〰️〰️〰️〰️〰️", ""]

    last = data["last_price"]
    d = decimals_for(last, data["support"], data["resistance"])  # اعشار مشترک و قابل تفکیک
    if data["support"]:
        lines.append(f"🛡️ نزدیک‌ترین حمایت: `{fmt_price(data['support'], d)}` ({pct_from(data['support'], last)})")
    if data["resistance"]:
        lines.append(f"🚧 نزدیک‌ترین مقاومت: `{fmt_price(data['resistance'], d)}` ({pct_from(data['resistance'], last)})")
    lines.append(f"💵 قیمت فعلی: `{fmt_price(last, d)}` USDT")

    lines += [
        "",
        "_⚠️ این تحلیل صرفاً آموزشی است و توصیه مالی یا سیگنال خرید/فروش نیست._",
        "",
        "یار همیشگی شما ، کافی نت خوشبخت",
    ]
    return "\n".join(lines)


# ---------- نمودار ----------

def make_chart(symbol: str, name: str) -> bytes | None:
    """نمودار کندلی ۴ ساعته (یا ۱ ساعته) + EMA و سطوح حمایت/مقاومت. فقط از Figure استفاده می‌کند
    (نه pyplot) تا هم‌زمان در چند ترد امن باشد."""
    if symbol in STABLE:
        return None
    bar, bar_label = "4H", "۴ ساعته"
    df = get_candles(symbol, bar)
    if df is None or len(df) < 30:
        bar, bar_label = "1H", "۱ ساعته"
        df = get_candles(symbol, bar)
    if df is None or len(df) < 30:
        return None

    # اندیکاتورها روی همه کندل‌ها محاسبه می‌شوند تا ابتدای نمودار هم دقیق باشد، بعد برش می‌خورند
    e20, e50 = ema(df["close"], 20), ema(df["close"], 50)
    support, resistance = find_levels(df)
    last = float(df["close"].iloc[-1])
    d = decimals_for(last, support, resistance)
    view = df.tail(CHART_CANDLES)
    x = mdates.date2num(view.index.to_pydatetime())
    colors = np.where(view["close"] >= view["open"], "#26a69a", "#ef5350")

    fig = Figure(figsize=(10, 5.5), dpi=120)
    fig.patch.set_facecolor("#1e1e2e")
    ax = fig.add_subplot(111)
    ax.set_facecolor("#1e1e2e")

    ax.vlines(x, view["low"], view["high"], colors=colors, linewidth=0.8)
    ax.vlines(x, view["open"], view["close"], colors=colors, linewidth=3.2)
    ax.plot(x, e20.tail(CHART_CANDLES), color="#42a5f5", linewidth=1.2, label="EMA 20")
    ax.plot(x, e50.tail(CHART_CANDLES), color="#ffb300", linewidth=1.2, label="EMA 50")
    if support:
        ax.axhline(support, color="#66bb6a", linestyle="--", linewidth=1, alpha=0.85,
                   label=fa(f"حمایت {fmt_price(support, d)}"))
    if resistance:
        ax.axhline(resistance, color="#ef5350", linestyle="--", linewidth=1, alpha=0.85,
                   label=fa(f"مقاومت {fmt_price(resistance, d)}"))

    ax.set_title(fa(f"{name} — {exchange_symbol(symbol)}/USDT — تایم‌فریم {bar_label}"), color="white", fontsize=13, pad=10,
                 fontproperties=FONT)
    ax.tick_params(colors="#b0b0b0", labelsize=8)
    for side in ("bottom", "top", "left", "right"):
        ax.spines[side].set_color("#444")
    axis_d = axis_decimals(last)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_price(v, axis_d)))  # بدون نماد علمی (3e-6)
    ax.xaxis_date()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d %H:%M"))
    fig.autofmt_xdate(rotation=25)
    ax.margins(x=0.02)
    ax.legend(loc="upper left", fontsize=8, facecolor="#2a2a3c", edgecolor="#444", labelcolor="white", prop=FONT)
    ax.grid(True, alpha=0.15, color="white")

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor=fig.get_facecolor())
    return buf.getvalue()
