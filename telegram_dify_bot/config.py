import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    dify_api_key: str
    dify_base_url: str
    dify_mode: str
    dify_response_mode: str
    dify_timeout: float
    dify_max_retries: int
    dify_retry_base_delay: float
    telegram_concurrent_updates: int
    telegram_drop_pending_updates: bool
    log_level: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()

        telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        dify_api_key = os.getenv("DIFY_API_KEY", "").strip()
        dify_base_url = os.getenv("DIFY_BASE_URL", "https://api.dify.ai/v1").strip().rstrip("/")
        dify_mode = os.getenv("DIFY_MODE", "workflow").strip().lower()
        dify_response_mode = os.getenv("DIFY_RESPONSE_MODE", "blocking").strip()
        dify_timeout = parse_positive_float_env("DIFY_TIMEOUT", "120")
        dify_max_retries = parse_non_negative_int_env("DIFY_MAX_RETRIES", "2")
        dify_retry_base_delay = parse_positive_float_env("DIFY_RETRY_BASE_DELAY", "1")
        telegram_concurrent_updates = parse_positive_int_env("TELEGRAM_CONCURRENT_UPDATES", "16")
        telegram_drop_pending_updates = parse_bool_env("TELEGRAM_DROP_PENDING_UPDATES", "false")
        log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()

        missing = []
        if not telegram_bot_token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not dify_api_key:
            missing.append("DIFY_API_KEY")
        if missing:
            raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

        if logging.getLevelName(log_level) == f"Level {log_level}":
            raise RuntimeError("LOG_LEVEL must be a valid Python logging level")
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
            dify_max_retries=dify_max_retries,
            dify_retry_base_delay=dify_retry_base_delay,
            telegram_concurrent_updates=telegram_concurrent_updates,
            telegram_drop_pending_updates=telegram_drop_pending_updates,
            log_level=log_level,
        )


def parse_positive_float_env(name: str, default: str) -> float:
    raw_value = os.getenv(name, default).strip()
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc

    if value <= 0:
        raise RuntimeError(f"{name} must be greater than 0")

    return value


def parse_non_negative_int_env(name: str, default: str) -> int:
    raw_value = os.getenv(name, default).strip()
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc

    if value < 0:
        raise RuntimeError(f"{name} must be greater than or equal to 0")

    return value


def parse_positive_int_env(name: str, default: str) -> int:
    raw_value = os.getenv(name, default).strip()
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc

    if value <= 0:
        raise RuntimeError(f"{name} must be greater than 0")

    return value


def parse_bool_env(name: str, default: str) -> bool:
    raw_value = os.getenv(name, default).strip().lower()
    if raw_value in {"1", "true", "yes", "on"}:
        return True
    if raw_value in {"0", "false", "no", "off"}:
        return False

    raise RuntimeError(f"{name} must be true or false")
