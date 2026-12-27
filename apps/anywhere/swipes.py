import secrets
from collections import Counter
from datetime import timedelta
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import SwipeRound
from .views import Protected

DECK = ["Diani Beach, KE", "Nairobi, KE", "Nyeri, KE", "Barcelona, ES", "Mombasa, KE"]


def signer():
    return signing.Signer(salt="gather.swipe.v1")


def summary(game, player):
    ballots = game.ballots
    done = player in ballots
    host = player == str(game.host_id)
    result = dict(cards=game.cards, seats=game.seats, count=len(ballots),
                  done=done, host=host, expires=game.expires)
    if host:
        result["id"] = game.pk
        result["invite"] = signer().sign(str(game.pk))
    if len(ballots) == game.seats:
        if not done:
            raise NotFound()
        # Earlier rounds stored plain lists. A star only breaks ties on likes.
        counts = Counter(city for vote in ballots.values()
                         for city in (vote["likes"] if isinstance(vote, dict) else vote))
        stars = Counter(vote["star"] for vote in ballots.values() if isinstance(vote, dict))
        high = max(counts.values(), default=0)
        result["matches"] = [city for city in game.cards if high >= 2 and counts[city] == high]
        best = max((stars[city] for city in result["matches"]), default=0)
        result["starTie"] = any(stars[city] < best for city in result["matches"])
        result["matches"] = [city for city in result["matches"] if stars[city] == best]
        result["likes"] = high if high >= 2 else 0
    return Response(result)


class Swipes(Protected):
    permission_classes = [AllowAny]

    @transaction.atomic
    def post(self, request):
        data = request.data
        action = data.get("action")
        member = request.user.is_authenticated
        player = str(request.user.pk) if member else request.session.get("swipe_player")
        active = SwipeRound.objects.filter(closed=False, expires__gt=timezone.now())
        if action in ("home", "create"):
            if not member:
                if action == "home":
                    return Response({"member": False})
                raise PermissionDenied()
            if action == "create":
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
            game = active.filter(host=request.user).first()
            if not game and action == "create":
                seats = serializers.IntegerField(min_value=2, max_value=8).run_validation(data.get("seats"))
                game = SwipeRound.objects.create(host=request.user, seats=seats, cards=DECK,
                                                  expires=timezone.now()+timedelta(hours=48))
            return summary(game, player) if game else Response({"member": True})
        if action not in ("read", "vote", "close"):
            raise NotFound()
        if "invite" in data:
            token = data["invite"]
            if not isinstance(token, str) or len(token) > 120:
                raise NotFound()
            try:
                pk = UUID(signer().unsign(token))
            except (ValueError, signing.BadSignature):
                raise NotFound() from None
            game = active.select_for_update().filter(pk=pk).first()
        elif member:
            pk = serializers.UUIDField().run_validation(data.get("id"))
            game = active.select_for_update().filter(pk=pk, host=request.user).first()
        else:
            raise NotFound()
        if not game or game.expires <= timezone.now():
            raise NotFound()
        if action == "close":
            if player != str(game.host_id):
                raise NotFound()
            game.closed = True
            game.ballots = {}
            game.save(update_fields=["closed", "ballots"])
            return Response({"member": True})
        if not player:
            if action != "read":
                raise PermissionDenied()
            player = secrets.token_urlsafe(24)
            request.session["swipe_player"] = player
        if player not in game.ballots and player != str(game.host_id):
            # Reserve a seat for the host even when everyone else plays first.
            if len(game.ballots.keys() - {str(game.host_id)}) >= game.seats - 1:
                raise NotFound()
        if action == "vote":
            picks = data.get("picks")
            if (not isinstance(picks, dict) or set(picks) != set(game.cards)
                    or not all(type(v) is bool for v in picks.values())):
                raise serializers.ValidationError("Decide on every card.")
            likes = [city for city in game.cards if picks[city]]
            star = data.get("star")
            if star is not None and star not in likes:
                raise serializers.ValidationError("A star needs a liked destination.")
            vote = {"likes": likes, "star": star} if star else likes
            if player in game.ballots:
                if game.ballots[player] != vote:
                    return Response(status=409)
            else:
                game.ballots[player] = vote
                game.save(update_fields=["ballots"])
        return summary(game, player)
