import asyncio
import json

import pytest

from app.services.session_service import SessionLimitExceeded, SessionService


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.expirations: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def mget(self, *keys: str) -> list[str | None]:
        return [self.data.get(key) for key in keys]

    async def exists(self, key: str) -> int:
        return int(key in self.data)

    async def set(self, key: str, value: str, ex: int) -> None:
        self.data[key] = value
        self.expirations[key] = ex

    async def expire(self, key: str, seconds: int) -> None:
        if key in self.data:
            self.expirations[key] = seconds

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)
        self.expirations.pop(key, None)

    async def eval(self, script: str, numkeys: int, *args):
        key, raw_updates, ttl = args
        current = json.loads(self.data.get(key, "{}"))
        current.update(json.loads(raw_updates))
        encoded = json.dumps(current)
        await self.set(key, encoded, ex=int(ttl))
        return encoded


def make_service(redis: FakeRedis, **overrides: int) -> SessionService:
    options = {
        "ttl_seconds": 2400,
        "max_messages": 4,
        "max_message_chars": 30,
        "max_history_chars": 100,
    }
    options.update(overrides)
    return SessionService(redis, **options)


def test_session_id_is_random_and_url_safe() -> None:
    first = SessionService.new_session_id()
    second = SessionService.new_session_id()

    assert first != second
    assert len(first) >= 40
    assert all(char.isalnum() or char in "-_" for char in first)


def test_get_missing_history_returns_empty_and_append_sets_ttl() -> None:
    redis = FakeRedis()
    service = make_service(redis)
    session_id = SessionService.new_session_id()

    async def scenario() -> list[dict[str, str]]:
        assert await service.get_history(session_id) == []
        return await service.append_exchange(session_id, [], "hello", "hi")

    history = asyncio.run(scenario())

    assert history == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
    ]
    assert redis.expirations[f"chat:session:{session_id}"] == 2400


def test_get_history_refreshes_expiration() -> None:
    redis = FakeRedis()
    service = make_service(redis)
    session_id = SessionService.new_session_id()
    async def scenario() -> list[dict[str, str]]:
        await service.append_exchange(session_id, [], "one", "two")
        redis.expirations[f"chat:session:{session_id}"] = 3
        return await service.get_history(session_id)

    history = asyncio.run(scenario())

    assert len(history) == 2
    assert redis.expirations[f"chat:session:{session_id}"] == 2400


def test_append_keeps_only_recent_complete_exchanges() -> None:
    redis = FakeRedis()
    service = make_service(redis, max_messages=2)
    history = [
        {"role": "user", "content": "old question"},
        {"role": "assistant", "content": "old answer"},
    ]

    updated = asyncio.run(
        service.append_exchange(
            SessionService.new_session_id(), history, "new question", "new answer"
        )
    )

    assert [item["content"] for item in updated] == ["new question", "new answer"]


def test_append_rejects_oversized_message_and_bounds_total_history() -> None:
    redis = FakeRedis()
    service = make_service(redis, max_message_chars=10, max_history_chars=12)
    session_id = SessionService.new_session_id()

    async def scenario() -> list[dict[str, str]]:
        with pytest.raises(SessionLimitExceeded):
            await service.append_exchange(session_id, [], "x" * 11, "ok")
        with pytest.raises(SessionLimitExceeded):
            await service.append_exchange(session_id, [], "12345678", "abcdefgh")
        return await service.append_exchange(session_id, [], "123456", "abcdef")

    history = asyncio.run(scenario())
    assert [item["content"] for item in history] == ["123456", "abcdef"]
    assert json.loads(redis.data[f"chat:session:{session_id}"]) == history


def test_corrupt_history_is_deleted() -> None:
    redis = FakeRedis()
    service = make_service(redis)
    session_id = SessionService.new_session_id()
    redis.data[f"chat:session:{session_id}"] = "not-json"

    assert asyncio.run(service.get_history(session_id)) == []
    assert f"chat:session:{session_id}" not in redis.data


def test_booking_state_ttl_keeps_slots_and_selection_available_with_session() -> None:
    redis = FakeRedis()
    service = make_service(redis)
    session_id = "booking-session"

    async def scenario() -> dict:
        await service.save_offered_slots(session_id, ["2030-01-02T09:00:00+03:00"])
        await service.mark_slots_shown(session_id)
        await service.save_slot_selection(session_id, "2030-01-02T09:00:00+03:00")
        return await service.get_booking_ui_state(session_id)

    state = asyncio.run(scenario())

    assert state == {
        "slots_shown": False,
        "offered_slots": ["2030-01-02T09:00:00+03:00"],
        "selected_slot": "2030-01-02T09:00:00+03:00",
        "telegram_pending": True,
        "confirmed": False,
    }
    assert redis.expirations["booking:agent-slots:booking-session"] == 2400
    assert redis.expirations["booking:selected-slot:booking-session"] == 2400


def test_confirmation_ui_state_requires_confirmed_backend_marker() -> None:
    redis = FakeRedis()
    service = make_service(redis)
    session_id = "confirmation-session"
    redis.data[f"booking:selected-slot:{session_id}"] = "2030-01-02T09:00:00+03:00"
    redis.data[f"booking:selected-application:{session_id}"] = "123"
    redis.data[f"booking:consultation-done:{session_id}"] = "1"

    pending = asyncio.run(service.get_booking_ui_state(session_id))
    assert pending["confirmed"] is False

    redis.data[f"chat:confirmed:{session_id}"] = "reservation-id"
    confirmed = asyncio.run(service.get_booking_ui_state(session_id))
    assert confirmed["confirmed"] is True
    assert confirmed["telegram_pending"] is False


def test_confirmed_reservation_state_is_recovered_from_persisted_redis_reservation() -> None:
    redis = FakeRedis()
    service = make_service(redis)
    session_id = "persisted-session"
    slot_start = "2030-01-02T09:00:00+03:00"
    redis.data[f"booking:selected-slot:{session_id}"] = slot_start
    slot_key = service._slot_key_from_selected(slot_start)
    redis.data[f"booking:slot:{slot_key}"] = "reservation-1"
    redis.data["booking:reservation:reservation-1"] = json.dumps({
        "status": "confirmed", "session_id": session_id,
    })

    state = asyncio.run(service.get_booking_ui_state(session_id))

    assert state["confirmed"] is True
    assert state["telegram_pending"] is False
