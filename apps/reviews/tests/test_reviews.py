from collections.abc import Callable
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.models import Product
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderStatus
from apps.reviews.models import Review
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Any],
    make_product: Callable[..., Product],
) -> Product:
    return make_product(seller, make_category(), "Phone", "100.00", quantity=10)


@pytest.fixture
def bought(place_order: Callable[..., Order], customer: User, phone: Product) -> Order:
    """A delivered order: the customer may review the phone."""
    order = place_order(customer, [(phone, 1)])
    Order.objects.filter(pk=order.pk).update(status=OrderStatus.DELIVERED)
    return order


def login(client: APIClient, user: User) -> APIClient:
    client.force_authenticate(user)
    return client


def post_review(
    client: APIClient, product: Product, rating: int = 5, **extra: Any
) -> Any:
    return client.post(
        reverse("reviews:create"),
        {"product": product.pk, "rating": rating, **extra},
        format="json",
    )


def make_review(user: User, product: Product, rating: int = 4) -> Review:
    return Review.objects.create(user=user, product=product, rating=rating, text="ok")


# ---------- creating ----------


def test_review_after_delivery_is_created(
    api_client: APIClient, customer: User, phone: Product, bought: Order
) -> None:
    response = post_review(login(api_client, customer), phone, 5, text="Great")
    assert response.status_code == 201
    review = Review.objects.get()
    assert (review.user, review.product, review.rating) == (customer, phone, 5)


def test_seller_is_notified_about_a_review(
    api_client: APIClient, customer: User, seller: User, phone: Product, bought: Order
) -> None:
    post_review(login(api_client, customer), phone, 4)
    note = Notification.objects.filter(user=seller, kind="review").get()
    assert "4/5" in note.body


def test_review_without_purchase_is_rejected(
    api_client: APIClient, customer: User, phone: Product
) -> None:
    response = post_review(login(api_client, customer), phone)
    assert response.status_code == 400
    assert "product" in response.data


@pytest.mark.parametrize(
    "status", [OrderStatus.PENDING, OrderStatus.PAID, OrderStatus.SHIPPED]
)
def test_undelivered_order_does_not_allow_a_review(
    api_client: APIClient, customer: User, phone: Product, bought: Order, status: str
) -> None:
    Order.objects.filter(pk=bought.pk).update(status=status)
    assert post_review(login(api_client, customer), phone).status_code == 400


def test_cancelled_order_does_not_allow_a_review(
    api_client: APIClient, customer: User, phone: Product, bought: Order
) -> None:
    Order.objects.filter(pk=bought.pk).update(status=OrderStatus.CANCELLED)
    assert post_review(login(api_client, customer), phone).status_code == 400


def test_someone_elses_purchase_does_not_count(
    api_client: APIClient,
    create_user: Callable[..., User],
    phone: Product,
    bought: Order,
) -> None:
    other = create_user(email="other@example.com")
    assert post_review(login(api_client, other), phone).status_code == 400


def test_second_review_for_a_product_is_rejected(
    api_client: APIClient, customer: User, phone: Product, bought: Order
) -> None:
    client = login(api_client, customer)
    assert post_review(client, phone).status_code == 201
    assert post_review(client, phone).status_code == 400
    assert Review.objects.count() == 1


@pytest.mark.parametrize("rating", [0, 6, -1])
def test_rating_must_be_between_1_and_5(
    api_client: APIClient, customer: User, phone: Product, bought: Order, rating: int
) -> None:
    assert post_review(login(api_client, customer), phone, rating).status_code == 400


def test_only_customers_write_reviews(
    api_client: APIClient, seller: User, admin_user: User, phone: Product
) -> None:
    for user in (seller, admin_user):
        assert post_review(login(api_client, user), phone).status_code == 403
    assert post_review(APIClient(), phone).status_code == 401


def test_database_rejects_a_bad_rating_and_duplicates(
    customer: User, phone: Product
) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        Review.objects.create(user=customer, product=phone, rating=9)
    make_review(customer, phone)
    with pytest.raises(IntegrityError), transaction.atomic():
        make_review(customer, phone)


# ---------- reading ----------


def test_reviews_are_public_and_filterable(
    api_client: APIClient,
    customer: User,
    create_user: Callable[..., User],
    phone: Product,
) -> None:
    other = create_user(email="other@example.com")
    make_review(customer, phone, 2)
    make_review(other, phone, 5)
    url = reverse("reviews:list")

    assert api_client.get(url).data["count"] == 2
    assert api_client.get(url, {"min_rating": 4}).data["count"] == 1
    best_first = api_client.get(url, {"ordering": "-rating"}).data["results"]
    assert [row["rating"] for row in best_first] == [5, 2]
    assert api_client.get(url, {"rating": 9}).status_code == 400
    assert api_client.get(url, {"product": phone.pk}).data["count"] == 2


