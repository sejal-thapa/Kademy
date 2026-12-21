"""Phase 1 tests for Kademy authentication, tokens, throttling, pages, and security."""

import logging
import re
from collections.abc import Iterator
from urllib.parse import parse_qs, urlparse

import pytest
from django.core import mail
from django.core.cache import cache
from django.test import Client, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from apps.accounts.models import User
from apps.accounts.tokens import make_email_verification_token, make_password_reset_token

STRONG_PASSWORD = "CampusStudy#2026!"
SECOND_PASSWORD = "NewExamPass#2027!"


@pytest.fixture(autouse=True)
def _clear_cache_and_outbox() -> Iterator[None]:
    cache.clear()
    mail.outbox.clear()
    yield
    cache.clear()
    mail.outbox.clear()


def _extract_token_from_email(body: object) -> str:
    text = str(body)
    match = re.search(r"https?://[^\s]+", text)
    assert match is not None, f"No URL found in email body: {text}"
    parsed = urlparse(match.group(0))
    tokens = parse_qs(parsed.query).get("token", [])
    assert tokens, f"No token query parameter in URL: {match.group(0)}"
    return tokens[0]


def _create_verified_user(
    email: str = "2205001@kiit.ac.in",
    display_name: str = "Aarav",
    password: str = STRONG_PASSWORD,
) -> User:
    return User.objects.create_user(
        email=email,
        display_name=display_name,
        password=password,
        is_email_verified=True,
    )


@pytest.mark.django_db
def test_signup_valid_normalizes_case_and_whitespace() -> None:
    api = APIClient()
    response = api.post(
        "/api/v1/auth/signup/",
        {
            "email": "  2205001@KIIT.AC.IN  ",
            "display_name": "  Aarav Sen ",
            "password": STRONG_PASSWORD,
        },
        format="json",
    )

    assert response.status_code == 202
    user = User.objects.get(email="2205001@kiit.ac.in")
    assert user.display_name == "Aarav Sen"
    assert user.is_email_verified is False
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["2205001@kiit.ac.in"]
    assert "http://localhost:8000/accounts/verify/?token=" in mail.outbox[0].body


@pytest.mark.django_db
@pytest.mark.parametrize(
    "bad_email",
    [
        "student@gmail.com",
        "student@sub.kiit.ac.in",
        "student@notkiit.ac.in",
        "@kiit.ac.in",
    ],
)
def test_signup_rejects_non_kiit_domains(bad_email: str) -> None:
    api = APIClient()
    response = api.post(
        "/api/v1/auth/signup/",
        {"email": bad_email, "display_name": "Test", "password": STRONG_PASSWORD},
        format="json",
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert User.objects.count() == 0
    assert len(mail.outbox) == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "weak_password",
    [
        "short123!",
        "123456789012",
        "password1234",
        "2205001kiit",
    ],
)
def test_signup_rejects_weak_passwords(weak_password: str) -> None:
    api = APIClient()
    response = api.post(
        "/api/v1/auth/signup/",
        {
            "email": "2205001@kiit.ac.in",
            "display_name": "2205001",
            "password": weak_password,
        },
        format="json",
    )

    assert response.status_code == 400
    assert User.objects.count() == 0


@pytest.mark.django_db
def test_signup_duplicate_does_not_enumerate() -> None:
    api = APIClient()
    first = api.post(
        "/api/v1/auth/signup/",
        {
            "email": "2205002@kiit.ac.in",
            "display_name": "First",
            "password": STRONG_PASSWORD,
        },
        format="json",
    )
    second = api.post(
        "/api/v1/auth/signup/",
        {
            "email": "2205002@kiit.ac.in",
            "display_name": "Attacker",
            "password": SECOND_PASSWORD,
        },
        format="json",
    )

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json() == second.json()
    assert User.objects.filter(email="2205002@kiit.ac.in").count() == 1
    user = User.objects.get(email="2205002@kiit.ac.in")
    assert user.check_password(STRONG_PASSWORD)

    user.is_email_verified = True
    user.save(update_fields=["is_email_verified"])
    mail.outbox.clear()

    third = api.post(
        "/api/v1/auth/signup/",
        {
            "email": "2205002@kiit.ac.in",
            "display_name": "Another",
            "password": SECOND_PASSWORD,
        },
        format="json",
    )
    assert third.status_code == 202
    assert third.json() == first.json()
    assert len(mail.outbox) == 1
    assert "sign-up attempt" in mail.outbox[0].subject.lower()


