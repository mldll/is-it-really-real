"""Tests for `context.py sun` (task M5-02, ADR-0026 sections 1, 2 and 4), by acceptance
criterion. No network: the check is a local computation (`irr_common.sun`).
"""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import context
import pytest
from irr_common import envelope, outputs, sun
from irr_common.board_store import load_board
from irr_common.cli import BadInputError
from irr_common.context_model import (
    DECISIVE_OBSERVATIONS,
    OBSERVATIONS,
    SunResult,
    evaluate_rules,
    round_extremes,
)
from irr_common.envelope import Envelope, read_envelope
from irr_common.hashing import sha256_file
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.context_fixtures import (
    CROP,
    KYIV_MORNING,
    KYIV_NIGHT,
    KYIV_PLACE,
    make_crop,
    make_run,
    sun_cli,
    sun_record_path,
)

pytestmark = pytest.mark.usefixtures("no_real_network")  # AC8: no network call is made

CAVEAT = (
    "A mismatch rests on what you said the crop shows; the report puts the crop next to "
    "these numbers."
)


def a_run(tmp_path: Path, capsys: Any, time: Any = KYIV_NIGHT, place: Any = KYIV_PLACE) -> RunDir:
    run = make_run(tmp_path, capsys, time, place)
    make_crop(run)
    return run


@pytest.fixture
def run(tmp_path: Path, capsys: Any) -> RunDir:
    return a_run(tmp_path, capsys)


def load(run: RunDir) -> Envelope[SunResult]:
    return read_envelope(run.path / sun_record_path(run), SunResult)


def check(tmp_path: Path, capsys: Any, time: Any, place: Any, *shows: str) -> SunResult:
    run = a_run(tmp_path, capsys, time, place)
    code, _, err = sun_cli(run, capsys, shows=shows)
    assert code == 0, err
    return load(run).result


def day(date: str) -> dict[str, str]:
    start = datetime.fromisoformat(f"{date}T00:00+00:00")
    return {"start": start.isoformat(), "end": (start + timedelta(hours=24)).isoformat()}


# --- AC3: direct sunlight in Kyiv at night and in the morning  ------


def test_direct_sunlight_at_2330_local_in_kyiv_is_a_mismatch(run: RunDir, capsys: Any) -> None:
    code, out, err = sun_cli(run, capsys)
    assert code == 0, err
    doc = load(run)
    result = doc.result
    (rule,) = result.rules
    assert rule.model_dump() == {
        "rule": "direct-sunlight", "observation": "direct-sunlight", "threshold_deg": -2.0,
        "extreme_deg": result.elevation.max_deg, "mismatch": True,
    }  # fmt: skip
    assert -15.5 <= result.elevation.max_deg <= -14.9
    assert result.elevation.min_deg < result.elevation.max_deg
    assert result.elevation.max_deg - result.elevation.min_deg == pytest.approx(0.09, abs=0.005)
    assert result.check == "sun"
    assert result.claims.model_dump() == {"time": "C1", "place": "C2"}
    assert result.claim_values.model_dump() == {
        "time": {"start": "2025-07-15T20:30:00Z", "end": "2025-07-15T20:30:00Z"},
        "place": KYIV_PLACE,
    }
    assert result.interval.model_dump() == {
        "start": "2025-07-15T20:30:00Z", "end": "2025-07-15T20:30:00Z", "step_s": 60,
    }  # fmt: skip
    assert result.place.model_dump() == KYIV_PLACE
    assert result.observations == ["direct-sunlight"]
    assert result.shadow_azimuth_deg is None
    assert [c.at for c in result.centre] == ["2025-07-15T20:30:00Z"]  # an instant: one row
    assert 330 <= result.centre[0].azimuth_deg <= 345  # north-north-west, below the horizon
    (dates,) = result.sunrise_sunset
    assert dates.date == "2025-07-15"
    assert dates.sunrise is not None
    assert dates.sunrise.startswith("2025-07-15T02:0")  # about 05:05 local
    assert dates.sunset is not None
    assert dates.sunset.startswith("2025-07-15T18:0")  # about 21:05 local
    assert (doc.schema_, doc.tool) == ("irr.context/1", "context")
    assert doc.network.used is False
    assert doc.warnings == []
    assert out.splitlines()[-1] == f"-> {(run.path / sun_record_path(run)).as_posix()}"


