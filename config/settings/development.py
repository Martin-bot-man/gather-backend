from .base import *


DEBUG = True

# Email configuration for local development

EMAIL_BACKEND = (
    "django.core.mail.backends.console.EmailBackend"
)

DEFAULT_FROM_EMAIL = "Gather <no-reply@example.com>"

GATHER_FRONTEND_URL = "http://localhost:3000"