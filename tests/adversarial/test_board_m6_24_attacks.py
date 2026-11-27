"""Adversarial tests for task M6-24: intake records of the board's subject files (B-247), the
AI side of every reading of the cited file (B-248), the conflict note of a spared contradiction
(B-249), the reason of a pair against `NEAR_LIMIT_HOLD` (B-251) and the refusal hint naming a
failed credited row (B-252); ADR-0030 sections 13 (follow-ups) and 14, EVIDENCE-RULES section 3
clamp (2), section 7 (the intake bullets, the `TRACED_HOLD` row), 8.1 step 1 (the note format)
and invariant I9.

The evidence-auditor's attacks on the M6-24 change. A passing test is an attack that held
("Holds."); a failing test is an attack the rules forbid and the code allows (a bug); a strict
`xfail` is an attack that succeeds where the rules as written allow it, its reason an `[ARCH]`
question or a "rule gap" for the maintainer. Each docstring names the rule or invariant it
attacks.

The rules under attack:

- B-247 (section 7, ADR-0030 section 14.1): an intake record gives tags, and signs a value, only
  for a subject file of the board (`GateContext.subject_files`, fixed at `init`); the uncited
  reading of 8.1 step 1 passes None and keeps reading the envelope's inputs (its tags only lower).
- B-248 (section 3, ADR-0030 section 14.2): a record signs no value when any latest intake
  output's reading of the same file (path and sha256) shows `C2PA_AI`, `C2PA_AI_EDIT` or
  `META_AI`, or was read without exiftool or with the error note, and when a latest intake
  output cannot be read as recorded.
- B-249 (8.1 step 1): the note explains a spared contradiction it names as `C2PA_CAPTURE`.
- B-251 (8.1 step 1): a pair of `ORIGIN_TRACED` or `TRACED_HOLD` against `NEAR_LIMIT_HOLD` gets
  the hold's reason.
- B-252 (section 7, `TRACED_HOLD` row): a refused citation of `/result/earliest` with no earliest
  copy names in its hint the rows showing `TRACED_HOLD`.

Intake boards are built as in `tests/adversarial/test_board_m6_22_attacks.py`, timelines as in
`tests/test_board_uncited_timelines.py`; their helpers are reused.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.board_model import Subject
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_06_attacks import add, make_run
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.adversarial.test_board_m6_22_attacks import (
    ADD_INTAKE,
    AFTER,
    INSIDE,
    kept,
    spared_beside_watermark,
    weak_earlier_copy,
)
from tests.conftest import replace_test_output, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_board_uncited_timelines import TEST_SCHEMA, tags_from_file
from tests.test_gates_intake import (
    AI,
    CAPTURE,
    COMPOSITE,
    act,
    declaration,
    manifest,
    record,
    result,
    store,
)
from tests.test_m6_20_strength import DAY
from tests.test_m6_22_clamps import captured

INTAKE_SCHEMA = "irr.intake/1"
SECOND = "intake/second.json"
OTHER_RUN = "20260101T000000Z-00000000"
EDITED = manifest("urn:active", act(dst=CAPTURE, when=AFTER), act("c2pa.edited", dst=COMPOSITE))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The `irr.test/1` predicate of `tests/test_board_uncited_timelines.py` (a record's `tags`)."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


def clean_run(tmp_path: Path, media: MediaFixtures) -> tuple[RunDir, InputRef]:
    """A run of `media.camera` with the day claim C1 whose one intake reading
    (`intake/intake.json`) is a clean `Trusted` capture signed the day after the claim."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    clean = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(clean), schema=INTAKE_SCHEMA)
    return run, subject


def ai_side(kind: str, path: str, sha256: str) -> dict[str, Any]:
    """A reading of the file at (`path`, `sha256`) that shows `kind` on the AI side."""
    if kind == "C2PA_AI_EDIT":
        return record(store("Trusted", EDITED), path=path, sha256=sha256)
    if kind == "C2PA_AI":
        return record(store("Trusted", manifest("urn:ai", act(dst=AI))), path=path, sha256=sha256)
    if kind == "error-note":
        clean = record(store("Trusted", captured(AFTER)), path=path, sha256=sha256)
        notes = ["exiftool reported an error reading the file; tags may be incomplete"]
        return {**clean, "metadata": {**clean["metadata"], "notes": notes}}
    if kind == "no-exiftool":
        clean = record(store("Trusted", captured(AFTER)), path=path, sha256=sha256)
        return {**clean, "metadata": {**clean["metadata"], "extractor": "pillow"}}
    assert kind == "META_AI", kind
    return record(store("Trusted", captured(AFTER)), [declaration()], path=path, sha256=sha256)


