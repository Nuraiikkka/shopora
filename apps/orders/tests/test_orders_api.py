from collections.abc import Callable
from typing import Any

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.models import Product
from apps.orders.models import Order, OrderStatus
from apps.orders.status import TRANSITIONS, can_transition
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=10)


@pytest.fixture
def order(place_order: Callable[..., Order], customer: User, phone: Product) -> Order:
    return place_order(customer, [(phone, 2)])


def login(client: APIClient, user: User) -> APIClient:
    client.force_authenticate(user)
    return client


def set_status(order: Order, status: str) -> None:
    Order.objects.filter(pk=order.pk).update(status=status)


# ---------- transition table ----------


def test_transition_table_has_no_way_back() -> None:
    for final in (
        OrderStatus.DELIVERED,
        OrderStatus.CANCELLED,
        OrderStatus.REFUNDED,
    ):
        assert TRANSITIONS[final] == frozenset()
    assert can_transition(OrderStatus.PENDING, OrderStatus.PAID)
    assert not can_transition(OrderStatus.PENDING, OrderStatus.SHIPPED)
    assert not can_transition(OrderStatus.PAID, OrderStatus.PENDING)
    assert not can_transition(OrderStatus.SHIPPED, OrderStatus.CANCELLED)


# ---------- list and visibility ----------


def test_customer_sees_only_own_orders(
    api_client: APIClient,
    create_user: Callable[..., User],
    place_order: Callable[..., Order],
    customer: User,
    phone: Product,
) -> None:
    other = create_user(email="other@example.com")
    mine = place_order(customer, [(phone, 1)])
    place_order(other, [(phone, 1)])

    response = login(api_client, customer).get(reverse("orders:list"))

    assert [row["id"] for row in response.data["results"]] == [mine.pk]
    assert response.data["results"][0]["items_count"] == 1


def test_seller_sees_orders_with_own_products_only(
    api_client: APIClient,
    other_seller: User,
    place_order: Callable[..., Order],
    make_product: Callable[..., Product],
    make_category: Callable[..., Any],
    customer: User,
    seller: User,
    phone: Product,
) -> None:
    foreign = make_product(other_seller, make_category("Toys"), "Toy", quantity=5)
    mine = place_order(customer, [(phone, 1)])
    place_order(customer, [(foreign, 1)])

    response = login(api_client, seller).get(reverse("orders:list"))

    assert [row["id"] for row in response.data["results"]] == [mine.pk]


def test_admin_sees_all_orders(
    api_client: APIClient,
    admin_user: User,
    place_order: Callable[..., Order],
    customer: User,
    phone: Product,
) -> None:
    place_order(customer, [(phone, 1)])
    place_order(customer, [(phone, 1)])
    response = login(api_client, admin_user).get(reverse("orders:list"))
    assert response.data["count"] == 2


def test_list_requires_login(api_client: APIClient) -> None:
    assert api_client.get(reverse("orders:list")).status_code == 401


def test_list_filters(
    api_client: APIClient,
    customer: User,
    place_order: Callable[..., Order],
    phone: Product,
) -> None:
    cheap = place_order(customer, [(phone, 1)])
    dear = place_order(customer, [(phone, 3)])
    set_status(dear, OrderStatus.PAID)
    client = login(api_client, customer)
    url = reverse("orders:list")

    paid = client.get(url, {"status": "paid"}).data["results"]
    assert [row["id"] for row in paid] == [dear.pk]
    big = client.get(url, {"min_total": "250"}).data["results"]
    assert [row["id"] for row in big] == [dear.pk]
    ordered = client.get(url, {"ordering": "total_amount"}).data["results"]
    assert [row["id"] for row in ordered] == [cheap.pk, dear.pk]


@pytest.mark.parametrize(
    "params",
    [
        {"status": "nonsense"},
        {"date_from": "2030-02-01", "date_to": "2030-01-01"},
        {"min_total": "10", "max_total": "5"},
        {"ordering": "user"},
    ],
)
def test_list_rejects_bad_filters(
    api_client: APIClient, customer: User, params: dict[str, str]
) -> None:
    response = login(api_client, customer).get(reverse("orders:list"), params)
    assert response.status_code == 400


def test_list_does_not_run_a_query_per_order(
    api_client: APIClient,
    customer: User,
    place_order: Callable[..., Order],
    phone: Product,
    django_assert_max_num_queries: Callable[..., Any],
) -> None:
    for _n in range(5):
        place_order(customer, [(phone, 1)])
    client = login(api_client, customer)
    with django_assert_max_num_queries(4):
        assert client.get(reverse("orders:list")).status_code == 200


# ---------- detail ----------


def test_detail_shows_items_and_history(
    api_client: APIClient, customer: User, order: Order
) -> None:
    response = login(api_client, customer).get(
        reverse("orders:detail", args=[order.pk])
    )
    assert response.status_code == 200
    assert response.data["customer_email"] == customer.email
    assert len(response.data["items"]) == 1
    assert len(response.data["history"]) == 1


