"""DRF API views under /api/v1/auth/."""

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.exceptions import (
    AuthenticationFailed,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.models import User
from apps.accounts.permissions import IsVerifiedUser
from apps.accounts.serializers import (
    DeleteAccountSerializer,
    EmailOnlySerializer,
    LoginSerializer,
    LogoutSerializer,
    MessageSerializer,
    PasswordResetConfirmSerializer,
    SignupSerializer,
    TokenPairResponseSerializer,
    UserMeSerializer,
    VerifyEmailSerializer,
    VersionedTokenRefreshSerializer,
)
from apps.accounts.services import (
    AuthServiceError,
    EmailNotVerifiedError,
    InvalidCredentialsError,
    InvalidCurrentPasswordError,
    authenticate_student,
    confirm_password_reset,
    delete_user_account,
    issue_jwt_pair,
    logout_refresh_token,
    register_student,
    request_password_reset,
    resend_verification,
    verify_user_email,
)
from apps.accounts.throttles import RateLimitExceeded, enforce_auth_rate_limit
from apps.accounts.tokens import TokenError

_SIGNUP_NEUTRAL_MESSAGE = (
    "If this @kiit.ac.in address is eligible, a verification link has been sent."
)
_RESEND_NEUTRAL_MESSAGE = (
    "If an unverified account exists for this address, a verification link has been sent."
)
_RESET_NEUTRAL_MESSAGE = (
    "If an account exists for this address, a password reset link has been sent."
)


def _raise_for_rate_limit(exc: RateLimitExceeded) -> None:
    raise Throttled(wait=exc.retry_after_seconds, detail=str(exc)) from exc


class SignupAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Auth"],
        summary="Register a @kiit.ac.in account",
        request=SignupSerializer,
        responses={202: MessageSerializer, 400: OpenApiResponse(description="Validation failed")},
    )
    def post(self, request: Request) -> Response:
        try:
            enforce_auth_rate_limit(request, "signup")
        except RateLimitExceeded as exc:
            _raise_for_rate_limit(exc)

        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            register_student(
                email=serializer.validated_data["email"],
                display_name=serializer.validated_data["display_name"],
                password=serializer.validated_data["password"],
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        return Response({"detail": _SIGNUP_NEUTRAL_MESSAGE}, status=status.HTTP_202_ACCEPTED)


class VerifyEmailAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Auth"],
        summary="Verify email address using a signed token",
        request=VerifyEmailSerializer,
        responses={
            200: MessageSerializer,
            400: OpenApiResponse(description="Invalid or expired token"),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = VerifyEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            verify_user_email(serializer.validated_data["token"])
        except TokenError as exc:
            raise ValidationError(str(exc), code=exc.code) from exc
        return Response(
            {"detail": "Email verified. You can log in now."},
            status=status.HTTP_200_OK,
        )


class ResendVerificationAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Auth"],
        summary="Resend verification email",
        request=EmailOnlySerializer,
        responses={202: MessageSerializer},
    )
    def post(self, request: Request) -> Response:
        serializer = EmailOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        try:
            enforce_auth_rate_limit(request, "resend_verification", identifier=email)
            resend_verification(email)
        except RateLimitExceeded as exc:
            _raise_for_rate_limit(exc)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        return Response({"detail": _RESEND_NEUTRAL_MESSAGE}, status=status.HTTP_202_ACCEPTED)


class LoginAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request: Request) -> str:
        # Keeps AuthenticationFailed at HTTP 401 when authentication_classes is empty.
        return 'Bearer realm="api"'

    @extend_schema(
        tags=["Auth"],
        summary="Log in with verified email and password",
        request=LoginSerializer,
        responses={
            200: TokenPairResponseSerializer,
            401: OpenApiResponse(description="Invalid credentials"),
            403: OpenApiResponse(description="Email not verified"),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        try:
            enforce_auth_rate_limit(request, "login", identifier=email)
            user = authenticate_student(
                email=email,
                password=serializer.validated_data["password"],
            )
        except RateLimitExceeded as exc:
            _raise_for_rate_limit(exc)
        except InvalidCredentialsError as exc:
            raise AuthenticationFailed(exc.message, code=exc.code) from exc
        except EmailNotVerifiedError as exc:
            raise PermissionDenied(exc.message, code=exc.code) from exc

        access, refresh = issue_jwt_pair(user)
        return Response(
            {
                "access": access,
                "refresh": refresh,
                "user": UserMeSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


@extend_schema_view(
    post=extend_schema(
        tags=["Auth"],
        summary="Rotate refresh token and issue a new access token",
    )
)
class RefreshTokenAPIView(TokenRefreshView):
    serializer_class = VersionedTokenRefreshSerializer


class LogoutAPIView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Auth"],
        summary="Blacklist a refresh token on logout",
        request=LogoutSerializer,
        responses={204: None, 400: OpenApiResponse(description="Invalid refresh token")},
    )
    def post(self, request: Request) -> Response:
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            logout_refresh_token(serializer.validated_data["refresh"])
        except AuthServiceError as exc:
            raise ValidationError(exc.message, code=exc.code) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetRequestAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Auth"],
        summary="Request a password reset email",
        request=EmailOnlySerializer,
        responses={202: MessageSerializer},
    )
    def post(self, request: Request) -> Response:
        serializer = EmailOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        try:
            enforce_auth_rate_limit(request, "password_reset", identifier=email)
        except RateLimitExceeded as exc:
            _raise_for_rate_limit(exc)

        request_password_reset(email)
        return Response({"detail": _RESET_NEUTRAL_MESSAGE}, status=status.HTTP_202_ACCEPTED)


class PasswordResetConfirmAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Auth"],
        summary="Confirm password reset and revoke existing tokens",
        request=PasswordResetConfirmSerializer,
        responses={
            200: MessageSerializer,
            400: OpenApiResponse(description="Invalid token or password"),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            confirm_password_reset(
                token=serializer.validated_data["token"],
                new_password=serializer.validated_data["new_password"],
            )
        except TokenError as exc:
            raise ValidationError(str(exc), code=exc.code) from exc
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        return Response(
            {"detail": "Password updated. Sign in with your new password."},
            status=status.HTTP_200_OK,
        )


class MeAPIView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Auth"],
        summary="Get the authenticated user's profile",
        responses={200: UserMeSerializer},
    )
    def get(self, request: Request) -> Response:
        assert isinstance(request.user, User)
        return Response(UserMeSerializer(request.user).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Auth"],
        summary="Confirm password and permanently delete the account",
        request=DeleteAccountSerializer,
        responses={204: None, 400: OpenApiResponse(description="Incorrect password")},
    )
    def delete(self, request: Request) -> Response:
        assert isinstance(request.user, User)
        serializer = DeleteAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            delete_user_account(
                user=request.user,
                current_password=serializer.validated_data["current_password"],
            )
        except InvalidCurrentPasswordError as exc:
            raise ValidationError({"current_password": [exc.message]}, code=exc.code) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)