def contradiction_and_verdict(run: RunDir, media: MediaFixtures) -> tuple[bool, str]:
    """(whether a `c2pa` item citing the clean reading against C1 keeps 20, the verdict with a
    weak earlier copy at 1.5 beside it)."""
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    weak_earlier_copy(run, media)
    return kept(against), run_verdict(run).verdict


def other_input(run: RunDir, media: MediaFixtures) -> InputRef:
    return run.copy_input(media.recompressed)


# === B-248: every latest reading of the cited file (EVIDENCE-RULES section 3, ADR-0030 14.2) ===


@pytest.mark.parametrize("kind", ["C2PA_AI_EDIT", "C2PA_AI", "META_AI", "error-note", "no-exiftool"])
def test_holds_every_ai_side_of_a_second_reading_stops_out_of_context(
    tmp_path: Path, media: MediaFixtures, kind: str
) -> None:
    """Section 3, clamp (2) and ADR-0030 section 14.2: a second latest reading of the cited file
    (same path and sha256) showing `C2PA_AI_EDIT` (no conflict pair: only the clamp stops it),
    `C2PA_AI`, `META_AI`, the exiftool error note or another extractor makes the clean reading
    sign no value. Holds: clamped, and no `OUT_OF_CONTEXT`."""
    run, subject = clean_run(tmp_path, media)
    write_test_output(run, SECOND, result(ai_side(kind, subject.path, subject.sha256)),
                      schema=INTAKE_SCHEMA)  # fmt: skip
    held, verdict = contradiction_and_verdict(run, media)
    assert (held, verdict != "OUT_OF_CONTEXT") == (False, True)


def test_holds_a_hand_reordered_files_list_does_not_hide_the_reading(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """ADR-0030 section 14.2: the check reads every record of every latest intake output, not
    the one at the cited index. The second output lists another `input/` file first and the
    subject's generative-edit reading at `/result/files/1`. Holds: clamped."""
    run, subject = clean_run(tmp_path, media)
    other = other_input(run, media)
    first = record(path=other.path, sha256=other.sha256)
    edit = ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)
    write_test_output(run, SECOND, result(first, edit), inputs=[other, subject],
                      schema=INTAKE_SCHEMA)  # fmt: skip
    assert contradiction_and_verdict(run, media)[0] is False


def test_holds_a_reading_named_for_another_run_still_withholds(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """ADR-0030 section 14.2 and 8.1 step 1 ("a record that is not a traced output counts too,
    since its tags can only lower a verdict"): a latest intake output of this run's ledger whose
    envelope names another run still shows the AI side. Holds: clamped."""
    run, subject = clean_run(tmp_path, media)
    write_test_output(run, SECOND, result(ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)),
                      schema=INTAKE_SCHEMA, run_id=OTHER_RUN)  # fmt: skip
    assert contradiction_and_verdict(run, media)[0] is False


def test_holds_a_later_reading_with_an_ai_side_stops_the_verdict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """ADR-0030 section 14.2, `add` and `check` agree: a kept contradiction, then a generative
    edit reading recorded after it. Holds: `check` reports `STRENGTH_UNCLAMPED` (no verdict)."""
    run, subject = clean_run(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is True
    weak_earlier_copy(run, media)
    write_test_output(run, SECOND, result(ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)),
                      schema=INTAKE_SCHEMA)  # fmt: skip
    found, _ = check_board(load_board(run), run)
    assert "STRENGTH_UNCLAMPED" in [v.code for v in found.violations]


