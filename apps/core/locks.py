"""Distributed locks on top of the Django cache.

With django-redis the lock lives in Redis and works across processes and
servers. With any other cache (tests use local memory) a thread lock is used,
which is enough for one process.
"""

import threading
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager

from django.conf import settings
from django.core.cache import cache

from .exceptions import LockNotAcquiredError

_local_locks: dict[str, threading.Lock] = {}
_local_guard = threading.Lock()


def _local_lock(name: str) -> threading.Lock:
    with _local_guard:
        return _local_locks.setdefault(name, threading.Lock())


@contextmanager
def distributed_lock(
    name: str, timeout: float | None = None, wait: float | None = None
) -> Iterator[None]:
    """Holds the lock ``name``. ``timeout`` frees it if the holder dies."""
    timeout = settings.LOCK_TIMEOUT_SECONDS if timeout is None else timeout
    wait = settings.LOCK_WAIT_SECONDS if wait is None else wait
    if hasattr(cache, "lock"):
        lock = cache.lock(f"lock:{name}", timeout=timeout, blocking_timeout=wait)
        if not lock.acquire():
            raise LockNotAcquiredError()
        try:
            yield
        finally:
            try:
                lock.release()
            except Exception:  # noqa: BLE001 - lock already expired, nothing to free
                pass
        return

    local = _local_lock(name)
    if not local.acquire(timeout=wait):
        raise LockNotAcquiredError()
    try:
        yield
    finally:
        local.release()


@contextmanager
def multi_lock(
    names: list[str], timeout: float | None = None, wait: float | None = None
) -> Iterator[None]:
    """Takes several locks. Names are sorted: the same order everywhere means
    two requests can never wait for each other (no deadlock)."""
    with ExitStack() as stack:
        for name in sorted(set(names)):
            stack.enter_context(distributed_lock(name, timeout, wait))
        yield
