"""Result models of `context.py` (ADR-0026; `irr.weather/1`, task M5-01; M5-02 adds
`irr.context/1`).

Pydantic and the pydantic-only `irr_common.envelope` only, so `board.py` can load them through
the board's item rule (`irr_common.gates.context`).

A weather record holds model reanalysis values for one grid cell (9 to 25 km wide) at the centre
of the claimed place, for the claimed interval and the 72 hours before it. It is information for
the agent and the report. It is not a station observation, it can miss local showers, hail,
floods that come from upstream and fog, and it never decides a verdict: the board accepts it only
as `detector` evidence that contradicts a time or place claim (cap 3), and it gives no gate tag.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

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
