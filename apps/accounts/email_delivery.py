
import logging
import random
import secrets
import uuid

from datetime import timedelta
from urllib.parse import urlencode

from celery.exceptions import SoftTimeLimitExceeded
from cryptography.fernet import InvalidToken

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import (
    EmailOutbox,
    EmailVerificationToken,
)
from .outbox import read_email_payload
from .services import hash_token


logger = logging.getLogger(__name__)

User = get_user_model()

MAX_ATTEMPTS = 5
LEASE_SECONDS = 120

TERMINAL_STATUSES = (
    EmailOutbox.Status.SENT,
    EmailOutbox.Status.FAILED,
    EmailOutbox.Status.CANCELLED,
)


@transaction.atomic
def claim_email_job(job_id):
    job = (
        EmailOutbox.objects.select_for_update()
        .filter(pk=job_id)
        .first()
    )

    if job is None:
        return None

    if job.status in TERMINAL_STATUSES:
        return None

    now = timezone.now()

    if job.status == EmailOutbox.Status.SENDING:
        if job.lease_until and job.lease_until > now:
            return None

    if job.expires_at <= now:
        job.status = EmailOutbox.Status.CANCELLED
        job.last_error_code = "expired"

    elif job.attempt_count >= MAX_ATTEMPTS:
        job.status = EmailOutbox.Status.FAILED
        job.last_error_code = "attempts_exhausted"

    elif (
        job.status == EmailOutbox.Status.PENDING
        and job.next_attempt_at > now
    ):
        return None

    if job.status in TERMINAL_STATUSES:
        job.encrypted_payload = b""
        job.lease_id = None
        job.lease_until = None

        job.save(update_fields=[
            "status",
            "last_error_code",
            "encrypted_payload",
            "lease_id",
            "lease_until",
            "updated_at",
        ])

        return None

    job.status = EmailOutbox.Status.SENDING
    job.attempt_count += 1
    job.lease_id = uuid.uuid4()

    job.lease_until = now + timedelta(
        seconds=LEASE_SECONDS
    )

    job.save(update_fields=[
        "status",
        "attempt_count",
        "lease_id",
        "lease_until",
        "updated_at",
    ])

    return job


def finish_job(job, status, error_code=""):
    now = timezone.now()

    updates = {
        "status": status,
        "last_error_code": error_code,
        "lease_id": None,
        "lease_until": None,
        "updated_at": now,
    }

    if status == EmailOutbox.Status.SENT:
        updates["sent_at"] = now

    if status in TERMINAL_STATUSES:
        updates["encrypted_payload"] = b""

    return EmailOutbox.objects.filter(
        pk=job.pk,
        status=EmailOutbox.Status.SENDING,
        lease_id=job.lease_id,
    ).update(**updates)


def schedule_retry(job, error_code):
    if job.attempt_count >= MAX_ATTEMPTS:
        finish_job(
            job,
            EmailOutbox.Status.FAILED,
            "attempts_exhausted",
        )

        return

    delay = min(
        900,
        30 * (2 ** (job.attempt_count - 1)),
    )

    delay += random.randint(0, 15)

    now = timezone.now()
    retry_at = now + timedelta(seconds=delay)

    if retry_at >= job.expires_at:
        finish_job(
            job,
            EmailOutbox.Status.CANCELLED,
            "expired_before_retry",
        )

        return

    EmailOutbox.objects.filter(
        pk=job.pk,
        status=EmailOutbox.Status.SENDING,
        lease_id=job.lease_id,
    ).update(
        status=EmailOutbox.Status.PENDING,
        next_attempt_at=retry_at,
        last_error_code=error_code,
        lease_id=None,
        lease_until=None,
        updated_at=now,
    )


def is_payload_valid(job, payload):
    user = User.objects.filter(
        pk=job.user_id,
        is_active=True,
    ).first()

    if user is None:
        return False

    if user.email != payload["recipient"]:
        return False

    if job.expires_at <= timezone.now():
        return False

    token = payload.get("token")

    if job.kind == EmailOutbox.Kind.VERIFICATION:
        if user.is_email_verified:
            return False

        verification = (
            EmailVerificationToken.objects
            .filter(
                user=user,
                email=user.email,
                consumed_at__isnull=True,
                expires_at__gt=timezone.now(),
            )
            .first()
        )

        if verification is None or not token:
            return False

        return secrets.compare_digest(
            verification.token_hash,
            hash_token(token),
        )

    if job.kind == EmailOutbox.Kind.PASSWORD_RESET:
        return (
            user.has_usable_password()
            and bool(token)
            and default_token_generator.check_token(
                user,
                token,
            )
        )

    return job.kind == (
        EmailOutbox.Kind.PASSWORD_CHANGED
    )


def build_message(job, payload):
    frontend_url = (
        settings.GATHER_FRONTEND_URL.rstrip("/")
    )

    if job.kind == EmailOutbox.Kind.VERIFICATION:
        fragment = urlencode({
            "token": payload["token"]
        })

        subject = "Verify your Gather email address"

        message = (
            "Welcome to Gather!\n\n"
            "Sign in and verify your email:\n\n"
            f"{frontend_url}/verify-email#{fragment}\n\n"
            "This link is valid for up to 24 hours.\n\n"
            "The Gather Team"
        )

    elif job.kind == EmailOutbox.Kind.PASSWORD_RESET:
        fragment = urlencode({
            "uid": payload["user_id"],
            "token": payload["token"],
        })

        subject = "Reset your Gather password"

        message = (
            "Hello,\n\n"
            "We received a password reset request.\n\n"
            f"{frontend_url}/reset-password#{fragment}\n\n"
            "This link is valid for up to 30 minutes.\n\n"
            "If you did not request this, "
            "you can ignore this email.\n\n"
            "The Gather Team"
        )

    elif job.kind == EmailOutbox.Kind.PASSWORD_CHANGED:
        subject = "Your Gather password has changed"

        message = (
            "Hello,\n\n"
            "Your Gather password has been changed.\n\n"
            "Previous login sessions are no longer valid.\n\n"
            "If you did not make this change, "
            "reset your password and secure your "
            "email account immediately.\n\n"
            "The Gather Team"
        )

    else:
        raise ValueError("Unsupported email kind.")

    return subject, message


def process_email_job(job_id):
    job = claim_email_job(job_id)

    if job is None:
        return "skipped"

    try:
        payload = read_email_payload(job)

        if not is_payload_valid(job, payload):
            finish_job(
                job,
                EmailOutbox.Status.CANCELLED,
                "stale_or_invalid",
            )

            return "cancelled"

        subject, message = build_message(
            job,
            payload,
        )

        delivered = send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[
                payload["recipient"]
            ],
            fail_silently=False,
        )

        if delivered != 1:
            schedule_retry(
                job,
                "provider_rejected",
            )

            return "delivery_unsuccessful"

        updated = finish_job(
            job,
            EmailOutbox.Status.SENT,
        )

        return "sent" if updated else "lease_lost"

    except InvalidToken:
        finish_job(
            job,
            EmailOutbox.Status.FAILED,
            "invalid_encrypted_payload",
        )

        return "failed"

    except (OSError, SoftTimeLimitExceeded):
        schedule_retry(
            job,
            "temporary_delivery_error",
        )

        logger.warning(
            "Temporary email delivery failure: %s",
            job.pk,
        )

        return "delivery_unsuccessful"

    except Exception:
        finish_job(
            job,
            EmailOutbox.Status.FAILED,
            "unexpected_delivery_error",
        )

        logger.error(
            "Unexpected email delivery failure: %s",
            job.pk,
        )

        return "failed"
