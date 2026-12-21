from django.urls import path

from . import views

app_name = "cart"

urlpatterns = [
    path("", views.CartDetailView.as_view(), name="detail"),
    path("clear/", views.CartClearView.as_view(), name="clear"),
    path("items/", views.CartItemCreateView.as_view(), name="item-create"),
    path("items/<int:pk>/", views.CartItemUpdateView.as_view(), name="item-update"),
    path(
        "items/<int:pk>/delete/", views.CartItemDeleteView.as_view(), name="item-delete"
    ),
]
