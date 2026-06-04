# Telegram Dify Bot

Minimal backend:

Telegram client -> Telegram bot -> Dify API -> Telegram answer

Dify receives the Telegram text as one `query` variable.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
```

Fill `.env`:

- `TELEGRAM_BOT_TOKEN` from BotFather
- `DIFY_API_KEY` from your Dify app API access page
- `DIFY_BASE_URL`, for example `https://api.dify.ai/v1`
- `DIFY_MODE=workflow` if your Dify app has one input variable named `query`
- `DIFY_MODE=chat` if your Dify app is a normal chatbot/chatflow API

## Run

```bash
source .venv/bin/activate
python bot.py
```

## Run With Docker

For one bot, `docker compose` is not strictly required. It is still convenient because it
keeps the `.env` wiring, restart policy, and service name in one place.

```bash
cp .env.example .env
# fill .env
docker compose up -d --build
docker compose logs -f bot
```

Without compose:

```bash
docker build -t telegram-dify-bot .
docker run -d --env-file .env --restart unless-stopped --name telegram-dify-bot telegram-dify-bot
```

## How It Sends To Dify In Workflow Mode

The bot sends:

```json
{
  "inputs": {
    "query": "client question from Telegram"
  },
  "response_mode": "blocking",
  "user": "telegram-123456"
}
```

Then it takes the final output from Dify and sends it back to the same Telegram chat.

In `chat` mode it sends to `/chat-messages` with top-level `query` and keeps `conversation_id`
per Telegram chat.
