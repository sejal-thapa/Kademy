"""Shared authentication and account lifecycle services for API and web UI."""

import logging

from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F
from rest_framework_simplejwt.exceptions import TokenError as SimpleJWTTokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.emails import (
    send_duplicate_signup_notice,
    send_password_reset_email,
    send_verification_email,
)
from apps.accounts.models import User
from apps.accounts.tokens import verify_email_token, verify_password_reset_token
from apps.accounts.validators import (
    normalize_email_address,
    validate_kiit_email,
    validate_user_password,
)

logger = logging.getLogger(__name__)


class AuthServiceError(Exception):
    """Domain-level authentication error with a stable API error code."""

    def __init__(self, message: str, code: str = "auth_error") -> None:
        self.message = message
        self.code = code
        super().__init__(message)


class InvalidCredentialsError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__("Invalid email or password.", code="invalid_credentials")


class EmailNotVerifiedError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__(
            "Verify your email address before logging in.",
            code="email_not_verified",
        )


class InvalidCurrentPasswordError(AuthServiceError):
    def __init__(self) -> None:
        super().__init__("Current password is incorrect.", code="invalid_password")


def register_student(
    *,
    email: str,
    display_name: str,
    password: str,
) -> User | None:
    """Register a student or resend verification without revealing account existence."""
    normalized_email = validate_kiit_email(email)
    clean_name = display_name.strip()
    if not clean_name:
        raise DjangoValidationError("Display name is required.")

    validate_user_password(password, email=normalized_email, display_name=clean_name)

    existing = User.objects.filter(email=normalized_email).first()
    if existing is not None:
        if existing.is_email_verified:
            send_duplicate_signup_notice(existing)
        else:
            # Keep the existing pending password untouched so unauthenticated callers
            # cannot overwrite another student's unverified signup.
            send_verification_email(existing)
        return None

    with transaction.atomic():
        user = User.objects.create_user(
            email=normalized_email,
            display_name=clean_name,
            password=password,
            is_email_verified=False,
        )
        send_verification_email(user)
    return user


def verify_user_email(token: str) -> User:
    """Verify a student's email using a signed single-use token."""
    user = verify_email_token(token)
    user.is_email_verified = True
    user.save(update_fields=["is_email_verified"])
    logger.info("User email verified user_id=%s", user.pk)
    return user


def resend_verification(email: str) -> None:
    """Resend verification email if an unverified account exists; silent otherwise."""
    normalized_email = validate_kiit_email(email)
    user = User.objects.filter(email=normalized_email, is_active=True).first()
    if user is not None and not user.is_email_verified:
        send_verification_email(user)


def authenticate_student(*, email: str, password: str) -> User:
    """Authenticate credentials and enforce email verification before issuing access."""
    normalized_email = normalize_email_address(email)
    user = authenticate(username=normalized_email, password=password)
    if not isinstance(user, User) or not user.is_active:
        raise InvalidCredentialsError()
    if not user.is_email_verified:
        raise EmailNotVerifiedError()
    return user


def issue_jwt_pair(user: User) -> tuple[str, str]:
    """Issue a refresh/access JWT pair stamped with the user's current token_version."""
    refresh = RefreshToken.for_user(user)
    refresh["token_version"] = user.token_version
    return str(refresh.access_token), str(refresh)


def logout_refresh_token(raw_refresh_token: str) -> None:
    """Blacklist a refresh token so it can no longer be exchanged."""
    try:
        token = RefreshToken(raw_refresh_token)  # type: ignore[arg-type]
        token.blacklist()
    except SimpleJWTTokenError as exc:
        raise AuthServiceError("Invalid or expired refresh token.", code="invalid_token") from exc


def revoke_all_user_tokens(user: User) -> None:
    """Invalidate all active access and refresh tokens for a user."""
    User.objects.filter(pk=user.pk).update(token_version=F("token_version") + 1)
    user.refresh_from_db(fields=["token_version"])

    outstanding = OutstandingToken.objects.filter(user=user)
    for token in outstanding:
        BlacklistedToken.objects.get_or_create(token=token)


def request_password_reset(email: str) -> None:
    """Send a password reset link if an active account exists; silent otherwise."""
    normalized_email = normalize_email_address(email)
    user = User.objects.filter(email=normalized_email, is_active=True).first()
    if user is not None:
        send_password_reset_email(user)


def confirm_password_reset(*, token: str, new_password: str) -> User:
    """Validate token and password, update credentials, and revoke all existing tokens."""
    user = verify_password_reset_token(token)
    validate_user_password(new_password, user=user)

    with transaction.atomic():
        user.set_password(new_password)
        # Completing a reset from the student's @kiit.ac.in inbox also proves ownership.
        user.is_email_verified = True
        user.save(update_fields=["password", "is_email_verified"])
        revoke_all_user_tokens(user)

    logger.info("Password reset completed user_id=%s", user.pk)
    return user


def delete_user_account(*, user: User, current_password: str) -> None:
    """Confirm current password and permanently delete the user and owned token rows."""
    if not user.check_password(current_password):
        raise InvalidCurrentPasswordError()

    user_id = user.pk
    with transaction.atomic():
        # simplejwt sets OutstandingToken.user to SET_NULL on user deletion,
        # so clean them up explicitly to avoid orphaned token rows.
        OutstandingToken.objects.filter(user=user).delete()
        user.delete()

    logger.info("User account deleted user_id=%s", user_id)
