"""Email normalization, allowed-domain checks, and password validation helpers."""

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


def normalize_email_address(email: str) -> str:
    """Strip surrounding whitespace and lowercase the full email address."""
    return email.strip().lower()


def validate_kiit_email(email: str) -> str:
    """Normalize and verify an email belongs to the configured allowed domain."""
    normalized = normalize_email_address(email)
    validate_email(normalized)

    allowed_domain = settings.ALLOWED_EMAIL_DOMAIN.strip().lower()
    local_part, _, domain = normalized.rpartition("@")
    if not local_part or domain != allowed_domain:
        raise ValidationError(
            f"Use your @{allowed_domain} email address.",
            code="invalid_domain",
        )
    return normalized


def validate_user_password(
    password: str,
    *,
    email: str = "",
    display_name: str = "",
    user: object | None = None,
) -> None:
    """Run Django's configured password validators with user attribute context."""
    if user is None and (email or display_name):
        from apps.accounts.models import User

        user = User(email=normalize_email_address(email), display_name=display_name.strip())
    validate_password(password, user=user)  # type: ignore[arg-type]
