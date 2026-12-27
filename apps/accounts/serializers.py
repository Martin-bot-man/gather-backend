from .avatar import clean_avatar

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from rest_framework import serializers


User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    avatar = serializers.CharField(allow_blank=True, required=False, max_length=400000)

    def validate_avatar(self, value):
        return clean_avatar(value)

    full_name = serializers.CharField(
        read_only=True,
    )

    is_email_verified = serializers.BooleanField(
        read_only=True,
    )

    class Meta:
        model = User

        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "bio",
            "avatar",
            "date_joined",
            "is_email_verified",
            "email_verified_at",
        )

        read_only_fields = (
            "id",
            "email",
            "full_name",
            "date_joined",
            "is_email_verified",
            "email_verified_at",
        )

class RegisterSerializer(serializers.Serializer):

    email = serializers.EmailField(max_length=254)

    first_name = serializers.CharField(max_length=150)

    last_name = serializers.CharField(max_length=150)

    password = serializers.CharField(
        write_only=True,
        max_length=128,
        trim_whitespace=False,
    )

    def validate_email(self, value):
        return User.objects.normalize_email(value)

    def validate(self, attrs):

        user = User(
            email=attrs["email"],
            first_name=attrs["first_name"],
            last_name=attrs["last_name"],
        )

        try:
            validate_password(attrs["password"], user)

        except ValidationError as exc:
            raise serializers.ValidationError({
                "password": exc.messages,
            })

        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):

    email = serializers.EmailField(max_length=254)

    password = serializers.CharField(
        write_only=True,
        max_length=128,
        trim_whitespace=False,
    )
class EmailVerificationSerializer(serializers.Serializer):

    token = serializers.RegexField(
        regex=r"\A[A-Za-z0-9_-]{43}\Z",
        min_length=43,
        max_length=43,
        trim_whitespace=False,
        write_only=True,
    )

class ForgotPasswordSerializer(serializers.Serializer):

    email = serializers.EmailField(
        max_length=254,
    )

    def validate_email(self, value):
        return value.strip().lower()


class ResetPasswordSerializer(serializers.Serializer):

    uid = serializers.UUIDField()

    token = serializers.CharField(
        max_length=128,
        trim_whitespace=False,
        write_only=True,
    )

    new_password = serializers.CharField(
        min_length=12,
        max_length=128,
        trim_whitespace=False,
        write_only=True,
        style={"input_type": "password"},
    )

    confirm_password = serializers.CharField(
        min_length=12,
        max_length=128,
        trim_whitespace=False,
        write_only=True,
        style={"input_type": "password"},
    )

    def validate(self, attrs):
        if (
            attrs["new_password"]
            != attrs["confirm_password"]
        ):
            raise serializers.ValidationError({
                "confirm_password": (
                    "Passwords do not match."
                )
            })

        attrs.pop("confirm_password")

        return attrs
