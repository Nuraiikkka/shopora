from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import F
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.catalog.models import Product

from .models import Cart, CartItem

MAX_ITEM_QUANTITY = 999


def available_stock(product: Product) -> int:
    stock = getattr(product, "stock", None)
    return stock.quantity if stock else 0


class CartItemReadSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    unit_price = serializers.DecimalField(
        source="product.price", max_digits=12, decimal_places=2, read_only=True
    )
    available_quantity = serializers.SerializerMethodField()
    is_available = serializers.SerializerMethodField()
    line_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )

    class Meta:
        model = CartItem
        fields = [
            "id",
            "product",
            "product_name",
            "product_slug",
            "unit_price",
            "quantity",
            "available_quantity",
            "is_available",
            "line_total",
        ]
        read_only_fields = fields

    def get_available_quantity(self, obj: CartItem) -> int:
        return available_stock(obj.product)

    def get_is_available(self, obj: CartItem) -> bool:
        product = obj.product
        enough = available_stock(product) >= obj.quantity
        return product.is_active and product.category.is_active and enough


class CartSerializer(serializers.ModelSerializer):
    items = CartItemReadSerializer(many=True, read_only=True)
    items_count = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ["id", "items", "items_count", "total", "updated_at"]
        read_only_fields = fields

    def get_items_count(self, obj: Cart) -> int:
        return sum(item.quantity for item in obj.items.all())

    def get_total(self, obj: Cart) -> Decimal:
        return sum((item.line_total for item in obj.items.all()), Decimal("0.00"))


class AddCartItemSerializer(serializers.ModelSerializer):
    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.filter(
            is_active=True, category__is_active=True
        ).select_related("stock")
    )
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_ITEM_QUANTITY)

    class Meta:
        model = CartItem
        fields = ["id", "product", "quantity"]
        read_only_fields = ["id"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = self.context["request"].user
        existing = (
            CartItem.objects.filter(cart__user=user, product=attrs["product"])
            .values_list("quantity", flat=True)
            .first()
        ) or 0
        available = available_stock(attrs["product"])
        if existing + attrs["quantity"] > available:
            raise serializers.ValidationError(
                {
                    "quantity": _("Only %(available)s in stock, %(existing)s in cart.")
                    % {"available": available, "existing": existing}
                }
            )
        return attrs

    def create(self, validated_data: dict[str, Any]) -> CartItem:
        user = self.context["request"].user
        with transaction.atomic():
            cart, _created = Cart.objects.get_or_create(user=user)
            item, created = CartItem.objects.get_or_create(
                cart=cart,
                product=validated_data["product"],
                defaults={"quantity": validated_data["quantity"]},
            )
            if not created:
                item.quantity = F("quantity") + validated_data["quantity"]
                item.save(update_fields=["quantity", "updated_at"])
                item.refresh_from_db()
        return item


class UpdateCartItemSerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_ITEM_QUANTITY)

    class Meta:
        model = CartItem
        fields = ["id", "product", "quantity"]
        read_only_fields = ["id", "product"]

    def validate_quantity(self, value: int) -> int:
        available = available_stock(self.instance.product)
        if value > available:
            raise serializers.ValidationError(
                _("Only %(available)s in stock.") % {"available": available}
            )
        return value
