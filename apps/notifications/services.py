"""Creating notifications. Other apps call this module; it imports none of them."""

from collections.abc import Iterable

from django.db import transaction

from apps.users.models import User

from .models import Notification, NotificationKind
from .tasks import send_notification_email


def _email_after_commit(notification_ids: list[int]) -> None:
    """The mail goes out only if the transaction that made the rows is committed."""
    for notification_id in notification_ids:
        transaction.on_commit(
            lambda pk=notification_id: send_notification_email.delay(pk)
        )


def notify(
    user: User | int,
    title: str,
    body: str = "",
    kind: str = NotificationKind.SYSTEM,
    email: bool = False,
) -> Notification:
    user_id = user if isinstance(user, int) else user.pk
    notification = Notification.objects.create(
        user_id=user_id, title=title, body=body, kind=kind
    )
    if email:
        _email_after_commit([notification.pk])
    return notification


def notify_many(
    users: Iterable[User | int],
    title: str,
    body: str = "",
    kind: str = NotificationKind.SYSTEM,
    email: bool = False,
) -> int:
    ids = {user if isinstance(user, int) else user.pk for user in users}
    created = Notification.objects.bulk_create(
        [Notification(user_id=i, title=title, body=body, kind=kind) for i in ids]
    )
    if email:
        _email_after_commit([row.pk for row in created])
    return len(ids)
