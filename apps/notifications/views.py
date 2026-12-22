from typing import Any

from django.db.models import QuerySet
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.mixins import QueryFilterMixin

from .models import Notification
from .permissions import IsBroadcastAdmin, IsNotificationOwner
from .serializers import (
    BroadcastSerializer,
    MarkReadSerializer,
    NotificationFilterSerializer,
    NotificationSerializer,
    UnreadCountSerializer,
)


class OwnNotificationsMixin:
    def get_queryset(self) -> QuerySet[Notification]:
        return Notification.objects.filter(
            user=self.request.user  # type: ignore[attr-defined]
        )


class NotificationListView(
    QueryFilterMixin, OwnNotificationsMixin, generics.ListAPIView
):
    serializer_class = NotificationSerializer
    filter_serializer_class = NotificationFilterSerializer


class UnreadCountView(generics.GenericAPIView):
    serializer_class = UnreadCountSerializer

    def get(self, request: Request) -> Response:
        unread = Notification.objects.filter(user=request.user, is_read=False).count()
        return Response(self.get_serializer({"unread": unread}).data)


class NotificationReadView(OwnNotificationsMixin, generics.UpdateAPIView):
    serializer_class = MarkReadSerializer
    permission_classes = [IsNotificationOwner]
    http_method_names = ["patch", "options"]


class NotificationReadAllView(generics.GenericAPIView):
    serializer_class = UnreadCountSerializer

    def post(self, request: Request) -> Response:
        Notification.objects.filter(user=request.user, is_read=False).update(
            is_read=True
        )
        return Response(self.get_serializer({"unread": 0}).data)


class NotificationDeleteView(OwnNotificationsMixin, generics.DestroyAPIView):
    permission_classes = [IsNotificationOwner]


class BroadcastView(generics.CreateAPIView):
    serializer_class = BroadcastSerializer
    permission_classes = [IsBroadcastAdmin]

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        response = super().create(request, *args, **kwargs)
        response.status_code = status.HTTP_201_CREATED
        return response
