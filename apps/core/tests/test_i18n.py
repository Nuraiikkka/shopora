import gettext
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from django.conf import settings
from django.core import mail
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product
from apps.notifications.models import Notification
from apps.users.models import User
from apps.users.tasks import send_otp_message

LOCALE = Path(settings.BASE_DIR) / "locale"
PLACEHOLDER = re.compile(r"%\([a-z_]+\)s")


def catalog(lang: str) -> dict[str, str]:
    with open(LOCALE / lang / "LC_MESSAGES" / "django.mo", "rb") as handle:
        return {
            key: value
            for key, value in gettext.GNUTranslations(handle)._catalog.items()
            if isinstance(key, str) and key
        }


# ---------- the files themselves ----------


def test_three_languages_are_configured() -> None:
    assert [code for code, _name in settings.LANGUAGES] == ["en", "ru", "kk"]


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_every_message_is_translated(lang: str) -> None:
    english = catalog("en")
    translated = catalog(lang)
    assert len(english) > 100
    assert set(english) <= set(translated)
    assert [key for key in english if not translated[key].strip()] == []


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_translations_keep_the_placeholders(lang: str) -> None:
    translated = catalog(lang)
    broken = [
        key
        for key, value in translated.items()
        if sorted(PLACEHOLDER.findall(key)) != sorted(PLACEHOLDER.findall(value))
    ]
    assert broken == []


# ---------- choosing the language of a request ----------


def register(client: APIClient, lang: str | None) -> Any:
    extra = {"HTTP_ACCEPT_LANGUAGE": lang} if lang else {}
    payload = {
        "email": "new@example.com",
        "password": "Str0ng-pass-123",
        "password_confirm": "Different-pass-1",
    }
    return client.post(reverse("users:register"), payload, format="json", **extra)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("en", "Passwords do not match."),
        ("ru", "Пароли не совпадают."),
        ("kk", "Құпиясөздер сәйкес келмейді."),
        ("fr", "Passwords do not match."),  # unknown language: default
        (None, "Passwords do not match."),
    ],
)
def test_error_message_follows_accept_language(
    api_client: APIClient, header: str | None, expected: str
) -> None:
    response = register(api_client, header)
    assert response.status_code == 400
    assert expected in str(response.data)


@pytest.mark.django_db
def test_response_tells_its_language(api_client: APIClient) -> None:
    assert register(api_client, "ru")["Content-Language"] == "ru"


@pytest.mark.django_db
def test_profile_language_beats_the_header(
    api_client: APIClient, customer: User
) -> None:
    customer.profile.language = "kk"
    customer.profile.save()
    # real tokens: force_authenticate would skip the JWT class
    login = api_client.post(
        reverse("users:login"),
        {"email": customer.email, "password": "Str0ng-pass-123"},
    )
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    response = api_client.post(
        reverse("users:change-password"),
        {"old_password": "bad", "new_password": "An0ther-pass-456"},
        HTTP_ACCEPT_LANGUAGE="ru",
    )
    assert response.status_code == 400
    assert "Құпиясөз қате." in str(response.data)


@pytest.mark.django_db
def test_changing_language_in_the_profile_takes_effect_at_once(
    api_client: APIClient, customer: User
) -> None:
    login = api_client.post(
        reverse("users:login"),
        {"email": customer.email, "password": "Str0ng-pass-123"},
    )
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    api_client.patch(reverse("users:me-update"), {"language": "ru"})
    response = api_client.post(
        reverse("users:change-password"),
        {"old_password": "bad", "new_password": "An0ther-pass-456"},
    )
    assert "Неверный пароль." in str(response.data)


# ---------- texts made outside a request ----------


@pytest.mark.django_db
def test_otp_mail_is_written_in_the_requested_language() -> None:
    send_otp_message.delay("a@example.com", "123456", "ru")
    send_otp_message.delay("a@example.com", "123456", "kk")
    assert mail.outbox[0].subject == "Ваш код подтверждения Shopora"
    assert "Ваш код: 123456" in mail.outbox[0].body
    assert mail.outbox[1].subject == "Shopora растау коды"


