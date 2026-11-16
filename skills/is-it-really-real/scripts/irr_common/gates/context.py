"""Declarations for the records of `context.py` (ADR-0026 sections 1 to 5): `irr.weather/1`
(M5-01) and `irr.context/1`, the sun check (M5-02; M5-04 adds its predicate).

A weather record holds reanalysis values from Open-Meteo, so its evidence has origin
`domain:open-meteo.com` and every item citing it counts in one group, `schema:irr.weather/1`,
per target and direction. It declares the detector family `weather` and no `computed` families,
so it is detector-only: only `detector` items may cite it (cap 3, aggregate ln 5). Its item
rule (`weather_rule`) accepts an item only when it contradicts the time or place claim the
record was made for, with that claim's value as it was then: a record consistent with a claim
is not support (any flood photo of any year is consistent with a rainy day). It registers no
predicate: weather never yields a gate tag and never decides a verdict.

A sun record states what the agent said a crop of the subject shows, so its evidence has origin
`subject`, in its own group. It declares the `computed` family `sun` and no detector families,
and `read` items never quote it (`board_gates.READ_REFUSED_SCHEMAS`). Its item rule (`sun_rule`)
accepts only a `computed` item of family `sun` that contradicts the time or place claim the
record was made for (the claim's value still being the recorded one), pointing at a decisive
rule of the record whose stored `mismatch` is true. Until M5-04 registers the predicate that
recomputes the sun's position, no tag is given, and the refusal of a rule without a mismatch
rests on the stored value (a traced record that validates, `SunResult`).
"""

import re

from pydantic import ValidationError

from irr_common.board_gates import (
    GateContext,
    GateTag,
    ItemView,
    register_detector_families,
    register_families,
    register_item_rule,
    register_origin,
    thaw,
)
from irr_common.board_model import PlaceValue, TimeValue
from irr_common.context_model import (
    CONTEXT_ORIGIN,
    CONTEXT_SCHEMA,
    SUN_FAMILY,
    WEATHER_FAMILY,
    WEATHER_ORIGIN,
    WEATHER_SCHEMA,
    SunResult,
    WeatherResult,
    round_tenth,
)

SCHEMA = WEATHER_SCHEMA
FAMILIES = (WEATHER_FAMILY,)
SUN_SCHEMA = CONTEXT_SCHEMA
SUN_FAMILIES = (SUN_FAMILY,)
_RULE_POINTER = re.compile(r"/result/rules/(0|[1-9][0-9]*)")


def weather_rule(item: ItemView, context: GateContext, tags: frozenset[GateTag]) -> str | None:
    """None when `item` contradicts the time or place claim its weather record was made for
    (the claim's value still being the one the record states), else why it is refused.

    Accepting says the item is filed as ADR-0026 section 3 allows. It does not say the weather
    contradicts the claim: that is the agent's reading, capped as detector evidence.
    """
    try:
        record = WeatherResult.model_validate(thaw(context.document["result"]))
    except (ValidationError, KeyError, TypeError, RecursionError):
        return "it is not a valid irr.weather/1 record"
    if item.direction != "contradicts":
        return (
            "a weather record can only contradict a time or place claim; weather consistent "
            "with a claim is not support"
        )
    value = context.claim_value
    if item.target == record.claims.time and isinstance(value, TimeValue):
        stated = value.model_dump(mode="json")
        if stated == record.interval.model_dump(mode="json"):
            return None
        return f"the record was made for another value of time claim {item.target}"
    if item.target == record.claims.place and isinstance(value, PlaceValue):
        if (
            value.lat is not None
            and value.lon is not None
            and (round_tenth(value.lat), round_tenth(value.lon))
            == (record.request.lat, record.request.lon)
        ):
            return None
        return f"the record was made for another value of place claim {item.target}"
    return (
        f"the record was made for time claim {record.claims.time} and place claim "
        f"{record.claims.place}; it says nothing about {item.target}"
    )


register_origin(SCHEMA, WEATHER_ORIGIN)
register_families(SCHEMA, ())
register_detector_families(SCHEMA, FAMILIES)
register_item_rule(SCHEMA, weather_rule)


def sun_rule(item: ItemView, context: GateContext, tags: frozenset[GateTag]) -> str | None:
    """None when `item` is a `computed` item of family `sun` that contradicts the time or
    place claim its sun record was made for (the claim's value still being the recorded one)
    and points at a decisive rule whose stored `mismatch` is true; else why it is refused.

    Accepting says the item is filed as ADR-0026 sections 2 to 4 allow. It does not say the
    picture shows what the agent told the check, nor which of the time and the place is wrong.
    """
    try:
        record = SunResult.model_validate(thaw(context.document["result"]))
    except (ValidationError, KeyError, TypeError, RecursionError):
        return "it is not a valid irr.context/1 record"
    if item.kind != "computed" or item.family != SUN_FAMILY:
        return "a sun record can only be cited by a computed item of family sun"
    if item.direction != "contradicts":
        return (
            "a sun record can only contradict a time or place claim; the sun being where a "
            "claim needs it is not support"
        )
    value = context.claim_value
    if item.target == record.claims.time and isinstance(value, TimeValue):
        if value.model_dump(mode="json") != record.claim_values.time.model_dump(mode="json"):
            return f"the record was made for another value of time claim {item.target}"
    elif item.target == record.claims.place and isinstance(value, PlaceValue):
        circle = {"lat": value.lat, "lon": value.lon, "radius_m": value.radius_m}
        if circle != record.claim_values.place.model_dump(mode="json"):
            return f"the record was made for another value of place claim {item.target}"
    else:
        return (
            f"the record was made for time claim {record.claims.time} and place claim "
            f"{record.claims.place}; it says nothing about {item.target}"
        )
    found = _RULE_POINTER.fullmatch(item.pointer or "")
    if found is None or int(found.group(1)) >= len(record.rules):
        return (
            "the item must point at a decisive rule of the record (--pointer "
            "/result/rules/<i>); observations without a rule never decide"
        )
    rule = record.rules[int(found.group(1))]
    if not rule.mismatch:
        return (
            f"the record found no mismatch for {rule.rule}: the sun does not rule the "
            "observation out, and that is not evidence"
        )
    return None


register_origin(SUN_SCHEMA, CONTEXT_ORIGIN)
register_families(SUN_SCHEMA, SUN_FAMILIES)
register_item_rule(SUN_SCHEMA, sun_rule)
