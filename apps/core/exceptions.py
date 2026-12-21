"""Consistent API error response formatting."""

from typing import Any

from rest_framework.response import Response
from rest_framework.views import exception_handler


def _extract_message(detail: Any) -> str:
    if isinstance(detail, dict):
        if "detail" in detail:
            return str(detail["detail"])
        return "Request validation failed."
    if isinstance(detail, list) and detail:
        return str(detail[0])
    return str(detail)


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Wrap DRF errors in a uniform {"error": {"code", "message", "details"}} envelope."""
    response = exception_handler(exc, context)
    if response is None:
        return None

    code = "error"
    if hasattr(exc, "get_codes"):
        raw_codes = exc.get_codes()
        if isinstance(raw_codes, str):
            code = raw_codes
        elif isinstance(raw_codes, dict):
            code = "validation_error"

    response.data = {
        "error": {
            "code": code,
            "message": _extract_message(response.data),
            "details": response.data,
        }
    }
    return response
