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
and `read` items never quote it (`board_gates.READ_REFUSED_SCHEMAS`).

Predicate (`sun_tags`, M5-04, ADR-0026 sections 2 and 4): `CONTEXT_CONTRA` at
`/result/rules/<k>` when the record validates, the target is the record's time or place claim
with the recorded value (`claim_values`), and the rule's observation is ruled out by the sun's
position recomputed with `irr_common.sun` from `claim_values` (the stored `elevation`,
`extreme_deg` and `mismatch` are never read): `direct-sunlight` when the highest elevation is at
or below -2 degrees, `night-sky` when the lowest is at or above +10 degrees. A record that does
not validate at such a pointer is a predicate error; every other pointer gives no tag.

Its item rule (`sun_rule`) accepts only a `computed` item of family `sun` that contradicts the
time or place claim the record was made for (the claim's value still being the recorded one),
pointing at a rule of the record for which the item's computed tags hold `CONTEXT_CONTRA`.
"""

import functools
import re
from collections.abc import Callable
from datetime import datetime

from pydantic import ValidationError

from irr_common import sun as solar
from irr_common.board_gates import (
    GateContext,
    GateTag,
    ItemView,
    register_detector_families,
    register_families,
    register_gate,
    register_gate_note,
    register_item_rule,
    register_origin,
    thaw,
)
from irr_common.board_model import PlaceValue, TimeValue
from irr_common.context_model import (
    CONTEXT_ORIGIN,
    CONTEXT_SCHEMA,
    SUN_FAMILY,
    SUN_MAX_INTERVAL_S,
    WEATHER_FAMILY,
    WEATHER_ORIGIN,
    WEATHER_SCHEMA,
    SunResult,
    WeatherResult,
    evaluate_rules,
    round_extremes,
    round_tenth,
)
from irr_common.untrusted import strip_invisible

SCHEMA = WEATHER_SCHEMA
FAMILIES = (WEATHER_FAMILY,)
SUN_SCHEMA = CONTEXT_SCHEMA
SUN_FAMILIES = (SUN_FAMILY,)
_RULE_POINTER = re.compile(r"/result/rules/(0|[1-9][0-9]*)")


def _weather_time_matches(record: WeatherResult, value: object) -> bool:
    return isinstance(value, TimeValue) and value.model_dump(mode="json") == (
        record.interval.model_dump(mode="json")
    )


def _weather_place_matches(record: WeatherResult, value: object) -> bool:
    return (
        isinstance(value, PlaceValue)
        and value.lat is not None
        and value.lon is not None
        and (round_tenth(value.lat), round_tenth(value.lon))
        == (record.request.lat, record.request.lon)
    )


def _other_claim(item: ItemView, claim_id: str, matches: Callable[[object], bool]) -> str | None:
    """ADR-0028 Q11 (B-202): the record's other claim must be on the board with the value the
    record was made for (a record copied from another run names another day or place), else
    why the item is refused."""
    if claim_id not in item.claims:
        return (
            f"the record was made for another value of {claim_id}: it is not a claim of the board"
        )
    if not matches(item.claims[claim_id]):
        return f"the record was made for another value of {claim_id}"
    return None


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
        if not _weather_time_matches(record, value):
            return f"the record was made for another value of time claim {item.target}"
        return _other_claim(item, record.claims.place, lambda v: _weather_place_matches(record, v))
    if item.target == record.claims.place and isinstance(value, PlaceValue):
        if not _weather_place_matches(record, value):
            return f"the record was made for another value of place claim {item.target}"
        return _other_claim(item, record.claims.time, lambda v: _weather_time_matches(record, v))
    return (
        f"the record was made for time claim {record.claims.time} and place claim "
        f"{record.claims.place}; it says nothing about {item.target}"
    )


register_origin(SCHEMA, WEATHER_ORIGIN)
register_families(SCHEMA, ())
register_detector_families(SCHEMA, FAMILIES)
register_item_rule(SCHEMA, weather_rule)


CROP_SHOWN_CHARS = 120  # the crop path as a verdict note shows it


def _sun_time_matches(record: SunResult, value: object) -> bool:
    return isinstance(value, TimeValue) and value.model_dump(mode="json") == (
        record.claim_values.time.model_dump(mode="json")
    )


def _sun_place_matches(record: SunResult, value: object) -> bool:
    if not isinstance(value, PlaceValue):
        return False
    circle = {"lat": value.lat, "lon": value.lon, "radius_m": value.radius_m}
    return circle == record.claim_values.place.model_dump(mode="json")


def _target_matches(record: SunResult, target: str, value: object) -> bool:
    """Whether `target` is the record's time claim with the recorded interval, or its place
    claim with the recorded circle (`claim_values`)."""
    if target == record.claims.time:
        return _sun_time_matches(record, value)
    if target == record.claims.place:
        return _sun_place_matches(record, value)
    return False


@functools.lru_cache(maxsize=64)
def _extremes(
    start: datetime, end: datetime, lat: float, lon: float, radius_m: float
) -> tuple[float, float]:
    found = solar.elevation_range(start, end, lat, lon, radius_m)
    return round_extremes(found.low.value_deg, found.high.value_deg)


def recomputed_extremes(record: SunResult) -> tuple[float, float] | None:
    """The lowest and highest elevation over the record's `claim_values`, recomputed with
    `irr_common.sun` and rounded outwards as `context.py sun` stores them; None for an interval
    longer than 7 days (`context.py` never writes one, and it is never decisive). Raises
    ValueError for instants that do not parse or an interval that ends before it starts."""
    time = TimeValue.model_validate(record.claim_values.time.model_dump(mode="json"))
    if (time.end - time.start).total_seconds() > SUN_MAX_INTERVAL_S:
        return None
    place = record.claim_values.place
    return _extremes(time.start, time.end, place.lat, place.lon, place.radius_m)


def _rule_index(pointer: str | None) -> int | None:
    found = _RULE_POINTER.fullmatch(pointer or "")
    return int(found.group(1)) if found else None


def sun_tags(ctx: GateContext) -> frozenset[GateTag]:
    """`CONTEXT_CONTRA` at `/result/rules/<k>` (see the module docstring), else no tag.

    Raises (a predicate error) when the record does not validate at such a pointer. A tag says
    the sun, recomputed for the recorded claim values, rules out what the agent said the crop
    shows. It does not say the crop shows it, that the crop comes from the subject, or which of
    the time and the place is wrong.
    """
    index = _rule_index(ctx.pointer)
    if index is None:
        return frozenset()
    record = SunResult.model_validate(thaw(ctx.document["result"]))
    if index >= len(record.rules) or not _target_matches(record, ctx.target, ctx.claim_value):
        return frozenset()
    extremes = recomputed_extremes(record)
    if extremes is None:
        return frozenset()
    low, high = extremes
    (recomputed,) = evaluate_rules([record.rules[index].observation], low, high)
    return frozenset({GateTag.CONTEXT_CONTRA}) if recomputed.mismatch else frozenset()


def sun_note(ctx: GateContext) -> str:
    """The verdict note of a `CONTEXT_CONTRA` item: the recomputed extremes, the crop (path cut
    to 120 characters, cleaned) and the observation. Called only for an item carrying the
    tag, so the record validates and its extremes were recomputed."""
    record = SunResult.model_validate(thaw(ctx.document["result"]))
    index = _rule_index(ctx.pointer)
    extremes = recomputed_extremes(record)
    if index is None or extremes is None:  # pragma: no cover - the tag needs both
        raise ValueError("no CONTEXT_CONTRA at this pointer")
    low, high = extremes
    crop = strip_invisible(record.crop.path)[:CROP_SHOWN_CHARS]
    return (
        f"the sun was between {low:.1f} and {high:.1f} degrees over the claimed time and place; "
        f"the crop {crop} shows {record.rules[index].observation}"
    )


def sun_rule(item: ItemView, context: GateContext, tags: frozenset[GateTag]) -> str | None:
    """None when `item` is a `computed` item of family `sun` that contradicts the time or
    place claim its sun record was made for (the claim's value still being the recorded one)
    and points at a rule of the record for which its computed tags hold `CONTEXT_CONTRA`
    (`sun_tags`); else why it is refused.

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
        if not _sun_time_matches(record, value):
            return f"the record was made for another value of time claim {item.target}"
        other = _other_claim(item, record.claims.place, lambda v: _sun_place_matches(record, v))
        if other is not None:
            return other
    elif item.target == record.claims.place and isinstance(value, PlaceValue):
        if not _sun_place_matches(record, value):
            return f"the record was made for another value of place claim {item.target}"
        other = _other_claim(item, record.claims.time, lambda v: _sun_time_matches(record, v))
        if other is not None:
            return other
    else:
        return (
            f"the record was made for time claim {record.claims.time} and place claim "
            f"{record.claims.place}; it says nothing about {item.target}"
        )
    index = _rule_index(item.pointer)
    if index is None or index >= len(record.rules):
        return (
            "the item must point at a decisive rule of the record (--pointer "
            "/result/rules/<i>); observations without a rule never decide"
        )
    if GateTag.CONTEXT_CONTRA not in tags:
        return (
            f"the sun check shows no mismatch at {item.pointer} for {item.target}: the sun, "
            f"recomputed for the claimed time and place, does not rule out "
            f"{record.rules[index].rule}, and that is not evidence"
        )
    return None


register_origin(SUN_SCHEMA, CONTEXT_ORIGIN)
register_families(SUN_SCHEMA, SUN_FAMILIES)
register_gate(SUN_SCHEMA, sun_tags)
register_item_rule(SUN_SCHEMA, sun_rule)
register_gate_note(SUN_SCHEMA, GateTag.CONTEXT_CONTRA, sun_note)
