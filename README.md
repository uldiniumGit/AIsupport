# AI Support

> Work on consultation booking is governed by `docs/adr/0001-consultation-booking.md`. Before each booking-related task, read the ADR and complete only the currently approved item. Do not start the next item until the owner has answered open questions and confirmed the transition. Production deployment commands are run manually by the owner; the agent does not access the production server.

> Процесс записи на консультацию планируется по `docs/adr/0001-consultation-booking.md`. Перед любой работой по бронированию этот ADR необходимо перечитать. Обсуждать и выполнять следует ровно один пункт за раз; к следующему переходить только после ответов и подтверждения владельца проекта.

RADO AI (Reasoning, Automation & Digital Operations) is a website for custom AI support assistants. The service is not a SaaS platform or a self-service bot builder.

## Страницы сайта

Главная (`/`) содержит слайд-шоу со ссылками на проекты, этапы работы и чат. Карусель переключается только вручную. На главной и в портфолио видимые карточки карусели плавно следуют за мышью по всей странице, в том числе над градиентом. Вне экрана расчёт волн и параллакса останавливается. При включённом ограничении движения в системе параллакс отключён. Колесо мыши, горизонтальное перетаскивание и нажатие на боковую карточку меняют активный слайд. Центральная карточка открывает проект. Общая навигация и ссылки на Telegram и почту находятся в `app/templates/base.html`. Страница «Обо мне» (`/about`) находится в `app/templates/about.html`, страница «Портфолио» (`/solutions`) — в `app/templates/portfolio.html`. На главной карточки «Тихий берег», RIDGE и ROUTE ведут к `/solutions#bereg`, `/solutions#ridge` и `/solutions#route`. NEXUS доступен только в портфолио по адресу `/solutions#nexus`. Все четыре кейса используют макрос `featured` с пятью одновременно видимыми снимками и подписями на двух языках. В портфолио полупрозрачны только два дальних снимка. Ближние боковые снимки осветлены и полностью перекрывают задний ряд. Дальний снимок перемещается в центр за два последовательных шага. Центральный снимок открывается крупно. Колесо, перетаскивание и стрелки клавиатуры синхронно листают снимки и карусель. Клик или Esc закрывает просмотр. На всех страницах карусели используют общий код из `app/static/js/showcase.js`. Со страницы «Обо мне» можно перейти в портфолио и к чату на главной через блок с интерактивными волнами. Портрет на странице «Обо мне» — `app/static/images/roman-portrait-natural.webp` (1122 × 1402). Для каждого снимка интерфейса есть версии `-en.webp` и `-ru.webp`. Это иллюстрации с вымышленными данными. Двуязычный FAQ (`/faq`) содержит 11 вопросов, изначально все ответы скрыты. Шаблон хранится в `app/templates/faq.html` отдельно от базы знаний чата. Условия обработки данных в FAQ относятся к заказным решениям. Чат сайта использует OpenRouter.

## Требования

- Docker Desktop с Docker Compose plugin, либо Python 3.12+
- Для будущих AI-функций: ключ OpenRouter

## Запуск через Docker Compose

1. Скопируйте `.env.example` в `.env`.
2. Запустите локальный dev-стек командой `docker compose -f compose.yaml -f compose.dev.yaml up --build -d`.
3. Откройте `http://localhost:8000`.
4. Примените миграции: `docker compose exec app alembic upgrade head`.
5. Проверьте состояние приложения на `http://localhost:8000/health`.

PostgreSQL и Redis запускаются локально в Docker и не публикуют host ports. App доступен локально только через dev override на loopback `127.0.0.1:8000`. Для production используйте отдельный overlay `compose.prod.yaml`; он требует TLS и production secrets.

## Локальный запуск Python

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

Для локального запуска приложения вне Compose поменяйте в `.env` адрес `REDIS_URL` на `localhost`, а `DATABASE_URL` на адрес локального PostgreSQL. Приложение проверяет PostgreSQL и Redis при `/ready`; health процесса доступен на `/health`. Временная сессия создаётся через `GET /api/chat/session`; идентификатор хранится только в HttpOnly cookie.

## Конфигурация

Настройки загружаются через `pydantic-settings` из переменных окружения и `.env`. Имена переменных приведены в `.env.example`. Для обязательных интеграций задайте credentials только в локальном `.env` или в секретах среды развёртывания.

## Разработка и тесты

```powershell
python -m pytest -q
```

Текущие тесты проверяют конфигурацию, метаданные модели, страницы, health endpoints, Redis sessions, API заявок, Telegram и OpenRouter chat/function calling.

## Демонстрационный чат

