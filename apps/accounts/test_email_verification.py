
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from .models import EmailVerificationToken
from .services import (
    hash_token,
    issue_verification_token,
    verify_email_token,
)


User = get_user_model()


class EmailVerificationTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="verification@example.com",
            password="Gather!Test2026#Secure",
            first_name="Martin",
            last_name="Test",
        )

    def issue_token(self):
        result = issue_verification_token(
            self.user.pk
        )

        self.assertIsNotNone(result)

        email, token = result

        self.assertEqual(
            email,
            self.user.email,
        )

        return token

    def test_token_is_hashed(self):
        raw_token = self.issue_token()

        record = EmailVerificationToken.objects.get(
            user=self.user
        )

        self.assertNotEqual(
            record.token_hash,
            raw_token,
        )

        self.assertEqual(
            record.token_hash,
            hash_token(raw_token),
        )

        self.assertEqual(len(raw_token), 43)
        self.assertEqual(len(record.token_hash), 64)

    def test_successful_email_verification(self):
        token = self.issue_token()

        result = verify_email_token(
            self.user.pk,
            token,
        )

        self.assertTrue(result)

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.is_email_verified
        )

        record = EmailVerificationToken.objects.get(
            user=self.user
        )

        self.assertIsNotNone(
            record.consumed_at
        )

    def test_consumed_token_cannot_be_reused(self):
        token = self.issue_token()

        self.assertTrue(
            verify_email_token(
                self.user.pk,
                token,
            )
        )

        self.assertFalse(
            verify_email_token(
                self.user.pk,
                token,
            )
        )

    def test_invalid_token_rejected(self):
        self.issue_token()

        self.assertFalse(
            verify_email_token(
                self.user.pk,
                "A" * 43,
            )
        )

        self.user.refresh_from_db()

        self.assertFalse(
            self.user.is_email_verified
        )

    def test_expired_token_rejected(self):
        token = self.issue_token()

        EmailVerificationToken.objects.filter(
            user=self.user
        ).update(
            expires_at=(
                timezone.now() - timedelta(seconds=1)
            )
        )

        self.assertFalse(
            verify_email_token(
                self.user.pk,
                token,
            )
        )

    def test_resend_cooldown(self):
        self.issue_token()

        result = issue_verification_token(
            self.user.pk
        )

        self.assertIsNone(result)

    def test_resend_invalidates_previous_token(self):
        old_token = self.issue_token()

        EmailVerificationToken.objects.filter(
            user=self.user
        ).update(
            issued_at=(
                timezone.now() - timedelta(seconds=61)
            )
        )

        new_token = self.issue_token()

        self.assertNotEqual(
            old_token,
            new_token,
        )

        self.assertFalse(
            verify_email_token(
                self.user.pk,
                old_token,
            )
        )

        self.assertTrue(
            verify_email_token(
                self.user.pk,
                new_token,
            )
        )

    def test_token_cannot_verify_another_user(self):
        token = self.issue_token()

        other_user = User.objects.create_user(
            email="other@example.com",
            password="Gather!Test2026#Secure",
        )

        self.assertFalse(
            verify_email_token(
                other_user.pk,
                token,
            )
        )

    def test_changed_email_invalidates_token(self):
        token = self.issue_token()

        self.user.email = "changed@example.com"
        self.user.save(update_fields=["email"])

        self.assertFalse(
            verify_email_token(
                self.user.pk,
                token,
            )
        )

    def test_verified_user_cannot_request_token(self):
        token = self.issue_token()

        verify_email_token(
            self.user.pk,
            token,
        )

        self.assertIsNone(
            issue_verification_token(
                self.user.pk
            )
        )

    def test_inactive_user_cannot_request_token(self):
        self.user.is_active = False

        self.user.save(
            update_fields=["is_active"]
        )

        self.assertIsNone(
            issue_verification_token(
                self.user.pk
            )
        )
