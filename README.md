# Kademy

Kademy is a source-grounded study assistant for KIIT students. Students choose a subject, upload or select verified notes and past papers (PDF), and ask questions answered strictly from those sources with document and page citations.

## Architecture (Phase 0 Baseline)

```mermaid
flowchart LR
    Browser["Student Phone / Browser"] --> Django["Django 5.2 + DRF (kademy)"]
    Django --> Health["GET /healthz"]
    Django --> Docs["GET /api/v1/docs/"]
    Django --> DB[("PostgreSQL 16 + pgvector")]
```

## Project Layout

- `kademy/` — Django project settings split (`base.py`, `dev.py`, `prod.py`, `test.py`), URLs, ASGI/WSGI
- `apps/core/` — `/healthz` DB/pgvector probe, request-ID middleware, structured JSON logging, CSP header, API error envelope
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

## Running Quality Checks and Tests

```bash
ruff format --check .
ruff check .
mypy kademy apps
pytest
```

## Phase Status

- **Phase 0 (complete):** Repository scaffold, `.gitignore`, split settings, PostgreSQL + pgvector Docker setup, `/healthz`, structured request-ID logging, `drf-spectacular`, `ruff`, `mypy`, `pytest`, pre-commit, and CI workflow.
- **Next (Phase 1):** Custom `@kiit.ac.in` user model, signed email verification, JWT + session auth, throttling, password reset, and account deletion.
