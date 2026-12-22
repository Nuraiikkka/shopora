import hashlib
import logging
import time
from collections.abc import Callable
from functools import wraps
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.utils import translation
from rest_framework.request import Request
from rest_framework.response import Response

from .cache import namespace_version

logger = logging.getLogger(__name__)


def log_execution_time(func: Callable[..., Any]) -> Callable[..., Any]:
    """Log how long the wrapped function took."""

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.info("%s took %.1f ms", func.__qualname__, elapsed_ms)

    return wrapper


def cache_response(namespace: str, timeout: int | None = None) -> Callable[..., Any]:
    """Cache the data of a successful GET response in the Django cache.

    The key holds the namespace version, host, full URL with query string and
    language, so every filter combination is cached separately. The header
    ``X-Cache`` says HIT or MISS. Use only on public views: the answer must not
    depend on who asks.
    """

    def decorator(method: Callable[..., Response]) -> Callable[..., Response]:
        @wraps(method)
        def wrapper(self: Any, request: Request, *args: Any, **kwargs: Any) -> Response:
            if not settings.RESPONSE_CACHE_ENABLED:
                return method(self, request, *args, **kwargs)
            raw = f"{request.get_host()}|{request.get_full_path()}"
            raw += f"|{translation.get_language()}"
            digest = hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest()
            key = f"resp:{namespace}:v{namespace_version(namespace)}:{digest}"
            data = cache.get(key)
            if data is not None:
                response = Response(data)
                response["X-Cache"] = "HIT"
                return response
            response = method(self, request, *args, **kwargs)
            if response.status_code == 200:
                ttl = timeout or settings.RESPONSE_CACHE_TTL
                cache.set(key, response.data, ttl)
                response["X-Cache"] = "MISS"
            return response

        return wrapper

    return decorator
