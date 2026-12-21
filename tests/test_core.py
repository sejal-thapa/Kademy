"""Phase 0 tests for health check, request-ID middleware, logging, and API schema."""

import json
import logging
from unittest.mock import MagicMock, patch

import pytest
from django.db import DatabaseError
from django.test import Client

from apps.core.exceptions import api_exception_handler
from apps.core.logging import JsonLogFormatter, RequestIDFilter, reset_request_id, set_request_id


def test_healthz_returns_200_when_database_and_pgvector_ready(client: Client) -> None:
    """Health endpoint returns 200 and pgvector status when DB probe succeeds."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = [(True,)]
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_cursor
    mock_cm.__exit__.return_value = False

    with (
        patch("apps.core.views.connection.cursor", return_value=mock_cm),
        patch("apps.core.views.connection.vendor", "postgresql"),
    ):
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "pgvector": "enabled"}
    assert "X-Request-ID" in response.headers
    assert "Content-Security-Policy" in response.headers


def test_healthz_returns_503_when_database_unavailable(client: Client) -> None:
    """Health endpoint returns 503 without leaking connection details on DB failure."""
    with patch(
        "apps.core.views.connection.cursor",
        side_effect=DatabaseError("connection refused"),
    ):
        response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


def test_healthz_returns_503_when_pgvector_missing(client: Client) -> None:
    """Health endpoint returns 503 if PostgreSQL lacks the pgvector extension."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = [(False,), (False,)]
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_cursor
    mock_cm.__exit__.return_value = False

    with (
        patch("apps.core.views.connection.cursor", return_value=mock_cm),
        patch("apps.core.views.connection.vendor", "postgresql"),
    ):
        response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "ok", "pgvector": "missing"}


def test_request_id_echoed_or_generated(client: Client) -> None:
    """Safe inbound X-Request-ID is echoed; unsafe values are replaced."""
    with patch("apps.core.views.connection.cursor") as mock_cursor_fn:
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = (True,)
        mock_cursor_fn.return_value.__enter__.return_value = mock_cursor

        ok_resp = client.get("/healthz", headers={"X-Request-ID": "req-123_abc"})
        bad_resp = client.get("/healthz", headers={"X-Request-ID": "bad\nheader value"})

    assert ok_resp.headers["X-Request-ID"] == "req-123_abc"
    assert bad_resp.headers["X-Request-ID"] != "bad\nheader value"
    assert len(bad_resp.headers["X-Request-ID"]) == 32


def test_json_log_formatter_includes_request_id() -> None:
    """Structured formatter emits valid JSON containing the active request_id."""
    token = set_request_id("trace-42")
    try:
        record = logging.LogRecord(
            name="apps.core",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="probe ok",
            args=(),
            exc_info=None,
        )
        assert RequestIDFilter().filter(record) is True
        parsed = json.loads(JsonLogFormatter().format(record))
    finally:
        reset_request_id(token)

    assert parsed["level"] == "INFO"
    assert parsed["request_id"] == "trace-42"
    assert parsed["message"] == "probe ok"


def test_openapi_schema_endpoint_returns_kademy_title(client: Client) -> None:
    """OpenAPI schema renders without DB access and uses the Kademy API title."""
    response = client.get("/api/v1/schema/?format=json")
    assert response.status_code == 200
    payload = response.json()
    assert payload["info"]["title"] == "Kademy API"


def test_api_exception_handler_formats_drf_validation_errors() -> None:
    """DRF validation errors are normalized into the standard error envelope."""
    from rest_framework.exceptions import NotFound, ValidationError

    exc = ValidationError({"email": ["Enter a valid address."]})
    response = api_exception_handler(exc, {})
    assert response is not None
    assert response.status_code == 400
    assert response.data == {
        "error": {
            "code": "validation_error",
            "message": "Request validation failed.",
            "details": {"email": ["Enter a valid address."]},
        }
    }

    not_found = NotFound("Document missing.")
    nf_response = api_exception_handler(not_found, {})
    assert nf_response is not None
    assert nf_response.status_code == 404
    assert nf_response.data["error"]["code"] == "not_found"
    assert nf_response.data["error"]["message"] == "Document missing."

    list_exc = ValidationError(["First item"])
    list_response = api_exception_handler(list_exc, {})
    assert list_response is not None
    assert list_response.data["error"]["message"] == "First item"

    assert api_exception_handler(RuntimeError("boom"), {}) is None


def test_prod_settings_require_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production settings module fails closed if DJANGO_SECRET_KEY is missing."""
    import importlib

    import environ

    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    with pytest.raises(environ.ImproperlyConfigured):
        import kademy.settings.prod as prod_settings

        importlib.reload(prod_settings)


@pytest.mark.django_db
def test_healthz_against_live_postgres(client: Client) -> None:
    """Integration check against the real configured database."""
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"
