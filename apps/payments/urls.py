from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("", views.PaymentListView.as_view(), name="list"),
    path("orders/<int:order_id>/pay/", views.PayOrderView.as_view(), name="pay"),
    path("<int:pk>/", views.PaymentDetailView.as_view(), name="detail"),
    path("<int:pk>/refund/", views.RefundView.as_view(), name="refund"),
]
