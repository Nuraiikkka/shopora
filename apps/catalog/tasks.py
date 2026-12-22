import logging

from celery import shared_task
from django.core.cache import cache
from django.db.models import F
from django.utils.translation import gettext as _

from apps.notifications.models import NotificationKind
from apps.notifications.services import notify

from .models import Stock

logger = logging.getLogger(__name__)

LOW_STOCK_QUIET_SECONDS = 60 * 60


@shared_task(name="catalog.notify_low_stock")
def notify_low_stock(product_id: int) -> bool:
    """Deferred task: tells the seller that the goods are almost gone.

    A flag in Redis keeps it to one message per product per hour, even if many
    orders pass in a row.
    """
    stock = (
        Stock.objects.select_related("product").filter(product_id=product_id).first()
    )
    if stock is None or stock.quantity > stock.low_stock_threshold:
        return False
    if not cache.add(f"low-stock:{product_id}", 1, LOW_STOCK_QUIET_SECONDS):
        return False
    notify(
        stock.product.seller_id,
        _("Low stock: %(name)s") % {"name": stock.product.name},
        _("Only %(left)s left.") % {"left": stock.quantity},
        NotificationKind.SYSTEM,
        email=True,
    )
    return True


@shared_task(name="catalog.report_low_stock")
def report_low_stock() -> int:
    """Periodic task: every morning each seller gets one list of weak products."""
    rows = (
        Stock.objects.filter(
            quantity__lte=F("low_stock_threshold"), product__is_active=True
        )
        .select_related("product")
        .order_by("product__seller_id", "quantity")
    )
    per_seller: dict[int, list[str]] = {}
    for stock in rows:
        per_seller.setdefault(stock.product.seller_id, []).append(
            f"{stock.product.name}: {stock.quantity}"
        )
    for seller_id, lines in per_seller.items():
        notify(
            seller_id,
            _("%(count)s products are running low") % {"count": len(lines)},
            "\n".join(lines),
            NotificationKind.SYSTEM,
            email=True,
        )
    logger.info("Low stock report for %s sellers", len(per_seller))
    return len(per_seller)
