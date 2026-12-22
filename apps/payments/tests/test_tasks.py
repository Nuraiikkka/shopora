from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.utils import timezone

from apps.catalog.models import Product
from apps.orders.models import Order
from apps.payments.models import Payment, PaymentStatus
from apps.payments.services import pay_order
from apps.payments.tasks import purge_failed_payments, send_payment_receipt
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def order(
    place_order: Callable[..., Order],
    customer: User,
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Order:
    product = make_product(seller, make_category(), "Phone", "100.00", quantity=50)
    return place_order(customer, [(product, 1)])


def test_receipt_goes_to_the_customer(order: Order, customer: User) -> None:
    payment = Payment.objects.create(
        order=order, amount=order.total_amount, status=PaymentStatus.SUCCEEDED
    )
    assert send_payment_receipt.delay(payment.pk).result is True
    assert mail.outbox[0].to == [customer.email]
    assert str(payment.transaction_id) in mail.outbox[0].body


def test_no_receipt_for_a_failed_payment(order: Order) -> None:
    payment = Payment.objects.create(
        order=order, amount=order.total_amount, status=PaymentStatus.FAILED
    )
    assert send_payment_receipt.delay(payment.pk).result is False
    assert mail.outbox == []


def test_paying_queues_the_receipt_after_commit(
    order: Order,
    customer: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        pay_order(order.pk, customer, succeed=True)
    assert any("received" in m.subject for m in mail.outbox)


def test_failed_payment_sends_nothing(
    order: Order,
    customer: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        pay_order(order.pk, customer, succeed=False)
    assert not any("received" in m.subject for m in mail.outbox)


def test_only_old_failed_payments_are_purged(order: Order) -> None:
    old_failed = Payment.objects.create(
        order=order, amount=order.total_amount, status=PaymentStatus.FAILED
    )
    new_failed = Payment.objects.create(
        order=order, amount=order.total_amount, status=PaymentStatus.FAILED
    )
    done = Payment.objects.create(
        order=order, amount=order.total_amount, status=PaymentStatus.SUCCEEDED
    )
    Payment.objects.filter(pk__in=[old_failed.pk, done.pk]).update(
        created_at=timezone.now() - timedelta(days=120)
    )

    assert purge_failed_payments.delay().result == 1

    assert set(Payment.objects.values_list("pk", flat=True)) == {new_failed.pk, done.pk}
