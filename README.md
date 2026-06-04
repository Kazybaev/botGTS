# Telegram Dify Bot

Telegram-бот для ответов на вопросы пользователей через Dify.

Схема работы:

```text
Пользователь Telegram -> Telegram-бот -> Dify API -> ответ пользователю
```

Бот принимает текстовый вопрос, отправляет его в Dify и возвращает ответ в тот же
Telegram-чат. Для Dify `advanced-chat` / chatflow используйте режим `DIFY_MODE=chat`.

## Структура Проекта

```text
bot.py                         # тонкая точка входа
telegram_dify_bot/config.py    # чтение и проверка .env
telegram_dify_bot/dify_client.py
                               # интеграция с Dify API, retry и парсинг ответов
telegram_dify_bot/telegram_app.py
                               # Telegram handlers, locks по чатам и обработка ошибок
telegram_dify_bot/messages.py  # пользовательские тексты
telegram_dify_bot/text.py      # вспомогательная работа с текстом Telegram
telegram_dify_bot/main.py      # сборка настроек, логирования и запуск polling
```

## Настройка

Создайте файл `.env`:

```bash
cp .env.example .env
```

Заполните обязательные переменные:

```env
TELEGRAM_BOT_TOKEN=
DIFY_API_KEY=
DIFY_BASE_URL=https://dify.trade.kg/v1
DIFY_MODE=chat
DIFY_RESPONSE_MODE=blocking
```

Описание переменных:

- `TELEGRAM_BOT_TOKEN` - токен Telegram-бота из BotFather.
- `DIFY_API_KEY` - API key именно из нужного Dify-приложения, без слова `Bearer`.
- `DIFY_BASE_URL` - адрес Dify API. Для self-hosted Dify пример: `https://dify.trade.kg/v1`.
- `DIFY_MODE=chat` - режим для Dify chatbot/chatflow/advanced-chat.
- `DIFY_MODE=workflow` - режим для workflow, если приложение принимает входную переменную `query`.
- `DIFY_RESPONSE_MODE=blocking` - бот сейчас поддерживает только blocking-ответы.
- `DIFY_TIMEOUT=120` - таймаут запроса к Dify в секундах.
- `DIFY_MAX_RETRIES=2` - количество повторных попыток при временных ошибках Dify.
- `DIFY_RETRY_BASE_DELAY=1` - базовая задержка перед повтором запроса.
- `TELEGRAM_CONCURRENT_UPDATES=16` - сколько Telegram updates можно обрабатывать параллельно.
- `TELEGRAM_DROP_PENDING_UPDATES=false` - если поставить `true`, старые накопившиеся сообщения будут пропущены при старте.
- `LOG_LEVEL=INFO` - уровень логирования приложения.

## Локальный запуск

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python bot.py
```

После установки в editable-режиме также доступна команда:

```bash
telegram-dify-bot
```

## Запуск через Docker Compose

Для одного бота `docker compose` не обязателен, но удобен: он хранит `.env`, restart
policy, имя сервиса и настройки логов в одном месте.

```bash
docker compose up -d --build
docker compose logs -f bot
```

После изменения `.env` пересоздайте контейнер:

```bash
docker compose up -d --build --force-recreate bot
```

Остановить:

```bash
docker compose down
```

## Запуск Docker Без Compose

```bash
docker build -t telegram-dify-bot .
docker run -d --env-file .env --restart unless-stopped --name telegram-dify-bot telegram-dify-bot
```

## Логи

Посмотреть логи:

```bash
docker compose logs -f bot
```

В `docker-compose.yml` включена ротация логов Docker:

```yaml
max-size: "10m"
max-file: "5"
```

Это ограничивает рост логов и снижает риск переполнения диска.

## Сообщения Об Ошибках Для Пользователя

Пользователь не видит внутренние названия вроде Dify, API key, backend или URL
сервера. При сбоях бот отвечает нейтральными сообщениями:

- `Не удалось подготовить ответ. Попробуйте повторить запрос позже.`
- `Сервис отвечает дольше обычного. Попробуйте позже.`
- `Сервис временно недоступен. Попробуйте позже.`
- `Сейчас слишком много запросов. Попробуйте позже.`
- `Не удалось обработать запрос. Попробуйте позже.`
- `Произошла техническая ошибка. Попробуйте позже.`

Подробности ошибки остаются в логах контейнера:

```bash
docker compose logs -f bot
```

## Важные Замечания Для Продакшена

С одним `TELEGRAM_BOT_TOKEN` должен быть запущен только один экземпляр polling-бота.
Если запустить два контейнера или контейнер плюс локальный `python bot.py`, Telegram
вернет ошибку:

```text
telegram.error.Conflict: terminated by other getUpdates request
```

Для Dify `advanced-chat` используйте:

```env
DIFY_MODE=chat
```

Если Dify развернут на своем домене, например `https://dify.trade.kg`, то:

```env
DIFY_BASE_URL=https://dify.trade.kg/v1
```

## Типичные Ошибки

### Telegram Conflict

Ошибка:

```text
terminated by other getUpdates request
```

Причина: где-то запущен второй экземпляр бота с тем же Telegram token.

Проверьте контейнеры:

```bash
docker ps
```

Проверьте локальные Python-процессы:

```bash
ps aux | grep '[p]ython.*bot.py'
```

Оставьте запущенным только один экземпляр.

### Dify HTTP 401

Ошибка:

```text
Access token is invalid
```

Проверьте:

- `DIFY_API_KEY` взят из правильного Dify-приложения.
- В `DIFY_API_KEY` нет префикса `Bearer`.
- `DIFY_BASE_URL` указывает на тот Dify-сервер, где создан ключ.
- Для self-hosted Dify используется URL вида `https://your-domain/v1`.

## Как Бот Отправляет Запрос В Dify

В режиме `chat` бот отправляет запрос на:

```text
POST /chat-messages
```

С основными полями:

```json
{
  "inputs": {},
  "query": "вопрос пользователя из Telegram",
  "response_mode": "blocking",
  "conversation_id": "",
  "user": "telegram-123456"
}
```

В режиме `workflow` бот отправляет запрос на:

```text
POST /workflows/run
```

С полями:

```json
{
  "inputs": {
    "query": "вопрос пользователя из Telegram"
  },
  "response_mode": "blocking",
  "user": "telegram-123456"
}
```
