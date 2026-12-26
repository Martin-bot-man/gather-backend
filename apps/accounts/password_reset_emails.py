from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .emails import queue_email
from .models import EmailOutbox
from .password_reset import issue_password_reset

PASSWORD_RESET_COOLDOWN = 60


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

    user = get_user_model().objects.select_for_update().get(pk=result["uid"])
    if user.email != result["email"] or not user.is_active:
        return False

    queue_email(
        user=user,
        kind=EmailOutbox.Kind.PASSWORD_RESET,
        token=result["token"],
        expires_at=timezone.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT),
    )
    return True
