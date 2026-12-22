from django.urls import path

from . import views

app_name = "reviews"

urlpatterns = [
    path("", views.ReviewListView.as_view(), name="list"),
    path("mine/", views.MyReviewListView.as_view(), name="mine"),
    path("create/", views.ReviewCreateView.as_view(), name="create"),
    path(
        "products/<int:product_id>/rating/",
        views.ProductRatingView.as_view(),
        name="rating",
    ),
    path("<int:pk>/", views.ReviewDetailView.as_view(), name="detail"),
    path("<int:pk>/update/", views.ReviewUpdateView.as_view(), name="update"),
    path("<int:pk>/delete/", views.ReviewDeleteView.as_view(), name="delete"),
]
