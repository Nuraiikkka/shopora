import logging
from collections.abc import Sequence

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.core.management import call_command

logger = logging.getLogger(__name__)


@shared_task(
    name="core.send_email",
    autoretry_for=(OSError,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_email(subject: str, message: str, recipients: Sequence[str]) -> int:
    """Deferred task: one place where all project emails are sent.

    Network errors are retried with growing delays (1 s, 2 s, 4 s, ...).
    Text is built by the caller, so it is already in the right language.
    """
    return send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=list(recipients),
    )


@shared_task(name="core.cleanup_expired_sessions")
def cleanup_expired_sessions() -> None:
    """Periodic task: admin login sessions that are over are removed."""
    call_command("clearsessions")
    logger.info("Expired sessions removed")
