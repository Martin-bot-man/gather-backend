from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from kombu.exceptions import OperationalError
from rest_framework.test import APIClient

from .emails import request_verification_email
from .models import EmailOutbox, EmailVerificationToken
from .outbox import read_email_payload
from .services import verify_email_token
from .tasks import deliver_outbox_email

User = get_user_model()


class AuthOutboxTests(TestCase):
    email = "queued@example.com"

    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)

    def register(self):
        csrf = self.client.get("/api/v1/auth/csrf/").json()["csrfToken"]
        return self.client.post(
            "/api/v1/auth/register/",
            dict(email=self.email, first_name="Test", last_name="User",
                 password="Gather!Test2026#Secure"),
            format="json", HTTP_X_CSRFTOKEN=csrf,
        )

    @patch.object(deliver_outbox_email, "apply_async")
    def test_registration_dispatches_only_id_after_commit(self, publish):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.register()
            self.assertEqual(response.status_code, 201)
            job = EmailOutbox.objects.get()
            self.assertFalse(request_verification_email(job.user_id))
            self.assertEqual(EmailOutbox.objects.count(), 1)
            publish.assert_not_called()
        publish.assert_called_once_with(
            args=[str(job.pk)], queue="gather.email", retry=False
        )
        self.assertFalse(mail.outbox)
        token = read_email_payload(job)["token"]
        self.assertFalse(token.encode() in response.content)
        self.assertFalse(token.encode() in bytes(job.encrypted_payload))
        self.assertEqual(deliver_outbox_email.run(str(job.pk)), "sent")
        self.assertTrue(token in mail.outbox[0].body)
        self.assertTrue(verify_email_token(job.user_id, token))

    def test_job_failure_rolls_back_registration(self):
        with self.captureOnCommitCallbacks() as callbacks:
            with patch("apps.accounts.emails.queue_email", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    self.register()
        self.assertFalse(callbacks)
        self.assertFalse(User.objects.filter(email=self.email).exists())
        self.assertFalse(EmailVerificationToken.objects.exists())
        self.assertFalse(EmailOutbox.objects.exists())

    def test_superseded_job_is_cancelled(self):
        self.register()
        old = EmailOutbox.objects.get()
        token = read_email_payload(old)["token"]
        EmailVerificationToken.objects.update(
            issued_at=timezone.now() - timedelta(minutes=2)
        )
        self.assertTrue(request_verification_email(old.user_id))
        self.assertFalse(verify_email_token(old.user_id, token))
        self.assertEqual(deliver_outbox_email.run(str(old.pk)), "cancelled")
        self.assertFalse(mail.outbox)

    @patch.object(deliver_outbox_email, "apply_async", side_effect=OperationalError)
    def test_broker_outage_leaves_pending_job(self, publish):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.register().status_code, 201)
        publish.assert_called_once()
        self.assertEqual(EmailOutbox.objects.get().status, EmailOutbox.Status.PENDING)

    def test_password_notification_failure_rolls_back_change(self):
        from .password_reset import issue_password_reset, reset_password

        self.register()
        user = User.objects.get(email=self.email)
        original = user.password
        result = issue_password_reset(self.email)
        with patch("apps.accounts.password_reset.queue_email", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                reset_password(user.pk, result["token"], "Replacement!2026#Secure")
        user.refresh_from_db()
        self.assertTrue(user.password == original)
        self.assertTrue(EmailVerificationToken.objects.filter(user=user).exists())

    def test_eager_suite_uses_only_memory_broker(self):
        from config import celery_app

        self.assertTrue(celery_app.conf.task_always_eager)
        self.assertTrue(celery_app.conf.broker_read_url == "memory://")
        self.assertTrue(celery_app.conf.broker_write_url == "memory://")