def test_holds_a_superseded_ai_reading_withholds_nothing(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Section 3 reads the latest intake outputs only (ADR-0030 section 14.2, as 8.1 step 1:
    "only the latest ledger line of each path counts"). A generative-edit reading at
    `intake/second.json` replaced by a clean one changes nothing: the contradiction keeps 20
    (no change to a verdict where the new rule does not apply)."""
    run, subject = clean_run(tmp_path, media)
    write_test_output(run, SECOND, result(ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)),
                      schema=INTAKE_SCHEMA)  # fmt: skip
    clean = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, SECOND, result(clean), schema=INTAKE_SCHEMA)
    assert contradiction_and_verdict(run, media) == (True, "OUT_OF_CONTEXT")


def test_holds_an_ai_reading_of_another_file_withholds_nothing(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """ADR-0030 section 14.2 reads the readings "of that subject file": a generative edit of
    another `input/` file (not a subject file) in a second output does not clamp the
    contradiction (no change where the rule does not apply; `C2PA_AI_EDIT` forms no pair)."""
    run, subject = clean_run(tmp_path, media)
    other = other_input(run, media)
    edit = ai_side("C2PA_AI_EDIT", other.path, other.sha256)
    write_test_output(run, SECOND, result(edit), inputs=[subject, other], schema=INTAKE_SCHEMA)
    assert contradiction_and_verdict(run, media) == (True, "OUT_OF_CONTEXT")


def test_holds_a_changed_output_of_another_schema_withholds_nothing(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Section 3: "a latest intake output that cannot be read as recorded signs nothing"; an
    output of another schema whose bytes changed is no intake output. Holds: kept at 20."""
    run, _ = clean_run(tmp_path, media)
    write_test_output(run, "out/other.json", {"tags": []})
    (run.path / "out" / "other.json").write_text("{}", encoding="utf-8")
    assert kept(add(run, target="C1", direction="contradicts", **ADD_INTAKE)) is True


def _break(run: RunDir, how: str) -> None:
    """Make the recorded `intake/second.json` unreadable as recorded."""
    path = run.path / SECOND
    if how == "changed":
        path.write_bytes(path.read_bytes() + b" ")
    elif how == "missing":
        path.unlink()
    elif how == "hard-link":
        os.link(path, run.path / "intake" / "link.json")
    else:
        assert how == "symlink", how
        target = run.path / "intake" / "target.json"
        target.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(target)


@pytest.mark.parametrize("how", ["changed", "missing", "hard-link", "symlink"])
def test_holds_an_unreadable_latest_intake_output_clamps(
    tmp_path: Path, media: MediaFixtures, how: str
) -> None:
    """Section 3 (ADR-0030 section 14.2): "a latest intake output that cannot be read as recorded
    signs nothing". A clean second reading changed on disk, deleted, given a second hard link or
    replaced by a symlink: the contradiction is clamped, and the verdict is no `OUT_OF_CONTEXT`
    (the unreadable output is also a predicate error of 8.1 step 1)."""
    run, subject = clean_run(tmp_path, media)
    clean = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, SECOND, result(clean), schema=INTAKE_SCHEMA)
    _break(run, how)
    held, verdict = contradiction_and_verdict(run, media)
    assert (held, verdict != "OUT_OF_CONTEXT") == (False, True)


def test_holds_a_reading_replaced_by_another_schema_gives_no_out_of_context(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """8.1 step 1: "a path whose ... output was replaced by an output of another schema" is a
    predicate error. A generative-edit reading at `intake/second.json` replaced by an
    `irr.test/1` output is no latest intake output for section 3, but the verdict stays
    withheld. Holds: no `OUT_OF_CONTEXT`."""
    run, subject = clean_run(tmp_path, media)
    write_test_output(run, SECOND, result(ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)),
                      schema=INTAKE_SCHEMA)  # fmt: skip
    replace_test_output(run, SECOND, {"tags": []})
    assert contradiction_and_verdict(run, media)[1] != "OUT_OF_CONTEXT"


