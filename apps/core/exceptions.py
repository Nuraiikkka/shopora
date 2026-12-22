from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import APIException


class ConflictError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = _("The request conflicts with the current state.")
    default_code = "conflict"


class LockNotAcquiredError(ConflictError):
    default_detail = _("The resource is busy, please try again in a moment.")
    default_code = "locked"
