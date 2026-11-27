"""Tests for task M6-24 (ADR-0030 sections 13 and 14): intake records of the board's subject
files (B-247), the AI side of every reading of the cited file (B-248), the conflict note of a
spared contradiction (B-249), the reason of a pair against `NEAR_LIMIT_HOLD` (B-251) and the
refusal hint that names a failed credited row (B-252).

Boards are built as in `tests/adversarial/test_board_m6_22_attacks.py` (the intake records) and
`tests/test_board_traced_hold.py` (the timelines), whose helpers are reused.
"""

from pathlib import Path
from typing import Any

import pytest
from irr_common.board_store import load_board
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_06_attacks import add, make_run
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.adversarial.test_board_m6_22_attacks import (
    ADD_INTAKE,
    AFTER,
    kept,
    weak_earlier_copy,
)
from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import (
    AI,
    act,
    declaration,
    manifest,
    record,
    result,
    store,
)
from tests.test_m6_20_strength import DAY
from tests.test_m6_22_clamps import captured


def _two_readings(tmp_path: Path, media: MediaFixtures, second: dict[str, Any] | None) -> RunDir:
    """A run whose cited reading `intake/intake.json` is a clean signed capture of the next day,
    beside a second latest reading `intake/second.json` of the same file (`second`, a record
    of the subject file, or none)."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    clean = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(clean), schema="irr.intake/1")
    if second is not None:
        write_test_output(run, "intake/second.json",
                          result({**second, "path": subject.path, "sha256": subject.sha256}),
                          schema="irr.intake/1")  # fmt: skip
    return run


def _second(kind: str) -> dict[str, Any]:
    """A second reading of the subject file that shows `kind` on the AI side, or is clean."""
    if kind == "C2PA_AI":
        return record(store("Trusted", manifest("urn:ai", act(dst=AI))))
    if kind == "META_AI":
        return record(store("Trusted", captured(AFTER)), [declaration()])
    if kind == "no-exiftool":
        clean = record(store("Trusted", captured(AFTER)))
        return {**clean, "metadata": {**clean["metadata"], "extractor": "pillow"}}
    return record(store("Trusted", captured(AFTER)))


# --- B-248: every latest reading of the cited file ---------------------------------------------


@pytest.mark.parametrize("kind", ["C2PA_AI", "META_AI", "no-exiftool"])
def test_an_ai_side_in_another_reading_clamps_the_contradiction(
    tmp_path: Path, media: MediaFixtures, kind: str
) -> None:
    """AC2: a second latest reading of the cited file that shows `C2PA_AI` or `META_AI`, or was
    read without exiftool, makes the clean reading sign no value: the contradiction is clamped
    to 2 and a weak earlier copy does not give `OUT_OF_CONTEXT`."""
    run = _two_readings(tmp_path, media, _second(kind))
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is False
    weak_earlier_copy(run, media)
    assert run_verdict(run).verdict != "OUT_OF_CONTEXT"


def test_a_clean_second_reading_changes_nothing(tmp_path: Path, media: MediaFixtures) -> None:
    """AC2: a clean second reading of the same file keeps the contradiction at 20."""
    run = _two_readings(tmp_path, media, _second("clean"))
    assert kept(add(run, target="C1", direction="contradicts", **ADD_INTAKE)) is True


def test_a_later_ai_reading_makes_check_report_the_kept_item(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """AC2, `add` and `check` agree: a reading with an AI side added after the item was kept
    makes `check` report it (`STRENGTH_UNCLAMPED`), as for the other clamp inputs."""
    from irr_common.board_check import check_board

    run = _two_readings(tmp_path, media, None)
    assert kept(add(run, target="C1", direction="contradicts", **ADD_INTAKE)) is True
    [subject] = load_board(run).subject.files
    second = {**_second("META_AI"), "path": subject.path, "sha256": subject.sha256}
    write_test_output(run, "intake/second.json", result(second), schema="irr.intake/1")
    found, _ = check_board(load_board(run), run)
    assert any(v.code == "STRENGTH_UNCLAMPED" for v in found.violations), found.violations


def test_the_capture_tags_of_the_cited_reading_are_unchanged(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """B-248 changes only what signs a value: the clean reading cited for `H:authentic` still
    carries `C2PA_CAPTURE` beside an AI reading (which the conflict check reads uncited)."""
    run = _two_readings(tmp_path, media, _second("META_AI"))
    assert add(run, target="H:authentic", **ADD_INTAKE).gate_tags == ["C2PA_CAPTURE"]
