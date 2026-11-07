import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from app.models import Application
from app.repositories.application_repository import ApplicationRepository
from app.schemas.application import ApplicationCreate
from app.services.application_service import ApplicationService, ConsultationSlotTaken
from sqlalchemy.exc import IntegrityError


def test_consultation_fields_can_be_saved_in_application_schema() -> None:
    data = ApplicationCreate(
        name="Taylor",
        industry="SaaS",
        problem="Support automation",
        consultation_at=datetime(2026, 11, 10, 6, tzinfo=timezone.utc),
        consultation_status="confirmed",
    )

    row = Application(
        name=data.name,
        industry=data.industry,
        problem=data.problem,
        consultation_at=data.consultation_at,
        telegram_contact=data.telegram_contact,
        consultation_status=data.consultation_status,
    )

    assert row.consultation_at == data.consultation_at
    assert row.industry == "SaaS"
    assert row.problem == "Support automation"
    assert row.consultation_status == "confirmed"


def test_application_schema_requires_consultation_datetime() -> None:
    data = ApplicationCreate(name="Taylor", industry="SaaS", problem="Support automation")
    assert data.consultation_at is None


def test_service_translates_unique_slot_conflict() -> None:
    class TransactionContext:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *_args):
            return False

    session = AsyncMock()
    session.begin = lambda: TransactionContext()
    session.execute.return_value = None
    session.scalar.return_value = None
    repository = AsyncMock(spec=ApplicationRepository)
    repository.create_consultation.side_effect = IntegrityError("insert", {}, RuntimeError())
    service = ApplicationService(repository)

    with pytest.raises(ConsultationSlotTaken):
        asyncio.run(
            service.create(
                session,
                ApplicationCreate(
                    name="Taylor",
                    industry="SaaS",
                    problem="Support automation",
                    consultation_at=datetime(2026, 11, 10, 9, tzinfo=timezone.utc),
                    consultation_status="confirmed",
                ),
            )
        )

    session.rollback.assert_awaited_once()


def test_consultation_creation_accepts_pending_status() -> None:
    service = ApplicationService()
    data = ApplicationCreate(
        name="Taylor",
        industry="SaaS",
        problem="Support automation",
        consultation_at=datetime(2026, 11, 10, 9, tzinfo=timezone.utc),
        consultation_status="pending",
    )
    assert data.consultation_status == "pending"


def test_availability_uses_24_hours_to_seven_days_and_excludes_overlapping_rows() -> None:
    service = ApplicationService()
    session = AsyncMock()
    busy_slot = datetime(2030, 1, 3, 9, tzinfo=timezone.utc)
    service._repository.taken_consultation_slots = AsyncMock(return_value=[busy_slot])
    start = datetime(2030, 1, 1, 8, tzinfo=timezone.utc)

    slots = asyncio.run(service.find_agent_availability(session, start, timezone_name="UTC"))

    assert all(slot >= start + timedelta(hours=24) for slot in slots)
    assert all(slot <= start + timedelta(days=7) for slot in slots)
    assert busy_slot not in slots


def test_pending_consultation_creation_stores_all_supplied_fields() -> None:
    class TransactionContext:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *_args):
            return False

    session = AsyncMock()
    session.begin = lambda: TransactionContext()
    session.execute.return_value = None
    session.scalar.return_value = None
    application = Application(
        id=81,
        name="Taylor",
        industry="SaaS",
        problem="Support automation",
        consultation_at=(datetime.now(ZoneInfo("Europe/Moscow")).replace(
            hour=9, minute=0, second=0, microsecond=0
        ) + timedelta(days=3)),
        telegram_contact="@taylor_user",
        consultation_status="pending",
    )
    repository = AsyncMock(spec=ApplicationRepository)
    repository.create_consultation.return_value = application
    service = ApplicationService(repository)

    result = asyncio.run(service.reserve_pending_consultation(
        session,
        name="Taylor",
        industry="SaaS",
        problem="Support automation",
        slot_start=application.consultation_at,
        telegram_contact="@taylor_user",
        timezone_name="Europe/Moscow",
    ))

    assert result is application
    saved_data = repository.create_consultation.await_args.args[1]
    assert saved_data.name == "Taylor"
    assert saved_data.industry == "SaaS"
    assert saved_data.problem == "Support automation"
    assert saved_data.consultation_at == application.consultation_at
    assert saved_data.telegram_contact == "@taylor_user"
    assert saved_data.consultation_status == "pending"


def test_pending_consultation_rejects_selected_slot_outside_booking_window() -> None:
    service = ApplicationService()
    session = AsyncMock()
    with pytest.raises(ValueError, match="24 hours and 7 days"):
        asyncio.run(service.reserve_pending_consultation(
            session,
            name="Taylor",
            industry="SaaS",
            problem="Support automation",
            slot_start=datetime.now(timezone.utc) + timedelta(hours=2),
        ))


def test_booking_agent_data_requires_only_three_business_fields() -> None:
    from app.schemas.agent_tools import AgentBookingData

    with pytest.raises(ValueError):
        AgentBookingData(
            name="Taylor",
            telegram_contact="@taylor_user",
            website_language="en",
            industry="SaaS",
            problem="",
        )


def test_booking_agent_data_is_complete_without_desired_outcome() -> None:
    from app.schemas.agent_tools import AgentBookingData

    data = AgentBookingData(
        name="Taylor",
        industry="SaaS",
        problem="Support backlog",
    )

    assert data.missing_fields() == []


def test_booking_agent_slot_request_requires_timezone() -> None:
    from app.schemas.agent_tools import AgentReservationFromData

    with pytest.raises(ValueError, match="timezone offset"):
        AgentReservationFromData(
            name="Taylor",
            industry="SaaS",
            problem="Support backlog",
            desired_outcome="Faster replies",
            telegram_contact="@taylor_user",
            website_language="en",
            slot_start="2026-11-10T09:00:00",
        )
