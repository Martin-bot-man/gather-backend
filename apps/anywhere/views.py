from collections import Counter
import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import serializers
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from .engine import Search, compare, sample_options
from .models import Ballot, Shortlist


class InventoryUnavailable(APIException):
    status_code = 503
    default_detail = "Travel estimates are temporarily unavailable."


class Limit(UserRateThrottle):
    scope = "anywhere"
    rate = "40/min"


@method_decorator([never_cache, csrf_protect, sensitive_post_parameters()], name="dispatch")
class Protected(APIView):
    throttle_classes = [Limit]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == "POST" and not isinstance(request.data, dict):
            raise serializers.ValidationError("Expected a JSON object.")


def results(request):
    search = Search(data=request.data)
    search.is_valid(raise_exception=True)
    try:
        return compare(search.validated_data, sample_options(), timezone.now())
    except (TimeoutError, ConnectionError):
        raise InventoryUnavailable() from None


class Compare(Protected):
    permission_classes = [AllowAny]

    def post(self, request):
        return Response(results(request))


def summary(poll):
    counts = Counter(ballot.vote for ballot in poll.ballots.all())
    return dict(id=poll.pk, choices=poll.choices, start=poll.start, end=poll.end,
                expires=poll.expires, closed=poll.closed or poll.expires <= timezone.now(),
                votes={name: counts[name] for name in poll.choices})


class Polls(Protected):
    def get(self, request):
        polls = (Shortlist.objects.filter(owner=request.user, expires__gt=timezone.now(), closed=False)
                 .prefetch_related("ballots").order_by("-expires")[:10])
        return Response([summary(poll) for poll in polls])

    @transaction.atomic
    def post(self, request):
        result = results(request)
        choices = [item["name"] for item in result["matches"]]
        if len(choices) < 2:
            raise serializers.ValidationError("Choose at least two compatible options.")
        poll = Shortlist.objects.create(owner=request.user, choices=choices, start=result["start"],
                                        end=result["end"], expires=timezone.now() + timedelta(days=2))
        return Response(summary(poll), status=201)


class Manage(Protected):
    @transaction.atomic
    def post(self, request, pk):
        poll = Shortlist.objects.select_for_update().filter(pk=pk, owner=request.user).first()
        if not poll:
            raise NotFound()
        action = request.data.get("action")
        if action == "close":
            poll.closed = True
            poll.save(update_fields=["closed"])
        if action == "invite":
            if poll.closed or poll.expires <= timezone.now() or poll.ballots.count() >= 8:
                raise serializers.ValidationError("Closed or invitation limit reached.")
            token = secrets.token_urlsafe(32)
            Ballot.objects.create(poll=poll, digest=hashlib.sha256(token.encode()).hexdigest())
            return Response({"token": token}, status=201)
        return Response(summary(poll))


class Guest(Protected):
    permission_classes = [AllowAny]
    authentication_classes = []

    @transaction.atomic
    def post(self, request):
        token = request.data.get("token")
        if not isinstance(token, str) or len(token) != 43:
            raise NotFound()
        digest = hashlib.sha256(token.encode()).hexdigest()
        ballot = Ballot.objects.select_related("poll").select_for_update().filter(
            digest=digest, poll__closed=False, poll__expires__gt=timezone.now()).first()
        if not ballot:
            raise NotFound()
        poll = ballot.poll
        if "vote" in request.data:
            vote = request.data["vote"]
            if vote not in poll.choices:
                raise serializers.ValidationError("Unknown option.")
            if ballot.vote and ballot.vote != vote:
                return Response(status=409)
            if not ballot.vote:
                ballot.vote = vote
                ballot.save(update_fields=["vote"])
        return Response(dict(choices=poll.choices, start=poll.start, end=poll.end, vote=ballot.vote))
