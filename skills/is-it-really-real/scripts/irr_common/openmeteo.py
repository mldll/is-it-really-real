"""Open-Meteo Historical Weather API: request building, rounding and answer parsing (ADR-0026
section 5, task M5-01; `docs/DATA-SOURCES.md`).

Only the place rounded to 0.1 degrees and the UTC dates of the window are sent: no key, no
media, never the claim's own coordinates. The free endpoint only (ADR-0026 amendment). Values
are copied from the answer, never interpolated. They are model reanalysis for a grid cell, not
station observations (`irr_common.context_model`).
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from irr_common.board_model import PlaceValue, TimeValue
from irr_common.cli import BadInputError, UnavailableError
from irr_common.context_model import (
    MODEL,
    BeforeSummary,
    IntervalSummary,
    WeatherGrid,
    WeatherHour,
    WeatherRequest,
    WeatherSummary,
    round_tenth,
)
from irr_common.envelope import parse_json_bytes
from irr_common.http import HttpClient, HttpResponse
from irr_common.untrusted import bounded_text, strip_invisible

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY = (
    "temperature_2m",
    "precipitation",
    "rain",
    "snowfall",
    "snow_depth",
    "cloud_cover",
    "weather_code",
    "is_day",
)
# The units the summary assumes; an answer in other units is refused (exit 3), never converted.
UNITS: dict[str, str] = {
    "temperature_2m": "°C",
    "precipitation": "mm",
    "rain": "mm",
    "snowfall": "cm",
    "snow_depth": "m",
    "cloud_cover": "%",
    "weather_code": "wmo code",
    "is_day": "",
}
_INTEGER = frozenset({"weather_code", "is_day"})
BEFORE = timedelta(hours=72)
MAX_WINDOW = timedelta(days=31)
FIRST_DATE = datetime(1940, 1, 1, tzinfo=UTC)  # ERA5 starts in 1940
GRID_STEP_M = 11_000.0  # 0.1 degrees of latitude, the rounding step
REASON_MAX = 200
# One day: an answer for a recent day holds empty values that the archive fills in later.
CACHE_TTL_S = 86400
_HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class Window:
    """The hours asked for: `first` (the first whole hour at or after `start - 72 h`) to `last`
    (the last whole hour at or before `end`), and `interval_first`, the hour that holds
    `start`, where the claimed interval's hours begin."""

    first: datetime
    interval_first: datetime
    last: datetime


def _floor_hour(value: datetime) -> datetime:
    return value.replace(minute=0, second=0, microsecond=0)


def window(time: TimeValue) -> Window:
    """The window of a claimed interval. Raises BadInputError (exit 2) when it is longer than
    31 days (the 72 hours included) or starts before 1940."""
    try:
        begin = time.start - BEFORE
    except OverflowError:
        begin = None
    if begin is None or begin < FIRST_DATE:
        raise BadInputError(
            "the claimed time is before 1940-01-04: the weather archive starts on 1940-01-01"
        )
    if time.end - begin > MAX_WINDOW:
        raise BadInputError(
            "the claimed interval is too long for a weather check: with the 72 hours before it, "
            "the window is at most 31 days",
            hint="a claim that vague cannot be compared with weather; narrow the time claim",
        )
    floor = _floor_hour(begin)
    first = floor if floor == begin else floor + _HOUR
    return Window(first=first, interval_first=_floor_hour(time.start), last=_floor_hour(time.end))


def build_request(time: TimeValue, place: PlaceValue) -> WeatherRequest:
    """The request for a time claim's value and a place claim's circle. Raises BadInputError
    (exit 2) for a place without coordinates or a window `window` refuses."""
    if place.lat is None or place.lon is None:
        raise BadInputError("the place claim has no coordinates; add them with board.py claim add")
    span = window(time)
    return WeatherRequest(
        lat=round_tenth(place.lat),
        lon=round_tenth(place.lon),
        start_date=(time.start - BEFORE).date().isoformat(),
        end_date=span.last.date().isoformat(),
    )


def query(request: WeatherRequest) -> dict[str, str]:
    """The query parameters of `request`: rounded coordinates, dates, the hourly variables,
    UTC, `models=best_match`. Nothing else is ever sent."""
    return {
        "latitude": f"{request.lat:.1f}",
        "longitude": f"{request.lon:.1f}",
        "start_date": request.start_date,
        "end_date": request.end_date,
        "hourly": ",".join(HOURLY),
        "timezone": "UTC",
        "models": MODEL,
    }


def fetch(client: HttpClient, request: WeatherRequest) -> HttpResponse:
    """GET the archive for `request`. Raises UnavailableError (exit 3) when the service cannot
    be reached, keeps answering 429 or 5xx (`HttpClient`), or refuses the request (any status
    but 200; its stated reason is quoted, bounded, as untrusted text)."""
    response = client.get(ARCHIVE_URL, params=query(request), ttl_s=CACHE_TTL_S)
    if response.status != 200:
        raise UnavailableError(
            f"Open-Meteo refused the request (HTTP {response.status}): {_reason(response.content)}",
            hint="its free service limits requests per address and day; try again later",
        )
    return response


def _reason(body: bytes) -> str:
    try:
        data = parse_json_bytes(body, "the Open-Meteo answer")
    except BadInputError:
        return "no reason given"
    reason = data.get("reason") if isinstance(data, dict) else None
    if not isinstance(reason, str):
        return "no reason given"
    text = bounded_text(strip_invisible(reason), REASON_MAX).text
    return f"it says {text!r}"


