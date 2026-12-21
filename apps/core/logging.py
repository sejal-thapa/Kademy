"""Structured logging and request-ID context utilities."""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime

_request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def get_request_id() -> str:
    """Return the active request ID for the current execution context."""
    return _request_id_var.get()


def set_request_id(request_id: str) -> object:
    """Bind a request ID to the current context and return the reset token."""
    return _request_id_var.set(request_id)


def reset_request_id(token: object) -> None:
    """Restore the previous request ID context using the token from set_request_id."""
    _request_id_var.reset(token)  # type: ignore[arg-type]


class RequestIDFilter(logging.Filter):
    """Attach the active request_id to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


class JsonLogFormatter(logging.Formatter):
    """Emit single-line JSON logs without capturing request bodies or secrets."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True)
