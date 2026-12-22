"""Fills the database with demo data: users, catalog, carts, orders, reviews.

Orders are made through the same services the API uses, so stock, statuses,
history, payments and notifications are real, not hand written rows.

    python manage.py seed_demo               # create (skipped if already there)
    python manage.py seed_demo --reset       # delete demo data, then create again
    python manage.py seed_demo --password X  # password of every demo user
"""

import os
import random
import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, Stock
from apps.notifications.models import Notification
from apps.notifications.services import notify_many
from apps.orders.models import Order, OrderStatus
from apps.orders.services import apply_transition, create_order_from_cart
from apps.payments.models import Payment
from apps.payments.services import pay_order, refund_payment
from apps.reviews.models import Review
from apps.users.models import Profile, Role, User

from ._demo_data import CATEGORIES, COMMENTS, DOMAIN, PRODUCTS, SHIPPING


class Command(BaseCommand):
    help = "Create demo users, catalog, orders and reviews."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--reset", action="store_true", help="delete demo data first"
        )
        parser.add_argument(
            "--password",
            default=os.environ.get("DEMO_PASSWORD", ""),
            help="password of demo users (default: random, printed once)",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["reset"]:
            self.reset()
        if User.objects.filter(email=f"admin@{DOMAIN}").exists():
            self.stdout.write("Demo data already exists. Use --reset to rebuild it.")
            return

        password = options["password"] or secrets.token_urlsafe(12)
        generated = not options["password"]
        # Tasks run at once and no mail leaves: it is demo data.
        from settings.celery import app

        previous = app.conf.task_always_eager
        app.conf.task_always_eager = True
        try:
            with override_settings(
                EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend"
            ):
                self.build(password)
        finally:
            app.conf.task_always_eager = previous

        self.stdout.write(self.style.SUCCESS("Demo data created."))
        self.stdout.write(
            f"Users: admin@{DOMAIN}, seller1@{DOMAIN}, seller2@{DOMAIN}, "
            f"customer1@{DOMAIN} ... customer5@{DOMAIN}"
        )
        if generated:
            self.stdout.write(f"Password of all demo users: {password}")

    # ---------- building ----------

    def build(self, password: str) -> None:
        rng = random.Random(2026)
        with transaction.atomic():
            users = self.create_users(password)
            products = self.create_catalog(users["sellers"])
        self.create_abandoned_cart(users["customers"][4], products)
        self.create_orders(rng, users["customers"], products)
        self.create_reviews(rng)
        notify_many(
            [u.pk for u in users["customers"]],
            "Welcome to Shopora",
            "This is demo data. Have a look around!",
        )

    def create_users(self, password: str) -> dict[str, Any]:
        def make(email: str, role: str, language: str, **extra: Any) -> User:
            user = User.objects.create_user(
                email=f"{email}@{DOMAIN}",
                password=password,
                role=role,
                is_email_verified=True,
                first_name=email.split("@")[0].capitalize(),
                **extra,
            )
            Profile.objects.create(user=user, language=language)
            return user

        make("admin", Role.ADMIN, "en", is_staff=True, is_superuser=True)
        sellers = [
            make("seller1", Role.SELLER, "ru"),
            make("seller2", Role.SELLER, "kk"),
        ]
        languages = ["en", "ru", "kk", "ru", "en"]
        customers = [
            make(f"customer{n}", Role.CUSTOMER, languages[n - 1]) for n in range(1, 6)
        ]
        return {"sellers": sellers, "customers": customers}

    def create_catalog(self, sellers: list[User]) -> list[Product]:
        categories: dict[str, Category] = {}
        for name, name_ru, name_kk, parent in CATEGORIES:
            categories[name] = Category.objects.create(
                name=name,
                name_ru=name_ru,
                name_kk=name_kk,
                parent=categories.get(parent) if parent else None,
            )
        products = []
        for name, name_ru, name_kk, category, price, quantity, seller in PRODUCTS:
            product = Product.objects.create(
                seller=sellers[seller],
                category=categories[category],
                name=name,
                name_ru=name_ru,
                name_kk=name_kk,
                description=f"{name}. Demo product.",
                description_ru=f"{name_ru}. Демонстрационный товар.",
                description_kk=f"{name_kk}. Демонстрациялық тауар.",
                price=Decimal(price),
            )
            Stock.objects.create(product=product, quantity=quantity)
            products.append(product)
        return products

    def create_abandoned_cart(self, user: User, products: list[Product]) -> None:
        cart = Cart.objects.create(user=user)
        for product in products[:2]:
            item = CartItem.objects.create(cart=cart, product=product, quantity=1)
            CartItem.objects.filter(pk=item.pk).update(
                updated_at=timezone.now() - timedelta(hours=30)
            )

    def place(self, user: User, rng: random.Random, products: list[Product]) -> Order:
        cart, _created = Cart.objects.get_or_create(user=user)
        pool = [p for p in products if p.stock.quantity > 5]
        for product in rng.sample(pool, k=rng.randint(1, 3)):
            CartItem.objects.update_or_create(
                cart=cart, product=product, defaults={"quantity": rng.randint(1, 2)}
            )
        for product in products:
            product.stock.refresh_from_db()
        return create_order_from_cart(user, dict(SHIPPING))

    def create_orders(
        self, rng: random.Random, customers: list[User], products: list[Product]
    ) -> None:
        admin = User.objects.get(email=f"admin@{DOMAIN}")
        # (final step, how many days ago the order was made)
        plan = [
            ("delivered", 14),
            ("delivered", 12),
            ("delivered", 10),
            ("delivered", 9),
            ("delivered", 8),
            ("delivered", 6),
            ("delivered", 5),
            ("delivered", 4),
            ("shipped", 3),
            ("shipped", 2),
            ("paid", 1),
            ("paid", 1),
            ("pending", 0),
            ("cancelled", 3),
            ("refunded", 5),
            ("failed", 0),
        ]
        for number, (final, days) in enumerate(plan):
            user = customers[number % 4]  # customer5 keeps only the cart
            order = self.place(user, rng, products)
            if final in {"paid", "shipped", "delivered", "refunded"}:
                payment = pay_order(order.pk, user, succeed=True)
                if final in {"shipped", "delivered"}:
                    apply_transition(order.pk, OrderStatus.SHIPPED, actor=admin)
                if final == "delivered":
                    apply_transition(order.pk, OrderStatus.DELIVERED, actor=admin)
                if final == "refunded":
                    refund_payment(payment.pk, admin)
            elif final == "cancelled":
                apply_transition(order.pk, OrderStatus.CANCELLED, actor=user)
            elif final == "failed":
                pay_order(order.pk, user, succeed=False)
            moment = timezone.now() - timedelta(days=days, hours=rng.randint(0, 5))
            Order.objects.filter(pk=order.pk).update(
                created_at=moment, updated_at=moment
            )

    def create_reviews(self, rng: random.Random) -> None:
        delivered = Order.objects.filter(status=OrderStatus.DELIVERED).prefetch_related(
            "items"
        )
        for order in delivered:
            for item in order.items.all():
                if rng.random() < 0.7:
                    Review.objects.get_or_create(
                        user_id=order.user_id,
                        product_id=item.product_id,
                        defaults={
                            "rating": rng.choice([3, 4, 4, 5, 5, 5]),
                            "text": rng.choice(COMMENTS),
                        },
                    )

    # ---------- cleaning ----------

    @transaction.atomic
    def reset(self) -> None:
        users = User.objects.filter(email__endswith=f"@{DOMAIN}")
        if not users.exists():
            return
        orders = Order.objects.filter(user__in=users)
        Payment.objects.filter(order__in=orders).delete()
        orders.delete()
        Review.objects.filter(user__in=users).delete()
        Notification.objects.filter(user__in=users).delete()
        Cart.objects.filter(user__in=users).delete()
        # carts of other users may hold demo products (PROTECT), so clear those too
        CartItem.objects.filter(product__seller__in=users).delete()
        Product.objects.filter(seller__in=users).delete()
        for name, _ru, _kk, _parent in reversed(CATEGORIES):
            Category.objects.filter(
                name=name, products__isnull=True, children__isnull=True
            ).delete()
        users.delete()
        self.stdout.write("Demo data removed.")
