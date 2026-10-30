from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.database import DatabaseUnavailable, database
from app.database import get_db_session
from app.models import Application
from app.schemas.application import ApplicationCreate, ApplicationCreated
from app.services.application_service import ApplicationService
from app.services.notification_service import TelegramNotificationService
from app.services.rate_limit_service import RateLimitExceeded, RateLimiter, request_identity
from app.services.session_service import SessionService, create_redis_client
from sqlalchemy.ext.asyncio import AsyncSession


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")

settings = get_settings()
redis_client = create_redis_client(settings.redis_url)


def get_session_service() -> SessionService:
    return SessionService(
        redis_client,
        ttl_seconds=settings.session_ttl_seconds,
        max_messages=settings.max_chat_history_messages,
        max_message_chars=settings.max_chat_message_chars,
        max_history_chars=settings.max_chat_history_chars,
    )


application_service = ApplicationService()
rate_limiter = RateLimiter(redis_client)
notification_service = TelegramNotificationService(
    settings.telegram_bot_token,
    settings.telegram_admin_chat_id,
    timeout_seconds=settings.telegram_http_timeout_seconds,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await database.connect(settings.database_url)
    try:
        yield
    finally:
        await database.disconnect()
        await redis_client.aclose()


app = FastAPI(title=settings.app_title, version="0.2.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html")


@app.post(
    "/api/applications",
    response_model=ApplicationCreated,
    status_code=201,
    tags=["applications"],
)
async def create_application(
    data: ApplicationCreate,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> ApplicationCreated:
    identity = request_identity(request.client.host if request.client else None)
    try:
        await rate_limiter.check(
            "applications",
            identity,
            limit=settings.application_rate_limit_per_hour,
            window_seconds=3600,
        )
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Слишком много заявок. Попробуйте позже.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Форма временно недоступна.") from exc

    if data.website:
        # Report success to bots without persisting honeypot submissions.
        return ApplicationCreated(id=0)

    try:
        application: Application = await application_service.create(session, data)
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail="Не удалось сохранить заявку. Попробуйте позже.") from exc
    await notification_service.notify_application(application)
    return ApplicationCreated(id=application.id)


def set_session_cookie(response: Response, session_id: str) -> None:
    secure_cookie = (
        settings.session_cookie_secure
        if settings.session_cookie_secure is not None
        else settings.app_env == "production"
    )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_id,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        path="/api/chat",
    )


@app.get("/api/chat/session", tags=["chat"])
async def create_chat_session(response: Response) -> dict[str, str]:
    session_id = SessionService.new_session_id()
    set_session_cookie(response, session_id)
    return {"status": "created"}


@app.get("/api/chat/history", tags=["chat"], response_class=JSONResponse)
async def get_chat_history(
    session_id: str | None = Cookie(default=None, alias=settings.session_cookie_name),
) -> JSONResponse:
    created_session = session_id is None or len(session_id) > 128
    if created_session:
        session_id = SessionService.new_session_id()
    try:
        history = await get_session_service().get_history(session_id)
    except RedisError as exc:
        raise HTTPException(
            status_code=503,
            detail="Chat session is temporarily unavailable",
        ) from exc
    output = JSONResponse({"history": history})
    if created_session:
        secure_cookie = (
            settings.session_cookie_secure
            if settings.session_cookie_secure is not None
            else settings.app_env == "production"
        )
        output.set_cookie(
            key=settings.session_cookie_name,
            value=session_id,
            max_age=settings.session_ttl_seconds,
            httponly=True,
            secure=secure_cookie,
            samesite="lax",
            path="/api/chat",
        )
    return output


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", tags=["health"])
async def ready(response: Response) -> dict[str, str]:
    try:
        await database.check()
        await redis_client.ping()
    except (DatabaseUnavailable, SQLAlchemyError):
        response.status_code = 503
        return {"status": "not_ready"}
    except RedisError:
        response.status_code = 503
        return {"status": "not_ready"}
    return {"status": "ready"}
