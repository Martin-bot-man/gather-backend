
from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .emails import request_verification_email
from .serializers import (
    LoginSerializer,
    RegisterSerializer,
    UserSerializer,
)


class AuthThrottle(AnonRateThrottle):
    scope = "auth"
    rate = "10/min"


@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class PublicAuthView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthThrottle]


@method_decorator(never_cache, name="dispatch")
class CSRFView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({
            "csrfToken": get_token(request._request),
        })


class RegisterView(PublicAuthView):

    def post(self, request):

        serializer = RegisterSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)

        try:
            with transaction.atomic():
                user = serializer.save()
                request_verification_email(user.pk)

        except IntegrityError:
            return Response(
                {"detail": "Unable to create account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "message": "Account created successfully.",
                "user": UserSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(PublicAuthView):

    def post(self, request):

        serializer = LoginSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)

        user = authenticate(
            request=request._request,
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )

        if user is None:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        login(request._request, user)

        return Response(
            {
                "message": "Login successful.",
                "user": UserSerializer(user).data,
                "csrfToken": get_token(request._request),
            },
            status=status.HTTP_200_OK,
        )


@method_decorator(never_cache, name="dispatch")
class LogoutView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        logout(request._request)

        return Response(
            status=status.HTTP_204_NO_CONTENT,
        )


@method_decorator(never_cache, name="dispatch")
class ProfileView(generics.RetrieveUpdateAPIView):

    serializer_class = UserSerializer

    permission_classes = [IsAuthenticated]

    http_method_names = [
        "get",
        "patch",
        "head",
        "options",
    ]

    def get_object(self):
        return self.request.user
