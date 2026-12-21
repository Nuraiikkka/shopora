from collections.abc import Callable
from typing import Any

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.users.models import Profile, Role, User

PASSWORD = "Str0ng-pass-123"


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    cache.clear()


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def create_user(db: Any) -> Callable[..., User]:
    def factory(
        email: str = "user@example.com",
        role: str = Role.CUSTOMER,
        verified: bool = True,
        **extra: Any,
    ) -> User:
        user = User.objects.create_user(
            email=email,
            password=PASSWORD,
            role=role,
            is_email_verified=verified,
            **extra,
        )
        Profile.objects.create(user=user)
        return user

    return factory


@pytest.fixture
def auth_client(api_client: APIClient, create_user: Callable[..., User]) -> APIClient:
    api_client.force_authenticate(create_user())
    return api_client
