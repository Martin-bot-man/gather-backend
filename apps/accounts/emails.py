import logging
from functools import partial

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from kombu.exceptions import OperationalError

from .models import EmailOutbox, EmailVerificationToken
from .outbox import create_email_job
from .services import issue_verification_token
from .tasks import deliver_outbox_email

logger = logging.getLogger(__name__)


def publish_email(job_id):
    try:
        deliver_outbox_email.apply_async(
            args=[job_id], queue="gather.email", retry=False,
        )
    except OperationalError:
        logger.warning("Email broker unavailable. Recovery will retry.")


def queue_email(**kwargs):
    job = create_email_job(**kwargs)
    transaction.on_commit(partial(publish_email, str(job.pk)))


@transaction.atomic
def request_verification_email(user_id):
    if not getattr(settings, "GATHER_FRONTEND_URL", ""):
        raise ImproperlyConfigured("GATHER_FRONTEND_URL must be configured.")

    result = issue_verification_token(user_id)
    if result is None:
        return False

    # Issuance holds the user lock until this outer transaction commits.
    verification = EmailVerificationToken.objects.select_related("user").get(
        user_id=user_id
    )
    queue_email(
        user=verification.user,
        kind=EmailOutbox.Kind.VERIFICATION,
        token=result[1],
        expires_at=verification.expires_at,
    )
    return True
