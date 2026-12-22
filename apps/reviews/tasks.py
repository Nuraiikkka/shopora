import logging
from datetime import timedelta

from celery import shared_task
from django.core.cache import cache
from django.db.models import Exists, OuterRef
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.tasks import send_email
from apps.notifications.models import NotificationKind
from apps.notifications.services import notify
from apps.orders.models import OrderItem, OrderStatus

from .models import Review

logger = logging.getLogger(__name__)

ASK_AFTER_DAYS = 3
STOP_ASKING_AFTER_DAYS = 10
ASK_QUIET_SECONDS = 60 * 60 * 24 * 30


@shared_task(name="reviews.notify_seller_about_review")
def notify_seller_about_review(review_id: int) -> bool:
    """Deferred task: the seller gets an email about a new review."""
    review = (
        Review.objects.select_related("product__seller").filter(pk=review_id).first()
    )
    if review is None:
        return False
    send_email.delay(
        _("New review"),
        _("%(product)s got %(rating)s/5.")
        % {"product": review.product.name, "rating": review.rating},
        [review.product.seller.email],
    )
    return True


@shared_task(name="reviews.remind_to_review")
def remind_to_review() -> int:
    """Periodic task: three days after delivery we ask for a review, once."""
    now = timezone.now()
    already_reviewed = Review.objects.filter(
        user=OuterRef("order__user"), product=OuterRef("product")
    )
    items = (
        OrderItem.objects.filter(
            order__status=OrderStatus.DELIVERED,
            order__updated_at__lte=now - timedelta(days=ASK_AFTER_DAYS),
            order__updated_at__gte=now - timedelta(days=STOP_ASKING_AFTER_DAYS),
        )
        .exclude(Exists(already_reviewed))
        .select_related("order")
    )
    sent = 0
    for item in items:
        flag = f"review-reminder:{item.order.user_id}:{item.product_id}"
        if not cache.add(flag, 1, ASK_QUIET_SECONDS):
            continue
        notify(
            item.order.user_id,
            _("How was %(product)s?") % {"product": item.product_name},
            _("Please leave a review, it helps other buyers."),
            NotificationKind.REVIEW,
        )
        sent += 1
    logger.info("Asked for %s reviews", sent)
    return sent
