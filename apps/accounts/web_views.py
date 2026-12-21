"""Minimal unstyled server-rendered views for Kademy auth flows."""

from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.forms import (
    DeleteAccountForm,
    EmailForm,
    LoginForm,
    PasswordResetConfirmForm,
    SignupForm,
)
from apps.accounts.models import User
from apps.accounts.services import (
    EmailNotVerifiedError,
    InvalidCredentialsError,
    InvalidCurrentPasswordError,
    authenticate_student,
    confirm_password_reset,
    delete_user_account,
    register_student,
    request_password_reset,
    resend_verification,
    verify_user_email,
)
from apps.accounts.throttles import RateLimitExceeded, enforce_auth_rate_limit
from apps.accounts.tokens import TokenError


@require_http_methods(["GET", "POST"])
def signup_page(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = SignupForm(request.POST)
        try:
            enforce_auth_rate_limit(request, "signup")
        except RateLimitExceeded as exc:
            return render(
                request,
                "accounts/signup.html",
                {"form": form, "error_message": str(exc)},
                status=429,
            )

        if form.is_valid():
            try:
                register_student(
                    email=form.cleaned_data["email"],
                    display_name=form.cleaned_data["display_name"],
                    password=form.cleaned_data["password"],
                )
            except DjangoValidationError as exc:
                for message in exc.messages:
                    form.add_error(None, message)
            else:
                return redirect("accounts-check-email")
    else:
        form = SignupForm()

    return render(request, "accounts/signup.html", {"form": form})


@require_GET
def check_email_page(request: HttpRequest) -> HttpResponse:
    return render(request, "accounts/check_email.html")


@require_GET
def verify_email_page(request: HttpRequest) -> HttpResponse:
    token = request.GET.get("token", "").strip()
    if not token:
        return render(
            request,
            "accounts/verify_result.html",
            {"verified": False, "message": "Missing verification token."},
            status=400,
        )

    try:
        verify_user_email(token)
    except TokenError as exc:
        return render(
            request,
            "accounts/verify_result.html",
            {"verified": False, "message": str(exc)},
            status=400,
        )

    return render(
        request,
        "accounts/verify_result.html",
        {"verified": True, "message": "Your email is verified. You can log in now."},
    )


@require_http_methods(["GET", "POST"])
def resend_verification_page(request: HttpRequest) -> HttpResponse:
    submitted = False
    if request.method == "POST":
        form = EmailForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"]
            try:
                enforce_auth_rate_limit(request, "resend_verification", identifier=email)
                resend_verification(email)
            except RateLimitExceeded as exc:
                return render(
                    request,
                    "accounts/resend_verification.html",
                    {"form": form, "error_message": str(exc)},
                    status=429,
                )
            except DjangoValidationError as exc:
                for message in exc.messages:
                    form.add_error("email", message)
            else:
                submitted = True
    else:
        form = EmailForm()

    return render(
        request,
        "accounts/resend_verification.html",
        {"form": form, "submitted": submitted},
    )


@require_http_methods(["GET", "POST"])
def login_page(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = LoginForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"]
            password = form.cleaned_data["password"]
            try:
                enforce_auth_rate_limit(request, "login", identifier=email)
                user = authenticate_student(email=email, password=password)
            except RateLimitExceeded as exc:
                return render(
                    request,
                    "accounts/login.html",
                    {"form": form, "error_message": str(exc)},
                    status=429,
                )
            except InvalidCredentialsError as exc:
                form.add_error(None, exc.message)
                return render(request, "accounts/login.html", {"form": form}, status=401)
            except EmailNotVerifiedError as exc:
                form.add_error(None, exc.message)
                return render(
                    request,
                    "accounts/login.html",
                    {"form": form, "show_resend_link": True},
                    status=403,
                )
            login(request, user)
            return redirect("accounts-me")
    else:
        form = LoginForm()

    return render(request, "accounts/login.html", {"form": form})


@require_POST
def logout_page(request: HttpRequest) -> HttpResponse:
    logout(request)
    return redirect("accounts-login")


@require_http_methods(["GET", "POST"])
def forgot_password_page(request: HttpRequest) -> HttpResponse:
    submitted = False
    if request.method == "POST":
        form = EmailForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"]
            try:
                enforce_auth_rate_limit(request, "password_reset", identifier=email)
            except RateLimitExceeded as exc:
                return render(
                    request,
                    "accounts/forgot_password.html",
                    {"form": form, "error_message": str(exc)},
                    status=429,
                )
            request_password_reset(email)
            submitted = True
    else:
        form = EmailForm()

    return render(
        request,
        "accounts/forgot_password.html",
        {"form": form, "submitted": submitted},
    )


@require_http_methods(["GET", "POST"])
def reset_password_page(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = PasswordResetConfirmForm(request.POST)
        if form.is_valid():
            try:
                confirm_password_reset(
                    token=form.cleaned_data["token"],
                    new_password=form.cleaned_data["new_password"],
                )
            except TokenError as exc:
                form.add_error(None, str(exc))
                return render(request, "accounts/reset_password.html", {"form": form}, status=400)
            except DjangoValidationError as exc:
                for message in exc.messages:
                    form.add_error("new_password", message)
                return render(request, "accounts/reset_password.html", {"form": form}, status=400)
            return render(
                request,
                "accounts/reset_password.html",
                {"completed": True},
            )
    else:
        token = request.GET.get("token", "").strip()
        form = PasswordResetConfirmForm(initial={"token": token})

    return render(request, "accounts/reset_password.html", {"form": form})


@login_required
@require_GET
def me_page(request: HttpRequest) -> HttpResponse:
    user = request.user
    assert isinstance(user, User)
    if not user.is_email_verified:
        return render(
            request,
            "accounts/verify_result.html",
            {"verified": False, "message": "Verify your email address before continuing."},
            status=403,
        )
    return render(request, "accounts/me.html", {"account": user})


@login_required
@require_http_methods(["GET", "POST"])
def delete_account_page(request: HttpRequest) -> HttpResponse:
    user = request.user
    assert isinstance(user, User)
    if not user.is_email_verified:
        return render(
            request,
            "accounts/verify_result.html",
            {"verified": False, "message": "Verify your email address before continuing."},
            status=403,
        )

    if request.method == "POST":
        form = DeleteAccountForm(request.POST)
        if form.is_valid():
            try:
                delete_user_account(
                    user=user,
                    current_password=form.cleaned_data["current_password"],
                )
            except InvalidCurrentPasswordError as exc:
                form.add_error("current_password", exc.message)
                return render(request, "accounts/delete_account.html", {"form": form}, status=400)
            logout(request)
            return render(request, "accounts/delete_account.html", {"deleted": True})
    else:
        form = DeleteAccountForm()

    return render(request, "accounts/delete_account.html", {"form": form})
