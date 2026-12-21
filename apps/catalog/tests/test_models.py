from collections.abc import Callable
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.catalog.models import Category, Product, ProductImage
from apps.users.models import User

pytestmark = pytest.mark.django_db


def test_slug_is_generated_and_unique(make_category: Callable[..., Category]) -> None:
    first = make_category("Home Goods")
    second = Category.objects.create(name="Home Goods", parent=first)
    assert first.slug == "home-goods"
    assert second.slug.startswith("home-goods-") and second.slug != first.slug


def test_cyrillic_name_gets_a_slug(make_category: Callable[..., Category]) -> None:
    assert make_category("Телефоны").slug == "телефоны"


def test_price_must_be_positive(
    seller: User, make_category: Callable[..., Category]
) -> None:
    category = make_category()
    with pytest.raises(IntegrityError), transaction.atomic():
        Product.objects.create(
            seller=seller, category=category, name="Free", price=Decimal("0")
        )


def test_category_cannot_be_its_own_parent(
    make_category: Callable[..., Category],
) -> None:
    category = make_category()
    category.parent = category
    with pytest.raises(IntegrityError), transaction.atomic():
        category.save()


def test_root_category_names_are_unique(make_category: Callable[..., Category]) -> None:
    make_category("Toys")
    with pytest.raises(IntegrityError), transaction.atomic():
        make_category("Toys")


def test_only_one_main_image_per_product(
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category())
    ProductImage.objects.create(product=product, image="a.png", is_main=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductImage.objects.create(product=product, image="b.png", is_main=True)
