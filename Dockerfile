FROM python:3.11-slim

WORKDIR /app

# برای matplotlib و فونت
RUN apt-get update && apt-get install -y --no-install-recommends \
    libfreetype6 \
    libpng16-16 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./

ENV PYTHONUNBUFFERED=1
ENV MPLBACKEND=Agg

CMD ["python", "telegram_price_bot.py"]
