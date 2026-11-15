"""Declarations for `irr.weather/1`, the weather record of `context.py weather` (ADR-0026
sections 3 and 5; M5-01). M5-02 and M5-04 add `irr.context/1`.

A weather record holds reanalysis values from Open-Meteo, so its evidence has origin
`domain:open-meteo.com` and every item citing it counts in one group, `schema:irr.weather/1`,
per target and direction. It declares the detector family `weather` and no `computed` families,
so it is detector-only: only `detector` items may cite it (cap 3, aggregate ln 5). Its item
rule (`weather_rule`) accepts an item only when it contradicts the time or place claim the
record was made for, with that claim's value as it was then: a record consistent with a claim
is not support (any flood photo of any year is consistent with a rainy day). It registers no
predicate: weather never yields a gate tag and never decides a verdict.
"""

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
    WEATHER_FAMILY,
    WEATHER_ORIGIN,
    WEATHER_SCHEMA,
    WeatherResult,
    round_tenth,
)

SCHEMA = WEATHER_SCHEMA
FAMILIES = (WEATHER_FAMILY,)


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
