from collections import Counter

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import generics, mixins, serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.anywhere.models import Shortlist
from .models import CityPost, Trip


class TripData(serializers.ModelSerializer):
    published = serializers.SerializerMethodField()
    completed = serializers.MultipleChoiceField(choices=("transport", "stay", "activities", "payments"), required=False)

    def validate_completed(self, value):
        return sorted(value)

    def get_published(self, obj):
        return hasattr(obj, "listing")

    class Meta:
        model = Trip
        fields = ("id", "destination", "mode", "start", "end", "notes", "published", "completed")
        read_only_fields = ("id",)

    def validate(self, attrs):
        start = attrs.get("start", getattr(self.instance, "start", None))
        end = attrs.get("end", getattr(self.instance, "end", None))
        if start and end and end < start:
            raise serializers.ValidationError("Return must be on or after departure.")
        return attrs


class TripRate(UserRateThrottle):
    scope = "trips"
    rate = "60/min"


@method_decorator(never_cache, name="dispatch")
class PrivateTrips(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [TripRate]
    serializer_class = TripData

    def get_queryset(self):
        trips = Trip.objects.filter(owner=self.request.user).select_related("listing")
        if self.request.query_params.get("upcoming") == "1":
            return trips.filter(end__gte=timezone.localdate())
        return trips


class Collection(PrivateTrips, mixins.ListModelMixin, mixins.CreateModelMixin):
    def get(self, request):
        return self.list(request)

    def post(self, request):
        return self.create(request)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class Detail(PrivateTrips, mixins.RetrieveModelMixin, mixins.UpdateModelMixin):
    def get(self, request, pk):
        return self.retrieve(request)

    @transaction.atomic
    def patch(self, request, pk):
        trip = get_object_or_404(Trip.objects.select_for_update(), owner=request.user, pk=pk)
        if any(key in request.data and str(request.data[key]).strip() != str(getattr(trip, key))
               for key in ("start", "end", "destination", "mode")):
            CityPost.objects.filter(trip=trip).delete()
        return self.partial_update(request)

    http_method_names = ["get", "patch", "head", "options"]


class Convert(PrivateTrips):
    @transaction.atomic
    def post(self, request, pk):
        poll = get_object_or_404(Shortlist.objects.select_for_update(), pk=pk, owner=request.user)
        existing = self.get_queryset().filter(poll=poll).first()
        if existing:
            return Response(TripData(existing).data)
        if poll.closed or poll.expires <= timezone.now():
            return Response({"detail": "This poll has closed."}, status=409)
        votes = Counter(poll.ballots.exclude(vote="").values_list("vote", flat=True))
        leaders = votes.most_common(2)
        if not leaders or (len(leaders) == 2 and leaders[0][1] == leaders[1][1]):
            return Response({"detail": "A single winner is required."}, status=409)
        winner = leaders[0][0]
        if not isinstance(request.data, dict) or request.data.get("confirm") != winner:
            return Response({"detail": "Refresh the votes and confirm the winner."}, status=409)
        trip = Trip.objects.create(owner=request.user, poll=poll, mode=Trip.Mode.GROUP,
                                   destination=winner, start=poll.start, end=poll.end)
        poll.closed = True
        poll.save(update_fields=["closed"])
        return Response(TripData(trip).data, status=201)
