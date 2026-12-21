"""JWT authentication enforcing token_version checks for immediate revocation."""

from django.contrib.auth.models import AbstractBaseUser
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.tokens import Token

from apps.accounts.models import User


class VersionedJWTAuthentication(JWTAuthentication):
    """Validate JWT access tokens against the user's current token_version."""

    def get_user(self, validated_token: Token) -> AbstractBaseUser:  # type: ignore[override]
        user = super().get_user(validated_token)
        if isinstance(user, User) and validated_token.get("token_version") != user.token_version:
            raise InvalidToken("Token is no longer valid.")
        assert isinstance(user, AbstractBaseUser)
        return user
