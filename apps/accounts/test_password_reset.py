
from datetime import datetime, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import (
    default_token_generator,
)
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from rest_framework.test import APIClient

from .models import EmailVerificationToken
from .password_reset import (
    issue_password_reset,
    reset_password,
)
from .services import issue_verification_token


User = get_user_model()


class PasswordResetTests(TestCase):

    EMAIL = "recovery@example.com"

    OLD_PASSWORD = "Gather!Original2026#Secure"
    NEW_PASSWORD = "Gather!Replacement2026#Strong"

    def setUp(self):
        self.user = User.objects.create_user(
            email=self.EMAIL,
            password=self.OLD_PASSWORD,
            first_name="Martin",
            last_name="Test",
        )

    def generate_reset(self):
        result = issue_password_reset(
            self.EMAIL
        )

        self.assertIsNotNone(result)

        return result

    def test_password_reset_token_generation(self):
        result = self.generate_reset()

        self.assertEqual(
            result["email"],
            self.EMAIL,
        )

        self.assertEqual(
            result["uid"],
            str(self.user.pk),
        )

        self.assertTrue(
            default_token_generator.check_token(
                self.user,
                result["token"],
            )
        )

    def test_unknown_email_returns_none(self):
        result = issue_password_reset(
            "unknown@example.com"
        )

        self.assertIsNone(result)

    def test_inactive_user_cannot_request_reset(self):
        self.user.is_active = False

        self.user.save(
            update_fields=["is_active"]
        )

        self.assertIsNone(
            issue_password_reset(self.EMAIL)
        )

    def test_unusable_password_account_rejected(self):
        self.user.set_unusable_password()

        self.user.save(
            update_fields=["password"]
        )

        self.assertIsNone(
            issue_password_reset(self.EMAIL)
        )

    def test_successful_password_reset(self):
        result = self.generate_reset()

        success = reset_password(
            result["uid"],
            result["token"],
            self.NEW_PASSWORD,
        )

        self.assertTrue(success)

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.check_password(
                self.NEW_PASSWORD
            )
        )

        self.assertFalse(
            self.user.check_password(
                self.OLD_PASSWORD
            )
        )

        self.assertNotEqual(
            self.user.password,
            self.NEW_PASSWORD,
        )

    def test_invalid_token_rejected(self):
        success = reset_password(
            self.user.pk,
            "invalid-token",
            self.NEW_PASSWORD,
        )

        self.assertFalse(success)

    def test_invalid_user_id_rejected(self):
        result = self.generate_reset()

        success = reset_password(
            "invalid-uuid",
            result["token"],
            self.NEW_PASSWORD,
        )

        self.assertFalse(success)

    @override_settings(PASSWORD_RESET_TIMEOUT=1800)
    def test_expired_token_rejected(self):
        issued_at = datetime(
            2026, 12, 26, 12, 0, 0
        )

        with patch.object(
            default_token_generator,
            "_now",
            return_value=issued_at,
        ):
            result = self.generate_reset()

        with patch.object(
            default_token_generator,
            "_now",
            return_value=(
                issued_at + timedelta(minutes=31)
            ),
        ):
            success = reset_password(
                result["uid"],
                result["token"],
                self.NEW_PASSWORD,
            )

        self.assertFalse(success)

    def test_weak_password_rejected(self):
        result = self.generate_reset()

        with self.assertRaises(ValidationError):
            reset_password(
                result["uid"],
                result["token"],
                "123456",
            )

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.check_password(
                self.OLD_PASSWORD
            )
        )

    def test_token_cannot_be_reused(self):
        result = self.generate_reset()

        self.assertTrue(
            reset_password(
                result["uid"],
                result["token"],
                self.NEW_PASSWORD,
            )
        )

        self.assertFalse(
            reset_password(
                result["uid"],
                result["token"],
                "Another!Password2026#Strong",
            )
        )

    def test_previous_sessions_invalidated(self):
        first_client = APIClient()
        second_client = APIClient()

        first_client.force_login(self.user)
        second_client.force_login(self.user)

        profile_url = "/api/v1/auth/me/"

        self.assertEqual(
            first_client.get(profile_url).status_code,
            200,
        )

        self.assertEqual(
            second_client.get(profile_url).status_code,
            200,
        )

        result = self.generate_reset()

        self.assertTrue(
            reset_password(
                result["uid"],
                result["token"],
                self.NEW_PASSWORD,
            )
        )

        self.assertEqual(
            first_client.get(profile_url).status_code,
            403,
        )

        self.assertEqual(
            second_client.get(profile_url).status_code,
            403,
        )

    def test_outstanding_verification_token_revoked(self):
        verification = issue_verification_token(
            self.user.pk
        )

        self.assertIsNotNone(verification)

        result = self.generate_reset()

        self.assertTrue(
            reset_password(
                result["uid"],
                result["token"],
                self.NEW_PASSWORD,
            )
        )

        self.assertFalse(
            EmailVerificationToken.objects.filter(
                user=self.user
            ).exists()
        )

