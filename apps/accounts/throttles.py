"""Cache-backed per-IP and per-identifier rate limiting for auth endpoints and pages."""

import hashlib

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest

from apps.accounts.validators import normalize_email_address

DEFAULT_AUTH_RATE_LIMITS: dict[str, dict[str, tuple[int, int]]] = {
    "login": {"ip": (5, 60), "identifier": (5, 900)},
    "signup": {"ip": (5, 3600)},
    "resend_verification": {"ip": (3, 900), "identifier": (3, 900)},
    "password_reset": {"ip": (3, 900), "identifier": (3, 900)},
}


class RateLimitExceeded(Exception):
    """Raised when an auth action exceeds its IP or account rate limit."""

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"Too many attempts. Try again in {retry_after_seconds} seconds.")


def _hash_value(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def get_client_ip(request: HttpRequest) -> str:
    """Return the request IP; only trust X-Forwarded-For when explicitly configured."""
    if getattr(settings, "TRUST_X_FORWARDED_FOR", False):
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded_for:
            return str(forwarded_for).split(",")[0].strip()
    return str(request.META.get("REMOTE_ADDR") or "unknown")


def _consume_quota(cache_key: str, limit: int, window_seconds: int) -> None:
    if cache.add(cache_key, 1, timeout=window_seconds):
        return
    try:
        count = cache.incr(cache_key)
    except ValueError:
        cache.add(cache_key, 1, timeout=window_seconds)
        return
    if count > limit:
        raise RateLimitExceeded(window_seconds)


def enforce_auth_rate_limit(
    request: HttpRequest,
    scope: str,
    *,
    identifier: str | None = None,
) -> None:
    """Enforce configured per-IP and optional per-identifier limits for an auth scope."""
    limits = getattr(settings, "AUTH_RATE_LIMITS", DEFAULT_AUTH_RATE_LIMITS).get(scope, {})

    if "ip" in limits:
        ip_limit, ip_window = limits["ip"]
        ip_key = f"rl:{scope}:ip:{_hash_value(get_client_ip(request))}"
        _consume_quota(ip_key, ip_limit, ip_window)

    if identifier and "identifier" in limits:
        id_limit, id_window = limits["identifier"]
        normalized = normalize_email_address(identifier)
        id_key = f"rl:{scope}:id:{_hash_value(normalized)}"
        _consume_quota(id_key, id_limit, id_window)
