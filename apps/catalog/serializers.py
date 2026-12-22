from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.core.i18n import LocalizedField, localized
from apps.core.serializers import BaseFilterSerializer

from .models import Category, Product, ProductImage, Stock
from .utils import get_descendant_ids

# ---------- categories ----------


class CategoryListSerializer(serializers.ModelSerializer):
    name = LocalizedField()

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "parent"]
        read_only_fields = fields


class ChildCategorySerializer(serializers.ModelSerializer):
    name = LocalizedField()

    class Meta:
        model = Category
        fields = ["id", "name", "slug"]
        read_only_fields = fields


class CategoryDetailSerializer(serializers.ModelSerializer):
    name = LocalizedField()
    description = LocalizedField()
    children = ChildCategorySerializer(many=True, read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "parent", "description", "children"]
        read_only_fields = fields


class CategoryCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "name_ru",
            "name_kk",
            "slug",
            "parent",
            "description",
            "description_ru",
            "description_kk",
            "is_active",
        ]
        read_only_fields = ["id", "slug"]
        extra_kwargs = {"name": {"validators": []}}

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        exists = Category.objects.filter(
            parent=attrs.get("parent"), name__iexact=attrs["name"]
        ).exists()
        if exists:
            raise serializers.ValidationError(
                {"name": _("A category with this name already exists here.")}
            )
        return attrs


class CategoryUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "name_ru",
            "name_kk",
            "slug",
            "parent",
            "description",
            "description_ru",
            "description_kk",
            "is_active",
        ]
        read_only_fields = ["id", "slug"]
        extra_kwargs = {"name": {"validators": []}}

    def validate_parent(self, value: Category | None) -> Category | None:
        if value is None:
            return value
        category = self.instance
        if value.pk == category.pk or value.pk in get_descendant_ids(category.pk):
            raise serializers.ValidationError(
                _("A category cannot be moved inside itself.")
            )
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        category = self.instance
        name = attrs.get("name", category.name)
        parent = attrs.get("parent", category.parent)
        clash = (
            Category.objects.filter(parent=parent, name__iexact=name)
            .exclude(pk=category.pk)
            .exists()
        )
        if clash:
            raise serializers.ValidationError(
                {"name": _("A category with this name already exists here.")}
            )
        return attrs


class CategoryFilterSerializer(BaseFilterSerializer):
    parent = serializers.CharField(required=False)
    search = serializers.CharField(required=False, max_length=100)

    def validate_parent(self, value: str) -> str:
        if value != "root" and not value.isdigit():
            raise serializers.ValidationError(_('Use a category id or "root".'))
        return value

    def filter_queryset(self, queryset: QuerySet[Category]) -> QuerySet[Category]:
        params = self.validated_data
        if params.get("parent") == "root":
            queryset = queryset.filter(parent__isnull=True)
        elif "parent" in params:
            queryset = queryset.filter(parent_id=int(params["parent"]))
        if "search" in params:
            queryset = queryset.filter(name__icontains=params["search"])
        return queryset


# ---------- products ----------


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image", "alt_text", "is_main", "position"]
        read_only_fields = fields


class ProductListSerializer(serializers.ModelSerializer):
    name = LocalizedField()
    category = serializers.SerializerMethodField()
    category_id = serializers.IntegerField(read_only=True)
    main_image = serializers.SerializerMethodField()
    in_stock = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "price",
            "category",
            "category_id",
            "seller",
            "main_image",
            "in_stock",
        ]
        read_only_fields = fields

    def get_category(self, obj: Product) -> str:
        return localized(obj.category, "name")

    def get_main_image(self, obj: Product) -> str | None:
        images = getattr(obj, "main_images", [])
        if not images:
            return None
        request = self.context.get("request")
        url = images[0].image.url
        return request.build_absolute_uri(url) if request else url

    def get_in_stock(self, obj: Product) -> bool:
        stock = getattr(obj, "stock", None)
        return bool(stock and stock.quantity > 0)


class StockSerializer(serializers.ModelSerializer):
    in_stock = serializers.BooleanField(source="is_in_stock", read_only=True)

    class Meta:
        model = Stock
        fields = ["quantity", "low_stock_threshold", "in_stock"]
        read_only_fields = fields


