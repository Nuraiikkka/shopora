from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.core.permissions import RolePermission
from apps.users.models import Role
from apps.users.permissions import IsCustomer, IsSellerOrAdmin

__all__ = [
    "IsOrderBuyerOrAdmin",
    "IsOrderCustomer",
    "IsOrderParticipant",
    "IsOrderStaff",
]


class IsOrderCustomer(IsCustomer):
    """Only customers place orders."""


class IsOrderBuyerOrAdmin(RolePermission):
    """Customers and admins may cancel, sellers may not."""

    allowed_roles = (Role.CUSTOMER, Role.ADMIN)


class IsOrderStaff(IsSellerOrAdmin):
    """Sellers and admins fulfil orders."""


class IsOrderParticipant(BasePermission):
    """Object level: the buyer, a seller with a line in the order, or an admin."""

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        user = request.user
        if user.role == Role.ADMIN:
            return True
        if user.role == Role.SELLER:
            return any(item.seller_id == user.id for item in obj.items.all())
        return obj.user_id == user.id
