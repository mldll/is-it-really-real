"""Tests for `irr_common.sun` (task M5-02, acceptance criteria 1, 2 and 6): the NOAA solar
position against the `astral` library (a dev dependency), the exact extremes over a spherical
cap against a brute-force search, and the polar cases.
"""

import math
import random
from datetime import UTC, date, datetime, timedelta

import pytest
from astral import Observer
from astral import sun as astral_sun
from irr_common import sun

SEED = 20261116


def destination(lat: float, lon: float, bearing: float, distance: float) -> tuple[float, float]:
    """The point `distance` degrees from (`lat`, `lon`) along `bearing` (all in degrees)."""
    p, b, d = math.radians(lat), math.radians(bearing), math.radians(distance)
    lat2 = math.asin(math.sin(p) * math.cos(d) + math.cos(p) * math.sin(d) * math.cos(b))
    lon2 = math.radians(lon) + math.atan2(
        math.sin(b) * math.sin(d) * math.cos(p), math.cos(d) - math.sin(p) * math.sin(lat2)
    )
    return math.degrees(lat2), (math.degrees(lon2) + 180.0) % 360.0 - 180.0


# --- AC1: parity with astral  ------


def test_elevation_and_azimuth_agree_with_astral_over_1000_seeded_cases() -> None:
    rng = random.Random(SEED)
    first = datetime(1950, 1, 1, tzinfo=UTC)
    span = (datetime(2051, 1, 1, tzinfo=UTC) - first).total_seconds()
    for _ in range(1000):
        at = first + timedelta(seconds=rng.uniform(0, span))
        lat, lon = rng.uniform(-89, 89), rng.uniform(-180, 180)
        observer = Observer(latitude=lat, longitude=lon, elevation=0.0)
        own = sun.position(at, lat, lon)
        elevation = astral_sun.elevation(observer, at, with_refraction=False)
        assert abs(own.elevation_deg - elevation) <= 0.05, (at, lat, lon)
        if own.elevation_deg < 89.0:
            difference = abs(own.azimuth_deg - astral_sun.azimuth(observer, at)) % 360.0
            assert min(difference, 360.0 - difference) <= 0.1, (at, lat, lon)


def test_an_instant_in_another_timezone_is_the_same_instant() -> None:
    utc = datetime(2025, 7, 15, 20, 30, tzinfo=UTC)
    kyiv = datetime.fromisoformat("2025-07-15T23:30:00+03:00")
    assert sun.subsolar_point(kyiv) == sun.subsolar_point(utc)
    with pytest.raises(ValueError, match="timezone"):
        sun.subsolar_point(datetime(2025, 7, 15, 20, 30))


def test_the_subsolar_point_is_where_the_sun_is_overhead() -> None:
    for at in (datetime(2025, 6, 21, 12, tzinfo=UTC), datetime(1999, 12, 31, 23, 59, tzinfo=UTC)):
        point = sun.subsolar_point(at)
        assert -23.5 <= point.lat <= 23.5
        assert -180.0 <= point.lon < 180.0
        assert sun.position(at, point.lat, point.lon).elevation_deg == pytest.approx(90.0)
        assert sun.position(at, -point.lat, point.lon + 180.0).elevation_deg == pytest.approx(-90)


# --- AC2: extremes over a cap  ------


def test_cap_extremes_equal_a_brute_force_search_over_the_disk() -> None:
    rng = random.Random(SEED)
    for _ in range(12):
        lat, lon = rng.uniform(-85, 85), rng.uniform(-180, 180)
        radius = rng.choice([0.01, 0.5, 5.0, 30.0]) * rng.uniform(0.5, 1.5)
        at = datetime(2000, 1, 1, tzinfo=UTC) + timedelta(seconds=rng.uniform(0, 8e8))
        point = sun.subsolar_point(at)
        elevations = [sun.position_from(point, lat, lon).elevation_deg]
        for ring in range(1, 101):
            for bearing in range(360):
                spot = destination(lat, lon, float(bearing), radius * ring / 100)
                elevations.append(sun.position_from(point, *spot).elevation_deg)
        low, high = sun.cap_extremes(sun.angular_distance(lat, lon, point.lat, point.lon), radius)
        assert abs(low - min(elevations)) <= 0.05
        assert abs(high - max(elevations)) <= 0.05


