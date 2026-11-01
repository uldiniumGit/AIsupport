from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_home_page_renders_service_landing_page() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert '<html lang="en" data-language="en">' in response.text
    assert "RADO AI" in response.text
    assert "AI That Works for Your Business" in response.text
    assert 'rel="icon" type="image/svg+xml"' in response.text
    assert "/static/favicon.svg" in response.text
    assert 'href="#contact"' in response.text
    assert 'href="#demo"' in response.text
    assert 'id="language-toggle"' in response.text
    assert "/static/js/language.js" in response.text
    assert 'data-en="About us" data-ru="О нас"' in response.text
    assert 'data-en="Book a consultation" data-ru="Записаться на консультацию"' in response.text
    assert 'data-en="Your name *" data-ru="Ваше имя *"' in response.text
    assert 'data-en="Integration options" data-ru="Варианты подключения"' in response.text
    assert 'data-en="Deployment options" data-ru="Варианты размещения"' in response.text
    assert 'data-en="BUSINESS AUTOMATION" data-ru="АВТОМАТИЗАЦИЯ ПРОЦЕССОВ"' in response.text
    assert 'data-en="Demo" data-ru="Демонстрация"' in response.text
    assert "Make support more efficient. Create room for growth." in response.text
    assert "Turn saved time into capacity for higher-value work" in response.text
    assert 'class="intro-strip"' in response.text
    assert "/static/js/motion.js" in response.text
    assert 'class="directions-kicker"' in response.text
    assert 'data-en="THREE WAYS TO SUPPORT YOUR BUSINESS" data-ru="ТРИ НАПРАВЛЕНИЯ ПОДДЕРЖКИ БИЗНЕСА"' in response.text
    assert response.text.count('visual-card use-card use-card-') == 3
    assert response.text.count('class="use-case"') == 3
    assert 'data-en="Interfaces" data-ru="Интерфейсы"' in response.text
    assert 'data-en="Deployment options" data-ru="Варианты размещения"' in response.text


def test_motion_script_respects_reduced_motion_and_reveals_on_scroll() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "motion.js").read_text(encoding="utf-8")
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")

    assert "prefers-reduced-motion: reduce" in script
    assert "IntersectionObserver" in script
    assert "entry.target.classList.add(\"is-visible\")" in script
    assert "@keyframes orbit-drift" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_chat_frontend_resets_session_on_full_page_load() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")

    assert 'fetch("/api/chat/reset"' in script
    assert 'fetch("/api/chat/history"' not in script


def test_home_page_removes_old_mockup_and_company_field() -> None:
    response = client.get("/")

    assert "Маяк Лаб" not in response.text
    assert "AI / ДЕМО-КОМПАНИЯ" not in response.text
    assert 'name="company"' not in response.text
    assert "chat-menu" not in response.text


def test_rado_favicon_is_served_as_svg() -> None:
    response = client.get("/static/favicon.svg")

    assert response.status_code == 200
    assert "image/svg+xml" in response.headers["content-type"]
    assert "#162720" in response.text
    assert "#b7dc63" in response.text


def test_consultant_prompt_file_is_available_and_non_empty() -> None:
    from pathlib import Path

    prompt = (Path(__file__).resolve().parents[1] / "app" / "prompts" / "consultant_system.md").read_text(encoding="utf-8")

    assert prompt.strip()
    assert len(prompt) > 100


def test_chat_frontend_formats_limited_markdown_without_html_injection() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")

    assert 'document.createElement("strong")' in script
    assert 'document.createElement("em")' in script
    assert 'document.createElement("code")' in script
    assert 'document.createElement("a")' in script
    assert 'document.createElement("ul")' in script
    assert 'document.createElement("li")' in script
    assert "https?:\\/\\/" in script
    assert "innerHTML" not in script
    assert "appendFormattedText(answerNode, answer)" in script


def test_application_frontend_converts_validation_details_to_readable_guidance() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "application.js").read_text(encoding="utf-8")

    assert "Array.isArray(result.detail)" in script
    assert "result.detail.find((item) => item.loc?.includes(\"contact\"))" in script
    assert "name@example.com" in script
    assert "https://t.me/username" in script
    assert "getRequestError(result)" in script


def test_contact_input_has_native_pattern_and_localized_title() -> None:
    response = client.get("/")

    assert 'name="contact"' in response.text
    assert 'title="Enter an email, Telegram @username, or https://t.me/username link"' in response.text
    assert 'data-title-ru="Укажите email, Telegram-ник с @ или ссылку https://t.me/username"' in response.text




def test_health_endpoint_reports_process_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_endpoint_reports_uninitialized_database() -> None:
    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_create_session_sets_restricted_cookie_without_returning_id() -> None:
    response = client.get("/api/chat/session")

    assert response.status_code == 200
    assert response.json() == {"status": "created"}
    cookie = response.headers["set-cookie"]
    assert "ai_support_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/;" in cookie
    assert "Secure" not in cookie
    assert "ai_support_csrf=" in cookie
    assert "SameSite=strict" in cookie


def test_chat_history_creates_cookie_when_session_is_missing() -> None:
    with (
        patch("app.main.redis_client.get", new_callable=AsyncMock, return_value=None),
        patch("app.main.redis_client.expire", new_callable=AsyncMock),
    ):
        with TestClient(app) as test_client:
            response = test_client.get("/api/chat/history")

    assert response.status_code == 200
    assert response.json() == {"history": []}
    assert "ai_support_session=" in response.headers["set-cookie"]


def test_chat_request_rejects_extra_session_or_history_fields() -> None:
    with TestClient(app) as test_client:
        response = test_client.post(
            "/api/chat",
            json={"message": "Hello", "session_id": "attacker-chosen", "history": []},
        )

    assert response.status_code == 422


def test_chat_page_sets_csrf_cookie() -> None:
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "name=\"csrf-cookie-name\"" in response.text
    cookies = response.headers.get_list("set-cookie")
    assert any(
        "ai_support_csrf=" in cookie and "SameSite=strict" in cookie and "Path=/;" in cookie
        for cookie in cookies
    )


def test_development_security_headers_do_not_leak_or_break_page() -> None:
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200


def test_production_security_headers_are_added_when_enabled(monkeypatch) -> None:
    import app.main as main_module
    from starlette.responses import Response

    response = Response()
    main_module.apply_security_headers(response, app_env="production", scheme="https")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"]
    assert response.headers["strict-transport-security"].startswith("max-age=")


def test_chat_request_rejects_empty_or_oversized_messages() -> None:
    with TestClient(app) as test_client:
        empty = test_client.post("/api/chat", json={"message": "  "})
        oversized = test_client.post("/api/chat", json={"message": "x" * 2001})

    assert empty.status_code == 422
    assert oversized.status_code == 422
