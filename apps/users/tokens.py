"""Token revocation stored in Redis (through the Django cache).

Two mechanisms:
* a blacklist of single tokens by ``jti``, kept until the token would expire anyway;
* a per user version number. Every token carries the version it was issued with,
  raising the version kills all older tokens of that user at once.
"""

import time

from django.core.cache import cache
from rest_framework_simplejwt.tokens import Token


def _blacklist_key(jti: str) -> str:
    return f"jwt:blacklist:{jti}"


def _version_key(user_id: int | str) -> str:
    return f"jwt:version:{user_id}"


def current_version(user_id: int | str) -> int:
    return int(cache.get(_version_key(user_id), 0))


def revoke_all_tokens(user_id: int | str) -> None:
    key = _version_key(user_id)
    cache.add(key, 0, None)
    cache.incr(key)


def blacklist_token(token: Token) -> None:
    ttl = int(token["exp"]) - int(time.time())
    if ttl > 0:
        cache.set(_blacklist_key(token["jti"]), 1, ttl)


def is_revoked(token: Token) -> bool:
    if cache.get(_blacklist_key(token["jti"])) is not None:
        return True
    user_id = token.payload.get("user_id")
    return int(token.payload.get("ver", 0)) != current_version(user_id)
