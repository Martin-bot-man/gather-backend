from config.mail import frontend_origin
from .base import *


DEBUG = False

SECURE_SSL_REDIRECT = True

SESSION_COOKIE_SECURE = True

CSRF_COOKIE_SECURE = True

SECURE_CONTENT_TYPE_NOSNIFF = True

SECURE_HSTS_SECONDS = 3600

X_FRAME_OPTIONS = "DENY"

DATABASES["default"]["OPTIONS"]["sslmode"] = "verify-full"

GATHER_FRONTEND_URL = frontend_origin(env("GATHER_FRONTEND_URL", default=""))
CSRF_TRUSTED_ORIGINS = [GATHER_FRONTEND_URL]
EMAIL_BACKEND = "config.mail.DisabledEmailBackend"