def test_direct_sunlight_in_the_morning_is_no_mismatch(tmp_path: Path, capsys: Any) -> None:
    result = check(tmp_path, capsys, KYIV_MORNING, KYIV_PLACE, "direct-sunlight")
    (rule,) = result.rules
    assert rule.mismatch is False
    assert rule.extreme_deg == result.elevation.max_deg > 50


# --- AC4: a night sky at noon and at sunset  ------


def test_night_sky_at_local_noon_in_summer_is_a_mismatch(tmp_path: Path, capsys: Any) -> None:
    noon = {"start": "2025-07-15T10:00Z", "end": "2025-07-15T10:00Z"}
    result = check(tmp_path, capsys, noon, KYIV_PLACE, "night-sky")
    (rule,) = result.rules
    assert (rule.rule, rule.threshold_deg, rule.mismatch) == ("night-sky", 10.0, True)
    assert rule.extreme_deg == result.elevation.min_deg > 55


def test_night_sky_at_sunset_is_no_mismatch(tmp_path: Path, capsys: Any) -> None:
    sunset = {"start": "2025-07-15T18:05Z", "end": "2025-07-15T18:05Z"}
    result = check(tmp_path, capsys, sunset, KYIV_PLACE, "night-sky")
    (rule,) = result.rules
    assert rule.mismatch is False
    assert -3 < rule.extreme_deg < 10


# --- AC5: inclusive margins  ------


@pytest.mark.parametrize(
    ("observation", "low", "high", "mismatch"),
    [
        ("direct-sunlight", -30.0, -2.0, True),
        ("direct-sunlight", -30.0, -1.99, False),
        ("direct-sunlight", -30.0, -2.01, True),
        ("night-sky", 10.0, 40.0, True),
        ("night-sky", 9.99, 40.0, False),
        ("night-sky", 10.01, 40.0, True),
    ],
)
def test_margins_are_inclusive(observation: str, low: float, high: float, mismatch: bool) -> None:
    (rule,) = evaluate_rules([observation], low, high)
    assert rule.mismatch is mismatch
    assert rule.extreme_deg == (high if observation == "direct-sunlight" else low)


@pytest.mark.parametrize(
    ("low", "high", "stored"),
    [
        (9.9996, -1.9996, (9.999, -1.999)),  # inside the margins: rounding makes no mismatch
        (10.0, -2.0, (10.0, -2.0)),
        (10.0004, -2.0004, (10.0, -2.0)),
        (-0.0004, 0.0004, (-0.001, 0.001)),
        (-90.0, 90.0, (-90.0, 90.0)),
    ],
)
def test_stored_extremes_are_rounded_outwards(
    low: float, high: float, stored: tuple[float, float]
) -> None:
    assert round_extremes(low, high) == stored
    night, sunlight = evaluate_rules(["night-sky", "direct-sunlight"], *stored)[::-1]
    assert night.mismatch is (low >= 10.0)
    assert sunlight.mismatch is (high <= -2.0)


def test_a_claim_at_the_end_of_the_calendar_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    last = {"start": "9999-12-31T23:59Z", "end": "9999-12-31T23:59:59Z"}
    run = a_run(tmp_path, capsys, last, KYIV_PLACE)
    code, _, err = sun_cli(run, capsys)
    assert code == 2
    assert "end of the calendar" in err


def test_a_refused_crop_path_is_never_echoed_raw(run: RunDir, capsys: Any) -> None:
    code, _, err = sun_cli(run, capsys, crop="../x\nfake: MISMATCH" + "y" * 300)
    assert code == 4
    assert "\nfake" not in err
    assert "y" * 121 not in err


def test_only_decisive_observations_yield_rules() -> None:
    assert DECISIVE_OBSERVATIONS == ("direct-sunlight", "night-sky")
    recorded = [word for word in OBSERVATIONS if word not in DECISIVE_OBSERVATIONS]
    assert recorded == ["clear-sky", "overcast", "rain-falling", "wet-ground", "snow-falling",
                        "snow-lying", "flooding"]  # fmt: skip
    assert evaluate_rules(recorded, 20.0, 60.0) == []
    both = evaluate_rules(list(OBSERVATIONS), -40.0, -20.0)
    assert [(r.rule, r.mismatch) for r in both] == [("direct-sunlight", True), ("night-sky", False)]