@pytest.mark.parametrize("offset", [0.0, 0.3, 0.999])
def test_a_cap_holding_the_subsolar_or_antisolar_point_reaches_exactly_90(offset: float) -> None:
    radius = 2.0
    assert sun.cap_extremes(offset * radius, radius)[1] == 90.0
    assert sun.cap_extremes(180.0 - offset * radius, radius)[0] == -90.0
    assert sun.cap_extremes(radius * 1.5, radius)[1] < 90.0
    assert sun.cap_extremes(0.0, 200.0) == (-90.0, 90.0)  # a circle wider than the earth


def test_radius_in_degrees_uses_the_mean_earth_radius() -> None:
    assert sun.radius_degrees(6371008.8 * math.pi) == pytest.approx(180.0)
    assert sun.radius_degrees(5000.0) == pytest.approx(0.04497, abs=1e-4)


# --- AC6: polar day and night without special code  ------


@pytest.mark.parametrize(
    ("lat", "lon", "day", "extreme", "expected"),
    [
        (78.22, 15.65, date(2025, 6, 21), "low", 78.22 + 23.44 - 90),  # Longyearbyen
        (69.65, 18.96, date(2025, 6, 21), "low", 69.65 + 23.44 - 90),  # Tromsø, midnight sun
        (69.65, 18.96, date(2025, 12, 21), "high", 90 - 69.65 - 23.44),  # Tromsø, polar night
    ],
)
def test_polar_extremes_over_a_day(
    lat: float, lon: float, day: date, extreme: str, expected: float
) -> None:
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    found = sun.elevation_range(start, start + timedelta(hours=24), lat, lon, 1000.0)
    value = getattr(found, extreme).value_deg
    assert abs(value - expected) <= 0.3
    assert start <= getattr(found, extreme).at <= start + timedelta(hours=24)


def test_polar_days_have_no_sunrise_or_sunset() -> None:
    assert sun.sunrise_sunset(date(2025, 6, 21), 78.22, 15.65) == (None, None)
    assert sun.sunrise_sunset(date(2025, 12, 21), 69.65, 18.96) == (None, None)


# --- sampling, sunrise and sunset  ------


def test_sampling_includes_both_ends_once() -> None:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    assert list(sun.sample_instants(start, start)) == [start]
    end = start + timedelta(seconds=150)
    assert list(sun.sample_instants(start, end)) == [
        start, start + timedelta(seconds=60), start + timedelta(seconds=120), end,
    ]  # fmt: skip
    assert len(list(sun.sample_instants(start, start + timedelta(days=7)))) == 7 * 1440 + 1


def test_an_instant_range_is_the_cap_at_that_instant() -> None:
    at = datetime(2025, 7, 15, 20, 30, tzinfo=UTC)
    found = sun.elevation_range(at, at, 50.45, 30.52, 5000.0)
    centre = sun.position(at, 50.45, 30.52).elevation_deg
    radius = sun.radius_degrees(5000.0)
    assert (found.low.at, found.high.at) == (at, at)
    assert found.low.value_deg == pytest.approx(centre - radius)
    assert found.high.value_deg == pytest.approx(centre + radius)
    with pytest.raises(ValueError, match="start"):
        sun.elevation_range(at, at - timedelta(seconds=1), 50.45, 30.52, 5000.0)


def test_sunrise_and_sunset_agree_with_astral_within_two_minutes() -> None:
    for lat, lon, day in [
        (50.45, 30.52, date(2025, 7, 15)),
        (51.5, -0.13, date(2024, 3, 20)),
        (-33.87, 18.42, date(2023, 12, 1)),
    ]:
        observer = Observer(latitude=lat, longitude=lon, elevation=0.0)
        rise, down = sun.sunrise_sunset(day, lat, lon)
        assert rise is not None
        assert down is not None
        assert abs(rise - astral_sun.sunrise(observer, day, tzinfo=UTC)) <= timedelta(minutes=2)
        assert abs(down - astral_sun.sunset(observer, day, tzinfo=UTC)) <= timedelta(minutes=2)
