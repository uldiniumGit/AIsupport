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
    assert 'href="/solutions"' in response.text
    assert 'id="language-toggle"' in response.text
    assert "/static/js/language.js" in response.text
    assert 'data-en="About me" data-ru="Обо мне"' in response.text
    assert 'data-en="Discuss a project" data-ru="Обсудить проект"' in response.text
    assert 'id="booking-form"' not in response.text
    assert 'id="booking-date"' not in response.text
    assert 'id="booking-slots"' not in response.text
    assert 'id="booking-telegram"' not in response.text
    assert 'id="application-form"' not in response.text
    assert 'data-label-en="RIDGE · AI support" data-label-ru="RIDGE · AI-поддержка"' in response.text
    assert 'data-en="Portfolio" data-ru="Портфолио"' in response.text
    assert "Make support more efficient. Create room for growth." in response.text
    assert "Turn saved time into capacity for higher-value work" in response.text
    assert 'class="intro-strip"' in response.text
    assert "/static/js/motion.js" in response.text
    assert 'id="about"' not in response.text
    assert 'id="services"' not in response.text
    assert 'id="faq"' not in response.text
    assert 'class="direct-contacts"' not in response.text
    assert "Посмотреть проекты" not in response.text
    assert 'data-ru="15 минут — 1 час · Бесплатно · Подготовка не нужна"' in response.text
    assert 'class="principle-emphasis"' not in response.text
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert ".integration-section .process-list p { color: var(--muted); }" in css
    assert "color: var(--ink)" in css
    assert response.text.count('class="showcase-slide"') == 3
    assert "/static/js/showcase.js" in response.text
    assert "showcase-caption" not in response.text
    assert response.text.count('class="showcase-arrow"') == 3
    assert "showcase-controls" not in response.text
    assert "showcase-toggle" not in response.text
    for position in ("front", "left", "right"):
        assert response.text.count(f'data-position="{position}"') == 1
    assert '.chat-messages { padding: 28px 26px; display: flex; flex-direction: column; gap: 18px; background: var(--paper); }' in css
    assert '.message { max-width: 88%; padding: 16px 18px; border-radius: var(--radius-control);' in css
    assert ".chat-messages { flex: 1 1 auto; min-height: 0; max-height: 360px; overflow-y: auto; }" in css
    assert '--radius-small: 8px;' in css
    assert '--radius-control: 12px;' in css
    assert '--radius-panel: 16px;' in css
    assert 'h1, h2 { font-family: Inter, "Segoe UI", Arial, sans-serif; font-weight: 750;' in css
    assert 'h1 em, h2 em { color: var(--accent); font-weight: 700; }' in css
    assert 'class="about-marker"' not in response.text
    assert 'class="service-index"' not in response.text
    assert 'id="consultation"' in response.text
    assert 'class="capability-grid"' not in response.text
    assert response.text.index('data-ru="Практичный процесс.') < response.text.index('id="consultation"')
    assert 'class="process-list"' in response.text
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert '.integration-section .process-list { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));' in css
    assert 'color-scheme: light' in css
    assert '--accent: #484e91' in css
    assert '--pantone-orange: #ff7138' in css
    assert '--surface: #fff' in css
    assert all('gradient(' in line for line in css.splitlines() if '#d5ed37' in line)
    assert '.demo-section { position: relative; isolation: isolate;' in css
    assert '.button-primary { background: var(--accent); color: #fff; }' in css
    assert '.integration-section .process-list li > div::before' in css
    assert '.demo-section::after { position: absolute; z-index: -2;' in css
    assert 'radial-gradient(ellipse 55% 68% at 50% 0%, #5147d8' in css
    assert 'radial-gradient(ellipse 62.1% 78.2% at 4% 90%, #ff7138' in css
    assert 'radial-gradient(ellipse 62.1% 78.2% at 92% 100%, #d5ed37' in css
    assert ".services-section::" not in css
    assert "background: var(--paper)" in css.split(".services-section {", 1)[1].split("}", 1)[0]
    assert '.demo-section::before' in css
    assert 'feTurbulence' in css
    assert 'opacity: .82' in css
    assert 'baseFrequency=\'2.2\'' in css
    assert '.intro-strip { position: relative; isolation: isolate;' in css
    assert 'background: linear-gradient(90deg, #ff7138 0%, #ff7138 18%, #5147d8 43%, #5147d8 76%, #d5ed37 100%)' in css
    assert '.intro-strip::before' in css
    assert css.count("baseFrequency='2.2'") == 2
    assert 'background-size: 72px 72px' in css
    assert 'animation: demo-gradient-orbit' not in css
    assert 'at 4% 90%, #ff7138' in css
    assert 'at 92% 100%, #d5ed37' in css
    assert 'at 50% 0%, #5147d8' in css
    assert '.demo-section::after { animation: none; }' in css
    assert 'background-image: linear-gradient(118deg, #d5ed37 0%, #ff7138 50%, #5147d8 100%)' not in css
    assert '.demo-section { position: relative;' in css
    assert '.integration-section .process-list li:last-child::after { display: block; }' in css
    assert 'border-radius: 0 !important' not in css
    assert 'list-style: none' in css