# --- AC6: polar day and night  ------


@pytest.mark.parametrize(
    ("lat", "lon", "date", "shows", "mismatch", "expected"),
    [
        (78.22, 15.65, "2025-06-21", "night-sky", True, 78.22 + 23.44 - 90),  # Longyearbyen
        (69.65, 18.96, "2025-06-21", "night-sky", False, 69.65 + 23.44 - 90),  # Tromsø
        (69.65, 18.96, "2025-12-21", "direct-sunlight", True, 90 - 69.65 - 23.44),  # Tromsø
    ],
)
def test_polar_cases_need_no_special_code(
    tmp_path: Path, capsys: Any, lat: float, lon: float, date: str, shows: str, mismatch: bool,
    expected: float,
) -> None:  # fmt: skip
    place = {"lat": lat, "lon": lon, "radius_m": 1000.0}
    result = check(tmp_path, capsys, day(date), place, shows)
    (rule,) = result.rules
    assert rule.mismatch is mismatch
    assert abs(rule.extreme_deg - expected) <= 0.3
    assert len(result.centre) == 3
    assert [d.date for d in result.sunrise_sunset] == [date, str(
        (datetime.fromisoformat(date) + timedelta(days=1)).date()
    )]  # fmt: skip
    assert result.sunrise_sunset[0].sunrise is None
    assert result.sunrise_sunset[0].sunset is None


# --- AC7: vague claims never decide; input errors  ------


@pytest.mark.parametrize("lat", [-60.0, -45.0, 0.0, 23.4, 50.45, 60.0])
@pytest.mark.parametrize("date", ["2025-03-20", "2025-06-21", "2025-09-22", "2025-12-21"])
def test_a_whole_day_at_mid_latitudes_gives_no_mismatch(lat: float, date: str) -> None:
    start = datetime.fromisoformat(f"{date}T00:00+00:00")
    found = sun.elevation_range(start, start + timedelta(hours=24), lat, 30.52, 5000.0)
    rules = evaluate_rules(
        list(DECISIVE_OBSERVATIONS), *round_extremes(found.low.value_deg, found.high.value_deg)
    )
    assert [rule.mismatch for rule in rules] == [False, False]


def test_a_seven_day_interval_is_accepted_and_eight_days_is_exit_2(
    tmp_path: Path, capsys: Any
) -> None:
    week = {"start": "2025-07-01T00:00Z", "end": "2025-07-08T00:00Z"}
    (tmp_path / "a").mkdir()
    result = check(tmp_path / "a", capsys, week, KYIV_PLACE, "direct-sunlight", "night-sky")
    assert [rule.mismatch for rule in result.rules] == [False, False]
    assert len(result.sunrise_sunset) == 8
    (tmp_path / "b").mkdir()
    longer = a_run(tmp_path / "b", capsys, {**week, "end": "2025-07-08T00:01Z"})
    code, _, err = sun_cli(longer, capsys)
    assert code == 2
    assert "a claim this vague cannot be checked against the sun" in err
    assert not (longer.path / "context").exists()


def test_a_place_without_coordinates_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    run = a_run(tmp_path, capsys, KYIV_NIGHT, {"name": "Kyiv"})
    code, _, err = sun_cli(run, capsys)
    assert code == 2
    assert "no coordinates" in err


def test_a_time_claim_without_a_value_or_a_wrong_claim_is_exit_2(
    tmp_path: Path, capsys: Any
) -> None:
    run = a_run(tmp_path, capsys, None, KYIV_PLACE)
    code, _, err = sun_cli(run, capsys)
    assert code == 2
    assert "has no value" in err
    for argv in (["--time", "C3"], ["--place", "C9"]):
        code, _, err = sun_cli(run, capsys, *argv)
        assert code == 2, argv


