"""Version based cache invalidation.

Every cached response key contains the current version of its namespace.
Bumping the version makes all old keys unreachable at once, so there is no need
to find and delete them. They simply expire by TTL.
"""

from django.core.cache import cache
from django.db import transaction


def _version_key(namespace: str) -> str:
    return f"cache:version:{namespace}"


def namespace_version(namespace: str) -> int:
    key = _version_key(namespace)
    cache.add(key, 1, None)
    return int(cache.get(key, 1))


def bump_namespace(namespace: str) -> None:
    key = _version_key(namespace)
    cache.add(key, 1, None)
    cache.incr(key)


def bump_namespace_on_commit(namespace: str) -> None:
    """Invalidate only after the data is really saved.

    If the version changed before the commit, a parallel request could cache the
    old data under the new version and serve it until the TTL ends.
    """
    transaction.on_commit(lambda: bump_namespace(namespace))
