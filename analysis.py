"""تحلیل تکنیکال و رسم نمودار رمزارزها."""
import io
import logging
import threading
import time
from pathlib import Path

import matplotlib
from matplotlib import font_manager
from matplotlib.figure import Figure

import prices

logger = logging.getLogger(__name__)
TIMEFRAMES = {"1H": ("۱ ساعته", 60), "4H": ("۴ ساعته", 240), "1D": ("روزانه", 1440)}
_cache: dict = {}
_lock = threading.Lock()  # رسم هم‌زمان در matplotlib امن نیست

# فونت: اول B Nazanin (اگر در پوشه fonts باشد)، بعد Vazirmatn
for _name in ("BNazanin.ttf", "B-Nazanin.ttf", "bnazanin.ttf", "Vazirmatn-Regular.ttf"):
    _path = Path(__file__).resolve().parent / "fonts" / _name
    if _path.is_file():
        font_manager.fontManager.addfont(str(_path))
        matplotlib.rcParams["font.family"] = [font_manager.FontProperties(fname=str(_path)).get_name(), "DejaVu Sans"]
        matplotlib.rcParams["axes.unicode_minus"] = False
        break

BACKGROUND = "#1e1e2e"


def candles(symbol, tf):
    """کندل‌های بسته‌شده، قدیم به جدید: (زمان, open, high, low, close, volume)."""
    cached = _cache.get((symbol, tf))
    if cached and time.time() - cached[0] < 60:
        return cached[1]
    try:
        data = prices._get("https://www.okx.com/api/v5/market/candles", params={
            "instId": dict(TON="GRAM").get(symbol, symbol) + "-USDT", "bar": "1Dutc" if tf == "1D" else tf, "limit": 300}).json()["data"]
        rows = [(int(r[0]) / 1000, *map(float, r[1:6])) for r in reversed(data) if r[8] == "1"]
    except Exception as e:
        logger.warning("کندل OKX ناموفق: %s", e)
        pair = {"BTC": "XBT", "DOGE": "XDG", "TON": "GRAM"}.get(symbol, symbol) + "USD"
        result = prices._get("https://api.kraken.com/0/public/OHLC", params={
            "pair": pair, "interval": TIMEFRAMES[tf][1]}).json()["result"]
        data = next(v for k, v in result.items() if k != "last")
        # آخرین ردیف Kraken کندل باز است
        rows = [(float(r[0]), *map(float, r[1:5]), float(r[6])) for r in data[:-1]][-300:]
    if len(rows) < 60:
        raise ValueError("داده کافی نیست")
    _cache[(symbol, tf)] = (time.time(), rows)
    return rows


def ema(values, n):
    out, k = [values[0]], 2 / (n + 1)
    for v in values[1:]:
        out.append(out[-1] + k * (v - out[-1]))
    return out


def rsi(closes, n=14):
    """RSI با هموارسازی Wilder."""
    diffs = [b - a for a, b in zip(closes, closes[1:])]
    up = sum(max(d, 0) for d in diffs[:n]) / n
    down = sum(max(-d, 0) for d in diffs[:n]) / n
    for d in diffs[n:]:
        up = (up * (n - 1) + max(d, 0)) / n
        down = (down * (n - 1) + max(-d, 0)) / n
    if down == 0:
        return 100.0 if up else 50.0
    return 100 - 100 / (1 + up / down)


def levels(rows, window=3):
    """نزدیک‌ترین حمایت و مقاومت از قله‌ها و دره‌های ۱۲۰ کندل آخر."""
    part, price = rows[-120:], rows[-1][4]
    highs, lows = [], []
    for i in range(window, len(part) - window):
        near = part[i - window:i + window + 1]
        if part[i][2] == max(r[2] for r in near):
            highs.append(part[i][2])
        if part[i][3] == min(r[3] for r in near):
            lows.append(part[i][3])
    pivots = highs + lows  # سطح شکسته‌شده نقشش عوض می‌شود
    return (max((p for p in pivots if p < price), default=None),
            min((p for p in pivots if p > price), default=None))


