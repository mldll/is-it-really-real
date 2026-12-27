# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "httpcore>=1.0.8",
#     "httpx>=0.28",
#     "numpy>=2.3.2",
#     "pillow>=12.0",
#     "pydantic>=2.12.2",
#     "tldextract==5.4.0",
# ]
# ///
"""Context checks for the claimed time and place (M5-01, M5-02; ADR-0026).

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

`sun` computes where the sun was over the interval of a time claim and the circle of a place
claim (NOAA's equations, `irr_common.sun`; no network), records what the agent says a crop of
the subject shows (`--shows`, a closed vocabulary) and states, for the two decisive
observations, whether the sun rules the observation out, as `irr.context/1`
(`context/sun-<sha8>.json`): `direct-sunlight` when the sun never rose above -2 degrees,
`night-sky` when it never fell below +10 degrees, for every minute of the interval and every
point of the circle.

Meaning: the elevations are geometric (no refraction, no terrain) and computed; the
observation is the agent's word, and no script checks it or that the crop was cut from the
subject. A mismatch says the claimed time or place cannot be right if the picture shows what
was said; it does not say which of the two is wrong. No mismatch says nothing: the sun being
up fits any daytime picture of any day. Every other word of the vocabulary and the shadow
azimuth are recorded for the report and never decide. The board accepts the record only as
`computed` evidence of family `sun` that contradicts the time or place claim of the check, at
a rule with a mismatch.

Examples:
    uv run scripts/context.py weather --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --time C1 --place C2
    uv run scripts/context.py sun --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --time C1 --place C2 --shows direct-sunlight --crop crops/street.png
"""

