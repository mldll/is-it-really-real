# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "httpcore>=1.0",
#     "httpx>=0.27",
#     "pydantic>=2.7",
#     "tldextract==5.4.0",
# ]
# ///
"""Context checks for the claimed time and place (M5-01; ADR-0026). M5-02 adds `sun`.

`weather` asks the Open-Meteo Historical Weather API what its weather model gives for the
place of a place claim during the interval of a time claim and the 72 hours before it, and
writes the hourly values and a short summary as `irr.weather/1`
(`context/weather-<sha8>.json`). It sends only the place rounded to 0.1 degrees (about 11 km)
and the dates: no key, no media, never the claim's own coordinates, so it needs no opt-in.
Open-Meteo's free service is for non-commercial use; commercial users need its Professional
subscription, which this script does not use.

Meaning: the values are model reanalysis for one grid cell of 9 to 25 km, not a station
observation. They can miss local showers, hail, floods that come from upstream and fog, and
they say nothing about what the picture shows. A record consistent with the claim is not
support. The board accepts the record only as `detector` evidence of family `weather` that
contradicts the time or place claim it was made for (cap 3); it gives no gate tag and never
decides a verdict.

Example:
    uv run scripts/context.py weather --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --time C1 --place C2
"""

import argparse
from pathlib import Path
from typing import Any

import irr_common
from irr_common import envelope, http, openmeteo
from irr_common.board_model import BOARD_FILE, Board, Claim, PlaceValue, TimeValue
from irr_common.board_store import load_board_snapshot
from irr_common.cli import BadInputError, ExitCode, add_run_arguments, print_summary, run_main
from irr_common.context_model import (
    ATTRIBUTION,
    MODEL,
    WeatherClaims,
    WeatherInterval,
    WeatherResult,
)
from irr_common.envelope import Envelope, InputRef
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import canonical_dumps
from irr_common.rundir import RunDir

SCHEMA = "irr.weather/1"  # the literal, so the repository scan of script schemas sees it
TOOL = "context"
DEFAULT_OUT = "context/weather-{sha8}.json"
CAVEAT = (
    "Reanalysis values for a 9-25 km grid cell: they can miss local showers, hail, floods "
    "from upstream and fog; they never decide a verdict."
)


def _claim(board: Board, claim_id: str, kind: str, option: str) -> Claim:
    claim = next((c for c in board.claims if c.id == claim_id), None)
    if claim is None:
        raise BadInputError(f"{option} {claim_id}: no such claim on the board")
    if claim.kind != kind:
        raise BadInputError(f"{option} {claim_id} is a {claim.kind} claim, not a {kind} claim")
    return claim


def claim_values(board: Board, time_id: str, place_id: str) -> tuple[TimeValue, PlaceValue]:
    """The values of the time claim `time_id` and the place claim `place_id`. Raises
    BadInputError (exit 2) for a missing claim, a claim of another kind, a time claim without
    a value or a place claim without coordinates."""
    time = _claim(board, time_id, "time", "--time").value
    place = _claim(board, place_id, "place", "--place").value
    if not isinstance(time, TimeValue):
        raise BadInputError(
            f"the time claim {time_id} has no value; add one with board.py claim add"
        )
    if not isinstance(place, PlaceValue) or place.lat is None:
        raise BadInputError("the place claim has no coordinates; add them with board.py claim add")
    return time, place


def check_key(time_id: str, time: TimeValue, place_id: str, place: PlaceValue) -> str:
    """The 8 hex digits naming a check's file: sha256 of the canonical JSON of the two claim
    IDs and their values, so checks of other claims never share a file and a re-run of the
    same check replaces only its own record."""
    material = {
        "time": {"id": time_id, "value": time.model_dump(mode="json")},
        "place": {"id": place_id, "value": place.model_dump(mode="json")},
    }
    return sha256_bytes(canonical_dumps(material).encode("utf-8"))[:8]


def weather(
    run: RunDir,
    *,
    time_id: str,
    place_id: str,
    out: str | None = None,
    offline: bool = False,
    client: http.HttpClient | None = None,
) -> tuple[Envelope[WeatherResult], Path]:
    """Read the archive for the two claims and write the `irr.weather/1` record.

    Input errors (exit 2) and a refused `--out` (exit 4) are raised before any request; a
    service that cannot be reached or refuses, and an offline miss, are exit 3 and write
    nothing. The record states what the weather model gave for the grid cell, not what
    happened at the place, and nothing about the picture.
    """
    doc, board_sha = load_board_snapshot(run)
    time, place = claim_values(doc.result, time_id, place_id)
    request = openmeteo.build_request(time, place)
    span = openmeteo.window(time)
    key = check_key(time_id, time, place_id, place)
    out_path = run.output_path(out or DEFAULT_OUT.format(sha8=key))
    own = client is None
    client = client or http.HttpClient(run.path.parent / ".irr-cache", offline=offline or None)
    try:
        response = openmeteo.fetch(client, request)
    finally:
        log = client.log
        if own:
            client.close()
    grid, units, hours = openmeteo.parse_answer(response.content, span)
    warnings: list[str] = []
    missing = openmeteo.missing_values(hours)
    if missing:
        warnings.append(
            f"{missing} hourly value(s) are missing in the answer (a day too recent for the "
            "archive); sums and extremes use the values given"
        )
    result = WeatherResult(
        claims=WeatherClaims(time=time_id, place=place_id),
        interval=WeatherInterval.model_validate(time.model_dump(mode="json")),
        request=request,
        grid=grid,
        model=MODEL,
        units=units,
        hours=hours,
        summary=openmeteo.summarise(hours, span),
        radius_note=openmeteo.radius_note(place),
        attribution=ATTRIBUTION,
    )
    params: dict[str, Any] = {
        "command": "weather",
        "time": time_id,
        "place": place_id,
        "offline": client.offline,
    }
    record = Envelope[WeatherResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[InputRef(path=BOARD_FILE, sha256=board_sha)],
        params=params,
        network=log,
        warnings=warnings,
        result=result,
    )
    run.write_output(out_path, record)
    return record, out_path


