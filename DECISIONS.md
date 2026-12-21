# Architecture and Design Decisions — Kademy

This log records each major technical choice, the alternatives considered, and why we chose what we did.

---

## Name: Kademy

- **Choice:** Use **Kademy** as the product name across the UI, README, emails, API docs (`drf-spectacular`), and documentation, and lowercase `kademy` for the repository, Python package, Django project module (`kademy/`), Docker container/DB names, and CI config.
- **Keep unchanged:** College and email domain references (`KIIT`, `@kiit.ac.in`).
- **Reason:** Short, distinct product name that works cleanly as a Python identifier while keeping the target campus identity explicit.

---

## Framework Version: Django 5.2 LTS on Python 3.12

- **Choice:** Django 5.2 LTS (`>=5.2,<5.3`) with Django REST Framework and `drf-spectacular`.
- **Alternatives considered:**
  - Django 6.0: Newer, but third-party stubs (`django-stubs`, `djangorestframework-stubs`) and DRF extensions track LTS releases earlier and more reliably.
  - FastAPI + SQLAlchemy: Lighter for pure JSON APIs, but requires assembling admin, auth, migrations, CSRF, session cookies, and server-rendered templates separately.
- **Reason:** Django 5.2 LTS gives a single coherent stack for server-rendered HTMX pages, DRF APIs, ORM migrations, and built-in security middleware.

---

## Settings Split and 12-Factor Configuration

- **Choice:** Split `kademy/settings/` into `base.py`, `dev.py`, `prod.py`, and `test.py`, loaded via `django-environ`.
- **Alternatives considered:**
  - Single `settings.py` with `if DEBUG:` branches: Easy to leave insecure fallbacks active in production.
- **Reason:** `prod.py` fails closed on startup if `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, or SMTP credentials are missing, and enforces `DEBUG=False`, HSTS, secure `HttpOnly` cookies, and `X_FRAME_OPTIONS="DENY"`.

---

## Database: PostgreSQL 16 + pgvector in One Instance

- **Choice:** Use PostgreSQL 16 (`pgvector/pgvector:pg16`) for relational data, embeddings, and (in Phase 3) background job records.
- **Alternatives considered:**
  - Separate managed vector database (Pinecone, Qdrant): Extra network hop, extra service to operate on free tiers, and split transactions between documents and chunks.
  - SQLite for local dev + Postgres in prod: Causes SQL/migration drift and hides `pgvector` behavior until deploy.
- **Reason:** One database means atomic document-to-chunk updates, clean `CASCADE` deletes, and one free-tier database to host.

---

## Authentication Strategy: Session for UI + JWT for API

- **Choice:** Django Session authentication (`HttpOnly`, `SameSite=Lax`, CSRF-protected) for server-rendered pages (`/accounts/...`), and `djangorestframework-simplejwt` with `token_blacklist` (`15 min` access token, `7 day` refresh token, `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`) for `/api/v1/`. Both surfaces call shared domain functions in `apps/accounts/services.py`.
- **Alternatives considered:**
  - JWT stored in `localStorage` for the web UI: Exposes tokens to XSS.
  - Session-only everywhere: Doesn't support stateless bearer-token API clients.
- **Reason:** Each surface uses the idiomatic, lowest-risk credential mechanism while sharing one custom `User` model, `@kiit.ac.in` verification gate, and throttling layer.

---

## Token Expiries, Single-Use Enforcement, and Immediate Revocation

- **Email verification token:** `django.core.signing.TimestampSigner` (`salt="kademy.email-verify"`), **24 hours** (`86400` seconds via `EMAIL_VERIFICATION_MAX_AGE_SECONDS`). Single-use: rejected if `user.is_email_verified` is already `True` or `user.email` changed.
- **Password reset token:** `django.core.signing.TimestampSigner` (`salt="kademy.password-reset"`), **1 hour** (`3600` seconds via `PASSWORD_RESET_MAX_AGE_SECONDS`). Embeds a 16-char SHA-256 prefix of the stored password hash so changing the password makes the token single-use without an extra table.
- **JWT lifetimes & immediate revocation:** `15 minutes` access token, `7 days` refresh token with rotation + blacklisting. Because access tokens are stateless until expiry, `User.token_version` is stamped on issued tokens and checked by `VersionedJWTAuthentication` and `VersionedTokenRefreshSerializer`. Password reset increments `token_version` and blacklists all `OutstandingToken` records for that user.
- **Password reset verifies inbox:** Confirming a password reset from the student's `@kiit.ac.in` inbox also sets `is_email_verified=True`, because clicking the email-delivered signed token proves inbox ownership.
- **Account deletion cleanup:** `delete_user_account()` runs `OutstandingToken.objects.filter(user=user).delete()` inside `transaction.atomic()` before `user.delete()`, because `simplejwt` defaults `OutstandingToken.user` to `on_delete=SET_NULL`.

---

## No Account Enumeration Policy

- **Signup (`POST /api/v1/auth/signup/`):** Always returns `202 Accepted` with the same neutral message. Existing unverified accounts get a fresh verification email without overwriting their pending password; existing verified accounts get a quiet email notice without leaking registration status in the HTTP response.
- **Resend & password reset requests:** Always return `202 Accepted` with neutral messages regardless of whether the address exists.
- **Login:** Unknown email and wrong password return the exact same `401 Unauthorized` (`invalid_credentials`) response. The `403 Forbidden` (`email_not_verified`) message is returned only when the submitted password actually matches an unverified account.

---

## Auth Throttling Limits

- **Choice:** Cache-backed per-IP and per-account-identifier limits (`apps/accounts/throttles.py`) shared by both API endpoints and HTML forms. Cache keys store a 32-char SHA-256 prefix of the IP or normalized email so raw email addresses never appear in cache keys or logs.
- **Limits:**
  - `login`: `5` attempts / `60s` per IP, `5` attempts / `900s` (15 min) per email identifier
  - `signup`: `5` attempts / `3600s` (1 hour) per IP
  - `resend_verification`: `3` attempts / `900s` per IP and `3` attempts / `900s` per email identifier
  - `password_reset`: `3` attempts / `900s` per IP and `3` attempts / `900s` per email identifier
- **Trusted IP note:** `TRUST_X_FORWARDED_FOR` defaults to `False` (`REMOTE_ADDR` only) so callers cannot spoof `X-Forwarded-For` unless behind a trusted reverse proxy.

---

## Transactional Email Provider: Brevo SMTP (Leading Candidate)

- **Choice:** Use Django's `console.EmailBackend` in development and standard `smtp.EmailBackend` configured solely via environment variables in production, with **Brevo** as the leading free-tier candidate.
- **Options compared (verified against current official pricing/help documentation):**
  - **Brevo (Free plan):** **300 emails/day**, no time limit, SMTP relay and transactional email included ("Sent with Brevo" branding on free plan; unused daily sends do not roll over).
  - **SMTP2GO (Free plan):** **1,000 emails/month** and **200 emails/day** (capped at 25/hour until sender domain is verified), no time limit.
  - **Resend (Free plan):** **3,000 emails/month** with a hard cap of **100 emails/day**, SMTP relay included.
- **Important production requirement:** Brevo (and modern inbox providers like Gmail/Yahoo/Microsoft) **cannot authenticate free-webmail domains** (`@gmail.com`, `@yahoo.com`) and will spam-filter or reject emails sent from unauthenticated free-webmail `From` addresses. Production sending requires a verified custom domain with SPF, DKIM, and DMARC DNS records configured.
- **Reason:** Brevo gives the highest free daily cap (300/day), which matters during exam-night signup bursts, and using standard SMTP env vars lets us switch providers without code changes.
