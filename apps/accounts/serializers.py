"""DRF serializers for Kademy authentication endpoints."""

from typing import Any

from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenRefreshSerializer

from apps.accounts.models import User


class SignupSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    display_name = serializers.CharField(max_length=120)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


class MessageSerializer(serializers.Serializer[dict[str, Any]]):
    detail = serializers.CharField(read_only=True)


class VerifyEmailSerializer(serializers.Serializer[dict[str, Any]]):
    token = serializers.CharField()


class EmailOnlySerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()


class LoginSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


class UserMeSerializer(serializers.ModelSerializer[User]):
    class Meta:
        model = User
        fields = ("id", "email", "display_name", "is_email_verified", "created_at")
        read_only_fields = fields


class TokenPairResponseSerializer(serializers.Serializer[dict[str, Any]]):
    access = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True)
    user = UserMeSerializer(read_only=True)


class VersionedTokenRefreshSerializer(TokenRefreshSerializer):
    """Refresh serializer verifying the user still exists and token_version matches."""

    def validate(self, attrs: dict[str, Any]) -> dict[str, str]:
        from rest_framework_simplejwt.exceptions import InvalidToken
        from rest_framework_simplejwt.settings import api_settings

        refresh = self.token_class(attrs["refresh"])
        raw_user_id = refresh.payload.get(api_settings.USER_ID_CLAIM)
        try:
            user_id = int(str(raw_user_id))
        except (TypeError, ValueError) as exc:
            raise InvalidToken("No active account found for the given token.") from exc

        user = User.objects.filter(pk=user_id, is_active=True).first()
        if user is None:
            raise InvalidToken("No active account found for the given token.")
        if refresh.payload.get("token_version") != user.token_version:
            raise InvalidToken("Token is no longer valid.")
        return super().validate(attrs)


class LogoutSerializer(serializers.Serializer[dict[str, Any]]):
    refresh = serializers.CharField()


class PasswordResetConfirmSerializer(serializers.Serializer[dict[str, Any]]):
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, style={"input_type": "password"})


class DeleteAccountSerializer(serializers.Serializer[dict[str, Any]]):
    current_password = serializers.CharField(write_only=True, style={"input_type": "password"})
