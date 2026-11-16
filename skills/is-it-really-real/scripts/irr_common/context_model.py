"""Result models of `context.py` (ADR-0026): `irr.weather/1` (task M5-01) and `irr.context/1`,
the sun check (task M5-02), with its two decisive rules.

Pydantic and the pydantic-only `irr_common.envelope` only, so `board.py` can load them through
the board's item rules (`irr_common.gates.context`).

A weather record holds model reanalysis values for one grid cell (9 to 25 km wide) at the centre
of the claimed place, for the claimed interval and the 72 hours before it. It is information for
the agent and the report. It is not a station observation, it can miss local showers, hail,
floods that come from upstream and fog, and it never decides a verdict: the board accepts it only
as `detector` evidence that contradicts a time or place claim (cap 3), and it gives no gate tag.

A sun record holds the extremes of the sun's geometric elevation over the claimed interval and
place circle, what the agent said a crop of the subject shows (closed vocabulary), and, for
each decisive observation, whether the sun rules it out (`evaluate_rules`). The numbers are
computed; the observation is the agent's and no script verifies it, nor that the crop comes
from the subject. A mismatch therefore means "the sun was never where this observation needs
it, if the picture shows what the agent says", and the absence of a mismatch means nothing: the
sun being up is consistent with any daytime photo of any day.
"""

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Final, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from irr_common.envelope import RunRelativePath, Sha256Hex

WEATHER_SCHEMA = "irr.weather/1"
WEATHER_ORIGIN = "domain:open-meteo.com"
WEATHER_FAMILY = "weather"
ATTRIBUTION: Final = "Weather data by Open-Meteo.com (CC BY 4.0), https://open-meteo.com/"
MODEL: Final = "best_match"
MAX_HOURS = 31 * 24 + 1  # the window is at most 31 days, both end hours included

ClaimRef = Annotated[str, Field(pattern=r"^C[1-9][0-9]*$")]
IsoDate = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
HourStamp = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:00Z$")]
Instant = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]{5,15}Z$")]
Number = Annotated[float, Field(allow_inf_nan=False)]


