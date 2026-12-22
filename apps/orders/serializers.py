from datetime import date
from decimal import Decimal
from typing import Any

from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.core.serializers import BaseFilterSerializer

from .models import Order, OrderItem, OrderStatus, OrderStatusHistory
from .services import apply_transition, create_order_from_cart
from .status import STAFF_TARGETS


class OrderItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product",
            "product_name",
            "unit_price",
            "quantity",
            "line_total",
        ]
        read_only_fields = fields


class OrderStatusHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStatusHistory
        fields = ["from_status", "to_status", "comment", "created_at"]
        read_only_fields = fields


class CheckoutSerializer(serializers.ModelSerializer):
    """POST checkout: turns the cart into an order, answers with the order."""

    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "status",
            "total_amount",
            "shipping_name",
            "shipping_phone",
            "shipping_city",
            "shipping_address",
            "note",
            "items",
            "created_at",
        ]
        read_only_fields = ["id", "status", "total_amount", "items", "created_at"]

    def create(self, validated_data: dict[str, Any]) -> Order:
        user = self.context["request"].user
        return create_order_from_cart(user, validated_data)


class OrderListSerializer(serializers.ModelSerializer):
    items_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Order
        fields = ["id", "status", "total_amount", "items_count", "created_at"]
        read_only_fields = fields


class OrderDetailSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    history = OrderStatusHistorySerializer(many=True, read_only=True)
    customer_email = serializers.CharField(source="user.email", read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "status",
            "total_amount",
            "customer_email",
            "shipping_name",
            "shipping_phone",
            "shipping_city",
            "shipping_address",
            "note",
            "items",
            "history",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CancelOrderSerializer(serializers.ModelSerializer):
    comment = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=255
    )

    class Meta:
        model = Order
        fields = ["id", "status", "comment"]
        read_only_fields = ["id", "status"]

    def update(self, instance: Order, validated_data: dict[str, Any]) -> Order:
        return apply_transition(
            instance.pk,
            OrderStatus.CANCELLED,
            actor=self.context["request"].user,
            comment=validated_data.get("comment", ""),
        )


class ChangeOrderStatusSerializer(serializers.ModelSerializer):
    status = serializers.ChoiceField(choices=[(s, s) for s in STAFF_TARGETS])
    comment = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=255
    )

    class Meta:
        model = Order
        fields = ["id", "status", "comment"]
        read_only_fields = ["id"]

    def update(self, instance: Order, validated_data: dict[str, Any]) -> Order:
        return apply_transition(
            instance.pk,
            validated_data["status"],
            actor=self.context["request"].user,
            comment=validated_data.get("comment", ""),
        )


class OrderFilterSerializer(BaseFilterSerializer):
    status = serializers.ChoiceField(choices=OrderStatus.choices, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    min_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, min_value=Decimal("0")
    )
    max_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, min_value=Decimal("0")
    )
    ordering = serializers.ChoiceField(
        choices=["created_at", "-created_at", "total_amount", "-total_amount"],
        default="-created_at",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        start: date | None = attrs.get("date_from")
        end: date | None = attrs.get("date_to")
        if start and end and start > end:
            raise serializers.ValidationError(
                {"date_from": _("date_from cannot be later than date_to.")}
            )
        low, high = attrs.get("min_total"), attrs.get("max_total")
        if low is not None and high is not None and low > high:
            raise serializers.ValidationError(
                {"min_total": _("min_total cannot be greater than max_total.")}
            )
        return attrs

    def filter_queryset(self, queryset: QuerySet[Order]) -> QuerySet[Order]:
        params = self.validated_data
        if "status" in params:
            queryset = queryset.filter(status=params["status"])
        if "date_from" in params:
            queryset = queryset.filter(created_at__date__gte=params["date_from"])
        if "date_to" in params:
            queryset = queryset.filter(created_at__date__lte=params["date_to"])
        if "min_total" in params:
            queryset = queryset.filter(total_amount__gte=params["min_total"])
        if "max_total" in params:
            queryset = queryset.filter(total_amount__lte=params["max_total"])
        return queryset.order_by(params["ordering"], "id")
