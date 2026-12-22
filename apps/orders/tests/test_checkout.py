import threading
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core import mail
from django.db import connection
from django.urls import reverse
from rest_framework.test import APIClient

from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product
from apps.orders.models import Order, OrderStatus
from apps.orders.services import create_order_from_cart
from apps.users.models import User
from conftest import SHIPPING

pytestmark = pytest.mark.django_db


@pytest.fixture
def category(make_category: Callable[..., Category]) -> Category:
    return make_category()


@pytest.fixture
def phone(
    seller: User, category: Category, make_product: Callable[..., Product]
) -> Product:
    return make_product(seller, category, "Phone", "100.00", quantity=5)


@pytest.fixture
def case(
    seller: User, category: Category, make_product: Callable[..., Product]
) -> Product:
    return make_product(seller, category, "Case", "10.50", quantity=3)


@pytest.fixture
def customer_client(api_client: APIClient, customer: User) -> APIClient:
    api_client.force_authenticate(customer)
    return api_client


def put_in_cart(user: User, product: Product, quantity: int) -> None:
    cart, _created = Cart.objects.get_or_create(user=user)
    CartItem.objects.create(cart=cart, product=product, quantity=quantity)


def checkout(client: APIClient, **extra: Any) -> Any:
    return client.post(reverse("orders:checkout"), {**SHIPPING, **extra}, format="json")


# ---------- access and validation ----------


def test_checkout_requires_login(api_client: APIClient) -> None:
    assert checkout(api_client).status_code == 401


def test_only_customers_check_out(
    api_client: APIClient, seller: User, admin_user: User
) -> None:
    for user in (seller, admin_user):
        api_client.force_authenticate(user)
        assert checkout(api_client).status_code == 403


def test_empty_cart_cannot_be_ordered(customer_client: APIClient) -> None:
    response = checkout(customer_client)
    assert response.status_code == 400
    assert "cart" in response.data


def test_shipping_fields_are_required(
    customer_client: APIClient, customer: User, phone: Product
) -> None:
    put_in_cart(customer, phone, 1)
    response = customer_client.post(reverse("orders:checkout"), {}, format="json")
    assert response.status_code == 400
    assert {"shipping_name", "shipping_phone", "shipping_city"} <= set(response.data)
    assert Order.objects.count() == 0


# ---------- the happy path ----------


def test_checkout_creates_order_and_moves_goods(
    customer_client: APIClient, customer: User, phone: Product, case: Product
) -> None:
    put_in_cart(customer, phone, 2)
    put_in_cart(customer, case, 1)

    response = checkout(customer_client, note="Call me")

    assert response.status_code == 201
    assert response.data["status"] == OrderStatus.PENDING
    assert Decimal(response.data["total_amount"]) == Decimal("210.50")
    assert len(response.data["items"]) == 2
    order = Order.objects.get(pk=response.data["id"])
    assert order.user == customer
    assert order.items.count() == 2
    phone.stock.refresh_from_db()
    case.stock.refresh_from_db()
    assert (phone.stock.quantity, case.stock.quantity) == (3, 2)
    assert not CartItem.objects.filter(cart__user=customer).exists()
    history = order.history.get()
    assert (history.from_status, history.to_status) == ("", OrderStatus.PENDING)


def test_order_keeps_the_price_from_checkout_time(
    customer_client: APIClient, customer: User, phone: Product
) -> None:
    put_in_cart(customer, phone, 1)
    order_id = checkout(customer_client).data["id"]

    phone.price = Decimal("999.00")
    phone.name = "Renamed"
    phone.save()

    item = Order.objects.get(pk=order_id).items.get()
    assert item.unit_price == Decimal("100.00")
    assert item.product_name == "Phone"
    assert Order.objects.get(pk=order_id).total_amount == Decimal("100.00")


def test_price_is_read_from_product_not_from_cart(
    customer_client: APIClient, customer: User, phone: Product
) -> None:
    put_in_cart(customer, phone, 1)
    phone.price = Decimal("120.00")
    phone.save()
    response = checkout(customer_client)
    assert Decimal(response.data["total_amount"]) == Decimal("120.00")


