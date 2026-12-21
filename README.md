# Kademy

Kademy is a source-grounded study assistant for KIIT students. Students choose a subject, upload or select verified notes and past papers (PDF), and ask questions answered strictly from those sources with document and page citations.

## Architecture (Phase 1)

```mermaid
flowchart LR
    Browser["Student Phone / Browser"] --> Django["Django 5.2 + DRF (kademy)"]
    Django --> Pages["/accounts/* (Session + CSRF)"]
    Django --> AuthAPI["/api/v1/auth/* (JWT + Blacklist)"]
    Django --> Health["GET /healthz"]
    Django --> Docs["GET /api/v1/docs/"]
    Django --> DB[("PostgreSQL 16 + pgvector")]
```

## Project Layout

- `kademy/` — Django project settings split (`base.py`, `dev.py`, `prod.py`, `test.py`), URLs, ASGI/WSGI
- `apps/core/` — `/healthz` DB/pgvector probe, request-ID middleware, structured JSON logging, CSP header, API error envelope
- `apps/accounts/` — Custom `@kiit.ac.in` `User`, signed email verification, JWT + session auth, throttling, password reset, account deletion
- `templates/accounts/` — Minimal unstyled auth pages and plain-text email templates
- `docs/` — Data model and API overview documentation
- `DECISIONS.md` — Recorded architecture choices and rejected alternatives

## Running Locally

1. Create a virtual environment and install dependencies:

   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # macOS/Linux: source .venv/bin/activate
   pip install -e ".[dev]"
   ```

2. Copy `.env.example` to `.env` (never commit `.env`):

   ```bash
   cp .env.example .env
   ```

3. Start PostgreSQL + pgvector via Docker:

   ```bash
   docker compose up -d
   ```

4. Apply migrations and run the dev server:

   ```bash
   python manage.py migrate
   python manage.py runserver
   ```

5. Check health and API schema:
   - Health check: `http://localhost:8000/healthz`
   - OpenAPI docs: `http://localhost:8000/api/v1/docs/`

## Trying the Auth Flow Locally

Development uses `django.core.mail.backends.console.EmailBackend`, so verification and password reset emails print directly in the `runserver` terminal instead of sending over SMTP.

1. Open `http://localhost:8000/accounts/signup/` (or `POST /api/v1/auth/signup/`).
2. Sign up with a `@kiit.ac.in` address and a password of at least 10 characters.
3. Look at the terminal running `python manage.py runserver`—you will see the plain-text email containing the `/accounts/verify/?token=...` URL.
4. Open that URL in your browser (or `POST` the `token` query value to `/api/v1/auth/verify-email/`).
5. Log in at `http://localhost:8000/accounts/login/` (session cookie) or `POST /api/v1/auth/login/` (JWT access + refresh tokens).
6. Test password reset (`/accounts/forgot-password/`) or account deletion (`/accounts/delete/`).

If you previously ran Phase 0 migrations before `accounts` was added, reset the local Postgres volume before migrating:

```bash
docker compose down -v
docker compose up -d --wait
python manage.py migrate
```

## Running Quality Checks and Tests

```bash
ruff format --check .
ruff check .
mypy kademy apps tests
pytest
```

## Phase Status

- **Phase 0 (complete):** Repository scaffold, `.gitignore`, split settings, PostgreSQL + pgvector Docker setup, `/healthz`, structured request-ID logging, `drf-spectacular`, `ruff`, `mypy`, `pytest`, pre-commit, and CI workflow.
- **Phase 1 (complete):** Custom `@kiit.ac.in` `User` model, non-enumerating signup, signed single-use email verification, JWT rotation/blacklisting + session pages, per-IP/per-identifier throttling, password reset with full token revocation, and password-confirmed account deletion.
- **Next (Phase 2):** Design system tokens, typography, mobile-first base layout, components, and page shells.
