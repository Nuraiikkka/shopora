from apps.core.permissions import IsObjectOwner
from apps.users.permissions import IsAdminRole

__all__ = ["IsNotificationOwner", "IsBroadcastAdmin"]


class IsNotificationOwner(IsObjectOwner):
    """A notification can be read or deleted only by its recipient."""


class IsBroadcastAdmin(IsAdminRole):
    """Only admins send notifications to many users."""
