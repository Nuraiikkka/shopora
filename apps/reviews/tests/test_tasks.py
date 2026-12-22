from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.utils import timezone

from apps.catalog.models import Product
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderStatus
from apps.reviews.models import Review
from apps.reviews.tasks import notify_seller_about_review, remind_to_review
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=50)


def delivered(order: Order, days_ago: int) -> None:
    Order.objects.filter(pk=order.pk).update(
        status=OrderStatus.DELIVERED,
        updated_at=timezone.now() - timedelta(days=days_ago),
    )


def test_seller_gets_an_email_about_a_review(
    customer: User, seller: User, phone: Product
) -> None:
    review = Review.objects.create(user=customer, product=phone, rating=2)
    assert notify_seller_about_review.delay(review.pk).result is True
    assert mail.outbox[0].to == [seller.email]
    assert "2/5" in mail.outbox[0].body
    assert notify_seller_about_review.delay(999).result is False


def test_buyer_is_asked_three_days_after_delivery(
    place_order: Callable[..., Order], customer: User, phone: Product
) -> None:
    delivered(place_order(customer, [(phone, 1)]), days_ago=4)

    assert remind_to_review.delay().result == 1

    note = Notification.objects.get(user=customer, kind="review")
    assert "Phone" in note.title


def test_the_buyer_is_asked_only_once(
    place_order: Callable[..., Order], customer: User, phone: Product
) -> None:
    delivered(place_order(customer, [(phone, 1)]), days_ago=4)
    assert remind_to_review.delay().result == 1
    assert remind_to_review.delay().result == 0


@pytest.mark.parametrize("days_ago", [1, 30])
def test_too_early_and_too_late_orders_are_skipped(
    place_order: Callable[..., Order], customer: User, phone: Product, days_ago: int
) -> None:
    delivered(place_order(customer, [(phone, 1)]), days_ago=days_ago)
    assert remind_to_review.delay().result == 0


def test_no_reminder_if_already_reviewed_or_not_delivered(
    place_order: Callable[..., Order],
    customer: User,
    phone: Product,
    make_product: Callable[..., Product],
    seller: User,
) -> None:
    other = make_product(seller, phone.category, "Case", quantity=50)
    done = place_order(customer, [(phone, 1)])
    delivered(done, days_ago=4)
    Review.objects.create(user=customer, product=phone, rating=5)
    place_order(customer, [(other, 1)])  # still pending
    assert remind_to_review.delay().result == 0
