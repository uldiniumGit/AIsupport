# RADO AI

RADO AI is a bilingual portfolio website for custom AI assistants and business automation solutions. It combines a project showcase with a FastAPI-powered consultation chat.

## Highlights

- Responsive English and Russian pages: home, portfolio, about, and FAQ.
- Interactive project carousels with keyboard, mouse, and touch-friendly controls.
- FastAPI application rendered with Jinja2 templates and vanilla JavaScript.
- Optional AI chat powered through OpenRouter.
- PostgreSQL for application data and Redis for temporary chat sessions and rate limits.
- Docker Compose development and production configurations.

## Technology

- Python 3.12, FastAPI, Jinja2
- PostgreSQL, SQLAlchemy, Alembic
- Redis
- HTML, CSS, vanilla JavaScript
- Docker Compose

## Run Locally

Requirements: Docker Desktop with the Compose plugin.

```powershell
Copy-Item .env.example .env
docker compose -f compose.yaml -f compose.dev.yaml up --build -d
docker compose exec app alembic upgrade head
```

Open [http://localhost:8000](http://localhost:8000). The application health endpoint is `/health`; `/ready` also checks PostgreSQL and Redis.

To stop the development stack while keeping its database volumes:

```powershell
docker compose -f compose.yaml -f compose.dev.yaml down
```

Configure integration credentials in the local `.env` only. Never commit secrets.

## Tests

With Python 3.12 and project dependencies installed:

```powershell
python -m pytest -q
```

The browser interaction tests in `tests/test_showcase.py` are optional and require Playwright with Chromium installed.

## Production Architecture

The production Compose overlay runs the app, Nginx, PostgreSQL, and Redis. Nginx terminates TLS; PostgreSQL, Redis, and the app port are not published to the host. Production deployment requires a domain, HTTPS certificate files, and environment-specific secrets. The repository does not automate certificate issuance or renewal.

Keep production credentials and private TLS keys outside Git. Back up persistent database data independently of Docker volumes.
