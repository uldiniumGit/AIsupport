# AI Support

RADO AI (Reasoning, Automation & Digital Operations) is a one-page site for custom AI support assistants. The service is not a SaaS platform or a self-service bot builder.

## Требования

- Docker Desktop с Docker Compose plugin, либо Python 3.12+
- Для будущих AI-функций: ключ OpenRouter

## Запуск через Docker Compose

1. Скопируйте `.env.example` в `.env`.
2. Запустите локальный dev-стек командой `docker compose -f compose.yaml -f compose.dev.yaml up --build -d`.
3. Откройте `http://localhost:8000`.
4. Примените миграции: `docker compose exec app alembic upgrade head`.
5. Проверьте состояние приложения на `http://localhost:8000/health`.

PostgreSQL, Redis и Qdrant запускаются локально в Docker и не публикуют host ports. App доступен локально только через dev override на loopback `127.0.0.1:8000`. Для production используйте отдельный overlay `compose.prod.yaml`; он требует TLS и production secrets.

## Локальный запуск Python

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

Для локального запуска приложения вне Compose поменяйте в `.env` адреса `QDRANT_URL` и `REDIS_URL` на `localhost`, а `DATABASE_URL` на адрес локального PostgreSQL. Приложение проверяет PostgreSQL и Redis при `/ready`; health процесса доступен на `/health`. Временная сессия создаётся через `GET /api/chat/session`; идентификатор хранится только в HttpOnly cookie. Обработчик чата подключается отдельным этапом.

## Конфигурация

Настройки загружаются через `pydantic-settings` из переменных окружения и `.env`. Имена переменных приведены в `.env.example`. Для обязательных интеграций задайте credentials только в локальном `.env` или в секретах среды развёртывания.

## Разработка и тесты

```powershell
python -m pytest -q
```

Текущие тесты проверяют конфигурацию, метаданные модели, рендеринг главной страницы, health endpoints, Redis session service, API заявок, Telegram уведомления, базу знаний, OpenRouter embeddings и RAG-чат. Документы для консультирующего бота находятся в `knowledge/demo/`.

## Индексация базы знаний

1. Заполните `OPENROUTER_API_KEY` в локальном `.env`.
2. Убедитесь, что Qdrant запущен: `docker compose up -d qdrant` (или поднимите весь Compose набор).
3. Запустите идемпотентную индексацию из контейнера приложения: `docker compose exec app python -m scripts.index_knowledge`.

Команда читает Markdown из `KNOWLEDGE_DIR`, режет его на чанки с заголовками, получает embeddings через OpenRouter, проверяет размерность относительно `QDRANT_VECTOR_SIZE` и обновляет документы в коллекции Qdrant. Имя коллекции по умолчанию содержит embedding-модель; при смене модели создайте отдельную коллекцию и обновите `QDRANT_COLLECTION`, не смешивая векторы разных моделей. Индексация требует сетевого доступа к OpenRouter и Qdrant.

## Демонстрационный чат

Чат встроен в страницу и использует `POST /api/chat/stream` с SSE. История хранится в Redis за HttpOnly session cookie; POST защищён CSRF token cookie/header. Backend ищет контекст в Qdrant и передаёт его модели OpenRouter как недоверенные данные. Настройки моделей задаются `OPENROUTER_CHAT_MODEL` и `OPENROUTER_EMBEDDING_MODEL`.

Форма отправляет JSON на `POST /api/applications` с полями `name`, `company`, `contact`, `description`; скрытое поле `website` служит honeypot-проверкой и не сохраняет заполненные ботом заявки. После сохранения заявки приложение отправляет уведомление администратору Telegram. Заполните `TELEGRAM_BOT_TOKEN` и `TELEGRAM_ADMIN_CHAT_ID` в локальном `.env`; не добавляйте реальные значения в Git. Ошибка уведомления не отменяет сохранение заявки.

## Production deployment

Production overlay is separate from the local development stack. Do not deploy using `compose.yaml` alone. The production overlay requires a domain, unique secrets, HTTPS certificates and an explicit migration step.

### Prepare configuration

1. Copy `.env.prod.example` to `.env.prod` on the production host. Keep this file out of Git and restrict its permissions to the deployment account. `.gitignore` excludes `.env*` except committed templates.
2. Set `PUBLIC_BASE_URL` and `TRUSTED_PROXY_HOSTS` to the real domain.
3. Generate unique random values for `APP_SECRET_KEY`, `POSTGRES_PASSWORD`, `OPENROUTER_API_KEY` and Telegram credentials. Use a URL-encoded password in `DATABASE_URL`, or inject credentials through your secret manager.
4. Set valid PostgreSQL, Redis and Qdrant persistent volume names. Back up existing volumes before changing them.
5. Place the trusted TLS certificate and private key inside the directory named by `TLS_CERT_DIR`; the files must be `fullchain.pem` and `privkey.pem`. Never commit the private key. Use a trusted certificate for public users; self-signed certificates are only suitable for isolated diagnostics.
6. Configure DNS and firewall so only TCP 80/443 are public. Do not publish PostgreSQL, Redis, Qdrant or the app port.

### Deploy or upgrade

Run these commands from the release directory. `--env-file .env.prod` must be supplied to every Compose command:

```powershell
docker compose --env-file .env.prod -f compose.yaml -f compose.prod.yaml up -d postgres redis qdrant
docker compose --env-file .env.prod -f compose.yaml -f compose.prod.yaml run --rm migrate
docker compose --env-file .env.prod -f compose.yaml -f compose.prod.yaml up -d --build app nginx
```

The migration is intentionally a separate one-shot service. It completes before the new app is started; it is safe to rerun Alembic upgrade for an already-current database. Verify `/health` and `/ready` through the HTTPS domain and inspect container health before switching traffic.

For subsequent application upgrades, repeat the migration command before starting/replacing the app. For the initial deployment, the same ordering applies.

For a new deployment, index the knowledge base once after the app and Qdrant are healthy:

```powershell
docker compose --env-file .env.prod -f compose.yaml -f compose.prod.yaml exec app python -m scripts.index_knowledge
```

Create and test scheduled backups for PostgreSQL, Qdrant storage and any Redis data required by your retention policy. A Docker volume is persistent storage, not a backup. Test restore procedures before accepting production applications.

### Operational limitations

- The included Nginx configuration handles TLS termination but does not issue or renew certificates. Certificate provisioning and renewal must be operated separately.
- This single-host Compose deployment is not highly available. Define monitoring, alerting, log retention, backup retention, restore objectives and an incident procedure before production use.
- Review the complete uncommitted diff and run the test suite in CI before release. Do not deploy a developer working tree.
