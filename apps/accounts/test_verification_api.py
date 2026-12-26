
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase

from rest_framework.test import APIClient

from .models import EmailVerificationToken


User = get_user_model()


class VerificationAPITests(TestCase):

    CSRF_URL = "/api/v1/auth/csrf/"
    RESEND_URL = "/api/v1/auth/resend-verification/"
    VERIFY_URL = "/api/v1/auth/verify-email/"
    PROFILE_URL = "/api/v1/auth/me/"

    def setUp(self):
        cache.clear()

        self.user = User.objects.create_user(
            email="verify-api@example.com",
            password="Gather!Test2026#Secure",
            first_name="Martin",
            last_name="Test",
        )

        self.client = APIClient(
            enforce_csrf_checks=True
        )

    def authenticate(self):
        self.client.force_login(self.user)

        response = self.client.get(
            self.CSRF_URL
        )

        self.assertEqual(
            response.status_code, 200
        )

        return response.json()["csrfToken"]

    def request_email(self, csrf_token):
        with self.captureOnCommitCallbacks(
            execute=True
        ):
            response = self.client.post(
                self.RESEND_URL,
                format="json",
                HTTP_X_CSRFTOKEN=csrf_token,
            )

        return response

    def extract_token(self):
        body = mail.outbox[-1].body

        return (
            body.split("#token=", 1)[1]
            .split()[0]
        )

    def test_anonymous_resend_denied(self):
        response = self.client.post(
            self.RESEND_URL,
            format="json",
        )

        self.assertEqual(
            response.status_code, 403
        )

    def test_anonymous_verification_denied(self):
        response = self.client.post(
            self.VERIFY_URL,
            {"token": "A" * 43},
            format="json",
        )

        self.assertEqual(
            response.status_code, 403
        )

    def test_resend_requires_csrf(self):
        self.authenticate()

        response = self.client.post(
            self.RESEND_URL,
            format="json",
        )

        self.assertEqual(
            response.status_code, 403
        )

    def test_verification_requires_csrf(self):
        self.authenticate()

        response = self.client.post(
            self.VERIFY_URL,
            {"token": "A" * 43},
            format="json",
        )

        self.assertEqual(
            response.status_code, 403
        )

    def test_verification_email_sent(self):
        csrf_token = self.authenticate()

        response = self.request_email(
            csrf_token
        )

        self.assertEqual(
            response.status_code, 202
        )

        self.assertEqual(
            len(mail.outbox), 1
        )

        self.assertEqual(
            mail.outbox[0].to,
            [self.user.email],
        )

        self.assertTrue(
            EmailVerificationToken.objects.filter(
                user=self.user
            ).exists()
        )

    def test_successful_email_verification(self):
        csrf_token = self.authenticate()

        self.request_email(csrf_token)

        token = self.extract_token()

        response = self.client.post(
            self.VERIFY_URL,
            {"token": token},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(
            response.status_code, 200
        )

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.is_email_verified
        )

        self.assertTrue(
            response.json()["user"]
            ["is_email_verified"]
        )

        replay_response = self.client.post(
            self.VERIFY_URL,
            {"token": token},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(
            replay_response.status_code, 400
        )

    def test_invalid_verification_token(self):
        csrf_token = self.authenticate()

        self.request_email(csrf_token)

        response = self.client.post(
            self.VERIFY_URL,
            {"token": "A" * 43},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(
            response.status_code, 400
        )

        self.user.refresh_from_db()

        self.assertFalse(
            self.user.is_email_verified
        )

    def test_resend_cooldown_prevents_duplicate_email(self):
        csrf_token = self.authenticate()

        self.request_email(csrf_token)
        self.request_email(csrf_token)

        self.assertEqual(
            len(mail.outbox), 1
        )

    def test_verified_account_cannot_request_email(self):
        from django.utils import timezone

        self.user.email_verified_at = timezone.now()

        self.user.save(
            update_fields=["email_verified_at"]
        )

        csrf_token = self.authenticate()

        response = self.request_email(
            csrf_token
        )

        self.assertEqual(
            response.status_code, 202
        )

        self.assertEqual(
            len(mail.outbox), 0
        )

    def test_user_cannot_verify_own_profile(self):
        csrf_token = self.authenticate()

        self.client.patch(
            self.PROFILE_URL,
            {
                "is_email_verified": True,
                "email_verified_at": (
                    "2026-12-23T12:00:00Z"
                ),
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.user.refresh_from_db()

        self.assertFalse(
            self.user.is_email_verified
        )
