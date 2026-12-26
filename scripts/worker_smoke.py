"""Run from backend root with .venv/bin/python scripts/worker_smoke.py."""
import os
import secrets
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.fernet import Fernet


def synthetic_password():
    # Use a different alphabet from the email UUID to avoid similarity failures.
    return "".join(secrets.choice("ghijklmnopqrstuvwxyz") for _ in range(28)) + "!A2"


def wait_for(predicate, label):
    for _ in range(150):
        if predicate():
            return
        time.sleep(0.2)
    raise RuntimeError(f"Timeout waiting for {label}")


def stop(process):
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run(root, stack):
    def launch(*args):
        process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stack.callback(stop, process)
        return process

    sys.path[:0] = [str(root), os.getcwd()]
    os.environ.update(
        DJANGO_SETTINGS_MODULE="isolated_settings",
        PYTHONPATH=os.pathsep.join(sys.path[:2]),
        SMOKE_KEY=Fernet.generate_key().decode(),
    )
    (root / "isolated_settings.py").write_text("""
import os
from pathlib import Path
from config.settings.testing import *

ROOT = Path(__file__).parent
ALLOWED_HOSTS = ["testserver"]
DATABASES["default"]["NAME"] = "gather_test_db"
EMAIL_OUTBOX_KEYS = [os.environ["SMOKE_KEY"]]
EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
EMAIL_FILE_PATH = ROOT / "mail"
CELERY_TASK_ALWAYS_EAGER = False
CELERY_BROKER_URL = "redis+socket://" + str(ROOT / "redis.sock")
CELERY_BEAT_SCHEDULE["recover-email-outbox"]["schedule"] = 2.0
""")
    import django
    django.setup()
    from config import celery_app
    assert celery_app.conf.broker_url == "redis+socket://" + str(root / "redis.sock")
    from django.contrib.auth import get_user_model
    from django.db import connection, transaction
    from django.utils import timezone
    from rest_framework.test import APIClient
    from apps.accounts.models import EmailOutbox, EmailVerificationToken
    from apps.accounts.emails import request_verification_email
    from apps.accounts.outbox import read_email_payload
    from apps.accounts.password_reset_emails import request_password_reset_email
    from apps.accounts.password_reset import reset_password
    from redis import Redis

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        if cursor.fetchone()[0] != "gather_test_db" or EmailOutbox.objects.exists():
            raise RuntimeError("Requires isolated gather_test_db with an empty outbox")

    email = f"smoke-{uuid.uuid4()}@example.invalid"
    client = APIClient(enforce_csrf_checks=True)
    csrf = client.get("/api/v1/auth/csrf/").json()["csrfToken"]
    # Deliberately start without a broker. Beat must recover this job.
    with transaction.atomic():
        response = client.post("/api/v1/auth/register/", {
            "email": email, "first_name": "Test", "last_name": "Worker",
            "password": synthetic_password(),
        }, format="json", HTTP_X_CSRFTOKEN=csrf)
        assert response.status_code == 201, response.status_code
        user = get_user_model().objects.get(email=email)
        stack.callback(get_user_model().objects.filter(pk=user.pk, email=email).delete)
        stale = EmailOutbox.objects.get(user=user)
    EmailVerificationToken.objects.filter(user=user).update(
        issued_at=timezone.now() - timedelta(minutes=2)
    )
    assert request_verification_email(user.pk)
    valid = EmailOutbox.objects.filter(user=user).exclude(pk=stale.pk).get()
    sock = root / "redis.sock"
    launch("redis-server", "--port", "0", "--unixsocket", str(sock),
           "--unixsocketperm", "700", "--save", "", "--dir", str(root))
    wait_for(sock.exists, "private Redis")
    broker = Redis(unix_socket_path=str(sock))
    celery = [sys.executable, "-m", "celery", "-A", "config"]
    launch(*celery, "beat", "-s", str(root / "schedule"))
    wait_for(lambda: broker.llen("gather.default"), "Beat recovery message")
    launch(*celery, "worker", "--pool=solo", "--without-gossip", "--without-mingle",
           "-Q", "gather.default,gather.email")

    def delivered(job, status="sent"):
        wait_for(lambda: EmailOutbox.objects.filter(pk=job.pk, status=status).exists(), status)

    delivered(stale, "cancelled")
    delivered(valid)
    with transaction.atomic():
        assert request_password_reset_email(email)
        job = EmailOutbox.objects.get(user=user, kind=EmailOutbox.Kind.PASSWORD_RESET)
        token = read_email_payload(job)["token"]
        assert not broker.llen("gather.email")
    delivered(job)
    assert reset_password(user.pk, token, synthetic_password())
    delivered(EmailOutbox.objects.get(user=user, kind=EmailOutbox.Kind.PASSWORD_CHANGED))
    assert len(list((root / "mail").glob("*.log"))) == 3
    print("PASS: broker outage, Beat recovery, stale cancellation and three deliveries")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    with TemporaryDirectory() as directory, ExitStack() as stack:
        run(Path(directory), stack)
