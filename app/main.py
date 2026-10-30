from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Cookie, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.database import DatabaseUnavailable, database
from app.services.session_service import SessionService, create_redis_client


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
