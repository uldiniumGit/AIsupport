import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy.exc import SQLAlchemyError

from app.schemas.application import ApplicationCreate
from app.schemas.agent_tools import AgentReservationFromData
from app.schemas.booking import BookingReservationCreate


class ConsultationSlotTaken(RuntimeError):
    """Raised when another request has already booked the selected slot."""

logger = logging.getLogger(__name__)


BOOK_RESERVATION_LUA = """
if redis.call('EXISTS', KEYS[1]) == 1 or redis.call('EXISTS', KEYS[2]) == 1 or redis.call('EXISTS', KEYS[3]) == 1 or redis.call('EXISTS', KEYS[4]) == 1 then
    return 0
end
redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
redis.call('SET', KEYS[2], ARGV[3], 'EX', ARGV[2])
redis.call('SET', KEYS[3], ARGV[4], 'EX', ARGV[2])
redis.call('SET', KEYS[4], ARGV[4], 'EX', ARGV[2])
return 1
"""

GET_RESERVATION_BY_TOKEN_LUA = """
local reservation_id = redis.call('GET', KEYS[1])
if not reservation_id then
    return false
end
return redis.call('GET', 'booking:reservation:' .. reservation_id)
"""

CLAIM_CONFIRMATION_LUA = """
local reservation_id = redis.call('GET', KEYS[1])
if not reservation_id then
    return false
end
local reservation_key = 'booking:reservation:' .. reservation_id
local raw = redis.call('GET', reservation_key)
if not raw then
    return false
end
local booking = cjson.decode(raw)
if booking['status'] ~= 'reserved' then
    return false
end
booking['status'] = 'confirming'
local updated = cjson.encode(booking)
redis.call('SET', reservation_key, updated, 'XX', 'KEEPTTL')
return updated
"""

RETRY_CONFIRMATION_LUA = """
local reservation_id = redis.call('GET', KEYS[1])
if not reservation_id then
    return false
end
local reservation_key = 'booking:reservation:' .. reservation_id
local raw = redis.call('GET', reservation_key)
if not raw then
    return false
end
local booking = cjson.decode(raw)
if booking['status'] ~= 'confirming' then
    return false
end
booking['status'] = 'reserved'
local updated = cjson.encode(booking)
redis.call('SET', reservation_key, updated, 'XX', 'KEEPTTL')
return updated
"""

ATTACH_TELEGRAM_CHAT_LUA = """
local reservation_id = redis.call('GET', KEYS[1])
if not reservation_id then
    return false
end
local reservation_key = 'booking:reservation:' .. reservation_id
local raw = redis.call('GET', reservation_key)
if not raw then
    return false
end
local booking = cjson.decode(raw)
if booking['status'] ~= 'reserved' then
    return false
end
if booking['telegram_chat_id'] and booking['telegram_chat_id'] ~= ARGV[1] then
    return false
end
booking['telegram_chat_id'] = ARGV[1]
local updated = cjson.encode(booking)
redis.call('SET', reservation_key, updated, 'XX', 'KEEPTTL')
return updated
"""

FINISH_CONFIRMATION_LUA = """
local reservation_id = redis.call('GET', KEYS[1])
if not reservation_id then
    return false
end
local reservation_key = 'booking:reservation:' .. reservation_id
local raw = redis.call('GET', reservation_key)
if not raw then
    return false
end
local booking = cjson.decode(raw)
if booking['status'] ~= 'confirming' then
    return false
end
if not booking['application_id'] then
    redis.call('DEL', 'booking:slot:' .. booking['slot_key'])
    redis.call('DEL', 'booking:slot-owner:' .. booking['slot_key'])
end
if booking['application_id'] then
    booking['status'] = 'confirmed'
    redis.call('SET', reservation_key, cjson.encode(booking), 'EX', 86400)
    redis.call('SET', 'booking:confirmation:' .. ARGV[1], reservation_id, 'EX', 86400)
    redis.call('SET', 'booking:reservation-token:' .. reservation_id, 'booking:confirmation:' .. ARGV[1], 'EX', 86400)
else
redis.call('DEL', KEYS[1])
redis.call('DEL', 'booking:reservation-token:' .. reservation_id)
redis.call('DEL', reservation_key)
end
return booking['reservation_id']
"""

RELEASE_RESERVATION_LUA = """
local reservation_id = redis.call('GET', KEYS[1])
if not reservation_id then
    return 0
end
local raw = redis.call('GET', 'booking:reservation:' .. reservation_id)
if not raw then
    redis.call('DEL', KEYS[1])
    return 1
end
local booking = cjson.decode(raw)
if booking['status'] == 'confirmed' then return 0 end
redis.call('DEL', 'booking:slot:' .. booking['slot_key'])
redis.call('DEL', 'booking:slot-owner:' .. booking['slot_key'])
redis.call('DEL', 'booking:reservation:' .. reservation_id)
redis.call('DEL', 'booking:reservation-token:' .. reservation_id)
redis.call('DEL', KEYS[1])
return 1
"""


