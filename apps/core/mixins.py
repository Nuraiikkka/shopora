from typing import Any

from django.db.models import QuerySet

from .serializers import BaseFilterSerializer


class QueryFilterMixin:
    """Filters the queryset through a serializer that validates query params."""

    filter_serializer_class: type[BaseFilterSerializer] | None = None

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset()  # type: ignore[misc]
        if self.filter_serializer_class is None:
            return queryset
        serializer = self.filter_serializer_class(
            data=self.request.query_params,  # type: ignore[attr-defined]
            context={"request": self.request},  # type: ignore[attr-defined]
        )
        serializer.is_valid(raise_exception=True)
        return serializer.filter_queryset(queryset)


class CurrentUserObjectMixin:
    """Makes a detail view operate on the authenticated user."""

    def get_object(self) -> Any:
        return self.request.user  # type: ignore[attr-defined]
