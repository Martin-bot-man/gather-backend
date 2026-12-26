
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache

from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from .emails import request_verification_email
from .serializers import (
    EmailVerificationSerializer,
    UserSerializer,
)
from .services import verify_email_token


class VerificationResendThrottle(UserRateThrottle):
    scope = "verification_resend"
    rate = "5/hour"


class VerificationConfirmThrottle(UserRateThrottle):
    scope = "verification_confirm"
    rate = "10/min"


@method_decorator(never_cache, name="dispatch")
class ResendVerificationView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [VerificationResendThrottle]

    def post(self, request):
        request_verification_email(
            request.user.pk
        )

        return Response(
            {
                "detail": (
                    "If your account is eligible, "
                    "a verification email will be sent."
                )
            },
            status=status.HTTP_202_ACCEPTED,
        )


@method_decorator(never_cache, name="dispatch")
class VerifyEmailView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [VerificationConfirmThrottle]

    def post(self, request):
        serializer = EmailVerificationSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        verified = verify_email_token(
            request.user.pk,
            serializer.validated_data["token"],
        )

        if not verified:
            return Response(
                {
                    "detail": (
                        "The verification token is "
                        "invalid, expired or already used."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        request.user.refresh_from_db()

        return Response(
            {
                "detail": (
                    "Email verified successfully."
                ),
                "user": UserSerializer(
                    request.user
                ).data,
            },
            status=status.HTTP_200_OK,
        )
