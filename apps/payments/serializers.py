from typing import Any

from django.db.models import QuerySet
from rest_framework import serializers

from apps.core.serializers import BaseFilterSerializer

from .models import Payment, PaymentStatus
from .services import pay_order, refund_payment


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = [
            "id",
            "order",
            "amount",
            "status",
            "provider",
            "transaction_id",
            "failure_reason",
            "created_at",
        ]
        read_only_fields = fields


class PayOrderSerializer(serializers.ModelSerializer):
    """POST pay: the stub reports success unless ``simulate`` is ``fail``."""

    simulate = serializers.ChoiceField(
        choices=["success", "fail"], default="success", write_only=True
    )

    class Meta:
        model = Payment
        fields = [
            "id",
            "order",
            "amount",
            "status",
            "transaction_id",
            "failure_reason",
            "simulate",
        ]
        read_only_fields = [
            "id",
            "order",
            "amount",
            "status",
            "transaction_id",
            "failure_reason",
        ]

    def create(self, validated_data: dict[str, Any]) -> Payment:
        return pay_order(
            self.context["order_id"],
            self.context["request"].user,
            succeed=validated_data["simulate"] == "success",
        )


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ["id", "order", "amount", "status"]
        read_only_fields = fields

    def update(self, instance: Payment, validated_data: dict[str, Any]) -> Payment:
        return refund_payment(instance.pk, self.context["request"].user)


class PaymentFilterSerializer(BaseFilterSerializer):
    status = serializers.ChoiceField(choices=PaymentStatus.choices, required=False)
    order = serializers.IntegerField(required=False, min_value=1)

    def filter_queryset(self, queryset: QuerySet[Payment]) -> QuerySet[Payment]:
        params = self.validated_data
        if "status" in params:
            queryset = queryset.filter(status=params["status"])
        if "order" in params:
            queryset = queryset.filter(order_id=params["order"])
        return queryset
