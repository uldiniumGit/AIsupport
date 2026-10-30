import json
import secrets
from typing import Any

from redis.asyncio import Redis


class SessionLimitExceeded(ValueError):
    """Raised when conversation history would exceed configured limits."""


class SessionService:
    def __init__(
        self,
        redis: Redis,
        *,
        ttl_seconds: int,
        max_messages: int,
        max_message_chars: int,
        max_history_chars: int,
    ) -> None:
        self._redis = redis
        self._ttl_seconds = ttl_seconds
        self._max_messages = max_messages
        self._max_message_chars = max_message_chars
        self._max_history_chars = max_history_chars

    @staticmethod
    def new_session_id() -> str:
        return secrets.token_urlsafe(32)

    @staticmethod
    def _key(session_id: str) -> str:
        return f"chat:session:{session_id}"

    async def get_history(self, session_id: str) -> list[dict[str, str]]:
        raw_history = await self._redis.get(self._key(session_id))
        if raw_history is None:
            return []

        try:
            history: Any = json.loads(raw_history)
        except (TypeError, json.JSONDecodeError):
            await self._redis.delete(self._key(session_id))
            return []

        if not isinstance(history, list):
            await self._redis.delete(self._key(session_id))
            return []

        valid_history = [
            item
            for item in history
            if isinstance(item, dict)
            and item.get("role") in {"user", "assistant"}
            and isinstance(item.get("content"), str)
        ]
        if len(valid_history) != len(history):
            await self._redis.delete(self._key(session_id))
            return []

        await self._redis.expire(self._key(session_id), self._ttl_seconds)
        return valid_history

    async def append_exchange(
        self,
        session_id: str,
        history: list[dict[str, str]],
        user_message: str,
        assistant_message: str,
    ) -> list[dict[str, str]]:
        if len(user_message) > self._max_message_chars:
            raise SessionLimitExceeded("User message exceeds configured limit")
        if len(assistant_message) > self._max_message_chars:
            raise SessionLimitExceeded("Assistant message exceeds configured limit")
        if len(user_message) + len(assistant_message) > self._max_history_chars:
            raise SessionLimitExceeded("Conversation exchange exceeds configured history limit")

        updated = [
            *history,
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": assistant_message},
        ]
        max_history_messages = self._max_messages - self._max_messages % 2
        updated = updated[-max_history_messages:]
        while updated and sum(len(item["content"]) for item in updated) > self._max_history_chars:
            updated = updated[2:]

        encoded = json.dumps(updated, ensure_ascii=False, separators=(",", ":"))
        await self._redis.set(self._key(session_id), encoded, ex=self._ttl_seconds)
        return updated

    async def save_history(self, session_id: str, history: list[dict[str, str]]) -> None:
        encoded = json.dumps(history, ensure_ascii=False, separators=(",", ":"))
        await self._redis.set(self._key(session_id), encoded, ex=self._ttl_seconds)


def create_redis_client(redis_url: str) -> Redis:
    return Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3)
