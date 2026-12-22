import secrets

from django.conf import settings
from django.core.cache import cache
from django.utils import translation
from rest_framework.exceptions import Throttled

from apps.core.decorators import log_execution_time

from .models import User
from .tasks import send_otp_message


def _code_key(email: str) -> str:
    return f"otp:code:{email}"


def _attempts_key(email: str) -> str:
    return f"otp:attempts:{email}"


def _cooldown_key(email: str) -> str:
    return f"otp:cooldown:{email}"


def issue_otp(email: str) -> str:
    """Store a fresh six digit code for the email and return it."""
    if not cache.add(_cooldown_key(email), 1, settings.OTP_RESEND_COOLDOWN_SECONDS):
        raise Throttled(wait=settings.OTP_RESEND_COOLDOWN_SECONDS)
    code = f"{secrets.randbelow(10**6):06d}"
    cache.set(_code_key(email), code, settings.OTP_TTL_SECONDS)
    cache.delete(_attempts_key(email))
    return code


def verify_otp(email: str, code: str) -> bool:
    """Check the code. Too many wrong attempts invalidate it."""
    stored = cache.get(_code_key(email))
    if stored is None:
        return False
    cache.add(_attempts_key(email), 0, settings.OTP_TTL_SECONDS)
    if cache.incr(_attempts_key(email)) > settings.OTP_MAX_ATTEMPTS:
        cache.delete(_code_key(email))
        return False
    if not secrets.compare_digest(stored, code):
        return False
    cache.delete_many([_code_key(email), _attempts_key(email)])
    return True


@log_execution_time
def send_otp_email(user: User) -> None:
    """Creates the code now (so the cooldown answers 429 at once), mails it later."""
    code = issue_otp(user.email)
    send_otp_message.delay(user.email, code, translation.get_language())