def test_detail_of_a_foreign_order_is_hidden(
    api_client: APIClient,
    create_user: Callable[..., User],
    other_seller: User,
    order: Order,
) -> None:
    url = reverse("orders:detail", args=[order.pk])
    for user in (create_user(email="other@example.com"), other_seller):
        assert login(api_client, user).get(url).status_code == 404


def test_seller_of_the_goods_can_open_the_order(
    api_client: APIClient, seller: User, order: Order
) -> None:
    response = login(api_client, seller).get(reverse("orders:detail", args=[order.pk]))
    assert response.status_code == 200


# ---------- cancel ----------


def test_customer_cancels_pending_order_and_stock_comes_back(
    api_client: APIClient, customer: User, order: Order, phone: Product
) -> None:
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 8

    response = login(api_client, customer).post(
        reverse("orders:cancel", args=[order.pk]), {"comment": "changed my mind"}
    )

    assert response.status_code == 200
    assert response.data["status"] == OrderStatus.CANCELLED
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 10
    last = order.history.last()
    assert last is not None
    assert (last.to_status, last.comment) == (OrderStatus.CANCELLED, "changed my mind")


def test_cancel_twice_is_a_conflict_and_stock_returns_once(
    api_client: APIClient, customer: User, order: Order, phone: Product
) -> None:
    client = login(api_client, customer)
    url = reverse("orders:cancel", args=[order.pk])
    assert client.post(url).status_code == 200
    assert client.post(url).status_code == 409
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 10


def test_paid_order_cannot_be_cancelled_by_the_customer(
    api_client: APIClient, customer: User, order: Order
) -> None:
    set_status(order, OrderStatus.PAID)
    response = login(api_client, customer).post(
        reverse("orders:cancel", args=[order.pk])
    )
    assert response.status_code == 409


def test_seller_cannot_cancel(
    api_client: APIClient, seller: User, order: Order
) -> None:
    response = login(api_client, seller).post(reverse("orders:cancel", args=[order.pk]))
    assert response.status_code == 403


def test_cannot_cancel_a_foreign_order(
    api_client: APIClient, create_user: Callable[..., User], order: Order
) -> None:
    other = create_user(email="other@example.com")
    response = login(api_client, other).post(reverse("orders:cancel", args=[order.pk]))
    assert response.status_code == 404


def test_admin_can_cancel_a_pending_order(
    api_client: APIClient, admin_user: User, order: Order
) -> None:
    response = login(api_client, admin_user).post(
        reverse("orders:cancel", args=[order.pk])
    )
    assert response.status_code == 200


# ---------- fulfilment ----------


def test_seller_ships_and_delivers_a_paid_order(
    api_client: APIClient, seller: User, order: Order
) -> None:
    set_status(order, OrderStatus.PAID)
    client = login(api_client, seller)
    url = reverse("orders:status", args=[order.pk])

    assert client.post(url, {"status": "shipped"}).status_code == 200
    assert client.post(url, {"status": "delivered"}).status_code == 200

    order.refresh_from_db()
    assert order.status == OrderStatus.DELIVERED
    assert order.history.count() == 3


def test_unpaid_order_cannot_be_shipped(
    api_client: APIClient, seller: User, order: Order
) -> None:
    response = login(api_client, seller).post(
        reverse("orders:status", args=[order.pk]), {"status": "shipped"}
    )
    assert response.status_code == 409
    order.refresh_from_db()
    assert order.status == OrderStatus.PENDING


def test_delivered_order_is_final(
    api_client: APIClient, admin_user: User, order: Order
) -> None:
    set_status(order, OrderStatus.DELIVERED)
    client = login(api_client, admin_user)
    assert (
        client.post(
            reverse("orders:status", args=[order.pk]), {"status": "shipped"}
        ).status_code
        == 409
    )
    assert client.post(reverse("orders:cancel", args=[order.pk])).status_code == 409


@pytest.mark.parametrize("target", ["paid", "refunded", "pending", "bogus"])
def test_staff_cannot_set_payment_driven_statuses(
    api_client: APIClient, admin_user: User, order: Order, target: str
) -> None:
    response = login(api_client, admin_user).post(
        reverse("orders:status", args=[order.pk]), {"status": target}
    )
    assert response.status_code == 400


def test_customer_cannot_change_status(
    api_client: APIClient, customer: User, order: Order
) -> None:
    set_status(order, OrderStatus.PAID)
    response = login(api_client, customer).post(
        reverse("orders:status", args=[order.pk]), {"status": "shipped"}
    )
    assert response.status_code == 403


def test_other_seller_cannot_touch_the_order(
    api_client: APIClient, other_seller: User, order: Order
) -> None:
    set_status(order, OrderStatus.PAID)
    response = login(api_client, other_seller).post(
        reverse("orders:status", args=[order.pk]), {"status": "shipped"}
    )
    assert response.status_code == 404
