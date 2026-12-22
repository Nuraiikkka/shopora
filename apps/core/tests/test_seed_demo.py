from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command

from apps.cart.models import CartItem
from apps.catalog.models import Category, Product
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderItem, OrderStatus
from apps.payments.models import Payment
from apps.reviews.models import Review
from apps.users.models import Role, User

pytestmark = pytest.mark.django_db

PASSWORD = "Demo-pass-12345"


def seed(*args: str) -> str:
    out = StringIO()
    call_command("seed_demo", f"--password={PASSWORD}", *args, stdout=out)
    return out.getvalue()


def test_seed_creates_a_working_shop() -> None:
    output = seed()

    assert "Demo data created" in output
    assert PASSWORD not in output  # a given password is never echoed
    assert User.objects.filter(role=Role.ADMIN).count() == 1
    assert User.objects.filter(role=Role.SELLER).count() == 2
    assert User.objects.filter(role=Role.CUSTOMER).count() == 5
    assert Category.objects.count() == 8
    assert Product.objects.count() == 24
    assert Order.objects.count() == 16
    assert Review.objects.exists()
    assert Notification.objects.exists()
    assert CartItem.objects.count() == 2  # the abandoned cart


def test_demo_users_can_log_in(api_client) -> None:  # type: ignore[no-untyped-def]
    from django.urls import reverse

    seed()
    for email in ("admin", "seller1", "customer3"):
        response = api_client.post(
            reverse("users:login"),
            {"email": f"{email}@demo.shopora.test", "password": PASSWORD},
        )
        assert response.status_code == 200


def test_orders_cover_every_status() -> None:
    seed()
    statuses = set(Order.objects.values_list("status", flat=True))
    assert statuses == {s.value for s in OrderStatus}
    assert Payment.objects.filter(status="failed").exists()
    assert Payment.objects.filter(status="refunded").exists()


def test_stock_matches_the_orders() -> None:
    """Stock = what was put on the shelf - what is held by live orders."""
    from apps.catalog.models import Stock
    from apps.core.management.commands._demo_data import PRODUCTS

    seed()
    held = {OrderStatus.PENDING, OrderStatus.PAID, OrderStatus.SHIPPED}
    held.add(OrderStatus.DELIVERED)
    sold: dict[str, int] = {}
    for item in OrderItem.objects.filter(order__status__in=held):
        sold[item.product_name] = sold.get(item.product_name, 0) + item.quantity
    for name, _ru, _kk, _cat, _price, quantity, _seller in PRODUCTS:
        stock = Stock.objects.get(product__name=name)
        assert stock.quantity == quantity - sold.get(name, 0), name
        assert stock.quantity >= 0


def test_order_prices_and_totals_are_consistent() -> None:
    seed()
    for order in Order.objects.prefetch_related("items"):
        assert order.total_amount == sum(i.line_total for i in order.items.all())


def test_reviews_only_for_delivered_purchases() -> None:
    seed()
    for review in Review.objects.all():
        assert OrderItem.objects.filter(
            order__user=review.user,
            order__status=OrderStatus.DELIVERED,
            product=review.product,
        ).exists()


def test_translations_are_filled() -> None:
    seed()
    assert not Product.objects.filter(name_ru="").exists()
    assert not Product.objects.filter(name_kk="").exists()
    assert not Category.objects.filter(name_kk="").exists()


def test_second_run_changes_nothing() -> None:
    seed()
    users = User.objects.count()
    assert "already exists" in seed()
    assert User.objects.count() == users
    assert Order.objects.count() == 16


def test_reset_rebuilds_without_touching_other_data(
    create_user,  # type: ignore[no-untyped-def]
    make_category,  # type: ignore[no-untyped-def]
) -> None:
    mine = create_user(email="real@example.com")
    category = make_category("Real category")
    seed()

    seed("--reset")

    assert User.objects.filter(pk=mine.pk).exists()
    assert Category.objects.filter(pk=category.pk).exists()
    assert User.objects.filter(email__endswith="@demo.shopora.test").count() == 8
    assert Product.objects.count() == 24
    assert Order.objects.count() == 16


def test_reset_on_an_empty_database_is_fine() -> None:
    assert "Demo data created" in seed("--reset")


def test_no_mail_leaves_while_seeding() -> None:
    seed()
    assert mail.outbox == []


def test_random_password_is_printed_once() -> None:
    out = StringIO()
    call_command("seed_demo", stdout=out)
    assert "Password of all demo users:" in out.getvalue()
