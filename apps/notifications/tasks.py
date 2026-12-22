import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from apps.core.tasks import send_email

from .models import Notification

logger = logging.getLogger(__name__)

READ_LIFETIME_DAYS = 30


@shared_task(name="notifications.send_notification_email")
def send_notification_email(notification_id: int) -> bool:
    """Deferred task: duplicates an in-app notification by email."""
    notification = (
        Notification.objects.select_related("user").filter(pk=notification_id).first()
    )
    if notification is None or not notification.user.is_active:
        return False
    send_email.delay(notification.title, notification.body, [notification.user.email])
    return True


@shared_task(name="notifications.delete_old_notifications")
def delete_old_notifications() -> int:
    """Periodic task: read notifications older than 30 days are deleted."""
    border = timezone.now() - timedelta(days=READ_LIFETIME_DAYS)
    deleted, _details = Notification.objects.filter(
        is_read=True, created_at__lt=border
    ).delete()
    logger.info("Removed %s old notifications", deleted)
    return deleted
