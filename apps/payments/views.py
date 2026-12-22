from typing import Any

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.mixins import QueryFilterMixin
from apps.orders.models import Order
from apps.users.models import Role

from .models import Payment, PaymentStatus
from .permissions import IsPaymentAdmin, IsPaymentCustomer, IsPaymentOwnerOrAdmin
from .serializers import (
    PaymentFilterSerializer,
    PaymentSerializer,
    PayOrderSerializer,
    RefundSerializer,
)


class VisiblePaymentsMixin:
    def visible_payments(self) -> QuerySet[Payment]:
        user = self.request.user  # type: ignore[attr-defined]
        queryset = Payment.objects.select_related("order")
        if user.role == Role.ADMIN:
            return queryset
        return queryset.filter(order__user=user)


class PayOrderView(generics.CreateAPIView):
    serializer_class = PayOrderSerializer
    permission_classes = [IsPaymentCustomer]
    throttle_scope = "payment"

    def get_serializer_context(self) -> dict[str, Any]:
        context = super().get_serializer_context()
        order = get_object_or_404(
            Order, pk=self.kwargs["order_id"], user=self.request.user
        )
        context["order_id"] = order.pk
        return context

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        response = super().create(request, *args, **kwargs)
        if response.data["status"] == PaymentStatus.FAILED:
            response.status_code = status.HTTP_402_PAYMENT_REQUIRED
        return response


class PaymentListView(VisiblePaymentsMixin, QueryFilterMixin, generics.ListAPIView):
    serializer_class = PaymentSerializer
    filter_serializer_class = PaymentFilterSerializer

    def get_queryset(self) -> QuerySet[Payment]:
        self.queryset = self.visible_payments()
        return super().get_queryset()


class PaymentDetailView(VisiblePaymentsMixin, generics.RetrieveAPIView):
    serializer_class = PaymentSerializer
    permission_classes = [IsPaymentOwnerOrAdmin]

    def get_queryset(self) -> QuerySet[Payment]:
        return self.visible_payments()


class RefundView(generics.UpdateAPIView):
    serializer_class = RefundSerializer
    permission_classes = [IsPaymentAdmin]
    queryset = Payment.objects.select_related("order")
    http_method_names = ["post", "options"]

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self.partial_update(request, *args, **kwargs)
