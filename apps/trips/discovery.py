import json
from http.client import HTTPConnection, HTTPException

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.anywhere.models import Shortlist
from .models import CityPost, Trip
from .views import TripRate


def city_key(label):
    label = label.strip().casefold()
    return {"diani": "diani beach, ke", "diani beach": "diani beach, ke",
            "nairobi": "nairobi, ke", "nyeri": "nyeri, ke", "barcelona": "barcelona, es",
            "mombasa": "mombasa, ke"}.get(label, label)


class Listing(serializers.Serializer):
    trip = serializers.UUIDField()
    theme = serializers.ChoiceField(choices=["Food", "Wildlife", "Beaches", "Culture", "Hiking"])
    rating = serializers.IntegerField(min_value=0, max_value=5, default=0)


@method_decorator(never_cache, name="dispatch")
class Discover(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [TripRate]

    def get(self, request):
        city = request.query_params.get("city", "").strip().casefold()
        if not 1 <= len(city) <= 120:
            return Response(status=400)
        today = timezone.localdate()
        posts = CityPost.objects.filter(city=city_key(city)).order_by("-created")
        groups = posts.filter(rating=0, trip__mode="group", trip__start__gte=today)
        tips = posts.filter(rating__gt=0, trip__end__lt=today)
        mine = Trip.objects.filter(owner=request.user)
        voted = Shortlist.objects.filter(owner=request.user, ballots__vote__gt="").distinct()
        return Response({
            "groups": [{"theme": item.theme, "month": item.trip.start.strftime("%B %Y")}
                       for item in groups.select_related("trip")[:12]],
            "reviews": list(tips.values("rating", "theme")[:12]),
            "badges": [name for name, earned in [
                ("Rally the crew", voted.exists()),
                ("Group decision", mine.filter(poll__isnull=False).exists()),
                ("Local tip", mine.filter(listing__rating__gt=0).exists()),
            ] if earned],
        })

    @transaction.atomic
    def post(self, request):
        form = Listing(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        trip = get_object_or_404(Trip.objects.select_for_update(), owner=request.user, pk=data["trip"])
        today = timezone.localdate()
        if data["rating"]:
            if trip.end >= today:
                return Response(status=400)
        elif trip.mode != "group" or trip.start < today:
            return Response(status=400)
        CityPost.objects.update_or_create(trip=trip, defaults={
            "city": city_key(trip.destination),
            "theme": data["theme"], "rating": data["rating"],
        })
        return Response({"published": True})

    def delete(self, request):
        field = serializers.UUIDField()
        pk = field.run_validation(request.data.get("trip"))
        CityPost.objects.filter(trip_id=pk, trip__owner=request.user).delete()
        return Response(status=204)


class ChatRate(UserRateThrottle):
    scope = "planner"
    rate = "8/min"


class Prompt(serializers.Serializer):
    question = serializers.CharField(max_length=500)
    destination = serializers.CharField(max_length=120)
    previous = serializers.ListField(child=serializers.CharField(max_length=800),
                                     max_length=4, default=list)

    def validate_previous(self, messages):
        if len(messages) % 2:
            raise serializers.ValidationError("Incomplete conversation")
        return messages


@method_decorator(never_cache, name="dispatch")
class Assistant(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ChatRate]

    def post(self, request):
        form = Prompt(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        messages = [{"role": "system", "content": (
            "You are Gather, a friendly trip planner. Answer in 65 words or less. "
            "Suggest practical activities and a follow-up question. No live prices, "
            "reservations, reviews or group data. Never invent those or provide links. "
            "Use the destination only if the traveler does not specify a different one."
        )}]
        for i, line in enumerate(data["previous"]):
            messages.append({"role": "user" if i % 2 == 0 else "assistant", "content": line})
        messages.append({"role": "user", "content":
                         f"Selected destination: {data['destination']}\n{data['question']}"})
        connection = HTTPConnection("127.0.0.1", 18086, timeout=24)
        try:
            key_file = settings.BASE_DIR.parent / "together-app" / ".local-ai" / "planner.key"
            token = key_file.read_text().strip()
            if not token:
                raise ValueError
            connection.request("POST", "/v1/chat/completions", json.dumps({
                "model": "gather", "messages": messages, "max_tokens": 140, "temperature": 0.35,
            }), {"Content-Type": "application/json", "Authorization": "Bearer " + token})
            response = connection.getresponse()
            if response.status == 200:
                answer = json.loads(response.read(32768))["choices"][0]["message"]["content"]
                if isinstance(answer, str) and answer.strip():
                    return Response({"reply": answer.strip()[:800]})
        except (OSError, HTTPException, KeyError, IndexError, ValueError, TypeError):
            pass
        finally:
            connection.close()
        return Response({"detail": "Local planner unavailable."}, status=503)
