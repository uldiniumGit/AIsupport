from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.database import get_db_session
from app.main import app
from app.schemas.application import ApplicationCreate
from pydantic import ValidationError


class FakeSession:
    def __init__(self) -> None:
        self.rollback = AsyncMock()


def test_create_application_persists_and_returns_confirmation() -> None:
    session = FakeSession()

    async def fake_db_session():
        yield session

    async def create(_session, data):
        assert data.name == "Alex"
        assert data.industry == "Retail"
        assert data.problem == "Support bot"
        assert data.telegram_contact is None
        assert data.consultation_status == "pending"
        return type(
            "SavedApplication",
            (),
            {"id": 42, "consultation_at": None, "consultation_status": "pending"},
        )()

    app.dependency_overrides[get_db_session] = fake_db_session
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.application_service.create", new_callable=AsyncMock, side_effect=create),
        patch("app.main.notification_service.notify_application", new_callable=AsyncMock, return_value=True) as notify,
        TestClient(app) as client,
    ):
        response = client.post(
            "/api/applications",
            json={
                "name": "Alex",
                "industry": "Retail",
                "problem": "Support bot",
            },
        )
    app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json() == {"id": 42, "message": "Заявка принята."}
    notify.assert_awaited_once()


def test_create_application_rejects_invalid_input() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/applications",
            json={"name": "  ", "contact": "x", "unexpected": "value"},
        )

    assert response.status_code == 422


def test_application_schema_accepts_optional_telegram_username_or_link() -> None:
    from datetime import datetime, timezone

    for contact in (None, "@my_support", "https://t.me/my_support"):
        application = ApplicationCreate(
            name="Person",
            industry="Retail",
            problem="Customer support automation",
            consultation_at=None,
            telegram_contact=contact,
        )
        assert application.telegram_contact == contact


def test_application_telegram_rejects_other_formats() -> None:
    from datetime import datetime, timezone

    for contact in ("person@example.test", "telegram.me/user", "http://t.me/user"):
        try:
            ApplicationCreate(
                name="Person",
                industry="Retail",
                problem="Customer support automation",
                consultation_at=datetime(2026, 11, 10, 9, tzinfo=timezone.utc),
                telegram_contact=contact,
            )
        except ValidationError as exc:
            assert "https://t.me/username" in str(exc)
        else:
            raise AssertionError(f"Invalid contact was accepted: {contact}")


def test_api_contact_validation_returns_specific_guidance() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/applications",
            json={
                "name": "Test", "industry": "Retail", "problem": "Need help",
                "consultation_at": None, "telegram_contact": "not-a-contact",
            },
        )

    assert response.status_code == 422
    detail = response.json()["detail"]
    telegram_error = next(error for error in detail if error["loc"][-1] == "telegram_contact")
    assert "https://t.me/username" in telegram_error["msg"]


def test_create_application_returns_503_if_rate_limiter_is_unavailable() -> None:
    from redis.exceptions import RedisError

    async def fake_db_session():
        yield FakeSession()

    app.dependency_overrides[get_db_session] = fake_db_session
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock, side_effect=RedisError("offline")),
        patch("app.main.application_service.create", new_callable=AsyncMock) as create,
        TestClient(app) as client,
    ):
        response = client.post(
                "/api/applications",
                json={"name": "Alex", "industry": "Retail", "problem": "Need help"},
        )
    app.dependency_overrides.clear()

    assert response.status_code == 503
    create.assert_not_awaited()


def test_create_application_honeypot_is_not_persisted() -> None:
    async def fake_db_session():
        yield FakeSession()

    app.dependency_overrides[get_db_session] = fake_db_session
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.application_service.create", new_callable=AsyncMock) as create,
        TestClient(app) as client,
    ):
        response = client.post(
            "/api/applications",
            json={
                "name": "Bot", "industry": "Retail", "problem": "Spam",
            "consultation_at": None, "website": "spam",
            },
        )
    app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["id"] == 0
    create.assert_not_awaited()


def test_create_application_returns_429_when_rate_limit_is_exceeded() -> None:
    async def fake_db_session():
        yield FakeSession()

    app.dependency_overrides[get_db_session] = fake_db_session
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock, side_effect=__import__("app.services.rate_limit_service", fromlist=["RateLimitExceeded"]).RateLimitExceeded),
        patch("app.main.application_service.create", new_callable=AsyncMock) as create,
        TestClient(app) as client,
    ):
        response = client.post(
                "/api/applications",
                json={"name": "Alex", "industry": "Retail", "problem": "Need help"},
        )
    app.dependency_overrides.clear()

    assert response.status_code == 429
    create.assert_not_awaited()


def test_create_application_rolls_back_on_database_error() -> None:
    from sqlalchemy.exc import SQLAlchemyError

    session = FakeSession()

    async def fake_db_session():
        yield session

    app.dependency_overrides[get_db_session] = fake_db_session
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch(
            "app.main.application_service.create",
            new_callable=AsyncMock,
            side_effect=SQLAlchemyError("database unavailable"),
        ),
        patch("app.main.notification_service.notify_application", new_callable=AsyncMock) as notify,
        TestClient(app) as client,
    ):
            response = client.post(
                "/api/applications",
                json={"name": "Alex", "industry": "Retail", "problem": "Need help"},
        )
    app.dependency_overrides.clear()

    assert response.status_code == 503
    assert session.rollback.await_count == 1
    notify.assert_not_awaited()


def test_telegram_failure_does_not_undo_saved_application() -> None:
    session = FakeSession()

    async def fake_db_session():
        yield session

    async def create(*_args):
        return type(
            "SavedApplication",
            (),
            {"id": 43, "consultation_at": None, "consultation_status": "pending"},
        )()

    app.dependency_overrides[get_db_session] = fake_db_session
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.application_service.create", new_callable=AsyncMock, side_effect=create) as persist,
        patch("app.main.notification_service.notify_application", new_callable=AsyncMock, return_value=False) as notify,
        TestClient(app) as client,
    ):
            response = client.post(
                "/api/applications",
                json={"name": "Alex", "industry": "Retail", "problem": "Need help"},
        )
    app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["id"] == 43
    persist.assert_awaited_once()
    notify.assert_awaited_once()
    session.rollback.assert_not_awaited()