class ProductDetailSerializer(serializers.ModelSerializer):
    name = LocalizedField()
    description = LocalizedField()
    category = CategoryListSerializer(read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    stock = StockSerializer(read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "price",
            "category",
            "seller",
            "images",
            "stock",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class SellerProductListSerializer(serializers.ModelSerializer):
    name = LocalizedField()
    category = serializers.SerializerMethodField()
    quantity = serializers.IntegerField(source="stock.quantity", read_only=True)

    def get_category(self, obj: Product) -> str:
        return localized(obj.category, "name")

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "price",
            "category",
            "is_active",
            "quantity",
            "created_at",
        ]
        read_only_fields = fields


def _validate_active_category(value: Category) -> Category:
    if not value.is_active:
        raise serializers.ValidationError(_("This category is not active."))
    return value


def _validate_price(value: Decimal) -> Decimal:
    if value <= 0:
        raise serializers.ValidationError(_("Price must be greater than zero."))
    return value


class ProductCreateSerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(min_value=0, write_only=True, default=0)

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "name_ru",
            "name_kk",
            "slug",
            "description",
            "description_ru",
            "description_kk",
            "category",
            "price",
            "is_active",
            "quantity",
        ]
        read_only_fields = ["id", "slug"]

    def validate_category(self, value: Category) -> Category:
        return _validate_active_category(value)

    def validate_price(self, value: Decimal) -> Decimal:
        return _validate_price(value)

    def create(self, validated_data: dict[str, Any]) -> Product:
        quantity = validated_data.pop("quantity")
        with transaction.atomic():
            product = Product.objects.create(
                seller=self.context["request"].user, **validated_data
            )
            Stock.objects.create(product=product, quantity=quantity)
        return product


class ProductUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "name_ru",
            "name_kk",
            "slug",
            "description",
            "description_ru",
            "description_kk",
            "category",
            "price",
            "is_active",
        ]
        read_only_fields = ["id", "slug"]

    def validate_category(self, value: Category) -> Category:
        return _validate_active_category(value)

    def validate_price(self, value: Decimal) -> Decimal:
        return _validate_price(value)


class StockUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Stock
        fields = ["quantity", "low_stock_threshold"]


class ProductImageCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image", "alt_text", "is_main", "position"]
        read_only_fields = ["id"]

    def create(self, validated_data: dict[str, Any]) -> ProductImage:
        product: Product = self.context["product"]
        with transaction.atomic():
            has_images = product.images.exists()
            make_main = validated_data.get("is_main", False) or not has_images
            if make_main:
                product.images.filter(is_main=True).update(is_main=False)
            validated_data["is_main"] = make_main
            return ProductImage.objects.create(product=product, **validated_data)


class ProductFilterSerializer(BaseFilterSerializer):
    category = serializers.IntegerField(required=False, min_value=1)
    min_price = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=Decimal("0")
    )
    max_price = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=Decimal("0")
    )
    in_stock = serializers.ChoiceField(choices=["true", "false"], required=False)
    seller = serializers.IntegerField(required=False, min_value=1)
    search = serializers.CharField(required=False, max_length=100)
    ordering = serializers.ChoiceField(
        choices=["price", "-price", "created_at", "-created_at", "name", "-name"],
        default="-created_at",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        low, high = attrs.get("min_price"), attrs.get("max_price")
        if low is not None and high is not None and low > high:
            raise serializers.ValidationError(
                {"min_price": _("min_price cannot be greater than max_price.")}
            )
        return attrs

    def filter_queryset(self, queryset: QuerySet[Product]) -> QuerySet[Product]:
        params = self.validated_data
        if "category" in params:
            ids = [params["category"], *get_descendant_ids(params["category"])]
            queryset = queryset.filter(category_id__in=ids)
        if "min_price" in params:
            queryset = queryset.filter(price__gte=params["min_price"])
        if "max_price" in params:
            queryset = queryset.filter(price__lte=params["max_price"])
        if params.get("in_stock") == "true":
            queryset = queryset.filter(stock__quantity__gt=0)
        elif params.get("in_stock") == "false":
            queryset = queryset.filter(Q(stock__quantity=0) | Q(stock__isnull=True))
        if "seller" in params:
            queryset = queryset.filter(seller_id=params["seller"])
        if "search" in params:
            term = params["search"]
            queryset = queryset.filter(
                Q(name__icontains=term)
                | Q(name_ru__icontains=term)
                | Q(name_kk__icontains=term)
                | Q(description__icontains=term)
            )
        return queryset.order_by(params["ordering"], "id")


class SellerProductFilterSerializer(ProductFilterSerializer):
    is_active = serializers.ChoiceField(choices=["true", "false"], required=False)

    def filter_queryset(self, queryset: QuerySet[Product]) -> QuerySet[Product]:
        queryset = super().filter_queryset(queryset)
        if "is_active" in self.validated_data:
            queryset = queryset.filter(
                is_active=self.validated_data["is_active"] == "true"
            )
        return queryset
