from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


class DatabaseUnavailable(RuntimeError):
    """Raised when the relational database cannot be reached."""


class Database:
    def __init__(self) -> None:
        self._engine = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None

    async def connect(self, database_url: str) -> None:
        self._engine = create_async_engine(
            database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
        )
        self._session_factory = async_sessionmaker(
            self._engine,
            expire_on_commit=False,
        )

    async def disconnect(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
        self._engine = None
        self._session_factory = None

    async def check(self) -> None:
        if self._engine is None:
            raise DatabaseUnavailable("Database engine is not initialized")
        try:
            async with self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            raise DatabaseUnavailable("Database health check failed") from exc

    async def session(self) -> AsyncIterator[AsyncSession]:
        if self._session_factory is None:
            raise DatabaseUnavailable("Database session factory is not initialized")
        async with self._session_factory() as session:
            yield session


database = Database()


async def get_db_session() -> AsyncIterator[AsyncSession]:
    async for session in database.session():
        yield session
