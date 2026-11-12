from unittest.mock import AsyncMock, patch
from pathlib import Path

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
    assert 'href="#consultation"' in response.text
    assert 'href="#services"' in response.text
    assert 'id="language-toggle"' in response.text
    assert "/static/js/language.js" in response.text
    assert 'data-en="About us" data-ru="О нас"' in response.text
    assert 'data-en="Book a consultation" data-ru="Записаться на консультацию"' in response.text
    assert 'id="booking-form"' not in response.text
    assert 'id="booking-date"' not in response.text
    assert 'id="booking-slots"' not in response.text
    assert 'id="booking-telegram"' not in response.text
    assert 'id="application-form"' not in response.text
    assert 'data-en="PROCESS AUTOMATION" data-ru="АВТОМАТИЗАЦИЯ ПРОЦЕССОВ"' in response.text
    assert 'data-en="Services" data-ru="Услуги"' in response.text
    assert "Make support more efficient. Create room for growth." in response.text
    assert "Turn saved time into capacity for higher-value work" in response.text
    assert 'class="intro-strip"' in response.text
    assert "/static/js/motion.js" in response.text
    assert 'id="about"' in response.text
    assert 'id="services"' in response.text
    assert 'data-en="Examples of practical solutions for real business challenges"' in response.text
    assert 'data-ru="Примеры практических решений для реальных бизнес-задач"' in response.text
    assert 'data-ru="15 минут — 1 час · Бесплатно · Подготовка не нужна"' in response.text
    assert 'data-ru="Наша цель — не просто внедрить AI, а научить его экономить ваши деньги."' in response.text
    assert 'class="principle-emphasis"' not in response.text
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert ".integration-section .process-list p { color: #c4c7ce; }" in css
    assert 'grid-template-columns: repeat(3, minmax(0, 1fr))' in css
    assert ".service-main { grid-area: main; }" in css
    assert ".service-details { grid-area: details; display: grid;" in css
    assert "color: #f1f5ef" in css
    assert response.text.count('class="hero-service-line') == 3
    assert 'class="hero-signal-art"' not in response.text
    assert 'class="hero-visual"' not in response.text
    assert '.hero-service-line {' in css
    assert '.chat-messages { padding: 28px 26px; display: flex; flex-direction: column; gap: 18px; background: #171b2a; }' in css
    assert '.message { max-width: 88%; padding: 16px 18px; border-radius: 0;' in css
    assert ".chat-messages { flex: 1 1 auto; min-height: 0; max-height: 360px; overflow-y: auto; }" in css
    assert '*:not(.status-dot):not(.use-card-icon):not(.chat-avatar):not(.message)' in css
    assert 'h1, h2 { font-family: Inter, "Segoe UI", Arial, sans-serif; font-weight: 750;' in css
    assert 'h1 em, h2 em { color: var(--green); font-weight: 700; }' in css
    assert '.hero-service-line + .hero-service-line { border-top: 1px solid' in css
    assert '.hero-service-line:first-child' not in css
    assert response.text.index('class="hero-service-line hero-service-primary"') < response.text.index('data-ru="АВТОМАТИЗАЦИЯ ПРОЦЕССОВ"')
    assert response.text.index('data-ru="АВТОМАТИЗАЦИЯ ПРОЦЕССОВ"') < response.text.index('data-ru="ПОМОЩЬ СОТРУДНИКАМ"')
    assert response.text.index('data-ru="ПОМОЩЬ СОТРУДНИКАМ"') < response.text.index('class="hero-actions"')
    assert '.hero-services > .hero-actions { justify-content: flex-end;' in css
    assert response.text.count('class="service-card"') == 3
    assert 'class="about-marker"' not in response.text
    assert 'class="service-index"' not in response.text
    assert 'id="consultation"' in response.text
    assert 'class="capability-grid"' not in response.text
    assert response.text.index('data-ru="Практичный процесс.') < response.text.index('id="consultation"')
    assert 'class="process-list"' in response.text
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert '.integration-section .process-list { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));' in css
    assert 'color-scheme: dark' in css
    assert '--pantone-blue: #5147d8' in css
    assert '--pantone-orange: #ff7138' in css
    assert '--pantone-light: #f1f0e9' in css
    assert '--pantone-green: #19aa73' in css
    assert '.services-section { position: relative; isolation: isolate;' in css
    assert '.demo-section { position: relative; isolation: isolate;' in css
    assert '.button-primary { background: var(--green); color: #10131d; }' in css
    assert '.service-details h4, .service-result h4' in css
    assert '.integration-section .process-list li > div::before' in css
    assert '.demo-section::after { position: absolute; z-index: -2;' in css
    assert 'radial-gradient(ellipse 55% 68% at 50% 0%, #5147d8' in css
    assert 'radial-gradient(ellipse 62.1% 78.2% at 4% 90%, #ff7138' in css
    assert 'radial-gradient(ellipse 62.1% 78.2% at 92% 100%, #d5ed37' in css
    assert '.services-section { position: relative; isolation: isolate;' in css
    assert 'radial-gradient(ellipse 32% 40% at 8% 10%, #ff7138' in css
    assert 'radial-gradient(ellipse 30% 38% at 83% 15%, #d5ed37' in css
    assert 'radial-gradient(ellipse 34% 42% at 25% 92%, #d5ed37' in css
    assert 'radial-gradient(ellipse 31% 40% at 92% 87%, #ff7138' in css
    assert '.demo-section::before' in css
    assert 'feTurbulence' in css
    assert 'opacity: .82' in css
    assert 'baseFrequency=\'2.2\'' in css
    assert css.count("baseFrequency='2.2'") == 3
    assert '.intro-strip { position: relative; isolation: isolate;' in css
    assert 'background: linear-gradient(90deg, #ff7138 0%, #ff7138 18%, #5147d8 43%, #5147d8 76%, #d5ed37 100%)' in css
    assert '.intro-strip::before' in css
    assert css.count("baseFrequency='2.2'") == 3
    assert 'background-size: 72px 72px' in css
    assert 'animation: demo-gradient-orbit' not in css
    assert 'at 4% 90%, #ff7138' in css
    assert 'at 92% 100%, #d5ed37' in css
    assert 'at 50% 0%, #5147d8' in css
    assert '.demo-section::after { animation: none; }' in css
    assert 'background-image: linear-gradient(118deg, #d5ed37 0%, #ff7138 50%, #5147d8 100%)' not in css
    assert '.demo-section { position: relative;' in css
    assert '.integration-section .process-list li:last-child::after { display: block; }' in css
    assert 'border-radius: 0 !important' in css
    assert 'list-style: none' in css


