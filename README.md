# ربات قیمت لحظه‌ای خوشبخت

ربات تلگرام برای قیمت رمزارز، ارز، طلا، سکه، نقره و استارز تلگرام، همراه با ماشین‌حساب سود و ضرر، تحلیل تکنیکال با نمودار و هشدار قیمت.

## امکانات

منوی اصلی:

- 📊 ماشین حساب سود و ضرر
- 💵 ارزها (دلار، یورو، درهم، لیر، پوند و ...)
- ₿ رمزارزها (بیت‌کوین، تتر، تون، شیبا، نات‌کوین و ...) و **شاخص ترس و طمع** (آخر همین لیست)
- 🥇 طلا، سکه و نقره
- ⭐ استارز تلگرام
- 🔔 هشدارهای من

نوشتن مستقیم هم کار می‌کند:

| بنویسید | نتیجه |
|---|---|
| `2 بیت‌کوین` | ارزش ۲ بیت‌کوین به تومان |
| `5 گرم طلا 18` | ارزش ۵ گرم طلای ۱۸ عیار |
| `3 میلیون طلا` | با ۳ میلیون تومان چند گرم طلا می‌خرید |
| `100000 تومان` | با این مبلغ از هر دارایی چقدر می‌خرید |
| `طلا 18` یا `بیت‌کوین` | فقط قیمت |

زیر پیام قیمت هر دارایی دکمه‌های **بروزرسانی** (پیام تا ۱۰ دقیقه خودکار آپدیت می‌شود)، **تحلیل کامل** (فقط رمزارزهای غیر استیبل) و **هشدار قیمت** هست.

### هشدار قیمت

دکمهٔ «🔔 هشدار قیمت» را بزنید و قیمت هدف را بنویسید (`۴۰ میلیون` یا `۱۰۰۰۰۰ دلار`). وقتی قیمت به آن رسید، ربات پیام می‌دهد و هشدار پاک می‌شود. هر چت حداکثر ۱۰ هشدار دارد؛ فهرست و حذف از «🔔 هشدارهای من» یا `/alerts`.

## تنظیمات

فایل `.env.example` را به `.env` کپی کنید:

| متغیر | توضیح |
|---|---|
| `BOT_TOKEN` | توکن ربات از @BotFather (الزامی) |
| `TELEGRAM_PROXY` | پروکسی تلگرام، فقط اگر سرور داخل ایران است |
| `STARS_USD` | نرخ تقریبی هر استارز به دلار (پیش‌فرض `0.015`) |
| `DB_PATH` | مسیر دیتابیس هشدارها (پیش‌فرض `alerts.db`؛ در داکر `/data/alerts.db`) |

## اجرا با داکر (پیشنهادی)

```bash
git clone https://github.com/mamaly13/price-bot.git
cd price-bot
cp .env.example .env      # BOT_TOKEN را داخلش بنویسید
docker compose up -d --build
docker compose logs -f
```

هشدارها در volume به نام `pricebot-data` ذخیره می‌شوند و با بازسازی کانتینر پاک نمی‌شوند.

به‌روزرسانی: `git pull && docker compose up -d --build`

## اجرا بدون داکر (systemd)

پایتون ۳.۱۱ تا ۳.۱۴:

```bash
cd /opt
git clone https://github.com/mamaly13/price-bot.git
cd price-bot
cp .env.example .env      # BOT_TOKEN را داخلش بنویسید
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

فایل `/etc/systemd/system/pricebot.service`:

```ini
[Unit]
Description=Price Bot
After=network-online.target

[Service]
WorkingDirectory=/opt/price-bot
EnvironmentFile=/opt/price-bot/.env
ExecStart=/opt/price-bot/venv/bin/python telegram_price_bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable --now pricebot
journalctl -u pricebot -f
```

به‌روزرسانی: `git pull && venv/bin/pip install -r requirements.txt && systemctl restart pricebot`

## ساختار

| فایل | کار |
|---|---|
| `telegram_price_bot.py` | هندلرها، منوها، جاب‌های زمان‌بندی‌شده |
| `prices.py` | دریافت و کش قیمت‌ها (tgju، OKX، Binance، CoinGecko) |
| `parsing.py` | فهمیدن متن کاربر (اعداد فارسی، نام‌ها، مقدار/مبلغ) |
| `analysis.py` | تحلیل تکنیکال و نمودار کندلی |
| `alerts.py` | ذخیره هشدارها در SQLite |
| `fonts/` | فونت نمودار؛ اگر `BNazanin.ttf` بگذارید، آن اولویت دارد |

## نکات

- قیمت‌ها فقط از کش خوانده می‌شوند (جاب‌های پس‌زمینه کش را پر می‌کنند). قیمتی که بیشتر از ۳ دقیقه قدیمی باشد با هشدار نشان داده می‌شود و بیشتر از ۳۰ دقیقه برای محاسبه و هشدار استفاده نمی‌شود.
- اگر IP سرور از Binance بلاک باشد (خطای 451، مثل بعضی سرورهای آمریکا)، ربات Binance را نیم ساعت کنار می‌گذارد و از OKX و CoinGecko استفاده می‌کند؛ لازم نیست کاری بکنید.
- پالیگان (MATIC) در صرافی‌ها با نماد `POL` معامله می‌شود؛ ربات خودش این نگاشت را انجام می‌دهد.
- اگر تحلیل یک رمزارز کار نکرد، علتش (خطای هر منبع) در لاگ ثبت می‌شود: `journalctl -u pricebot | grep "هیچ منبعی"`
- تحلیل تکنیکال آموزشی است و توصیه مالی نیست.

## تست

```bash
pip install pytest
pytest tests
```