def _value(value: float | int | None, unit: str) -> str:
    return "no value" if value is None else f"{value:g} {unit}"


def summary_lines(doc: Envelope[WeatherResult]) -> list[str]:
    result = doc.result
    inside, before = result.summary.in_interval, result.summary.before_72h
    grid = result.grid
    codes = ", ".join(str(code) for code in inside.weather_codes) or "none"
    lines = [
        f"claimed interval ({result.claims.time}): {result.interval.start} to "
        f"{result.interval.end} ({inside.hours} hourly value(s))",
        f"grid point for {result.claims.place}: {grid.lat:g}, {grid.lon:g} "
        f"(asked for {result.request.lat:g}, {result.request.lon:g}; "
        f"elevation {_value(grid.elevation_m, 'm')})",
        f"precipitation: {_value(inside.precipitation_mm, 'mm')} in the interval, "
        f"{_value(before.precipitation_mm, 'mm')} in the {before.hours} h before",
        f"snow: {_value(inside.snowfall_cm, 'cm')} fell in the interval, "
        f"{_value(before.snowfall_cm, 'cm')} before; depth up to "
        f"{_value(inside.snow_depth_max_m, 'm')}",
        f"cloud cover: mean {_value(inside.cloud_cover_mean_pct, '%')}; WMO weather codes: {codes}",
        f"temperature: {_value(inside.temperature_min_c, '°C')} to "
        f"{_value(inside.temperature_max_c, '°C')}",
    ]
    if result.radius_note:
        lines.append(f"note: {result.radius_note}")
    lines += doc.warnings
    lines.append(CAVEAT)
    lines.append(result.attribution)
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="context.py",
        description=(
            "Context checks for the claimed time and place. `weather` reads the Open-Meteo "
            "Historical Weather API for a place claim's coordinates during a time claim's "
            "interval and the 72 hours before it."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser(
        "weather",
        help="historical weather for a time claim and a place claim (information only)",
        description=(
            "Write the hourly weather-model values (temperature, precipitation, rain, snowfall, "
            "snow depth, cloud cover, weather code, day or night) and a summary for the "
            "claimed interval and the 72 hours before it as irr.weather/1. Sends only the "
            "place rounded to 0.1 degrees and the dates to archive-api.open-meteo.com: no key, "
            "no media. Open-Meteo's free service is for non-commercial use only; commercial "
            "users need its Professional subscription (not supported here). Data: "
            f"{ATTRIBUTION}."
        ),
        epilog=(
            "Meaning: reanalysis values for a 9-25 km grid cell, not a station observation; "
            "they can miss local showers, hail, floods from upstream and fog, and say nothing "
            "about what the picture shows. Precipitation and snowfall of an hour are the "
            "sums of the hour before its time stamp, and the interval's hours run from the "
            "hour that holds its start to the last full hour at or before its end, so rain "
            "in the minutes after the last hour is not counted: read the hourly rows before "
            "calling an instant dry. Weather consistent with a claim is not support. "
            "The board takes the record only as detector evidence (family weather, cap 3) that "
            "contradicts the time or place claim of the check; it gives no gate tag and never "
            "decides a verdict. Exit codes: 2 a missing claim, a claim of the wrong kind, a "
            "time claim without a value, a place claim without coordinates, a window over 31 "
            "days or before 1940; 3 the service cannot be reached or refuses (also after "
            "retries on 429), an unexpected answer, an offline miss; 4 an --out path outside "
            "the rules."
        ),
    )
    add_run_arguments(sub, out_default=None)
    sub.add_argument("--time", required=True, metavar="C<n>", help="a time claim with a value")
    sub.add_argument(
        "--place", required=True, metavar="C<m>", help="a place claim with lat, lon, radius_m"
    )
    sub.add_argument(
        "--offline", action="store_true", help="recorded or cached responses only (IRR_OFFLINE=1)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    doc, path = weather(
        run, time_id=args.time, place_id=args.place, out=args.out, offline=args.offline
    )
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
