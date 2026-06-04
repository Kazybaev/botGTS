import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ChatAction
from telegram.error import NetworkError
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    dify_api_key: str
    dify_base_url: str
    dify_mode: str
    dify_response_mode: str
    dify_timeout: float

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()

        telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        dify_api_key = os.getenv("DIFY_API_KEY", "").strip()
        dify_base_url = os.getenv("DIFY_BASE_URL", "https://api.dify.ai/v1").strip().rstrip("/")
        dify_mode = os.getenv("DIFY_MODE", "workflow").strip().lower()
        dify_response_mode = os.getenv("DIFY_RESPONSE_MODE", "blocking").strip()
        dify_timeout = float(os.getenv("DIFY_TIMEOUT", "120"))

        missing = []
        if not telegram_bot_token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not dify_api_key:
            missing.append("DIFY_API_KEY")
        if missing:
            raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

        if dify_response_mode != "blocking":
            raise RuntimeError("This bot currently supports DIFY_RESPONSE_MODE=blocking only")
        if dify_mode not in {"workflow", "chat"}:
            raise RuntimeError("DIFY_MODE must be either workflow or chat")

        return cls(
            telegram_bot_token=telegram_bot_token,
            dify_api_key=dify_api_key,
            dify_base_url=dify_base_url,
            dify_mode=dify_mode,
            dify_response_mode=dify_response_mode,
            dify_timeout=dify_timeout,
        )


class DifyClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(
            base_url=settings.dify_base_url,
            timeout=httpx.Timeout(settings.dify_timeout),
            follow_redirects=True,
            headers={
                "Authorization": f"Bearer {settings.dify_api_key}",
                "Content-Type": "application/json",
            },
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def send_message(
        self,
        *,
        query: str,
        user_id: str,
        conversation_id: str = "",
    ) -> tuple[str, str]:
        if self._settings.dify_mode == "chat":
            return await self._send_chat_message(
                query=query,
                user_id=user_id,
                conversation_id=conversation_id,
            )

        return await self._run_workflow(query=query, user_id=user_id)

    async def _send_chat_message(
        self,
        *,
        query: str,
        user_id: str,
        conversation_id: str,
    ) -> tuple[str, str]:
        payload: dict[str, Any] = {
            "inputs": {},
            "query": query,
            "response_mode": self._settings.dify_response_mode,
            "conversation_id": conversation_id,
            "user": user_id,
        }

        response = await self._client.post("/chat-messages", json=payload)
        response.raise_for_status()
        data = response.json()

        answer = data.get("answer")
        if not answer:
            logger.warning("Dify response did not contain answer: %s", data)
            answer = "Dify вернул пустой ответ."

        return answer, data.get("conversation_id", conversation_id)

    async def _run_workflow(self, *, query: str, user_id: str) -> tuple[str, str]:
        payload: dict[str, Any] = {
            "inputs": {"query": query},
            "response_mode": self._settings.dify_response_mode,
            "user": user_id,
        }

        response = await self._client.post("/workflows/run", json=payload)
        response.raise_for_status()
        data = response.json()

        answer = extract_workflow_answer(data)
        if not answer:
            logger.warning("Dify workflow response did not contain a text answer: %s", data)
            answer = "Dify вернул пустой ответ."

        return answer, ""


def extract_workflow_answer(data: dict[str, Any]) -> str:
    outputs = data.get("data", {}).get("outputs", {})
    if not isinstance(outputs, dict):
        return ""

    for key in ("answer", "text", "result", "output"):
        value = outputs.get(key)
        if isinstance(value, str) and value.strip():
            return value

    for value in outputs.values():
        if isinstance(value, str) and value.strip():
            return value

    return ""


def split_telegram_text(text: str, chunk_size: int = 4096) -> list[str]:
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    remaining = text
    while len(remaining) > chunk_size:
        split_at = remaining.rfind("\n", 0, chunk_size)
        if split_at < chunk_size // 2:
            split_at = chunk_size
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.chat_data.pop("dify_conversation_id", None)
    await update.effective_message.reply_text("Напишите вопрос, я отправлю его в Dify.")


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.chat_data.pop("dify_conversation_id", None)
    await update.effective_message.reply_text("Диалог сброшен.")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None or not message.text:
        return

    dify: DifyClient = context.application.bot_data["dify_client"]
    telegram_user_id = f"telegram-{user.id}"
    conversation_id = context.chat_data.get("dify_conversation_id", "")

    await message.chat.send_action(ChatAction.TYPING)

    try:
        answer, new_conversation_id = await dify.send_message(
            query=message.text,
            user_id=telegram_user_id,
            conversation_id=conversation_id,
        )
    except httpx.HTTPStatusError as exc:
        logger.exception("Dify HTTP error")
        status_code = exc.response.status_code
        error_text = exc.response.text[:1000]
        await message.reply_text(
            f"Ошибка Dify API: HTTP {status_code}.\n\nОтвет Dify:\n{error_text}"
        )
        return
    except httpx.HTTPError:
        logger.exception("Dify request failed")
        await message.reply_text("Не удалось подключиться к Dify. Проверьте DIFY_BASE_URL.")
        return
    except Exception:
        logger.exception("Unexpected bot error")
        await message.reply_text("Произошла ошибка на backend бота.")
        return

    context.chat_data["dify_conversation_id"] = new_conversation_id
    for chunk in split_telegram_text(answer):
        await message.reply_text(chunk)


async def on_startup(application: Application) -> None:
    settings: Settings = application.bot_data["settings"]
    application.bot_data["dify_client"] = DifyClient(settings)


async def on_shutdown(application: Application) -> None:
    dify = application.bot_data.get("dify_client")
    if dify:
        await dify.close()


async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    if isinstance(context.error, NetworkError):
        logger.warning("Telegram network error during polling: %s", context.error)
        return

    logger.exception("Unhandled Telegram application error", exc_info=context.error)


def build_application(settings: Settings) -> Application:
    application = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .post_init(on_startup)
        .post_shutdown(on_shutdown)
        .build()
    )
    application.bot_data["settings"] = settings

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("reset", reset))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    application.add_error_handler(handle_error)

    return application


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = Settings.from_env()
    application = build_application(settings)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
