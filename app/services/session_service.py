import hashlib
import json
import secrets
from datetime import datetime, timezone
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

    async def save_booking_data(self, session_id: str, data: dict[str, Any]) -> bool:
        stored = await self._redis.eval(
            """
            if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end
            redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
            return 1
            """,
            1,
            f"booking:agent-data:{session_id}",
            json.dumps(data, ensure_ascii=False, separators=(",", ":")),
            self._ttl_seconds,
        )
        return bool(stored)

    async def save_slot_selection(self, session_id: str, slot_start: str) -> None:
        await self._redis.set(f"booking:selected-slot:{session_id}", slot_start, ex=self._ttl_seconds)

    async def mark_consultation_done(self, session_id: str) -> None:
        await self._redis.set(f"booking:consultation-done:{session_id}", "1", ex=self._ttl_seconds)

    async def consultation_done(self, session_id: str) -> bool:
        return bool(await self._redis.exists(f"booking:consultation-done:{session_id}"))

    async def booking_confirmed(self, session_id: str) -> bool:
        return bool(await self._redis.exists(f"chat:confirmed:{session_id}"))

    async def get_booking_ui_state(self, session_id: str) -> dict[str, Any]:
        slots_shown, offered_slots, selected_slot, confirmed = await self._redis.mget(
            f"booking:slots-shown:{session_id}",
            f"booking:agent-slots:{session_id}",
            f"booking:selected-slot:{session_id}",
            f"chat:confirmed:{session_id}",
        )
        try:
            offered = json.loads(offered_slots) if offered_slots else []
        except (TypeError, json.JSONDecodeError):
            offered = []
        if not isinstance(offered, list) or not all(isinstance(slot, str) for slot in offered):
            offered = []
        if not confirmed and selected_slot and selected_slot != "selected":
            reservation = await self._redis.get(f"booking:slot:{self._slot_key_from_selected(selected_slot)}")
            if reservation:
                raw_reservation = await self._redis.get(f"booking:reservation:{reservation}")
                if raw_reservation:
                    try:
                        data = json.loads(raw_reservation)
                        if (
                            data.get("status") == "confirmed"
                            and data.get("session_id") == session_id
                        ):
                            confirmed = "1"
                    except (TypeError, json.JSONDecodeError):
                        pass
        slots_are_shown = bool(slots_shown) or bool(offered)
        confirmed_state = bool(confirmed)
        return {
            "slots_shown": slots_are_shown and not bool(selected_slot),
            "offered_slots": offered if slots_are_shown and not selected_slot else [],
            "selected_slot": selected_slot if selected_slot not in {None, "selected"} else None,
            "telegram_pending": bool(selected_slot and selected_slot != "selected") and not confirmed_state,
            "confirmed": confirmed_state,
        }

    async def active_booking_stage(self, session_id: str) -> int:
        state = await self.get_booking_ui_state(session_id)
        if state["confirmed"]:
            return 3
        if state["slots_shown"] or state["selected_slot"]:
            return 2
        return 1

    @staticmethod
    def _slot_key_from_selected(slot_start: str) -> str:
        canonical = datetime.fromisoformat(slot_start).astimezone(timezone.utc).isoformat(timespec="seconds")
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async def clear_consultation_done(self, session_id: str) -> None:
        await self._redis.delete(f"booking:consultation-done:{session_id}")

    async def clear_consultation_flow(self, session_id: str) -> None:
        await self._redis.delete(
            f"booking:slots-shown:{session_id}",
            f"booking:agent-slots:{session_id}",
            f"booking:selected-slot:{session_id}",
            f"booking:selected-application:{session_id}",
            f"booking:agent-data:{session_id}",
            f"booking:readiness:{session_id}",
            f"booking:completed:{session_id}",
            f"booking:consultation-done:{session_id}",
        )

    async def clear_booking_confirmation(self, session_id: str) -> None:
        await self._redis.delete(f"chat:confirmed:{session_id}")

    async def save_completed_consultation_data(self, session_id: str, slots: list[str]) -> None:
        await self._redis.set(f"booking:completed:{session_id}", json.dumps(slots), ex=self._ttl_seconds)

    async def get_completed_consultation_data(self, session_id: str) -> list[str] | None:
        raw = await self._redis.get(f"booking:completed:{session_id}")
        if raw is None:
            return None
        try:
            slots = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return None
        return slots if isinstance(slots, list) and all(isinstance(slot, str) for slot in slots) else []

    async def clear_completed_consultation_data(self, session_id: str) -> None:
        await self._redis.delete(f"booking:completed:{session_id}")

    async def merge_booking_data(self, session_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        key = f"booking:agent-data:{session_id}"
        raw_updates = json.dumps(updates, ensure_ascii=False, separators=(",", ":"))
        merged = await self._redis.eval(
            """
            local current = {}
            local raw = redis.call('GET', KEYS[1])
            if raw then current = cjson.decode(raw) end
            local updates = cjson.decode(ARGV[1])
            for key, value in pairs(updates) do current[key] = value end
            local encoded = cjson.encode(current)
            redis.call('SET', KEYS[1], encoded, 'EX', ARGV[2])
            return encoded
            """,
            1,
            key,
            raw_updates,
            self._ttl_seconds,
        )
        if isinstance(merged, bytes):
            merged = merged.decode("utf-8")
        return json.loads(merged)

    async def get_booking_data(self, session_id: str) -> dict[str, Any] | None:
        raw = await self._redis.get(f"booking:agent-data:{session_id}")
        if raw is None:
            return None
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            await self._redis.delete(f"booking:agent-data:{session_id}")
            return None
        return data if isinstance(data, dict) else None

    async def clear_qualification_data(self, session_id: str) -> None:
        await self._redis.delete(f"booking:agent-data:{session_id}")

    async def mark_slots_shown(self, session_id: str) -> None:
        await self._redis.set(f"booking:slots-shown:{session_id}", "1", ex=self._ttl_seconds)

    async def save_slots_shown_if_ready(self, session_id: str, slots: list[str]) -> bool:
        key = f"booking:agent-data:{session_id}"
        encoded_slots = json.dumps(slots, separators=(",", ":"))
        stored = await self._redis.eval(
            """
            local raw = redis.call('GET', KEYS[1])
            if not raw then return 0 end
            local data = cjson.decode(raw)
            if data.consultation_readiness ~= 'accepted' then return 0 end
            for _, field in ipairs({'name', 'industry', 'problem'}) do
                if data[field .. '_status'] ~= 'declined' and not data[field] then return 0 end
            end
            redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[2])
            redis.call('SET', KEYS[3], '1', 'EX', ARGV[2])
            return 1
            """,
            3,
            key,
            f"booking:agent-slots:{session_id}",
            f"booking:slots-shown:{session_id}",
            encoded_slots,
            self._ttl_seconds,
        )
        return bool(stored)

    async def clear_slots_shown(self, session_id: str) -> None:
        await self._redis.delete(f"booking:slots-shown:{session_id}")

    async def slots_shown(self, session_id: str) -> bool:
        return bool(await self._redis.exists(f"booking:slots-shown:{session_id}"))

    async def save_offered_slots(self, session_id: str, slots: list[str]) -> None:
        await self._redis.set(
            f"booking:agent-slots:{session_id}",
            json.dumps(slots, separators=(",", ":")),
            ex=self._ttl_seconds,
        )

    async def is_offered_slot(self, session_id: str, slot_start: str) -> bool:
        return slot_start in await self.get_offered_slots(session_id)

    async def remove_offered_slot(self, session_id: str, slot_start: str) -> None:
        key = f"booking:agent-slots:{session_id}"
        slots = await self.get_offered_slots(session_id)
        if slot_start in slots:
            slots.remove(slot_start)
            await self._redis.set(key, json.dumps(slots, separators=(",", ":")), ex=self._ttl_seconds)

    async def get_offered_slots(self, session_id: str) -> list[str]:
        raw = await self._redis.get(f"booking:agent-slots:{session_id}")
        if raw is None:
            return []
        try:
            slots = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return []
        return slots if isinstance(slots, list) and all(isinstance(slot, str) for slot in slots) else []

    async def save_selected_slot(self, session_id: str, slot_start: str) -> None:
        await self._redis.set(f"booking:selected-slot:{session_id}", slot_start, ex=self._ttl_seconds)

    async def get_selected_slot(self, session_id: str) -> str | None:
        return await self._redis.get(f"booking:selected-slot:{session_id}")

    async def save_selected_application_id(self, session_id: str, application_id: int) -> None:
        await self._redis.set(f"booking:selected-application:{session_id}", str(application_id), ex=self._ttl_seconds)

    async def mark_selected_slot(self, session_id: str) -> None:
        await self._redis.set(f"booking:selected-slot:{session_id}", "selected", ex=self._ttl_seconds)

    async def get_selected_application_id(self, session_id: str) -> int | None:
        raw = await self._redis.get(f"booking:selected-application:{session_id}")
        try:
            return int(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None

    async def slot_selection_done(self, session_id: str) -> bool:
        return await self.get_selected_slot(session_id) is not None

    async def clear_slot_selection(self, session_id: str) -> None:
        await self._redis.delete(
            f"booking:selected-slot:{session_id}",
            f"booking:selected-application:{session_id}",
        )

def create_redis_client(redis_url: str) -> Redis:
    return Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3)
