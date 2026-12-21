from collections.abc import Callable
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=5)


@pytest.fixture
def customer_client(api_client: APIClient, customer: User) -> APIClient:
    api_client.force_authenticate(customer)
    return api_client


def add(client: APIClient, product: Product, quantity: int = 1) -> Any:
    return client.post(
        reverse("cart:item-create"),
        {"product": product.pk, "quantity": quantity},
        format="json",
    )


# ---------- access ----------


def test_cart_requires_login(api_client: APIClient) -> None:
    assert api_client.get(reverse("cart:detail")).status_code == 401


def test_only_customers_have_a_cart(
    api_client: APIClient, seller: User, admin_user: User, phone: Product
) -> None:
    for user in (seller, admin_user):
        api_client.force_authenticate(user)
        assert api_client.get(reverse("cart:detail")).status_code == 403
        assert add(api_client, phone).status_code == 403


def test_empty_cart_is_created_on_first_read(
    customer_client: APIClient, customer: User
) -> None:
    response = customer_client.get(reverse("cart:detail"))
    assert response.status_code == 200
    assert response.data["items"] == []
    assert str(response.data["total"]) == "0.00"
    assert Cart.objects.filter(user=customer).count() == 1


# ---------- add ----------


def test_add_item_and_read_cart(customer_client: APIClient, phone: Product) -> None:
    assert add(customer_client, phone, 2).status_code == 201
    cart = customer_client.get(reverse("cart:detail")).data
    assert cart["items_count"] == 2
    assert str(cart["total"]) == "200.00"
    item = cart["items"][0]
    assert item["product_name"] == "Phone"
    assert item["available_quantity"] == 5
    assert item["is_available"] is True
    assert str(item["line_total"]) == "200.00"


def test_adding_same_product_merges_quantity(
    customer_client: APIClient, phone: Product, customer: User
) -> None:
    add(customer_client, phone, 2)
    response = add(customer_client, phone, 2)
    assert response.status_code == 201
    assert response.data["quantity"] == 4
    assert CartItem.objects.filter(cart__user=customer).count() == 1


def test_cannot_add_more_than_stock(customer_client: APIClient, phone: Product) -> None:
    assert add(customer_client, phone, 6).status_code == 400
    assert add(customer_client, phone, 4).status_code == 201
    assert add(customer_client, phone, 2).status_code == 400


def test_cannot_add_out_of_stock_product(
    customer_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    empty = make_product(seller, make_category("Empty"), "Empty", quantity=0)
    assert add(customer_client, empty).status_code == 400


@pytest.mark.parametrize("quantity", [0, -1, 1000])
def test_quantity_bounds(
    customer_client: APIClient, phone: Product, quantity: int
) -> None:
    assert add(customer_client, phone, quantity).status_code == 400


def test_cannot_add_inactive_or_unknown_product(
    customer_client: APIClient, phone: Product
) -> None:
    phone.is_active = False
    phone.save()
    assert add(customer_client, phone).status_code == 400
    response = customer_client.post(
        reverse("cart:item-create"), {"product": 99999, "quantity": 1}, format="json"
    )
    assert response.status_code == 400


# ---------- update, delete, clear ----------


def test_update_quantity(customer_client: APIClient, phone: Product) -> None:
    item_id = add(customer_client, phone, 1).data["id"]
    url = reverse("cart:item-update", args=[item_id])
    assert customer_client.patch(url, {"quantity": 3}, format="json").status_code == 200
    assert CartItem.objects.get(pk=item_id).quantity == 3


def test_update_is_checked_against_stock(
    customer_client: APIClient, phone: Product
) -> None:
    item_id = add(customer_client, phone, 1).data["id"]
    url = reverse("cart:item-update", args=[item_id])
    assert customer_client.patch(url, {"quantity": 6}, format="json").status_code == 400
    assert customer_client.patch(url, {"quantity": 0}, format="json").status_code == 400


def test_delete_item(customer_client: APIClient, phone: Product) -> None:
    item_id = add(customer_client, phone).data["id"]
    response = customer_client.delete(reverse("cart:item-delete", args=[item_id]))
    assert response.status_code == 204
    assert not CartItem.objects.filter(pk=item_id).exists()


def test_clear_cart(
    customer_client: APIClient,
    phone: Product,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    add(customer_client, phone)
    add(customer_client, make_product(seller, make_category("Other"), "Other"))
    assert customer_client.delete(reverse("cart:clear")).status_code == 204
    assert customer_client.get(reverse("cart:detail")).data["items"] == []


def test_user_cannot_touch_someone_elses_item(
    api_client: APIClient,
    customer: User,
    create_user: Callable[..., User],
    phone: Product,
) -> None:
    api_client.force_authenticate(customer)
    item_id = add(api_client, phone).data["id"]

    api_client.force_authenticate(create_user(email="intruder@example.com"))
    assert (
        api_client.patch(
            reverse("cart:item-update", args=[item_id]), {"quantity": 2}, format="json"
        ).status_code
        == 404
    )
    assert (
        api_client.delete(reverse("cart:item-delete", args=[item_id])).status_code
        == 404
    )
    assert api_client.get(reverse("cart:detail")).data["items"] == []


def test_carts_are_separate_per_user(
    api_client: APIClient,
    customer: User,
    create_user: Callable[..., User],
    phone: Product,
) -> None:
    api_client.force_authenticate(customer)
    add(api_client, phone, 2)
    api_client.force_authenticate(create_user(email="second@example.com"))
    assert api_client.get(reverse("cart:detail")).data["items_count"] == 0


# ---------- cart reflects the catalog ----------


def test_cart_uses_the_current_product_price(
    customer_client: APIClient, phone: Product
) -> None:
    add(customer_client, phone, 2)
    phone.price = 150
    phone.save()
    cart = customer_client.get(reverse("cart:detail")).data
    assert str(cart["total"]) == "300.00"


def test_cart_flags_items_that_are_no_longer_available(
    customer_client: APIClient, phone: Product
) -> None:
    add(customer_client, phone, 4)
    phone.stock.quantity = 2
    phone.stock.save()
    item = customer_client.get(reverse("cart:detail")).data["items"][0]
    assert item["is_available"] is False
    assert item["available_quantity"] == 2

    phone.stock.quantity = 10
    phone.stock.save()
    phone.is_active = False
    phone.save()
    item = customer_client.get(reverse("cart:detail")).data["items"][0]
    assert item["is_available"] is False


def test_cart_detail_has_no_n_plus_one(
    customer_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
    django_assert_max_num_queries: Callable[..., Any],
) -> None:
    category = make_category()
    for index in range(10):
        add(customer_client, make_product(seller, category, f"Item {index}"))
    with django_assert_max_num_queries(4):
        response = customer_client.get(reverse("cart:detail"))
    assert response.data["items_count"] == 10


# ---------- database constraints ----------


def test_one_row_per_product_in_a_cart(customer: User, phone: Product) -> None:
    cart = Cart.objects.create(user=customer)
    CartItem.objects.create(cart=cart, product=phone, quantity=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        CartItem.objects.create(cart=cart, product=phone, quantity=1)


def test_quantity_must_be_positive_in_database(customer: User, phone: Product) -> None:
    cart = Cart.objects.create(user=customer)
    with pytest.raises(IntegrityError), transaction.atomic():
        CartItem.objects.create(cart=cart, product=phone, quantity=0)
