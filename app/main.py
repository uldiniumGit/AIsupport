import logging
import json
import secrets
from urllib.parse import quote
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware
from qdrant_client.http.exceptions import UnexpectedResponse as QdrantError
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import DatabaseUnavailable, database
from app.database import get_db_session
from app.models import Application
from app.repositories.vector_repository import VectorRepository
from app.schemas.application import ApplicationCreate, ApplicationCreated
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.application_service import ApplicationService
from app.services.notification_service import TelegramNotificationService
from app.services.openrouter_service import (
    OpenRouterConfigurationError,
    OpenRouterError,
    OpenRouterService,
)
from app.services.rag_service import RagService
from app.services.rate_limit_service import RateLimitExceeded, RateLimiter, request_identity
from app.services.session_service import (
    SessionLimitExceeded,
    SessionService,
    create_redis_client,
)


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
logger = logging.getLogger(__name__)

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


def create_rag_service() -> RagService:
    openrouter = OpenRouterService(
        settings.openrouter_api_key,
        settings.openrouter_embedding_model,
        timeout_seconds=settings.openrouter_timeout_seconds,
        http_referer=settings.openrouter_http_referer,
        app_title=settings.openrouter_app_title,
        chat_model=settings.openrouter_chat_model,
    )
    qdrant = VectorRepository(
        settings.qdrant_url,
        settings.qdrant_collection,
        settings.qdrant_vector_size,
        settings.qdrant_api_key.get_secret_value() or None,
    )
    return RagService(
        openrouter,
        qdrant,
        system_prompt_path=BASE_DIR / "prompts" / "consultant_system.md",
        vector_size=settings.qdrant_vector_size,
        retrieval_limit=settings.qdrant_retrieval_limit,
        score_threshold=settings.qdrant_retrieval_score_threshold,
        max_context_chars=settings.max_chat_context_chars,
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    await database.connect(settings.database_url)
    try:
        yield
    finally:
        await database.disconnect()
        await redis_client.aclose()


app = FastAPI(
    title=settings.app_title,
    version="0.2.0",
    lifespan=lifespan,
    docs_url=None if settings.app_env == "production" else "/docs",
    redoc_url=None if settings.app_env == "production" else "/redoc",
    openapi_url=None if settings.app_env == "production" else "/openapi.json",
)
if settings.app_env == "production":
    trusted_hosts = [host.strip() for host in settings.trusted_proxy_hosts.split(",") if host.strip()]
    if not trusted_hosts:
        raise RuntimeError("TRUSTED_PROXY_HOSTS must be configured in production")
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=trusted_hosts,
    )


@app.middleware("http")
async def production_security_headers(request: Request, call_next):
    response = await call_next(request)
    apply_security_headers(response, app_env=settings.app_env, scheme=request.url.scheme)
    return response


def apply_security_headers(response: Response, *, app_env: str, scheme: str) -> None:
    if app_env != "production":
        return
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; script-src 'self'; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    )
    if scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def home(request: Request) -> HTMLResponse:
    response = templates.TemplateResponse(
        request,
        "index.html",
        {"csrf_cookie_name": settings.csrf_cookie_name},
    )
    csrf_token = request.cookies.get(settings.csrf_cookie_name)
    if not csrf_token:
        csrf_token = secrets.token_urlsafe(32)
        set_csrf_cookie(response, csrf_token)
    return response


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
    response.raw_headers.append(
        (
            b"set-cookie",
            (
                f"{settings.session_cookie_name}={quote(session_id, safe='')}; "
                f"Path=/; Max-Age={settings.session_ttl_seconds}; "
                f"HttpOnly; SameSite=lax{'; Secure' if secure_cookie else ''}"
            ).encode("latin-1"),
        )
    )


def set_csrf_cookie(response: Response, token: str) -> None:
    secure_cookie = (
        settings.session_cookie_secure
        if settings.session_cookie_secure is not None
        else settings.app_env == "production"
    )
    response.raw_headers.append(
        (
            b"set-cookie",
            (
                f"{settings.csrf_cookie_name}={quote(token, safe='')}; "
                f"Path=/; Max-Age={settings.session_ttl_seconds}; "
                f"SameSite=strict{'; Secure' if secure_cookie else ''}"
            ).encode("latin-1"),
        )
    )


