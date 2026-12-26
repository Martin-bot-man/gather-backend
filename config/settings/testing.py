import os
from copy import deepcopy
from cryptography.fernet import Fernet


from .development import *


DEBUG = False

DATABASES = deepcopy(DATABASES)

DATABASES["default"]["TEST"] = {
    "NAME": "gather_test_db",
}

EMAIL_BACKEND = (
    "django.core.mail.backends.locmem.EmailBackend"
)

CACHES = {
    "default": {
        "BACKEND": (
            "django.core.cache.backends.locmem.LocMemCache"
        ),
        "LOCATION": "gather-auth-tests",
    }
}

# Celery prefers these environment variables over Django settings.
for name in ("CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL"):
    os.environ.pop(name, None)

CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
EMAIL_OUTBOX_KEYS = [
    Fernet.generate_key().decode()
]