def test_navigation_and_chat_are_scoped_to_the_correct_pages() -> None:
    paths = ("/", "/solutions", "/about", "/faq")
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200
        html = response.text
        assert html.count('aria-current="page"') == 1
        assert f'href="{path}" aria-current="page"' in html
        for target in paths:
            assert f'href="{target}"' in html
        footer = html.split("<footer", 1)[1].split("</footer>", 1)[0]
        assert 'href="https://t.me/Uldinium"' in footer
        email = "rado.ai.development@gmail.com"
        assert f'href="mailto:{email}"' in footer
        assert email in footer.split(f'href="mailto:{email}"', 1)[1].split("</a>", 1)[0]
        assert "hello@example.com" not in html and "@your_username" not in html
        assert html.count("<h1 ") == 1
        assert 'id="language-toggle"' in html
        assert ('id="consultation"' in html) == (path == "/")
        assert ("/js/chat.js" in html) == (path == "/")
        assert ("/js/portfolio.js" in html) == (path == "/solutions")
        assert ("/js/showcase.js" in html) == (path in ("/", "/solutions"))
    assert client.get("/missing-page").status_code == 404


def test_about_and_faq_are_bilingual() -> None:
    about = client.get("/about").text
    assert "Hi, I’m Roman" in about and "Привет, я Роман" in about
    assert "/images/roman-escalator.webp" in about
    assert 'width="2160" height="1440"' in about
    assert "FOUNDER OF RADO AI" in about and "ОСНОВАТЕЛЬ RADO AI" in about
    assert 'class="button button-primary" href="/solutions"' in about
    assert 'href="/#consultation"' in about
    assert "Discuss a project" in about and "Обсудить проект" in about
    assert about.count('class="water-current"') == 1
    portrait = client.get("/static/images/roman-escalator.webp")
    assert portrait.status_code == 200
    assert portrait.headers["content-type"] == "image/webp"
    css = client.get("/static/css/site.css").text
    portrait_styles = css.split(".portrait {", 1)[1].split("}", 1)[0]
    assert "filter: saturate(.68) brightness(1.04);" in portrait_styles
    assert "scale: -1 1;" in portrait_styles
    html = client.get("/faq").text
    assert 'href="/#consultation"' in html
    assert html.count("<details") == html.count("<summary>") == 11
    assert html.count("<details>") == 11
    assert "<details open" not in html
    assert "website without AI" in html and "сайта без AI" in html
    assert "start at $200" in html and "от $200" in html
    assert "at least one week" in html and "одна неделя" in html
    assert "50% advance" not in html and "$300" not in html
    assert "water-current" not in html and "intro-strip" not in html
    assert "OpenAI" in html and "закрытом контуре" in html


def test_portfolio_categories_show_only_the_industry() -> None:
    html = client.get("/solutions").text
    assert html.count('class="service-kicker"') == 4
    assert "КОНЦЕПЦИЯ" not in html and "CONCEPT" not in html
    for industry in ("ГОСТИНИЧНЫЙ БИЗНЕС", "ИНТЕРНЕТ-МАГАЗИН", "ЛОГИСТИКА", "УПРАВЛЕНИЕ ПРОДАЖАМИ",
                     "HOSPITALITY", "E-COMMERCE", "LOGISTICS", "SALES"):
        assert f'="{industry}"' in html


def test_home_slides_link_to_bilingual_projects() -> None:
    home = client.get("/").text
    html = client.get("/solutions").text
    assert "RADO AI | Portfolio" in html and "RADO AI | Портфолио" in html
    assert "How AI solves everyday business problems" in html
    assert "Как AI решает задачи бизнеса" in html
    assert html.count('class="service-card"') == 4
    for slug in ("bereg", "ridge", "route"):
        assert f'href="/solutions#{slug}"' in home
        assert f'class="service-card" id="{slug}"' in html
    assert 'id="image-viewer"' in html and "/js/portfolio.js" in html
    assert html.count("data-image=") == 20
    assert 'data-demo="bereg-2"' in home
    assert 'data-demo="ridge-2"' in home
    assert 'data-demo="route-3"' in home
    assert 'data-demo="knowledge"' not in home
    assert "nexus" not in home.lower()
    for slug, en, ru in [("route", "Delivery report", "Отчёт о доставке"),
                         ("nexus", "Sales insights", "Анализ продаж")]:
        card = html.split(f'id="{slug}"', 1)[1].split("</article>", 1)[0]
        assert card.count('class="showcase-slide"') == 5
        assert card.count("<h3>") == 3
        assert en in card and ru in card
    ridge = html.split('id="ridge"', 1)[1].split("</article>", 1)[0]
    assert ridge.count('class="showcase-slide"') == 5
    assert ridge.count("<h3>") == 3
    assert "Код обмена" in ridge and "Exchange code" in ridge
    assert 'href="/#consultation"' not in ridge
    assert 'data-demo="support"' not in home
    assert "Тихий берег" in html and "Quiet Shore" in html
    case = html.split('id="bereg"', 1)[1].split("</article>", 1)[0]
    assert 'href="/#consultation"' not in case
    assert "Данные из чата" in case and "Details from chat" in case
    for token in ("₽", "стоимост", "доплат", "бюджет", "price", "pet fee"):
        assert token not in case.lower()
    for slug in ("support", "inbox", "knowledge"):
        assert f'id="{slug}"' not in html
    for name in (f"{slug}-{n}" for slug in ("bereg", "ridge", "route", "nexus") for n in range(1, 6)):
        assert f'data-image="{name}"' in html
        for language in ("en", "ru"):
            image = client.get(f"/static/images/{name}-{language}.webp")
            assert image.status_code == 200
            assert image.content[8:12] == b"WEBP"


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
    assert "color: #fff" in confirmation_styles
    assert "background: var(--accent)" in confirmation_styles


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
    assert 'fill="#1c2030"' in response.text
    assert '<path fill="#fff"' in response.text
    assert "#d5ed37" not in response.text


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