@pytest.mark.django_db
def test_email_verification_valid_expired_tampered_and_single_use() -> None:
    api = APIClient()
    api.post(
        "/api/v1/auth/signup/",
        {
            "email": "2205003@kiit.ac.in",
            "display_name": "Riya",
            "password": STRONG_PASSWORD,
        },
        format="json",
    )
    token = _extract_token_from_email(mail.outbox[0].body)

    tampered = api.post(
        "/api/v1/auth/verify-email/",
        {"token": f"{token}tamper"},
        format="json",
    )
    assert tampered.status_code == 400
    assert tampered.json()["error"]["code"] == "invalid_token"

    with override_settings(EMAIL_VERIFICATION_MAX_AGE_SECONDS=-1):
        expired = api.post("/api/v1/auth/verify-email/", {"token": token}, format="json")
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "token_expired"

    valid = api.post("/api/v1/auth/verify-email/", {"token": token}, format="json")
    assert valid.status_code == 200
    user = User.objects.get(email="2205003@kiit.ac.in")
    assert user.is_email_verified is True

    reused = api.post("/api/v1/auth/verify-email/", {"token": token}, format="json")
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "token_already_used"


@pytest.mark.django_db
def test_resend_verification_sends_only_to_unverified_without_enumeration() -> None:
    api = APIClient()
    User.objects.create_user(
        email="2205004@kiit.ac.in",
        display_name="Dev",
        password=STRONG_PASSWORD,
        is_email_verified=False,
    )

    resp_unverified = api.post(
        "/api/v1/auth/resend-verification/",
        {"email": "2205004@kiit.ac.in"},
        format="json",
    )
    resp_missing = api.post(
        "/api/v1/auth/resend-verification/",
        {"email": "missing@kiit.ac.in"},
        format="json",
    )

    assert resp_unverified.status_code == 202
    assert resp_missing.status_code == 202
    assert resp_unverified.json() == resp_missing.json()
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["2205004@kiit.ac.in"]
    assert "token=" in mail.outbox[0].body


