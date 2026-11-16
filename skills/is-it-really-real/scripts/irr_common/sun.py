"""The sun's position from NOAA's solar position equations (task M5-02; ADR-0026 section 2).

Source of the equations: NOAA Global Monitoring Laboratory, "Solar Calculation Details",
<https://gml.noaa.gov/grad/solcalc/calcdetails.html> (the low-accuracy formulas of Jean Meeus,
"Astronomical Algorithms": geometric mean longitude and anomaly, equation of centre, apparent
longitude, obliquity, declination, equation of time). The project's own implementation, standard
library only, so `board.py` can load it; `tests/test_irr_common_sun.py` checks it against the
`astral` library (a dev dependency, never imported here).

Everything is geometric: the elevation of the sun's centre above the mathematical horizon of a
sphere, without refraction (about 0.6 degrees at the horizon), the sun's radius (0.27 degrees),
terrain or the observer's height. The rules that read these values carry margins for that
(`irr_common.context_model`). Accuracy: within 0.05 degrees of `astral` in elevation for the
years 1950 to 2050, and within 0.1 degrees in azimuth away from the zenith; NOAA states about
one minute for sunrise and sunset between latitudes -72 and 72 and up to ten minutes beyond.

A position says where the sun was. It does not say what a picture shows, whether the sky was
clear, or whether a place was in the shade.
"""

import math
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple

EARTH_RADIUS_M = 6371008.8  # mean radius (IUGG), for the angular radius of a place circle
STEP_S = 60  # the sun moves at most 0.25 degrees a minute
SUNRISE_ELEVATION_DEG = -0.833  # the usual sunrise: refraction 0.566 + the sun's radius 0.267
_J2000 = datetime(2000, 1, 1, 12, tzinfo=UTC)
_MINUTE = timedelta(seconds=STEP_S)


class Subsolar(NamedTuple):
    """The point of the earth the sun is overhead of: `lat` is the declination, `lon` runs
    -180 to 180 (degrees)."""

    lat: float
    lon: float


class Position(NamedTuple):
    """Geometric elevation above the horizon and azimuth clockwise from north (degrees). The
    azimuth has no meaning with the sun at the zenith or the nadir."""

    elevation_deg: float
    azimuth_deg: float


class Extreme(NamedTuple):
    value_deg: float
    at: datetime


class ElevationRange(NamedTuple):
    """The lowest and highest geometric elevation over an interval and a place circle, each
    with the first sampled instant it was reached at."""

    low: Extreme
    high: Extreme


def _utc(instant: datetime) -> datetime:
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("the instant needs a timezone")
    return instant.astimezone(UTC)


def subsolar_point(instant: datetime) -> Subsolar:
    """Where the sun is overhead at `instant` (timezone-aware; ValueError otherwise)."""
    utc = _utc(instant)
    t = (utc - _J2000) / timedelta(days=36525)  # Julian centuries since J2000.0
    mean_long = math.radians((280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0)
    anomaly = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    eccentricity = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    centre = (
        math.sin(anomaly) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2 * anomaly) * (0.019993 - 0.000101 * t)
        + math.sin(3 * anomaly) * 0.000289
    )
    omega = math.radians(125.04 - 1934.136 * t)
    apparent_long = math.radians(
        math.degrees(mean_long) + centre - 0.00569 - 0.00478 * math.sin(omega)
    )
    seconds = 21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))
    obliquity = math.radians(23.0 + (26.0 + seconds / 60.0) / 60.0 + 0.00256 * math.cos(omega))
    declination = math.degrees(math.asin(math.sin(obliquity) * math.sin(apparent_long)))
    y = math.tan(obliquity / 2.0) ** 2
    equation_of_time = 4.0 * math.degrees(  # minutes
        y * math.sin(2 * mean_long)
        - 2 * eccentricity * math.sin(anomaly)
        + 4 * eccentricity * y * math.sin(anomaly) * math.cos(2 * mean_long)
        - 0.5 * y * y * math.sin(4 * mean_long)
        - 1.25 * eccentricity * eccentricity * math.sin(2 * anomaly)
    )
    minutes = (utc - utc.replace(hour=0, minute=0, second=0, microsecond=0)) / timedelta(minutes=1)
    lon = (180.0 - (minutes + equation_of_time) / 4.0 + 180.0) % 360.0 - 180.0
    return Subsolar(declination, lon)


