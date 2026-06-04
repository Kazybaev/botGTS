FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN useradd --create-home --shell /usr/sbin/nologin bot

COPY req.txt .
RUN pip install --no-cache-dir -r req.txt

COPY bot.py .
COPY telegram_dify_bot ./telegram_dify_bot

RUN chown -R bot:bot /app
USER bot

CMD ["python", "bot.py"]