@pytest.mark.django_db
def test_login_blocks_unverified_and_hides_account_existence() -> None:
    api = APIClient()
    User.objects.create_user(
        email="2205005@kiit.ac.in",
        display_name="Kiran",
        password=STRONG_PASSWORD,
        is_email_verified=False,
    )

    unknown = api.post(
        "/api/v1/auth/login/",
        {"email": "nobody@kiit.ac.in", "password": STRONG_PASSWORD},
        format="json",
    )
    wrong_pw = api.post(
        "/api/v1/auth/login/",
        {"email": "2205005@kiit.ac.in", "password": "WrongPassword#99"},
        format="json",
    )
    assert unknown.status_code == 401
    assert wrong_pw.status_code == 401
    assert unknown.json() == wrong_pw.json()

    unverified = api.post(
        "/api/v1/auth/login/",
        {"email": "2205005@kiit.ac.in", "password": STRONG_PASSWORD},
        format="json",
    )
    assert unverified.status_code == 403
    assert unverified.json()["error"]["code"] == "email_not_verified"

    user = User.objects.get(email="2205005@kiit.ac.in")
    user.is_email_verified = True
    user.save(update_fields=["is_email_verified"])

    ok = api.post(
        "/api/v1/auth/login/",
        {"email": "  2205005@KIIT.AC.IN ", "password": STRONG_PASSWORD},
        format="json",
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["access"]
    assert body["refresh"]
    assert body["user"]["email"] == "2205005@kiit.ac.in"


@pytest.mark.django_db
def test_throttling_on_login_signup_and_resend() -> None:
    api = APIClient()
    _create_verified_user(email="2205006@kiit.ac.in")

    for _ in range(5):
        resp = api.post(
            "/api/v1/auth/login/",
            {"email": "2205006@kiit.ac.in", "password": "WrongPassword#123"},
            format="json",
        )
        assert resp.status_code == 401
    throttled_login = api.post(
        "/api/v1/auth/login/",
        {"email": "2205006@kiit.ac.in", "password": STRONG_PASSWORD},
        format="json",
    )
    assert throttled_login.status_code == 429

    cache.clear()
    for idx in range(5):
        resp = api.post(
            "/api/v1/auth/signup/",
            {
                "email": f"220510{idx}@kiit.ac.in",
                "display_name": "Student",
                "password": STRONG_PASSWORD,
            },
            format="json",
        )
        assert resp.status_code == 202
    throttled_signup = api.post(
        "/api/v1/auth/signup/",
        {
            "email": "2205199@kiit.ac.in",
            "display_name": "Student",
            "password": STRONG_PASSWORD,
        },
        format="json",
    )
    assert throttled_signup.status_code == 429

    cache.clear()
    for _ in range(3):
        resp = api.post(
            "/api/v1/auth/resend-verification/",
            {"email": "2205006@kiit.ac.in"},
            format="json",
        )
        assert resp.status_code == 202
    throttled_resend = api.post(
        "/api/v1/auth/resend-verification/",
        {"email": "2205006@kiit.ac.in"},
        format="json",
    )
    assert throttled_resend.status_code == 429


@pytest.mark.django_db
def test_refresh_rotation_and_logout_blacklist() -> None:
    api = APIClient()
    _create_verified_user(email="2205007@kiit.ac.in")

    login_resp = api.post(
        "/api/v1/auth/login/",
        {"email": "2205007@kiit.ac.in", "password": STRONG_PASSWORD},
        format="json",
    )
    access_1 = login_resp.json()["access"]
    refresh_1 = login_resp.json()["refresh"]

    rotated = api.post("/api/v1/auth/refresh/", {"refresh": refresh_1}, format="json")
    assert rotated.status_code == 200
    refresh_2 = rotated.json()["refresh"]
    access_2 = rotated.json()["access"]
    assert refresh_2 != refresh_1

    reuse_old = api.post("/api/v1/auth/refresh/", {"refresh": refresh_1}, format="json")
    assert reuse_old.status_code == 401

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access_2}")
    logout_resp = api.post("/api/v1/auth/logout/", {"refresh": refresh_2}, format="json")
    assert logout_resp.status_code == 204

    api.credentials()
    after_logout = api.post("/api/v1/auth/refresh/", {"refresh": refresh_2}, format="json")
    assert after_logout.status_code == 401
    assert access_1 != access_2


@pytest.mark.django_db
def test_password_reset_flow_and_token_revocation() -> None:
    api = APIClient()
    user = _create_verified_user(email="2205008@kiit.ac.in")

    login_resp = api.post(
        "/api/v1/auth/login/",
        {"email": "2205008@kiit.ac.in", "password": STRONG_PASSWORD},
        format="json",
    )
    old_access = login_resp.json()["access"]
    old_refresh = login_resp.json()["refresh"]

    unknown_req = api.post(
        "/api/v1/auth/password-reset/request/",
        {"email": "nobody@kiit.ac.in"},
        format="json",
    )
    known_req = api.post(
        "/api/v1/auth/password-reset/request/",
        {"email": "2205008@kiit.ac.in"},
        format="json",
    )
    assert unknown_req.status_code == 202
    assert known_req.status_code == 202
    assert unknown_req.json() == known_req.json()
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["2205008@kiit.ac.in"]

    reset_token = _extract_token_from_email(mail.outbox[0].body)

    tampered = api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"token": f"{reset_token}x", "new_password": SECOND_PASSWORD},
        format="json",
    )
    assert tampered.status_code == 400

    with override_settings(PASSWORD_RESET_MAX_AGE_SECONDS=-1):
        expired = api.post(
            "/api/v1/auth/password-reset/confirm/",
            {"token": reset_token, "new_password": SECOND_PASSWORD},
            format="json",
        )
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "token_expired"

    confirmed = api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"token": reset_token, "new_password": SECOND_PASSWORD},
        format="json",
    )
    assert confirmed.status_code == 200

    reused = api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"token": reset_token, "new_password": "ThirdPassword#2028!"},
        format="json",
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "token_already_used"

    # Old refresh and old access tokens must both fail after password reset.
    old_refresh_resp = api.post("/api/v1/auth/refresh/", {"refresh": old_refresh}, format="json")
    assert old_refresh_resp.status_code == 401

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
    old_access_resp = api.get("/api/v1/auth/me/")
    assert old_access_resp.status_code == 401

    api.credentials()
    new_login = api.post(
        "/api/v1/auth/login/",
        {"email": user.email, "password": SECOND_PASSWORD},
        format="json",
    )
    assert new_login.status_code == 200


