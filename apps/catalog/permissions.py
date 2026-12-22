from typing import Any

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.users.models import Role


class IsAdminOrReadOnly(BasePermission):
    """Anyone can read, only admins can change."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        return bool(user and user.is_authenticated and user.role == Role.ADMIN)


class IsProductOwnerOrAdmin(BasePermission):
    """Object level: a seller edits only their own products, admin edits all."""

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        product = getattr(obj, "product", obj)
        user = request.user
        return user.role == Role.ADMIN or product.seller_id == user.id
