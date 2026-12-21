"""URL routes for /api/v1/auth/."""

from django.urls import path

from apps.accounts.api_views import (
    LoginAPIView,
    LogoutAPIView,
    MeAPIView,
    PasswordResetConfirmAPIView,
    PasswordResetRequestAPIView,
    RefreshTokenAPIView,
    ResendVerificationAPIView,
    SignupAPIView,
    VerifyEmailAPIView,
)

urlpatterns = [
    path("signup/", SignupAPIView.as_view(), name="api-auth-signup"),
    path("verify-email/", VerifyEmailAPIView.as_view(), name="api-auth-verify-email"),
    path(
        "resend-verification/",
        ResendVerificationAPIView.as_view(),
        name="api-auth-resend-verification",
    ),
    path("login/", LoginAPIView.as_view(), name="api-auth-login"),
    path("refresh/", RefreshTokenAPIView.as_view(), name="api-auth-refresh"),
    path("logout/", LogoutAPIView.as_view(), name="api-auth-logout"),
    path(
        "password-reset/request/",
        PasswordResetRequestAPIView.as_view(),
        name="api-auth-password-reset-request",
    ),
    path(
        "password-reset/confirm/",
        PasswordResetConfirmAPIView.as_view(),
        name="api-auth-password-reset-confirm",
    ),
    path("me/", MeAPIView.as_view(), name="api-auth-me"),
]
