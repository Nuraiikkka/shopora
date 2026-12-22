from typing import Any

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from apps.users.models import User
from conftest import PASSWORD

pytestmark = pytest.mark.django_db


@pytest.fixture
def tight_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    rates = {
        **SimpleRateThrottle.THROTTLE_RATES,
        "login": "3/min",
        "anon": "5/min",
        "checkout": "2/min",
    }
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", rates)


def login(client: APIClient, password: str = "wrong") -> Any:
    return client.post(
        reverse("users:login"), {"email": "a@example.com", "password": password}
    )


def test_login_is_limited_and_answers_429_with_retry_after(
    api_client: APIClient, tight_limits: None
) -> None:
    statuses = [login(api_client).status_code for _n in range(3)]
    assert statuses == [401, 401, 401]

    blocked = login(api_client)

    assert blocked.status_code == 429
    assert int(blocked["Retry-After"]) > 0


def test_limit_counts_even_correct_passwords(
    api_client: APIClient, create_user: Any, tight_limits: None
) -> None:
    create_user(email="a@example.com")
    for _n in range(3):
        assert login(api_client, PASSWORD).status_code == 200
    assert login(api_client, PASSWORD).status_code == 429


def test_each_scope_has_its_own_counter(
    api_client: APIClient, customer: User, tight_limits: None
) -> None:
    for _n in range(3):
        login(api_client)
    assert login(api_client).status_code == 429
    api_client.force_authenticate(customer)
    assert api_client.get(reverse("orders:list")).status_code == 200


def test_checkout_has_a_limit(
    api_client: APIClient, customer: User, tight_limits: None
) -> None:
    api_client.force_authenticate(customer)
    url = reverse("orders:checkout")
    assert [api_client.post(url, {}).status_code for _n in range(2)] == [400, 400]
    assert api_client.post(url, {}).status_code == 429


def test_anonymous_traffic_has_a_global_limit(
    api_client: APIClient, tight_limits: None
) -> None:
    url = reverse("catalog:category-list")
    assert all(api_client.get(url).status_code == 200 for _n in range(5))
    assert api_client.get(url).status_code == 429
