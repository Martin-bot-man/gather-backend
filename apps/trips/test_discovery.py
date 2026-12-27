from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Trip


class DiscoveryTests(TestCase):
    url = "/api/v1/trips/discover/"
    chat = "/api/v1/trips/assistant/"

    def setUp(self):
        cache.clear()
        self.owner = get_user_model().objects.create_user(email="a@example.invalid")
        self.other = get_user_model().objects.create_user(email="b@example.invalid")
        self.client = APIClient()
        self.client.force_login(self.owner)
        day = timezone.localdate() + timedelta(days=10)
        self.trip = Trip.objects.create(owner=self.owner, destination="Nairobi, KE",
                                        start=day, end=day, mode="group", notes="Private note")
        self.share = dict(trip=str(self.trip.pk), theme="Food")

    def discover(self):
        return self.client.get(self.url, {"city":"nairobi, ke"}).data

    def test_private_until_shared_and_revoked_on_edit(self):
        self.assertEqual(self.discover()["groups"], [])
        self.assertEqual(self.client.post(self.url, self.share).status_code, 200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.url, self.share).status_code, 404)
        self.client.delete(self.url, self.share, format="json")
        self.assertEqual(set(self.discover()["groups"][0]), {"theme", "month"})
        self.client.force_login(self.owner)
        self.client.patch("/api/v1/trips/"+str(self.trip.pk)+"/", {"destination":"Lamu"}, format="json")
        self.assertEqual(self.discover()["groups"], [])
        self.assertFalse(hasattr(self.trip, "listing"))

    def test_review_requires_past_dates(self):
        self.share["rating"] = 5
        self.assertEqual(self.client.post(self.url, self.share).status_code, 400)
        self.trip.start = self.trip.end = timezone.localdate() - timedelta(days=2)
        self.trip.save()
        self.assertEqual(self.client.post(self.url, self.share).status_code, 200)
        self.assertEqual(self.discover()["reviews"], [{"theme":"Food","rating":5}])
        self.assertIn("Local tip", self.discover()["badges"])
        self.client.delete(self.url, self.share, format="json")
        self.assertEqual(self.discover()["reviews"], [])

    def test_auth_and_csrf(self):
        strict = APIClient(enforce_csrf_checks=True)
        self.assertEqual(strict.get(self.url).status_code, 403)
        strict.force_login(self.owner)
        for url in [self.chat, self.url]:
            self.assertEqual(strict.post(url, self.share).status_code, 403)

    @patch("pathlib.Path.read_text", return_value="synthetic")
    @patch("apps.trips.discovery.HTTPConnection")
    def test_chat(self, connection, _read):
        data = dict(destination="Nairobi", question="Give me a day trip")
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"message":{"content":"A walk"}}]}'
        self.assertEqual(self.client.post(self.chat, data).data, {"reply":"A walk"})
        self.assertNotIn(self.owner.email, str(connection.mock_calls))
        connection.return_value.request.side_effect = TimeoutError
        self.assertEqual(self.client.post(self.chat, data).status_code, 503)
        self.assertEqual(self.client.post(self.chat, dict(data, question="x"*501)).status_code, 400)

    @patch.dict("os.environ", {"TRAVELPAYOUTS_API_TOKEN": "synthetic"})
    @patch("apps.trips.fares.HTTPSConnection")
    def test_indicative_fares(self, client):
        url = "/api/v1/trips/fares/?origin=NBO&destination=BCN"
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = (b'{"success":true,"data":[{"origin":"NBO",'
                                      b'"destination":"BCN","price":411,"departure_at":"2090-05-01"}]}')
        self.assertEqual(self.client.get(url).data["usd"], 411)
        self.assertNotIn("synthetic", str(client.return_value.request.call_args.args))
        self.client.get(url)
        self.assertEqual(client.call_count, 1)
        self.assertEqual(self.client.get(url+"X").status_code, 400)
        response.status = 500
        self.assertEqual(self.client.get(url.replace("BCN","LON")).data["state"], "unavailable")

    @patch.dict("os.environ", {"TRAVELPAYOUTS_API_TOKEN": ""})
    def test_missing_fare_access(self):
        url = "/api/v1/trips/fares/?origin=NBO&destination=BCN"
        self.assertEqual(self.client.get(url).data, {"state":"unconfigured"})
