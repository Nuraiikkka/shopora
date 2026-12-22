from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.utils import timezone

from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_many
from apps.notifications.tasks import delete_old_notifications, send_notification_email
from apps.users.models import User

pytestmark = pytest.mark.django_db


def test_email_copy_of_a_notification(customer: User) -> None:
    note = notify(customer, "Shipped", "Your order is on its way")
    assert send_notification_email.delay(note.pk).result is True
    assert mail.outbox[0].subject == "Shipped"
    assert mail.outbox[0].to == [customer.email]


def test_inactive_user_gets_no_email(customer: User) -> None:
    note = notify(customer, "Hi")
    User.objects.filter(pk=customer.pk).update(is_active=False)
    assert send_notification_email.delay(note.pk).result is False
    assert mail.outbox == []


def test_missing_notification_is_ignored() -> None:
    assert send_notification_email.delay(999).result is False


def test_email_is_queued_only_after_commit(
    customer: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        notify(customer, "Later", email=True)
    assert mail.outbox == []
    assert len(callbacks) == 1
    callbacks[0]()
    assert len(mail.outbox) == 1


def test_plain_notification_sends_no_mail(
    customer: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        notify(customer, "Quiet")
    assert mail.outbox == []


def test_notify_many_can_mail_everyone(
    customer: User,
    seller: User,
    django_capture_on_commit_callbacks: Callable[..., Any],
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        notify_many([customer, seller], "News", email=True)
    assert sorted(m.to[0] for m in mail.outbox) == sorted(
        [customer.email, seller.email]
    )


def test_only_old_read_notifications_are_deleted(customer: User) -> None:
    old_read = notify(customer, "old read")
    old_unread = notify(customer, "old unread")
    new_read = notify(customer, "new read")
    Notification.objects.filter(pk__in=[old_read.pk, new_read.pk]).update(is_read=True)
    Notification.objects.filter(pk__in=[old_read.pk, old_unread.pk]).update(
        created_at=timezone.now() - timedelta(days=40)
    )

    assert delete_old_notifications.delay().result == 1

    assert set(Notification.objects.values_list("pk", flat=True)) == {
        old_unread.pk,
        new_read.pk,
    }
