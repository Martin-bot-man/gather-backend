from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.anywhere.models import Ballot, Shortlist
from .models import Trip


class TripTests(TestCase):
    root = "/api/v1/trips/"

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.owner = get_user_model().objects.create_user(email="owner@example.invalid")
        self.other = get_user_model().objects.create_user(email="other@example.invalid")
        self.client.force_login(self.owner)
        self.data = dict(destination="Diani", start="2030-02-02", end="2030-02-06")
        self.poll = Shortlist.objects.create(owner=self.owner, choices=["Diani", "Nyeri"],
            start=self.data["start"], end=self.data["end"], expires=timezone.now()+timedelta(days=1))
        self.url = self.root + "from-poll/" + str(self.poll.pk) + "/"

    def vote(self, name="Diani"):
        Ballot.objects.create(poll=self.poll, digest=str(Ballot.objects.count()), vote=name)

    def convert(self, name="Diani"):
        return self.client.post(self.url, {"confirm":name}, format="json")

    def test_default_private_and_owner_scope(self):
        result = self.client.post(self.root, dict(self.data, owner=str(self.other.pk)), format="json")
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data["mode"], "solo")
        url = self.root + result.data["id"] + "/"
        self.assertEqual(self.client.patch(url, {"notes":"Private"}).status_code, 200)
        self.assertEqual(self.client.get(url).data["notes"], "Private")
        self.assertEqual(self.client.patch(url, {"completed": ["stay"]}, format="json").status_code, 200)
        self.assertEqual(self.client.get(url).data["completed"], ["stay"])
        self.assertEqual(self.client.patch(url, {"completed": ["bad"]}, format="json").status_code, 400)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.root).data["count"], 0)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"notes":"changed"}).status_code, 404)
        self.assertEqual(self.convert().status_code, 404)

    def test_csrf_and_anonymous(self):
        strict = APIClient(enforce_csrf_checks=True)
        self.assertEqual(strict.get(self.root).status_code, 403)
        strict.force_login(self.owner)
        self.assertEqual(strict.post(self.root, self.data).status_code, 403)
        self.assertEqual(strict.post(self.url, {"confirm":"Diani"}).status_code, 403)

    def test_bad_dates(self):
        self.assertEqual(self.client.post(self.root, dict(self.data, end="2029-02-01")).status_code, 400)

    def test_conversion_is_idempotent_and_revokes_guest_access(self):
        self.vote()
        first = self.convert()
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.convert().data["id"], first.data["id"])
        self.assertEqual(Trip.objects.count(), 1)
        self.assertEqual(first.data["mode"], "group")
        self.poll.refresh_from_db()
        self.assertTrue(self.poll.closed)

    def test_tie_no_votes_or_stale_winner(self):
        self.assertEqual(self.convert().status_code, 409)
        self.vote()
        self.assertEqual(self.convert("Nyeri").status_code, 409)
        self.vote("Nyeri")
        self.assertEqual(self.convert().status_code, 409)
        self.assertFalse(Trip.objects.exists())

    def test_expired_or_closed(self):
        self.vote()
        Shortlist.objects.update(closed=True)
        self.assertEqual(self.convert().status_code, 409)
        Shortlist.objects.update(closed=False, expires=timezone.now())
        self.assertEqual(self.convert().status_code, 409)

    def test_rollback(self):
        self.vote()
        with patch.object(Shortlist, "save", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.convert()
        self.assertFalse(Trip.objects.exists())
        self.poll.refresh_from_db()
        self.assertFalse(self.poll.closed)
