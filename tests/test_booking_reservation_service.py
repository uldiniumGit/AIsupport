import asyncio
import json
from datetime import datetime, timezone

from app.schemas.booking import BookingReservationCreate
from app.services.booking_reservation_service import BookingReservationService


class AtomicFakeRedis:
    """Small deterministic Redis eval fake for the reservation Lua scripts."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int] = {}

    async def mget(self, keys):
        return [self.data.get(key) for key in keys]

    async def exists(self, key):
        return int(key in self.data)

    async def set(self, key, value, *, ex=None, nx=False):
        if nx and key in self.data:
            return None
        self.data[key] = value
        if ex:
            self.ttl[key] = ex
        return True

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, *, ex=None, nx=False):
        if nx and key in self.data:
            return None
        self.data[key] = value
        if ex is not None:
            self.ttl[key] = ex
        return True

    async def eval(self, script: str, numkeys: int, *args):
        keys = list(args[:numkeys])
        argv = list(args[numkeys:])
        if "booking['status'] == 'confirmed'" in script and "return 0" in script and "booking:slot:" not in keys[0]:
            token_key = keys[0]
            reservation_id = self.data.get(token_key)
            if not reservation_id:
                return 0
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record.get("status") == "confirmed":
                return 0
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return 1
        if "booking:slot:" in keys[0] and "SET', KEYS[4]" not in script:
            assert numkeys == 4
            slot_key, reservation_key, token_key, reservation_token_key = keys
            reservation_id, ttl, reservation_raw, token = argv
            if slot_key in self.data:
                return 0
            self.data[slot_key] = reservation_id
            self.data[reservation_key] = reservation_raw
            self.data[token_key] = reservation_id
            self.data[reservation_token_key] = token
            for key in keys:
                self.ttl[key] = int(ttl)
            return 1

        token_key = keys[0]
        reservation_id = self.data.get(token_key)
        if "booking['status'] = 'confirming'" in script and "booking['status'] ~= 'reserved'" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "reserved":
                return None
            record["status"] = "confirming"
            updated = json.dumps(record)
            self.data[f"booking:reservation:{reservation_id}"] = updated
            return updated
        if "booking['status'] = 'reserved'" in script and "booking['status'] ~= 'confirming'" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            record["status"] = "reserved"
            updated = json.dumps(record)
            self.data[f"booking:reservation:{reservation_id}"] = updated
            return updated
        if "local reservation_id = redis.call('GET', KEYS[1])" in script and not reservation_id:
            return None if "return false" in script else 0
        if "local reservation_id = redis.call('GET', KEYS[1])" in script and reservation_id and "booking['status'] = 'confirming'" not in script and "booking['status'] = 'reserved'" not in script and "return booking['reservation_id']" not in script:
            reservation_key = f"booking:reservation:{reservation_id}"
            raw = self.data.get(reservation_key)
            if "booking['telegram_chat_id'] = ARGV[1]" in script and raw:
                record = json.loads(raw)
                record["telegram_chat_id"] = argv[0]
                self.data[reservation_key] = json.dumps(record)
                return self.data[reservation_key]
            if raw is not None:
                return raw
        if "booking['status'] ~= 'reserved'" in script and "booking['status'] = 'confirming'" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            record["status"] = "confirming"
            self.data[f"booking:reservation:{reservation_id}"] = json.dumps(record)
            return json.dumps(record)
        if "booking['status'] ~= 'confirming'" in script and "booking['status'] = 'reserved'" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            record["status"] = "reserved"
            self.data[f"booking:reservation:{reservation_id}"] = json.dumps(record)
            return json.dumps(record)
        if "return booking['reservation_id']" in script and "redis.call('DEL', reservation_key)" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            self.data.pop(f"booking:reservation-token:{reservation_id}", None)
            return reservation_id
        if "return booking['reservation_id']" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            self.data.pop(f"booking:reservation-token:{reservation_id}", None)
            if record.get("application_id"):
                record["status"] = "confirmed"
                self.data[f"booking:reservation:{reservation_id}"] = json.dumps(record)
                self.data[token_key] = reservation_id
                self.data[f"booking:reservation-token:{reservation_id}"] = token_key
                return reservation_id
            return reservation_id
        if "redis.call('DEL', 'booking:slot:' .. booking['slot_key'])" in script and "return reservation_id" in script and "booking['status'] ~= 'confirming'" not in script and "booking['reservation_id']" not in script:
            reservation_key = f"booking:reservation:{reservation_id}"
            raw = self.data.get(reservation_key)
            if raw is None:
                return None
            record = json.loads(raw)
            if record["status"] != "confirming" and not record.get("application_id"):
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(reservation_key, None)
            self.data.pop(token_key, None)
            return reservation_id
        if "return reservation_id" in script and "booking['status'] ~= 'confirming' then" in script and "redis.call('DEL', reservation_key)" not in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return reservation_id
        if "booking['status'] ~= 'confirming' then" in script and "redis.call('DEL', reservation_key)" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return reservation_id
        if "local reservation_key = 'booking:reservation:' .. reservation_id" in script:
            reservation_key = f"booking:reservation:{reservation_id}"
            raw = self.data.get(reservation_key)
            if raw is None:
                return None
            record = json.loads(raw)
            if "booking['status'] ~= 'reserved'" in script:
                if record["status"] != "reserved":
                    return None
                record["status"] = "confirming"
                updated = json.dumps(record)
                self.data[reservation_key] = updated
                return updated
            if "booking['status'] ~= 'confirming'" in script:
                if record["status"] != "confirming":
                    return None
                record["status"] = "reserved"
                updated = json.dumps(record)
                self.data[reservation_key] = updated
                return updated
        if "booking:slot:' .. booking['slot_key']" in script and "booking['status'] == 'confirmed'" in script:
            raw = self.data.get(f"booking:reservation:{reservation_id}")
            if raw:
                record = json.loads(raw)
                if record.get("status") == "confirmed":
                    return 0
                self.data.pop(f"booking:slot:{record['slot_key']}", None)
                self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return 1
        if "if booking['status'] ~= 'confirming' then" in script and "redis.call('DEL', reservation_key)" not in script and "return booking['reservation_id']" not in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return reservation_id
        if "booking['status'] ~= 'confirming' then" in script and "return booking['reservation_id']" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return reservation_id
        if "booking:slot:' .. booking['slot_key']" in script and "booking['status'] == 'confirmed'" not in script:
            raw = self.data.get(f"booking:reservation:{reservation_id}")
            if raw is None:
                return 0
            record = json.loads(raw)
            if record.get("status") == "confirmed":
                return 0
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return 1
        if "booking['status'] ~= 'confirming' and not booking['application_id']" in script:
            record = json.loads(self.data[f"booking:reservation:{reservation_id}"])
            if record["status"] != "confirming":
                return None
            self.data.pop(f"booking:slot:{record['slot_key']}", None)
            self.data.pop(f"booking:reservation:{reservation_id}", None)
            self.data.pop(token_key, None)
            return reservation_id
        raise AssertionError("Unexpected reservation Lua script")

    async def exists(self, key: str) -> int:
        return int(key in self.data)

    async def exists(self, key: str) -> int:
        return int(key in self.data)


def make_request(slot_start: datetime | None = None) -> BookingReservationCreate:
    return BookingReservationCreate(
        name="Taylor",
        telegram_contact="@taylor_user",
        website_language="en",
        slot_start=slot_start or datetime(2026, 11, 10, 9, tzinfo=timezone.utc),
        brief={
            "industry": "SaaS",
            "product_and_support_problem": "Customers need technical support",
            "desired_outcome": "Reduce repetitive questions",
        },
    )


def test_reservation_is_created_with_five_hour_ttl_and_opaque_token() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)

    reservation = asyncio.run(service.reserve(make_request()))

    assert reservation is not None
    assert reservation["status"] == "reserved"
    assert len(reservation["confirmation_token"]) <= 64
    assert all(ttl == 18000 for ttl in redis.ttl.values())
    stored = json.loads(redis.data[f"booking:reservation:{reservation['reservation_id']}"])
    assert stored["telegram_contact"] == "@taylor_user"
    assert "confirmation_token" not in stored


def test_only_first_reservation_can_claim_a_slot() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)

    first = asyncio.run(service.reserve(make_request()))
    second = asyncio.run(service.reserve(make_request()))

    assert first is not None
    assert second is None


def test_filter_unreserved_slots_excludes_slots_held_in_redis() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)
    available = datetime(2030, 1, 2, 9, tzinfo=timezone.utc)
    held = datetime(2030, 1, 2, 10, tzinfo=timezone.utc)
    redis.data[f"booking:slot:{service._slot_key(held)}"] = "reservation-id"

    result = asyncio.run(service.filter_unreserved_slots([available, held]))

    assert result == [available]


def test_confirmation_can_retry_without_extending_reservation_ttl() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)
    reservation = asyncio.run(service.reserve(make_request()))
    assert reservation is not None
    initial_ttl = dict(redis.ttl)

    claimed = asyncio.run(service.claim_confirmation(reservation["confirmation_token"]))
    retried = asyncio.run(service.retry_confirmation(reservation["confirmation_token"]))

    assert claimed["status"] == "confirming"
    assert retried["status"] == "reserved"
    assert redis.ttl == initial_ttl


def test_finished_confirmation_consumes_token_and_releases_redis_slot_lock() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)
    reservation = asyncio.run(service.reserve(make_request()))
    assert reservation is not None
    token = reservation["confirmation_token"]
    assert asyncio.run(service.claim_confirmation(token)) is not None

    finished_id = asyncio.run(service.finish_confirmation(token))

    assert finished_id == reservation["reservation_id"]
    assert asyncio.run(service.get_by_confirmation_token(token)) is None
    assert not any(key.startswith("booking:") for key in redis.data)


def test_release_is_idempotent_and_frees_slot() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)
    reservation = asyncio.run(service.reserve(make_request()))
    assert reservation is not None

    assert asyncio.run(service.release(reservation["confirmation_token"])) is True
    assert asyncio.run(service.release(reservation["confirmation_token"])) is False
    replacement = asyncio.run(service.reserve(make_request()))
    assert replacement is not None


def test_expired_token_is_not_resolvable() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)
    reservation = asyncio.run(service.reserve(make_request()))
    assert reservation is not None
    token_key = service._token_key(reservation["confirmation_token"])
    redis.data.pop(token_key)

    assert asyncio.run(service.get_by_confirmation_token(reservation["confirmation_token"])) is None


def test_token_payload_does_not_contain_client_data() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)

    reservation = asyncio.run(service.reserve(make_request()))

    assert reservation is not None
    token = reservation["confirmation_token"]
    assert "Taylor" not in token
    assert "taylor_user" not in token
    assert "SaaS" not in token


def test_telegram_deep_link_contains_only_opaque_token_and_fits_limit() -> None:
    service = BookingReservationService(AtomicFakeRedis())
    token = "opaque-random-token"

    link = service.telegram_deep_link(token, "@rado_ai_test_bot")

    assert link == f"https://t.me/rado_ai_test_bot?start={token}"
    assert len(token) <= 64
    assert "Taylor" not in link


def test_telegram_deep_link_rejects_missing_bot_username() -> None:
    service = BookingReservationService(AtomicFakeRedis())

    try:
        service.telegram_deep_link("opaque-token", "")
    except ValueError as exc:
        assert "username" in str(exc)
    else:
        raise AssertionError("Missing bot username was accepted")


def test_attaching_telegram_chat_preserves_reservation_and_sets_chat_id() -> None:
    redis = AtomicFakeRedis()
    service = BookingReservationService(redis)
    reservation = asyncio.run(service.reserve(make_request()))
    assert reservation is not None

    attached = asyncio.run(
        service.attach_telegram_chat(reservation["confirmation_token"], 98765)
    )

    assert attached is not None
    assert attached["telegram_chat_id"] == "98765"
