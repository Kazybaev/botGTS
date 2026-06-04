import asyncio
import logging

import httpx
from telegram import Message, Update
from telegram.constants import ChatAction
from telegram.error import Conflict, NetworkError, RetryAfter, TelegramError, TimedOut
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from telegram_dify_bot.config import Settings
from telegram_dify_bot.dify_client import DifyClient, DifyResponseError
from telegram_dify_bot.messages import (
    ANSWER_UNAVAILABLE,
    REQUEST_FAILED,
    RESET_MESSAGE,
    SERVICE_SLOW,
    SERVICE_UNAVAILABLE,
    START_MESSAGE,
    TECHNICAL_ERROR,
    dify_status_message,
)
from telegram_dify_bot.text import split_telegram_text


logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        chat_lock = get_chat_lock(context.application, update.effective_message.chat.id)
        async with chat_lock:
            context.chat_data.pop("dify_conversation_id", None)
            await safe_reply(update.effective_message, START_MESSAGE)


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        chat_lock = get_chat_lock(context.application, update.effective_message.chat.id)
        async with chat_lock:
            context.chat_data.pop("dify_conversation_id", None)
            await safe_reply(update.effective_message, RESET_MESSAGE)


def get_chat_lock(application: Application, chat_id: int) -> asyncio.Lock:
    chat_locks: dict[int, asyncio.Lock] = application.bot_data.setdefault("chat_locks", {})
    lock = chat_locks.get(chat_id)
    if lock is None:
        lock = asyncio.Lock()
        chat_locks[chat_id] = lock

    return lock


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None or not message.text:
        return

    query = message.text.strip()
    if not query:
        return

    chat_lock = get_chat_lock(context.application, message.chat.id)
    async with chat_lock:
        await process_text_message(
            message=message,
            context=context,
            query=query,
            telegram_user_id=f"telegram-{user.id}",
        )


async def process_text_message(
    *,
    message: Message,
    context: ContextTypes.DEFAULT_TYPE,
    query: str,
    telegram_user_id: str,
) -> None:
    dify: DifyClient = context.application.bot_data["dify_client"]
    conversation_id = context.chat_data.get("dify_conversation_id", "")

    await safe_send_action(message)

    try:
        answer, new_conversation_id = await dify.send_message(
            query=query,
            user_id=telegram_user_id,
            conversation_id=conversation_id,
        )
    except DifyResponseError:
        logger.exception("Dify returned an invalid response")
        await safe_reply(message, ANSWER_UNAVAILABLE)
        return
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        error_text = exc.response.text[:1000]
        logger.exception("Dify HTTP error: status=%s body=%s", status_code, error_text)
        await safe_reply(message, dify_status_message(status_code))
        return
    except httpx.TimeoutException:
        logger.exception("Dify request timed out")
        await safe_reply(message, SERVICE_SLOW)
        return
    except httpx.TransportError:
        logger.exception("Dify request failed")
        await safe_reply(message, SERVICE_UNAVAILABLE)
        return
    except httpx.HTTPError:
        logger.exception("Dify request failed")
        await safe_reply(message, REQUEST_FAILED)
        return
    except Exception:
        logger.exception("Unexpected bot error")
        await safe_reply(message, TECHNICAL_ERROR)
        return

    context.chat_data["dify_conversation_id"] = new_conversation_id
    for chunk in split_telegram_text(answer):
        if not await safe_reply(message, chunk):
            break


async def safe_send_action(message: Message) -> None:
    try:
        await message.chat.send_action(ChatAction.TYPING)
    except TelegramError:
        logger.warning("Failed to send Telegram typing action", exc_info=True)


async def safe_reply(message: Message, text: str) -> bool:
    try:
        await message.reply_text(text)
        return True
    except RetryAfter as exc:
        delay = telegram_retry_after_delay(exc)
        logger.warning("Telegram asked to retry reply in %.1fs", delay)
        await asyncio.sleep(delay)

        try:
            await message.reply_text(text)
            return True
        except TelegramError:
            logger.exception("Failed to send Telegram reply after retry")
            return False
    except TelegramError:
        logger.exception("Failed to send Telegram reply")
        return False


def telegram_retry_after_delay(exc: RetryAfter) -> float:
    retry_after = exc.retry_after
    if hasattr(retry_after, "total_seconds"):
        return max(float(retry_after.total_seconds()), 0.0)

    return max(float(retry_after), 0.0)


async def on_startup(application: Application) -> None:
    settings: Settings = application.bot_data["settings"]
    application.bot_data["dify_client"] = DifyClient(settings)
    logger.info(
        "Bot startup: dify_base_url=%s dify_mode=%s dify_timeout=%.1f "
        "dify_max_retries=%s telegram_concurrent_updates=%s "
        "telegram_drop_pending_updates=%s",
        settings.dify_base_url,
        settings.dify_mode,
        settings.dify_timeout,
        settings.dify_max_retries,
        settings.telegram_concurrent_updates,
        settings.telegram_drop_pending_updates,
    )


async def on_shutdown(application: Application) -> None:
    dify = application.bot_data.get("dify_client")
    if dify:
        await dify.close()


async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    error = context.error

    if isinstance(error, Conflict):
        logger.error(
            "Telegram polling conflict: another bot instance is using the same token. "
            "Stop the duplicate process/container."
        )
        return

    if isinstance(error, (NetworkError, TimedOut)):
        logger.warning("Telegram network error during polling: %s", error)
        return

    if isinstance(error, RetryAfter):
        logger.warning("Telegram rate limit: retry after %s seconds", error.retry_after)
        return

    logger.exception("Unhandled Telegram application error", exc_info=error)


def build_application(settings: Settings) -> Application:
    application = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .concurrent_updates(settings.telegram_concurrent_updates)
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
