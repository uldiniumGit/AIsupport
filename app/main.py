import logging
import mimetypes
import json
import secrets
import asyncio
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote, unquote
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
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import DatabaseUnavailable, database
from app.database import get_db_session
from app.models import Application
from app.schemas.application import ApplicationCreate, ApplicationCreated
from app.schemas.application import TELEGRAM_PATTERN
from app.schemas.agent_tools import (
    AgentAvailability,
    AgentBookingData,
    AgentReservationFromData,
    AgentReservationResponse,
    ConsultationSlotSelection,
    TelegramContactSubmission,
)
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.booking import (
    AvailableConsultationSlots,
    BookingReservationCreate,
    BookingReservationCreated,
    BookingReservationView,
    ChatBookingCreate,
    TelegramUpdate,
)
from app.services.application_service import ApplicationService, ConsultationSlotTaken
from app.services.booking_agent_service import BookingAgentService
from app.services.booking_reservation_service import BookingReservationService
from app.services.notification_service import TelegramNotificationService
from app.services.openrouter_service import (
    OpenRouterConfigurationError,
    OpenRouterError,
    OpenRouterService,
)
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
booking_reservation_service = BookingReservationService(
    redis_client,
    ttl_seconds=settings.booking_reservation_ttl_seconds,
)
notification_service = TelegramNotificationService(
    settings.telegram_client_bot_token,
    settings.telegram_admin_chat_id,
    admin_bot_token=settings.telegram_admin_bot_token,
    timeout_seconds=settings.telegram_http_timeout_seconds,
)


def create_chat_service() -> tuple[OpenRouterService, BookingAgentService]:
    openrouter = OpenRouterService(
        settings.openrouter_api_key,
        timeout_seconds=settings.openrouter_timeout_seconds,
        http_referer=settings.openrouter_http_referer,
        app_title=settings.openrouter_app_title,
        chat_model=settings.openrouter_chat_model,
    )
    return openrouter, BookingAgentService(
        openrouter,
        application_service,
        booking_reservation_service,
        settings,
    )


async def booking_agent_service_slots(session_id: str, session_service) -> list[str]:
    async for database_session in application_service.database_session():
        slots = await application_service.find_agent_availability_for_request(
            database_session,
            booking_reservation_service,
            timezone_name=settings.booking_timezone,
        )
        break
    else:
        slots = []
    await session_service.save_offered_slots(session_id, slots)
    await session_service.mark_slots_shown(session_id)
    return slots


def slot_selection_message(slots: list[str]) -> str:
    if settings.default_language == "ru":
        if slots:
            return "Спасибо, я сохранил информацию о вашей задаче. Выберите подходящее время консультации из списка."
        return "Спасибо, я сохранил информацию о вашей задаче. Сейчас свободных времён для консультации нет."
    if slots:
        return "Thank you, I saved the details of your request. Please choose a suitable consultation time from the list."
    return "Thank you, I saved the details of your request. There are currently no consultation times available."


@asynccontextmanager
async def lifespan(_: FastAPI):
    await database.connect(settings.database_url)
    cleanup_task = asyncio.create_task(consultation_cleanup_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass
        await database.disconnect()
        await redis_client.aclose()


async def consultation_cleanup_loop() -> None:
    while True:
        try:
            async for session in database.session():
                deleted_count = await application_service.cleanup_expired_consultations(
                    session,
                    datetime.now(timezone.utc),
                )
                if deleted_count:
                    logger.info("Expired consultation applications removed: %s", deleted_count)
                break
        except (SQLAlchemyError, DatabaseUnavailable) as exc:
            logger.warning("Consultation cleanup failed: %s", type(exc).__name__)
            await asyncio.sleep(min(settings.consultation_cleanup_interval_seconds, 300))
            continue
        except asyncio.CancelledError:
            raise
        await asyncio.sleep(settings.consultation_cleanup_interval_seconds)


async def run_consultation_cleanup_once(now: datetime | None = None) -> int:
    async for session in database.session():
        return await application_service.cleanup_expired_consultations(
            session,
            now or datetime.now(timezone.utc),
        )
    return 0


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
mimetypes.add_type("image/webp", ".webp")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/solutions", response_class=HTMLResponse, include_in_schema=False)
async def solutions(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "portfolio.html")


@app.get("/about", response_class=HTMLResponse, include_in_schema=False)
async def about(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "about.html")


@app.get("/faq", response_class=HTMLResponse, include_in_schema=False)
async def faq(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "faq.html")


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
    response.headers["Clear-Site-Data"] = '"cache"'
    response.headers["Cache-Control"] = "no-store"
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
        return ApplicationCreated(id=0)

    try:
        application: Application = await application_service.create(session, data)
    except ConsultationSlotTaken as exc:
        raise HTTPException(status_code=409, detail="This consultation time is already booked.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Consultation information is incomplete.") from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail="Не удалось сохранить заявку. Попробуйте позже.") from exc
    await notification_service.notify_application(application)
    return ApplicationCreated(id=application.id)


