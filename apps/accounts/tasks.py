from celery import shared_task
from celery.utils.log import get_task_logger
from django.db.models import Q
from django.utils import timezone
from kombu.exceptions import OperationalError

from .models import EmailOutbox
from .email_delivery import process_email_job


logger = get_task_logger(__name__)


@shared_task(
    name="gather.infrastructure.healthcheck",
    ignore_result=True,
    soft_time_limit=10,
    time_limit=15,
)
def healthcheck():
    logger.info(
        "Gather Celery worker is healthy."
    )

    return "OK"


@shared_task(
    name="gather.email.deliver",
    ignore_result=True,
    acks_late=True,
    reject_on_worker_lost=True,
    soft_time_limit=45,
    time_limit=60,
)
def deliver_outbox_email(job_id):
    return process_email_job(job_id)


@shared_task(
    name="gather.email.recover",
    ignore_result=True,
    soft_time_limit=20,
    time_limit=25,
)
def recover_email_jobs():
    now = timezone.now()

    due_jobs = (
        EmailOutbox.objects.filter(
            Q(
                status=EmailOutbox.Status.PENDING,
                next_attempt_at__lte=now,
            )
            | Q(
                status=EmailOutbox.Status.PENDING,
                expires_at__lte=now,
            )
            | Q(
                status=EmailOutbox.Status.SENDING,
                lease_until__lte=now,
            )
        )
        .order_by("next_attempt_at", "created_at")
        .values_list("pk", flat=True)[:100]
    )

    submitted = 0

    for job_id in list(due_jobs):
        try:
            deliver_outbox_email.apply_async(
                args=[str(job_id)],
                queue="gather.email",
                retry=False,
            )

            submitted += 1

        except OperationalError:
            logger.warning(
                "Email broker temporarily unavailable."
            )

            break

    return submitted
