FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY telegram_price_bot.py .

CMD ["python", "telegram_price_bot.py"]