def _malformed(what: str) -> UnavailableError:
    return UnavailableError(f"unexpected Open-Meteo answer: {what}")


def _number(value: Any, name: str) -> float:
    try:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise _malformed(f"{name} is not a number")
        return float(value)
    except OverflowError:  # an integer literal too large for a float
        raise _malformed(f"{name} is not a number") from None


def parse_answer(
    body: bytes, span: Window
) -> tuple[WeatherGrid, dict[str, str], list[WeatherHour]]:
    """The grid point, units and hourly rows of an archive answer, limited to `span`.

    Raises UnavailableError (exit 3) for anything but the documented shape: missing fields,
    series of different lengths, other units than `UNITS`, hours out of order, or an answer
    that does not hold every hour of `span`. A missing value (null) stays None."""
    try:
        data = parse_json_bytes(body, "the Open-Meteo answer")
    except BadInputError as err:
        raise _malformed(err.message) from None
    if not isinstance(data, dict):
        raise _malformed("not a JSON object")
    hourly, units = data.get("hourly"), data.get("hourly_units")
    if not isinstance(hourly, dict) or not isinstance(units, dict):
        raise _malformed("no hourly values")
    for name, unit in UNITS.items():
        if units.get(name) != unit:
            raise _malformed(f"{name} is not in {unit or 'its plain unit'}")
    stamps = hourly.get("time")
    if not isinstance(stamps, list):
        raise _malformed("no hourly times")
    series: dict[str, list[Any]] = {}
    for name in HOURLY:
        values = hourly.get(name)
        if not isinstance(values, list) or len(values) != len(stamps):
            raise _malformed(f"{name} does not have one value per hour")
        series[name] = values
    hours: list[WeatherHour] = []
    expected = span.first
    for index, stamp in enumerate(stamps):
        try:
            when = datetime.strptime(stamp, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
        except (TypeError, ValueError):
            raise _malformed("an hourly time is not YYYY-MM-DDTHH:MM") from None
        if when < span.first or when > span.last:
            continue
        if when != expected:
            raise _malformed("the hourly times are not consecutive hours")
        expected = when + _HOUR
        row: dict[str, Any] = {"time": when.strftime("%Y-%m-%dT%H:00Z")}
        for name in HOURLY:
            value = series[name][index]
            if value is None:
                row[name] = None
            elif name in _INTEGER:
                if type(value) is not int:
                    raise _malformed(f"{name} is not a whole number")
                row[name] = value
            else:
                row[name] = _number(value, name)
        try:
            hours.append(WeatherHour(**row))
        except ValidationError:
            raise _malformed("an hourly row is out of range") from None
    if expected != span.last + _HOUR:
        raise _malformed("it does not hold every hour of the window")
    elevation = data.get("elevation")
    try:
        grid = WeatherGrid(
            lat=_number(data.get("latitude"), "latitude"),
            lon=_number(data.get("longitude"), "longitude"),
            elevation_m=None if elevation is None else _number(elevation, "elevation"),
        )
    except ValidationError:
        raise _malformed("the grid point is not a place on Earth") from None
    return grid, dict(UNITS), hours


def _present(rows: list[WeatherHour], name: str) -> list[float]:
    return [float(v) for row in rows if (v := getattr(row, name)) is not None]


def _total(rows: list[WeatherHour], name: str) -> float | None:
    values = _present(rows, name)
    return round(math.fsum(values), 2) if values else None


def summarise(hours: list[WeatherHour], span: Window) -> WeatherSummary:
    """Sums, extremes and codes of the rows: the claimed interval's hours (from
    `span.interval_first`) and the hours before it. Plain arithmetic over the answer's values;
    it says what the model gave for the grid cell, not what happened at the place."""
    first = span.interval_first.strftime("%Y-%m-%dT%H:00Z")
    before = [row for row in hours if row.time < first]
    inside = [row for row in hours if row.time >= first]
    cloud = _present(inside, "cloud_cover")
    temperature = _present(inside, "temperature_2m")
    depth = _present(inside, "snow_depth")
    mean = None if not cloud else math.floor(math.fsum(cloud) / len(cloud) + 0.5)
    return WeatherSummary(
        in_interval=IntervalSummary(
            hours=len(inside),
            precipitation_mm=_total(inside, "precipitation"),
            snowfall_cm=_total(inside, "snowfall"),
            snow_depth_max_m=max(depth) if depth else None,
            cloud_cover_mean_pct=mean,
            temperature_min_c=min(temperature) if temperature else None,
            temperature_max_c=max(temperature) if temperature else None,
            weather_codes=sorted(
                {row.weather_code for row in inside if row.weather_code is not None}
            ),
        ),
        before_72h=BeforeSummary(
            hours=len(before),
            precipitation_mm=_total(before, "precipitation"),
            snowfall_cm=_total(before, "snowfall"),
        ),
    )


def missing_values(hours: list[WeatherHour]) -> int:
    """How many hourly values the answer left empty (a day too recent for the archive)."""
    return sum(1 for row in hours for name in HOURLY if getattr(row, name) is None)


def radius_note(place: PlaceValue) -> str | None:
    """A note when the claimed circle is wider than the 0.1 degree rounding step (about 11 km):
    the values are then for its centre only."""
    if place.radius_m is None or 2 * place.radius_m <= GRID_STEP_M:
        return None
    km = place.radius_m / 1000
    return (
        f"the claimed circle (radius {km:g} km) is wider than one grid cell; values are for "
        "its centre"
    )
