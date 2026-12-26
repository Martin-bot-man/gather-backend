from unittest.mock import patch
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .engine import Search, compare, sample_options
from .models import Ballot, Shortlist


class AnywhereTests(TestCase):
    root = "/api/v1/anywhere/"

    def setUp(self):
        cache.clear()
        first = date.today() + timedelta(days=60)
        traveler = dict(start=first.isoformat(), end=(first + timedelta(days=7)).isoformat(),
                        budget="1200", currency="USD", origin="Nairobi", hours=18, stops=1)
        self.data = dict(travelers=[traveler, dict(traveler, origin="London", currency="GBP",
                                                   budget="800")], nights=3, rooms="share", mode="budget")
        self.client = APIClient()

    def post(self, path="compare", data=None):
        return self.client.post(self.root + path + "/", self.data if data is None else data, format="json")

    def test_mixed_origins_and_currency(self):
        response = self.post().json()
        self.assertEqual(response["matches"][0]["name"], "Barcelona")
        trip = response["matches"][0]
        self.assertEqual(trip["stay"], "165.00")
        self.assertEqual(trip["people"][1]["cost"], "476.08")
        self.assertEqual(trip["total"], "1586.20")
        self.assertFalse(response["live"])

    def test_solo_and_exact_budget(self):
        self.data["travelers"] = self.data["travelers"][:1]
        cost = self.post().json()["matches"][0]["people"][0]["cost"]
        self.data["travelers"][0]["budget"] = cost
        self.assertEqual(len(self.post().json()["matches"]), 1)

    def test_limits_and_modes(self):
        self.data["travelers"][0]["budget"] = "600"
        for mode in ("budget", "time", "maximum", "balance", "total"):
            self.data["mode"] = mode
            self.assertNotIn("Barcelona", [r["name"] for r in self.post().json()["matches"]])
        self.data["travelers"][1]["stops"] = 0
        self.assertFalse(self.post().json()["matches"])

    def test_invalid_windows_and_group_size(self):
        self.data["travelers"][1]["start"] = self.data["travelers"][0]["end"]
        self.assertEqual(self.post().status_code, 400)
        self.data["travelers"] = self.data["travelers"][:1] * 9
        self.assertEqual(self.post().status_code, 400)

    def test_missing_stale_and_empty_inventory(self):
        query = Search(data=self.data)
        query.is_valid(raise_exception=True)
        items = list(sample_options())
        items[0]["room"] = None
        items[1]["expires"] = timezone.now()
        items[2]["routes"].clear()
        result = compare(query.validated_data, items, timezone.now())
        self.assertEqual(len(result["excluded"]), 3)
        self.assertFalse(result["matches"])
        self.assertFalse(compare(query.validated_data, [], timezone.now())["matches"])

    def test_guest_csrf_and_owner_required(self):
        self.assertEqual(self.post("polls").status_code, 403)
        self.client = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.post("guest", {}).status_code, 403)
        self.assertEqual(self.post().status_code, 403)

    def test_scoped_ballot_and_privacy(self):
        owner = get_user_model().objects.create_user(email="owner@example.invalid")
        self.client.force_login(owner)
        poll = self.post("polls").json()
        path = "polls/" + poll["id"]
        token = self.post(path, {"action": "invite"}).json()["token"]
        self.assertNotEqual(Ballot.objects.get().digest, token)
        self.client.force_login(get_user_model().objects.create_user(email="other@example.invalid"))
        self.assertEqual(self.post(path, {}).status_code, 404)
        self.assertEqual(self.client.get(self.root + "polls/").json(), [])
        self.client.logout()
        guest = {"token": token}
        self.assertEqual(set(self.post("guest", guest).json()), {"choices", "start", "end", "vote"})
        self.assertEqual(self.post("guest", dict(guest, vote="Unknown")).status_code, 400)
        for _ in range(2):
            self.assertEqual(self.post("guest", dict(guest, vote="Diani")).status_code, 200)
        self.assertEqual(self.post("guest", dict(guest, vote="Nyeri")).status_code, 409)
        self.client.force_login(owner)
        self.assertEqual(self.post(path, {}).json()["votes"]["Diani"], 1)
        self.post(path, {"action": "close"})
        self.assertEqual(self.post("guest", guest).status_code, 404)
        Shortlist.objects.update(closed=False, expires=timezone.now())
        self.assertEqual(self.post("guest", guest).status_code, 404)

    @patch("apps.anywhere.views.sample_options", side_effect=TimeoutError)
    def test_inventory_timeout(self, provider):
        self.assertEqual(self.post().status_code, 503)
        provider.assert_called_once()

    def test_malformed_and_throttled(self):
        self.assertEqual(self.post("guest", []).status_code, 400)
        for _ in range(39):
            self.post("guest", {})
        self.assertEqual(self.post("guest", {}).status_code, 429)

    def test_ranking_tradeoff_and_private_rooms(self):
        result = self.post().json()
        self.assertIn("USD 387.20 more than in Nyeri", result["explanation"])
        self.data["mode"] = "total"
        self.assertEqual(self.post().json()["matches"][0]["name"], "Nyeri")
        self.data["rooms"] = "private"
        for row in self.post().json()["matches"]:
            self.assertIn(row["stay"], ("144.00", "204.00", "330.00"))

    def test_invitation_limit_and_missing_token(self):
        self.assertEqual(self.post("guest", {}).status_code, 404)
        owner = get_user_model().objects.create_user(email="host@example.invalid")
        self.client.force_login(owner)
        path = "polls/" + self.post("polls").json()["id"]
        for _ in range(8):
            self.assertEqual(self.post(path, {"action": "invite"}).status_code, 201)
        self.assertEqual(self.post(path, {"action": "invite"}).status_code, 400)
