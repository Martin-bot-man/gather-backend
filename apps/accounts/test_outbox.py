from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import EmailOutbox
from .outbox import (
    create_email_job,
    read_email_payload,
)


User = get_user_model()


class EmailOutboxTests(TestCase):

    def setUp(self):
       self.user = User.objects.create_user(
        email="outbox@example.com",
        password="Gather!Outbox2026#Secure",
    )

       self.token = "test-verification-token"

       self.expires_at = (
        timezone.now() + timedelta(hours=1)
    )

    def create_job(self, **overrides):
        params = {
            "user": self.user,
            "kind": EmailOutbox.Kind.VERIFICATION,
            "token": self.token,
            "expires_at": self.expires_at,
        }

        params.update(overrides)

        return create_email_job(**params)

    def test_payload_is_encrypted(self):
        job = self.create_job()

        job.refresh_from_db()

        ciphertext = bytes(job.encrypted_payload)

        self.assertNotIn(
            self.token.encode(),
            ciphertext,
        )

        self.assertNotIn(
            self.user.email.encode(),
            ciphertext,
        )

        payload = read_email_payload(job)

        self.assertEqual(
            payload["token"],
            self.token,
        )

        self.assertEqual(
            payload["recipient"],
            self.user.email,
        )

        self.assertEqual(
            job.status,
            EmailOutbox.Status.PENDING,
        )

    def test_expired_job_is_rejected(self):
        with self.assertRaises(ValueError):
            self.create_job(
                expires_at=timezone.now() - timedelta(minutes=1)
            )

        self.assertEqual(
            EmailOutbox.objects.count(),
            0,
        )

    def test_verification_requires_token(self):
        with self.assertRaises(ValueError):
            self.create_job(token=None)

        self.assertEqual(
            EmailOutbox.objects.count(),
            0,
        )

    def test_password_changed_notification_has_no_token(self):
        job = self.create_job(
            kind=EmailOutbox.Kind.PASSWORD_CHANGED,
            token=None,
        )

        payload = read_email_payload(job)

        self.assertIsNone(
            payload.get("token")
        )

        with self.assertRaises(ValueError):
            self.create_job(
                kind=EmailOutbox.Kind.PASSWORD_CHANGED,
                token="unexpected-token",
            )

    def test_transaction_rollback_removes_job(self):
        with self.assertRaises(RuntimeError):

            with transaction.atomic():
                self.create_job()

                raise RuntimeError(
                    "Simulated transaction failure"
                )

        self.assertEqual(
            EmailOutbox.objects.count(),
            0,
        )

    def test_tampered_payload_is_rejected(self):
        job = self.create_job()

        ciphertext = bytearray(
            job.encrypted_payload
        )

        position = len(ciphertext) // 2

        ciphertext[position] ^= 1

        job.encrypted_payload = bytes(ciphertext)

        with self.assertRaises(InvalidToken):
            read_email_payload(job)

    def test_payload_cannot_be_swapped_between_jobs(self):
        first_job = self.create_job()

        second_job = self.create_job(
            token="different-verification-token"
        )

        second_job.encrypted_payload = (
            first_job.encrypted_payload
        )

        with self.assertRaises(InvalidToken):
            read_email_payload(second_job)

    def test_encryption_key_rotation(self):
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()

        with override_settings(
            EMAIL_OUTBOX_KEYS=[old_key]
        ):
            old_job = self.create_job()

        with override_settings(
            EMAIL_OUTBOX_KEYS=[new_key, old_key]
        ):
            old_payload = read_email_payload(old_job)

            self.assertEqual(
                old_payload["token"],
                self.token,
            )

            new_job = self.create_job()

        with override_settings(
            EMAIL_OUTBOX_KEYS=[new_key]
        ):
            new_payload = read_email_payload(new_job)

            self.assertEqual(
                new_payload["token"],
                self.token,
            )

            with self.assertRaises(InvalidToken):
                read_email_payload(old_job)
