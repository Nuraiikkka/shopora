import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product
from apps.users.models import User

pytestmark = pytest.mark.django_db


def png(name: str = "photo.png") -> SimpleUploadedFile:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


@pytest.fixture(autouse=True)
def media_root(settings: Any, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = tmp_path


# ---------- create, update, delete, permissions ----------


def test_seller_creates_product_with_stock(
    api_client: APIClient, seller: User, make_category: Callable[..., Category]
) -> None:
    category = make_category()
    api_client.force_authenticate(seller)
    response = api_client.post(
        reverse("catalog:product-create"),
        {"name": "Phone X", "category": category.pk, "price": "199.90", "quantity": 7},
        format="json",
    )
    assert response.status_code == 201
    product = Product.objects.get(pk=response.data["id"])
    assert product.seller == seller
    assert product.stock.quantity == 7
    assert product.slug == "phone-x"


def test_customer_and_anonymous_cannot_create(
    api_client: APIClient, customer: User, make_category: Callable[..., Category]
) -> None:
    payload = {"name": "P", "category": make_category().pk, "price": "10"}
    url = reverse("catalog:product-create")
    assert api_client.post(url, payload, format="json").status_code == 401
    api_client.force_authenticate(customer)
    assert api_client.post(url, payload, format="json").status_code == 403


@pytest.mark.parametrize("price", ["0", "-5"])
def test_price_must_be_positive_via_api(
    api_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    price: str,
) -> None:
    api_client.force_authenticate(seller)
    response = api_client.post(
        reverse("catalog:product-create"),
        {"name": "P", "category": make_category().pk, "price": price},
        format="json",
    )
    assert response.status_code == 400


def test_inactive_category_is_rejected(
    api_client: APIClient, seller: User, make_category: Callable[..., Category]
) -> None:
    hidden = make_category("Hidden", is_active=False)
    api_client.force_authenticate(seller)
    response = api_client.post(
        reverse("catalog:product-create"),
        {"name": "P", "category": hidden.pk, "price": "10"},
        format="json",
    )
    assert response.status_code == 400


def test_seller_edits_only_own_product(
    api_client: APIClient,
    seller: User,
    other_seller: User,
    admin_user: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category())
    url = reverse("catalog:product-update", args=[product.pk])

    api_client.force_authenticate(other_seller)
    assert api_client.patch(url, {"name": "Hacked"}, format="json").status_code == 403

    api_client.force_authenticate(seller)
    assert api_client.patch(url, {"price": "250.00"}, format="json").status_code == 200

    api_client.force_authenticate(admin_user)
    assert api_client.patch(url, {"name": "By admin"}, format="json").status_code == 200
    product.refresh_from_db()
    assert product.name == "By admin" and str(product.price) == "250.00"


def test_delete_deactivates_and_hides_product(
    api_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category())
    api_client.force_authenticate(seller)
    response = api_client.delete(reverse("catalog:product-delete", args=[product.pk]))
    assert response.status_code == 204
    product.refresh_from_db()
    assert product.is_active is False
    api_client.force_authenticate(None)
    assert api_client.get(reverse("catalog:product-list")).data["count"] == 0
    assert (
        api_client.get(reverse("catalog:product-detail", args=[product.pk])).status_code
        == 404
    )


def test_seller_sees_own_products_including_inactive(
    api_client: APIClient,
    seller: User,
    other_seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    category = make_category()
    make_product(seller, category, name="Mine")
    make_product(seller, category, name="Mine hidden", is_active=False)
    make_product(other_seller, category, name="Theirs")
    api_client.force_authenticate(seller)
    url = reverse("catalog:product-mine")
    assert api_client.get(url).data["count"] == 2
    assert api_client.get(url, {"is_active": "false"}).data["count"] == 1


def test_stock_update_by_owner_only(
    api_client: APIClient,
    seller: User,
    other_seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category(), quantity=1)
    url = reverse("catalog:product-stock", args=[product.pk])
    api_client.force_authenticate(other_seller)
    assert api_client.patch(url, {"quantity": 99}, format="json").status_code == 403
    api_client.force_authenticate(seller)
    assert api_client.patch(url, {"quantity": 50}, format="json").status_code == 200
    product.stock.refresh_from_db()
    assert product.stock.quantity == 50
    assert api_client.patch(url, {"quantity": -1}, format="json").status_code == 400


# ---------- images ----------


def test_first_image_becomes_main_and_new_main_replaces_it(
    api_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category())
    api_client.force_authenticate(seller)
    url = reverse("catalog:product-image-create", args=[product.pk])

    first = api_client.post(url, {"image": png("a.png")}, format="multipart")
    second = api_client.post(url, {"image": png("b.png")}, format="multipart")
    assert first.status_code == 201 and first.data["is_main"] is True
    assert second.data["is_main"] is False

    third = api_client.post(
        url, {"image": png("c.png"), "is_main": True}, format="multipart"
    )
    assert third.data["is_main"] is True
    assert list(product.images.filter(is_main=True).values_list("id", flat=True)) == [
        third.data["id"]
    ]


def test_image_upload_and_delete_are_owner_only(
    api_client: APIClient,
    seller: User,
    other_seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category())
    upload = reverse("catalog:product-image-create", args=[product.pk])

    api_client.force_authenticate(other_seller)
    assert (
        api_client.post(upload, {"image": png()}, format="multipart").status_code == 403
    )

    api_client.force_authenticate(seller)
    image_id = api_client.post(upload, {"image": png()}, format="multipart").data["id"]
    delete = reverse("catalog:product-image-delete", args=[image_id])
    api_client.force_authenticate(other_seller)
    assert api_client.delete(delete).status_code == 403
    api_client.force_authenticate(seller)
    assert api_client.delete(delete).status_code == 204


def test_not_an_image_is_rejected(
    api_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category())
    api_client.force_authenticate(seller)
    fake = SimpleUploadedFile("x.png", b"not an image", content_type="image/png")
    response = api_client.post(
        reverse("catalog:product-image-create", args=[product.pk]),
        {"image": fake},
        format="multipart",
    )
    assert response.status_code == 400


# ---------- public list: filters, sorting, queries ----------


@pytest.fixture
def shop(
    seller: User,
    other_seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> dict[str, Any]:
    electronics = make_category("Electronics")
    phones = make_category("Phones", parent=electronics)
    books = make_category("Books")
    return {
        "electronics": electronics,
        "phones": phones,
        "books": books,
        "cheap_phone": make_product(seller, phones, "Cheap phone", "50.00", 5),
        "pricey_phone": make_product(seller, phones, "Pricey phone", "900.00", 0),
        "novel": make_product(other_seller, books, "Great novel", "15.50", 3),
    }


def names(response: Any) -> list[str]:
    return [item["name"] for item in response.data["results"]]


def test_list_is_public_and_paginated(
    api_client: APIClient, shop: dict[str, Any]
) -> None:
    response = api_client.get(reverse("catalog:product-list"))
    assert response.status_code == 200
    assert response.data["count"] == 3
    assert {"price", "category", "main_image", "in_stock"} <= set(
        response.data["results"][0]
    )


def test_filter_by_price_range(api_client: APIClient, shop: dict[str, Any]) -> None:
    url = reverse("catalog:product-list")
    response = api_client.get(url, {"min_price": "20", "max_price": "100"})
    assert names(response) == ["Cheap phone"]


def test_filter_rejects_inverted_price_range(
    api_client: APIClient, shop: dict[str, Any]
) -> None:
    response = api_client.get(
        reverse("catalog:product-list"), {"min_price": "100", "max_price": "10"}
    )
    assert response.status_code == 400


def test_filter_by_category_includes_subcategories(
    api_client: APIClient, shop: dict[str, Any]
) -> None:
    url = reverse("catalog:product-list")
    response = api_client.get(url, {"category": shop["electronics"].pk})
    assert sorted(names(response)) == ["Cheap phone", "Pricey phone"]
    assert names(api_client.get(url, {"category": shop["books"].pk})) == ["Great novel"]


def test_filter_by_stock(api_client: APIClient, shop: dict[str, Any]) -> None:
    url = reverse("catalog:product-list")
    assert sorted(names(api_client.get(url, {"in_stock": "true"}))) == [
        "Cheap phone",
        "Great novel",
    ]
    assert names(api_client.get(url, {"in_stock": "false"})) == ["Pricey phone"]


def test_filter_by_seller_and_search(
    api_client: APIClient, shop: dict[str, Any], other_seller: User
) -> None:
    url = reverse("catalog:product-list")
    assert names(api_client.get(url, {"seller": other_seller.pk})) == ["Great novel"]
    assert names(api_client.get(url, {"search": "PRICEY"})) == ["Pricey phone"]


def test_sorting_by_price(api_client: APIClient, shop: dict[str, Any]) -> None:
    url = reverse("catalog:product-list")
    assert names(api_client.get(url, {"ordering": "price"})) == [
        "Great novel",
        "Cheap phone",
        "Pricey phone",
    ]
    assert names(api_client.get(url, {"ordering": "-price"}))[0] == "Pricey phone"
    assert api_client.get(url, {"ordering": "color"}).status_code == 400


def test_inactive_category_hides_its_products(
    api_client: APIClient, shop: dict[str, Any]
) -> None:
    shop["books"].is_active = False
    shop["books"].save()
    response = api_client.get(reverse("catalog:product-list"))
    assert "Great novel" not in names(response)


def test_list_does_not_run_n_plus_one_queries(
    api_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
    django_assert_max_num_queries: Callable[..., Any],
) -> None:
    category = make_category()
    for index in range(12):
        product = make_product(seller, category, f"Item {index}")
        product.images.create(image=f"img{index}.png", is_main=True)
    with django_assert_max_num_queries(4):
        response = api_client.get(reverse("catalog:product-list"))
    assert response.data["count"] == 12
    assert response.data["results"][0]["main_image"].endswith(".png")


def test_detail_returns_images_and_stock(
    api_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    product = make_product(seller, make_category(), quantity=4)
    product.images.create(image="a.png", is_main=True)
    response = api_client.get(reverse("catalog:product-detail", args=[product.pk]))
    assert response.status_code == 200
    assert response.data["stock"] == {
        "quantity": 4,
        "low_stock_threshold": 5,
        "in_stock": True,
    }
    assert len(response.data["images"]) == 1
