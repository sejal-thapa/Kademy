"""Signed, expiring tokens for email verification and password resets."""

import hashlib
import secrets
from typing import Any

from django.conf import settings
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

from apps.accounts.models import User

_EMAIL_VERIFY_SALT = "kademy.email-verify"
_PASSWORD_RESET_SALT = "kademy.password-reset"


class TokenError(Exception):
    """Base error raised when a signed auth token cannot be accepted."""

    code = "invalid_token"


class TokenExpiredError(TokenError):
    code = "token_expired"


class TokenAlreadyUsedError(TokenError):
    code = "token_already_used"


class InvalidTokenError(TokenError):
    code = "invalid_token"


def _password_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]


def make_email_verification_token(user: User) -> str:
    """Create a signed, expiring token bound to the user's ID and current email."""
    signer = TimestampSigner(salt=_EMAIL_VERIFY_SALT)
    return signer.sign_object({"uid": user.pk, "email": user.email})


def verify_email_token(token: str) -> User:
    """Validate an email verification token and enforce single-use."""
    signer = TimestampSigner(salt=_EMAIL_VERIFY_SALT)
    try:
        payload: Any = signer.unsign_object(
            token,
            max_age=settings.EMAIL_VERIFICATION_MAX_AGE_SECONDS,
        )
    except SignatureExpired as exc:
        raise TokenExpiredError("This verification link has expired.") from exc
    except BadSignature as exc:
        raise InvalidTokenError("This verification link is invalid.") from exc

    if not isinstance(payload, dict) or "uid" not in payload or "email" not in payload:
        raise InvalidTokenError("This verification link is invalid.")

    user = User.objects.filter(pk=payload["uid"]).first()
    if user is None or user.email != payload["email"]:
        raise InvalidTokenError("This verification link is invalid.")

    if user.is_email_verified:
        raise TokenAlreadyUsedError("This email address is already verified.")

    return user


def make_password_reset_token(user: User) -> str:
    """Create a signed token bound to user ID and password hash fingerprint."""
    signer = TimestampSigner(salt=_PASSWORD_RESET_SALT)
    return signer.sign_object(
        {
            "uid": user.pk,
            "pw": _password_fingerprint(user.password),
        }
    )


def verify_password_reset_token(token: str) -> User:
    """Validate a password reset token; invalid once the password changes."""
    signer = TimestampSigner(salt=_PASSWORD_RESET_SALT)
    try:
        payload: Any = signer.unsign_object(
            token,
            max_age=settings.PASSWORD_RESET_MAX_AGE_SECONDS,
        )
    except SignatureExpired as exc:
        raise TokenExpiredError("This password reset link has expired.") from exc
    except BadSignature as exc:
        raise InvalidTokenError("This password reset link is invalid.") from exc

    if not isinstance(payload, dict) or "uid" not in payload or "pw" not in payload:
        raise InvalidTokenError("This password reset link is invalid.")

    user = User.objects.filter(pk=payload["uid"], is_active=True).first()
    if user is None:
        raise InvalidTokenError("This password reset link is invalid.")

    expected_fp = _password_fingerprint(user.password)
    if not secrets.compare_digest(expected_fp, str(payload["pw"])):
        raise TokenAlreadyUsedError("This password reset link has already been used.")

    return user