import argparse
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import irr_common
from irr_common import envelope, http, media, openmeteo, outputs
from irr_common import sun as solar
from irr_common.board_model import BOARD_FILE, Board, Claim, PlaceValue, TimeValue, media_subject
from irr_common.board_store import load_board_snapshot
from irr_common.cli import (
    BadInputError,
    ExitCode,
    RefusedError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.context_model import (
    ATTRIBUTION,
    DECISIVE_OBSERVATIONS,
    MODEL,
    OBSERVATIONS,
    SUN_MAX_INTERVAL_S,
    SUN_STEP_S,
    SunClaimValues,
    SunCrop,
    SunDay,
    SunElevation,
    SunInterval,
    SunPlace,
    SunPosition,
    SunResult,
    SunTime,
    WeatherClaims,
    WeatherInterval,
    WeatherResult,
    evaluate_rules,
    round_degrees,
    round_extremes,
)
from irr_common.envelope import Envelope, InputRef
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.jsonio import canonical_dumps
from irr_common.rundir import PathOutsideRunError, RunDir
from irr_common.untrusted import strip_invisible

SCHEMA = "irr.weather/1"  # the literal, so the repository scan of script schemas sees it
TOOL = "context"
SUN_SCHEMA = "irr.context/1"  # the literal, as above
DEFAULT_OUT = "context/weather-{sha8}.json"
SUN_DEFAULT_OUT = "context/sun-{sha8}.json"
CROP_SHOWN_MAX = 120
SUN_CAVEAT = (
    "A mismatch rests on what you said the crop shows; the report puts the crop next to "
    "these numbers."
)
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


def output_file(run: RunDir, out: str) -> Path:
    """The output path `out` inside the run (`RunDir.output_path`), refused (exit 4) when it is
    the board: both checks read `board.json` and would replace it with their record."""
    path = run.output_path(out)
    if run.relative(path).casefold() == BOARD_FILE.casefold():
        raise RefusedError(
            "refusing to write the record over board.json",
            hint="choose another --out path inside the run, e.g. under context/",
        )
    return path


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
    out_path = output_file(run, out or DEFAULT_OUT.format(sha8=key))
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


def _stamp(instant: datetime) -> str:
    return instant.isoformat().replace("+00:00", "Z")


def read_crop(run: RunDir, crop: str) -> InputRef:
    """The crop as an input reference, after checking that it is a decodable image inside the
    run and not a subject copy. BadInputError (exit 2) for a missing file, a file that is not
    an image, or a path under `input/` or the output ledger; RefusedError (exit 4) for a path
    outside the run or an oversized image. It says the file is a picture, not that it was cut
    from the subject or shows what the agent says."""
    shown = strip_invisible(crop)[:CROP_SHOWN_MAX]  # agent-chosen text: never echoed raw
    try:
        path = run.resolve_inside(crop)
    except PathOutsideRunError:
        raise RefusedError(
            f"--crop is outside the run directory: {shown}",
            hint="save the crop inside the run directory, e.g. under crops/",
        ) from None
    except BadInputError:
        raise BadInputError(f"--crop cannot be resolved: {shown}") from None
    rel = path.relative_to(run.path).as_posix()
    try:
        envelope.check_run_relative_path(rel)
    except ValueError as err:
        raise BadInputError(f"invalid --crop path: {err}") from err
    top = rel.split("/")[0].casefold()
    if top in ("input", outputs.LEDGER_DIR):
        raise BadInputError(
            f"--crop must be a picture you made from the subject, not a file under {top}/",
            hint="save the crop that shows the observation elsewhere in the run, e.g. crops/",
        )
    if not path.is_file():
        raise BadInputError(
            "--crop: no such file in the run",
            hint="save the crop that shows the observation inside the run directory first",
        )
    media.open_image(path)  # exit 2 when it is not an image this build decodes
    return InputRef(path=rel, sha256=sha256_file(path))


def sun_key(
    time_id: str,
    time: TimeValue,
    place_id: str,
    place: PlaceValue,
    observations: list[str],
    shadow_azimuth: float | None,
    crop_sha256: str,
) -> str:
    """The 8 hex digits naming a sun check's file: sha256 of the canonical JSON of the two
    claim IDs and values, the sorted observations, the shadow azimuth and the crop's sha256."""
    material = {
        "time": {"id": time_id, "value": time.model_dump(mode="json")},
        "place": {"id": place_id, "value": place.model_dump(mode="json")},
        "observations": observations,
        "shadow_azimuth_deg": shadow_azimuth,
        "crop": crop_sha256,
    }
    return sha256_bytes(canonical_dumps(material).encode("utf-8"))[:8]


def sun_result(
    *,
    time_id: str,
    time: TimeValue,
    place_id: str,
    place: SunPlace,
    observations: list[str],
    shadow_azimuth: float | None,
    crop: InputRef,
) -> SunResult:
    """Compute the `irr.context/1` result for a time value of at most 7 days and a place
    circle (pure: the same inputs give the same result). The stored extremes are rounded
    outwards to 0.001 degrees (`round_extremes`) and the rules read the stored values."""
    found = solar.elevation_range(time.start, time.end, place.lat, place.lon, place.radius_m)
    low, high = round_extremes(found.low.value_deg, found.high.value_deg)
    middle = time.start + (time.end - time.start) / 2
    centre: list[SunPosition] = []
    for at in dict.fromkeys((time.start, middle, time.end)):
        seen = solar.position(at, place.lat, place.lon)
        centre.append(
            SunPosition(
                at=_stamp(at),
                elevation_deg=round_degrees(seen.elevation_deg),
                azimuth_deg=round_degrees(seen.azimuth_deg) % 360.0,
            )
        )
    days: list[SunDay] = []
    day = time.start.date()
    while day <= time.end.date():
        rise, down = solar.sunrise_sunset(day, place.lat, place.lon)
        days.append(
            SunDay(
                date=day.isoformat(),
                sunrise=_stamp(rise) if rise else None,
                sunset=_stamp(down) if down else None,
            )
        )
        day += timedelta(days=1)
    span = SunTime(start=_stamp(time.start), end=_stamp(time.end))
    return SunResult.model_validate(  # validation checks the words against the vocabulary
        {
            "check": "sun",
            "claims": WeatherClaims(time=time_id, place=place_id),
            "claim_values": SunClaimValues(time=span, place=place),
            "interval": SunInterval(start=span.start, end=span.end, step_s=SUN_STEP_S),
            "place": place,
            "observations": observations,
            "shadow_azimuth_deg": shadow_azimuth,
            "crop": SunCrop(path=crop.path, sha256=crop.sha256),
            "elevation": SunElevation(
                min_deg=low,
                min_at=_stamp(found.low.at),
                max_deg=high,
                max_at=_stamp(found.high.at),
            ),
            "centre": centre,
            "sunrise_sunset": days,
            "rules": evaluate_rules(observations, low, high),
        }
    )


def sun(
    run: RunDir,
    *,
    time_id: str,
    place_id: str,
    shows: list[str],
    crop: str,
    shadow_azimuth: float | None = None,
    out: str | None = None,
) -> tuple[Envelope[SunResult], Path]:
    """Compute the sun check for the two claims and write the `irr.context/1` record.

    Input errors are exit 2 (a missing claim or one of the wrong kind, a time claim without a
    value or longer than 7 days, a place claim without coordinates, an unknown observation, a
    shadow azimuth outside 0-360, a crop that is missing or not an image) and a refused path
    exit 4; nothing is written then. No network. The record states where the sun was and what
    the agent said the crop shows; it verifies neither the observation nor the crop.
    """
    doc, board_sha = load_board_snapshot(run)
    time, place = claim_values(doc.result, time_id, place_id)
    if (time.end - time.start).total_seconds() > SUN_MAX_INTERVAL_S:
        raise BadInputError(
            "the time claim spans more than 7 days: a claim this vague cannot be checked "
            "against the sun",
            hint="a day-or-night mismatch needs a claimed time of hours, not weeks",
        )
    observations = sorted(set(shows))
    unknown = [word for word in observations if word not in OBSERVATIONS]
    if unknown or not observations:
        raise BadInputError(
            f"--shows takes one or more of: {', '.join(OBSERVATIONS)}",
            hint="the vocabulary is closed; describe anything else in the report",
        )
    if shadow_azimuth is not None and not (
        math.isfinite(shadow_azimuth) and 0.0 <= shadow_azimuth <= 360.0
    ):
        raise BadInputError("--shadow-azimuth must be between 0 and 360 degrees from north")
    crop_ref = read_crop(run, crop)
    circle = SunPlace.model_validate(place.model_dump(include={"lat", "lon", "radius_m"}))
    key = sun_key(time_id, time, place_id, place, observations, shadow_azimuth, crop_ref.sha256)
    out_path = output_file(run, out or SUN_DEFAULT_OUT.format(sha8=key))
    if run.relative(out_path) == crop_ref.path:
        raise RefusedError("refusing to write the record over the crop it reads")
    try:
        result = sun_result(
            time_id=time_id,
            time=time,
            place_id=place_id,
            place=circle,
            observations=observations,
            shadow_azimuth=shadow_azimuth,
            crop=crop_ref,
        )
    except OverflowError:  # the last minutes of year 9999: the next sample has no date
        raise BadInputError("the time claim is too close to the end of the calendar") from None
    params: dict[str, Any] = {
        "command": "sun",
        "time": time_id,
        "place": place_id,
        "shows": observations,
        "crop": crop_ref.path,
        "shadow_azimuth": shadow_azimuth,
    }
    record = Envelope[SunResult](
        schema_=SUN_SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[
            InputRef(path=BOARD_FILE, sha256=board_sha),
            *media_subject(doc.result, "context.py sun").files,
            crop_ref,
        ],
        params=params,
        result=result,
    )
    run.write_output(out_path, record)
    return record, out_path


def sun_summary_lines(doc: Envelope[SunResult]) -> list[str]:
    result = doc.result
    high, low = result.elevation.max_deg, result.elevation.min_deg
    lines = [
        f"sun elevation over {result.claims.time} ({result.interval.start} to "
        f"{result.interval.end}) at {result.claims.place} (radius {result.place.radius_m:g} m): "
        f"{low:g} to {high:g} degrees (geometric, no refraction)",
    ]
    for rule in result.rules:
        if rule.rule == "direct-sunlight":
            reading = f"the sun never rose above {rule.extreme_deg:g} degrees (limit -2)"
            other = f"the sun reached {rule.extreme_deg:g} degrees (a mismatch needs -2 or lower)"
        else:
            reading = f"the sun never fell below {rule.extreme_deg:g} degrees (limit +10)"
            other = f"the sun fell to {rule.extreme_deg:g} degrees (a mismatch needs +10 or more)"
        lines.append(
            f"{rule.rule}: MISMATCH, {reading}; if the crop shows this, the claimed time or "
            "place cannot be right"
            if rule.mismatch
            else f"{rule.rule}: no mismatch, {other}; this is not support for the claim"
        )
    recorded: list[str] = [w for w in result.observations if w not in DECISIVE_OBSERVATIONS]
    if result.shadow_azimuth_deg is not None:
        recorded.append(f"shadow azimuth {result.shadow_azimuth_deg:g}")
    if recorded:
        lines.append(f"recorded only, never decides: {', '.join(recorded)}")
    lines.append(f"crop: {strip_invisible(result.crop.path)[:CROP_SHOWN_MAX]}")
    lines.append(SUN_CAVEAT)
    return lines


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
            "interval and the 72 hours before it. `sun` computes the sun's position for the "
            "two claims and says whether it rules out what you say a crop of the picture shows."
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
    sun_sub = commands.add_parser(
        "sun",
        help="the sun's position for a time claim and a place claim, against what a crop shows",
        description=(
            "Compute the sun's geometric elevation for every minute of a time claim's interval "
            "(at most 7 days) and every point of a place claim's circle, record what you say "
            "the crop shows, and state per decisive observation whether the sun rules it out, "
            "as irr.context/1. direct-sunlight (hard shadows cast by the sun, a sunlit scene) "
            "mismatches when the sun never rose above -2 degrees; night-sky (an outdoor sky "
            "that is dark) when it never fell below +10 degrees. No network, no key, no media "
            "leaves the machine."
        ),
        epilog=(
            "Meaning: the elevations are computed (NOAA's equations; geometric, without "
            "refraction or terrain, hence the margins); the observation is yours and no script "
            "checks it, nor that the crop was cut from the subject. A mismatch says the "
            "claimed time or place cannot be right if the picture shows what you said, not "
            "which of the two is wrong. No mismatch is not support: the sun being up fits any "
            "daytime picture. clear-sky, overcast, rain-falling, wet-ground, snow-falling, "
            "snow-lying, flooding and --shadow-azimuth are recorded for the report and never "
            "decide. Use an outdoor crop: a lit room or a moonlit long exposure is neither "
            "observation. The board takes the record only as computed evidence (family sun) "
            "that contradicts the time or place claim of the check, at a rule with a mismatch "
            "(--pointer /result/rules/<i>). Exit codes: 2 a missing claim, a claim of the "
            "wrong kind, a time claim without a value or longer than 7 days, a place claim "
            "without coordinates, a word outside the vocabulary, a shadow azimuth outside "
            "0-360, a crop that is missing, under input/ or not an image; 4 a crop or --out "
            "path outside the rules."
        ),
    )
    add_run_arguments(sun_sub, out_default=None)
    sun_sub.add_argument("--time", required=True, metavar="C<n>", help="a time claim with a value")
    sun_sub.add_argument(
        "--place", required=True, metavar="C<m>", help="a place claim with lat, lon, radius_m"
    )
    sun_sub.add_argument(
        "--shows",
        required=True,
        action="append",
        choices=OBSERVATIONS,
        metavar="WORD",
        help=(
            "what the crop shows (repeatable). Decisive: direct-sunlight, night-sky. Recorded "
            "only: clear-sky, overcast, rain-falling, wet-ground, snow-falling, snow-lying, "
            "flooding"
        ),
    )
    sun_sub.add_argument(
        "--crop",
        required=True,
        metavar="PATH",
        help="a picture in the run that you made from the subject and that shows it",
    )
    sun_sub.add_argument(
        "--shadow-azimuth",
        type=float,
        metavar="DEG",
        help="direction of a shadow as you read it, 0-360 degrees from north (recorded only)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    if args.command == "sun":
        record, path = sun(
            run,
            time_id=args.time,
            place_id=args.place,
            shows=args.shows,
            crop=args.crop,
            shadow_azimuth=args.shadow_azimuth,
            out=args.out,
        )
        print_summary(sun_summary_lines(record), path)
        return int(ExitCode.OK)
    doc, path = weather(
        run, time_id=args.time, place_id=args.place, out=args.out, offline=args.offline
    )
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
