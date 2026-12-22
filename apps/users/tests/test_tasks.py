from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.utils import timezone

from apps.users.models import Role, User
from apps.users.tasks import purge_unverified_users, send_otp_message

pytestmark = pytest.mark.django_db


def age(user: User, days: int) -> None:
    User.objects.filter(pk=user.pk).update(
        created_at=timezone.now() - timedelta(days=days)
    )


def test_otp_message_contains_the_code() -> None:
    send_otp_message.delay("a@example.com", "123456", "en")
    assert "123456" in mail.outbox[0].body
    assert mail.outbox[0].to == ["a@example.com"]


def test_old_unverified_users_are_deleted(create_user: Any) -> None:
    stale = create_user(email="stale@example.com", verified=False)
    fresh = create_user(email="fresh@example.com", verified=False)
    verified = create_user(email="ok@example.com")
    old_admin = create_user(email="boss@example.com", role=Role.ADMIN, verified=False)
    for user in (stale, verified, old_admin):
        age(user, 30)

    assert purge_unverified_users.delay().result == 1

    remaining = set(User.objects.values_list("email", flat=True))
    assert remaining == {fresh.email, verified.email, old_admin.email}
