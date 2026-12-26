
from datetime import timedelta
from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import (
    validate_password,
)
from django.contrib.auth.tokens import (
    default_token_generator,
)
from django.core.exceptions import ValidationError
from django.db import transaction

from django.utils import timezone

from .emails import queue_email
from .models import EmailOutbox, EmailVerificationToken


User = get_user_model()


def issue_password_reset(email):
    """
    Generate a password reset token for an
    eligible user.

    This function is for internal use only.
    Never return its result directly through
    a public API.
    """

    if not isinstance(email, str):
        return None

    email = email.strip().lower()

    user = User.objects.filter(
        email__iexact=email,
        is_active=True,
    ).first()

    if user is None:
        return None

    if not user.has_usable_password():
        return None

    token = default_token_generator.make_token(user)

    return {
        "email": user.email,
        "uid": str(user.pk),
        "token": token,
    }


@transaction.atomic
def reset_password(user_id, token, new_password):
    """
    Reset a user's password using a valid token.

    Returns True on success.
    Returns False for an invalid account or token.
    Raises ValidationError for an unacceptable
    new password.
    """

    try:
        user_id = UUID(str(user_id))
    except (ValueError, TypeError):
        return False

    if not isinstance(token, str):
        return False

    if not token or len(token) > 128:
        return False

    user = (
        User.objects.select_for_update()
        .filter(
            pk=user_id,
            is_active=True,
        )
        .first()
    )

    if user is None:
        return False

    if not user.has_usable_password():
        return False

    if not default_token_generator.check_token(
        user,
        token,
    ):
        return False

    if not isinstance(new_password, str):
        raise ValidationError(
            "A valid password is required."
        )

    if len(new_password) > 128:
        raise ValidationError(
            "Password cannot exceed 128 characters."
        )

    validate_password(
        new_password,
        user=user,
    )

    user.set_password(new_password)

    user.save(
        update_fields=[
            "password",
            "updated_at",
        ]
    )

    # Invalidate any outstanding email
    # verification token for this account.
    EmailVerificationToken.objects.filter(
        user=user,
        consumed_at__isnull=True,
    ).delete()

    queue_email(
        user=user,
        kind=EmailOutbox.Kind.PASSWORD_CHANGED,
        expires_at=timezone.now() + timedelta(days=1),
    )
    return True
