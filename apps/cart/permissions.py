from typing import Any

from rest_framework.request import Request
from rest_framework.views import APIView

from apps.core.permissions import IsObjectOwner
from apps.users.permissions import IsCustomer

__all__ = ["IsCartCustomer", "IsCartItemOwner"]


class IsCartCustomer(IsCustomer):
    """Only customers have a cart."""


class IsCartItemOwner(IsObjectOwner):
    """A cart item belongs to the user who owns its cart."""

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        return obj.cart.user_id == request.user.id
