from django.db.models import QuerySet
from django.utils.translation import gettext as _
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.core.mixins import CurrentUserObjectMixin, QueryFilterMixin

from .models import User
from .permissions import IsAdminRole
from .serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    LogoutSerializer,
    MeSerializer,
    RefreshSerializer,
    RegisterSerializer,
    ResendOtpSerializer,
    UpdateMeSerializer,
    UserFilterSerializer,
    UserListSerializer,
    VerifyEmailSerializer,
)


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    throttle_scope = "register"


class VerifyEmailView(generics.GenericAPIView):
    serializer_class = VerifyEmailSerializer
    permission_classes = [AllowAny]
    throttle_scope = "otp"

    def post(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": _("Email verified.")})


class ResendOtpView(generics.GenericAPIView):
    serializer_class = ResendOtpSerializer
    permission_classes = [AllowAny]
    throttle_scope = "otp"

    def post(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": _("If the account exists, a code was sent.")})


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_scope = "login"


class RefreshView(TokenRefreshView):
    serializer_class = RefreshSerializer


class LogoutView(generics.GenericAPIView):
    serializer_class = LogoutSerializer
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(CurrentUserObjectMixin, generics.RetrieveAPIView):
    serializer_class = MeSerializer
    permission_classes = [IsAuthenticated]


class UpdateMeView(CurrentUserObjectMixin, generics.UpdateAPIView):
    serializer_class = UpdateMeSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["patch", "options"]


class ChangePasswordView(generics.GenericAPIView):
    serializer_class = ChangePasswordSerializer
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": _("Password changed.")})


class UserListView(QueryFilterMixin, generics.ListAPIView):
    serializer_class = UserListSerializer
    permission_classes = [IsAdminRole]
    filter_serializer_class = UserFilterSerializer
    queryset: QuerySet[User] = User.objects.all()
