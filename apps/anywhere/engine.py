"""Bounded planning scenarios. No provider, availability or FX claims."""
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING

from rest_framework import serializers

# Synthetic currency units per USD, deliberately fixed for repeatable comparisons.
FX = {code: Decimal(rate) for code, rate in (
    ("USD", "1"), ("KES", "130"), ("GBP", "0.8"), ("AED", "3.7"), ("EUR", "0.9")
)}
# Trip allowance in USD, one-way hours, connections, in origin order.
ORIGINS = ("Nairobi", "London", "Dubai")
SCENARIOS = {
    "Diani": (68, 12, 20, 16, [(110, 2, 0), (550, 12, 1), (350, 7, 1)]),
    "Nyeri": (48, 10, 16, 14, [(46, 3, 0), (580, 13, 1), (385, 9, 1)]),
    "Barcelona": (110, 14, 30, 20, [(480, 11, 1), (120, 3, 0), (390, 8, 0)]),
}
MODES = ("budget", "total", "maximum", "time", "balance")


class Traveler(serializers.Serializer):
    origin = serializers.ChoiceField(choices=ORIGINS)
    currency = serializers.ChoiceField(choices=list(FX))
    budget = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    start = serializers.DateField()
    end = serializers.DateField()
    hours = serializers.IntegerField(min_value=1, max_value=48)
    stops = serializers.IntegerField(min_value=0, max_value=2)


class Search(serializers.Serializer):
    travelers = Traveler(many=True, min_length=1, max_length=8)
    nights = serializers.IntegerField(min_value=1, max_value=21)
    mode = serializers.ChoiceField(choices=MODES)
    rooms = serializers.ChoiceField(choices=("share", "private"))

    def validate(self, data):
        first = max(t["start"] for t in data["travelers"])
        last = min(t["end"] for t in data["travelers"])
        if first < date.today() or (last - first).days < data["nights"]:
            raise serializers.ValidationError("Choose a future window with enough nights in common.")
        return data


def sample_options():
    for name, (room, local, food, activities, routes) in SCENARIOS.items():
        yield dict(name=name, room=room, local=local, food=food, activities=activities,
                   routes=dict(zip(ORIGINS, routes)), expires=None)


def cents(amount):
    return Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def compare(data, options, now):
    travelers = data["travelers"]
    start = max(t["start"] for t in travelers)
    nights = data["nights"]
    count = len(travelers)
    rooms = count if data["rooms"] == "private" else (count + 1) // 2
    accepted, excluded = [], []
    for option in options:
        reasons, costs, ratios, hours, details = [], [], [], [], []
        if option["expires"] and option["expires"] <= now:
            reasons.append("Expired estimate")
        if option["room"] is None:
            reasons.append("Accommodation unavailable")
        if not reasons:
            stay = cents(Decimal(option["room"] * rooms * nights) / count)
            daily = {key: option[key] * (nights + 1) for key in ("food", "local", "activities")}
            for index, person in enumerate(travelers, 1):
                route = option["routes"].get(person["origin"])
                if not route:
                    reasons.append(f"Traveler {index} has no route")
                    continue
                fare, duration, stops = route
                subtotal = fare + stay + sum(daily.values())
                reserve = cents(subtotal * Decimal("0.10"))
                usd = subtotal + reserve
                currency = person["currency"]
                cost = cents(usd * FX[currency])
                if cost > person["budget"]:
                    reasons.append(f"Traveler {index} exceeds budget by {currency} {cost - person['budget']}")
                if duration > person["hours"] or stops > person["stops"]:
                    reasons.append(f"Traveler {index} exceeds journey limits")
                hours.append(duration)
                costs.append(usd)
                ratios.append(cost / person["budget"])
                details.append(dict(origin=person["origin"], currency=currency, cost=str(cost),
                                    left=str(person["budget"] - cost), hours=duration, stops=stops,
                                    transport=fare, reserve=str(reserve), usd=str(usd)))
        if reasons:
            excluded.append(dict(name=option["name"], reasons=reasons))
            continue
        scores = dict(total=sum(costs), maximum=max(costs), time=sum(hours),
                      balance=max(hours) - min(hours), budget=max(ratios))
        accepted.append((scores[data["mode"]], scores["total"], option["name"],
                         dict(name=option["name"], total=str(scores["total"]), people=details,
                              longest=max(hours), spread=scores["balance"], journey=sum(hours),
                              maximum=str(scores["maximum"]), stay=str(stay), **daily)))
    explanation = ""
    if accepted:
        best = min(accepted)[-1]
        cheapest = min(accepted, key=lambda item: item[1])
        reasons = {
            "budget": "leaves the most room for the traveler closest to their budget limit",
            "total": "has the lowest combined cost",
            "time": f"minimizes total one-way travel at {best['journey']} hours",
            "balance": f"has the smallest journey gap at {best['spread']} hours",
            "maximum": f"keeps the highest individual cost lowest at USD {best['maximum']}",
        }
        explanation = (f"{best['name']} {reasons[data['mode']]} among compatible options."
                       if len(accepted) > 1 else f"Only {best['name']} meets all your limits.")
        difference = Decimal(best["total"]) - cheapest[1]
        if difference:
            explanation += f" The group would spend USD {difference} more than in {cheapest[2]}."
    return dict(start=start, end=start + timedelta(days=nights), excluded=excluded,
                explanation=explanation,
                matches=[item[-1] for item in sorted(accepted)], rates={k: str(v) for k, v in FX.items()},
                source="Fixed demo scenarios v1", live=False)
