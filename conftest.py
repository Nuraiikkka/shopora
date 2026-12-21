from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product, Stock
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


@pytest.fixture
def seller(create_user: Callable[..., User]) -> User:
    return create_user(email="seller@example.com", role=Role.SELLER)


@pytest.fixture
def other_seller(create_user: Callable[..., User]) -> User:
    return create_user(email="seller2@example.com", role=Role.SELLER)


@pytest.fixture
def admin_user(create_user: Callable[..., User]) -> User:
    return create_user(email="admin@example.com", role=Role.ADMIN)


@pytest.fixture
def customer(create_user: Callable[..., User]) -> User:
    return create_user(email="customer@example.com")


@pytest.fixture
def make_category(db: Any) -> Callable[..., Category]:
    def factory(name: str = "Phones", **extra: Any) -> Category:
        return Category.objects.create(name=name, **extra)

    return factory


@pytest.fixture
def make_product(db: Any) -> Callable[..., Product]:
    def factory(
        seller: User,
        category: Category,
        name: str = "Phone",
        price: str = "100.00",
        quantity: int = 10,
        **extra: Any,
    ) -> Product:
        product = Product.objects.create(
            seller=seller,
            category=category,
            name=name,
            price=Decimal(price),
            **extra,
        )
        Stock.objects.create(product=product, quantity=quantity)
        return product

    return factory
