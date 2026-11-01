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
        assert data.company == "Acme"
        assert data.contact == "alex@example.test"
        assert data.description == "Support bot"
        return type("SavedApplication", (), {"id": 42})()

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
                "company": "Acme",
                "contact": "alex@example.test",
                "description": "Support bot",
            },
        )
    app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json() == {
        "id": 42,
        "message": "Заявка принята. Мы свяжемся с вами по указанному контакту.",
    }
    notify.assert_awaited_once()


def test_create_application_rejects_invalid_input() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/applications",
            json={"name": "  ", "contact": "x", "unexpected": "value"},
        )

    assert response.status_code == 422


def test_application_contact_accepts_email_telegram_username_and_link() -> None:
    for contact in ("person@example.com", "@my_support", "https://t.me/my_support"):
        application = ApplicationCreate(name="Person", contact=contact)
        assert application.contact == contact


def test_application_contact_rejects_other_formats_with_actionable_error() -> None:
    for contact in ("person", "telegram.me/user", "http://t.me/user", "@ab"):
        try:
            ApplicationCreate(name="Person", contact=contact)
        except ValidationError as exc:
            assert "name@example.com" in str(exc)
            assert "@username" in str(exc)
            assert "https://t.me/username" in str(exc)
        else:
            raise AssertionError(f"Invalid contact was accepted: {contact}")


def test_api_contact_validation_returns_specific_guidance() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/applications",
            json={"name": "Test", "contact": "not-a-contact"},
        )

    assert response.status_code == 422
    detail = response.json()["detail"]
    contact_error = next(error for error in detail if error["loc"][-1] == "contact")
    assert "name@example.com" in contact_error["msg"]
    assert "@username" in contact_error["msg"]
    assert "https://t.me/username" in contact_error["msg"]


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
            json={"name": "Alex", "contact": "alex@example.test"},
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
            json={"name": "Bot", "contact": "bot@example.test", "website": "spam"},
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
            json={"name": "Alex", "contact": "alex@example.test"},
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
            json={"name": "Alex", "contact": "alex@example.test"},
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
        return type("SavedApplication", (), {"id": 43})()

    app.dependency_overrides[get_db_session] = fake_db_session
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.application_service.create", new_callable=AsyncMock, side_effect=create) as persist,
        patch("app.main.notification_service.notify_application", new_callable=AsyncMock, return_value=False) as notify,
        TestClient(app) as client,
    ):
        response = client.post(
            "/api/applications",
            json={"name": "Alex", "contact": "alex@example.test"},
        )
    app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["id"] == 43
    persist.assert_awaited_once()
    notify.assert_awaited_once()
    session.rollback.assert_not_awaited()