@pytest.mark.django_db
def test_account_deletion_requires_password_and_removes_user() -> None:
    """Account deletion must cascade cleanly.

    Future phases must add cascade deletion tests here when introducing:
    Document, ChatSession, ChatMessage, RetrievalLog, UsageQuota, and DocumentReport.
    """
    api = APIClient()
    user = _create_verified_user(email="2205009@kiit.ac.in")
    login_resp = api.post(
        "/api/v1/auth/login/",
        {"email": user.email, "password": STRONG_PASSWORD},
        format="json",
    )
    access = login_resp.json()["access"]
    refresh = login_resp.json()["refresh"]
    assert OutstandingToken.objects.filter(user=user).exists()

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    bad_pw = api.delete(
        "/api/v1/auth/me/", {"current_password": "WrongPassword#123"}, format="json"
    )
    assert bad_pw.status_code == 400
    assert User.objects.filter(pk=user.pk).exists()

    deleted = api.delete("/api/v1/auth/me/", {"current_password": STRONG_PASSWORD}, format="json")
    assert deleted.status_code == 204
    assert not User.objects.filter(pk=user.pk).exists()
    assert OutstandingToken.objects.count() == 0

    api.credentials()
    login_after = api.post(
        "/api/v1/auth/login/",
        {"email": "2205009@kiit.ac.in", "password": STRONG_PASSWORD},
        format="json",
    )
    assert login_after.status_code == 401

    refresh_after = api.post("/api/v1/auth/refresh/", {"refresh": refresh}, format="json")
    assert refresh_after.status_code == 401


@pytest.mark.django_db
def test_me_endpoint_rejects_anonymous_and_unverified_users() -> None:
    api = APIClient()
    anon = api.get("/api/v1/auth/me/")
    assert anon.status_code == 401

    unverified = User.objects.create_user(
        email="2205010@kiit.ac.in",
        display_name="Unverified",
        password=STRONG_PASSWORD,
        is_email_verified=False,
    )
    api.force_authenticate(user=unverified)
    blocked = api.get("/api/v1/auth/me/")
    assert blocked.status_code == 403

    unverified.is_email_verified = True
    unverified.save(update_fields=["is_email_verified"])
    allowed = api.get("/api/v1/auth/me/")
    assert allowed.status_code == 200
    assert allowed.json()["email"] == "2205010@kiit.ac.in"


