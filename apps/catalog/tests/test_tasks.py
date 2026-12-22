from collections.abc import Callable
from typing import Any

import pytest
from django.core import mail

from apps.catalog.models import Product
from apps.catalog.tasks import notify_low_stock, report_low_stock
from apps.notifications.models import Notification
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=20)


def set_quantity(product: Product, quantity: int) -> None:
    product.stock.quantity = quantity
    product.stock.save()


def test_seller_is_warned_once_per_hour(
    phone: Product,
    seller: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    set_quantity(phone, 2)
    assert notify_low_stock.delay(phone.pk).result is True
    assert notify_low_stock.delay(phone.pk).result is False

    notes = Notification.objects.filter(user=seller)
    assert notes.count() == 1
    assert "Phone" in notes[0].title


def test_no_warning_while_stock_is_healthy(phone: Product) -> None:
    assert notify_low_stock.delay(phone.pk).result is False
    assert notify_low_stock.delay(999).result is False


def test_falling_under_the_threshold_triggers_the_warning(
    phone: Product,
    seller: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        set_quantity(phone, 3)
    assert Notification.objects.filter(user=seller, title__contains="Low stock")
    assert any(m.to == [seller.email] for m in mail.outbox)


def test_signal_waits_for_the_commit(
    phone: Product,
    seller: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=False):
        set_quantity(phone, 1)
    assert not Notification.objects.filter(user=seller).exists()


def test_healthy_and_new_stock_do_not_trigger(
    phone: Product,
    seller: User,
    make_product: Callable[..., Product],
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        set_quantity(phone, 15)
        make_product(seller, phone.category, "Fresh", quantity=0)
    assert not Notification.objects.filter(user=seller).exists()


def test_morning_report_has_one_message_per_seller(
    phone: Product,
    seller: User,
    other_seller: User,
    make_product: Callable[..., Product],
) -> None:
    set_quantity(phone, 1)
    low = make_product(seller, phone.category, "Case", quantity=2)
    make_product(other_seller, phone.category, "Fine", quantity=100)
    hidden = make_product(other_seller, phone.category, "Hidden", quantity=0)
    Product.objects.filter(pk=hidden.pk).update(is_active=False)

    assert report_low_stock.delay().result == 1

    note = Notification.objects.get(user=seller)
    assert "2 products" in note.title
    assert "Phone: 1" in note.body
    assert f"{low.name}: 2" in note.body
    assert not Notification.objects.filter(user=other_seller).exists()
