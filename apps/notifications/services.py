"""Creating notifications. Other apps call this module; it imports none of them."""

from collections.abc import Iterable

from apps.users.models import User

from .models import Notification, NotificationKind


def notify(
    user: User | int,
    title: str,
    body: str = "",
    kind: str = NotificationKind.SYSTEM,
) -> Notification:
    user_id = user if isinstance(user, int) else user.pk
    return Notification.objects.create(
        user_id=user_id, title=title, body=body, kind=kind
    )


def notify_many(
    users: Iterable[User | int],
    title: str,
    body: str = "",
    kind: str = NotificationKind.SYSTEM,
) -> int:
    ids = {user if isinstance(user, int) else user.pk for user in users}
    Notification.objects.bulk_create(
        [Notification(user_id=i, title=title, body=body, kind=kind) for i in ids]
    )
    return len(ids)