def analyze(rows):
    closes = [r[4] for r in rows]
    price = closes[-1]
    e20, e50 = ema(closes, 20)[-1], ema(closes, 50)[-1]
    macd = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
    hist = macd[-1] - ema(macd, 9)[-1]
    strength = rsi(closes)
    sign = lambda x: (x > 0) - (x < 0)
    checks = [("قیمت نسبت به EMA50", sign(price - e50)),
              ("EMA20 نسبت به EMA50", sign(e20 - e50)),
              ("MACD نسبت به خط سیگنال", sign(hist)),
              (f"RSI = {strength:.0f}", 1 if strength > 55 else -1 if strength < 45 else 0)]
    if len(closes) >= 200:
        checks.append(("EMA50 نسبت به EMA200", sign(e50 - ema(closes, 200)[-1])))
    score = sum(v for _, v in checks)
    ratio = score / len(checks)
    verdict = ("🟢 صعودی قوی" if ratio >= 0.6 else "🟢 صعودی ملایم" if ratio >= 0.2 else
               "🔴 نزولی قوی" if ratio <= -0.6 else "🔴 نزولی ملایم" if ratio <= -0.2 else "⚪️ خنثی")
    true_range = [max(h - l, abs(h - p[4]), abs(l - p[4])) for p, (_, _, h, l, _, _) in zip(rows, rows[1:])]
    average_volume = sum(r[5] for r in rows[-21:-1]) / 20
    support, resistance = levels(rows)
    return {"price": price, "checks": checks, "verdict": verdict, "rsi": strength,
            "atr": sum(true_range[-14:]) / 14 / price * 100,
            "volume": rows[-1][5] / average_volume if average_volume else 0,
            "support": support, "resistance": resistance}


def chart(symbol, tf, rows, result) -> bytes:
    closes = [r[4] for r in rows]
    start = max(len(rows) - 90, 0)
    view, x = rows[start:], range(len(rows) - start)
    colors = ["#26a69a" if r[4] >= r[1] else "#ef5350" for r in view]
    with _lock:
        fig = Figure(figsize=(9, 6), dpi=120)
        top, bottom = fig.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": [4, 1]})
        top.vlines(x, [r[3] for r in view], [r[2] for r in view], colors=colors, linewidth=1)
        top.bar(x, [abs(r[4] - r[1]) for r in view], bottom=[min(r[1], r[4]) for r in view],
                color=colors, width=0.7)
        for n, color in ((20, "#2962ff"), (50, "#ff9800")):
            top.plot(x, ema(closes, n)[start:], color=color, linewidth=1.2, label=f"EMA{n}")
        for key, color, word in (("support", "#66bb6a", "حمایت"), ("resistance", "#ef5350", "مقاومت")):
            if result[key]:
                top.axhline(result[key], color=color, linestyle="--", linewidth=1,
                            label=f"{word} {result[key]:.6g}")
        bottom.bar(x, [r[5] for r in view], color=colors, width=0.7)
        bottom.set_title("حجم", fontsize=9)
        top.set_title(f"{symbol}/USDT — تایم‌فریم {TIMEFRAMES[tf][0]} (UTC)")
        top.legend(fontsize=8, loc="upper left")
        top.grid(alpha=0.2)
        ticks = list(x)[::15]
        bottom.set_xticks(ticks, [time.strftime("%m-%d %H:%M", time.gmtime(view[i][0])) for i in ticks], fontsize=7)
        fig.set_facecolor(BACKGROUND)
        for axis in (top, bottom):
            axis.set_facecolor(BACKGROUND)
            axis.tick_params(colors="#b0b0b0", labelsize=8)
            axis.title.set_color("white")
            for spine in axis.spines.values():
                spine.set_color("#444")
        legend = top.get_legend()
        legend.get_frame().set_facecolor("#2a2a3c")
        for label in legend.get_texts():
            label.set_color("white")
        fig.tight_layout()
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png")
    return buffer.getvalue()


def report(symbol, tf):
    """(تصویر, متن فارسی). خطا را به فراخواننده می‌دهد."""
    rows = candles(symbol, tf)
    a = analyze(rows)
    marks = {1: "🟢", -1: "🔴", 0: "⚪️"}
    level = lambda v: f"`{v:.6g}`" if v else "—"
    lines = [f"📈 *تحلیل {symbol} - {TIMEFRAMES[tf][0]}*", f"جمع‌بندی: *{a['verdict']}*", ""]
    lines += [f"{marks[v]} {name}" for name, v in a["checks"]]
    lines += ["", f"حمایت: {level(a['support'])}", f"مقاومت: {level(a['resistance'])}",
              f"نوسان (ATR): `{a['atr']:.2f}%`", f"حجم کندل آخر: `{a['volume']:.1f}` برابر میانگین"]
    if a["rsi"] >= 70:
        lines.append("⚠️ RSI در محدوده اشباع خرید")
    elif a["rsi"] <= 30:
        lines.append("⚠️ RSI در محدوده اشباع فروش")
    others = []
    for other in TIMEFRAMES:
        try:
            others.append(f"{TIMEFRAMES[other][0]}: {analyze(candles(symbol, other))['verdict']}")
        except Exception:
            others.append(f"{TIMEFRAMES[other][0]}: —")
    lines += ["", "*نمای چند تایم‌فریم:*", *others, "", "_وضعیت فعلی بازار است، نه پیش‌بینی یا توصیه مالی._"]
    return chart(symbol, tf, rows, a), "\n".join(lines)