def angular_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """The great-circle angle between two points of a sphere, 0 to 180 degrees (haversine form,
    exact for near and for opposite points alike)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return math.degrees(2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a))))


def position_from(sun: Subsolar, lat: float, lon: float) -> Position:
    """The sun's position seen from (`lat`, `lon`) when it is overhead of `sun`: the elevation
    is 90 degrees minus the angular distance to that point, the azimuth the bearing to it."""
    p, s = math.radians(lat), math.radians(sun.lat)
    dlon = math.radians(sun.lon - lon)
    bearing = math.atan2(
        math.sin(dlon) * math.cos(s),
        math.cos(p) * math.sin(s) - math.sin(p) * math.cos(s) * math.cos(dlon),
    )
    elevation = 90.0 - angular_distance(lat, lon, sun.lat, sun.lon)
    return Position(elevation, math.degrees(bearing) % 360.0)


def position(instant: datetime, lat: float, lon: float) -> Position:
    """The sun's geometric position at `instant` (timezone-aware) seen from (`lat`, `lon`)."""
    return position_from(subsolar_point(instant), lat, lon)


def cap_extremes(distance_deg: float, radius_deg: float) -> tuple[float, float]:
    """The lowest and highest geometric elevation over a spherical cap of angular radius
    `radius_deg` whose centre is `distance_deg` from the subsolar point: exact, because the
    elevation at a point is 90 degrees minus its distance to the subsolar point and the cap's
    points lie between `distance - radius` and `distance + radius` from it. A cap holding the
    subsolar point reaches +90, one holding the antisolar point -90."""
    low = 90.0 - min(180.0, distance_deg + radius_deg)
    high = 90.0 - max(0.0, distance_deg - radius_deg)
    return low, high


def radius_degrees(radius_m: float) -> float:
    """The angular radius of a circle of `radius_m` metres on the mean sphere, in degrees."""
    return math.degrees(radius_m / EARTH_RADIUS_M)


def sample_instants(start: datetime, end: datetime, step_s: int = STEP_S) -> Iterator[datetime]:
    """`start`, every `step_s` seconds after it, and `end` (both ends included, `end` once)."""
    step = timedelta(seconds=step_s)
    at = start
    while at < end:
        yield at
        at += step
    yield end


def elevation_range(
    start: datetime, end: datetime, lat: float, lon: float, radius_m: float
) -> ElevationRange:
    """The extremes of the sun's geometric elevation over every sampled instant of
    `[start, end]` (`sample_instants`) and every point of the circle of `radius_m` metres around
    (`lat`, `lon`). Between two samples the true extreme can differ by at most 0.25 degrees.
    ValueError for `start` after `end` or an instant without a timezone."""
    start, end = _utc(start), _utc(end)
    if start > end:
        raise ValueError("start must not be after end")
    radius = radius_degrees(radius_m)
    low, high = Extreme(math.inf, start), Extreme(-math.inf, start)
    for at in sample_instants(start, end):  # at least one instant: `end`
        sun = subsolar_point(at)
        lowest, highest = cap_extremes(angular_distance(lat, lon, sun.lat, sun.lon), radius)
        if lowest < low.value_deg:
            low = Extreme(lowest, at)
        if highest > high.value_deg:
            high = Extreme(highest, at)
    return ElevationRange(low, high)


def _crossing(before: datetime, after: datetime, lat: float, lon: float, rising: bool) -> datetime:
    """The second at which the elevation passes `SUNRISE_ELEVATION_DEG` between two instants a
    minute apart (bisection)."""
    while after - before > timedelta(seconds=1):
        middle = before + (after - before) / 2
        above = position(middle, lat, lon).elevation_deg >= SUNRISE_ELEVATION_DEG
        if above == rising:
            after = middle
        else:
            before = middle
    return after.replace(microsecond=0)


def sunrise_sunset(day: date, lat: float, lon: float) -> tuple[datetime | None, datetime | None]:
    """The first sunrise and the first sunset at (`lat`, `lon`) within the UTC date `day`: the
    instants the sun's centre passes -0.833 degrees going up and going down, to the second
    (accurate to about a minute; worse near the poles). None where the sun does not cross that
    day (polar day or night). Far from Greenwich the sunset of a UTC date can come before its
    sunrise."""
    at = datetime.combine(day, time(0), tzinfo=UTC)
    above = position(at, lat, lon).elevation_deg >= SUNRISE_ELEVATION_DEG
    rise: datetime | None = None
    down: datetime | None = None
    for _ in range(24 * 60):
        following = at + _MINUTE
        now = position(following, lat, lon).elevation_deg >= SUNRISE_ELEVATION_DEG
        if now and not above and rise is None:
            rise = _crossing(at, following, lat, lon, rising=True)
        if above and not now and down is None:
            down = _crossing(at, following, lat, lon, rising=False)
        at, above = following, now
    return rise, down