@pytest.mark.parametrize(
    ("make", "crop", "code", "message"),
    [
        (
            lambda run: (run.path / "crops" / "notes.png").write_text("not a picture"),
            "crops/notes.png",
            2,
            "",
        ),
        (lambda run: None, "crops/missing.png", 2, "no such file"),
        (lambda run: None, "input/subject.jpg", 2, "not a file under input/"),
        (lambda run: None, "board.json", 2, ""),
        (lambda run: None, "crops", 2, "no such file"),
        (lambda run: None, "../outside.png", 4, "outside the run"),
    ],
    ids=["text", "missing", "subject-copy", "json", "directory", "outside"],
)
def test_a_crop_that_is_not_a_picture_of_the_run_is_refused(
    run: RunDir, capsys: Any, make: Any, crop: str, code: int, message: str
) -> None:
    make(run)
    got, _, err = sun_cli(run, capsys, crop=crop)
    assert got == code, err
    assert message in err
    assert not (run.path / "context").exists()


def test_the_vocabulary_is_closed(run: RunDir, capsys: Any) -> None:
    code, _, err = sun_cli(run, capsys, shows=("sunny",))
    assert code == 2
    assert "invalid choice" in err
    with pytest.raises(BadInputError):
        context.sun(run, time_id="C1", place_id="C2", shows=["sunny"], crop=CROP)
    with pytest.raises(BadInputError):
        context.sun(run, time_id="C1", place_id="C2", shows=[], crop=CROP)


@pytest.mark.parametrize("value", ["-1", "360.5", "nan", "inf"])
def test_a_shadow_azimuth_outside_0_to_360_is_exit_2(run: RunDir, capsys: Any, value: str) -> None:
    code, _, err = sun_cli(run, capsys, f"--shadow-azimuth={value}")
    assert code == 2
    assert "--shadow-azimuth" in err


def test_recorded_only_observations_and_the_shadow_never_decide(run: RunDir, capsys: Any) -> None:
    code, out, err = sun_cli(
        run, capsys, "--shadow-azimuth", "135", shows=("wet-ground", "clear-sky", "wet-ground")
    )
    assert code == 0, err
    result = load(run).result
    assert result.observations == ["clear-sky", "wet-ground"]
    assert result.shadow_azimuth_deg == 135.0
    assert result.rules == []
    assert "recorded only, never decides: clear-sky, wet-ground, shadow azimuth 135" in out
    assert "MISMATCH" not in out


# --- AC8: deterministic records  ------


