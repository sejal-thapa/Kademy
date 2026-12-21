"""Health check endpoint verifying database and pgvector readiness."""

import logging

from django.db import DatabaseError, connection
from django.http import HttpRequest, JsonResponse

logger = logging.getLogger(__name__)


def health_check(request: HttpRequest) -> JsonResponse:
    """Return 200 when PostgreSQL is reachable and pgvector is available, else 503."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            pgvector_status = "unknown"
            if connection.vendor == "postgresql":
                cursor.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
                )
                row = cursor.fetchone()
                if row and row[0]:
                    pgvector_status = "enabled"
                else:
                    cursor.execute(
                        "SELECT EXISTS ("
                        "SELECT 1 FROM pg_available_extensions WHERE name = 'vector'"
                        ")"
                    )
                    avail = cursor.fetchone()
                    pgvector_status = "available" if (avail and avail[0]) else "missing"
    except DatabaseError:
        logger.warning("Health check database probe failed")
        return JsonResponse(
            {"status": "error", "database": "unavailable"},
            status=503,
        )

    if pgvector_status == "missing":
        return JsonResponse(
            {"status": "error", "database": "ok", "pgvector": "missing"},
            status=503,
        )

    return JsonResponse(
        {"status": "ok", "database": "ok", "pgvector": pgvector_status},
        status=200,
    )
