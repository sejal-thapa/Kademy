# Kademy Data Model

## Phase 0 (`apps.core`)

- Enables the PostgreSQL `pgvector` extension via `apps.core.migrations.0001_enable_pgvector`.

## Phase 1 (`apps.accounts`)

- **`accounts.User`** (`AUTH_USER_MODEL`):
  - `id` (BigAutoField PK)
  - `email` (`EmailField`, unique, normalized lowercase, `USERNAME_FIELD`)
  - `display_name` (`CharField`, max 120)
  - `is_email_verified` (`BooleanField`, default `False`)
  - `is_staff`, `is_active`, `is_superuser`
  - `token_version` (`PositiveIntegerField`, default `1`, incremented on password reset)
  - `created_at` (`DateTimeField`, `auto_now_add=True`)
  - Hard deletion (`user.delete()`) so future owned tables cascade automatically.
- **`token_blacklist.OutstandingToken` / `BlacklistedToken`** (`djangorestframework-simplejwt`):
  - Tracks issued refresh tokens for rotation and logout/reset revocation.
  - Explicitly deleted before `user.delete()` because `simplejwt` defaults `OutstandingToken.user` to `SET_NULL`.

## Planned Tables (Phases 3–7)

- **Phase 3 (`apps.subjects`):** `Subject`, `Document` (`uploaded` -> `processing` -> `ready` / `failed` / `rejected` / `removed`), `DocumentPage`, and Postgres `Job` queue records.
- **Phase 4–6 (`apps.rag`):** `DocumentChunk` (with `pgvector` embedding column), `ChatSession`, `ChatMessage`, `RetrievalLog`, and daily `UsageQuota`.
- **Phase 7 (`apps.moderation`):** `DocumentReport` and moderation audit records.