@pytest.mark.parametrize("kind", ["C2PA_AI_EDIT", "no-exiftool"])
@pytest.mark.parametrize("spelling", ["dot-segment", "other-name"])
def test_a_reading_of_the_same_bytes_under_another_path_still_withholds(
    tmp_path: Path, media: MediaFixtures, kind: str, spelling: str
) -> None:
    """ADR-0030 section 14.2 ("one file is one subject, whichever reading is cited") against
    section 3's "(path and sha256)". The second output reads the subject's bytes (its sha256)
    under `input/./<name>` (the same file on disk) or `input/<other>.jpg`, both listed among its
    inputs beside the subject, and records a generative edit or no exiftool. `_other_readings_
    clean` compares the path string, so the clean reading keeps 20 and gives `OUT_OF_CONTEXT`,
    while 8.1 step 1 (`subject_files` None) reads that same record's `C2PA_AI_EDIT` as the
    subject's to withhold `AUTHENTIC`."""
    run, subject = clean_run(tmp_path, media)
    name = subject.path.removeprefix("input/")
    path = f"input/./{name}" if spelling == "dot-segment" else "input/same-bytes.jpg"
    if spelling == "other-name":
        (run.path / path).write_bytes((run.path / subject.path).read_bytes())
    alias = InputRef(path=path, sha256=subject.sha256)
    write_test_output(run, SECOND, result(ai_side(kind, path, subject.sha256)),
                      inputs=[subject, alias], schema=INTAKE_SCHEMA)  # fmt: skip
    held, verdict = contradiction_and_verdict(run, media)
    assert held is False or verdict != "OUT_OF_CONTEXT"


@pytest.mark.parametrize("unread", ["other-tables", "not-among-inputs"])
def test_a_reading_the_predicate_does_not_read_still_withholds(
    tmp_path: Path, media: MediaFixtures, unread: str
) -> None:
    """ADR-0030 section 14.2 reads "every latest intake output of the run's readings of that
    subject file". A latest reading of the subject (same path and sha256) that records a
    generative edit but was measured with another trust list, or whose envelope does not list
    the file among its inputs, gives no tags (section 7), so it withholds nothing
    (`_other_readings_clean`'s docstring says so deliberately): the clean reading keeps 20 and
    gives `OUT_OF_CONTEXT`. Its AI side is unknown under the installed tables, not absent."""
    run, subject = clean_run(tmp_path, media)
    edit = ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)
    if unread == "other-tables":
        out = result(edit, tools={"trust_list_sha256": "0" * 64})
        write_test_output(run, SECOND, out, schema=INTAKE_SCHEMA)
    else:
        write_test_output(run, SECOND, result(edit), inputs=[], schema=INTAKE_SCHEMA)
    held, verdict = contradiction_and_verdict(run, media)
    assert held is False or verdict != "OUT_OF_CONTEXT"


@pytest.mark.parametrize("second", ["signs-the-claimed-day", "no-c2pa", "untrusted"])
def test_a_second_reading_without_the_signed_value_still_withholds(
    tmp_path: Path, media: MediaFixtures, second: str
) -> None:
    """Section 3 as worded: a record signs a value when the cited file "would carry
    `C2PA_CAPTURE` for `H:authentic`, carries none of ..., and was read with exiftool without an
    error ..., and so does every other latest intake output's reading of the same file". A
    second reading of the same file whose store signs the claimed day (it would support C1), or
    has no C2PA store, or is not `Trusted`, carries no `C2PA_CAPTURE` outside the claim; the
    code checks only the AI side and exiftool of other readings (ADR-0030 section 14.2's
    wording), so the clean reading keeps 20 and gives `OUT_OF_CONTEXT`."""
    run, subject = clean_run(tmp_path, media)
    stores = {
        "signs-the-claimed-day": store("Trusted", captured(INSIDE)),
        "no-c2pa": None,
        "untrusted": store("Valid", captured(AFTER)),
    }
    other = record(stores[second], path=subject.path, sha256=subject.sha256)
    write_test_output(run, SECOND, result(other), schema=INTAKE_SCHEMA)
    held, verdict = contradiction_and_verdict(run, media)
    assert held is False or verdict != "OUT_OF_CONTEXT"


def test_zz_probe(tmp_path: Path, media: MediaFixtures) -> None:
    run, subject = clean_run(tmp_path, media)
    edit = ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)
    out = result(edit, tools={"trust_list_sha256": "0" * 64})
    write_test_output(run, SECOND, out, schema=INTAKE_SCHEMA)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    print("kept", kept(against))
    weak_earlier_copy(run, media)
    found, tags = check_board(load_board(run), run)
    print(found.predicate_errors, [v.code for v in found.violations])
    print(run_verdict(run))
    raise AssertionError
