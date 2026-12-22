from collections.abc import Callable
from typing import Any

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import translation
from rest_framework.request import Request
from rest_framework.test import APIClient, APIRequestFactory

from apps.users.authentication import RedisJWTAuthentication
from apps.users.language import get_user_language
from apps.users.models import User
from conftest import PASSWORD

pytestmark = pytest.mark.django_db


@pytest.fixture
def tokens(api_client: APIClient, customer: User) -> dict[str, str]:
    response = api_client.post(
        reverse("users:login"), {"email": customer.email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"access": response.data["access"], "refresh": response.data["refresh"]}


def as_bearer(access: str) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return client


def logout(tokens: dict[str, str]) -> Any:
    return as_bearer(tokens["access"]).post(
        reverse("users:logout"), {"refresh": tokens["refresh"]}
    )


def test_logout_kills_both_tokens(tokens: dict[str, str]) -> None:
    assert logout(tokens).status_code == 204

    assert as_bearer(tokens["access"]).get(reverse("users:me")).status_code == 401
    refreshed = APIClient().post(
        reverse("users:token-refresh"), {"refresh": tokens["refresh"]}
    )
    assert refreshed.status_code == 401


def test_logout_is_stored_in_the_cache_not_the_database(
    tokens: dict[str, str],
) -> None:
    logout(tokens)
    from rest_framework_simplejwt.tokens import RefreshToken

    jti = RefreshToken(tokens["refresh"])["jti"]
    assert cache.get(f"jwt:blacklist:{jti}") == 1


def test_refresh_rotates_and_the_old_token_dies(tokens: dict[str, str]) -> None:
    client = APIClient()
    url = reverse("users:token-refresh")

    first = client.post(url, {"refresh": tokens["refresh"]})
    assert first.status_code == 200
    assert first.data["refresh"] != tokens["refresh"]

    assert client.post(url, {"refresh": tokens["refresh"]}).status_code == 401
    assert client.post(url, {"refresh": first.data["refresh"]}).status_code == 200


def test_new_access_token_works(tokens: dict[str, str]) -> None:
    refreshed = APIClient().post(
        reverse("users:token-refresh"), {"refresh": tokens["refresh"]}
    )
    assert (
        as_bearer(refreshed.data["access"]).get(reverse("users:me")).status_code == 200
    )


def test_password_change_kills_every_old_token(
    tokens: dict[str, str], customer: User
) -> None:
    client = as_bearer(tokens["access"])
    response = client.post(
        reverse("users:change-password"),
        {"old_password": PASSWORD, "new_password": "An0ther-pass-456"},
    )
    assert response.status_code == 200

    assert client.get(reverse("users:me")).status_code == 401
    refreshed = APIClient().post(
        reverse("users:token-refresh"), {"refresh": tokens["refresh"]}
    )
    assert refreshed.status_code == 401
    relogin = APIClient().post(
        reverse("users:login"),
        {"email": customer.email, "password": "An0ther-pass-456"},
    )
    assert as_bearer(relogin.data["access"]).get(reverse("users:me")).status_code == 200


def test_logout_of_one_device_keeps_the_other(
    customer: User, tokens: dict[str, str]
) -> None:
    other = APIClient().post(
        reverse("users:login"), {"email": customer.email, "password": PASSWORD}
    )
    logout(tokens)
    assert as_bearer(other.data["access"]).get(reverse("users:me")).status_code == 200


def test_garbage_refresh_on_logout_is_a_validation_error(
    tokens: dict[str, str],
) -> None:
    response = as_bearer(tokens["access"]).post(
        reverse("users:logout"), {"refresh": "nonsense"}
    )
    assert response.status_code == 400


# ---------- language ----------


def test_language_is_cached_and_follows_profile_updates(
    tokens: dict[str, str],
    customer: User,
    django_assert_num_queries: Callable[..., Any],
) -> None:
    client = as_bearer(tokens["access"])
    assert get_user_language(customer.pk) == "en"

    response = client.patch(reverse("users:me-update"), {"language": "kk"})
    assert response.status_code == 200
    assert cache.get(f"user:language:{customer.pk}") == "kk"
    with django_assert_num_queries(0):
        assert get_user_language(customer.pk) == "kk"


def test_request_is_served_in_the_users_language(
    tokens: dict[str, str], customer: User
) -> None:
    customer.profile.language = "ru"
    customer.profile.save()
    translation.activate("en")

    request = APIRequestFactory().get(
        "/", HTTP_AUTHORIZATION=f"Bearer {tokens['access']}"
    )
    result = RedisJWTAuthentication().authenticate(Request(request))

    assert result is not None
    assert translation.get_language() == "ru"


def test_unknown_cached_language_is_ignored(
    tokens: dict[str, str], customer: User
) -> None:
    cache.set(f"user:language:{customer.pk}", "xx")
    translation.activate("en")
    assert as_bearer(tokens["access"]).get(reverse("users:me")).status_code == 200
    assert translation.get_language() == "en"
