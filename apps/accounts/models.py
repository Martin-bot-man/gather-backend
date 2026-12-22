
import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower

from .managers import UserManager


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

    bio = models.TextField(
        max_length=500,
        blank=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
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
    def full_name(self):
        return self.get_full_name()

    def __str__(self):
        return self.email