@pytest.mark.django_db
def test_minimal_web_pages_end_to_end_and_csrf(client: Client) -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    no_csrf = csrf_client.post(
        "/accounts/signup/",
        {"email": "2205011@kiit.ac.in", "display_name": "Neha", "password": STRONG_PASSWORD},
    )
    assert no_csrf.status_code == 403

    signup_resp = client.post(
        "/accounts/signup/",
        {"email": "2205011@kiit.ac.in", "display_name": "Neha", "password": STRONG_PASSWORD},
    )
    assert signup_resp.status_code == 302
    assert signup_resp.headers["Location"] == "/accounts/check-email/"

    check_page = client.get("/accounts/check-email/")
    assert check_page.status_code == 200

    token = _extract_token_from_email(mail.outbox[0].body)
    verify_page = client.get(f"/accounts/verify/?token={token}")
    assert verify_page.status_code == 200

    login_resp = client.post(
        "/accounts/login/",
        {"email": "2205011@kiit.ac.in", "password": STRONG_PASSWORD},
    )
    assert login_resp.status_code == 302
    assert login_resp.headers["Location"] == "/accounts/me/"

    me_page = client.get("/accounts/me/")
    assert me_page.status_code == 200
    assert "2205011@kiit.ac.in" in me_page.content.decode("utf-8")

    # Reset flow via web pages
    user = User.objects.get(email="2205011@kiit.ac.in")
    reset_token = make_password_reset_token(user)
    forgot_page = client.post("/accounts/forgot-password/", {"email": user.email})
    assert forgot_page.status_code == 200
    reset_get = client.get(f"/accounts/reset-password/?token={reset_token}")
    assert reset_get.status_code == 200
    reset_post = client.post(
        "/accounts/reset-password/",
        {"token": reset_token, "new_password": SECOND_PASSWORD},
    )
    assert reset_post.status_code == 200

    # Password change invalidates Django's session auth hash, requiring fresh login.
    reauth_login = client.post(
        "/accounts/login/",
        {"email": "2205011@kiit.ac.in", "password": SECOND_PASSWORD},
    )
    assert reauth_login.status_code == 302

    delete_resp = client.post("/accounts/delete/", {"current_password": SECOND_PASSWORD})
    assert delete_resp.status_code == 200
    assert not User.objects.filter(email="2205011@kiit.ac.in").exists()


@pytest.mark.django_db
def test_auth_logs_contain_no_emails_or_tokens(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    api = APIClient()
    secret_email = "2205012@kiit.ac.in"

    api.post(
        "/api/v1/auth/signup/",
        {"email": secret_email, "display_name": "Tara", "password": STRONG_PASSWORD},
        format="json",
    )
    verify_token = _extract_token_from_email(mail.outbox[0].body)
    api.post("/api/v1/auth/verify-email/", {"token": verify_token}, format="json")

    user = User.objects.get(email=secret_email)
    reset_token = make_password_reset_token(user)
    api.post("/api/v1/auth/password-reset/request/", {"email": secret_email}, format="json")
    api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"token": reset_token, "new_password": SECOND_PASSWORD},
        format="json",
    )

    all_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert secret_email not in all_logs
    assert verify_token not in all_logs
    assert reset_token not in all_logs
    assert STRONG_PASSWORD not in all_logs
    assert SECOND_PASSWORD not in all_logs


@pytest.mark.django_db
def test_security_settings_and_schema_endpoints(
    monkeypatch: pytest.MonkeyPatch,
    client: Client,
) -> None:
    import importlib

    from django.conf import global_settings

    import kademy.settings.base as base_settings

    # Base/prod settings leave Django's strong default PBKDF2 SHA256 hasher active.
    assert not hasattr(base_settings, "PASSWORD_HASHERS")
    assert global_settings.PASSWORD_HASHERS[0].endswith("PBKDF2PasswordHasher")
    assert base_settings.SESSION_COOKIE_HTTPONLY is True

    # Production settings enforce secure cookies and HTTPS hardening.
    monkeypatch.setenv("DJANGO_SECRET_KEY", "prod-test-secret-key-at-least-32-chars")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "kademy.example.com")
    monkeypatch.setenv("EMAIL_HOST", "smtp-relay.brevo.com")
    monkeypatch.setenv("EMAIL_HOST_USER", "user")
    monkeypatch.setenv("EMAIL_HOST_PASSWORD", "pass")
    monkeypatch.setenv("DEFAULT_FROM_EMAIL", "no-reply@kademy.example.com")

    import kademy.settings.prod as prod_settings

    importlib.reload(prod_settings)
    assert prod_settings.DEBUG is False
    assert not hasattr(prod_settings, "PASSWORD_HASHERS")
    assert prod_settings.SESSION_COOKIE_HTTPONLY is True
    assert prod_settings.SESSION_COOKIE_SECURE is True
    assert prod_settings.CSRF_COOKIE_SECURE is True
    assert prod_settings.CSRF_COOKIE_HTTPONLY is True

    # All /api/v1/auth/ endpoints appear in the OpenAPI schema.
    schema_resp = client.get("/api/v1/schema/?format=json")
    assert schema_resp.status_code == 200
    paths = set(schema_resp.json()["paths"].keys())
    expected_paths = {
        "/api/v1/auth/signup/",
        "/api/v1/auth/verify-email/",
        "/api/v1/auth/resend-verification/",
        "/api/v1/auth/login/",
        "/api/v1/auth/refresh/",
        "/api/v1/auth/logout/",
        "/api/v1/auth/password-reset/request/",
        "/api/v1/auth/password-reset/confirm/",
        "/api/v1/auth/me/",
    }
    assert expected_paths.issubset(paths)


