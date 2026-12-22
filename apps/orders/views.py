from typing import Any

from django.db.models import Count, QuerySet
from rest_framework import generics
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.mixins import QueryFilterMixin
from apps.users.models import Role

from .models import Order
from .permissions import (
    IsOrderBuyerOrAdmin,
    IsOrderCustomer,
    IsOrderParticipant,
    IsOrderStaff,
)
from .serializers import (
    CancelOrderSerializer,
    ChangeOrderStatusSerializer,
    CheckoutSerializer,
    OrderDetailSerializer,
    OrderFilterSerializer,
    OrderListSerializer,
)


class VisibleOrdersMixin:
    """Customers see their orders, sellers see orders with their goods."""

    def visible_orders(self) -> QuerySet[Order]:
        user = self.request.user  # type: ignore[attr-defined]
        queryset = Order.objects.all()
        if user.role == Role.CUSTOMER:
            return queryset.filter(user=user)
        if user.role == Role.SELLER:
            return queryset.filter(items__seller=user).distinct()
        return queryset


class CheckoutView(generics.CreateAPIView):
    serializer_class = CheckoutSerializer
    permission_classes = [IsOrderCustomer]
    throttle_scope = "checkout"


class OrderListView(VisibleOrdersMixin, QueryFilterMixin, generics.ListAPIView):
    serializer_class = OrderListSerializer
    filter_serializer_class = OrderFilterSerializer

    def get_queryset(self) -> QuerySet[Order]:
        self.queryset = self.visible_orders().annotate(items_count=Count("items"))
        return super().get_queryset()


class OrderDetailView(VisibleOrdersMixin, generics.RetrieveAPIView):
    serializer_class = OrderDetailSerializer
    permission_classes = [IsOrderParticipant]

    def get_queryset(self) -> QuerySet[Order]:
        return (
            self.visible_orders()
            .select_related("user")
            .prefetch_related("items", "history")
        )


class OrderCancelView(VisibleOrdersMixin, generics.UpdateAPIView):
    """Customer cancels own pending order, admin cancels any pending order."""

    serializer_class = CancelOrderSerializer
    permission_classes = [IsOrderBuyerOrAdmin, IsOrderParticipant]
    http_method_names = ["post", "options"]

    def get_queryset(self) -> QuerySet[Order]:
        return self.visible_orders().prefetch_related("items")

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self.partial_update(request, *args, **kwargs)


class OrderStatusView(VisibleOrdersMixin, generics.UpdateAPIView):
    """Seller or admin moves a paid order to shipped, then delivered."""

    serializer_class = ChangeOrderStatusSerializer
    permission_classes = [IsOrderStaff, IsOrderParticipant]
    http_method_names = ["post", "options"]

    def get_queryset(self) -> QuerySet[Order]:
        return self.visible_orders().prefetch_related("items")

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return self.partial_update(request, *args, **kwargs)
