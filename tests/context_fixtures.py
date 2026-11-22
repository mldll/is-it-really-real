"""Shared set-up of the `context.py` tests: a run with claims, the crop of the sun check and
the Open-Meteo recordings (`tests/fixtures/http/openmeteo/`, recorded live on 2026-11-15 from
`archive-api.open-meteo.com`, task M5-01; data by Open-Meteo.com, CC BY 4.0).

| Recording | Claimed time (UTC) | Claimed place |
|---|---|---|
| Valencia, the 2024 flood day | 2024-10-29 00:00 to 23:00 | 39.47, -0.38 |
| Madrid, a snowy day (Filomena) | 2021-01-09 00:00 to 23:00 | 40.42, -3.70 |
| Seville, a dry afternoon | 2023-07-10 12:00 to 15:00 | 37.39, -5.98 |
| a refusal (HTTP 400, a date in the future) | 2035-06-01 12:00 | 39.47, -0.38 |
"""

import json
from pathlib import Path
from typing import Any

import board
import context
import pytest
from irr_common.cli import run_main
from irr_common.rundir import RunDir

from tests.test_gates_intake import write_plain_intake

RECORDINGS = Path(__file__).resolve().parent / "fixtures" / "http" / "openmeteo"
VALENCIA_TIME = {"start": "2024-10-29T00:00Z", "end": "2024-10-29T23:00Z"}
VALENCIA_PLACE = {"lat": 39.47, "lon": -0.38, "radius_m": 5000.0}
MADRID_TIME = {"start": "2021-01-09T00:00Z", "end": "2021-01-09T23:00Z"}
MADRID_PLACE = {"lat": 40.42, "lon": -3.70, "radius_m": 5000.0}
SEVILLE_TIME = {"start": "2023-07-10T12:00Z", "end": "2023-07-10T15:00Z"}
SEVILLE_PLACE = {"lat": 37.39, "lon": -5.98, "radius_m": 5000.0}
FUTURE_TIME = {"start": "2035-06-01T12:00Z", "end": "2035-06-01T12:00Z"}


def run_cli(module: Any, argv: list[str], capsys: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(module.main, argv)
    out, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, out, err


def add_claim(run: RunDir, capsys: Any, kind: str, text: str, value: Any = None) -> str:
    argv = ["claim", "add", "--run", str(run.path), "--kind", kind, "--text", text]
    if value is not None:
        argv += ["--value", json.dumps(value)]
    code, out, err = run_cli(board, argv, capsys)
    assert code == 0, err
    return out.split()[0].rstrip(":")


def make_run(
    tmp_path: Path,
    capsys: Any,
    time: Any = VALENCIA_TIME,
    place: Any = VALENCIA_PLACE,
    name: str = "20260101T000000Z-0000000a",
) -> RunDir:
    """A run with C1 (time), C2 (place) and C3 (event), its subject measured by a plain intake
    record (every subject file is measured, ADR-0028 Q3 (b) 1, M6-09)."""

    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir(exist_ok=True)
    subject.write_bytes(b"fake jpeg bytes")
    target = tmp_path / "runs" / name
    code, _, err = run_cli(
        board,
        ["init", "--run", str(target), "--subject", str(subject), "--context", "A flood in X"],
        capsys,
    )
    assert code == 0, err
    run = RunDir.open(target)
    add_claim(run, capsys, "time", "The picture was taken at the stated time.", time)
    add_claim(run, capsys, "place", "The picture was taken at the stated place.", place)
    add_claim(run, capsys, "event", "The picture shows the flood in X.")
    write_plain_intake(run)
    return run


def weather_cli(run: RunDir, capsys: Any, *extra: str) -> tuple[int, str, str]:
    argv = ["weather", "--run", str(run.path), "--time", "C1", "--place", "C2", *extra]
    return run_cli(context, argv, capsys)


def record_path(run: RunDir) -> str:
    """The run-relative path of the run's only weather record."""
    (path,) = sorted((run.path / "context").glob("weather-*.json"))
    return path.relative_to(run.path).as_posix()


# --- `context.py sun` (M5-02) ------------------------------------------------------------------

KYIV_PLACE = {"lat": 50.45, "lon": 30.52, "radius_m": 5000.0}
KYIV_NIGHT = {"start": "2025-07-15T20:30Z", "end": "2025-07-15T20:30Z"}  # 23:30 local
KYIV_MORNING = {"start": "2025-07-15T09:00Z", "end": "2025-07-15T09:00Z"}
CROP = "crops/street.png"


def make_crop(run: RunDir, rel: str = CROP, shade: int = 90) -> str:
    """A small picture at `rel` in the run, as an agent's crop of the subject."""
    from PIL import Image

    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (24, 16), (shade, shade, 120)).save(path)
    return rel


def sun_cli(run: RunDir, capsys: Any, *extra: str, shows: tuple[str, ...] = ("direct-sunlight",),
            crop: str = CROP) -> tuple[int, str, str]:  # fmt: skip
    argv = ["sun", "--run", str(run.path), "--time", "C1", "--place", "C2", "--crop", crop]
    for word in shows:
        argv += ["--shows", word]
    return run_cli(context, [*argv, *extra], capsys)


def sun_record_path(run: RunDir) -> str:
    """The run-relative path of the run's only sun record."""
    (path,) = sorted((run.path / "context").glob("sun-*.json"))
    return path.relative_to(run.path).as_posix()
