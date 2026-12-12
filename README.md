# ربات قیمت لحظه‌ای خوشبخت

قیمت رمزارز، دلار، یورو، طلا، سکه و نقره + ماشین‌حساب سود و ضرر.

## نصب روی VPS (اوبونتو / دبیان)

```bash
curl -fsSL https://get.docker.com | sh
apt install -y unzip
unzip price-bot.zip && cd price-bot
cp .env.example .env
nano .env                      # توکن ربات را در BOT_TOKEN بگذارید
docker compose up -d --build
docker compose logs -f
```

اگر نسخه قبلی ربات (مثلا روی Railway) روشن است، اول خاموشش کنید؛ دو نسخه با یک توکن تداخل دارند.

`127.0.0.1` داخل کانتینر به خود VPS اشاره نمی‌کند. اگر پراکسی روی خود VPS است،
در `docker-compose.yml` گزینه `network_mode: host` را اضافه کنید.

## منبع قیمت‌ها

| داده | منبع | پشتیبان | فاصله دریافت |
|---|---|---|---|
| دلار، یورو، طلا، سکه، نقره | tgju (ajax.json) | صفحات tgju | ۲۰ ثانیه |
| رمزارز | OKX | CoinGecko | ۱۰ ثانیه |

ajax.json داده داخلی سایت tgju است، نه API رسمی، و ممکن است بدون اطلاع تغییر کند.
وقتی بازار تهران بسته است، قیمت دلار و طلا ثابت می‌ماند.
