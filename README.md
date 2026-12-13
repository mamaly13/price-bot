# ربات قیمت لحظه‌ای خوشبخت

قیمت رمزارز، ارزهای ملی، طلا، سکه، نقره و استارز تلگرام + ماشین‌حساب سود/ضرر + تحلیل تکنیکال با نمودار.

## منو

- 📊 ماشین حساب سود و ضرر
- 💵 ارزها (دلار، یورو، درهم، لیر، پوند، ...)
- ₿ رمزارزها (بیت‌کوین، تتر، تون، شیبا، نات‌کوین، ...)
- 🥇 طلا و سکه
- ⭐ استارز تلگرام

نوشتن مستقیم نام ارز هم کار می‌کند: `2 بیت‌کوین` یا `100 درهم`.

## نصب

```bash
cd /opt
unzip price-bot-final.zip
mv price-bot-latest price-bot
cd price-bot
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
systemctl restart pricebot
```

روی Python 3.14 از `python-telegram-bot>=21.6` استفاده کنید.
