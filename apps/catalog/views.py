from typing import Any

from django.db.models import Prefetch, ProtectedError, QuerySet
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.decorators import cache_response
from apps.core.exceptions import ConflictError
from apps.core.mixins import QueryFilterMixin
from apps.users.permissions import IsAdminRole, IsSellerOrAdmin

from .models import Category, Product, ProductImage, Stock
from .permissions import IsProductOwnerOrAdmin
from .serializers import (
    CategoryCreateSerializer,
    CategoryDetailSerializer,
    CategoryFilterSerializer,
    CategoryListSerializer,
    CategoryUpdateSerializer,
    ProductCreateSerializer,
    ProductDetailSerializer,
    ProductFilterSerializer,
    ProductImageCreateSerializer,
    ProductListSerializer,
    ProductUpdateSerializer,
    SellerProductFilterSerializer,
    SellerProductListSerializer,
    StockUpdateSerializer,
)


def public_products() -> QuerySet[Product]:
    main_images = Prefetch(
        "images",
        queryset=ProductImage.objects.filter(is_main=True),
        to_attr="main_images",
    )
    return (
        Product.objects.filter(is_active=True, category__is_active=True)
        .select_related("category", "stock")
        .prefetch_related(main_images)
    )


# ---------- categories ----------


class CategoryListView(QueryFilterMixin, generics.ListAPIView):
    serializer_class = CategoryListSerializer
    permission_classes = [AllowAny]
    filter_serializer_class = CategoryFilterSerializer
    queryset = Category.objects.filter(is_active=True)

    @cache_response("catalog")
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().get(request, *args, **kwargs)


class CategoryDetailView(generics.RetrieveAPIView):
    serializer_class = CategoryDetailSerializer
    permission_classes = [AllowAny]
    queryset = Category.objects.filter(is_active=True).prefetch_related("children")

    @cache_response("catalog")
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().get(request, *args, **kwargs)


class CategoryCreateView(generics.CreateAPIView):
    serializer_class = CategoryCreateSerializer
    permission_classes = [IsAdminRole]


class CategoryUpdateView(generics.UpdateAPIView):
    serializer_class = CategoryUpdateSerializer
    permission_classes = [IsAdminRole]
    queryset = Category.objects.all()
    http_method_names = ["patch", "options"]


class CategoryDeleteView(generics.DestroyAPIView):
    permission_classes = [IsAdminRole]
    queryset = Category.objects.all()

    def perform_destroy(self, instance: Category) -> None:
        try:
            instance.delete()
        except ProtectedError as exc:
            raise ConflictError(
                _("The category has products or subcategories.")
            ) from exc


# ---------- products ----------


class ProductListView(QueryFilterMixin, generics.ListAPIView):
    serializer_class = ProductListSerializer
    permission_classes = [AllowAny]
    filter_serializer_class = ProductFilterSerializer
    queryset = public_products()

    @cache_response("catalog")
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().get(request, *args, **kwargs)


class ProductDetailView(generics.RetrieveAPIView):
    serializer_class = ProductDetailSerializer
    permission_classes = [AllowAny]
    queryset = (
        Product.objects.filter(is_active=True, category__is_active=True)
        .select_related("category", "stock")
        .prefetch_related("images")
    )

    @cache_response("catalog")
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().get(request, *args, **kwargs)


class SellerProductListView(QueryFilterMixin, generics.ListAPIView):
    serializer_class = SellerProductListSerializer
    permission_classes = [IsSellerOrAdmin]
    filter_serializer_class = SellerProductFilterSerializer

    def get_queryset(self) -> QuerySet[Product]:
        own = Product.objects.filter(seller=self.request.user)
        self.queryset = own.select_related("category", "stock")
        return super().get_queryset()


class ProductCreateView(generics.CreateAPIView):
    serializer_class = ProductCreateSerializer
    permission_classes = [IsSellerOrAdmin]


class ProductUpdateView(generics.UpdateAPIView):
    serializer_class = ProductUpdateSerializer
    permission_classes = [IsSellerOrAdmin, IsProductOwnerOrAdmin]
    queryset = Product.objects.all()
    http_method_names = ["patch", "options"]


class ProductDeleteView(generics.DestroyAPIView):
    """Products are deactivated, not removed, so past orders keep their data."""

    permission_classes = [IsSellerOrAdmin, IsProductOwnerOrAdmin]
    queryset = Product.objects.all()

    def perform_destroy(self, instance: Product) -> None:
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])


class StockUpdateView(generics.UpdateAPIView):
    serializer_class = StockUpdateSerializer
    permission_classes = [IsSellerOrAdmin, IsProductOwnerOrAdmin]
    queryset = Stock.objects.select_related("product")
    lookup_field = "product_id"
    lookup_url_kwarg = "pk"
    http_method_names = ["patch", "options"]


class ProductImageCreateView(generics.CreateAPIView):
    serializer_class = ProductImageCreateSerializer
    permission_classes = [IsSellerOrAdmin, IsProductOwnerOrAdmin]

    def get_serializer_context(self) -> dict[str, Any]:
        context = super().get_serializer_context()
        product = get_object_or_404(Product, pk=self.kwargs["pk"])
        self.check_object_permissions(self.request, product)
        context["product"] = product
        return context


class ProductImageDeleteView(generics.DestroyAPIView):
    permission_classes = [IsSellerOrAdmin, IsProductOwnerOrAdmin]
    queryset = ProductImage.objects.select_related("product")
