from collections.abc import Callable
from typing import Any

import pytest
from django.core import mail
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import Profile, User

PASSWORD = "Str0ng-pass-123"

pytestmark = pytest.mark.django_db


def register(client: APIClient, email: str = "new@example.com", **extra: Any) -> Any:
    payload = {
        "email": email,
        "password": PASSWORD,
        "password_confirm": PASSWORD,
        "first_name": "Aida",
        **extra,
    }
    return client.post(reverse("users:register"), payload, format="json")


def last_code() -> str:
    return mail.outbox[-1].body.split("code is ")[1][:6]


def test_register_creates_user_profile_and_sends_code(
    api_client: APIClient, django_capture_on_commit_callbacks: Callable[..., Any]
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        response = register(api_client, email="New@Example.com")
    assert response.status_code == 201
    user = User.objects.get(email="new@example.com")
    assert not user.is_email_verified
    assert Profile.objects.filter(user=user).exists()
    assert len(mail.outbox) == 1
    assert "password" not in response.data


def test_register_rejects_admin_role(api_client: APIClient) -> None:
    assert register(api_client, role="admin").status_code == 400


def test_register_rejects_weak_and_mismatched_password(api_client: APIClient) -> None:
    payload = {"email": "a@example.com", "password": "123", "password_confirm": "124"}
    response = api_client.post(reverse("users:register"), payload, format="json")
    assert response.status_code == 400


def test_register_duplicate_email(
    api_client: APIClient, create_user: Callable[..., User]
) -> None:
    create_user(email="dup@example.com")
    assert register(api_client, email="DUP@example.com").status_code == 400


def test_login_requires_verified_email(
    api_client: APIClient, create_user: Callable[..., User]
) -> None:
    create_user(email="v@example.com", verified=False)
    response = api_client.post(
        reverse("users:login"), {"email": "v@example.com", "password": PASSWORD}
    )
    assert response.status_code == 401


def test_full_flow_register_verify_login_logout(
    api_client: APIClient, django_capture_on_commit_callbacks: Callable[..., Any]
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        register(api_client)
    verify = api_client.post(
        reverse("users:verify-email"),
        {"email": "new@example.com", "code": last_code()},
    )
    assert verify.status_code == 200

    login = api_client.post(
        reverse("users:login"), {"email": "new@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200
    access, refresh = login.data["access"], login.data["refresh"]

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    assert api_client.get(reverse("users:me")).data["email"] == "new@example.com"

    logout = api_client.post(reverse("users:logout"), {"refresh": refresh})
    assert logout.status_code == 204

    api_client.credentials()
    again = api_client.post(reverse("users:token-refresh"), {"refresh": refresh})
    assert again.status_code == 401


def test_wrong_code_is_rejected(
    api_client: APIClient, django_capture_on_commit_callbacks: Callable[..., Any]
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        register(api_client)
    response = api_client.post(
        reverse("users:verify-email"), {"email": "new@example.com", "code": "000000"}
    )
    assert response.status_code == 400
    assert not User.objects.get(email="new@example.com").is_email_verified


def test_code_is_blocked_after_too_many_attempts(
    api_client: APIClient, django_capture_on_commit_callbacks: Callable[..., Any]
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        register(api_client)
    real = last_code()
    url = reverse("users:verify-email")
    for _ in range(5):
        api_client.post(url, {"email": "new@example.com", "code": "000000"})
    response = api_client.post(url, {"email": "new@example.com", "code": real})
    assert response.status_code == 400


def test_resend_has_cooldown(
    api_client: APIClient, django_capture_on_commit_callbacks: Callable[..., Any]
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        register(api_client)
    response = api_client.post(
        reverse("users:resend-otp"), {"email": "new@example.com"}
    )
    assert response.status_code == 429


def test_change_password_blacklists_old_refresh_tokens(
    api_client: APIClient, create_user: Callable[..., User]
) -> None:
    create_user(email="p@example.com")
    login = api_client.post(
        reverse("users:login"), {"email": "p@example.com", "password": PASSWORD}
    )
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    new_password = "An0ther-pass-456"
    response = api_client.post(
        reverse("users:change-password"),
        {"old_password": PASSWORD, "new_password": new_password},
    )
    assert response.status_code == 200
    api_client.credentials()
    refreshed = api_client.post(
        reverse("users:token-refresh"), {"refresh": login.data["refresh"]}
    )
    assert refreshed.status_code == 401
    relogin = api_client.post(
        reverse("users:login"), {"email": "p@example.com", "password": new_password}
    )
    assert relogin.status_code == 200
