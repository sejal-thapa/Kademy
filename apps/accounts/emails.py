"""Plain-text transactional email helpers for Kademy auth flows."""

import logging
from urllib.parse import urlencode

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string

from apps.accounts.models import User
from apps.accounts.tokens import make_email_verification_token, make_password_reset_token

logger = logging.getLogger(__name__)


def _build_site_url(path: str, query_params: dict[str, str] | None = None) -> str:
    base = settings.SITE_URL.rstrip("/")
    url = f"{base}{path}"
    if query_params:
        return f"{url}?{urlencode(query_params)}"
    return url


def send_verification_email(user: User) -> None:
    """Send a plain-text verification link to an unverified user."""
    token = make_email_verification_token(user)
    verify_url = _build_site_url("/accounts/verify/", {"token": token})
    expiry_hours = max(1, settings.EMAIL_VERIFICATION_MAX_AGE_SECONDS // 3600)
    body = render_to_string(
        "accounts/emails/verify_email.txt",
        {
            "display_name": user.display_name,
            "verify_url": verify_url,
            "expiry_hours": expiry_hours,
        },
    )
    send_mail(
        subject="Verify your Kademy email address",
        message=body,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        recipient_list=[user.email],
        fail_silently=False,
    )
    logger.info("Verification email dispatched user_id=%s", user.pk)


def send_duplicate_signup_notice(user: User) -> None:
    """Notify an already-verified user of a duplicate signup attempt without leaking state."""
    login_url = _build_site_url("/accounts/login/")
    reset_url = _build_site_url("/accounts/forgot-password/")
    body = render_to_string(
        "accounts/emails/duplicate_signup_notice.txt",
        {
            "display_name": user.display_name,
            "login_url": login_url,
            "reset_url": reset_url,
        },
    )
    send_mail(
        subject="Kademy sign-up attempt for your email",
        message=body,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        recipient_list=[user.email],
        fail_silently=False,
    )
    logger.info("Duplicate signup notice dispatched user_id=%s", user.pk)


def send_password_reset_email(user: User) -> None:
    """Send a plain-text password reset link."""
    token = make_password_reset_token(user)
    reset_url = _build_site_url("/accounts/reset-password/", {"token": token})
    expiry_minutes = max(1, settings.PASSWORD_RESET_MAX_AGE_SECONDS // 60)
    body = render_to_string(
        "accounts/emails/password_reset.txt",
        {
            "display_name": user.display_name,
            "reset_url": reset_url,
            "expiry_minutes": expiry_minutes,
        },
    )
    send_mail(
        subject="Reset your Kademy password",
        message=body,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        recipient_list=[user.email],
        fail_silently=False,
    )
    logger.info("Password reset email dispatched user_id=%s", user.pk)
