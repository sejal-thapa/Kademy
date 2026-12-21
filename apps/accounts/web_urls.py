"""URL routes for minimal server-rendered auth pages under /accounts/."""

from django.urls import path

from apps.accounts.web_views import (
    check_email_page,
    delete_account_page,
    forgot_password_page,
    login_page,
    logout_page,
    me_page,
    resend_verification_page,
    reset_password_page,
    signup_page,
    verify_email_page,
)

urlpatterns = [
    path("signup/", signup_page, name="accounts-signup"),
    path("check-email/", check_email_page, name="accounts-check-email"),
    path("verify/", verify_email_page, name="accounts-verify"),
    path("resend-verification/", resend_verification_page, name="accounts-resend-verification"),
    path("login/", login_page, name="accounts-login"),
    path("logout/", logout_page, name="accounts-logout"),
    path("forgot-password/", forgot_password_page, name="accounts-forgot-password"),
    path("reset-password/", reset_password_page, name="accounts-reset-password"),
    path("me/", me_page, name="accounts-me"),
    path("delete/", delete_account_page, name="accounts-delete"),
]
