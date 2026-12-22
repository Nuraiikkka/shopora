import threading
import time
from collections.abc import Iterator

import pytest
import redis
from django.core.cache import cache

from apps.core.exceptions import LockNotAcquiredError
from apps.core.locks import distributed_lock, multi_lock


def run_exclusive_counter(lock_name: str, workers: int = 8) -> int:
    """Many threads do read, sleep, write. Without a lock updates are lost."""
    state = {"value": 0}

    def work() -> None:
        with distributed_lock(lock_name):
            current = state["value"]
            time.sleep(0.01)
            state["value"] = current + 1

    threads = [threading.Thread(target=work) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return state["value"]


def test_lock_makes_a_critical_section_exclusive() -> None:
    assert run_exclusive_counter("counter") == 8


def test_busy_lock_raises_after_waiting() -> None:
    with distributed_lock("busy"):
        with pytest.raises(LockNotAcquiredError):
            with distributed_lock("busy", wait=0):
                pass


def test_lock_is_released_after_an_error() -> None:
    with pytest.raises(RuntimeError):
        with distributed_lock("boom"):
            raise RuntimeError
    with distributed_lock("boom", wait=0):
        pass


def test_multi_lock_takes_locks_in_one_order() -> None:
    """Opposite orders from two threads must not deadlock."""
    done: list[str] = []

    def work(names: list[str], label: str) -> None:
        with multi_lock(names, wait=3):
            time.sleep(0.02)
            done.append(label)

    first = threading.Thread(target=work, args=(["a", "b"], "first"))
    second = threading.Thread(target=work, args=(["b", "a"], "second"))
    first.start()
    second.start()
    first.join(5)
    second.join(5)
    assert sorted(done) == ["first", "second"]


# ---------- the same lock on a real Redis ----------


@pytest.fixture
def real_redis(settings) -> Iterator[None]:  # type: ignore[no-untyped-def]
    url = "redis://localhost:6379/15"
    try:
        client = redis.Redis.from_url(url)
        client.ping()
    except redis.RedisError:
        pytest.skip("Redis is not running")
    settings.CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": url,
            "KEY_PREFIX": "shopora-test",
            "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
        }
    }
    cache.delete_pattern("*")  # only keys with our test prefix
    yield
    cache.delete_pattern("*")


def test_redis_lock_is_exclusive(real_redis: None) -> None:
    assert hasattr(cache, "lock")
    assert run_exclusive_counter("redis-counter") == 8


def test_redis_lock_blocks_a_second_holder(real_redis: None) -> None:
    with distributed_lock("redis-busy"):
        with pytest.raises(LockNotAcquiredError):
            with distributed_lock("redis-busy", wait=0.1):  # type: ignore[arg-type]
                pass
