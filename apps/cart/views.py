from django.db.models import Prefetch, QuerySet
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response

from .models import Cart, CartItem
from .permissions import IsCartCustomer, IsCartItemOwner
from .serializers import (
    AddCartItemSerializer,
    CartSerializer,
    UpdateCartItemSerializer,
)


class CartDetailView(generics.RetrieveAPIView):
    serializer_class = CartSerializer
    permission_classes = [IsCartCustomer]

    def get_object(self) -> Cart:
        cart, _created = Cart.objects.get_or_create(user=self.request.user)
        items = CartItem.objects.select_related("product__stock", "product__category")
        return Cart.objects.prefetch_related(Prefetch("items", queryset=items)).get(
            pk=cart.pk
        )


class CartItemCreateView(generics.CreateAPIView):
    serializer_class = AddCartItemSerializer
    permission_classes = [IsCartCustomer]


class OwnCartItemsMixin:
    permission_classes = [IsCartCustomer, IsCartItemOwner]

    def get_queryset(self) -> QuerySet[CartItem]:
        return CartItem.objects.filter(
            cart__user=self.request.user  # type: ignore[attr-defined]
        ).select_related("cart", "product__stock")


class CartItemUpdateView(OwnCartItemsMixin, generics.UpdateAPIView):
    serializer_class = UpdateCartItemSerializer
    http_method_names = ["patch", "options"]


class CartItemDeleteView(OwnCartItemsMixin, generics.DestroyAPIView):
    pass


class CartClearView(generics.GenericAPIView):
    permission_classes = [IsCartCustomer]

    def delete(self, request: Request) -> Response:
        CartItem.objects.filter(cart__user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
