from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.cart.tasks import remind_abandoned_carts, send_cart_reminder
from apps.catalog.models import Product
from apps.notifications.models import Notification
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=50)


def cart_changed_hours_ago(user: User, product: Product, hours: int) -> Cart:
    cart, _created = Cart.objects.get_or_create(user=user)
    item = CartItem.objects.create(cart=cart, product=product, quantity=1)
    CartItem.objects.filter(pk=item.pk).update(
        updated_at=timezone.now() - timedelta(hours=hours)
    )
    return cart


def test_reminder_is_a_notification_and_an_email(
    customer: User,
    phone: Product,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    cart = cart_changed_hours_ago(customer, phone, 1)
    with django_capture_on_commit_callbacks(execute=True):
        assert send_cart_reminder.delay(cart.pk).result is True
    assert Notification.objects.filter(user=customer).count() == 1
    assert mail.outbox[0].to == [customer.email]


def test_empty_cart_gets_no_reminder(customer: User) -> None:
    cart = Cart.objects.create(user=customer)
    assert send_cart_reminder.delay(cart.pk).result is False
    assert send_cart_reminder.delay(999).result is False


def test_only_carts_between_one_and_two_days_old_are_reminded(
    customer: User,
    create_user: Callable[..., User],
    phone: Product,
) -> None:
    cart_changed_hours_ago(customer, phone, 25)
    cart_changed_hours_ago(create_user(email="fresh@example.com"), phone, 2)
    cart_changed_hours_ago(create_user(email="ancient@example.com"), phone, 100)
    Cart.objects.create(user=create_user(email="empty@example.com"))

    assert remind_abandoned_carts.delay().result == 1

    assert Notification.objects.get().user == customer


def test_one_reminder_per_cart(customer: User, phone: Product) -> None:
    cart_changed_hours_ago(customer, phone, 30)
    assert remind_abandoned_carts.delay().result == 1
    assert remind_abandoned_carts.delay().result == 0
    assert Notification.objects.count() == 1