def round_tenth(value: float) -> float:
    """`value` rounded to 0.1, half away from zero, on its shortest decimal spelling (so 0.25
    gives 0.3 and -0.25 gives -0.3); never `-0.0`. The only form in which a claimed coordinate
    leaves the machine (ADR-0026 section 5)."""
    rounded = float(Decimal(repr(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return rounded + 0.0  # -0.0 + 0.0 is 0.0


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WeatherClaims(_Model):
    """The two claims the check was made for: the only claims an item citing it may target."""

    time: ClaimRef
    place: ClaimRef


class WeatherInterval(_Model):
    """The time claim's value when the check ran (UTC, as the board writes it)."""

    start: Instant
    end: Instant


class WeatherRequest(_Model):
    """What was sent: the place rounded to 0.1 degrees and the UTC dates of the window (the
    claimed interval and the 72 hours before it). The claim's own coordinates are never sent."""

    lat: Annotated[float, Field(ge=-90.0, le=90.0)]
    lon: Annotated[float, Field(ge=-180.0, le=180.0)]
    start_date: IsoDate
    end_date: IsoDate


class WeatherGrid(_Model):
    """The grid point the service answered for (its cell centre and model elevation)."""

    lat: Annotated[float, Field(ge=-90.0, le=90.0)]
    lon: Annotated[float, Field(ge=-180.0, le=180.0)]
    elevation_m: Number | None


class WeatherHour(_Model):
    """One hourly row as the service gave it; None where it gave no value (a recent day).

    `precipitation`, `rain` and `snowfall` are sums of the hour before `time`; `snow_depth` is
    in metres, `cloud_cover` in percent, `weather_code` a WMO code, `is_day` 1 or 0."""

    time: HourStamp
    temperature_2m: Number | None
    precipitation: Number | None
    rain: Number | None
    snowfall: Number | None
    snow_depth: Number | None
    cloud_cover: Number | None
    weather_code: int | None
    is_day: int | None


class IntervalSummary(_Model):
    """Sums, extremes and codes over the hours of the claimed interval (from the hour that
    holds `start` to the last hour at or before `end`). None where every value is missing."""

    hours: Annotated[int, Field(ge=0)]
    precipitation_mm: Number | None
    snowfall_cm: Number | None
    snow_depth_max_m: Number | None
    cloud_cover_mean_pct: int | None
    temperature_min_c: Number | None
    temperature_max_c: Number | None
    weather_codes: list[int]


class BeforeSummary(_Model):
    """Sums over the hours before the interval (up to 72), for antecedent rain or snow."""

    hours: Annotated[int, Field(ge=0)]
    precipitation_mm: Number | None
    snowfall_cm: Number | None


class WeatherSummary(_Model):
    in_interval: IntervalSummary
    before_72h: BeforeSummary


class WeatherResult(_Model):
    """`irr.weather/1`: reanalysis values for the claimed time and place (see the module
    docstring for what they do not show)."""

    claims: WeatherClaims
    interval: WeatherInterval
    request: WeatherRequest
    grid: WeatherGrid
    model: Literal["best_match"]
    units: dict[str, str]
    hours: Annotated[list[WeatherHour], Field(max_length=MAX_HOURS)]
    summary: WeatherSummary
    radius_note: str | None
    attribution: Literal["Weather data by Open-Meteo.com (CC BY 4.0), https://open-meteo.com/"]


# --- irr.context/1: the sun check (M5-02) ------------------------------------------------------

CONTEXT_SCHEMA = "irr.context/1"
CONTEXT_ORIGIN = "subject"  # the observation is of the subject's pixels (ADR-0026)
SUN_FAMILY = "sun"
SUN_STEP_S: Final = 60
SUN_MAX_INTERVAL_S: Final = 7 * 24 * 3600
# ADR-0026 section 2. Margins: refraction (about 0.6 degrees at the horizon), the sun's radius
# (0.27) and terrain for sunlight; the sky cannot stay dark that long after sunrise for night.
DIRECT_SUNLIGHT_MAX_DEG: Final = -2.0
NIGHT_SKY_MIN_DEG: Final = 10.0

DecisiveObservation = Literal["direct-sunlight", "night-sky"]
Observation = Literal[
    "direct-sunlight",
    "night-sky",
    "clear-sky",
    "overcast",
    "rain-falling",
    "wet-ground",
    "snow-falling",
    "snow-lying",
    "flooding",
]
DECISIVE_OBSERVATIONS: Final[tuple[str, ...]] = get_args(DecisiveObservation)
OBSERVATIONS: Final[tuple[str, ...]] = get_args(Observation)

Degrees = Annotated[float, Field(ge=-90.0, le=90.0, allow_inf_nan=False)]
Azimuth = Annotated[float, Field(ge=0.0, le=360.0, allow_inf_nan=False)]


def round_degrees(value: float) -> float:
    """`value` rounded to 0.001 degrees, never `-0.0`: the form a sun record stores."""
    return round(value, 3) + 0.0


def round_extremes(low: float, high: float) -> tuple[float, float]:
    """The elevation extremes as a sun record stores them and its rules compare: the lowest
    rounded down and the highest rounded up to 0.001 degrees, so rounding can only widen the
    range and never turns a value inside a margin into a mismatch."""
    return math.floor(low * 1000.0) / 1000.0 + 0.0, math.ceil(high * 1000.0) / 1000.0 + 0.0


class SunTime(_Model):
    """A time claim's value as the board stored it (UTC)."""

    start: Instant
    end: Instant


class SunPlace(_Model):
    """A place claim's circle as the board stored it (its name, if any, is not used)."""

    lat: Annotated[float, Field(ge=-90.0, le=90.0)]
    lon: Annotated[float, Field(ge=-180.0, le=180.0)]
    radius_m: Annotated[float, Field(gt=0.0, allow_inf_nan=False)]


class SunClaimValues(_Model):
    """The two claims' values when the check ran: what a recomputation starts from."""

    time: SunTime
    place: SunPlace


class SunInterval(_Model):
    """The sampled interval: `start`, every `step_s` seconds after it, and `end`."""

    start: Instant
    end: Instant
    step_s: Literal[60]


class SunCrop(_Model):
    """The picture the agent says shows the observations: a run file the agent made. Nothing
    verifies that it was cut from the subject."""

    path: RunRelativePath
    sha256: Sha256Hex


class SunElevation(_Model):
    """The lowest and highest geometric elevation of the sun's centre over every sampled
    instant and every point of the place circle, with the first instant each was reached."""

    min_deg: Degrees
    min_at: Instant
    max_deg: Degrees
    max_at: Instant


class SunPosition(_Model):
    """The sun at the circle's centre at one instant (for the report; no rule reads it)."""

    at: Instant
    elevation_deg: Degrees
    azimuth_deg: Azimuth


class SunDay(_Model):
    """Sunrise and sunset at the centre within one UTC date (the centre of the sun passing
    -0.833 degrees); None on a day without one. For the report; no rule reads it."""

    date: IsoDate
    sunrise: Instant | None
    sunset: Instant | None


class SunRule(_Model):
    """One decisive rule and its outcome. `mismatch` true says the sun rules the observation
    out for every instant and point of the claim; false says nothing about the claim."""

    rule: DecisiveObservation
    observation: DecisiveObservation
    threshold_deg: Number
    extreme_deg: Degrees
    mismatch: StrictBool


def evaluate_rules(observations: list[str], min_deg: float, max_deg: float) -> list[SunRule]:
    """The decisive rules of ADR-0026 section 2 for the given observations, in vocabulary
    order: `direct-sunlight` mismatches when the highest elevation is at or below -2 degrees,
    `night-sky` when the lowest is at or above +10 degrees (both margins inclusive). Every
    other observation yields no rule: it is recorded and never decides."""
    rules: list[SunRule] = []
    if "direct-sunlight" in observations:
        rules.append(
            SunRule(
                rule="direct-sunlight",
                observation="direct-sunlight",
                threshold_deg=DIRECT_SUNLIGHT_MAX_DEG,
                extreme_deg=max_deg,
                mismatch=max_deg <= DIRECT_SUNLIGHT_MAX_DEG,
            )
        )
    if "night-sky" in observations:
        rules.append(
            SunRule(
                rule="night-sky",
                observation="night-sky",
                threshold_deg=NIGHT_SKY_MIN_DEG,
                extreme_deg=min_deg,
                mismatch=min_deg >= NIGHT_SKY_MIN_DEG,
            )
        )
    return rules


class SunResult(_Model):
    """`irr.context/1`, the sun check (see the module docstring for what it does not show).

    A record validates only when it is consistent with itself: the interval and place are the
    claim values, the observations are sorted and distinct, and the rules are the ones
    `evaluate_rules` gives for the stored observations and extremes. It is not checked here
    that the extremes are the sun's (M5-04's predicate recomputes them from `claim_values`)."""

    check: Literal["sun"]
    claims: WeatherClaims
    claim_values: SunClaimValues
    interval: SunInterval
    place: SunPlace
    observations: Annotated[list[Observation], Field(min_length=1, max_length=len(OBSERVATIONS))]
    shadow_azimuth_deg: Azimuth | None
    crop: SunCrop
    elevation: SunElevation
    centre: Annotated[list[SunPosition], Field(min_length=1, max_length=3)]
    sunrise_sunset: Annotated[list[SunDay], Field(min_length=1, max_length=9)]
    rules: Annotated[list[SunRule], Field(max_length=len(DECISIVE_OBSERVATIONS))]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.observations != sorted(set(self.observations)):
            raise ValueError("observations must be sorted and distinct")
        if (self.interval.start, self.interval.end) != (
            self.claim_values.time.start,
            self.claim_values.time.end,
        ):
            raise ValueError("interval must be the time claim's value")
        if self.place != self.claim_values.place:
            raise ValueError("place must be the place claim's value")
        if self.elevation.min_deg > self.elevation.max_deg:
            raise ValueError("the lowest elevation is above the highest")
        expected = evaluate_rules(
            list(self.observations), self.elevation.min_deg, self.elevation.max_deg
        )
        if self.rules != expected:
            raise ValueError("rules must be the decisive rules of the observations and extremes")
        return self
