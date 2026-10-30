# AI Support

Одностраничный сайт услуги индивидуальной разработки AI-ботов технической поддержки. Проект не является SaaS-платформой или конструктором ботов.

## Требования

- Docker Desktop с Docker Compose plugin, либо Python 3.12+
- Для будущих AI-функций: ключ OpenRouter

## Запуск через Docker Compose

1. Скопируйте `.env.example` в `.env`.
2. Запустите сервисы командой `docker compose up --build`.
3. Откройте `http://localhost:8000`.
4. Проверьте состояние приложения на `http://localhost:8000/health`.

PostgreSQL, Redis и Qdrant запускаются локально в Docker. Перед production замените `POSTGRES_PASSWORD` на случайный секрет; `.env` исключён из Git. Применение схемы БД выполняется командой `docker compose exec app alembic upgrade head`.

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

Текущие тесты проверяют конфигурацию, метаданные модели, рендеринг главной страницы, health endpoints, Redis session service, API заявок, Telegram уведомления и структуру базы знаний об услуге AI Support. База находится в `knowledge/demo/`; она предназначена для консультирующего бота, рассказывающего об услуге, ценовых ориентирах и вариантах внедрения. Индексация базы в Qdrant и RAG-чат пока не подключены.

Форма отправляет JSON на `POST /api/applications` с полями `name`, `company`, `contact`, `description`; скрытое поле `website` служит honeypot-проверкой и не сохраняет заполненные ботом заявки. После сохранения заявки приложение отправляет уведомление администратору Telegram. Заполните `TELEGRAM_BOT_TOKEN` и `TELEGRAM_ADMIN_CHAT_ID` в локальном `.env`; не добавляйте реальные значения в Git. Ошибка уведомления не отменяет сохранение заявки.

## Production

`compose.yaml` предназначен для локальной разработки. Перед production-развёртыванием необходимо задать секретные пароли и ключи, закрыть сервисные порты от публичного доступа, настроить HTTPS через Nginx и подключить миграции базы данных. Эти части пока не реализованы.