@pytest.mark.django_db
def test_notification_is_stored_in_the_language_of_the_buyer(
    api_client: APIClient,
    customer: User,
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> None:
    from apps.cart.models import Cart, CartItem

    product = make_product(seller, make_category(), "Phone", quantity=10)
    CartItem.objects.create(
        cart=Cart.objects.create(user=customer), product=product, quantity=1
    )
    api_client.force_authenticate(customer)
    api_client.post(
        reverse("orders:checkout"),
        {
            "shipping_name": "A",
            "shipping_phone": "+77001112233",
            "shipping_city": "Almaty",
            "shipping_address": "Street 1",
        },
        format="json",
        HTTP_ACCEPT_LANGUAGE="ru",
    )
    note = Notification.objects.get(user=customer)
    assert note.title.startswith("Заказ №")


# ---------- translated model fields ----------


@pytest.fixture
def phone(
    seller: User,
    make_category: Callable[..., Category],
    make_product: Callable[..., Product],
) -> Product:
    category = make_category("Phones", name_ru="Телефоны", name_kk="Телефондар")
    return make_product(
        seller,
        category,
        "Smartphone",
        name_ru="Смартфон",
        description="Fast",
        description_ru="Быстрый",
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("header", "name", "category"),
    [
        ("en", "Smartphone", "Phones"),
        ("ru", "Смартфон", "Телефоны"),
        # no Kazakh name for the product: English is the fallback
        ("kk", "Smartphone", "Телефондар"),
    ],
)
def test_product_is_shown_in_the_requested_language(
    api_client: APIClient, phone: Product, header: str, name: str, category: str
) -> None:
    response = api_client.get(
        reverse("catalog:product-list"), HTTP_ACCEPT_LANGUAGE=header
    )
    row = response.data["results"][0]
    assert (row["name"], row["category"]) == (name, category)


@pytest.mark.django_db
def test_detail_translates_the_description(
    api_client: APIClient, phone: Product
) -> None:
    url = reverse("catalog:product-detail", args=[phone.pk])
    ru = api_client.get(url, HTTP_ACCEPT_LANGUAGE="ru").data
    en = api_client.get(url, HTTP_ACCEPT_LANGUAGE="en").data
    assert (ru["description"], en["description"]) == ("Быстрый", "Fast")
    assert ru["category"]["name"] == "Телефоны"


@pytest.mark.django_db
def test_category_names_are_translated(api_client: APIClient, phone: Product) -> None:
    response = api_client.get(
        reverse("catalog:category-list"), HTTP_ACCEPT_LANGUAGE="kk"
    )
    assert response.data["results"][0]["name"] == "Телефондар"


@pytest.mark.django_db
def test_search_finds_translated_names(api_client: APIClient, phone: Product) -> None:
    url = reverse("catalog:product-list")
    assert api_client.get(url, {"search": "смарт"}).data["count"] == 1
    assert api_client.get(url, {"search": "нет такого"}).data["count"] == 0


@pytest.mark.django_db
def test_seller_writes_translations_through_the_api(
    api_client: APIClient,
    seller: User,
    make_category: Callable[..., Category],
) -> None:
    category = make_category()
    api_client.force_authenticate(seller)
    response = api_client.post(
        reverse("catalog:product-create"),
        {
            "name": "Mug",
            "name_ru": "Кружка",
            "name_kk": "Кесе",
            "category": category.pk,
            "price": "5.00",
            "quantity": 3,
        },
        format="json",
    )
    assert response.status_code == 201
    product = Product.objects.get(pk=response.data["id"])
    assert (product.name_ru, product.name_kk) == ("Кружка", "Кесе")


@pytest.mark.django_db
def test_cached_responses_are_kept_per_language(
    api_client: APIClient, phone: Product, settings: Any
) -> None:
    settings.RESPONSE_CACHE_ENABLED = True
    url = reverse("catalog:product-list")
    ru = api_client.get(url, HTTP_ACCEPT_LANGUAGE="ru")
    en = api_client.get(url, HTTP_ACCEPT_LANGUAGE="en")
    assert ru.data["results"][0]["name"] == "Смартфон"
    assert en.data["results"][0]["name"] == "Smartphone"
    assert api_client.get(url, HTTP_ACCEPT_LANGUAGE="ru")["X-Cache"] == "HIT"
