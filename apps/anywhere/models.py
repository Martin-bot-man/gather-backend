import uuid

from django.conf import settings
from django.db import models


class Shortlist(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    choices = models.JSONField()
    start = models.DateField()
    end = models.DateField()
    expires = models.DateTimeField(db_index=True)
    closed = models.BooleanField(default=False)


class Ballot(models.Model):
    poll = models.ForeignKey(Shortlist, related_name="ballots", on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    vote = models.CharField(max_length=32, blank=True)


class SwipeRound(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    seats = models.PositiveSmallIntegerField()
    cards = models.JSONField()
    # At most eight immutable ballots, updated under a row lock.
    ballots = models.JSONField(default=dict)
    expires = models.DateTimeField(db_index=True)
    closed = models.BooleanField(default=False)
