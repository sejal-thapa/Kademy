# Kademy Data Model

## Phase 0

Phase 0 installs the `pgvector` PostgreSQL extension via `apps.core.migrations.0001_enable_pgvector`.

Domain tables will be added phase by phase:

- **Phase 1 (`apps.accounts`):** Custom `User` (`email`, `display_name`, `is_email_verified`, `token_version`, `created_at`) and `simplejwt` `OutstandingToken` / `BlacklistedToken`.
- **Phase 3 (`apps.subjects`):** `Subject`, `Document` (state machine: `uploaded` -> `processing` -> `ready` / `failed` / `rejected` / `removed`), `DocumentPage`, and Postgres `Job` queue records.
- **Phase 4–6 (`apps.rag`):** `DocumentChunk` (with `pgvector` embedding column), `ChatSession`, `ChatMessage`, `RetrievalLog`, and daily `UsageQuota`.
- **Phase 7 (`apps.moderation`):** `DocumentReport` and moderation audit records.
