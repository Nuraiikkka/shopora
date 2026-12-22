from django.db import transaction
from django.utils.translation import gettext as _

from apps.core.exceptions import ConflictError
from apps.notifications.models import NotificationKind
from apps.notifications.services import notify
from apps.orders.models import Order, OrderStatus
from apps.orders.services import apply_transition
from apps.users.models import User

from .models import Payment, PaymentStatus
from .tasks import send_payment_receipt


@transaction.atomic
def pay_order(order_id: int, user: User, *, succeed: bool) -> Payment:
    """Stub payment: ``succeed`` decides the result, as a real gateway would."""
    order = Order.objects.select_for_update().get(pk=order_id, user=user)
    if order.status != OrderStatus.PENDING:
        raise ConflictError(_("Only a pending order can be paid."))

    if not succeed:
        notify(
            user,
            _("Payment for order #%(id)s failed") % {"id": order.pk},
            _("You can try again."),
            NotificationKind.PAYMENT,
        )
        return Payment.objects.create(
            order=order,
            amount=order.total_amount,
            status=PaymentStatus.FAILED,
            failure_reason="Card declined by the stub provider.",
        )
    payment = Payment.objects.create(
        order=order, amount=order.total_amount, status=PaymentStatus.SUCCEEDED
    )
    apply_transition(order.pk, OrderStatus.PAID, actor=user, comment="Payment received")
    transaction.on_commit(lambda: send_payment_receipt.delay(payment.pk))
    return payment


@transaction.atomic
def refund_payment(payment_id: int, admin: User) -> Payment:
    """Returns the money and the goods: order is refunded, stock goes back."""
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    if payment.status != PaymentStatus.SUCCEEDED:
        raise ConflictError(_("Only a succeeded payment can be refunded."))
    apply_transition(
        payment.order_id, OrderStatus.REFUNDED, actor=admin, comment="Refund"
    )
    payment.status = PaymentStatus.REFUNDED
    payment.save(update_fields=["status", "updated_at"])
    return payment
