from typing import Any

from django.db.models import QuerySet
from rest_framework import serializers

from apps.core.serializers import BaseFilterSerializer
from apps.users.models import Role, User

from .models import Notification, NotificationKind
from .services import notify_many


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "kind", "title", "body", "is_read", "created_at"]
        read_only_fields = fields


class MarkReadSerializer(serializers.ModelSerializer):
    """PATCH read: no input, marks the notification as read."""

    class Meta:
        model = Notification
        fields = ["id", "is_read"]
        read_only_fields = fields

    def update(self, instance: Notification, validated_data: dict[str, Any]) -> Any:
        instance.is_read = True
        instance.save(update_fields=["is_read", "updated_at"])
        return instance


class BroadcastSerializer(serializers.Serializer):
    """POST broadcast: an admin writes to every active user, or to one role."""

    title = serializers.CharField(max_length=150)
    body = serializers.CharField(required=False, allow_blank=True, default="")
    role = serializers.ChoiceField(choices=Role.choices, required=False)
    sent = serializers.IntegerField(read_only=True)

    def create(self, validated_data: dict[str, Any]) -> dict[str, Any]:
        users = User.objects.filter(is_active=True)
        if "role" in validated_data:
            users = users.filter(role=validated_data["role"])
        sent = notify_many(
            users.values_list("pk", flat=True),
            validated_data["title"],
            validated_data["body"],
            NotificationKind.SYSTEM,
        )
        return {**validated_data, "sent": sent}


class NotificationFilterSerializer(BaseFilterSerializer):
    is_read = serializers.ChoiceField(choices=["true", "false"], required=False)
    kind = serializers.ChoiceField(choices=NotificationKind.choices, required=False)

    def filter_queryset(
        self, queryset: QuerySet[Notification]
    ) -> QuerySet[Notification]:
        params = self.validated_data
        if "is_read" in params:
            queryset = queryset.filter(is_read=params["is_read"] == "true")
        if "kind" in params:
            queryset = queryset.filter(kind=params["kind"])
        return queryset


class UnreadCountSerializer(serializers.Serializer):
    unread = serializers.IntegerField(read_only=True)
