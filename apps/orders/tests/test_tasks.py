from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.core import mail
from django.utils import timezone

from apps.catalog.models import Product
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderStatus
from apps.orders.tasks import (
    build_sales_report,
    cancel_unpaid_orders,
    daily_sales_report,
    send_order_confirmation,
)
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=50)


def make_old(order: Order, minutes: int) -> None:
    Order.objects.filter(pk=order.pk).update(
        created_at=timezone.now() - timedelta(minutes=minutes)
    )


# ---------- deferred ----------


def test_confirmation_lists_the_goods(
    place_order: Callable[..., Order], customer: User, phone: Product
) -> None:
    order = place_order(customer, [(phone, 2)])
    mail.outbox.clear()

    assert send_order_confirmation.delay(order.pk).result is True

    body = mail.outbox[0].body
    assert "Phone x 2" in body
    assert "200.00" in body
    assert mail.outbox[0].to == [customer.email]


def test_confirmation_for_a_missing_order() -> None:
    assert send_order_confirmation.delay(999).result is False


# ---------- unpaid orders ----------


def test_unpaid_order_is_cancelled_and_stock_returns(
    place_order: Callable[..., Order], customer: User, phone: Product
) -> None:
    order = place_order(customer, [(phone, 4)])
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 46
    make_old(order, 31)

    assert cancel_unpaid_orders.delay().result == 1

    order.refresh_from_db()
    phone.stock.refresh_from_db()
    assert order.status == OrderStatus.CANCELLED
    assert phone.stock.quantity == 50
    last = order.history.last()
    assert last is not None
    assert (last.comment, last.changed_by) == ("Not paid in time", None)
    assert Notification.objects.filter(user=customer, title__contains="cancelled")


def test_recent_and_paid_orders_are_not_touched(
    place_order: Callable[..., Order], customer: User, phone: Product
) -> None:
    recent = place_order(customer, [(phone, 1)])
    paid = place_order(customer, [(phone, 1)])
    make_old(recent, 5)
    make_old(paid, 120)
    Order.objects.filter(pk=paid.pk).update(status=OrderStatus.PAID)

    assert cancel_unpaid_orders.delay().result == 0

    statuses = set(Order.objects.values_list("status", flat=True))
    assert statuses == {OrderStatus.PENDING, OrderStatus.PAID}


def test_second_run_does_nothing_and_stock_is_returned_once(
    place_order: Callable[..., Order], customer: User, phone: Product
) -> None:
    order = place_order(customer, [(phone, 3)])
    make_old(order, 60)
    assert cancel_unpaid_orders.delay().result == 1
    assert cancel_unpaid_orders.delay().result == 0
    phone.stock.refresh_from_db()
    assert phone.stock.quantity == 50


def test_order_paid_during_the_run_is_skipped(
    place_order: Callable[..., Order],
    customer: User,
    phone: Product,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The id was read as pending, but the row is paid when the lock is taken."""
    order = place_order(customer, [(phone, 1)])
    make_old(order, 60)
    from apps.orders import services

    real = services.apply_transition

    def paid_first(order_id: int, target: str, **kwargs: Any) -> Order:
        Order.objects.filter(pk=order_id).update(status=OrderStatus.PAID)
        return real(order_id, target, **kwargs)

    monkeypatch.setattr(services, "apply_transition", paid_first)

    assert cancel_unpaid_orders.delay().result == 0
    order.refresh_from_db()
    assert order.status == OrderStatus.PAID


# ---------- report ----------


def test_sales_report_counts_only_sold_orders(
    place_order: Callable[..., Order],
    customer: User,
    phone: Product,
    make_product: Callable[..., Product],
    seller: User,
    make_category: Callable[..., Any],
) -> None:
    cheap = make_product(seller, make_category("Cases"), "Case", "10.00", quantity=50)
    paid = place_order(customer, [(phone, 2), (cheap, 1)])
    delivered = place_order(customer, [(phone, 1)])
    place_order(customer, [(phone, 5)])  # pending: not a sale
    cancelled = place_order(customer, [(phone, 7)])
    Order.objects.filter(pk=paid.pk).update(status=OrderStatus.PAID)
    Order.objects.filter(pk=delivered.pk).update(status=OrderStatus.DELIVERED)
    Order.objects.filter(pk=cancelled.pk).update(status=OrderStatus.CANCELLED)

    report = build_sales_report(timezone.localdate())

    assert report["orders"] == 2
    assert report["revenue"] == Decimal("310.00")
    top = report["top_products"]
    assert (top[0]["product_name"], top[0]["sold"]) == ("Phone", 3)
    assert top[1]["product_name"] == "Case"


def test_report_of_an_empty_day() -> None:
    report = build_sales_report(timezone.localdate())
    assert (report["orders"], report["revenue"], report["top_products"]) == (
        0,
        Decimal("0.00"),
        [],
    )


def test_daily_report_is_mailed_to_every_admin(
    place_order: Callable[..., Order],
    customer: User,
    admin_user: User,
    phone: Product,
) -> None:
    order = place_order(customer, [(phone, 1)])
    Order.objects.filter(pk=order.pk).update(
        status=OrderStatus.PAID, created_at=timezone.now() - timedelta(days=1)
    )
    mail.outbox.clear()

    result = daily_sales_report.delay().result

    assert result["orders"] == 1
    assert result["revenue"] == "100.00"
    assert mail.outbox[0].to == [admin_user.email]
    assert "Phone" in mail.outbox[0].body


def test_no_admins_no_mail() -> None:
    daily_sales_report.delay()
    assert mail.outbox == []


# ---------- emails of the order flow ----------


def test_seller_gets_an_email_about_a_new_order(
    place_order: Callable[..., Order],
    customer: User,
    seller: User,
    phone: Product,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        place_order(customer, [(phone, 1)])
    assert any(m.to == [seller.email] and "New order" in m.subject for m in mail.outbox)
