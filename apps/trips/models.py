import uuid
from django.conf import settings
from django.db import models


class Trip(models.Model):
    class Mode(models.TextChoices):
        SOLO = "solo", "Solo"
        GROUP = "group", "Group"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    poll = models.OneToOneField("anywhere.Shortlist", null=True, on_delete=models.SET_NULL)
    mode = models.CharField(max_length=5, choices=Mode.choices, default=Mode.SOLO)
    destination = models.CharField(max_length=120)
    start = models.DateField()
    end = models.DateField()
    notes = models.TextField(max_length=2000, blank=True)
    completed = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["start", "id"]
        indexes = [models.Index(fields=["owner", "start"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(end__gte=models.F("start")), name="trip_valid_dates"),
            models.CheckConstraint(condition=models.Q(mode__in=["solo", "group"]), name="trip_valid_mode"),
        ]


class CityPost(models.Model):
    """A separate, revocable travel tip or anonymous group listing."""
    trip = models.OneToOneField(Trip, related_name="listing", on_delete=models.CASCADE)
    city = models.CharField(max_length=120, db_index=True)
    theme = models.CharField(max_length=24)
    rating = models.PositiveSmallIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)