@app.get("/api/bookings/slots", response_model=AvailableConsultationSlots, tags=["bookings"])
async def get_consultation_slots(
    day: date,
    session: AsyncSession = Depends(get_db_session),
) -> AvailableConsultationSlots:
    tz = ZoneInfo(settings.booking_timezone)
    if not settings.booking_enabled:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    local_start = datetime.combine(day, time(9), tzinfo=tz)
    local_end = datetime.combine(day, time(15), tzinfo=tz)
    now_local = datetime.now(tz)
    earliest_day = now_local.date() + timedelta(days=1)
    if day < earliest_day:
        return AvailableConsultationSlots(slots=[])
    try:
        taken = await application_service.available_slots(
            session,
            local_start.astimezone(timezone.utc),
            local_end.astimezone(timezone.utc),
        )
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc
    taken_utc = {slot.astimezone(timezone.utc) for slot in taken}
    slots = []
    current = local_start
    while current + timedelta(minutes=60) <= local_end:
        slot_utc = current.astimezone(timezone.utc)
        if slot_utc not in taken_utc:
            try:
                if not await booking_reservation_service.is_slot_reserved(current):
                    slots.append(current)
            except RedisError as exc:
                raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc
        current += timedelta(minutes=60)
    return AvailableConsultationSlots(slots=slots)


