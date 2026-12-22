from django.contrib import admin
from django.http import HttpRequest

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "amount", "status", "provider", "created_at")
    list_filter = ("status", "provider")
    search_fields = ("transaction_id", "order__user__email")
    raw_id_fields = ("order",)
    readonly_fields = tuple(
        f.name
        for f in Payment._meta.fields  # money records are not edited by hand
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False
