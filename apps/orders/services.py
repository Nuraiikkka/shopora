"""Business logic of orders: checkout and status changes.

Everything that touches stock runs inside ``transaction.atomic`` and locks the
stock rows with ``select_for_update``. A second checkout for the same product
waits until the first one commits, then sees the real remaining quantity.
"""

from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from apps.cart.models import CartItem
from apps.catalog.models import Product, Stock
from apps.core.cache import bump_namespace_on_commit
from apps.core.exceptions import ConflictError
from apps.core.locks import multi_lock
from apps.notifications.models import NotificationKind
from apps.notifications.services import notify, notify_many
from apps.users.models import User

from .models import Order, OrderItem, OrderStatus, OrderStatusHistory
from .status import RELEASES_STOCK, can_transition


def _send_confirmation(order_id: int, email: str) -> None:
    send_mail(
        subject=_("Order #%(id)s accepted") % {"id": order_id},
        message=_("Thank you! Your order #%(id)s is waiting for payment.")
        % {"id": order_id},
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
    )


def create_order_from_cart(user: User, shipping: dict[str, str]) -> Order:
    """Checkout. Redis locks go around the transaction, never inside it.

    The lock must be released after the commit, otherwise the next buyer could
    get in before the stock change is visible. The user lock stops a double
    click, the product locks queue buyers of the same goods. The database row
    locks below stay as the last line of defence if a Redis lock expires.
    """
    product_ids = CartItem.objects.filter(cart__user=user).values_list(
        "product_id", flat=True
    )
    names = [f"checkout:user:{user.pk}", *(f"stock:{pid}" for pid in product_ids)]
    with multi_lock(names):
        return _create_order(user, shipping)


@transaction.atomic
def _create_order(user: User, shipping: dict[str, str]) -> Order:
    cart_items = list(
        CartItem.objects.filter(cart__user=user)
        .select_related("product__category")
        .order_by("product_id")
    )
    if not cart_items:
        raise ValidationError({"cart": _("Your cart is empty.")})

    product_ids = [item.product_id for item in cart_items]
    # Lock stock rows in a fixed order, so two checkouts cannot deadlock.
    stocks = {
        stock.product_id: stock
        for stock in Stock.objects.select_for_update()
        .filter(product_id__in=product_ids)
        .order_by("product_id")
    }
    # Read prices after the lock: the order gets the price at this moment.
    products = {
        product.pk: product for product in Product.objects.filter(pk__in=product_ids)
    }

    problems: list[dict[str, object]] = []
    for item in cart_items:
        product = products[item.product_id]
        stock = stocks.get(item.product_id)
        available = stock.quantity if stock else 0
        if not (product.is_active and product.category.is_active):
            problems.append({"product": product.pk, "reason": "unavailable"})
        elif available < item.quantity:
            problems.append(
                {
                    "product": product.pk,
                    "reason": "not_enough_stock",
                    "available": available,
                }
            )
    if problems:
        raise ConflictError(
            {"detail": _("Some items cannot be ordered."), "items": problems}
        )

    total = Decimal("0.00")
    lines: list[OrderItem] = []
    for item in cart_items:
        product = products[item.product_id]
        total += product.price * item.quantity
        lines.append(
            OrderItem(
                product=product,
                seller_id=product.seller_id,
                product_name=product.name,
                unit_price=product.price,
                quantity=item.quantity,
            )
        )
        stock = stocks[item.product_id]
        stock.quantity -= item.quantity
        stock.save(update_fields=["quantity", "updated_at"])

    order = Order.objects.create(user=user, total_amount=total, **shipping)
    for line in lines:
        line.order = order
    OrderItem.objects.bulk_create(lines)
    OrderStatusHistory.objects.create(
        order=order, to_status=OrderStatus.PENDING, changed_by=user
    )
    CartItem.objects.filter(cart__user=user).delete()

    notify(
        user,
        _("Order #%(id)s accepted") % {"id": order.pk},
        _("Total: %(total)s. Please pay for it.") % {"total": total},
        NotificationKind.ORDER,
    )
    notify_many(
        {line.seller_id for line in lines},
        _("New order #%(id)s") % {"id": order.pk},
        _("Your products were ordered."),
        NotificationKind.ORDER,
    )

    # The mail goes out only if the whole transaction was committed.
    transaction.on_commit(lambda: _send_confirmation(order.pk, user.email))
    return order


@transaction.atomic
def apply_transition(
    order_id: int, target: str, *, actor: User | None, comment: str = ""
) -> Order:
    """Moves an order to a new status if the transition table allows it."""
    order = Order.objects.select_for_update().get(pk=order_id)
    if not can_transition(order.status, target):
        raise ConflictError(
            _("Cannot change status from %(current)s to %(target)s.")
            % {"current": order.status, "target": target}
        )
    if target in RELEASES_STOCK:
        _release_stock(order)
    OrderStatusHistory.objects.create(
        order=order,
        from_status=order.status,
        to_status=target,
        changed_by=actor,
        comment=comment,
    )
    order.status = target
    order.save(update_fields=["status", "updated_at"])
    notify(
        order.user_id,
        _("Order #%(id)s: %(status)s") % {"id": order.pk, "status": target},
        comment,
        NotificationKind.ORDER,
    )
    return order


def _release_stock(order: Order) -> None:
    bump_namespace_on_commit("catalog")
    items = order.items.order_by("product_id").values_list("product_id", "quantity")
    for product_id, quantity in items:
        Stock.objects.filter(product_id=product_id).update(
            quantity=F("quantity") + quantity
        )