def test_author_is_shown_without_the_full_email(
    api_client: APIClient, customer: User, phone: Product
) -> None:
    review = make_review(customer, phone)
    data = api_client.get(reverse("reviews:detail", args=[review.pk])).data
    assert data["author"] == "customer"
    assert "@" not in str(data)


def test_review_list_has_constant_query_count(
    api_client: APIClient,
    create_user: Callable[..., User],
    phone: Product,
    django_assert_max_num_queries: Callable[..., Any],
) -> None:
    for n in range(6):
        make_review(create_user(email=f"u{n}@example.com"), phone)
    with django_assert_max_num_queries(3):
        assert api_client.get(reverse("reviews:list")).status_code == 200


def test_my_reviews(
    api_client: APIClient,
    customer: User,
    create_user: Callable[..., User],
    phone: Product,
) -> None:
    make_review(customer, phone)
    make_review(create_user(email="other@example.com"), phone)
    response = login(api_client, customer).get(reverse("reviews:mine"))
    assert response.data["count"] == 1


# ---------- rating summary ----------


def test_rating_summary_is_computed_in_one_query(
    api_client: APIClient,
    create_user: Callable[..., User],
    phone: Product,
    django_assert_num_queries: Callable[..., Any],
) -> None:
    for n, rating in enumerate([5, 5, 4, 1]):
        make_review(create_user(email=f"u{n}@example.com"), phone, rating)
    url = reverse("reviews:rating", args=[phone.pk])
    api_client.get(url)  # warm up: nothing cached, but keeps the count honest
    with django_assert_num_queries(2):  # product existence + the aggregate
        data = api_client.get(url).data
    assert data["count"] == 4
    assert data["average"] == 3.75
    assert data["distribution"] == {"5": 2, "4": 1, "3": 0, "2": 0, "1": 1}


def test_summary_without_reviews(api_client: APIClient, phone: Product) -> None:
    data = api_client.get(reverse("reviews:rating", args=[phone.pk])).data
    assert data["count"] == 0
    assert data["average"] is None


def test_summary_of_unknown_product_is_404(api_client: APIClient) -> None:
    assert api_client.get(reverse("reviews:rating", args=[999])).status_code == 404


# ---------- update and delete ----------


def test_author_edits_own_review(
    api_client: APIClient, customer: User, phone: Product
) -> None:
    review = make_review(customer, phone, 2)
    response = login(api_client, customer).patch(
        reverse("reviews:update", args=[review.pk]), {"rating": 5}, format="json"
    )
    assert response.status_code == 200
    review.refresh_from_db()
    assert review.rating == 5


def test_review_cannot_be_moved_to_another_product(
    api_client: APIClient, customer: User, phone: Product, seller: User
) -> None:
    review = make_review(customer, phone)
    login(api_client, customer).patch(
        reverse("reviews:update", args=[review.pk]), {"product": 999}, format="json"
    )
    review.refresh_from_db()
    assert review.product == phone


def test_others_cannot_edit_a_review(
    api_client: APIClient,
    create_user: Callable[..., User],
    customer: User,
    admin_user: User,
    phone: Product,
) -> None:
    review = make_review(customer, phone)
    url = reverse("reviews:update", args=[review.pk])
    other = create_user(email="other@example.com")
    assert login(api_client, other).patch(url, {"rating": 1}).status_code == 403
    assert login(api_client, admin_user).patch(url, {"rating": 1}).status_code == 403
    review.refresh_from_db()
    assert review.rating == 4


def test_author_and_admin_can_delete_stranger_cannot(
    api_client: APIClient,
    create_user: Callable[..., User],
    customer: User,
    admin_user: User,
    phone: Product,
) -> None:
    other = create_user(email="other@example.com")
    review = make_review(customer, phone)
    url = reverse("reviews:delete", args=[review.pk])
    assert login(api_client, other).delete(url).status_code == 403
    assert login(api_client, admin_user).delete(url).status_code == 204
    again = make_review(customer, phone)
    url = reverse("reviews:delete", args=[again.pk])
    assert login(api_client, customer).delete(url).status_code == 204
    assert Review.objects.count() == 0
