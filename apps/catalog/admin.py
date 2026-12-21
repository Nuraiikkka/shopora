from django.contrib import admin

from .models import Category, Product, ProductImage, Stock


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "parent", "is_active", "created_at")
    list_filter = ("is_active", "parent")
    search_fields = ("name", "slug")
    readonly_fields = ("slug", "created_at", "updated_at")
    autocomplete_fields = ("parent",)


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0


class StockInline(admin.StackedInline):
    model = Stock
    can_delete = False
    min_num = 1
    max_num = 1
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "seller", "price", "is_active", "created_at")
    list_filter = ("is_active", "category")
    search_fields = ("name", "slug", "seller__email")
    readonly_fields = ("slug", "created_at", "updated_at")
    list_select_related = ("category", "seller")
    raw_id_fields = ("seller",)
    autocomplete_fields = ("category",)
    inlines = [StockInline, ProductImageInline]


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "is_main", "position", "created_at")
    list_filter = ("is_main",)
    raw_id_fields = ("product",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = ("product", "quantity", "low_stock_threshold", "updated_at")
    search_fields = ("product__name",)
    raw_id_fields = ("product",)
    readonly_fields = ("created_at", "updated_at")
