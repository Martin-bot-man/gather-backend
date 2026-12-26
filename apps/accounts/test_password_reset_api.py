
from urllib.parse import parse_qs

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase

from rest_framework.test import APIClient

from .password_reset import issue_password_reset


User = get_user_model()


class PasswordResetAPITests(TestCase):

    CSRF_URL = "/api/v1/auth/csrf/"
    FORGOT_URL = "/api/v1/auth/forgot-password/"
    RESET_URL = "/api/v1/auth/reset-password/"
    PROFILE_URL = "/api/v1/auth/me/"

    EMAIL = "reset-api@example.com"

    OLD_PASSWORD = "Gather!Original2026#Secure"
    NEW_PASSWORD = "Gather!Replacement2026#Strong"

    def setUp(self):
        cache.clear()

        self.user = User.objects.create_user(
            email=self.EMAIL,
            password=self.OLD_PASSWORD,
            first_name="Martin",
            last_name="Test",
        )

        self.client = APIClient(
            enforce_csrf_checks=True
        )

    def get_csrf_token(self):
        response = self.client.get(
            self.CSRF_URL
        )

        self.assertEqual(
            response.status_code, 200
        )

        return response.json()["csrfToken"]

    def request_reset(self, email=None):
        csrf_token = self.get_csrf_token()

        with self.captureOnCommitCallbacks(
            execute=True
        ):
            response = self.client.post(
                self.FORGOT_URL,
                {
                    "email": email or self.EMAIL
                },
                format="json",
                HTTP_X_CSRFTOKEN=csrf_token,
            )

        return response

    def reset_payload(self):
        result = issue_password_reset(
            self.EMAIL
        )

        self.assertIsNotNone(result)

        return {
            "uid": result["uid"],
            "token": result["token"],
            "new_password": self.NEW_PASSWORD,
            "confirm_password": self.NEW_PASSWORD,
        }

    def submit_reset(self, payload):
        csrf_token = self.get_csrf_token()

        with self.captureOnCommitCallbacks(
            execute=True
        ):
            response = self.client.post(
                self.RESET_URL,
                payload,
                format="json",
                HTTP_X_CSRFTOKEN=csrf_token,
            )

        return response

    def test_password_reset_email_sent(self):
        response = self.request_reset()

        self.assertEqual(
            response.status_code, 202
        )

        self.assertEqual(
            len(mail.outbox), 1
        )

        self.assertEqual(
            mail.outbox[0].to,
            [self.EMAIL],
        )

        self.assertIn(
            "/reset-password#",
            mail.outbox[0].body,
        )

        self.assertNotIn(
            "token",
            response.json(),
        )

    def test_unknown_email_returns_same_response(self):
        existing = self.request_reset(
            self.EMAIL
        )

        unknown = self.request_reset(
            "unknown@example.com"
        )

        self.assertEqual(
            existing.status_code, 202
        )

        self.assertEqual(
            unknown.status_code, 202
        )

        self.assertEqual(
            existing.json(),
            unknown.json(),
        )

        self.assertEqual(
            len(mail.outbox), 1
        )

    def test_inactive_account_receives_no_email(self):
        self.user.is_active = False

        self.user.save(
            update_fields=["is_active"]
        )

        response = self.request_reset()

        self.assertEqual(
            response.status_code, 202
        )

        self.assertEqual(
            len(mail.outbox), 0
        )

    def test_reset_email_cooldown(self):
        first = self.request_reset()
        second = self.request_reset()

        self.assertEqual(
            first.status_code, 202
        )

        self.assertEqual(
            second.status_code, 202
        )

        self.assertEqual(
            len(mail.outbox), 1
        )

    def test_forgot_password_requires_csrf(self):
        response = self.client.post(
            self.FORGOT_URL,
            {"email": self.EMAIL},
            format="json",
        )

        self.assertEqual(
            response.status_code, 403
        )

    def test_reset_password_requires_csrf(self):
        response = self.client.post(
            self.RESET_URL,
            self.reset_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code, 403
        )

    def test_successful_reset_from_email_link(self):
        response = self.request_reset()

        self.assertEqual(
            response.status_code, 202
        )

        fragment = (
            mail.outbox[0].body
            .split("/reset-password#", 1)[1]
            .split()[0]
        )

        values = parse_qs(fragment)

        payload = {
            "uid": values["uid"][0],
            "token": values["token"][0],
            "new_password": self.NEW_PASSWORD,
            "confirm_password": self.NEW_PASSWORD,
        }

        response = self.submit_reset(
            payload
        )

        self.assertEqual(
            response.status_code, 200
        )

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

        self.assertEqual(
            len(mail.outbox), 2
        )

        self.assertIn(
            "password has changed",
            mail.outbox[1].subject,
        )

    def test_invalid_reset_token_rejected(self):
        payload = self.reset_payload()

        payload["token"] = "invalid-token"

        response = self.submit_reset(
            payload
        )

        self.assertEqual(
            response.status_code, 400
        )

    def test_password_mismatch_rejected(self):
        payload = self.reset_payload()

        payload["confirm_password"] = (
            "Different!Password2026#Secure"
        )

        response = self.submit_reset(
            payload
        )

        self.assertEqual(
            response.status_code, 400
        )

    def test_weak_password_rejected(self):
        payload = self.reset_payload()

        payload["new_password"] = (
            "123456789012"
        )

        payload["confirm_password"] = (
            "123456789012"
        )

        response = self.submit_reset(
            payload
        )

        self.assertEqual(
            response.status_code, 400
        )

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.check_password(
                self.OLD_PASSWORD
            )
        )

    def test_reset_token_cannot_be_reused(self):
        payload = self.reset_payload()

        first = self.submit_reset(payload)
        second = self.submit_reset(payload)

        self.assertEqual(
            first.status_code, 200
        )

        self.assertEqual(
            second.status_code, 400
        )

    def test_reset_does_not_automatically_login(self):
        response = self.submit_reset(
            self.reset_payload()
        )

        self.assertEqual(
            response.status_code, 200
        )

        profile = self.client.get(
            self.PROFILE_URL
        )

        self.assertEqual(
            profile.status_code, 403
        )

    def test_forgot_password_rate_limit(self):
        for _ in range(5):
            response = self.request_reset()

            self.assertEqual(
                response.status_code, 202
            )

        response = self.request_reset()

        self.assertEqual(
            response.status_code, 429
        )
