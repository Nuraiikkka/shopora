from typing import Any

from django.conf import settings
from django.utils import translation
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.tokens import Token

from .language import get_user_language
from .tokens import is_revoked


class RedisJWTAuthentication(JWTAuthentication):
    """JWT login that also checks the Redis blacklist and sets the user language."""

    def get_validated_token(self, raw_token: bytes | str) -> Token:
        token = super().get_validated_token(raw_token)
        if is_revoked(token):
            raise InvalidToken("Token has been revoked.")
        return token

    def authenticate(self, request: Request) -> tuple[Any, Token] | None:
        result = super().authenticate(request)
        if result is not None:
            code = get_user_language(result[0].pk)
            if code in dict(settings.LANGUAGES):
                translation.activate(code)
        return result
