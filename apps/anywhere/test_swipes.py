from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import SwipeRound
from .swipes import DECK


class SwipeTests(TestCase):
    url = "/api/v1/anywhere/swipes/"

    def setUp(self):
        cache.clear()
        self.host = APIClient()
        self.host.force_login(get_user_model().objects.create_user(email="test@example.invalid"))
        self.guest = APIClient()
        self.game = self.call(self.host, "create", seats=2).json()
        self.invite = {"invite": self.game["invite"]}
        self.ref = {"id": self.game["id"]}
        self.picks = {name: i < 2 for i, name in enumerate(DECK)}

    def call(self, client, action, **data):
        return client.post(self.url, dict(action=action, **data), format="json")

    def test_guest_first_ties_and_reserved_host_seat(self):
        view = self.call(self.guest, "read", **self.invite).json()
        self.assertFalse(view["host"])
        self.assertNotIn("invite", view)
        first = self.call(self.guest, "vote", picks=self.picks, **self.invite).json()
        self.assertNotIn("matches", first)
        self.assertNotIn("ballots", first)
        self.assertEqual(self.call(APIClient(), "read", **self.invite).status_code, 404)
        last = self.call(self.host, "vote", picks=self.picks, **self.ref).json()
        self.assertEqual(last["matches"], DECK[:2])
        self.assertEqual(self.call(self.guest, "read", **self.invite).json()["matches"], DECK[:2])
        self.assertEqual(self.call(self.host, "vote", picks=self.picks, **self.ref).json()["count"], 2)
        self.assertEqual(self.call(self.host, "vote", picks=dict.fromkeys(DECK, False),
                                   **self.ref).status_code, 409)

    def test_all_skips_and_validation(self):
        self.call(self.guest, "read", **self.invite)
        for picks in [{}, dict.fromkeys(DECK, 1), [], dict(self.picks, invalid=True)]:
            self.assertEqual(self.call(self.host, "vote", picks=picks, **self.ref).status_code, 400)
        self.call(self.host, "vote", picks=dict.fromkeys(DECK, False), **self.ref)
        end = self.call(self.guest, "vote", picks=self.picks, **self.invite).json()
        self.assertEqual(end["matches"], [])
        self.assertEqual(end["likes"], 0)

    def test_owner_expiry_and_revocation(self):
        self.assertEqual(self.call(self.guest, "create", seats=2).status_code, 403)
        self.assertEqual(self.call(self.guest, "read", invite="bad").status_code, 404)
        self.assertEqual(self.call(self.guest, "close", **self.invite).status_code, 404)
        self.guest.force_login(get_user_model().objects.create_user(email="other@example.invalid"))
        self.assertEqual(self.call(self.guest, "read", **self.ref).status_code, 404)
        self.assertEqual(self.call(self.guest, "close", **self.invite).status_code, 404)
        self.call(self.host, "close", **self.ref)
        self.assertEqual(self.call(self.guest, "read", **self.invite).status_code, 404)
        self.assertEqual(self.call(self.host, "create", seats=9).status_code, 400)
        new = self.call(self.host, "create", seats=3).json()
        SwipeRound.objects.update(expires=timezone.now())
        self.assertEqual(self.call(self.guest, "read", invite=new["invite"]).status_code, 404)
        self.assertEqual(self.call(APIClient(enforce_csrf_checks=True), "read", **self.invite).status_code, 403)

    def test_star_resolves_legacy_ballot_tie(self):
        self.call(self.guest, "read", **self.invite)
        self.assertEqual(self.call(self.host, "vote", picks=self.picks,
                                  star=DECK[4], **self.ref).status_code, 400)
        first = self.call(self.guest, "vote", picks=self.picks, **self.invite).json()
        self.assertNotIn("starTie", first)
        last = self.call(self.host, "vote", picks=self.picks, star=DECK[1], **self.ref).json()
        self.assertEqual(last["matches"], [DECK[1]])
        self.assertEqual(last["likes"], 2)
        self.assertTrue(last["starTie"])

    def test_star_never_beats_more_likes(self):
        self.call(self.guest, "read", **self.invite)
        self.call(self.host, "vote", picks=self.picks, star=DECK[1], **self.ref)
        picks = {city: city == DECK[0] for city in DECK}
        result = self.call(self.guest, "vote", picks=picks, **self.invite).json()
        self.assertEqual(result["matches"], [DECK[0]])
        self.assertFalse(result["starTie"])
