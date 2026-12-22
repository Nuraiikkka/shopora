import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.tasks import send_email

from .models import Payment, PaymentStatus

logger = logging.getLogger(__name__)

FAILED_LIFETIME_DAYS = 90


@shared_task(name="payments.send_payment_receipt")
def send_payment_receipt(payment_id: int) -> bool:
    """Deferred task: a receipt after a successful payment."""
    payment = (
        Payment.objects.select_related("order__user").filter(pk=payment_id).first()
    )
    if payment is None or payment.status != PaymentStatus.SUCCEEDED:
        return False
    send_email.delay(
        _("Payment for order #%(id)s received") % {"id": payment.order_id},
        _("We received %(amount)s. Transaction: %(tx)s.")
        % {"amount": payment.amount, "tx": payment.transaction_id},
        [payment.order.user.email],
    )
    return True


@shared_task(name="payments.purge_failed_payments")
def purge_failed_payments() -> int:
    """Periodic task: failed attempts older than 90 days are deleted."""
    border = timezone.now() - timedelta(days=FAILED_LIFETIME_DAYS)
    deleted, _details = Payment.objects.filter(
        status=PaymentStatus.FAILED, created_at__lt=border
    ).delete()
    logger.info("Removed %s failed payments", deleted)
    return deleted