def validate_csrf(request: Request, csrf_token: str | None) -> None:
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    if not cookie_token or not csrf_token or not secrets.compare_digest(cookie_token, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")


@app.get("/api/chat/session", tags=["chat"])
async def create_chat_session(response: Response) -> dict[str, str]:
    session_id = SessionService.new_session_id()
    set_session_cookie(response, session_id)
    set_csrf_cookie(response, secrets.token_urlsafe(32))
    return {"status": "created"}


@app.post("/api/chat", response_model=ChatResponse, tags=["chat"])
async def chat(
    data: ChatRequest,
    request: Request,
    session_id: str | None = Cookie(default=None, alias=settings.session_cookie_name),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> ChatResponse:
    validate_csrf(request, csrf_token)
    if session_id is None or len(session_id) > 128:
        session_id = SessionService.new_session_id()

    identity = request_identity(request.client.host if request.client else None)
    rag_service: RagService | None = None
    try:
        await rate_limiter.check(
            "chat",
            identity,
            limit=settings.chat_rate_limit_per_minute,
            window_seconds=60,
        )
        session_service = get_session_service()
        history = await session_service.get_history(session_id)
        rag_service = create_rag_service()
        answer, sources = await rag_service.answer(
            data.message,
            history,
            max_tokens=settings.chat_max_tokens,
            temperature=settings.chat_temperature,
        )
        await session_service.append_exchange(session_id, history, data.message, answer)
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Слишком много сообщений. Попробуйте позже.") from exc
    except SessionLimitExceeded as exc:
        raise HTTPException(status_code=400, detail="Сообщение превышает допустимый размер.") from exc
    except (RedisError, OpenRouterError, OpenRouterConfigurationError, QdrantError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=503, detail="Чат временно недоступен. Попробуйте позже.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Не удалось обработать вопрос. Попробуйте позже.") from exc
    except Exception as exc:
        logger.exception("Chat request failed unexpectedly")
        raise HTTPException(status_code=503, detail="Чат временно недоступен. Попробуйте позже.") from exc
    finally:
        if rag_service is not None:
            try:
                await rag_service.aclose()
            except Exception:
                logger.warning("Unable to close chat service clients")

    response = JSONResponse(ChatResponse(answer=answer, sources=sources).model_dump())
    if request.cookies.get(settings.session_cookie_name) != session_id:
        set_session_cookie(response, session_id)
    if request.cookies.get(settings.csrf_cookie_name) is None:
        set_csrf_cookie(response, secrets.token_urlsafe(32))
    return response


@app.post("/api/chat/stream", tags=["chat"])
async def stream_chat(
    data: ChatRequest,
    request: Request,
    session_id: str | None = Cookie(default=None, alias=settings.session_cookie_name),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> StreamingResponse:
    validate_csrf(request, csrf_token)
    if session_id is None or len(session_id) > 128:
        session_id = SessionService.new_session_id()
    identity = request_identity(request.client.host if request.client else None)
    try:
        await rate_limiter.check(
            "chat",
            identity,
            limit=settings.chat_rate_limit_per_minute,
            window_seconds=60,
        )
        session_service = get_session_service()
        history = await session_service.get_history(session_id)
        rag_service = create_rag_service()
        messages, sources = await rag_service.prepare_messages_with_sources(data.message, history)
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Слишком много сообщений. Попробуйте позже.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Чат временно недоступен.") from exc
    except (OpenRouterError, OpenRouterConfigurationError, QdrantError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Чат временно недоступен.") from exc

    async def event_stream() -> AsyncIterator[str]:
        collected: list[str] = []
        try:
            yield "event: start\ndata: {}\n\n"
            async for token in rag_service.stream_answer(
                messages,
                max_tokens=settings.chat_max_tokens,
                temperature=settings.chat_temperature,
            ):
                collected.append(token)
                yield f"data: {json.dumps({'text': token}, ensure_ascii=False)}\n\n"
            answer = "".join(collected).strip()
            if answer:
                await session_service.append_exchange(session_id, history, data.message, answer)
            if sources:
                yield f"event: sources\ndata: {json.dumps({'sources': sources}, ensure_ascii=False)}\n\n"
            yield "event: done\ndata: {}\n\n"
        except Exception:
            logger.exception("Streaming chat response failed")
            yield "event: error\ndata: {\"message\":\"Чат временно недоступен. Попробуйте позже.\"}\n\n"
        finally:
            await rag_service.aclose()

    response = StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )
    if request.cookies.get(settings.session_cookie_name) != session_id:
        set_session_cookie(response, session_id)
    if request.cookies.get(settings.csrf_cookie_name) is None:
        set_csrf_cookie(response, secrets.token_urlsafe(32))
    return response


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
        set_session_cookie(output, session_id)
        set_csrf_cookie(output, secrets.token_urlsafe(32))
    return output


@app.post("/api/chat/reset", tags=["chat"])
async def reset_chat_session(
    request: Request,
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> JSONResponse:
    validate_csrf(request, csrf_token)
    session_id = request.cookies.get(settings.session_cookie_name)
    if session_id and len(session_id) <= 128:
        try:
            await redis_client.delete(f"chat:session:{session_id}")
        except RedisError as exc:
            raise HTTPException(status_code=503, detail="Unable to reset chat session") from exc

    response = JSONResponse({"status": "reset"})
    secure_cookie = (
        settings.session_cookie_secure
        if settings.session_cookie_secure is not None
        else settings.app_env == "production"
    )
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
    )
    response.delete_cookie(
        settings.csrf_cookie_name,
        path="/",
        secure=secure_cookie,
        samesite="strict",
    )
    set_csrf_cookie(response, secrets.token_urlsafe(32))
    return response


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
