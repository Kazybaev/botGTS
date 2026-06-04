import asyncio
import logging
from typing import Any

import httpx

from telegram_dify_bot.config import Settings


logger = logging.getLogger(__name__)
RETRYABLE_DIFY_STATUS_CODES = {429, 500, 502, 503, 504}


class DifyResponseError(RuntimeError):
    pass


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

        data = await self._post_json("/chat-messages", payload)

        answer = data.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            logger.warning("Dify response did not contain answer: %s", data)
            raise DifyResponseError("Dify response did not contain answer")

        new_conversation_id = data.get("conversation_id")
        if not isinstance(new_conversation_id, str):
            new_conversation_id = conversation_id

        return answer, new_conversation_id

    async def _run_workflow(self, *, query: str, user_id: str) -> tuple[str, str]:
        payload: dict[str, Any] = {
            "inputs": {"query": query},
            "response_mode": self._settings.dify_response_mode,
            "user": user_id,
        }

        data = await self._post_json("/workflows/run", payload)

        answer = extract_workflow_answer(data)
        if not answer:
            logger.warning("Dify workflow response did not contain a text answer: %s", data)
            raise DifyResponseError("Dify workflow response did not contain a text answer")

        return answer, ""

    async def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        attempts = self._settings.dify_max_retries + 1

        for attempt in range(attempts):
            try:
                response = await self._client.post(path, json=payload)
            except httpx.TransportError as exc:
                if attempt == attempts - 1:
                    raise

                await self._wait_before_retry(attempt, reason=exc.__class__.__name__)
                continue

            if (
                response.status_code in RETRYABLE_DIFY_STATUS_CODES
                and attempt < attempts - 1
            ):
                await self._wait_before_retry(
                    attempt,
                    reason=f"HTTP {response.status_code}",
                    response=response,
                )
                continue

            response.raise_for_status()

            try:
                data = response.json()
            except ValueError as exc:
                raise DifyResponseError("Dify returned invalid JSON") from exc

            if not isinstance(data, dict):
                raise DifyResponseError("Dify returned JSON that is not an object")

            return data

        raise RuntimeError("Dify retry loop ended unexpectedly")

    async def _wait_before_retry(
        self,
        attempt: int,
        *,
        reason: str,
        response: httpx.Response | None = None,
    ) -> None:
        delay = retry_after_delay(response)
        if delay is None:
            delay = min(self._settings.dify_retry_base_delay * (2**attempt), 10.0)

        logger.warning(
            "Retrying Dify request in %.1fs after %s (attempt %s/%s)",
            delay,
            reason,
            attempt + 1,
            self._settings.dify_max_retries,
        )
        await asyncio.sleep(delay)


def retry_after_delay(response: httpx.Response | None) -> float | None:
    if response is None:
        return None

    retry_after = response.headers.get("Retry-After")
    if not retry_after:
        return None

    try:
        return max(float(retry_after), 0.0)
    except ValueError:
        return None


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
