from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.core.permissions import IsObjectOwner
from apps.users.models import Role
from apps.users.permissions import IsCustomer

__all__ = ["IsReviewCustomer", "IsReviewOwner", "IsReviewOwnerOrAdmin"]


class IsReviewCustomer(IsCustomer):
    """Only customers write reviews."""


class IsReviewOwner(IsObjectOwner):
    """Only the author edits a review."""


class IsReviewOwnerOrAdmin(BasePermission):
    """The author or an admin (moderation) can delete a review."""

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        user = request.user
        return user.role == Role.ADMIN or obj.user_id == user.id
