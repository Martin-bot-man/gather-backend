from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.mail.backends.base import BaseEmailBackend
from django.core.validators import URLValidator


def frontend_origin(value):
    """Read one canonical HTTPS origin, never a request-controlled host."""
    try:
        URLValidator(schemes=["https"])(value)
        parsed = urlsplit(value)
        if (
            parsed.username is not None or not parsed.hostname
            or parsed.port == 0 or parsed.netloc.endswith(":")
            or parsed.path not in ("", "/") or any(c in value for c in "?#\\")
            or any(c.isspace() for c in value)
        ):
            raise ValueError
    except (ValueError, ValidationError):
        raise ImproperlyConfigured(
            "Set GATHER_FRONTEND_URL to a trusted HTTPS origin."
        ) from None
    return value.rstrip("/")


class DisabledEmailBackend(BaseEmailBackend):
    """Avoid implicit SMTP or false success before a provider is approved."""

    def send_messages(self, email_messages):
        return 0
