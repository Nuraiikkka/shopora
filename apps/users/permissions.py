from apps.core.permissions import RolePermission

from .models import Role


class IsCustomer(RolePermission):
    allowed_roles = (Role.CUSTOMER,)


class IsSeller(RolePermission):
    allowed_roles = (Role.SELLER,)


class IsAdminRole(RolePermission):
    allowed_roles = (Role.ADMIN,)


class IsSellerOrAdmin(RolePermission):
    allowed_roles = (Role.SELLER, Role.ADMIN)
