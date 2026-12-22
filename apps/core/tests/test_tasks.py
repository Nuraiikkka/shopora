import pytest
from celery import current_app
from django.conf import settings
from django.core import mail
from django.core.management import call_command

from apps.core.tasks import cleanup_expired_sessions, send_email

# every app of the project must have a deferred and a periodic task
DEFERRED = {
    "core.send_email",
    "users.send_otp_message",
    "catalog.notify_low_stock",
    "cart.send_cart_reminder",
    "orders.send_order_confirmation",
    "payments.send_payment_receipt",
    "reviews.notify_seller_about_review",
    "notifications.send_notification_email",
}
PERIODIC = {
    "core.cleanup_expired_sessions",
    "users.purge_unverified_users",
    "catalog.report_low_stock",
    "cart.remind_abandoned_carts",
    "orders.cancel_unpaid_orders",
    "orders.daily_sales_report",
    "payments.purge_failed_payments",
    "reviews.remind_to_review",
    "notifications.delete_old_notifications",
}


def test_send_email_task_sends_a_message() -> None:
    send_email.delay("Hello", "Body", ["a@example.com", "b@example.com"])
    assert len(mail.outbox) == 1
    assert mail.outbox[0].subject == "Hello"
    assert mail.outbox[0].to == ["a@example.com", "b@example.com"]


def test_email_task_retries_network_errors() -> None:
    assert send_email.autoretry_for == (OSError,)
    assert send_email.retry_kwargs["max_retries"] == 3


@pytest.mark.django_db
def test_cleanup_sessions_runs() -> None:
    assert cleanup_expired_sessions.delay().successful()


def test_all_tasks_are_registered() -> None:
    call_command("check")
    current_app.loader.import_default_modules()
    registered = set(current_app.tasks)
    assert (DEFERRED | PERIODIC) <= registered


def test_every_periodic_task_is_scheduled_once() -> None:
    scheduled = [entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()]
    assert sorted(scheduled) == sorted(PERIODIC)


def test_every_app_has_both_kinds_of_tasks() -> None:
    apps = {"core", "users", "catalog", "cart", "orders", "payments", "reviews"}
    apps.add("notifications")
    for app in apps:
        assert any(name.startswith(f"{app}.") for name in DEFERRED), app
        assert any(name.startswith(f"{app}.") for name in PERIODIC), app
