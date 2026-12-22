"""Preferred language of a user, kept in Redis so a request needs no DB query."""

from django.conf import settings
from django.core.cache import cache

from .models import Profile

LANGUAGE_TTL = 60 * 60 * 24 * 30


def _key(user_id: int) -> str:
    return f"user:language:{user_id}"


def set_user_language(user_id: int, code: str) -> None:
    cache.set(_key(user_id), code, LANGUAGE_TTL)


def get_user_language(user_id: int) -> str:
    code = cache.get(_key(user_id))
    if code is None:
        code = (
            Profile.objects.filter(user_id=user_id)
            .values_list("language", flat=True)
            .first()
        ) or settings.LANGUAGE_CODE
        set_user_language(user_id, code)
    return str(code)
