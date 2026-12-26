from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.test import SimpleTestCase, override_settings

from config.mail import frontend_origin


class MailSettingsTests(SimpleTestCase):
    def test_origin(self):
        self.assertEqual(frontend_origin("https://app.example.org/"), "https://app.example.org")

    def test_invalid_origins(self):
        for value in ("", "http://example.org", "https://user@example.org",
                      "https://example.org/path", "https://example.org#fragment",
                      "https://example.org?x", "https://example.org:99999",
                      "https://example.org\\@other.example.org"):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                frontend_origin(value)

    @override_settings(EMAIL_BACKEND="config.mail.DisabledEmailBackend")
    def test_disabled_transport_never_reports_delivery(self):
        self.assertEqual(send_mail("Test", "Test", None, ["test@example.invalid"]), 0)
