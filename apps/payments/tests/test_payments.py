from collections.abc import Callable
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.models import Product
from apps.orders.models import Order, OrderStatus
from apps.payments.models import Payment, PaymentStatus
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


def pay(client: APIClient, order: Order, **data: str) -> Any:
    return client.post(reverse("payments:pay", args=[order.pk]), data, format="json")


# ---------- paying ----------


def test_successful_payment_marks_order_paid(
    api_client: APIClient, customer: User, order: Order
) -> None:
    response = pay(login(api_client, customer), order)

    assert response.status_code == 201
    assert response.data["status"] == PaymentStatus.SUCCEEDED
    order.refresh_from_db()
    assert order.status == OrderStatus.PAID
    payment = Payment.objects.get()
    assert payment.amount == order.total_amount
    assert order.history.last().to_status == OrderStatus.PAID  # type: ignore[union-attr]


def test_failed_payment_keeps_order_pending_and_can_be_retried(
    api_client: APIClient, customer: User, order: Order
) -> None:
    client = login(api_client, customer)

    failed = pay(client, order, simulate="fail")

    assert failed.status_code == 402
    assert failed.data["status"] == PaymentStatus.FAILED
    order.refresh_from_db()
    assert order.status == OrderStatus.PENDING
    assert pay(client, order).status_code == 201
    assert Payment.objects.count() == 2


def test_order_cannot_be_paid_twice(
    api_client: APIClient, customer: User, order: Order
) -> None:
    client = login(api_client, customer)
    assert pay(client, order).status_code == 201
    assert pay(client, order).status_code == 409
    assert Payment.objects.filter(status=PaymentStatus.SUCCEEDED).count() == 1


def test_cancelled_order_cannot_be_paid(
    api_client: APIClient, customer: User, order: Order
) -> None:
    client = login(api_client, customer)
    client.post(reverse("orders:cancel", args=[order.pk]))
    assert pay(client, order).status_code == 409


def test_cannot_pay_a_foreign_order(
    api_client: APIClient, create_user: Callable[..., User], order: Order
) -> None:
    other = create_user(email="other@example.com")
    assert pay(login(api_client, other), order).status_code == 404


def test_only_customers_pay(
    api_client: APIClient, seller: User, admin_user: User, order: Order
) -> None:
    for user in (seller, admin_user):
        assert pay(login(api_client, user), order).status_code == 403


def test_pay_requires_login(api_client: APIClient, order: Order) -> None:
    assert pay(api_client, order).status_code == 401


def test_unknown_simulate_value_is_rejected(
    api_client: APIClient, customer: User, order: Order
) -> None:
    assert pay(login(api_client, customer), order, simulate="x").status_code == 400


def test_database_allows_only_one_succeeded_payment_per_order(order: Order) -> None:
    Payment.objects.create(
        order=order, amount=order.total_amount, status=PaymentStatus.SUCCEEDED
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        Payment.objects.create(
            order=order, amount=order.total_amount, status=PaymentStatus.SUCCEEDED
        )


# ---------- refund ----------


def test_admin_refund_returns_money_and_goods(
    api_client: APIClient,
    customer: User,
    admin_user: User,
    order: Order,
    phone: Product,
) -> None:
    payment_id = pay(login(api_client, customer), order).data["id"]

    response = login(api_client, admin_user).post(
        reverse("payments:refund", args=[payment_id])
    )

    assert response.status_code == 200
    assert response.data["status"] == PaymentStatus.REFUNDED
    order.refresh_from_db()
    assert order.status == OrderStatus.REFUNDED
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 10


def test_refund_twice_is_a_conflict(
    api_client: APIClient, customer: User, admin_user: User, order: Order
) -> None:
    payment_id = pay(login(api_client, customer), order).data["id"]
    client = login(api_client, admin_user)
    url = reverse("payments:refund", args=[payment_id])
    assert client.post(url).status_code == 200
    assert client.post(url).status_code == 409


def test_shipped_order_cannot_be_refunded(
    api_client: APIClient, customer: User, admin_user: User, order: Order
) -> None:
    payment_id = pay(login(api_client, customer), order).data["id"]
    Order.objects.filter(pk=order.pk).update(status=OrderStatus.SHIPPED)
    response = login(api_client, admin_user).post(
        reverse("payments:refund", args=[payment_id])
    )
    assert response.status_code == 409
    assert Payment.objects.get(pk=payment_id).status == PaymentStatus.SUCCEEDED


def test_only_admin_refunds(
    api_client: APIClient, customer: User, seller: User, order: Order
) -> None:
    payment_id = pay(login(api_client, customer), order).data["id"]
    url = reverse("payments:refund", args=[payment_id])
    assert login(api_client, customer).post(url).status_code == 403
    assert login(api_client, seller).post(url).status_code == 403


# ---------- history ----------


def test_users_see_only_their_payments(
    api_client: APIClient,
    create_user: Callable[..., User],
    admin_user: User,
    customer: User,
    order: Order,
) -> None:
    payment_id = pay(login(api_client, customer), order).data["id"]
    other = create_user(email="other@example.com")
    list_url = reverse("payments:list")
    detail_url = reverse("payments:detail", args=[payment_id])

    assert login(api_client, customer).get(list_url).data["count"] == 1
    assert login(api_client, other).get(list_url).data["count"] == 0
    assert login(api_client, other).get(detail_url).status_code == 404
    assert login(api_client, admin_user).get(list_url).data["count"] == 1


def test_payment_list_filters_by_status(
    api_client: APIClient, customer: User, order: Order
) -> None:
    client = login(api_client, customer)
    pay(client, order, simulate="fail")
    pay(client, order)
    url = reverse("payments:list")
    assert client.get(url, {"status": "failed"}).data["count"] == 1
    assert client.get(url, {"status": "bogus"}).status_code == 400
