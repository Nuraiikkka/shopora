"""Helpers for fields translated by hand (name_ru, name_kk, ...).

The default language (English) lives in the plain field, the other languages in
fields with a suffix. If a translation is empty, the English text is shown.
"""

from typing import Any

from django.conf import settings
from django.utils import translation
from rest_framework import serializers


def localized(obj: Any, field: str) -> str:
    code = (translation.get_language() or settings.LANGUAGE_CODE).split("-")[0]
    if code != settings.LANGUAGE_CODE:
        value = getattr(obj, f"{field}_{code}", "")
        if value:
            return str(value)
    return str(getattr(obj, field))


class LocalizedField(serializers.Field):
    """Read-only field that shows ``field`` in the language of the request."""

    def __init__(self, **kwargs: Any) -> None:
        kwargs["source"] = "*"
        kwargs["read_only"] = True
        super().__init__(**kwargs)

    def to_representation(self, value: Any) -> str:
        return localized(value, self.field_name)
