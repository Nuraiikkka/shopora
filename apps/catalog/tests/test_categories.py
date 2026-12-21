from collections.abc import Callable

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product
from apps.users.models import User

pytestmark = pytest.mark.django_db


def test_list_is_public_and_hides_inactive(
    api_client: APIClient, make_category: Callable[..., Category]
) -> None:
    make_category("Phones")
    make_category("Hidden", is_active=False)
    response = api_client.get(reverse("catalog:category-list"))
    assert response.status_code == 200
    assert [c["name"] for c in response.data["results"]] == ["Phones"]


def test_list_filters_by_parent_and_search(
    api_client: APIClient, make_category: Callable[..., Category]
) -> None:
    root = make_category("Electronics")
    make_category("Phones", parent=root)
    make_category("Books")
    url = reverse("catalog:category-list")
    assert api_client.get(url, {"parent": "root"}).data["count"] == 2
    assert api_client.get(url, {"parent": root.pk}).data["count"] == 1
    assert api_client.get(url, {"search": "book"}).data["count"] == 1
    assert api_client.get(url, {"parent": "abc"}).status_code == 400


def test_detail_shows_children(
    api_client: APIClient, make_category: Callable[..., Category]
) -> None:
    root = make_category("Electronics")
    make_category("Phones", parent=root)
    response = api_client.get(reverse("catalog:category-detail", args=[root.pk]))
    assert [c["name"] for c in response.data["children"]] == ["Phones"]


def test_only_admin_can_create(
    api_client: APIClient, admin_user: User, seller: User, customer: User
) -> None:
    url = reverse("catalog:category-create")
    assert api_client.post(url, {"name": "A"}).status_code == 401
    for user in (customer, seller):
        api_client.force_authenticate(user)
        assert api_client.post(url, {"name": "A"}).status_code == 403
    api_client.force_authenticate(admin_user)
    response = api_client.post(url, {"name": "Garden"}, format="json")
    assert response.status_code == 201
    assert response.data["slug"] == "garden"
    assert api_client.post(url, {"name": "garden"}, format="json").status_code == 400


def test_category_cannot_move_inside_its_child(
    api_client: APIClient, admin_user: User, make_category: Callable[..., Category]
) -> None:
    root = make_category("Electronics")
    child = make_category("Phones", parent=root)
    api_client.force_authenticate(admin_user)
    response = api_client.patch(
        reverse("catalog:category-update", args=[root.pk]),
        {"parent": child.pk},
        format="json",
    )
    assert response.status_code == 400


def test_delete_blocked_when_category_has_products(
    api_client: APIClient,
    admin_user: User,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    used = make_category("Used")
    make_product(seller, used)
    empty = make_category("Empty")
    api_client.force_authenticate(admin_user)
    assert (
        api_client.delete(
            reverse("catalog:category-delete", args=[used.pk])
        ).status_code
        == 409
    )
    assert (
        api_client.delete(
            reverse("catalog:category-delete", args=[empty.pk])
        ).status_code
        == 204
    )
