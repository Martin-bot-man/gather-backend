
import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower

from .managers import UserManager
from django.utils import timezone


class User(AbstractUser):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    username = None

    email = models.EmailField(
        unique=True,
    )

    avatar = models.TextField(blank=True, default="")

    bio = models.TextField(
        max_length=500,
        blank=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )
    email_verified_at = models.DateTimeField(
    null=True,
    blank=True,
    editable=False,
)
    

    USERNAME_FIELD = "email"

    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        db_table = "users"
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="users_unique_email_ci",
            ),
        ]

    def save(self, *args, **kwargs):
        self.email = UserManager.normalize_email(
            self.email
        )

        super().save(*args, **kwargs)
    @property
    def is_email_verified(self):
         return self.email_verified_at is not None    

    @property
    def full_name(self):
        return self.get_full_name()

    def __str__(self):

        return self.email
class EmailVerificationToken(models.Model):

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="email_verification_token",
    )

    email = models.EmailField(max_length=254)

    token_hash = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
    )

    issued_at = models.DateTimeField()

    expires_at = models.DateTimeField(
        db_index=True,
    )

    consumed_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
    )

    def __str__(self):
        return f"Email verification for user {self.user_id}"

class EmailOutbox(models.Model):

    class Kind(models.TextChoices):
        VERIFICATION = "verification", "Email verification"
        PASSWORD_RESET = "password_reset", "Password reset"
        PASSWORD_CHANGED = "password_changed", "Password changed"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="outgoing_emails",
    )

    kind = models.CharField(
        max_length=32,
        choices=Kind.choices,
    )

    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )

    encrypted_payload = models.BinaryField(editable=False)

    attempt_count = models.PositiveIntegerField(default=0)

    next_attempt_at = models.DateTimeField(default=timezone.now)

    expires_at = models.DateTimeField()

    lease_id = models.UUIDField(
        null=True,
        blank=True,
        editable=False,
    )

    lease_until = models.DateTimeField(null=True, blank=True)

    last_error_code = models.CharField(
        max_length=64,
        blank=True,
        default="",
    )

    sent_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

        indexes = [
            models.Index(
                fields=["status", "next_attempt_at"],
                name="email_outbox_due_idx",
            ),
            models.Index(
                fields=["status", "lease_until"],
                name="email_outbox_lease_idx",
            ),
            models.Index(
                fields=["expires_at"],
                name="email_outbox_expiry_idx",
            ),
        ]

    def __str__(self):
        return f"{self.kind} | {self.status} | {self.pk}"    