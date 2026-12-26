
import logging

from functools import partial

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.db import transaction

from .services import issue_verification_token


logger = logging.getLogger(__name__)


def send_verification_email(email, token, frontend_url):
    verification_url = (
        f"{frontend_url.rstrip('/')}"
        f"/verify-email#token={token}"
    )

    subject = "Verify your Gather email address"

    message = (
        "Welcome to Gather!\n\n"
        "Good plans start together.\n\n"
        "Sign in to your Gather account and open "
        "the following link to verify your email:\n\n"
        f"{verification_url}\n\n"
        "This link expires in 24 hours and can "
        "only be used once.\n\n"
        "If you did not create a Gather account, "
        "you can safely ignore this email.\n\n"
        "The Gather Team"
    )

    try:
        sent = send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=False,
        )

        if sent != 1:
            logger.warning(
                "Verification email was not delivered."
            )

    except OSError:
        logger.error(
            "Verification email delivery failed."
        )


@transaction.atomic
def request_verification_email(user_id):
    frontend_url = getattr(
        settings,
        "GATHER_FRONTEND_URL",
        "",
    )

    if not frontend_url:
        raise ImproperlyConfigured(
            "GATHER_FRONTEND_URL must be configured."
        )

    result = issue_verification_token(user_id)

    if result is None:
        return False

    email, token = result

    transaction.on_commit(
        partial(
            send_verification_email,
            email,
            token,
            frontend_url,
        )
    )

    return True