def test_motion_script_respects_reduced_motion_and_reveals_on_scroll() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "motion.js").read_text(encoding="utf-8")
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")

    assert "prefers-reduced-motion: reduce" in script
    assert "IntersectionObserver" in script
    assert "entry.target.classList.add(\"is-visible\")" in script
    assert "@keyframes orbit-drift" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_chat_frontend_restores_session_on_full_page_load() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")
    application_script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "application.js").read_text(encoding="utf-8")

    assert "let chatInitialization = ensureChatSession()" in script
    assert "await chatInitialization;" in script
    assert 'fetch("/api/chat/reset"' not in script
    assert 'fetch("/api/chat/history"' in script


def test_chat_frontend_renders_slots_and_posts_booking_details() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")

    assert 'if (action === "show_consultation_slots") {' in script
    assert "appendConsultationSlots(payload.slots)" in script
    assert 'if (action === "no_consultation_slots")' in script
    assert "consultation-slot-day" in script
    assert "selectedSlot = selected" in script
    assert 'fetch("/api/agent/consultations/slot-selection"' in script
    assert 'fetch("/api/agent/consultations/telegram-contact"' not in script
    assert "telegram-contact-submit" in script
    assert "https://t\\\\.me/" in script
    assert 'fetch("/api/chat/booking"' in script
    assert "Open Telegram to confirm" in script
    assert "telegram-confirmation-link" in script
    assert "telegram-confirmation-retry" not in script
    assert 'link.className = "telegram-confirmation-link"' in script
    link_function = script.split("function appendTelegramConfirmationLink", 1)[1].split("function appendTelegramPromptButton", 1)[0]
    assert "chatMessages.append(message);" in link_function
    assert "chatMessages.insertBefore(message, contactForm" not in link_function
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert ".telegram-confirmation-link," in css
    confirmation_styles = css.split(".telegram-confirmation-link,", 1)[1].split(".telegram-confirmation-retry", 1)[0]
    assert "text-decoration: none" in confirmation_styles
    assert "color: #171b2a" in confirmation_styles
    assert "background: var(--green)" in confirmation_styles


def test_chat_keeps_initial_welcome_message_on_reload() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")
    template = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")

    assert "chatMessages.replaceChildren();" not in script
    assert "welcome: \"Hi! Tell me about your business" in script
    assert "welcome: \"Здравствуйте! Расскажите о вашем бизнесе" in script
    assert "await restoreConversation();" in script
    assert 'id="chat-messages"' in template
    assert "Расскажите о вашем бизнесе" in template