class BookingReservationService:
    def __init__(self, redis: Redis, *, ttl_seconds: int = 5 * 60 * 60) -> None:
        self._redis = redis
        self._ttl_seconds = ttl_seconds

    @staticmethod
    def _slot_key(slot_start: datetime) -> str:
        canonical = slot_start.astimezone(timezone.utc).isoformat(timespec="seconds")
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _token_key(token: str) -> str:
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        return f"booking:confirmation:{token_hash}"

    async def reserve(
        self,
        data: BookingReservationCreate,
    ) -> dict[str, Any] | None:
        return await self.reserve_slot(data)

    def telegram_deep_link(self, token: str, bot_username: str) -> str:
        if not token or len(token) > 64 or not bot_username:
            raise ValueError("Telegram bot username or deep-link payload is invalid")
        return f"https://t.me/{bot_username.lstrip('@')}?start={token}"

    async def get_by_reservation_id(self, reservation_id: str) -> dict[str, Any] | None:
        raw = await self._redis.get(f"booking:reservation:{reservation_id}")
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw) if raw else None

    async def retry(self, reservation_id: str) -> dict[str, Any] | None:
        reservation = await self.get_by_reservation_id(reservation_id)
        if reservation is None:
            return None
        if reservation.get("status") != "reserved":
            return None
        if reservation.get("application_id"):
            return None
        token = await self._redis.get(self._token_key_for_reservation(reservation_id))
        if not token:
            return None
        reservation["confirmation_token"] = token
        return reservation

    async def is_slot_reserved(self, slot_start: datetime) -> bool:
        return bool(await self._redis.exists(f"booking:slot:{self._slot_key(slot_start)}"))

    async def get_reservation_for_slot(self, slot_start: datetime) -> dict[str, Any] | None:
        reservation_id = await self._redis.get(f"booking:slot:{self._slot_key(slot_start)}")
        if reservation_id is None:
            return None
        reservation = await self.get_by_reservation_id(reservation_id)
        if reservation is None:
            return None
        token = await self._redis.get(self._token_key_for_reservation(reservation_id))
        if token:
            if isinstance(token, bytes):
                token = token.decode("utf-8")
            reservation["confirmation_token"] = token
        return reservation

    async def filter_unreserved_slots(self, slots: list[datetime]) -> list[datetime]:
        if not slots:
            return []
        keys = [f"booking:slot:{self._slot_key(slot)}" for slot in slots]
        reserved = await self._redis.mget(keys)
        return [
            slot
            for slot, reservation_id in zip(slots, reserved, strict=True)
            if reservation_id is None
        ]

    async def reserve_slot(self, data: BookingReservationCreate) -> dict[str, Any] | None:
        reservation_id = str(uuid4())
        token = secrets.token_urlsafe(32)
        slot_key = self._slot_key(data.slot_start)
        token_key = self._token_key(token)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=self._ttl_seconds)
        reservation = {
            "reservation_id": reservation_id,
            "slot_key": slot_key,
            "slot_start": data.slot_start.astimezone(timezone.utc).isoformat(),
            "name": data.name,
            "telegram_contact": data.telegram_contact,
            "website_language": data.website_language,
            "brief": data.brief.model_dump(),
            "status": "reserved",
            **({"application_id": data.application_id} if data.application_id is not None else {}),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": expires_at.isoformat(),
        }
        raw = json.dumps(reservation, ensure_ascii=False, separators=(",", ":"))
        created = await self._redis.eval(
            BOOK_RESERVATION_LUA,
            4,
            f"booking:slot:{slot_key}",
            f"booking:reservation:{reservation_id}",
            token_key,
            self._token_key_for_reservation(reservation_id),
            reservation_id,
            self._ttl_seconds,
            raw,
            token,
        )
        return {**reservation, "confirmation_token": token} if created else None

    async def reserve_slot_for_session(
        self,
        data: BookingReservationCreate,
        session_id: str,
    ) -> dict[str, Any] | None:
        reservation = await self.reserve_slot(data)
        if reservation is None:
            return None
        reservation["session_id"] = session_id
        await self.update_reservation(reservation)
        return reservation

    async def attach_pending_application(self, slot_start: datetime, application_id: int) -> None:
        reservation = await self.get_reservation_for_slot(slot_start)
        if reservation is None or reservation.get("application_id"):
            raise ConsultationSlotTaken
        reservation["application_id"] = application_id
        await self.update_reservation(reservation)

    async def reserve_agent_request(self, data: AgentReservationFromData) -> dict[str, Any] | None:
        booking_data = BookingReservationCreate(
            name=data.name,
            telegram_contact=data.telegram_contact,
            website_language=data.website_language,
            slot_start=data.slot_start,
            brief={
                "industry": data.industry,
                "problem": data.problem,
                "desired_outcome": data.desired_outcome,
            },
        )
        return await self.reserve_slot(booking_data)

    async def update_reservation(self, reservation: dict[str, Any]) -> None:
        ttl = max(1, int((datetime.fromisoformat(reservation["expires_at"]) - datetime.now(timezone.utc)).total_seconds()))
        stored = {key: value for key, value in reservation.items() if key != "confirmation_token"}
        await self._redis.set(
            f"booking:reservation:{reservation['reservation_id']}",
            json.dumps(stored, ensure_ascii=False, separators=(",", ":")),
            ex=ttl,
        )
        token = reservation.get("confirmation_token")
        if token:
            await self._redis.set(self._token_key(token), reservation["reservation_id"], ex=ttl)

    async def update_reservation_telegram_contact(self, reservation: dict[str, Any], telegram_contact: str) -> None:
        reservation["telegram_contact"] = telegram_contact
        await self.update_reservation(reservation)

    @staticmethod
    def _token_key_for_reservation(reservation_id: str) -> str:
        return f"booking:reservation-token:{reservation_id}"

    async def finalize_application(
        self,
        token: str,
        application_service,
        session,
        telegram_service,
        *,
        timezone_name: str = "Europe/Moscow",
    ) -> dict[str, Any] | None:
        reservation = await self.get_by_confirmation_token(token)
        if reservation is None:
            return None
        if reservation.get("application_id") and reservation.get("status") == "confirmed":
            return {**reservation, "already_confirmed": True}
        if not reservation.get("telegram_chat_id"):
            return {**reservation, "telegram_failed": True}
        if reservation["status"] == "confirming":
            existing_confirmation = await self._redis.get(f"booking:confirmed:{reservation['reservation_id']}")
            if existing_confirmation:
                return {**reservation, "application_id": int(existing_confirmation), "already_confirmed": True}
            return {**reservation, "confirmation_in_progress": True}
        if reservation["status"] != "reserved":
            return None
        slot = datetime.fromisoformat(reservation["slot_start"]).astimezone(ZoneInfo(timezone_name))
        slot_display = f"{slot.strftime('%Y-%m-%d %H:%M')} UTC+03:00"
        telegram_chat_id = reservation["telegram_chat_id"]
        if telegram_chat_id is None:
            return {**reservation, "telegram_failed": True}
        client_text = (
            f"RADO AI: ваша консультация подтверждена на {slot_display}."
            if reservation["website_language"] == "ru"
            else f"RADO AI: your consultation is confirmed for {slot_display}."
        )
        existing_confirmation = await self._redis.get(f"booking:confirmed:{reservation['reservation_id']}")
        if existing_confirmation:
            return {**reservation, "application_id": int(existing_confirmation), "already_confirmed": True}
        claimed = await self.claim_confirmation(token)
        if claimed is None:
            current = await self.get_by_confirmation_token(token)
            if current and current.get("status") == "confirmed":
                return {**current, "already_confirmed": True}
            existing_confirmation = await self._redis.get(
                f"booking:confirmed:{reservation['reservation_id']}"
            )
            if existing_confirmation:
                return {
                    **reservation,
                    "application_id": int(existing_confirmation),
                    "already_confirmed": True,
                }
            return None
        reservation = claimed
        try:
            if reservation.get("application_id"):
                application = await application_service.confirm_pending_consultation(session, reservation["application_id"])
            else:
                application = await application_service.create_consultation(
                    session,
                    ApplicationCreate(
                        name=reservation["name"],
                        industry=reservation["brief"].get("industry", "Не указано"),
                        problem=reservation["brief"].get("problem", "Consultation booking"),
                        consultation_at=datetime.fromisoformat(reservation["slot_start"]),
                        telegram_contact=reservation["telegram_contact"],
                        consultation_status="confirmed",
                    ),
                )
        except (SQLAlchemyError, ValueError, ConsultationSlotTaken):
            await self.retry_confirmation(token)
            raise
        if reservation.get("application_id"):
            await self.finish_confirmation(token)
            await self._mark_chat_confirmed(reservation)
            client_sent = await telegram_service.send_message(telegram_chat_id, client_text)
            if not client_sent:
                logger.warning("Client confirmation message failed after booking confirmation")
            admin_sent = await telegram_service.notify_confirmed_consultation(application)
            if not admin_sent:
                logger.warning("Admin notification failed after booking confirmation")
            await self.persist_application_confirmation(reservation, token)
            return {**reservation, "application_id": application.id}
        claimed_confirmation = await self._redis.set(
            f"booking:confirmed:{reservation['reservation_id']}",
            application.id,
            ex=24 * 60 * 60,
            nx=True,
        )
        if claimed_confirmation:
            try:
                await telegram_service.notify_confirmed_consultation(application)
            except Exception as exc:
                logger.warning("Admin consultation notification failed: %s", type(exc).__name__)
        if not await telegram_service.send_message(telegram_chat_id, client_text):
            logger.warning("Client consultation confirmation message failed")
        await self.finish_confirmation(token)
        await self._mark_chat_confirmed(reservation)
        return {**reservation, "application_id": application.id}

    async def _mark_chat_confirmed(self, reservation: dict[str, Any]) -> None:
        session_id = reservation.get("session_id")
        if session_id:
            await self._redis.set(
                f"chat:confirmed:{session_id}",
                reservation["reservation_id"],
                ex=24 * 60 * 60,
            )

    async def confirm_pending_application(
        self,
        token: str,
        application_service,
        session,
        telegram_service,
    ) -> dict[str, Any] | None:
        reservation = await self.get_by_confirmation_token(token)
        if reservation is None or not reservation.get("telegram_chat_id"):
            return None
        if reservation.get("status") == "confirming":
            return {**reservation, "confirmation_in_progress": True}
        if reservation.get("status") == "confirmed":
            return {**reservation, "already_confirmed": True}
        if not reservation.get("application_id"):
            return {**reservation, "confirmation_in_progress": False, "pending_application_required": True}
        if reservation.get("status") != "reserved":
            return None
        application_id = reservation.get("application_id")
        if not isinstance(application_id, int):
            return None
        claimed = await self.claim_confirmation(token)
        if claimed is None:
            current = await self.get_by_confirmation_token(token)
            if current and current.get("status") == "confirmed":
                return {**current, "already_confirmed": True}
            return None
        if claimed.get("application_id"):
            reservation = claimed
            if not reservation.get("telegram_chat_id"):
                await self.retry_confirmation(token)
                return {**reservation, "telegram_failed": True}
        try:
            application = await application_service.confirm_pending_consultation(session, application_id)
        except (SQLAlchemyError, ValueError):
            await self.retry_confirmation(token)
            raise
        await self.finish_confirmation(token)
        await self._mark_chat_confirmed(reservation)
        client_sent = await telegram_service.send_message(
            reservation["telegram_chat_id"],
            "Ваша консультация RADO AI подтверждена.",
        )
        if not client_sent:
            logger.warning("Client confirmation message failed after booking was confirmed")
        admin_sent = await telegram_service.notify_confirmed_consultation(application)
        if not admin_sent:
            logger.warning("Admin notification failed after booking was confirmed")
        await self.persist_application_confirmation(reservation, token)
        return {**reservation, "status": "confirmed", "application_id": application.id, "already_confirmed": True}

    async def persist_application_confirmation(self, reservation: dict[str, Any], token: str) -> None:
        ttl = 24 * 60 * 60
        reservation["status"] = "confirmed"
        await self._redis.set(
            f"booking:reservation:{reservation['reservation_id']}",
            json.dumps(reservation, ensure_ascii=False, separators=(",", ":")),
            ex=ttl,
        )
        await self._redis.set(self._token_key(token), reservation["reservation_id"], ex=ttl)

    async def get_by_confirmation_token(self, token: str) -> dict[str, Any] | None:
        token_key = self._token_key(token)
        raw = await self._redis.eval(GET_RESERVATION_BY_TOKEN_LUA, 1, token_key)
        if not raw:
            return None
        return json.loads(raw)

    async def attach_telegram_chat(self, token: str, chat_id: str | int) -> dict[str, Any] | None:
        token_key = self._token_key(token)
        raw = await self._redis.eval(ATTACH_TELEGRAM_CHAT_LUA, 1, token_key, str(chat_id))
        return json.loads(raw) if raw else None

    async def claim_confirmation(self, token: str) -> dict[str, Any] | None:
        token_key = self._token_key(token)
        raw = await self._redis.eval(CLAIM_CONFIRMATION_LUA, 1, token_key)
        return json.loads(raw) if raw else None

    async def retry_confirmation(self, token: str) -> dict[str, Any] | None:
        token_key = self._token_key(token)
        raw = await self._redis.eval(RETRY_CONFIRMATION_LUA, 1, token_key)
        return json.loads(raw) if raw else None

    async def finish_confirmation(self, token: str) -> str | None:
        token_key = self._token_key(token)
        result = await self._redis.eval(FINISH_CONFIRMATION_LUA, 1, token_key, token)
        return result

    async def release(self, token: str) -> bool:
        token_key = self._token_key(token)
        result = await self._redis.eval(RELEASE_RESERVATION_LUA, 1, token_key)
        return bool(result)
