from datetime import datetime

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application
from app.schemas.application import ApplicationCreate


class ApplicationRepository:
    async def create_consultation(
        self,
        session: AsyncSession,
        data: ApplicationCreate,
    ) -> Application:
        application = Application(
            name=data.name,
            industry=data.industry,
            problem=data.problem,
            consultation_at=data.consultation_at,
            telegram_contact=data.telegram_contact,
            consultation_status=data.consultation_status,
        )
        session.add(application)
        await session.flush()
        return application

    async def create(self, session: AsyncSession, data: ApplicationCreate) -> Application:
        application = Application(
            name=data.name,
            industry=data.industry,
            problem=data.problem,
            consultation_at=data.consultation_at,
            telegram_contact=data.telegram_contact,
            consultation_status=data.consultation_status,
        )
        session.add(application)
        await session.commit()
        await session.refresh(application)
        return application

    async def taken_consultation_slots(
        self,
        session: AsyncSession,
        starts_at: datetime,
        ends_at: datetime,
    ) -> list[datetime]:
        result = await session.scalars(
            select(Application.consultation_at).where(
                Application.consultation_at.is_not(None),
                Application.consultation_status.in_(("pending", "confirmed")),
                Application.consultation_at < ends_at,
                Application.consultation_at + text("interval '1 hour'") > starts_at,
            )
        )
        return list(result)

    async def create_pending_consultation(
        self,
        session: AsyncSession,
        *,
        name: str,
        industry: str,
        problem: str,
        consultation_at: datetime,
        telegram_contact: str | None = None,
    ) -> Application:
        application = Application(
            name=name,
            industry=industry,
            problem=problem,
            consultation_at=consultation_at,
            telegram_contact=telegram_contact,
            consultation_status="pending",
        )
        session.add(application)
        await session.flush()
        return application

    async def upcoming_consultations(self, session: AsyncSession, now: datetime) -> list[Application]:
        result = await session.scalars(
            select(Application)
            .where(
                Application.consultation_status == "confirmed",
                Application.consultation_at.is_not(None),
                Application.consultation_at > now,
            )
            .order_by(Application.consultation_at)
        )
        return list(result)

    async def delete_expired_consultations(self, session: AsyncSession, now: datetime) -> int:
        async with session.begin():
            lock_result = await session.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtext('rado-ai-consultation-cleanup'))")
            )
            if not lock_result:
                return 0
            result = await session.execute(
                delete(Application).where(
                    Application.consultation_status == "confirmed",
                    Application.consultation_at.is_not(None),
                    Application.consultation_at + text("interval '25 hours'") <= now,
                )
            )
            return result.rowcount or 0
