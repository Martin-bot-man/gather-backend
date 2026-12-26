
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from rest_framework import status
from rest_framework.test import APIClient


User = get_user_model()


class AuthenticationTests(TestCase):

    CSRF_URL = "/api/v1/auth/csrf/"
    REGISTER_URL = "/api/v1/auth/register/"
    LOGIN_URL = "/api/v1/auth/login/"
    LOGOUT_URL = "/api/v1/auth/logout/"
    PROFILE_URL = "/api/v1/auth/me/"

    EMAIL = "test@example.com"
    PASSWORD = "Gather!Test2026#Secure"

    def setUp(self):
        cache.clear()

        self.client = APIClient(
            enforce_csrf_checks=True
        )

        self.user = User.objects.create_user(
            email=self.EMAIL,
            password=self.PASSWORD,
            first_name="Martin",
            last_name="Test",
        )

    def get_csrf_token(self):
        response = self.client.get(self.CSRF_URL)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        return response.json()["csrfToken"]

    def registration_data(self):
        return {
            "email": "new@example.com",
            "first_name": "New",
            "last_name": "User",
            "password": self.PASSWORD,
        }

    def login_user(self):
        token = self.get_csrf_token()

        response = self.client.post(
            self.LOGIN_URL,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        return self.get_csrf_token()

    # CSRF SECURITY

    def test_csrf_token_generation(self):
        token = self.get_csrf_token()

        self.assertEqual(len(token), 64)

        self.assertIn(
            settings.CSRF_COOKIE_NAME,
            self.client.cookies,
        )

    def test_registration_without_csrf(self):
        response = self.client.post(
            self.REGISTER_URL,
            self.registration_data(),
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertFalse(
            User.objects.filter(
                email="new@example.com"
            ).exists()
        )

    def test_login_without_csrf(self):
        response = self.client.post(
            self.LOGIN_URL,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_login_with_invalid_csrf(self):
        self.get_csrf_token()

        response = self.client.post(
            self.LOGIN_URL,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN="invalid-token",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_untrusted_origin_rejected(self):
        token = self.get_csrf_token()

        response = self.client.post(
            self.LOGIN_URL,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN=token,
            HTTP_ORIGIN="https://untrusted.example",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # USER REGISTRATION

    def test_successful_registration(self):
        token = self.get_csrf_token()

        response = self.client.post(
            self.REGISTER_URL,
            self.registration_data(),
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        user = User.objects.get(
            email="new@example.com"
        )

        self.assertTrue(
            user.check_password(self.PASSWORD)
        )

        self.assertNotEqual(
            user.password,
            self.PASSWORD,
        )

        self.assertNotIn(
            self.PASSWORD.encode(),
            response.content,
        )

        self.assertNotIn(
            user.password.encode(),
            response.content,
        )

        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_duplicate_email_rejected(self):
        token = self.get_csrf_token()

        payload = self.registration_data()
        payload["email"] = self.EMAIL.upper()

        response = self.client.post(
            self.REGISTER_URL,
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertEqual(
            User.objects.filter(
                email__iexact=self.EMAIL
            ).count(),
            1,
        )

    def test_weak_password_rejected(self):
        token = self.get_csrf_token()

        payload = self.registration_data()
        payload["password"] = "123456"

        response = self.client.post(
            self.REGISTER_URL,
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    # USER LOGIN

    def test_successful_login(self):
        self.login_user()

        cookie_name = settings.SESSION_COOKIE_NAME

        self.assertIn(
            cookie_name,
            self.client.cookies,
        )

        self.assertTrue(
            self.client.cookies[cookie_name]["httponly"]
        )

    def test_invalid_credentials(self):
        token = self.get_csrf_token()

        response = self.client.post(
            self.LOGIN_URL,
            {
                "email": self.EMAIL,
                "password": "WrongPassword123!",
            },
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        token = self.get_csrf_token()

        response = self.client.post(
            self.LOGIN_URL,
            {
                "email": self.EMAIL,
                "password": self.PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    # PROFILE SECURITY

    def test_anonymous_profile_access_denied(self):
        response = self.client.get(
            self.PROFILE_URL
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_authenticated_profile_access(self):
        self.login_user()

        response = self.client.get(
            self.PROFILE_URL
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.json()["email"],
            self.EMAIL,
        )

        self.assertNotIn(
            "password",
            response.json(),
        )

    def test_profile_response_not_cached(self):
        self.login_user()

        response = self.client.get(
            self.PROFILE_URL
        )

        self.assertIn(
            "no-store",
            response.headers.get(
                "Cache-Control", ""
            ),
        )

    def test_profile_update(self):
        token = self.login_user()

        response = self.client.patch(
            self.PROFILE_URL,
            {"bio": "Building Gather."},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.bio,
            "Building Gather.",
        )

    def test_profile_update_without_csrf(self):
        self.login_user()

        response = self.client.patch(
            self.PROFILE_URL,
            {"bio": "Unauthorized update"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.user.refresh_from_db()

        self.assertNotEqual(
            self.user.bio,
            "Unauthorized update",
        )

    def test_privilege_escalation_prevention(self):
        token = self.login_user()

        self.client.patch(
            self.PROFILE_URL,
            {
                "is_staff": True,
                "is_superuser": True,
                "email": "changed@example.com",
            },
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.user.refresh_from_db()

        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)

        self.assertEqual(
            self.user.email,
            self.EMAIL,
        )

    # SESSION SECURITY

    def test_logout_invalidates_session(self):
        token = self.login_user()

        cookie_name = settings.SESSION_COOKIE_NAME

        old_session = (
            self.client.cookies[cookie_name].value
        )

        response = self.client.post(
            self.LOGOUT_URL,
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        old_client = APIClient(
            enforce_csrf_checks=True
        )

        old_client.cookies[cookie_name] = old_session

        response = old_client.get(
            self.PROFILE_URL
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # RATE LIMITING

    def test_authentication_rate_limit(self):
        token = self.get_csrf_token()

        payload = {
            "email": self.EMAIL,
            "password": "WrongPassword123!",
        }

        for _ in range(10):
            response = self.client.post(
                self.LOGIN_URL,
                payload,
                format="json",
                HTTP_X_CSRFTOKEN=token,
            )

            self.assertEqual(
                response.status_code,
                status.HTTP_401_UNAUTHORIZED,
            )

        response = self.client.post(
            self.LOGIN_URL,
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_429_TOO_MANY_REQUESTS,
        )


# Create your tests here.
