"""تحلیل تکنیکال حرفه‌ای + تولید نمودار کندلی برای رمزارزها."""
from __future__ import annotations

import io
import logging
import time
from dataclasses import dataclass

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import requests

logger = logging.getLogger(__name__)

# ---------- فونت فارسی نمودار ----------
from pathlib import Path
from matplotlib import font_manager

def _setup_persian_font():
    """اول B Nazanin، بعد Vazirmatn."""
    base = Path(__file__).resolve().parent / "fonts"
    candidates = [
        base / "BNazanin.ttf",
        base / "B-Nazanin.ttf",
        base / "bnazanin.ttf",
        base / "Vazirmatn-Regular.ttf",
        Path("/usr/share/fonts/truetype/nazanin/BNazanin.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            font_manager.fontManager.addfont(str(path))
            name = font_manager.FontProperties(fname=str(path)).get_name()
            plt.rcParams["font.family"] = name
            plt.rcParams["axes.unicode_minus"] = False
            logger.info("فونت نمودار: %s (%s)", name, path.name)
            return name
    logger.warning("فونت فارسی پیدا نشد؛ متن نمودار ممکن است مربع شود")
    return None

_PERSIAN_FONT = _setup_persian_font()

HEADERS = {"User-Agent": "Mozilla/5.0"}
# کش کندل: (symbol, bar) -> (df, fetched_at)
_candle_cache: dict[tuple[str, str], tuple[pd.DataFrame, float]] = {}
CACHE_TTL = 120  # ثانیه

CG_IDS = {
    "TON": "the-open-network", "USDT": "tether", "USDC": "usd-coin",
    "AVAX": "avalanche-2", "LINK": "chainlink", "SHIB": "shiba-inu",
    "DOT": "polkadot", "MATIC": "matic-network", "NEAR": "near",
    "ATOM": "cosmos", "UNI": "uniswap", "APT": "aptos", "ARB": "arbitrum",
    "OP": "optimism", "SUI": "sui", "PEPE": "pepe", "NOT": "notcoin",
    "BCH": "bitcoin-cash", "XLM": "stellar", "FIL": "filecoin", "AAVE": "aave",
}

def _coingecko_candles(coin_id: str, bar: str, limit: int = 120) -> pd.DataFrame | None:
    """ساخت تقریبی OHLCV از market_chart کوین‌گکو (برای TON و نمادهای بدون صرافی)."""
    days = {"1H": 5, "4H": 30, "1D": 180}.get(bar, 30)
    try:
        r = requests.get(
            f"https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart",
            params={"vs_currency": "usd", "days": days},
            headers=HEADERS,
            timeout=15,
        )
        r.raise_for_status()
        prices = r.json().get("prices") or []
        volumes = {int(v[0]): v[1] for v in (r.json().get("total_volumes") or [])}
        if len(prices) < 40:
            return None
        # نمونه‌برداری به صورت کندل تقریبی
        step = {"1H": 1, "4H": 4, "1D": 24}.get(bar, 1)
        # market_chart تقریباً هر ~5 دقیقه تا ساعتی نقطه دارد
        rows = []
        i = 0
        while i < len(prices):
            chunk = prices[i:i + max(step, 1)]
            if not chunk:
                break
            vals = [c[1] for c in chunk]
            ts = pd.to_datetime(int(chunk[0][0]), unit="ms")
            rows.append({
                "ts": ts,
                "open": vals[0],
                "high": max(vals),
                "low": min(vals),
                "close": vals[-1],
                "volume": float(volumes.get(int(chunk[0][0]), 0) or 0),
            })
            i += max(step, 1)
        if len(rows) < 30:
            return None
        df = pd.DataFrame(rows[-limit:]).set_index("ts")
        return df
    except Exception as e:
        logger.warning("CoinGecko candles %s: %s", coin_id, e)
        return None



@dataclass
class Signal:
    name: str
    bullish: bool | None  # True صعودی، False نزولی، None خنثی
    detail: str


def _okx_candles(symbol: str, bar: str, limit: int = 120) -> pd.DataFrame | None:
    """دریافت کندل از OKX. bar: 1H, 4H, 1D"""
    key = (symbol, bar)
    now = time.time()
    if key in _candle_cache:
        df, ts = _candle_cache[key]
        if now - ts < CACHE_TTL:
            return df.copy()

    # اول OKX، اگر نبود Binance
    df = None
    try:
        r = requests.get(
            "https://www.okx.com/api/v5/market/candles",
            params={"instId": f"{symbol}-USDT", "bar": bar, "limit": str(limit)},
            headers=HEADERS,
            timeout=10,
        )
        r.raise_for_status()
        rows = r.json().get("data") or []
        if len(rows) >= 30:
            data = []
            for row in reversed(rows):
                data.append({
                    "ts": pd.to_datetime(int(row[0]), unit="ms"),
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                })
            df = pd.DataFrame(data).set_index("ts")
    except Exception as e:
        logger.debug("OKX candles %s %s: %s", symbol, bar, e)

    if df is None:
        interval = {"1H": "1h", "4H": "4h", "1D": "1d"}.get(bar, "1h")
        try:
            r = requests.get(
                "https://api.binance.com/api/v3/klines",
                params={"symbol": f"{symbol}USDT", "interval": interval, "limit": limit},
                headers=HEADERS,
                timeout=10,
            )
            r.raise_for_status()
            rows = r.json() or []
            if len(rows) >= 30:
                data = []
                for row in rows:
                    data.append({
                        "ts": pd.to_datetime(int(row[0]), unit="ms"),
                        "open": float(row[1]),
                        "high": float(row[2]),
                        "low": float(row[3]),
                        "close": float(row[4]),
                        "volume": float(row[5]),
                    })
                df = pd.DataFrame(data).set_index("ts")
        except Exception as e:
            logger.debug("Binance candles %s %s: %s", symbol, bar, e)

    if df is None or len(df) < 30:
        coin_id = CG_IDS.get(symbol)
        if coin_id:
            df = _coingecko_candles(coin_id, bar, limit)
    if df is None or len(df) < 30:
        return None
    _candle_cache[key] = (df, now)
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
    return 100 - (100 / (1 + rs))


def macd(close: pd.Series, fast=12, slow=26, signal=9):
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    hist = line - sig
    return line, sig, hist


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def find_levels(df: pd.DataFrame, lookback: int = 40) -> tuple[float | None, float | None]:
    """نزدیک‌ترین حمایت و مقاومت از سقف/کف‌های محلی."""
    if len(df) < lookback + 5:
        return None, None
    window = df.iloc[-lookback:]
    # سقف‌ها و کف‌های ساده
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

    # EMA
    e20 = ema(close, 20)
    e50 = ema(close, 50)
    e200 = ema(close, 200) if len(close) >= 200 else None
    last_e20, last_e50 = float(e20.iloc[-1]), float(e50.iloc[-1])

    if last > last_e20 > last_e50:
        signals.append(Signal("EMA", True, f"قیمت بالای EMA20 و EMA50 ({label})"))
    elif last < last_e20 < last_e50:
        signals.append(Signal("EMA", False, f"قیمت زیر EMA20 و EMA50 ({label})"))
    else:
        signals.append(Signal("EMA", None, f"EMAها در هم پیچیده ({label})"))

    if e200 is not None:
        last_e200 = float(e200.iloc[-1])
        if last > last_e200:
            signals.append(Signal("EMA200", True, f"قیمت بالای EMA200 — روند بلندمدت صعودی ({label})"))
        else:
            signals.append(Signal("EMA200", False, f"قیمت زیر EMA200 — روند بلندمدت نزولی ({label})"))

    # RSI
    r = rsi(close)
    last_rsi = float(r.iloc[-1])
    if last_rsi >= 70:
        signals.append(Signal("RSI", False, f"RSI={last_rsi:.0f} اشباع خرید ({label})"))
    elif last_rsi <= 30:
        signals.append(Signal("RSI", True, f"RSI={last_rsi:.0f} اشباع فروش ({label})"))
    elif last_rsi >= 55:
        signals.append(Signal("RSI", True, f"RSI={last_rsi:.0f} مومنتوم صعودی ({label})"))
    elif last_rsi <= 45:
        signals.append(Signal("RSI", False, f"RSI={last_rsi:.0f} مومنتوم نزولی ({label})"))
    else:
        signals.append(Signal("RSI", None, f"RSI={last_rsi:.0f} خنثی ({label})"))

    # MACD
    macd_line, signal_line, hist = macd(close)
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

    # حجم
    vol = df["volume"]
    vol_ma = vol.rolling(20).mean()
    last_vol, last_vol_ma = float(vol.iloc[-1]), float(vol_ma.iloc[-1])
    if last_vol_ma > 0:
        ratio = last_vol / last_vol_ma
        if ratio >= 1.5:
            # حجم بالا همراه با جهت قیمت
            price_up = last > float(close.iloc[-2])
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
        df = _okx_candles(symbol, bar)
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
    total = bull + bear + neutral

    if bull > bear + 1:
        bias = "صعودی"
        bias_emoji = "📈"
    elif bear > bull + 1:
        bias = "نزولی"
        bias_emoji = "📉"
    else:
        bias = "خنثی / مختلط"
        bias_emoji = "⚖️"

    return {
        "signals": all_signals,
        "bull": bull,
        "bear": bear,
        "neutral": neutral,
        "total": total,
        "bias": bias,
        "bias_emoji": bias_emoji,
        "support": support,
        "resistance": resistance,
        "dfs": dfs,
        "last_price": float(dfs[next(iter(dfs))]["close"].iloc[-1]) if dfs else None,
    }


def analysis_text(symbol: str, name: str, emoji: str) -> str:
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

    lines.append("")
    lines.append("〰️〰️〰️〰️〰️〰️〰️〰️〰️")
    lines.append("")

    if data["support"]:
        lines.append(f"🛡️ نزدیک‌ترین حمایت: `{data['support']:,.4f}`")
    if data["resistance"]:
        lines.append(f"🚧 نزدیک‌ترین مقاومت: `{data['resistance']:,.4f}`")
    if data["last_price"]:
        lines.append(f"💵 قیمت فعلی: `{data['last_price']:,.4f}` USDT")

    lines += [
        "",
        "_⚠️ این تحلیل صرفاً آموزشی است و توصیه مالی یا سیگنال خرید/فروش نیست._",
        "",
        "یار همیشگی شما ، کافی نت خوشبخت",
    ]
    return "\n".join(lines)


# ---------- نمودار ----------

def make_chart(symbol: str, name: str) -> bytes | None:
    """نمودار کندلی ۴ ساعته + EMA و سطوح حمایت/مقاومت."""
    df = _okx_candles(symbol, "4H", limit=80)
    if df is None or len(df) < 30:
        df = _okx_candles(symbol, "1H", limit=80)
    if df is None or len(df) < 30:
        return None

    close = df["close"]
    e20 = ema(close, 20)
    e50 = ema(close, 50)
    support, resistance = find_levels(df)

    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=120)
    fig.patch.set_facecolor("#1e1e2e")
    ax.set_facecolor("#1e1e2e")

    # کندل‌ها
    width = 0.0008 * (df.index[-1] - df.index[0]).total_seconds() / 3600
    for i, (ts, row) in enumerate(df.iterrows()):
        color = "#26a69a" if row["close"] >= row["open"] else "#ef5350"
        ax.plot([ts, ts], [row["low"], row["high"]], color=color, linewidth=0.8)
        ax.plot([ts, ts], [row["open"], row["close"]], color=color, linewidth=3.2)

    ax.plot(df.index, e20, color="#42a5f5", linewidth=1.2, label="EMA 20")
    ax.plot(df.index, e50, color="#ffb300", linewidth=1.2, label="EMA 50")

    if support:
        ax.axhline(support, color="#66bb6a", linestyle="--", linewidth=1, alpha=0.85, label=f"حمایت {support:,.2f}")
    if resistance:
        ax.axhline(resistance, color="#ef5350", linestyle="--", linewidth=1, alpha=0.85, label=f"مقاومت {resistance:,.2f}")

    fp = font_manager.FontProperties(fname=str(Path(__file__).resolve().parent / "fonts" / "Vazirmatn-Regular.ttf")) if (Path(__file__).resolve().parent / "fonts" / "Vazirmatn-Regular.ttf").is_file() else None
    # prefer B Nazanin if present
    for bn in ("BNazanin.ttf", "B-Nazanin.ttf", "bnazanin.ttf"):
        bp = Path(__file__).resolve().parent / "fonts" / bn
        if bp.is_file():
            fp = font_manager.FontProperties(fname=str(bp))
            break
    ax.set_title(f"{name} ({symbol}/USDT) — تایم‌فریم ۴ ساعته", color="white", fontsize=13, pad=10, fontproperties=fp)
    ax.tick_params(colors="#b0b0b0", labelsize=8)
    ax.spines["bottom"].set_color("#444")
    ax.spines["top"].set_color("#444")
    ax.spines["left"].set_color("#444")
    ax.spines["right"].set_color("#444")
    ax.yaxis.label.set_color("#b0b0b0")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d %H:%M"))
    fig.autofmt_xdate(rotation=25)
    leg = ax.legend(loc="upper left", fontsize=8, facecolor="#2a2a3c", edgecolor="#444", labelcolor="white", prop=fp)
    if fp:
        for t in leg.get_texts():
            t.set_fontproperties(fp)
    ax.grid(True, alpha=0.15, color="white")

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.read()
