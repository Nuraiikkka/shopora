from typing import Any

from django.contrib.auth import password_validation
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import AuthenticationFailed, TokenError
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.serializers import BaseFilterSerializer

from .language import set_user_language
from .models import Profile, Role, User
from .otp import send_otp_email, verify_otp
from .tokens import (
    blacklist_token,
    current_version,
    is_revoked,
    revoke_all_tokens,
)


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    password_confirm = serializers.CharField(write_only=True)
    role = serializers.ChoiceField(
        choices=[Role.CUSTOMER, Role.SELLER], default=Role.CUSTOMER
    )

    class Meta:
        model = User
        fields = [
            "email",
            "password",
            "password_confirm",
            "first_name",
            "last_name",
            "role",
        ]

    def validate_email(self, value: str) -> str:
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError(_("This email is already registered."))
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["password"] != attrs.pop("password_confirm"):
            raise serializers.ValidationError(
                {"password_confirm": _("Passwords do not match.")}
            )
        candidate = User(email=attrs["email"], first_name=attrs.get("first_name", ""))
        password_validation.validate_password(attrs["password"], candidate)
        return attrs

    def create(self, validated_data: dict[str, Any]) -> User:
        with transaction.atomic():
            user = User.objects.create_user(**validated_data)
            Profile.objects.create(user=user)
            transaction.on_commit(lambda: send_otp_email(user))
        return user


class VerifyEmailSerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.CharField(min_length=6, max_length=6)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        email = attrs["email"].lower()
        user = User.objects.filter(email=email).first()
        if user is None or not verify_otp(email, attrs["code"]):
            raise serializers.ValidationError(_("Invalid email or code."))
        attrs["user"] = user
        return attrs

    def save(self, **kwargs: Any) -> User:
        user: User = self.validated_data["user"]
        user.is_email_verified = True
        user.save(update_fields=["is_email_verified", "updated_at"])
        return user


class ResendOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def save(self, **kwargs: Any) -> None:
        user = User.objects.filter(
            email=self.validated_data["email"].lower(), is_email_verified=False
        ).first()
        if user is not None:
            send_otp_email(user)


class LoginSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user: User) -> Any:
        token = super().get_token(user)
        token["role"] = user.role
        token["ver"] = current_version(user.pk)
        token["email"] = user.email
        return token

    def validate(self, attrs: dict[str, Any]) -> dict[str, str]:
        attrs[self.username_field] = attrs[self.username_field].lower()
        data = super().validate(attrs)
        if not self.user.is_email_verified:
            raise AuthenticationFailed(
                _("Email is not verified."), code="email_not_verified"
            )
        return data


class RefreshSerializer(TokenRefreshSerializer):
    """Refresh with rotation. The used refresh token goes to the Redis blacklist."""

    def validate(self, attrs: dict[str, Any]) -> dict[str, str]:
        old = RefreshToken(attrs["refresh"])
        if is_revoked(old):
            raise TokenError(_("Token is blacklisted"))
        data = super().validate(attrs)
        blacklist_token(old)
        return data


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()

    def save(self, **kwargs: Any) -> None:
        try:
            refresh = RefreshToken(self.validated_data["refresh"])
        except TokenError as exc:
            raise serializers.ValidationError({"refresh": str(exc)}) from exc
        blacklist_token(refresh)
        access = self.context["request"].auth
        if access is not None:
            blacklist_token(access)


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = ["phone", "avatar", "language"]


class MeSerializer(serializers.ModelSerializer):
    profile = ProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_email_verified",
            "profile",
        ]
        read_only_fields = fields


class UpdateMeSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150, required=False)
    last_name = serializers.CharField(max_length=150, required=False)
    phone = serializers.RegexField(
        r"^\+?\d{7,15}$", source="profile.phone", required=False, allow_blank=True
    )
    language = serializers.ChoiceField(
        choices=Profile._meta.get_field("language").choices,
        source="profile.language",
        required=False,
    )
    avatar = serializers.ImageField(source="profile.avatar", required=False)

    def update(self, instance: User, validated_data: dict[str, Any]) -> User:
        profile_data = validated_data.pop("profile", {})
        with transaction.atomic():
            for field, value in validated_data.items():
                setattr(instance, field, value)
            instance.save()
            profile = instance.profile
            for field, value in profile_data.items():
                setattr(profile, field, value)
            profile.save()
        if "language" in profile_data:
            set_user_language(instance.pk, profile.language)
        return instance


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_old_password(self, value: str) -> str:
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError(_("Wrong password."))
        return value

    def validate_new_password(self, value: str) -> str:
        password_validation.validate_password(value, self.context["request"].user)
        return value

    def save(self, **kwargs: Any) -> User:
        user: User = self.context["request"].user
        with transaction.atomic():
            user.set_password(self.validated_data["new_password"])
            user.save(update_fields=["password", "updated_at"])
        revoke_all_tokens(user.pk)
        return user


class UserListSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "is_email_verified",
            "created_at",
        ]
        read_only_fields = fields


class UserFilterSerializer(BaseFilterSerializer):
    role = serializers.ChoiceField(choices=Role.choices, required=False)
    is_active = serializers.ChoiceField(choices=["true", "false"], required=False)
    search = serializers.CharField(required=False, max_length=100)
    ordering = serializers.ChoiceField(
        choices=["created_at", "-created_at", "email", "-email"],
        default="-created_at",
    )

    def filter_queryset(self, queryset: QuerySet[User]) -> QuerySet[User]:
        params = self.validated_data
        if "role" in params:
            queryset = queryset.filter(role=params["role"])
        if "is_active" in params:
            queryset = queryset.filter(is_active=params["is_active"] == "true")
        if "search" in params:
            term = params["search"]
            queryset = queryset.filter(
                Q(email__icontains=term)
                | Q(first_name__icontains=term)
                | Q(last_name__icontains=term)
            )
        return queryset.order_by(params["ordering"])
