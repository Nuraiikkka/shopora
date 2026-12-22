from collections.abc import Callable
from typing import Any

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product, Stock
from apps.core.cache import bump_namespace, namespace_version
from apps.orders.models import Order, OrderStatus
from apps.reviews.models import Review
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def cache_on(settings: Any) -> None:
    settings.RESPONSE_CACHE_ENABLED = True


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=5)


def header(response: Any) -> str:
    return response["X-Cache"]


def test_second_request_is_served_from_cache(
    api_client: APIClient, phone: Product
) -> None:
    url = reverse("catalog:product-list")
    first = api_client.get(url)
    second = api_client.get(url)
    assert (header(first), header(second)) == ("MISS", "HIT")
    assert first.data == second.data


def test_cache_hit_does_not_touch_the_database(
    api_client: APIClient,
    phone: Product,
    django_assert_num_queries: Callable[..., Any],
) -> None:
    url = reverse("catalog:product-detail", args=[phone.pk])
    api_client.get(url)
    with django_assert_num_queries(0):
        assert header(api_client.get(url)) == "HIT"


def test_every_query_string_has_its_own_entry(
    api_client: APIClient, phone: Product
) -> None:
    url = reverse("catalog:product-list")
    api_client.get(url, {"ordering": "price"})
    assert header(api_client.get(url, {"ordering": "-price"})) == "MISS"
    assert header(api_client.get(url, {"ordering": "price"})) == "HIT"


def test_errors_are_not_cached(api_client: APIClient) -> None:
    url = reverse("catalog:product-list")
    assert api_client.get(url, {"ordering": "bogus"}).status_code == 400
    assert api_client.get(url, {"ordering": "bogus"}).status_code == 400
    assert (
        api_client.get(reverse("catalog:product-detail", args=[999])).status_code == 404
    )


def test_other_methods_are_not_cached(
    api_client: APIClient, admin_user: User, make_category: Callable[..., Any]
) -> None:
    api_client.force_authenticate(admin_user)
    response = api_client.post(reverse("catalog:category-create"), {"name": "Toys"})
    assert response.status_code == 201
    assert "X-Cache" not in response


def test_new_product_is_visible_after_commit(
    api_client: APIClient,
    phone: Product,
    seller: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    url = reverse("catalog:product-list")
    assert api_client.get(url).data["count"] == 1

    with django_capture_on_commit_callbacks(execute=True):
        Product.objects.create(
            seller=seller, category=phone.category, name="Tablet", price=10
        )

    after = api_client.get(url)
    assert header(after) == "MISS"
    assert after.data["count"] == 2


def test_stock_change_invalidates_the_cache(
    api_client: APIClient,
    phone: Product,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    url = reverse("catalog:product-detail", args=[phone.pk])
    api_client.get(url)
    with django_capture_on_commit_callbacks(execute=True):
        Stock.objects.filter(product=phone).first().save()  # type: ignore[union-attr]
    assert header(api_client.get(url)) == "MISS"


def test_price_change_is_not_served_stale(
    api_client: APIClient,
    phone: Product,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    url = reverse("catalog:product-detail", args=[phone.pk])
    assert api_client.get(url).data["price"] == "100.00"
    with django_capture_on_commit_callbacks(execute=True):
        phone.price = 55
        phone.save()
    assert api_client.get(url).data["price"] == "55.00"


def test_cancelled_order_returns_stock_and_invalidates(
    api_client: APIClient,
    customer: User,
    phone: Product,
    place_order: Callable[..., Order],
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        order = place_order(customer, [(phone, 2)])
    url = reverse("catalog:product-detail", args=[phone.pk])
    assert api_client.get(url).data["stock"]["quantity"] == 3

    from apps.orders.services import apply_transition

    with django_capture_on_commit_callbacks(execute=True):
        apply_transition(order.pk, OrderStatus.CANCELLED, actor=customer)

    assert api_client.get(url).data["stock"]["quantity"] == 5


def test_rollback_does_not_invalidate(api_client: APIClient, phone: Product) -> None:
    url = reverse("catalog:product-list")
    api_client.get(url)
    version = namespace_version("catalog")
    phone.save()  # on_commit callback never runs inside the test transaction
    assert namespace_version("catalog") == version
    assert header(api_client.get(url)) == "HIT"


def test_rating_summary_follows_new_reviews(
    api_client: APIClient,
    customer: User,
    phone: Product,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    url = reverse("reviews:rating", args=[phone.pk])
    assert api_client.get(url).data["count"] == 0
    assert header(api_client.get(url)) == "HIT"
    with django_capture_on_commit_callbacks(execute=True):
        Review.objects.create(user=customer, product=phone, rating=5)
    fresh = api_client.get(url)
    assert header(fresh) == "MISS"
    assert fresh.data["count"] == 1


def test_bump_changes_the_version() -> None:
    before = namespace_version("demo")
    bump_namespace("demo")
    assert namespace_version("demo") == before + 1
