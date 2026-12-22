import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from .models import Role, User

logger = logging.getLogger(__name__)

UNVERIFIED_LIFETIME_DAYS = 7


@shared_task(
    name="users.send_otp_message",
    autoretry_for=(OSError,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_otp_message(email: str, code: str, language: str | None = None) -> int:
    """Deferred task: the code is created in the request, only the mail is late.

    The language of the request is passed in, a worker has no request.
    """
    with translation.override(language or settings.LANGUAGE_CODE):
        return send_mail(
            subject=_("Your Shopora confirmation code"),
            message=_("Your code is %(code)s. It is valid for %(minutes)s minutes.")
            % {"code": code, "minutes": settings.OTP_TTL_SECONDS // 60},
            from_email=None,
            recipient_list=[email],
        )


@shared_task(name="users.purge_unverified_users")
def purge_unverified_users() -> int:
    """Periodic task: accounts that never confirmed the email are deleted."""
    border = timezone.now() - timedelta(days=UNVERIFIED_LIFETIME_DAYS)
    stale = User.objects.filter(
        is_email_verified=False, created_at__lt=border, orders__isnull=True
    ).exclude(role=Role.ADMIN)
    _total, per_model = stale.delete()
    deleted = per_model.get(User._meta.label, 0)
    logger.info("Removed %s unverified users", deleted)
    return deleted
