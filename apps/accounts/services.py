
import hashlib
import re
import secrets

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import EmailVerificationToken


User = get_user_model()

VERIFICATION_TOKEN_LIFETIME = timedelta(hours=24)
VERIFICATION_RESEND_COOLDOWN = timedelta(seconds=60)


def hash_token(token):
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


@transaction.atomic
def issue_verification_token(user_id):
    """
    Generate an email verification token.

    Returns the recipient email and raw token.
    Returns None if issuance is not permitted.
    """

    user = (
        User.objects.select_for_update()
        .filter(pk=user_id, is_active=True)
        .first()
    )

    if user is None or user.is_email_verified:
        return None

    now = timezone.now()

    existing_token = (
        EmailVerificationToken.objects
        .select_for_update()
        .filter(user=user)
        .first()
    )

    if existing_token is not None:
        cooldown_until = (
            existing_token.issued_at
            + VERIFICATION_RESEND_COOLDOWN
        )

        if now < cooldown_until:
            return None

    raw_token = secrets.token_urlsafe(32)

    EmailVerificationToken.objects.update_or_create(
        user=user,
        defaults={
            "email": user.email,
            "token_hash": hash_token(raw_token),
            "issued_at": now,
            "expires_at": (
                now + VERIFICATION_TOKEN_LIFETIME
            ),
            "consumed_at": None,
        },
    )

    return user.email, raw_token


@transaction.atomic
def verify_email_token(user_id, raw_token):
    """
    Verify an email token for a specific user.

    Returns True when verification succeeds.
    Returns False for invalid, expired or reused tokens.
    """

    if not isinstance(raw_token, str):
        return False

    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw_token):
        return False

    user = (
        User.objects.select_for_update()
        .filter(pk=user_id, is_active=True)
        .first()
    )

    if user is None or user.is_email_verified:
        return False

    verification = (
        EmailVerificationToken.objects
        .select_for_update()
        .filter(user=user)
        .first()
    )

    if verification is None:
        return False

    now = timezone.now()

    if verification.consumed_at is not None:
        return False

    if verification.expires_at <= now:
        return False

    if verification.email != user.email:
        return False

    if not secrets.compare_digest(
        verification.token_hash,
        hash_token(raw_token),
    ):
        return False

    user.email_verified_at = now
    user.save(
        update_fields=["email_verified_at"]
    )

    verification.consumed_at = now
    verification.save(
        update_fields=["consumed_at"]
    )

    return True
