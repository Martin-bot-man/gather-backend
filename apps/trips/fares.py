"""Read-only cached one-way fares. No traveler identity, payment or booking."""
import json
import os
from datetime import date
from http.client import HTTPSConnection, HTTPException
from urllib.parse import urlencode

from django.core.cache import cache
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView


class Route(serializers.Serializer):
    origin = serializers.RegexField(r"\A[A-Z]{3}\Z")
    destination = serializers.RegexField(r"\A[A-Z]{3}\Z")


class FareRate(UserRateThrottle):
    scope = "fares"
    rate = "10/min"


def search(route, token):
    connection = HTTPSConnection("api.travelpayouts.com", timeout=6)
    try:
        params = urlencode(dict(route, currency="usd", sorting="price", limit=10, one_way="true"))
        connection.request("GET", "/aviasales/v3/prices_for_dates?" + params,
                           headers={"X-Access-Token": token, "Accept-Encoding": "identity"})
        result = connection.getresponse()
        if result.status != 200:
            raise ValueError
        payload = json.loads(result.read(65536))
        if not payload["success"] or payload.get("currency", "usd").lower() != "usd":
            raise ValueError
        for item in payload["data"]:
            if any(item.get(key) != value for key, value in route.items()):
                continue
            day = date.fromisoformat(item["departure_at"][:10])
            price = item["price"]
            if (type(price) in (int, float) and 0 < price < 1000000
                    and day >= timezone.localdate() and not item.get("return_at")):
                return {"usd": price, "departure": day.isoformat(), "checked": timezone.now().isoformat()}
        return {}
    finally:
        connection.close()


@method_decorator(never_cache, name="dispatch")
class Fares(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [FareRate]

    def get(self, request):
        serializer = Route(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        route = serializer.validated_data
        token = os.getenv("TRAVELPAYOUTS_API_TOKEN")
        if not token:
            return Response({"state": "unconfigured"})
        key = "fare-usd-{}-{}-{}".format(route["origin"], route["destination"], timezone.localdate())
        try:
            fare = cache.get(key)
            if fare is None:
                fare = search(route, token)
                cache.set(key, fare, 600)
        except (OSError, HTTPException, KeyError, ValueError, TypeError, AttributeError):
            return Response({"state": "unavailable"})
        return Response({"state": "cached", **fare} if fare else {"state": "empty"})
