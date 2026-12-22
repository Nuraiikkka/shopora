from collections.abc import Callable
from typing import Any

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.models import Product
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_many
from apps.orders.models import Order
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=10)


def login(client: APIClient, user: User) -> APIClient:
    client.force_authenticate(user)
    return client


# ---------- own notifications ----------


def test_requires_login(api_client: APIClient) -> None:
    assert api_client.get(reverse("notifications:list")).status_code == 401


def test_user_sees_only_own_notifications(
    api_client: APIClient, customer: User, seller: User
) -> None:
    notify(customer, "Mine")
    notify(seller, "Not mine")
    response = login(api_client, customer).get(reverse("notifications:list"))
    assert [row["title"] for row in response.data["results"]] == ["Mine"]


def test_filters(api_client: APIClient, customer: User) -> None:
    notify(customer, "A", kind="order")
    read = notify(customer, "B", kind="payment")
    Notification.objects.filter(pk=read.pk).update(is_read=True)
    client = login(api_client, customer)
    url = reverse("notifications:list")
    assert client.get(url, {"is_read": "false"}).data["count"] == 1
    assert client.get(url, {"kind": "payment"}).data["count"] == 1
    assert client.get(url, {"kind": "bogus"}).status_code == 400


def test_unread_count_and_read_all(api_client: APIClient, customer: User) -> None:
    for n in range(3):
        notify(customer, f"N{n}")
    client = login(api_client, customer)
    assert client.get(reverse("notifications:unread-count")).data == {"unread": 3}
    assert client.post(reverse("notifications:read-all")).data == {"unread": 0}
    assert client.get(reverse("notifications:unread-count")).data == {"unread": 0}


def test_read_all_does_not_touch_other_users(
    api_client: APIClient, customer: User, seller: User
) -> None:
    notify(seller, "Seller note")
    login(api_client, customer).post(reverse("notifications:read-all"))
    assert Notification.objects.get(user=seller).is_read is False


def test_mark_one_as_read(api_client: APIClient, customer: User) -> None:
    note = notify(customer, "Hello")
    response = login(api_client, customer).patch(
        reverse("notifications:read", args=[note.pk])
    )
    assert response.status_code == 200
    note.refresh_from_db()
    assert note.is_read is True


def test_cannot_touch_a_foreign_notification(
    api_client: APIClient, customer: User, seller: User
) -> None:
    note = notify(seller, "Private")
    client = login(api_client, customer)
    assert (
        client.patch(reverse("notifications:read", args=[note.pk])).status_code == 404
    )
    assert (
        client.delete(reverse("notifications:delete", args=[note.pk])).status_code
        == 404
    )
    assert Notification.objects.filter(pk=note.pk, is_read=False).exists()


def test_delete_own_notification(api_client: APIClient, customer: User) -> None:
    note = notify(customer, "Bye")
    response = login(api_client, customer).delete(
        reverse("notifications:delete", args=[note.pk])
    )
    assert response.status_code == 204
    assert Notification.objects.count() == 0


# ---------- broadcast ----------


def test_admin_broadcasts_to_everyone(
    api_client: APIClient, admin_user: User, customer: User, seller: User
) -> None:
    response = login(api_client, admin_user).post(
        reverse("notifications:broadcast"), {"title": "Sale!"}, format="json"
    )
    assert response.status_code == 201
    assert response.data["sent"] == 3
    assert Notification.objects.filter(title="Sale!").count() == 3


def test_broadcast_to_one_role(
    api_client: APIClient, admin_user: User, customer: User, seller: User
) -> None:
    login(api_client, admin_user).post(
        reverse("notifications:broadcast"),
        {"title": "Sellers only", "role": "seller"},
        format="json",
    )
    assert list(Notification.objects.values_list("user", flat=True)) == [seller.pk]


def test_broadcast_skips_inactive_users(
    api_client: APIClient, admin_user: User, customer: User
) -> None:
    User.objects.filter(pk=customer.pk).update(is_active=False)
    response = login(api_client, admin_user).post(
        reverse("notifications:broadcast"), {"title": "Hi"}, format="json"
    )
    assert response.data["sent"] == 1


def test_only_admin_broadcasts(
    api_client: APIClient, customer: User, seller: User
) -> None:
    for user in (customer, seller):
        response = login(api_client, user).post(
            reverse("notifications:broadcast"), {"title": "Spam"}, format="json"
        )
        assert response.status_code == 403


def test_broadcast_validates_input(api_client: APIClient, admin_user: User) -> None:
    client = login(api_client, admin_user)
    url = reverse("notifications:broadcast")
    assert client.post(url, {}, format="json").status_code == 400
    assert (
        client.post(url, {"title": "x", "role": "boss"}, format="json").status_code
        == 400
    )


def test_notify_many_does_not_duplicate_recipients(customer: User) -> None:
    assert notify_many([customer, customer.pk, customer], "Once") == 1
    assert Notification.objects.count() == 1


# ---------- events from other apps ----------


def test_checkout_notifies_buyer_and_seller(
    place_order: Callable[..., Order], customer: User, seller: User, phone: Product
) -> None:
    order = place_order(customer, [(phone, 1)])
    assert Notification.objects.filter(user=customer, kind="order").count() == 1
    seller_note = Notification.objects.get(user=seller)
    assert str(order.pk) in seller_note.title


def test_payment_and_shipping_notify_the_buyer(
    api_client: APIClient,
    place_order: Callable[..., Order],
    customer: User,
    seller: User,
    phone: Product,
) -> None:
    order = place_order(customer, [(phone, 1)])
    login(api_client, customer).post(
        reverse("payments:pay", args=[order.pk]), {"simulate": "fail"}, format="json"
    )
    login(api_client, customer).post(
        reverse("payments:pay", args=[order.pk]), format="json"
    )
    login(api_client, seller).post(
        reverse("orders:status", args=[order.pk]), {"status": "shipped"}
    )
    titles = list(
        Notification.objects.filter(user=customer)
        .order_by("id")
        .values_list("title", flat=True)
    )
    assert any("failed" in t for t in titles)
    assert any("paid" in t for t in titles)
    assert any("shipped" in t for t in titles)


def test_rolled_back_checkout_leaves_no_notifications(
    api_client: APIClient,
    place_order: Callable[..., Order],
    customer: User,
    seller: User,
    phone: Product,
) -> None:
    phone.stock.quantity = 0
    phone.stock.save()
    client = login(api_client, customer)
    from apps.cart.models import Cart, CartItem

    cart, _created = Cart.objects.get_or_create(user=customer)
    CartItem.objects.create(cart=cart, product=phone, quantity=1)
    response = client.post(reverse("orders:checkout"), {}, format="json")
    assert response.status_code == 400
    assert Notification.objects.count() == 0