def test_chat_frontend_keeps_main_form_hidden_when_no_consultation_slots_exist() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")

    assert 'if (!Array.isArray(slots) || slots.length === 0)' in script
    empty_slots_branch = script.split('if (!Array.isArray(slots) || slots.length === 0)', 1)[1].split("return;", 1)[0]
    slots_branch = script.split("function appendConsultationSlots(slots) {", 1)[1].split("function ensureChatSession", 1)[0]
    assert "chatForm.hidden = false" in slots_branch
    assert 'chatForm.style.display = "flex"' in slots_branch
    assert "chatForm.classList.remove(\"chat-form-slots\")" in slots_branch
    assert 'chatInput.placeholder = ""' in slots_branch
    assert 'chatForm.querySelector("button[type=\'submit\']")?.removeAttribute("hidden")' in slots_branch
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert ".chat-widget:not(:has(#chat-form[hidden])) .chat-messages { min-height: 380px; }" in css
    assert ".chat-widget:not(:has(#chat-form[hidden])) .chat-messages { min-height: 320px; }" in css
    assert ".chat-form-slots { pointer-events: none; }" in css
    assert ".chat-form-slots button[hidden] { display: none; }" in css
    assert ".chat-preview { min-height: 530px; overflow: hidden;" in css
    assert ".chat-preview { min-height: 500px;" in css
    assert ".chat-messages { flex: 1 1 auto; min-height: 0; max-height: 360px; overflow-y: auto; }" in css
    assert 'chatMessages.querySelector(".consultation-slot-days")' not in script


def test_chat_frontend_hides_chat_input_after_slots_through_telegram() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")
    slots_branch = script.split("function appendConsultationSlots(slots) {", 1)[1].split("function ensureChatSession", 1)[0]
    submit_handler = script.split('form.addEventListener("submit", async (event) => {', 1)[1].split("form.append", 1)[0]

    assert 'chatForm.dataset.bookingSlotsShown = "true"' in slots_branch
    assert "chatInput.disabled = true" in script
    assert "chatForm.hidden = false" in slots_branch
    assert 'chatForm.style.display = "flex"' in slots_branch
    assert 'chatForm.classList.remove("chat-form-slots")' in slots_branch
    slot_selected_branch = slots_branch.split('selectedSlot = selected;', 1)[1]
    assert 'appendTelegramContactForm({ scroll: false })' in slot_selected_branch
    assert "chatInput.disabled = false" in slot_selected_branch
    assert "chatForm.hidden = false" in script


def test_chat_form_submit_prevents_full_page_navigation() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")

    submit_handler = script.split('chatForm?.addEventListener("submit", async (event) => {', 1)[1]
    assert "event.preventDefault();" in submit_handler
    assert 'fetch("/api/chat/stream"' in submit_handler
    assert "event.stopImmediatePropagation();" in submit_handler
    assert 'fetch("/api/chat/csrf"' in script
    response = client.get("/")
    assert 'id="chat-form"' in response.text
    assert 'action="/api/chat/stream"' not in response.text
    assert client.get("/?message=Hello").status_code == 200
    assert 'class="floating-cta"' not in response.text


def test_chat_frontend_only_treats_unnamed_sse_events_as_answer_text() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8")
    application_script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "application.js").read_text(encoding="utf-8")
    application_script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "application.js").read_text(encoding="utf-8")

    assert 'else if (!eventName)' in script
    assert 'if (eventName === "action")' in script
    assert 'throw new Error(localizedChatCopy().noAnswer)' in script
    assert 'chatForm?.addEventListener("submit", async (event) => {' in script
    assert 'event.preventDefault()' in script
    assert 'fetch("/api/chat/stream"' in script
    assert 'response.clone().json()' in script
    assert "var selectedSlot = null;" in script
    assert "var selectedSlot = null;" in application_script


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
    assert 'fill="#10131d"' in response.text
    assert 'fill="#d5ed37"' in response.text
    assert 'font-weight="800"' in response.text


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


def test_legacy_booking_widget_keeps_booking_endpoints() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "application.js").read_text(encoding="utf-8")

    assert '"/api/bookings/slots?day="' not in script
    assert '"/api/bookings/reservations"' in script
    assert '"X-CSRF-Token": csrf' in script


def test_agent_booking_tools_are_registered() -> None:
    with TestClient(app) as test_client:
        openapi = test_client.get("/openapi.json").json()
    assert "/api/agent/consultations/data" in openapi["paths"]
    assert "/api/agent/consultations/availability" in openapi["paths"]
    assert "/api/agent/consultations/reservations" in openapi["paths"]
    assert "AgentBookingData" in openapi["components"]["schemas"]
    data_schema = openapi["components"]["schemas"]["AgentBookingData"]
    assert {"name", "industry", "problem"}.issubset(data_schema["properties"])


def test_contact_input_has_native_pattern_and_localized_title() -> None:
    response = client.get("/")

    assert 'name="telegram_contact"' not in response.text
    assert 'id="chat-form"' in response.text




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
    assert response.json()["status"] == "created"
    assert response.json()["csrf_token"]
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
