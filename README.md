# RADO AI

[Live website](https://rado.aiworkers.team/)

![RADO AI homepage](docs/images/homepage.png)

RADO AI is a bilingual web application for showcasing AI automation solutions, qualifying customer leads and scheduling consultations through an AI-powered assistant.

The backend is built with asynchronous Python, FastAPI, PostgreSQL and Redis, with OpenRouter integration for LLM-powered conversations and Telegram for booking confirmation.

## Highlights

- Bilingual English and Russian experience with home, portfolio, about, and FAQ pages.
- Responsive project showcases with interactive carousels and image galleries.
- AI-assisted consultation flow with structured data collection.
- Production-oriented Docker Compose setup with Nginx, PostgreSQL, and Redis.

## Backend Engineering

- Asynchronous REST API built with FastAPI.
- LLM function calling for structured consultation workflows.
- Atomic slot reservations using Redis Lua scripts and TTL.
- PostgreSQL constraints and transaction-level locking to prevent duplicate bookings.
- Telegram Bot API integration with webhook verification and confirmation flows.
- Redis-backed session management, CSRF protection, and rate limiting.
- Database schema migrations managed with Alembic.
- Health and readiness endpoints for deployment monitoring.

Consultation booking is controlled by feature flags and is disabled by default (`BOOKING_ENABLED=false`).

## Technology

- Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic
- PostgreSQL and Redis
- OpenRouter and Telegram Bot API
- Jinja2, HTML, CSS, vanilla JavaScript
- Docker Compose and Nginx

## Run Locally

Requirements: Docker Desktop with the Compose plugin.

```powershell
Copy-Item .env.example .env
docker compose -f compose.yaml -f compose.dev.yaml up --build -d
docker compose exec app alembic upgrade head
```

Open [http://localhost:8000](http://localhost:8000). `/health` reports process health; `/ready` also checks PostgreSQL and Redis.

Stop the development stack without removing its data volumes:

```powershell
docker compose -f compose.yaml -f compose.dev.yaml down
```

Set integration credentials in the local `.env` only. Never commit secrets.

## Tests

With Python 3.12 and project dependencies installed:

```powershell
python -m pytest -q
```

Browser interaction tests in `tests/test_showcase.py` are optional and require Playwright with Chromium installed.

## Production Architecture

The production Compose overlay runs the app, Nginx, PostgreSQL, and Redis. Nginx terminates TLS; PostgreSQL, Redis, and the app port are not published to the host. Production deployment requires a domain, HTTPS certificates, and environment-specific secrets. Certificate issuance and renewal are managed separately.

Keep production credentials and private TLS keys outside Git. Back up persistent database data independently of Docker volumes.
