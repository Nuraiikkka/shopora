from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from apps.catalog.models import Product
from apps.core.mixins import QueryFilterMixin

from .models import Review
from .permissions import IsReviewCustomer, IsReviewOwner, IsReviewOwnerOrAdmin
from .serializers import (
    CreateReviewSerializer,
    RatingSummarySerializer,
    ReviewFilterSerializer,
    ReviewSerializer,
    UpdateReviewSerializer,
)
from .services import rating_summary

reviews_with_relations = Review.objects.select_related("user", "product")


class ReviewListView(QueryFilterMixin, generics.ListAPIView):
    serializer_class = ReviewSerializer
    permission_classes = [AllowAny]
    filter_serializer_class = ReviewFilterSerializer
    queryset = reviews_with_relations.filter(product__is_active=True)


class MyReviewListView(generics.ListAPIView):
    serializer_class = ReviewSerializer
    permission_classes = [IsReviewCustomer]

    def get_queryset(self) -> QuerySet[Review]:
        return reviews_with_relations.filter(user=self.request.user)


class ReviewDetailView(generics.RetrieveAPIView):
    serializer_class = ReviewSerializer
    permission_classes = [AllowAny]
    queryset = reviews_with_relations


class ReviewCreateView(generics.CreateAPIView):
    serializer_class = CreateReviewSerializer
    permission_classes = [IsReviewCustomer]


class ReviewUpdateView(generics.UpdateAPIView):
    serializer_class = UpdateReviewSerializer
    permission_classes = [IsReviewCustomer, IsReviewOwner]
    queryset = Review.objects.all()
    http_method_names = ["patch", "options"]


class ReviewDeleteView(generics.DestroyAPIView):
    permission_classes = [IsReviewOwnerOrAdmin]
    queryset = Review.objects.all()


class ProductRatingView(generics.GenericAPIView):
    serializer_class = RatingSummarySerializer
    permission_classes = [AllowAny]

    def get(self, request: Request, product_id: int) -> Response:
        get_object_or_404(Product, pk=product_id, is_active=True)
        return Response(self.get_serializer(rating_summary(product_id)).data)
