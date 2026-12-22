from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from rest_framework.exceptions import APIException

from .models import Order, OrderItem, OrderStatus, OrderStatusHistory
from .services import apply_transition


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "seller", "product_name", "unit_price", "quantity")

    def has_add_permission(
        self, request: HttpRequest, obj: Order | None = None
    ) -> bool:
        return False


class StatusHistoryInline(admin.TabularInline):
    model = OrderStatusHistory
    extra = 0
    can_delete = False
    readonly_fields = (
        "from_status",
        "to_status",
        "changed_by",
        "comment",
        "created_at",
    )

    def has_add_permission(
        self, request: HttpRequest, obj: Order | None = None
    ) -> bool:
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "status", "total_amount", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("id", "user__email", "shipping_name", "shipping_phone")
    raw_id_fields = ("user",)
    # Status changes go through the service, so the transition table is respected.
    readonly_fields = ("status", "total_amount", "created_at", "updated_at")
    inlines = [OrderItemInline, StatusHistoryInline]
    actions = ["mark_shipped", "mark_delivered"]

    def _move(
        self, request: HttpRequest, queryset: QuerySet[Order], target: str
    ) -> None:
        for order in queryset:
            try:
                apply_transition(order.pk, target, actor=request.user)  # type: ignore[arg-type]
            except APIException as error:
                self.message_user(
                    request, f"Order #{order.pk}: {error.detail}", messages.ERROR
                )

    @admin.action(description="Mark selected orders as shipped")
    def mark_shipped(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self._move(request, queryset, OrderStatus.SHIPPED)

    @admin.action(description="Mark selected orders as delivered")
    def mark_delivered(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self._move(request, queryset, OrderStatus.DELIVERED)


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "product_name", "unit_price", "quantity", "seller")
    search_fields = ("product_name", "order__user__email")
    raw_id_fields = ("order", "product", "seller")


@admin.register(OrderStatusHistory)
class OrderStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ("order", "from_status", "to_status", "changed_by", "created_at")
    list_filter = ("to_status",)
    raw_id_fields = ("order", "changed_by")
