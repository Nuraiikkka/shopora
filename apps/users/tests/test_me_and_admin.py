from collections.abc import Callable

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import Role, User

pytestmark = pytest.mark.django_db


def test_me_requires_auth(api_client: APIClient) -> None:
    assert api_client.get(reverse("users:me")).status_code == 401


def test_update_me_changes_user_and_profile(auth_client: APIClient) -> None:
    response = auth_client.patch(
        reverse("users:me-update"),
        {"first_name": "Dana", "phone": "+77001234567", "language": "kk"},
        format="json",
    )
    assert response.status_code == 200
    me = auth_client.get(reverse("users:me")).data
    assert me["first_name"] == "Dana"
    assert me["profile"]["phone"] == "+77001234567"
    assert me["profile"]["language"] == "kk"


def test_update_me_rejects_bad_phone(auth_client: APIClient) -> None:
    response = auth_client.patch(
        reverse("users:me-update"), {"phone": "abc"}, format="json"
    )
    assert response.status_code == 400


def test_user_list_forbidden_for_customer_and_seller(
    api_client: APIClient, create_user: Callable[..., User]
) -> None:
    for role in (Role.CUSTOMER, Role.SELLER):
        api_client.force_authenticate(
            create_user(email=f"{role}@example.com", role=role)
        )
        assert api_client.get(reverse("users:list")).status_code == 403


def test_user_list_filters_search_and_paginates(
    api_client: APIClient, create_user: Callable[..., User]
) -> None:
    admin = create_user(email="admin@example.com", role=Role.ADMIN)
    create_user(email="s1@example.com", role=Role.SELLER)
    create_user(email="c1@example.com")
    api_client.force_authenticate(admin)
    url = reverse("users:list")

    everyone = api_client.get(url)
    assert everyone.status_code == 200
    assert everyone.data["count"] == 3
    assert {"count", "page", "total_pages", "next", "previous", "results"} <= set(
        everyone.data
    )

    sellers = api_client.get(url, {"role": "seller"})
    assert [u["email"] for u in sellers.data["results"]] == ["s1@example.com"]

    found = api_client.get(url, {"search": "c1"})
    assert found.data["count"] == 1

    ordered = api_client.get(url, {"ordering": "email"})
    emails = [u["email"] for u in ordered.data["results"]]
    assert emails == sorted(emails)

    small = api_client.get(url, {"page_size": 2})
    assert len(small.data["results"]) == 2 and small.data["next"]


def test_user_list_rejects_invalid_filter(
    api_client: APIClient, create_user: Callable[..., User]
) -> None:
    api_client.force_authenticate(create_user(email="a@example.com", role=Role.ADMIN))
    assert api_client.get(reverse("users:list"), {"role": "boss"}).status_code == 400
