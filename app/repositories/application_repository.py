from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application
from app.schemas.application import ApplicationCreate


class ApplicationRepository:
    async def create(self, session: AsyncSession, data: ApplicationCreate) -> Application:
        application = Application(
            name=data.name,
            company=data.company,
            contact=data.contact,
            description=data.description,
        )
        session.add(application)
        await session.commit()
        await session.refresh(application)
        return application