Чат использует системный prompt, историю в Redis и OpenRouter function calling. Retrieval и внешняя база знаний не используются. Prompt будет уточнён отдельно перед включением chat-agent.

Запись на консультацию реализуется по `docs/adr/0001-consultation-booking.md`. Календарная доступность и заявки с подтверждённой консультацией хранятся в PostgreSQL. Для booking не требуются Google Calendar, service account или внешние credentials. Telegram deep-link/webhook реализованы локально, но `BOOKING_ENABLED=false` остаётся до завершения UI, очистки и staging проверки.

API календаря `/api/bookings/slots` читает занятые часы из PostgreSQL, а `/api/bookings/reservations` создаёт временный Redis-резерв и возвращает Telegram deep-link. Отдельный webhook `/api/telegram/rado/webhook` обрабатывает подтверждение. Booking API остаётся закрытым настройкой `BOOKING_ENABLED=false` до завершения оставшихся этапов ADR.

Системный prompt задаёт booking-only сценарий. Агент собирает имя, отрасль, проблему для решения AI, ожидаемый результат, Telegram и язык; принимает данные, затем запрашивает слоты, предлагает выбрать один и резервирует только ранее предложенный выбранный слот. Ссылка Telegram не означает подтверждение: запись создаётся после нажатия клиентом inline-кнопки.

Форма отправляет JSON на `POST /api/applications` с полями `name`, `company`, `contact`, `description`; скрытое поле `website` служит honeypot-проверкой и не сохраняет заполненные ботом заявки. После сохранения заявки приложение отправляет уведомление администратору Telegram. Для booking также требуются `TELEGRAM_BOT_USERNAME` и `TELEGRAM_WEBHOOK_SECRET`; webhook path — `/api/telegram/rado/webhook`. Зарегистрируйте webhook через `TelegramNotificationService.register_webhook(PUBLIC_BASE_URL, TELEGRAM_WEBHOOK_SECRET)` из защищённой административной среды. Задайте значения только в `.env`/секретах окружения и никогда не добавляйте реальные credentials в Git.

## Production deployment

Production overlay is separate from the local development stack. Do not deploy using `compose.yaml` alone. The production overlay requires a domain, unique secrets, HTTPS certificates and an explicit migration step.

### Prepare configuration

1. Copy `.env.prod.example` to `.env.prod` on the production host. Keep this file out of Git and restrict its permissions to the deployment account. `.gitignore` excludes `.env*` except committed templates.
2. Set `PUBLIC_BASE_URL` and `TRUSTED_PROXY_HOSTS` to the real domain.
3. Generate unique random values for `APP_SECRET_KEY`, `POSTGRES_PASSWORD`, `OPENROUTER_API_KEY` and Telegram credentials. Use a URL-encoded password in `DATABASE_URL`, or inject credentials through your secret manager.
4. Set valid PostgreSQL and Redis persistent volume names. Back up existing volumes before changing them.
5. Place the trusted TLS certificate and private key inside the directory named by `TLS_CERT_DIR`; the files must be `fullchain.pem` and `privkey.pem`. Never commit the private key. Use a trusted certificate for public users; self-signed certificates are only suitable for isolated diagnostics.
6. Configure DNS and firewall so only TCP 80/443 are public. Do not publish PostgreSQL, Redis or the app port.

### Deploy or upgrade

Run these commands from the release directory. `--env-file .env.prod` must be supplied to every Compose command:

```powershell
docker compose --env-file .env.prod -f compose.yaml -f compose.prod.yaml up -d postgres redis
docker compose --env-file .env.prod -f compose.yaml -f compose.prod.yaml run --rm migrate
docker compose --env-file .env.prod -f compose.yaml -f compose.prod.yaml up -d --build app nginx
```

The migration is intentionally a separate one-shot service. It completes before the new app is started; it is safe to rerun Alembic upgrade for an already-current database. Verify `/health` and `/ready` through the HTTPS domain and inspect container health before switching traffic.

For subsequent application upgrades, repeat the migration command before starting/replacing the app. For the initial deployment, the same ordering applies.

Create and test scheduled backups for PostgreSQL and any Redis data required by your retention policy. A Docker volume is persistent storage, not a backup. Test restore procedures before accepting production applications.

### Operational limitations

- The included Nginx configuration handles TLS termination but does not issue or renew certificates. Certificate provisioning and renewal must be operated separately.
- This single-host Compose deployment is not highly available. Define monitoring, alerting, log retention, backup retention, restore objectives and an incident procedure before production use.
- Review the complete uncommitted diff and run the test suite in CI before release. Do not deploy a developer working tree.
