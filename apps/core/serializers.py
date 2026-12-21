from django.db.models import QuerySet
from rest_framework import serializers


class BaseFilterSerializer(serializers.Serializer):
    """Validates GET query params and applies them to a queryset."""

    def filter_queryset(self, queryset: QuerySet) -> QuerySet:
        raise NotImplementedError
