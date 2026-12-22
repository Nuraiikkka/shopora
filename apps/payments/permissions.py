from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.users.models import Role
from apps.users.permissions import IsAdminRole, IsCustomer

__all__ = ["IsPaymentCustomer", "IsPaymentAdmin", "IsPaymentOwnerOrAdmin"]


class IsPaymentCustomer(IsCustomer):
    """Only customers pay for their orders."""


class IsPaymentAdmin(IsAdminRole):
    """Only admins refund."""


class IsPaymentOwnerOrAdmin(BasePermission):
    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        user = request.user
        return user.role == Role.ADMIN or obj.order.user_id == user.id
