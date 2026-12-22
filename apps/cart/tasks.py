import logging
from datetime import timedelta

from celery import shared_task
from django.core.cache import cache
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.notifications.models import NotificationKind
from apps.notifications.services import notify

from .models import Cart

logger = logging.getLogger(__name__)

REMIND_AFTER_HOURS = 24
FORGET_AFTER_HOURS = 48
REMINDER_QUIET_SECONDS = 60 * 60 * 24 * 3


@shared_task(name="cart.send_cart_reminder")
def send_cart_reminder(cart_id: int) -> bool:
    """Deferred task: one friendly reminder about a forgotten cart."""
    cart = Cart.objects.select_related("user").filter(pk=cart_id).first()
    if cart is None or not cart.items.exists():
        return False
    notify(
        cart.user,
        _("You left something in your cart"),
        _("Your cart is waiting. Finish the order before the goods are gone."),
        NotificationKind.SYSTEM,
        email=True,
    )
    return True


@shared_task(name="cart.remind_abandoned_carts")
def remind_abandoned_carts() -> int:
    """Periodic task: carts untouched for 24 to 48 hours get one reminder.

    The upper limit leaves old carts alone, the Redis flag stops repeats.
    """
    now = timezone.now()
    carts = Cart.objects.annotate(last_change=Max("items__updated_at")).filter(
        last_change__lte=now - timedelta(hours=REMIND_AFTER_HOURS),
        last_change__gte=now - timedelta(hours=FORGET_AFTER_HOURS),
    )
    sent = 0
    for cart in carts:
        if cache.add(f"cart-reminder:{cart.pk}", 1, REMINDER_QUIET_SECONDS):
            send_cart_reminder.delay(cart.pk)
            sent += 1
    logger.info("Queued %s cart reminders", sent)
    return sent
