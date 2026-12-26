
from functools import partial

from django.contrib.auth import get_user_model
from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import (
    sensitive_post_parameters,
)

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .password_reset import reset_password
from .password_reset_emails import (
    request_password_reset_email,
    send_password_changed_email,
)
from .serializers import (
    ForgotPasswordSerializer,
    ResetPasswordSerializer,
)


User = get_user_model()


class ForgotPasswordThrottle(AnonRateThrottle):
    scope = "forgot_password"
    rate = "5/hour"


class ResetPasswordThrottle(AnonRateThrottle):
    scope = "reset_password"
    rate = "10/min"


@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
@method_decorator(
    sensitive_post_parameters(),
    name="dispatch",
)
class PublicPasswordRecoveryView(APIView):

    permission_classes = [AllowAny]
    authentication_classes = []


class ForgotPasswordView(PublicPasswordRecoveryView):

    throttle_classes = [
        ForgotPasswordThrottle,
    ]

    def post(self, request):
        serializer = ForgotPasswordSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        request_password_reset_email(
            serializer.validated_data["email"]
        )

        return Response(
            {
                "detail": (
                    "If an eligible account exists, "
                    "password reset instructions "
                    "will be sent."
                )
            },
            status=status.HTTP_202_ACCEPTED,
        )


class ResetPasswordView(PublicPasswordRecoveryView):

    throttle_classes = [
        ResetPasswordThrottle,
    ]

    def post(self, request):
        serializer = ResetPasswordSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        data = serializer.validated_data

        try:
            with transaction.atomic():

                success = reset_password(
                    data["uid"],
                    data["token"],
                    data["new_password"],
                )

                if not success:
                    return Response(
                        {
                            "detail": (
                                "The password reset link "
                                "is invalid or expired."
                            )
                        },
                        status=(
                            status.HTTP_400_BAD_REQUEST
                        ),
                    )

                recipient = (
                    User.objects.values_list(
                        "email",
                        flat=True,
                    ).get(pk=data["uid"])
                )

                transaction.on_commit(
                    partial(
                        send_password_changed_email,
                        recipient,
                    )
                )

        except DjangoValidationError as exc:
            return Response(
                {
                    "new_password": exc.messages,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "detail": (
                    "Password reset successfully. "
                    "Please sign in with your "
                    "new password."
                )
            },
            status=status.HTTP_200_OK,
        )