def test_confirmation_email_is_sent_after_commit(
    customer_client: APIClient,
    customer: User,
    phone: Product,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    put_in_cart(customer, phone, 1)
    with django_capture_on_commit_callbacks(execute=True):
        checkout(customer_client)
    to_customer = [m for m in mail.outbox if m.to == [customer.email]]
    assert len(to_customer) == 1
    assert "waiting for payment" in to_customer[0].body
    # the seller is told about the new order and about the low stock
    assert len(mail.outbox) == 3


# ---------- failures roll everything back ----------


def test_not_enough_stock_returns_conflict_and_changes_nothing(
    customer_client: APIClient, customer: User, phone: Product
) -> None:
    put_in_cart(customer, phone, 2)
    phone.stock.quantity = 1
    phone.stock.save()

    response = checkout(customer_client)

    assert response.status_code == 409
    problem = response.data["items"][0]
    assert problem["reason"] == "not_enough_stock"
    assert int(problem["available"]) == 1
    assert Order.objects.count() == 0
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 1
    assert CartItem.objects.filter(cart__user=customer).count() == 1


def test_one_bad_line_means_no_line_is_taken(
    customer_client: APIClient, customer: User, phone: Product, case: Product
) -> None:
    put_in_cart(customer, phone, 2)
    put_in_cart(customer, case, 3)
    case.stock.quantity = 0
    case.stock.save()

    assert checkout(customer_client).status_code == 409

    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 5
    assert Order.objects.count() == 0


def test_deactivated_product_blocks_checkout(
    customer_client: APIClient, customer: User, phone: Product
) -> None:
    put_in_cart(customer, phone, 1)
    phone.is_active = False
    phone.save()
    response = checkout(customer_client)
    assert response.status_code == 409
    assert response.data["items"][0]["reason"] == "unavailable"


def test_failed_checkout_sends_no_email(
    customer_client: APIClient,
    customer: User,
    phone: Product,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    put_in_cart(customer, phone, 9)
    with django_capture_on_commit_callbacks(execute=True):
        assert checkout(customer_client).status_code == 409
    assert mail.outbox == []


def test_checkout_uses_only_the_own_cart(
    customer_client: APIClient,
    create_user: Callable[..., User],
    customer: User,
    phone: Product,
) -> None:
    other = create_user(email="other@example.com")
    put_in_cart(other, phone, 1)
    assert checkout(customer_client).status_code == 400
    assert CartItem.objects.filter(cart__user=other).count() == 1


# ---------- concurrency ----------


@pytest.mark.django_db(transaction=True)
def test_two_buyers_cannot_take_the_last_item(
    create_user: Callable[..., User],
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category(), "Last one", "50.00", quantity=1)
    buyers = [create_user(email=f"buyer{n}@example.com") for n in range(2)]
    for buyer in buyers:
        put_in_cart(buyer, product, 1)

    barrier = threading.Barrier(len(buyers))
    results: list[str] = []

    def run(buyer: User) -> None:
        try:
            barrier.wait()
            create_order_from_cart(buyer, dict(SHIPPING))
            results.append("ok")
        except Exception as error:  # noqa: BLE001
            results.append(type(error).__name__)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(buyer,)) for buyer in buyers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["ConflictError", "ok"]
    product.stock.refresh_from_db()
    assert product.stock.quantity == 0
    assert Order.objects.count() == 1


# ---------- Redis locks around checkout ----------


def test_checkout_asks_for_user_and_product_locks(
    customer_client: APIClient,
    customer: User,
    phone: Product,
    case: Product,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    taken: list[list[str]] = []
    from contextlib import nullcontext

    from apps.orders import services

    monkeypatch.setattr(
        services, "multi_lock", lambda names: taken.append(names) or nullcontext()
    )
    put_in_cart(customer, phone, 1)
    put_in_cart(customer, case, 1)

    assert checkout(customer_client).status_code == 201
    assert taken == [
        [f"checkout:user:{customer.pk}", f"stock:{phone.pk}", f"stock:{case.pk}"]
    ]


def test_busy_product_lock_gives_conflict_and_changes_nothing(
    customer_client: APIClient, customer: User, phone: Product, settings: Any
) -> None:
    from apps.core.locks import distributed_lock

    settings.LOCK_WAIT_SECONDS = 0
    put_in_cart(customer, phone, 1)
    with distributed_lock(f"stock:{phone.pk}"):
        response = checkout(customer_client)
    assert response.status_code == 409
    assert Order.objects.count() == 0
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 5
