from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("categories/", views.CategoryListView.as_view(), name="category-list"),
    path(
        "categories/create/",
        views.CategoryCreateView.as_view(),
        name="category-create",
    ),
    path(
        "categories/<int:pk>/",
        views.CategoryDetailView.as_view(),
        name="category-detail",
    ),
    path(
        "categories/<int:pk>/update/",
        views.CategoryUpdateView.as_view(),
        name="category-update",
    ),
    path(
        "categories/<int:pk>/delete/",
        views.CategoryDeleteView.as_view(),
        name="category-delete",
    ),
    path("products/", views.ProductListView.as_view(), name="product-list"),
    path("products/mine/", views.SellerProductListView.as_view(), name="product-mine"),
    path("products/create/", views.ProductCreateView.as_view(), name="product-create"),
    path(
        "products/<int:pk>/", views.ProductDetailView.as_view(), name="product-detail"
    ),
    path(
        "products/<int:pk>/update/",
        views.ProductUpdateView.as_view(),
        name="product-update",
    ),
    path(
        "products/<int:pk>/delete/",
        views.ProductDeleteView.as_view(),
        name="product-delete",
    ),
    path(
        "products/<int:pk>/stock/",
        views.StockUpdateView.as_view(),
        name="product-stock",
    ),
    path(
        "products/<int:pk>/images/",
        views.ProductImageCreateView.as_view(),
        name="product-image-create",
    ),
    path(
        "product-images/<int:pk>/delete/",
        views.ProductImageDeleteView.as_view(),
        name="product-image-delete",
    ),
]
