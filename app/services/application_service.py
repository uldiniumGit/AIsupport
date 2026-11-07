from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application
from app.repositories.application_repository import ApplicationRepository
from app.schemas.application import ApplicationCreate
from app.schemas.agent_tools import AgentBookingData, AgentReservationFromData


class ConsultationSlotTaken(RuntimeError):
    """Raised when another request has already booked the selected slot."""


class ApplicationService:
    def __init__(self, repository: ApplicationRepository | None = None) -> None:
        self._repository = repository or ApplicationRepository()

    def database_session(self):
        from app.database import database

        return database.session()

    async def create(self, session: AsyncSession, data: ApplicationCreate) -> Application:
        if data.consultation_at is not None:
            return await self.create_consultation(session, data)
        try:
            return await self.create_pending_application(session, data)
        except IntegrityError:
            await session.rollback()
            raise

    async def create_consultation(
        self,
        session: AsyncSession,
        data: ApplicationCreate,
    ) -> Application:
        if data.consultation_at is None:
            raise ValueError("Consultation date and time are required")
        slot_start = data.consultation_at
        return await self._insert_consultation_with_calendar_lock(session, data, slot_start)

    async def create_pending_application(
        self,
        session: AsyncSession,
        data: ApplicationCreate,
    ) -> Application:
        if data.consultation_status != "pending":
            raise ValueError("New consultation requests must start as pending")
        if data.consultation_at is None:
            raise ValueError("Pending consultation requires a selected date and time")
        try:
            return await self._insert_consultation_with_calendar_lock(session, data, data.consultation_at)
        except IntegrityError:
            await session.rollback()
            raise

    async def _insert_consultation_with_calendar_lock(
        self,
        session: AsyncSession,
        data: ApplicationCreate,
        slot_start: datetime,
    ) -> Application:
        try:
            async with session.begin():
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext('rado-ai-consultation-calendar'))")
                )
                result = await session.scalar(
                    select(Application.id).where(
                        Application.consultation_status.in_(("pending", "confirmed")),
                        Application.consultation_at.is_not(None),
                        Application.consultation_at < slot_start + timedelta(hours=1),
                        Application.consultation_at + text("interval '1 hour'") > slot_start,
                    )
                )
                if result is not None:
                    raise ConsultationSlotTaken
                application = await self._repository.create_consultation(session, data)
            await session.refresh(application)
            return application
        except ConsultationSlotTaken:
            await session.rollback()
            raise
        except IntegrityError as exc:
            await session.rollback()
            raise ConsultationSlotTaken from exc

    async def available_slots(
        self,
        session: AsyncSession,
        starts_at: datetime,
        ends_at: datetime,
    ) -> list[datetime]:
        return await self._repository.taken_consultation_slots(session, starts_at, ends_at)

    async def save_agent_booking_data(self, data: AgentBookingData) -> AgentBookingData:
        return data

    async def find_agent_availability(
        self,
        session: AsyncSession,
        starts_at: datetime,
        days: int = 7,
        *,
        timezone_name: str = "Europe/Moscow",
    ) -> list[datetime]:
        if days <= 0:
            return []
        tz = ZoneInfo(timezone_name)
        local_start = starts_at.astimezone(tz)
        earliest = local_start + timedelta(hours=24)
        latest = local_start + timedelta(days=days)
        first_day = earliest.date()
        end_day = latest.date() + timedelta(days=1)
        range_start = datetime.combine(first_day, time.min, tzinfo=tz)
        range_end = datetime.combine(end_day, time.min, tzinfo=tz)
        busy = await self._repository.taken_consultation_slots(
            session,
            range_start.astimezone(timezone.utc) - timedelta(hours=1),
            range_end.astimezone(timezone.utc),
        )
        available = []
        day = first_day
        while day < end_day:
            slot = datetime.combine(day, time(9), tzinfo=tz)
            end = datetime.combine(day, time(15), tzinfo=tz)
            while slot + timedelta(hours=1) <= end:
                slot_utc = slot.astimezone(timezone.utc)
                if (
                    slot.astimezone(timezone.utc) >= earliest.astimezone(timezone.utc)
                    and slot.astimezone(timezone.utc) <= latest.astimezone(timezone.utc)
                    and not any(
                        slot_utc < item.astimezone(timezone.utc) + timedelta(hours=1)
                        and slot_utc + timedelta(hours=1) > item.astimezone(timezone.utc)
                        for item in busy
                    )
                ):
                    available.append(slot)
                slot += timedelta(hours=1)
            day += timedelta(days=1)
        return available

    async def find_agent_availability_for_request(
        self,
        session: AsyncSession,
        booking_service,
        *,
        timezone_name: str,
    ) -> list[str]:
        tz = ZoneInfo(timezone_name)
        now = datetime.now(tz)
        slots = await self.find_agent_availability(
            session,
            now,
            days=7,
            timezone_name=timezone_name,
        )
        available = await booking_service.filter_unreserved_slots(slots)
        return [slot.isoformat() for slot in available]

    async def reserve_pending_consultation(
        self,
        session: AsyncSession,
        *,
        name: str,
        industry: str,
        problem: str,
        slot_start: datetime,
        telegram_contact: str | None = None,
        timezone_name: str = "Europe/Moscow",
    ) -> Application:
        if slot_start.tzinfo is None or slot_start.utcoffset() is None:
            raise ValueError("slot_start must include a timezone offset")
        tz = ZoneInfo(timezone_name)
        now = datetime.now(timezone.utc)
        slot_utc = slot_start.astimezone(timezone.utc).replace(second=0, microsecond=0)
        if not (now + timedelta(hours=24)).replace(second=0, microsecond=0) <= slot_utc <= now + timedelta(days=7):
            raise ValueError("Slot must be between 24 hours and 7 days from now")
        local_slot = slot_start.astimezone(tz)
        if local_slot.minute or local_slot.second or local_slot.microsecond:
            raise ValueError("Slot must start on a whole hour")
        if local_slot.hour < 9 or local_slot.hour + 1 > 15:
            raise ValueError("Slot is outside consultation hours")
        if not name.strip() or not industry.strip() or not problem.strip():
            raise ValueError("Name, industry and problem are required")
        data = ApplicationCreate(
            name=name,
            industry=industry,
            problem=problem,
            consultation_at=slot_start,
            telegram_contact=telegram_contact,
            consultation_status="pending",
        )
        return await self._insert_consultation_with_calendar_lock(session, data, slot_start)

    async def update_pending_telegram_contact(
        self,
        session: AsyncSession,
        application_id: int,
        telegram_contact: str,
    ) -> None:
        application = await session.get(Application, application_id)
        if application is None or application.consultation_status != "pending":
            raise ValueError("Pending consultation was not found")
        application.telegram_contact = telegram_contact
        await session.commit()

    async def confirm_pending_consultation(
        self,
        session: AsyncSession,
        application_id: int,
    ) -> Application:
        if not session.in_transaction():
            async with session.begin():
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext('rado-ai-consultation-calendar'))")
                )
                application = await session.get(Application, application_id, with_for_update=True)
                if application is None or application.consultation_status != "pending":
                    raise ValueError("Pending consultation was not found")
                application.consultation_status = "confirmed"
        else:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext('rado-ai-consultation-calendar'))")
            )
            application = await session.get(Application, application_id, with_for_update=True)
            if application is None or application.consultation_status != "pending":
                raise ValueError("Pending consultation was not found")
            application.consultation_status = "confirmed"
            await session.commit()
        await session.refresh(application)
        return application

    async def create_chat_pending_consultation(
        self,
        session: AsyncSession,
        data: ApplicationCreate,
    ) -> Application:
        if data.consultation_status != "pending" or data.consultation_at is None or data.telegram_contact is None:
            raise ValueError("Chat booking requires a pending slot and Telegram contact")
        return await self._insert_consultation_with_calendar_lock(session, data, data.consultation_at)

    async def reserve_agent_consultation(
        self,
        session: AsyncSession,
        data: AgentReservationFromData,
        booking_service,
        *,
        timezone_name: str,
        bot_username: str,
    ) -> dict[str, Any]:
        if data.missing_fields():
            return {"ok": False, "error": "All client booking data must be collected"}
        tz = ZoneInfo(timezone_name)
        now = datetime.now(tz)
        slot = data.slot_start.astimezone(tz)
        first_slot = now + timedelta(hours=24)
        last_slot = now + timedelta(days=7)
        if not first_slot <= data.slot_start.astimezone(tz) <= last_slot:
            return {"ok": False, "error": "Slot is outside the allowed booking window"}
        if data.slot_start <= now:
            return {"ok": False, "error": "Slot is not in the future"}
        if slot.minute or slot.second or slot.microsecond or slot.hour < 9 or slot.hour + 1 > 15:
            return {"ok": False, "error": "Slot is outside business hours"}
        if not await self.ensure_agent_slot_available(session, data.slot_start):
            return {"ok": False, "error": "Slot is no longer available"}
        if await booking_service.is_slot_reserved(data.slot_start):
            return {"ok": False, "error": "Slot is no longer available"}
        reservation = await booking_service.reserve_agent_request(data)
        if reservation is None:
            return {"ok": False, "error": "Slot is no longer available"}
        return {
            "ok": True,
            "reservation_id": reservation["reservation_id"],
            "confirmation_url": booking_service.telegram_deep_link(
                reservation["confirmation_token"],
                bot_username,
            ),
            "expires_at": reservation["expires_at"],
            "status": "awaiting_telegram_confirmation",
        }

    async def ensure_agent_slot_available(
        self,
        session: AsyncSession,
        slot_start: datetime,
    ) -> bool:
        slot_utc = slot_start.astimezone(timezone.utc)
        busy = await self._repository.taken_consultation_slots(
            session,
            slot_utc - timedelta(hours=1),
            slot_utc + timedelta(hours=1),
        )
        return not any(
            slot_utc < item.astimezone(timezone.utc) + timedelta(hours=1)
            and slot_utc + timedelta(hours=1) > item.astimezone(timezone.utc)
            for item in busy
        )

    async def upcoming_consultations(
        self,
        session: AsyncSession,
        now: datetime,
    ) -> list[Application]:
        return await self._repository.upcoming_consultations(session, now)

    async def cleanup_expired_consultations(self, session: AsyncSession, now: datetime) -> int:
        return await self._repository.delete_expired_consultations(session, now)