@pytest.mark.django_db
def test_configurable_site_url_used_in_emails() -> None:
    user = User.objects.create_user(
        email="2205014@kiit.ac.in",
        display_name="Kabir",
        password=STRONG_PASSWORD,
        is_email_verified=False,
    )
    with override_settings(SITE_URL="https://kademy.example.edu"):
        api = APIClient()
        api.post("/api/v1/auth/resend-verification/", {"email": user.email}, format="json")
        api.post("/api/v1/auth/password-reset/request/", {"email": user.email}, format="json")

    assert len(mail.outbox) == 2
    assert mail.outbox[0].body.count("https://kademy.example.edu/accounts/verify/?token=") == 1
    assert (
        mail.outbox[1].body.count("https://kademy.example.edu/accounts/reset-password/?token=") == 1
    )
    assert make_email_verification_token(user)


@pytest.mark.django_db
def test_throttling_per_identifier_across_ips_and_password_reset() -> None:
    api = APIClient()
    _create_verified_user(email="2205015@kiit.ac.in")

    # Different IPs targeting the same account identifier still trip the per-identifier limit.
    for idx in range(5):
        resp = api.post(
            "/api/v1/auth/login/",
            {"email": "2205015@kiit.ac.in", "password": "WrongPassword#1"},
            format="json",
            REMOTE_ADDR=f"10.0.0.{idx + 1}",
        )
        assert resp.status_code == 401
    blocked = api.post(
        "/api/v1/auth/login/",
        {"email": "2205015@kiit.ac.in", "password": STRONG_PASSWORD},
        format="json",
        REMOTE_ADDR="10.0.0.99",
    )
    assert blocked.status_code == 429

    cache.clear()
    for _ in range(3):
        resp = api.post(
            "/api/v1/auth/password-reset/request/",
            {"email": "2205015@kiit.ac.in"},
            format="json",
        )
        assert resp.status_code == 202
    blocked_reset = api.post(
        "/api/v1/auth/password-reset/request/",
        {"email": "2205015@kiit.ac.in"},
        format="json",
    )
    assert blocked_reset.status_code == 429


@pytest.mark.django_db
def test_password_reset_verifies_unverified_inbox() -> None:
    user = User.objects.create_user(
        email="2205016@kiit.ac.in",
        display_name="Zara",
        password=STRONG_PASSWORD,
        is_email_verified=False,
    )
    api = APIClient()
    api.post("/api/v1/auth/password-reset/request/", {"email": user.email}, format="json")
    token = _extract_token_from_email(mail.outbox[0].body)

    confirm = api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"token": token, "new_password": SECOND_PASSWORD},
        format="json",
    )
    assert confirm.status_code == 200
    user.refresh_from_db()
    assert user.is_email_verified is True


@pytest.mark.django_db
def test_superuser_can_view_accounts_admin(client: Client) -> None:
    admin_user = User.objects.create_superuser(
        email="admin@kiit.ac.in",
        display_name="Admin",
        password=STRONG_PASSWORD,
    )
    client.force_login(admin_user)
    resp = client.get("/admin/accounts/user/")
    assert resp.status_code == 200
    assert "admin@kiit.ac.in" in resp.content.decode("utf-8")