def test_the_same_inputs_give_byte_identical_envelopes_except_the_timestamp(
    run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(envelope, "utc_now", lambda: datetime(2026, 1, 1, tzinfo=UTC))
    assert sun_cli(run, capsys)[0] == 0
    first = (run.path / sun_record_path(run)).read_bytes()
    assert sun_cli(run, capsys)[0] == 0
    assert (run.path / sun_record_path(run)).read_bytes() == first
    monkeypatch.setattr(envelope, "utc_now", lambda: datetime(2026, 1, 2, tzinfo=UTC))
    assert sun_cli(run, capsys)[0] == 0
    later = json.loads((run.path / sun_record_path(run)).read_bytes())
    earlier = json.loads(first)
    assert later.pop("created_at") != earlier.pop("created_at")
    assert later == earlier


def test_checks_of_other_observations_or_crops_never_share_a_file(run: RunDir, capsys: Any) -> None:
    assert sun_cli(run, capsys)[0] == 0
    assert sun_cli(run, capsys, shows=("night-sky",))[0] == 0
    assert sun_cli(run, capsys, "--shadow-azimuth", "10")[0] == 0
    make_crop(run, "crops/other.png", shade=200)
    assert sun_cli(run, capsys, crop="crops/other.png")[0] == 0
    names = sorted(p.name for p in (run.path / "context").glob("sun-*.json"))
    assert len(names) == 4
    assert all(re.fullmatch(r"sun-[0-9a-f]{8}\.json", name) for name in names)


def test_out_overrides_the_default_path_and_cannot_be_the_crop(run: RunDir, capsys: Any) -> None:
    code, _, err = sun_cli(run, capsys, "--out", "context/mine.json")
    assert code == 0, err
    assert (run.path / "context" / "mine.json").is_file()
    before = sha256_file(run.path / CROP)
    for path, expected in ((CROP, 4), ("input/x.json", 4), ("../x.json", 4)):
        code, _, err = sun_cli(run, capsys, "--out", path)
        assert code == expected, err
    assert sha256_file(run.path / CROP) == before


# --- the record traces to the subject and the crop  ------


def test_the_inputs_list_the_board_every_subject_file_and_the_crop(
    run: RunDir, capsys: Any
) -> None:
    assert sun_cli(run, capsys)[0] == 0
    doc = load(run)
    subject = load_board(run).subject_files
    paths = [ref.path for ref in doc.inputs]
    assert paths == ["board.json", *[ref.path for ref in subject], CROP]
    assert all(ref in doc.inputs for ref in subject)
    assert doc.inputs[-1].sha256 == sha256_file(run.path / CROP) == doc.result.crop.sha256
    assert doc.result.crop.path == CROP
    rel = sun_record_path(run)
    assert outputs.traces_to_subject(run, rel, sha256_file(run.path / rel), subject)
    assert doc.params == {
        "command": "sun", "time": "C1", "place": "C2", "shows": ["direct-sunlight"],
        "crop": CROP, "shadow_azimuth": None,
    }  # fmt: skip


# --- the summary and the help  ------


def test_the_summary_gives_the_range_each_rule_and_the_caveat(run: RunDir, capsys: Any) -> None:
    code, out, err = sun_cli(run, capsys, shows=("direct-sunlight", "night-sky"))
    assert code == 0, err
    lines = out.splitlines()
    assert len(lines) <= 25
    assert lines[0].startswith("sun elevation over C1 (2025-07-15T20:30:00Z to ")
    assert "degrees (geometric, no refraction)" in lines[0]
    assert lines[1].startswith("direct-sunlight: MISMATCH, the sun never rose above -15")
    assert lines[2].startswith("night-sky: no mismatch, the sun fell to -15")
    assert "not support" in lines[2]
    assert lines[-3] == f"crop: {CROP}"
    assert lines[-2] == CAVEAT


def test_the_crop_path_is_shown_cleaned_and_bounded(run: RunDir, capsys: Any) -> None:
    hidden = "crops/" + "a​b‮" + "x" * 150 + ".png"
    make_crop(run, hidden)
    code, out, err = sun_cli(run, capsys, crop=hidden)
    assert code == 0, err
    (line,) = [line for line in out.splitlines() if line.startswith("crop: ")]
    shown = line.removeprefix("crop: ")
    assert len(shown) == 120
    assert shown.startswith("crops/abxxx")
    assert load(run).result.crop.path == hidden  # the record keeps the path as it is


def test_help_says_what_the_result_means_and_does_not_mean(capsys: Any) -> None:
    with pytest.raises(SystemExit) as exc:
        context.main(["sun", "--help"])
    assert exc.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    for part in (
        "the observation is yours and no script checks it",
        "No mismatch is not support",
        "never decide",
        "at most 7 days",
        "Exit codes: 2",
        "No network",
    ):
        assert part in text, part


# --- the model refuses a record that contradicts itself  ------


def test_a_record_must_be_consistent_with_itself(run: RunDir, capsys: Any) -> None:
    assert sun_cli(run, capsys)[0] == 0
    good = load(run).result.model_dump(mode="json")
    SunResult.model_validate(good)
    edits: list[dict[str, Any]] = [
        {"rules": [{**good["rules"][0], "mismatch": False}]},
        {"rules": [{**good["rules"][0], "threshold_deg": -20.0}]},
        {"rules": [{**good["rules"][0], "extreme_deg": -50.0}]},
        {"rules": []},
        {"observations": ["direct-sunlight", "direct-sunlight"]},
        {"observations": ["sunny"]},
        {"interval": {**good["interval"], "end": "2025-07-16T20:30:00Z"}},
        {"interval": {**good["interval"], "step_s": 3600}},
        {"place": {**good["place"], "lat": 0.0}},
        {"elevation": {**good["elevation"], "min_deg": 10.0}},
        {"check": "weather"},
        {"shadow_azimuth_deg": 400.0},
    ]
    for edit in edits:
        with pytest.raises(ValidationError):
            SunResult.model_validate({**good, **edit})
