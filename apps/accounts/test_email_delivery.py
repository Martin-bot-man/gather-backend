
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.utils import timezone

from .models import EmailOutbox
from .outbox import create_email_job
from .email_delivery import (
    claim_email_job,
    process_email_job,
    MAX_ATTEMPTS,
)
from .password_reset import issue_password_reset
from .tasks import recover_email_jobs


User = get_user_model()


class EmailDeliveryTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="delivery@example.com",
            password="Gather!Test2026#Secure",
            first_name="Martin",
            last_name="Test",
        )

    def create_job(self):
        return create_email_job(
            user=self.user,
            kind=EmailOutbox.Kind.PASSWORD_CHANGED,
            expires_at=(
                timezone.now()
                + timedelta(hours=24)
            ),
        )

    def test_successful_delivery(self):
        job = self.create_job()

        result = process_email_job(job.pk)

        self.assertEqual(result, "sent")

        job.refresh_from_db()

        self.assertEqual(
            job.status,
            EmailOutbox.Status.SENT,
        )

        self.assertEqual(
            len(mail.outbox),
            1,
        )

        self.assertIsNotNone(job.sent_at)

        self.assertEqual(
            bytes(job.encrypted_payload),
            b"",
        )

    def test_duplicate_delivery_prevented(self):
        job = self.create_job()

        process_email_job(job.pk)
        process_email_job(job.pk)

        self.assertEqual(
            len(mail.outbox),
            1,
        )

    def test_active_lease_prevents_second_claim(self):
        job = self.create_job()

        first_claim = claim_email_job(job.pk)

        self.assertIsNotNone(first_claim)

        second_claim = claim_email_job(job.pk)

        self.assertIsNone(second_claim)

    def test_abandoned_job_recovered(self):
        job = self.create_job()

        claim_email_job(job.pk)

        EmailOutbox.objects.filter(
            pk=job.pk
        ).update(
            lease_until=(
                timezone.now()
                - timedelta(seconds=1)
            )
        )

        result = process_email_job(job.pk)

        self.assertEqual(result, "sent")

        job.refresh_from_db()

        self.assertEqual(
            job.attempt_count,
            2,
        )

    def test_expired_job_cancelled(self):
        job = self.create_job()

        EmailOutbox.objects.filter(
            pk=job.pk
        ).update(
            expires_at=(
                timezone.now()
                - timedelta(seconds=1)
            )
        )

        process_email_job(job.pk)

        job.refresh_from_db()

        self.assertEqual(
            job.status,
            EmailOutbox.Status.CANCELLED,
        )

        self.assertEqual(
            len(mail.outbox),
            0,
        )

        self.assertEqual(
            bytes(job.encrypted_payload),
            b"",
        )

    @patch(
        "apps.accounts.email_delivery.send_mail",
        side_effect=OSError("Temporary failure"),
    )
    def test_temporary_failure_schedules_retry(
        self,
        mocked_send,
    ):
        job = self.create_job()

        process_email_job(job.pk)

        job.refresh_from_db()

        self.assertEqual(
            job.status,
            EmailOutbox.Status.PENDING,
        )

        self.assertEqual(
            job.attempt_count,
            1,
        )

        self.assertGreater(
            job.next_attempt_at,
            timezone.now(),
        )

        self.assertIsNone(job.lease_id)

    @patch(
        "apps.accounts.email_delivery.send_mail",
        side_effect=OSError("Delivery unavailable"),
    )
    def test_attempt_limit_enforced(self, mocked_send):
        job = self.create_job()

        EmailOutbox.objects.filter(
            pk=job.pk
        ).update(
            attempt_count=MAX_ATTEMPTS - 1,
        )

        process_email_job(job.pk)

        job.refresh_from_db()

        self.assertEqual(
            job.status,
            EmailOutbox.Status.FAILED,
        )

        self.assertEqual(
            job.attempt_count,
            MAX_ATTEMPTS,
        )

        self.assertEqual(
            bytes(job.encrypted_payload),
            b"",
        )

    def test_tampered_payload_fails(self):
        job = self.create_job()

        EmailOutbox.objects.filter(
            pk=job.pk
        ).update(
            encrypted_payload=b"invalid-data",
        )

        process_email_job(job.pk)

        job.refresh_from_db()

        self.assertEqual(
            job.status,
            EmailOutbox.Status.FAILED,
        )

        self.assertEqual(
            job.last_error_code,
            "invalid_encrypted_payload",
        )

    def test_stale_verification_token_cancelled(self):
        job = create_email_job(
            user=self.user,
            kind=EmailOutbox.Kind.VERIFICATION,
            token="A" * 43,
            expires_at=(
                timezone.now()
                + timedelta(hours=24)
            ),
        )

        process_email_job(job.pk)

        job.refresh_from_db()

        self.assertEqual(
            job.status,
            EmailOutbox.Status.CANCELLED,
        )

        self.assertEqual(
            len(mail.outbox),
            0,
        )

    def test_valid_password_reset_email_delivered(self):
        result = issue_password_reset(
            self.user.email
        )

        job = create_email_job(
            user=self.user,
            kind=EmailOutbox.Kind.PASSWORD_RESET,
            token=result["token"],
            expires_at=(
                timezone.now()
                + timedelta(minutes=30)
            ),
        )

        self.assertEqual(
            process_email_job(job.pk),
            "sent",
        )

        self.assertIn(
            "/reset-password#",
            mail.outbox[0].body,
        )

    @patch(
        "apps.accounts.tasks."
        "deliver_outbox_email.apply_async"
    )
    def test_recovery_dispatches_due_jobs(
        self,
        mocked_dispatch,
    ):
        due_job = self.create_job()
        future_job = self.create_job()

        EmailOutbox.objects.filter(
            pk=future_job.pk
        ).update(
            next_attempt_at=(
                timezone.now()
                + timedelta(hours=1)
            )
        )

        submitted = recover_email_jobs.run()

        self.assertEqual(submitted, 1)

        mocked_dispatch.assert_called_once_with(
            args=[str(due_job.pk)],
            queue="gather.email",
            retry=False,
        )
