from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application
from app.repositories.application_repository import ApplicationRepository
from app.schemas.application import ApplicationCreate


class ApplicationService:
    def __init__(self, repository: ApplicationRepository | None = None) -> None:
        self._repository = repository or ApplicationRepository()

    async def create(self, session: AsyncSession, data: ApplicationCreate) -> Application:
        return await self._repository.create(session, data)
