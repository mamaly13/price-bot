FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libfreetype6 \
    libpng16-16 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# کاربر غیر root؛ پوشه /data برای دیتابیس هشدارها (با volume ماندگار می‌شود)
RUN useradd --create-home --uid 1000 bot && mkdir /data && chown bot:bot /data
COPY --chown=bot:bot *.py ./
COPY --chown=bot:bot fonts/ ./fonts/

ENV PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib \
    DB_PATH=/data/alerts.db

USER bot
VOLUME /data

CMD ["python", "telegram_price_bot.py"]
