
import logging

from functools import partial
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.db import transaction
from django.utils.crypto import salted_hmac

from .password_reset import issue_password_reset


logger = logging.getLogger(__name__)

PASSWORD_RESET_COOLDOWN = 60


def deliver_email(subject, message, recipient):
    try:
        sent = send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient],
            fail_silently=False,
        )

        if sent != 1:
            logger.warning(
                "Account recovery email was not delivered."
            )

    except OSError:
        logger.error(
            "Account recovery email delivery failed."
        )


def send_password_reset_email(
    recipient,
    uid,
    token,
    frontend_url,
):
    fragment = urlencode({
        "uid": uid,
        "token": token,
    })

    reset_url = (
        f"{frontend_url.rstrip('/')}"
        f"/reset-password#{fragment}"
    )

    subject = "Reset your Gather password"

    message = (
        "Hello,\n\n"
        "We received a request to reset your "
        "Gather account password.\n\n"
        "Open the following link to choose "
        "a new password:\n\n"
        f"{reset_url}\n\n"
        "This link expires in 30 minutes.\n\n"
        "If you did not request a password reset, "
        "you can safely ignore this email.\n\n"
        "The Gather Team"
    )

    deliver_email(
        subject,
        message,
        recipient,
    )


@transaction.atomic
def request_password_reset_email(email):
    email = email.strip().lower()

    frontend_url = getattr(
        settings,
        "GATHER_FRONTEND_URL",
        "",
    )

    if not frontend_url:
        raise ImproperlyConfigured(
            "GATHER_FRONTEND_URL must be configured."
        )

    email_digest = salted_hmac(
        "gather.password-reset.cooldown",
        email,
        algorithm="sha256",
    ).hexdigest()

    cache_key = (
        f"password-reset-cooldown:{email_digest}"
    )

    permitted = cache.add(
        cache_key,
        True,
        timeout=PASSWORD_RESET_COOLDOWN,
    )

    if not permitted:
        return False

    result = issue_password_reset(email)

    if result is None:
        return False

    transaction.on_commit(
        partial(
            send_password_reset_email,
            result["email"],
            result["uid"],
            result["token"],
            frontend_url,
        )
    )

    return True


def send_password_changed_email(recipient):
    subject = "Your Gather password has changed"

    message = (
        "Hello,\n\n"
        "Your Gather account password has "
        "been successfully changed.\n\n"
        "Previous authenticated sessions "
        "are no longer valid.\n\n"
        "If you did not make this change, "
        "request another password reset immediately "
        "and secure your email account.\n\n"
        "The Gather Team"
    )

    deliver_email(
        subject,
        message,
        recipient,
    )
