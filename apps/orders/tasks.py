import logging
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from celery import shared_task
from django.conf import settings
from django.db.models import F, Sum
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException

from apps.core.tasks import send_email
from apps.users.models import Role, User

from .models import Order, OrderItem, OrderStatus

logger = logging.getLogger(__name__)

SOLD_STATUSES = (OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED)


@shared_task(name="orders.send_order_confirmation")
def send_order_confirmation(order_id: int) -> bool:
    """Deferred task: the receipt of a new order, sent after the commit."""
    order = Order.objects.select_related("user").filter(pk=order_id).first()
    if order is None:
        return False
    lines = "\n".join(
        f"- {item.product_name} x {item.quantity} = {item.line_total}"
        for item in order.items.all()
    )
    greeting = _("Thank you! Your order #%(id)s is waiting for payment.")
    total = _("Total: %(total)s") % {"total": order.total_amount}
    send_email.delay(
        _("Order #%(id)s accepted") % {"id": order.pk},
        f"{greeting % {'id': order.pk}}\n\n{lines}\n\n{total}",
        [order.user.email],
    )
    return True


@shared_task(name="orders.cancel_unpaid_orders")
def cancel_unpaid_orders() -> int:
    """Periodic task: an order unpaid for 30 minutes is cancelled, goods go back."""
    from .services import apply_transition

    border = timezone.now() - timedelta(minutes=settings.ORDER_PAYMENT_TIMEOUT_MINUTES)
    order_ids = list(
        Order.objects.filter(status=OrderStatus.PENDING, created_at__lt=border)
        .order_by("id")
        .values_list("pk", flat=True)
    )
    cancelled = 0
    for order_id in order_ids:
        try:
            apply_transition(
                order_id,
                OrderStatus.CANCELLED,
                actor=None,
                comment="Not paid in time",
            )
        except APIException:
            # The customer paid between our query and the lock: leave it alone.
            continue
        cancelled += 1
    logger.info("Cancelled %s unpaid orders", cancelled)
    return cancelled


def build_sales_report(day: date) -> dict[str, Any]:
    """Numbers for one calendar day (in the project time zone)."""
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    end = start + timedelta(days=1)
    orders = Order.objects.filter(
        created_at__gte=start, created_at__lt=end, status__in=SOLD_STATUSES
    )
    totals = orders.aggregate(revenue=Sum("total_amount"))
    top = list(
        OrderItem.objects.filter(order__in=orders)
        .values("product_name")
        .annotate(sold=Sum("quantity"), income=Sum(F("quantity") * F("unit_price")))
        .order_by("-income", "product_name")[:3]
    )
    return {
        "day": day.isoformat(),
        "orders": orders.count(),
        "revenue": totals["revenue"] or Decimal("0.00"),
        "top_products": top,
    }


@shared_task(name="orders.daily_sales_report")
def daily_sales_report() -> dict[str, Any]:
    """Periodic task: yesterday's sales go to every admin by email."""
    yesterday = timezone.localdate() - timedelta(days=1)
    report = build_sales_report(yesterday)
    top = "\n".join(
        f"{n}. {row['product_name']}: {row['sold']} pcs, {row['income']}"
        for n, row in enumerate(report["top_products"], start=1)
    )
    admins = list(
        User.objects.filter(role=Role.ADMIN, is_active=True).values_list(
            "email", flat=True
        )
    )
    if admins:
        send_email.delay(
            _("Sales report for %(day)s") % {"day": report["day"]},
            _("Orders: %(orders)s\nRevenue: %(revenue)s\n\nTop products:\n%(top)s")
            % {**report, "top": top or "-"},
            admins,
        )
    return {
        **report,
        "revenue": str(report["revenue"]),
        "top_products": [
            {**row, "income": str(row["income"])} for row in report["top_products"]
        ],
    }