@app.get("/api/agent/consultations/availability", response_model=AgentAvailability, tags=["booking-agent"])
async def agent_consultation_availability(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> AgentAvailability:
    if not settings.agent_tools_enabled:
        raise HTTPException(status_code=503, detail="Consultation request is not enabled yet")
    tz = ZoneInfo(settings.booking_timezone)
    try:
        await rate_limiter.check(
            "agent-consultation-availability",
            request_identity(request.client.host if request.client else None),
            limit=settings.chat_rate_limit_per_minute,
            window_seconds=60,
        )
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Too many availability requests. Try again later.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc
    try:
        now = datetime.now(tz)
        slots = await application_service.find_agent_availability(
            session,
            now,
            days=7,
            timezone_name=settings.booking_timezone,
        )
        filtered_slots = []
        for slot in slots:
            if slot + timedelta(hours=1) > now and not await booking_reservation_service.is_slot_reserved(slot):
                filtered_slots.append(slot)
        slots = filtered_slots
        return AgentAvailability(timezone=settings.booking_timezone, slots=slots)
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc


@app.post(
    "/api/agent/consultations/data",
    response_model=AgentBookingData,
    tags=["booking-agent"],
)
async def agent_save_booking_data(data: AgentBookingData, request: Request) -> AgentBookingData:
    if not settings.agent_tools_enabled:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    try:
        await rate_limiter.check(
            "agent-booking-data",
            request_identity(request.client.host if request.client else None),
            limit=settings.application_rate_limit_per_hour,
            window_seconds=3600,
        )
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Too many booking attempts. Try again later.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
    try:
        return await application_service.save_agent_booking_data(data)
    except (RedisError, SQLAlchemyError) as exc:
        logger.warning("Agent data tool failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Booking data could not be processed.") from exc


@app.post(
    "/api/agent/consultations/telegram-contact",
    response_model=AgentBookingData,
    tags=["booking-agent"],
)
async def agent_save_telegram_contact(
    data: TelegramContactSubmission,
    request: Request,
    session_id: str | None = Cookie(default=None, alias=settings.session_cookie_name),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> AgentBookingData:
    validate_csrf(request, csrf_token)
    if not settings.agent_tools_enabled:
        raise HTTPException(status_code=503, detail="Consultation flow is not enabled")
    session_service = get_session_service()
    try:
        if not session_id or not await session_service.slot_selection_done(session_id):
            raise HTTPException(status_code=409, detail="Consultation slots have not been shown")
        await rate_limiter.check(
            "agent-telegram-contact-validation",
            request_identity(request.client.host if request.client else None),
            limit=settings.application_rate_limit_per_hour,
            window_seconds=3600,
        )
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Consultation flow is temporarily unavailable") from exc
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Too many contact submissions. Try again later.") from exc
    try:
        return AgentBookingData.model_validate({"telegram_contact": data.telegram_contact})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Enter a valid Telegram @username or https://t.me link.") from exc


@app.post("/api/agent/consultations/slot-selection", tags=["booking-agent"])
async def agent_select_consultation_slot(
    data: ConsultationSlotSelection,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    session_id: str | None = Cookie(default=None, alias=settings.session_cookie_name),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> dict[str, object]:
    validate_csrf(request, csrf_token)
    if not session_id:
        raise HTTPException(status_code=409, detail="The chat session is missing.")
    if not settings.agent_tools_enabled:
        raise HTTPException(status_code=503, detail="Consultation selection is not enabled.")
    session_service = get_session_service()
    try:
        if await session_service.slot_selection_done(session_id):
            selected_slot = await session_service.get_selected_slot(session_id)
            if selected_slot == data.slot_start.isoformat():
                return {"slot_start": selected_slot, "status": "selected", "action": "request_telegram_contact"}
            raise HTTPException(status_code=409, detail="A consultation time has already been selected.")
        if not await session_service.slots_shown(session_id):
            raise HTTPException(status_code=409, detail="Consultation slots have not been offered.")
        await rate_limiter.check(
            "agent-consultation-slot-selection",
            request_identity(request.client.host if request.client else None),
            limit=settings.application_rate_limit_per_hour,
            window_seconds=3600,
        )
        if not await session_service.is_offered_slot(session_id, data.slot_start.isoformat()):
            raise HTTPException(status_code=422, detail="Choose one of the displayed consultation slots.")
        try:
            slot_available = await application_service.ensure_agent_slot_available(session, data.slot_start)
        except SQLAlchemyError as exc:
            await session.rollback()
            raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc
        if not slot_available:
            slots = await application_service.find_agent_availability_for_request(
                session,
                booking_reservation_service,
                timezone_name=settings.booking_timezone,
            )
            await session_service.save_offered_slots(session_id, slots)
            await session_service.mark_slots_shown(session_id)
            raise HTTPException(
                status_code=409,
                detail="This consultation slot is no longer available. Updated times are available.",
                headers={"X-Consultation-Slots": json.dumps(slots)},
            )
        try:
            slot_reserved = await booking_reservation_service.is_slot_reserved(data.slot_start)
        except RedisError as exc:
            raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc
        if slot_reserved:
            slots = await application_service.find_agent_availability_for_request(
                session,
                booking_reservation_service,
                timezone_name=settings.booking_timezone,
            )
            await session_service.save_offered_slots(session_id, slots)
            await session_service.mark_slots_shown(session_id)
            raise HTTPException(
                status_code=409,
                detail="This consultation slot is no longer available. Updated times are available.",
                headers={"X-Consultation-Slots": json.dumps(slots)},
            )
        try:
            await session_service.save_slot_selection(session_id, data.slot_start.isoformat())
        except RedisError as exc:
            raise HTTPException(status_code=503, detail="Could not store the selected slot.") from exc
        return {"slot_start": data.slot_start.isoformat(), "status": "selected", "action": "request_telegram_contact"}
    except HTTPException:
        raise
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Could not store the selected slot.") from exc
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Too many consultation requests. Try again later.") from exc


@app.post(
    "/api/chat/booking",
    tags=["booking-agent"],
)
async def create_chat_booking(
    data: ChatBookingCreate,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> dict[str, str]:
    validate_csrf(request, csrf_token)
    if not settings.booking_enabled and not settings.agent_review_mode:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    if not TELEGRAM_PATTERN.fullmatch(data.telegram_contact):
        raise HTTPException(status_code=422, detail="Enter a valid Telegram contact.")
    booking_stage = "validate_session"
    try:
        session_id = request.cookies.get(settings.session_cookie_name)
        if not session_id:
            raise HTTPException(status_code=409, detail="Consultation slot was not selected.")
        booking_session = get_session_service()
        if not await booking_session.slot_selection_done(session_id):
            raise HTTPException(status_code=409, detail="Consultation slot was not selected.")
        booking_data = await booking_session.get_booking_data(session_id)
        if not booking_data:
            raise HTTPException(status_code=409, detail="Consultation details were not collected.")
        stored_data = AgentBookingData.model_validate(booking_data)
        if stored_data.missing_fields():
            raise HTTPException(status_code=409, detail="Consultation details were not collected.")
        selected_slot = await booking_session.get_selected_slot(session_id)
        if selected_slot != data.slot_start.isoformat():
            raise HTTPException(status_code=409, detail="Selected consultation time does not match.")
        if not await booking_session.is_offered_slot(session_id, selected_slot):
            raise HTTPException(status_code=409, detail="This consultation slot has already been selected or expired.")
        booking_request = BookingReservationCreate(
                name=stored_data.name,
                telegram_contact=data.telegram_contact,
                website_language=stored_data.website_language or settings.default_language,
                slot_start=data.slot_start,
                brief={"industry": stored_data.industry, "product_and_support_problem": stored_data.problem, "desired_outcome": "Not collected"},
            )
        booking_stage = "get_existing_reservation"
        reservation = await booking_reservation_service.get_reservation_for_slot(data.slot_start)
        if reservation is not None:
            if reservation.get("session_id") != session_id:
                raise HTTPException(status_code=409, detail="This consultation time is no longer available.")
            if reservation.get("application_id"):
                application = await session.get(Application, reservation["application_id"])
                if application is None or application.consultation_status != "pending":
                    raise HTTPException(status_code=409, detail="Pending booking is no longer available.")
                confirmation_url = (
                    booking_reservation_service.telegram_deep_link(
                        reservation["confirmation_token"], settings.telegram_bot_username
                    )
                    if settings.telegram_bot_username
                    else ""
                )
                return {"confirmation_url": confirmation_url, "status": application.consultation_status}
        if reservation is None:
            booking_stage = "reserve_slot"
            reservation = await booking_reservation_service.reserve_slot_for_session(booking_request, session_id)
        if reservation is None:
            raise HTTPException(status_code=409, detail="This consultation time is no longer available.")
        try:
            booking_stage = "create_pending_application"
            application = await application_service.create_chat_pending_consultation(
                session,
                ApplicationCreate(
                    name=stored_data.name,
                    industry=stored_data.industry,
                    problem=stored_data.problem,
                    consultation_at=data.slot_start,
                    telegram_contact=data.telegram_contact,
                    consultation_status="pending",
                ),
            )
        except (ConsultationSlotTaken, SQLAlchemyError, ValueError, RedisError):
            try:
                await booking_reservation_service.release(reservation["confirmation_token"])
            except RedisError as release_exc:
                logger.warning(
                    "Chat booking reservation cleanup failed: stage=%s error_type=%s",
                    booking_stage,
                    type(release_exc).__name__,
                )
            await session.rollback()
            raise
        try:
            booking_stage = "attach_pending_application"
            await booking_reservation_service.attach_pending_application(data.slot_start, application.id)
        except (ConsultationSlotTaken, RedisError):
            try:
                await booking_reservation_service.release(reservation["confirmation_token"])
            except RedisError as release_exc:
                logger.warning(
                    "Chat booking reservation cleanup failed: stage=%s error_type=%s",
                    booking_stage,
                    type(release_exc).__name__,
                )
            await session.rollback()
            raise
        reservation["application_id"] = application.id
        reservation["telegram_contact"] = data.telegram_contact
        try:
            booking_stage = "update_reservation"
            await booking_reservation_service.update_reservation(reservation)
        except RedisError:
            try:
                await booking_reservation_service.release(reservation["confirmation_token"])
            except RedisError as release_exc:
                logger.warning(
                    "Chat booking reservation cleanup failed: stage=%s error_type=%s",
                    booking_stage,
                    type(release_exc).__name__,
                )
            await session.rollback()
            raise
        booking_stage = "persist_session_state"
        await booking_session.save_selected_application_id(session_id, application.id)
        await booking_session.save_slot_selection(session_id, data.slot_start.isoformat())
        await booking_session.remove_offered_slot(session_id, data.slot_start.isoformat())
        confirmation_url = (
            booking_reservation_service.telegram_deep_link(
                reservation["confirmation_token"], settings.telegram_bot_username
            )
            if settings.telegram_bot_username
            else ""
        )
        return {"confirmation_url": confirmation_url, "status": application.consultation_status}
    except ConsultationSlotTaken as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="This consultation time is no longer available.") from exc
    except (RedisError, SQLAlchemyError) as exc:
        await session.rollback()
        sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
        logger.warning(
            "Chat booking persistence failed: stage=%s error_type=%s sqlstate=%s",
            booking_stage,
            type(exc).__name__,
            sqlstate or "unavailable",
        )
        raise HTTPException(status_code=503, detail="Could not create the consultation request.") from exc
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="The selected consultation slot is no longer available.") from exc


@app.post(
    "/api/agent/consultations/reservations",
    response_model=AgentReservationResponse,
    status_code=201,
    tags=["booking-agent"],
)
async def agent_reserve_consultation(
    data: AgentReservationFromData,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> AgentReservationResponse:
    if not settings.agent_tools_enabled:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    identity = request_identity(request.client.host if request.client else None)
    try:
        await rate_limiter.check(
            "agent-consultation-reservations",
            identity,
            limit=settings.application_rate_limit_per_hour,
            window_seconds=3600,
        )
        tz = ZoneInfo(settings.booking_timezone)
        now = datetime.now(tz)
        local_slot = data.slot_start.astimezone(tz)
        first_day = now.date() + timedelta(days=1)
        last_day = first_day + timedelta(days=6)
        if not first_day <= local_slot.date() <= last_day:
            raise HTTPException(status_code=422, detail="Choose a slot in the next seven days, starting tomorrow.")
        if data.slot_start <= now:
            raise HTTPException(status_code=422, detail="Consultation time must be in the future.")
        if (
            local_slot.minute
            or local_slot.second
            or local_slot.microsecond
            or local_slot.hour < 9
            or local_slot.hour + 1 > 15
        ):
            raise HTTPException(status_code=422, detail="The selected consultation slot is invalid.")
        if (
            not await application_service.ensure_agent_slot_available(session, data.slot_start)
            or await booking_reservation_service.is_slot_reserved(data.slot_start)
        ):
            raise HTTPException(status_code=409, detail="This slot is no longer available. Request updated availability.")
        await rate_limiter.check(
            "agent-booking-data",
            identity,
            limit=settings.application_rate_limit_per_hour,
            window_seconds=3600,
        )
        reservation = await booking_reservation_service.reserve_agent_request(data)
        if reservation is None:
            raise HTTPException(status_code=409, detail="This slot is no longer available. Request updated availability.")
        return AgentReservationResponse(
            reservation_id=reservation["reservation_id"],
            confirmation_url=booking_reservation_service.telegram_deep_link(
                reservation["confirmation_token"],
                settings.telegram_bot_username,
            ),
            expires_at=reservation["expires_at"],
        )
    except HTTPException:
        raise
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Too many booking attempts. Try again later.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(status_code=503, detail="Calendar is temporarily unavailable.") from exc


@app.post("/api/bookings/reservations", tags=["bookings"], status_code=201)
async def create_booking_reservation(
    data: BookingReservationCreate,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> BookingReservationCreated:
    validate_csrf(request, csrf_token)
    if not settings.booking_enabled:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    identity = request_identity(request.client.host if request.client else None)
    tz = ZoneInfo(settings.booking_timezone)
    try:
        await rate_limiter.check(
            "booking-reservations",
            identity,
            limit=settings.application_rate_limit_per_hour,
            window_seconds=3600,
        )
        if data.slot_start.astimezone(tz).date() < datetime.now(tz).date() + timedelta(days=1):
            raise HTTPException(status_code=422, detail="Consultations can only be booked from tomorrow.")
        local_slot = data.slot_start.astimezone(tz)
        if (
            local_slot.hour < 9
            or local_slot.minute != 0
            or local_slot.second != 0
            or local_slot.microsecond != 0
            or local_slot.hour + 1 > 15
        ):
            raise HTTPException(status_code=422, detail="The selected consultation slot is invalid.")
        busy_slots = await application_service.available_slots(
            session,
            data.slot_start.astimezone(timezone.utc) - timedelta(hours=1),
            data.slot_start.astimezone(timezone.utc) + timedelta(hours=1),
        )
        slot_start_utc = data.slot_start.astimezone(timezone.utc)
        if busy_slots and any(
            slot_start_utc < slot.astimezone(timezone.utc) + timedelta(hours=1)
            and slot_start_utc + timedelta(hours=1) > slot.astimezone(timezone.utc)
            for slot in busy_slots
        ):
            raise HTTPException(status_code=409, detail="This slot is already booked. Choose another time.")
        if await booking_reservation_service.is_slot_reserved(data.slot_start):
            raise HTTPException(status_code=409, detail="This slot was just reserved. Choose another time.")
        reservation = await booking_reservation_service.reserve(data)
    except HTTPException:
        raise
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Too many booking attempts. Try again later.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
    if reservation is None:
        raise HTTPException(status_code=409, detail="This slot was just reserved. Choose another time.")
    return BookingReservationCreated(
        reservation_id=reservation["reservation_id"],
        confirmation_url=booking_reservation_service.telegram_deep_link(
            reservation["confirmation_token"],
            settings.telegram_bot_username,
        ),
        expires_at=reservation["expires_at"],
    )


@app.post("/api/telegram/rado/webhook", tags=["telegram"], include_in_schema=False)
async def rado_telegram_webhook(request: Request) -> dict[str, bool]:
    supplied_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    expected_secret = settings.telegram_webhook_secret.get_secret_value()
    if not expected_secret or not secrets.compare_digest(supplied_secret, expected_secret):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    try:
        update = TelegramUpdate.model_validate(await request.json())
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid Telegram update")
    message = update.message
    if message:
        text_value = message.get("text", "")
        chat_id = (message.get("chat") or {}).get("id")
        command = text_value.split(maxsplit=1)[0].split("@", maxsplit=1)[0] if isinstance(text_value, str) else ""
        if command == "/consultations":
            if chat_id is None or str(chat_id) != settings.telegram_admin_chat_id:
                if chat_id is not None:
                    await notification_service.send_message(chat_id, "Команда доступна только администратору.")
                return {"ok": True}
            if not settings.booking_enabled:
                await notification_service.send_message(chat_id, "Запись на консультацию пока не включена.")
                return {"ok": True}
            try:
                async for session in database.session():
                    consultations = await application_service.upcoming_consultations(
                        session,
                        datetime.now(timezone.utc),
                    )
                    break
            except (SQLAlchemyError, DatabaseUnavailable) as exc:
                logger.warning("Unable to load upcoming consultations: %s", type(exc).__name__)
                await notification_service.send_message(chat_id, "Не удалось загрузить записи. Попробуйте позже.")
                return {"ok": True}
            if not await notification_service.send_consultations_list(consultations):
                logger.warning("Unable to send upcoming consultations to administrator")
            return {"ok": True}
        if isinstance(text_value, str) and text_value.startswith("/start") and chat_id is not None:
            payload = text_value.partition(" ")[2].strip()
            if not payload:
                if str(chat_id) != settings.telegram_admin_chat_id:
                    await notification_service.send_message(chat_id, "Откройте ссылку записи с сайта RADO AI.")
                    return {"ok": True}
                await notification_service.send_admin_help(chat_id)
                return {"ok": True}
            if len(payload) > 64:
                await notification_service.send_message(chat_id, "Ссылка записи недействительна.")
                return {"ok": True}
            reservation = await booking_reservation_service.get_by_confirmation_token(payload)
            if reservation is None:
                await notification_service.send_message(chat_id, "Ссылка записи истекла. Начните запись заново на сайте.")
                return {"ok": True}
            reservation = await booking_reservation_service.attach_telegram_chat(payload, chat_id)
            if reservation is None:
                await notification_service.send_message(chat_id, "Ссылка записи истекла. Начните запись заново на сайте.")
                return {"ok": True}
            expected_username = reservation["telegram_contact"].removeprefix("@").lower()
            if expected_username.startswith("https://t.me/"):
                expected_username = expected_username.removeprefix("https://t.me/").strip("/").lower()
            actual_username = (message.get("from") or {}).get("username", "").lower()
            if actual_username != expected_username:
                await notification_service.send_message(
                    chat_id,
                    "Откройте ссылку тем Telegram-аккаунтом, который указали при записи.",
                )
                return {"ok": True}
            if reservation.get("application_id"):
                slot_message = f"Вы выбрали консультацию {datetime.fromisoformat(reservation['slot_start']).astimezone(ZoneInfo(settings.booking_timezone)).strftime('%Y-%m-%d %H:%M')} UTC+03:00. Подтвердите запись:"
            else:
                slot_message = f"Вы выбрали консультацию {datetime.fromisoformat(reservation['slot_start']).astimezone(ZoneInfo(settings.booking_timezone)).strftime('%Y-%m-%d %H:%M')} UTC+03:00. Подтвердите запись:"
            slot = datetime.fromisoformat(reservation["slot_start"]).astimezone(ZoneInfo(settings.booking_timezone))
            markup = {
                "inline_keyboard": [[
                    {
                    "text": "Подтвердить запись",
                        "callback_data": "confirm:" + payload,
                    }
                ]]
            }
            await notification_service.send_message(
                chat_id,
                slot_message,
                reply_markup=markup,
            )
            return {"ok": True}
        elif isinstance(text_value, str) and text_value.startswith("/start") and chat_id is None:
            raise HTTPException(status_code=400, detail="Telegram update is missing a chat")
        return {"ok": True}

    callback = update.callback_query
    if callback:
        callback_id = callback.get("id")
        callback_data = callback.get("data", "")
        from_user = callback.get("from") or {}
        chat_id = (callback.get("message") or {}).get("chat", {}).get("id")
        token = callback_data.partition(":")[2] if callback_data.startswith("confirm:") else ""
        if not isinstance(token, str) or not token or len(token) > 64:
            if callback_id:
                await notification_service.answer_callback_query(callback_id, "Некорректная ссылка подтверждения.")
            return {"ok": True}
        reservation = None
        if token:
            try:
                reservation = await booking_reservation_service.get_by_confirmation_token(token)
            except RedisError as exc:
                raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
        if not reservation:
            if callback_id:
                await notification_service.answer_callback_query(callback_id, "Ссылка недействительна или просрочена.")
            return {"ok": True}
        if callback.get("message", {}).get("message_id") is None:
            if callback_id:
                await notification_service.answer_callback_query(callback_id, "Некорректное подтверждение.")
            return {"ok": True}
        if not settings.booking_enabled and not settings.agent_review_mode:
            if callback_id:
                await notification_service.answer_callback_query(callback_id, "Запись на консультацию пока недоступна.")
            return {"ok": True}
        expected_username = reservation["telegram_contact"].removeprefix("@").lower()
        actual_username = from_user.get("username", "").lower()
        if expected_username.startswith("https://t.me/"):
            expected_username = expected_username.removeprefix("https://t.me/").strip("/")
        if expected_username != actual_username:
            if callback_id:
                await notification_service.answer_callback_query(
                    callback_id,
                    "Подтвердите запись тем Telegram-аккаунтом, который указали при записи.",
                )
            return {"ok": True}
        if chat_id is None:
            if callback_id:
                await notification_service.answer_callback_query(callback_id, "Не удалось определить чат Telegram.")
            return {"ok": True}
        if callback_id:
            await notification_service.answer_callback_query(callback_id, "Обрабатываем подтверждение…")
        try:
            async for session in database.session():
                reservation_data = await booking_reservation_service.get_by_confirmation_token(token)
                if reservation_data and reservation_data.get("application_id"):
                    result = await booking_reservation_service.confirm_pending_application(
                        token,
                        application_service,
                        session,
                        notification_service,
                    )
                else:
                    result = await booking_reservation_service.finalize_application(
                        token,
                        application_service,
                        session,
                        notification_service,
                        timezone_name=settings.booking_timezone,
                    )
                break
        except ConsultationSlotTaken:
            if callback_id:
                await notification_service.answer_callback_query(
                    callback_id,
                    "Этот слот уже занят. Выберите другое время на сайте.",
                )
            return {"ok": True}
        except (RedisError, SQLAlchemyError) as exc:
            logger.warning("Telegram consultation confirmation failed: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
        if result and result.get("already_confirmed"):
            await notification_service.answer_callback_query(callback_id, "Эта консультация уже подтверждена.")
        elif result and result.get("confirmation_in_progress"):
            await notification_service.answer_callback_query(callback_id, "Подтверждение уже обрабатывается. Подождите немного.")
        elif result and result.get("status") == "confirmed":
            message = "Эта консультация уже подтверждена." if result.get("already_confirmed") else "Консультация подтверждена."
            await notification_service.answer_callback_query(callback_id, message)
        elif result and not result.get("telegram_failed"):
            await notification_service.answer_callback_query(callback_id, "Консультация подтверждена.")
        elif result:
            await notification_service.answer_callback_query(callback_id, "Не удалось отправить подтверждение. Начните запись заново на сайте.", show_alert=True)
    return {"ok": True}


@app.get("/api/bookings/reservations/{confirmation_token}", tags=["bookings"], response_model=BookingReservationView)
async def get_booking_reservation(confirmation_token: str) -> BookingReservationView:
    if not settings.booking_enabled:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    try:
        reservation = await booking_reservation_service.get_by_confirmation_token(confirmation_token)
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
    if reservation is None:
        raise HTTPException(status_code=404, detail="This booking link has expired or is invalid.")
    return BookingReservationView.model_validate(reservation)


@app.post("/api/bookings/reservations/{reservation_id}/retry", tags=["bookings"])
async def retry_booking_reservation(
    reservation_id: str,
    request: Request,
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> dict[str, str]:
    validate_csrf(request, csrf_token)
    if not settings.booking_enabled:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    try:
        reservation = await booking_reservation_service.retry(reservation_id)
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
    if reservation is None:
        raise HTTPException(status_code=404, detail="This reservation has expired. Start again.")
    return {
        "confirmation_url": booking_reservation_service.telegram_deep_link(
            reservation["confirmation_token"],
            settings.telegram_bot_username,
        )
    }


@app.delete("/api/bookings/reservations/{confirmation_token}", tags=["bookings"])
async def release_booking_reservation(
    confirmation_token: str,
    request: Request,
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> dict[str, bool]:
    validate_csrf(request, csrf_token)
    if not settings.booking_enabled:
        raise HTTPException(status_code=503, detail="Consultation booking is not enabled yet")
    try:
        released = await booking_reservation_service.release(confirmation_token)
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Booking is temporarily unavailable.") from exc
    return {"released": released}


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
    if cookie_token and csrf_token:
        cookie_token = cookie_token.strip()
        csrf_token = csrf_token.strip()
        cookie_token = unquote(cookie_token)
        csrf_token = unquote(csrf_token)
    if not cookie_token or not csrf_token or not secrets.compare_digest(cookie_token, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")


def csrf_token_from_request(request: Request, csrf_token: str | None) -> str:
    token = csrf_token or request.cookies.get(settings.csrf_cookie_name)
    if not token:
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return unquote(token.strip())


@app.get("/api/chat/session", tags=["chat"])
async def create_chat_session(response: Response) -> dict[str, str]:
    session_id = SessionService.new_session_id()
    set_session_cookie(response, session_id)
    csrf_token = secrets.token_urlsafe(32)
    set_csrf_cookie(response, csrf_token)
    response.headers["Cache-Control"] = "no-store"
    return {"status": "created", "csrf_token": csrf_token}


@app.get("/api/chat/csrf", tags=["chat"])
async def refresh_chat_csrf(
    request: Request,
    response: Response,
) -> dict[str, str]:
    session_id = SessionService.new_session_id()
    set_session_cookie(response, session_id)
    csrf_token = secrets.token_urlsafe(32)
    set_csrf_cookie(response, csrf_token)
    response.headers["Cache-Control"] = "no-store"
    return {"csrf_token": csrf_token}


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
    openrouter: OpenRouterService | None = None
    session_service = get_session_service()
    try:
        await rate_limiter.check(
            "chat",
            identity,
            limit=settings.chat_rate_limit_per_minute,
            window_seconds=60,
        )
        history = await session_service.get_history(session_id)
        openrouter, booking_agent = create_chat_service()
        answer = await booking_agent.reply(
            data.message,
            history,
            max_tokens=settings.chat_max_tokens,
            temperature=settings.chat_temperature,
            request_id=session_id,
            session_service=session_service,
        )
        await session_service.append_exchange(session_id, history, data.message, answer)
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Слишком много сообщений. Попробуйте позже.") from exc
    except SessionLimitExceeded as exc:
        raise HTTPException(status_code=400, detail="Сообщение превышает допустимый размер.") from exc
    except OpenRouterConfigurationError as exc:
        logger.warning("Chat provider is not configured: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Чат не настроен: добавьте OPENROUTER_API_KEY в локальный .env и перезапустите приложение.",
        ) from exc
    except (RedisError, OpenRouterError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=503, detail="Чат временно недоступен. Попробуйте позже.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Не удалось обработать вопрос. Попробуйте позже.") from exc
    except Exception as exc:
        logger.exception("Chat request failed unexpectedly")
        raise HTTPException(status_code=503, detail="Чат временно недоступен. Попробуйте позже.") from exc
    finally:
        if openrouter is not None:
            try:
                await openrouter.aclose()
            except Exception:
                logger.warning("Unable to close chat service clients")

    response = JSONResponse(ChatResponse(answer=answer).model_dump())
    if request.cookies.get(settings.session_cookie_name) != session_id:
        set_session_cookie(response, session_id)
    if request.cookies.get(settings.csrf_cookie_name) is None:
        token = secrets.token_urlsafe(32)
        set_csrf_cookie(response, token)
        response.headers["X-CSRF-Token"] = token
    return response


@app.post("/api/chat/stream", tags=["chat"])
async def stream_chat(
    request: Request,
    session_id: str | None = Cookie(default=None, alias=settings.session_cookie_name),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> StreamingResponse:
    csrf_token = csrf_token_from_request(request, csrf_token)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "application/json":
        try:
            data = ChatRequest.model_validate(await request.json())
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail="Message is invalid") from exc
    elif content_type == "application/x-www-form-urlencoded":
        from urllib.parse import parse_qs

        form_values = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
        message = form_values.get("message", [None])[0]
        if message is None:
            raise HTTPException(status_code=422, detail="Message is required")
        data = ChatRequest(message=message)
    else:
        raise HTTPException(status_code=415, detail="Unsupported chat content type")
    validate_csrf(request, csrf_token)
    if session_id is None or len(session_id) > 128:
        session_id = SessionService.new_session_id()
    identity = request_identity(request.client.host if request.client else None)
    openrouter: OpenRouterService | None = None
    session_service = get_session_service()
    history: list[dict[str, str]] = []
    completed_slots: list[str] | None = None
    try:
        await rate_limiter.check(
            "chat",
            identity,
            limit=settings.chat_rate_limit_per_minute,
            window_seconds=60,
        )
        history = await session_service.get_history(session_id)
        stage = await session_service.active_booking_stage(session_id)
        openrouter, booking_agent = create_chat_service()
        answer = await booking_agent.reply(
            data.message,
            history,
            max_tokens=settings.chat_max_tokens,
            temperature=settings.chat_temperature,
            request_id=session_id,
            session_service=session_service,
            stage=stage,
        )
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail="Слишком много сообщений. Попробуйте позже.") from exc
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Чат временно недоступен.") from exc
    except OpenRouterConfigurationError as exc:
        logger.warning("Chat provider is not configured: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Чат не настроен: добавьте OPENROUTER_API_KEY в локальный .env и перезапустите приложение.",
        ) from exc
    except (OpenRouterError, ValueError, RedisError, SQLAlchemyError) as exc:
        raise HTTPException(status_code=503, detail="Чат временно недоступен.") from exc
    except Exception as exc:
        logger.exception("Streaming booking chat failed")
        raise HTTPException(status_code=503, detail="Чат временно недоступен.") from exc
    finally:
        if openrouter is not None:
            await openrouter.aclose()

    async def event_stream() -> AsyncIterator[str]:
        try:
            yield "event: start\ndata: {}\n\n"
            booking_session = get_session_service()
            ui_state = await booking_session.get_booking_ui_state(session_id)
            if ui_state["slots_shown"] and ui_state["offered_slots"] and not ui_state["selected_slot"]:
                yield f"event: action\ndata: {json.dumps({'action': 'show_consultation_slots', 'slots': ui_state['offered_slots']}, ensure_ascii=False)}\n\n"
            elif ui_state["selected_slot"] and ui_state["telegram_pending"]:
                yield f"event: action\ndata: {json.dumps({'action': 'request_telegram_contact'}, ensure_ascii=False)}\n\n"
            if ui_state["confirmed"]:
                yield f"event: action\ndata: {json.dumps({'action': 'booking_confirmed'}, ensure_ascii=False)}\n\n"
            if answer:
                await session_service.append_exchange(session_id, history, data.message, answer)
            yield f"data: {json.dumps({'text': answer}, ensure_ascii=False)}\n\n"
            yield "event: done\ndata: {}\n\n"
        except Exception:
            logger.exception("Streaming chat response failed")
            yield "event: error\ndata: {\"message\":\"Чат временно недоступен. Попробуйте позже.\"}\n\n"

    try:
            booking_state_header = json.dumps(
            await session_service.get_booking_ui_state(session_id),
            ensure_ascii=False,
        )
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Chat session is temporarily unavailable.") from exc
    response = StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "X-Chat-Booking-State": booking_state_header,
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
    if session_id is None:
        raise HTTPException(status_code=503, detail="Chat session is unavailable.")
    try:
        session_service = get_session_service()
        history = await session_service.get_history(session_id)
        booking_state = await session_service.get_booking_ui_state(session_id)
    except RedisError as exc:
        raise HTTPException(
            status_code=503,
            detail="Chat session is temporarily unavailable",
        ) from exc
    output = JSONResponse({"history": history, "booking": booking_state})
    if created_session:
        set_session_cookie(output, session_id)
        csrf_token = secrets.token_urlsafe(32)
        set_csrf_cookie(output, csrf_token)
        output.body = json.dumps({"history": history, "booking": booking_state}).encode("utf-8")
        output.headers["content-length"] = str(len(output.body))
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
            await redis_client.delete(f"chat:session:{session_id}", f"booking:agent-data:{session_id}")
        except RedisError as exc:
            raise HTTPException(status_code=503, detail="Unable to reset chat session") from exc
        try:
            session_service = get_session_service()
            await session_service.clear_consultation_flow(session_id)
            await session_service.clear_booking_confirmation(session_id)
            await session_service.clear_consultation_done(session_id)
            await session_service.save_completed_consultation_data(session_id, [])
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
