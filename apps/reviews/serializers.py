from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.catalog.models import Product
from apps.core.serializers import BaseFilterSerializer
from apps.notifications.models import NotificationKind
from apps.notifications.services import notify

from .models import Review
from .services import has_received_product
from .tasks import notify_seller_about_review


class ReviewSerializer(serializers.ModelSerializer):
    """Read serializer for list and detail."""

    author = serializers.SerializerMethodField()
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = Review
        fields = [
            "id",
            "product",
            "product_name",
            "author",
            "rating",
            "text",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_author(self, obj: Review) -> str:
        return obj.user.first_name or obj.user.email.split("@")[0]


class CreateReviewSerializer(serializers.ModelSerializer):
    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.filter(is_active=True)
    )
    rating = serializers.IntegerField(min_value=1, max_value=5)

    class Meta:
        model = Review
        fields = ["id", "product", "rating", "text", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = self.context["request"].user
        product = attrs["product"]
        if not has_received_product(user, product):
            raise serializers.ValidationError(
                {"product": _("You can review only products you have received.")}
            )
        if Review.objects.filter(user=user, product=product).exists():
            raise serializers.ValidationError(
                {"product": _("You have already reviewed this product.")}
            )
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Review:
        review = Review.objects.create(
            user=self.context["request"].user, **validated_data
        )
        product = review.product
        notify(
            product.seller_id,
            _("New review"),
            _("%(product)s got %(rating)s/5.")
            % {"product": product.name, "rating": review.rating},
            NotificationKind.REVIEW,
        )
        transaction.on_commit(lambda: notify_seller_about_review.delay(review.pk))
        return review


class UpdateReviewSerializer(serializers.ModelSerializer):
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False)

    class Meta:
        model = Review
        fields = ["id", "product", "rating", "text", "updated_at"]
        read_only_fields = ["id", "product", "updated_at"]


class RatingSummarySerializer(serializers.Serializer):
    product = serializers.IntegerField()
    average = serializers.FloatField(allow_null=True)
    count = serializers.IntegerField()
    distribution = serializers.DictField(child=serializers.IntegerField())


class ReviewFilterSerializer(BaseFilterSerializer):
    product = serializers.IntegerField(required=False, min_value=1)
    rating = serializers.IntegerField(required=False, min_value=1, max_value=5)
    min_rating = serializers.IntegerField(required=False, min_value=1, max_value=5)
    ordering = serializers.ChoiceField(
        choices=["created_at", "-created_at", "rating", "-rating"],
        default="-created_at",
    )

    def filter_queryset(self, queryset: QuerySet[Review]) -> QuerySet[Review]:
        params = self.validated_data
        if "product" in params:
            queryset = queryset.filter(product_id=params["product"])
        if "rating" in params:
            queryset = queryset.filter(rating=params["rating"])
        if "min_rating" in params:
            queryset = queryset.filter(rating__gte=params["min_rating"])
        return queryset.order_by(params["ordering"], "id")
