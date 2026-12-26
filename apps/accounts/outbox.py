import json
import uuid

from cryptography.fernet import Fernet, MultiFernet, InvalidToken

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from .models import EmailOutbox


def get_cipher():
    """
    Build the encryption cipher using configured Fernet keys.

    The first key encrypts new payloads.
    All configured keys can decrypt existing payloads.
    """

    keys = getattr(settings, "EMAIL_OUTBOX_KEYS", [])

    if not isinstance(keys, (list, tuple)) or not keys:
        raise ImproperlyConfigured(
            "EMAIL_OUTBOX_KEYS must contain at least one Fernet key."
        )

    try:
        return MultiFernet([
            Fernet(
                key.encode("utf-8")
                if isinstance(key, str)
                else key
            )
            for key in keys
        ])

    except (ValueError, TypeError):
        raise ImproperlyConfigured(
            "Invalid email outbox encryption configuration."
        ) from None


def encrypt_payload(payload):
    """
    Serialize and encrypt sensitive email data.
    """

    serialized = json.dumps(
        payload,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    return get_cipher().encrypt(serialized)


def decrypt_payload(encrypted_payload):
    """
    Decrypt and validate an encrypted email payload.
    """

    decrypted = get_cipher().decrypt(
        bytes(encrypted_payload)
    )

    try:
        payload = json.loads(
            decrypted.decode("utf-8")
        )

    except (UnicodeDecodeError, json.JSONDecodeError):
        raise InvalidToken(
            "Invalid email payload."
        ) from None

    if not isinstance(payload, dict):
        raise InvalidToken(
            "Invalid email payload format."
        )

    return payload


@transaction.atomic
def create_email_job(
    *,
    user,
    kind,
    expires_at,
    token=None,
):
    """
    Persist an encrypted email delivery job.

    This function can participate in the same database
    transaction as the associated authentication operation.
    """

    if kind not in EmailOutbox.Kind.values:
        raise ValueError(
            "Unsupported email job kind."
        )

    if timezone.is_naive(expires_at):
        raise ValueError(
            "Email expiration must be timezone-aware."
        )

    if expires_at <= timezone.now():
        raise ValueError(
            "Email expiration must be in the future."
        )

    if kind in (
        EmailOutbox.Kind.VERIFICATION,
        EmailOutbox.Kind.PASSWORD_RESET,
    ):
        if not isinstance(token, str) or not token.strip():
            raise ValueError(
                "A token is required for this email kind."
            )

    if kind == EmailOutbox.Kind.PASSWORD_CHANGED:
        if token is not None:
            raise ValueError(
                "Password change notifications must not contain tokens."
            )

    job_id = uuid.uuid4()

    payload = {
        "job_id": str(job_id),
        "user_id": str(user.pk),
        "recipient": user.email,
        "kind": str(kind),
        "token": token,
    }

    return EmailOutbox.objects.create(
        id=job_id,
        user=user,
        kind=kind,
        status=EmailOutbox.Status.PENDING,
        encrypted_payload=encrypt_payload(payload),
        expires_at=expires_at,
        next_attempt_at=timezone.now(),
    )


def read_email_payload(job):
    """
    Decrypt a job and ensure its payload belongs
    to the correct database record.
    """

    payload = decrypt_payload(
        job.encrypted_payload
    )

    expected = {
        "job_id": str(job.pk),
        "user_id": str(job.user_id),
        "kind": str(job.kind),
    }

    for field, value in expected.items():
        if payload.get(field) != value:
            raise InvalidToken(
                "Email payload does not match its job."
            )

    recipient = payload.get("recipient")

    if not isinstance(recipient, str) or not recipient.strip():
        raise InvalidToken(
            "Invalid email recipient."
        )

    token = payload.get("token")

    if job.kind in (
        EmailOutbox.Kind.VERIFICATION,
        EmailOutbox.Kind.PASSWORD_RESET,
    ):
        if not isinstance(token, str) or not token.strip():
            raise InvalidToken(
                "Invalid email token."
            )

    elif job.kind == EmailOutbox.Kind.PASSWORD_CHANGED:
        if token is not None:
            raise InvalidToken(
                "Unexpected email token."
            )

    else:
        raise InvalidToken(
            "Unsupported email job kind."
        )

    return payload
