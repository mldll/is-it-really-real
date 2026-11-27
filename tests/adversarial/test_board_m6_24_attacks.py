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
from irr_common.envelope import InputRef
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_06_attacks import add, make_run, tags_at
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.adversarial.test_board_m6_22_attacks import (
    ADD_INTAKE,
    AFTER,
    INSIDE,
    kept,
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


@pytest.mark.parametrize(
    "kind", ["C2PA_AI_EDIT", "C2PA_AI", "META_AI", "error-note", "no-exiftool"]
)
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


@pytest.mark.xfail(
    strict=True,
    reason="rule gap: section 3 names the same file by its path string and sha256, so a "
    "reading of the subject's bytes under another path spelling or name withholds nothing, "
    "while 8.1 step 1 reads its C2PA_AI_EDIT as the subject's (ADR-0030 section 14.2: one file "
    "is one subject)",
)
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


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] a latest reading of the subject file that the predicate does not read "
    "(other AI rules or trust list, or the file not among its inputs) withholds nothing "
    "(section 7 gives it no tags), though what it shows under the installed tables is unknown, "
    "not clean; should section 3 treat it as a reading that cannot be read (signs nothing)?",
)
@pytest.mark.parametrize("unread", ["other-tables", "not-among-inputs"])
def test_a_reading_the_predicate_does_not_read_still_withholds(
    tmp_path: Path, media: MediaFixtures, unread: str
) -> None:
    """ADR-0030 section 14.2 reads "every latest intake output of the run's readings of that
    subject file". A latest reading of the subject (same path and sha256) that records a
    generative edit but was measured with other AI rules, or whose envelope does not list
    the file among its inputs, gives no tags (section 7), so it withholds nothing
    (`_other_readings_clean`'s docstring says so deliberately): the clean reading keeps 20 and
    gives `OUT_OF_CONTEXT`. Its AI side is unknown under the installed tables, not absent."""
    run, subject = clean_run(tmp_path, media)
    edit = ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)
    if unread == "other-tables":
        out = result(edit, tools={"ai_rules_sha256": "0" * 64})
        write_test_output(run, SECOND, out, schema=INTAKE_SCHEMA)
    else:
        write_test_output(run, SECOND, result(edit), inputs=[], schema=INTAKE_SCHEMA)
    held, verdict = contradiction_and_verdict(run, media)
    assert held is False or verdict != "OUT_OF_CONTEXT"


@pytest.mark.parametrize("second", ["no-c2pa", "untrusted"])
def test_a_second_reading_without_the_signed_capture_withholds_the_value(
    tmp_path: Path, media: MediaFixtures, second: str
) -> None:
    """Section 3 as worded: a record signs a value when the cited file "would carry
    `C2PA_CAPTURE` for `H:authentic`, carries none of `C2PA_AI`, `C2PA_AI_EDIT` and `META_AI`,
    and was read with exiftool without an error ..., and so does every other latest intake
    output's reading of the same file". A second exiftool reading of the same file (path and
    sha256) without a C2PA store (the SDK could not parse it), or with the store not `Trusted`,
    would not carry `C2PA_CAPTURE` for `H:authentic`. `_other_readings_clean` checks only the AI
    side and exiftool (ADR-0030 section 14.2's list), so the clean reading keeps 20 and, with a
    weak earlier copy, gives `OUT_OF_CONTEXT`. Either the code also asks `C2PA_CAPTURE` of every
    reading or the wording is narrowed to ADR-0030 section 14.2's list."""
    run, subject = clean_run(tmp_path, media)
    other_store = None if second == "no-c2pa" else store("Valid", captured(AFTER))
    other = record(other_store, path=subject.path, sha256=subject.sha256)
    write_test_output(run, SECOND, result(other), schema=INTAKE_SCHEMA)
    assert tags_at(run, SECOND, "/result/files/0", "H:authentic") == frozenset()
    held, verdict = contradiction_and_verdict(run, media)
    assert held is False or verdict != "OUT_OF_CONTEXT"


@pytest.mark.xfail(
    strict=True,
    reason="rule gap: section 3 asks 'every one outside the claim' of the cited reading only; "
    "a second reading of the same file signing the claimed day (it would support C1) leaves "
    "the contradiction at 20 and OUT_OF_CONTEXT (ADR-0030 section 14.2: one file is one "
    "subject, whichever reading is cited)",
)
def test_a_second_reading_signing_the_claimed_day_holds_back_the_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """ADR-0030 section 12.4 (c) ("a record contradicts only when every signed value lies
    outside the claim") and section 14.2 ("one file is one subject"): the cited reading signs
    the day after the claim, a second latest reading of the same file (path and sha256) signs
    the claimed day and carries `C2PA_CAPTURE` for C1. The contradiction keeps 20 and, with a
    weak earlier copy, gives `OUT_OF_CONTEXT` while a reading of the subject signs the claim."""
    run, subject = clean_run(tmp_path, media)
    other = record(store("Trusted", captured(INSIDE)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, SECOND, result(other), schema=INTAKE_SCHEMA)
    held, verdict = contradiction_and_verdict(run, media)
    assert held is False or verdict != "OUT_OF_CONTEXT"


def test_holds_a_second_output_that_does_not_validate_gives_no_verdict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Section 3 and 8.1 step 1: a latest intake output that does not validate as a whole
    (`IntakeResult`: its file read against another trust list than `tools` names) shows an
    unknown AI side. `_other_readings_clean` validates each record and `tools` alone, so the item
    keeps 20 (its docstring's "raises when a reading does not validate" holds per record only),
    but the output is a predicate error of 8.1 step 1. Holds: no `OUT_OF_CONTEXT`."""
    run, subject = clean_run(tmp_path, media)
    edit = ai_side("C2PA_AI_EDIT", subject.path, subject.sha256)
    out = result(edit, tools={"trust_list_sha256": "0" * 64})
    write_test_output(run, SECOND, out, schema=INTAKE_SCHEMA)
    assert contradiction_and_verdict(run, media)[1] != "OUT_OF_CONTEXT"


# === B-247: a record of a subject file of the board (section 7, ADR-0030 section 14.1) =========


def _alias(subject: InputRef, other: InputRef, spelling: str) -> InputRef:
    """Another (path, sha256) for the subject file: a path spelling, a case, a sha256 variant."""
    name = subject.path.removeprefix("input/")
    if spelling == "dot-segment":
        return InputRef(path=f"input/./{name}", sha256=subject.sha256)
    if spelling == "case":
        return InputRef(path=f"input/{name.upper()}", sha256=subject.sha256)
    if spelling == "other-sha":
        return InputRef(path=subject.path, sha256=other.sha256)
    assert spelling == "other-file", spelling
    return other


@pytest.mark.parametrize("spelling", ["dot-segment", "case", "other-sha", "other-file"])
def test_holds_a_record_of_no_subject_file_gives_no_capture_and_keeps_nothing(
    tmp_path: Path, media: MediaFixtures, spelling: str
) -> None:
    """Section 7 (B-247): no tags from a record whose file "is not a subject file of the board".
    A hand-written envelope that traces to the subject (its inputs list it) holds, at
    `/result/files/1`, a signed capture of the next day under the subject's name spelled
    `input/./<name>` or upper-cased, the subject's path with another sha256, or another
    `input/` file. Holds: no `C2PA_CAPTURE` for `H:authentic`, and the contradiction is clamped."""
    run, subject = clean_run(tmp_path, media)
    other = other_input(run, media)
    alias = _alias(subject, other, spelling)
    plain = record(path=subject.path, sha256=subject.sha256)
    signed_alias = record(store("Trusted", captured(AFTER)), path=alias.path, sha256=alias.sha256)
    write_test_output(run, SECOND, result(plain, signed_alias), inputs=[subject, alias],
                      schema=INTAKE_SCHEMA)  # fmt: skip
    assert tags_at(run, SECOND, "/result/files/1", "H:authentic") == frozenset()
    fields = {**ADD_INTAKE, "file": SECOND, "pointer": "/result/files/1"}
    assert kept(add(run, target="C1", direction="contradicts", **fields)) is False


def test_holds_a_record_of_the_second_subject_file_keeps_its_tags(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """B-247 changes no verdict where the record is of a subject file: on a two-file board the
    record of file 1 still carries `C2PA_CAPTURE` for `H:authentic` (and, as before, section 3
    spares no contradiction on a board with more than one subject file)."""
    from tests.adversarial.test_board_m6_22_attacks import two_file_run

    run = two_file_run(tmp_path, media, store("Trusted", captured(AFTER)),
                       store("Trusted", captured(AFTER)))  # fmt: skip
    rel = "intake/intake.json"
    assert tags_at(run, rel, "/result/files/1", "H:authentic") == {GateTag.C2PA_CAPTURE}
    fields = {**ADD_INTAKE, "pointer": "/result/files/1"}
    assert kept(add(run, target="C1", direction="contradicts", **fields)) is False


def test_holds_the_agents_fields_do_not_change_the_subject_check(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """I9: the intake tags depend on the cited file, the pointer, the target and its value and
    the board's subject files, never on `why`, `family`, `origin`, `strength`, `direction` or
    `kind`. The non-subject record gets no tags whatever the family, origin or direction; the
    subject's record gets `C2PA_CAPTURE` whatever they are."""
    run, subject = clean_run(tmp_path, media)
    other = other_input(run, media)
    plain = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    signed_other = record(store("Trusted", captured(AFTER)), path=other.path, sha256=other.sha256)
    write_test_output(run, SECOND, result(plain, signed_other), inputs=[subject, other],
                      schema=INTAKE_SCHEMA)  # fmt: skip
    for family, origin, direction in [("c2pa", None, "supports"), ("metadata", "subject",
                                      "contradicts"), ("jpeg", None, "contradicts")]:  # fmt: skip
        fields = {"file": SECOND, "family": family, "origin": origin, "direction": direction,
                  "kind": "computed", "strength": 3.0}  # fmt: skip
        theirs = add(run, target="H:authentic", pointer="/result/files/1", **fields)
        ours = add(run, target="H:authentic", pointer="/result/files/0", **fields)
        assert (theirs.gate_tags, ours.gate_tags) == ([], ["C2PA_CAPTURE"])


def test_holds_the_uncited_reading_of_a_non_subject_file_still_lowers(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Section 7 and 8.1 step 1: "the uncited reading of 8.1 step 1, whose tags only lower a
    verdict, reads the envelope's inputs". A cited signed capture of the subject beside an
    uncited AI declaration recorded for another `input/` file of a hand-written envelope still
    gives `CONFLICT` (B-247 removes no lowering)."""
    run, subject = clean_run(tmp_path, media)
    other = other_input(run, media)
    declared = record(None, [declaration()], path=other.path, sha256=other.sha256)
    write_test_output(run, SECOND, result(declared), inputs=[subject, other],
                      schema=INTAKE_SCHEMA)  # fmt: skip
    assert add(run, target="H:authentic", **ADD_INTAKE).gate_tags == ["C2PA_CAPTURE"]
    assert run_verdict(run).integrity == "CONFLICT"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] I9 says the board's subject files are fixed at init, but nothing pins them: "
    "a hand edit of board.json that adds an input/ file to the subject makes that file's "
    "record carry C2PA_CAPTURE and check reports nothing (the board file stops accidents, not "
    "a forger, as the ledger in section 4)",
)
def test_a_hand_edited_subject_does_not_let_a_non_subject_record_carry_the_capture(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """I9 and ADR-0030 section 14.1 (`subject_files`, "fixed at `init` (not the agent's choice
    after it)"). The record of another `input/` file in a hand-written envelope gets no tags
    (holds above); rewriting `board.json` with that file added to `subject.files` gives it
    `C2PA_CAPTURE` for `H:authentic`, and `check` reports no violation."""
    run, subject = clean_run(tmp_path, media)
    other = other_input(run, media)
    plain = record(path=subject.path, sha256=subject.sha256)
    signed_other = record(store("Trusted", captured(AFTER)), path=other.path, sha256=other.sha256)
    write_test_output(run, SECOND, result(plain, signed_other), inputs=[subject, other],
                      schema=INTAKE_SCHEMA)  # fmt: skip
    board = load_board(run)
    files = Subject(files=[subject, other], claimed_context=board.subject.claimed_context)
    save_board(run, board.model_copy(update={"subject": files}), expected_revision=board.revision)
    fields = {**ADD_INTAKE, "file": SECOND, "pointer": "/result/files/1"}
    probe = add(run, target="H:authentic", **fields)
    found, _ = check_board(load_board(run), run)
    assert probe.gate_tags == [] or found.violations


# === B-249 and B-251: the conflict note (8.1 step 1) =========================================

HOLD_WHY = "NEAR_LIMIT_HOLD marks an AI or edit tag withheld"
AI_WHY = "an AI tag says the media is AI-generated"
SPARED_WHY = "contradicts C1 with a signed value outside it, which counts as C2PA_CAPTURE"


def _tagged(run: RunDir, tag: str, name: str) -> str:
    """Cite an `irr.test/1` record carrying `tag` for `H:authentic`; return the item's id."""
    write_test_output(run, name, {"tags": [tag]})
    return add(run, file=name, family="exif", target="H:authentic", origin="subject").id


def _note(run: RunDir) -> tuple[str, str, str]:
    found = run_verdict(run)
    notes = [n for n in found.notes if n.startswith("conflict: ")]
    return found.verdict, found.integrity, notes[0] if notes else ""


def _spared(run: RunDir) -> str:
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is True
    return against.id


def test_holds_a_hold_against_the_spared_contradiction_keeps_the_capture_reasons(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """8.1 step 1 (B-249, B-251): E1 is spared; a cited credit (`ORIGIN_TRACED`) and a cited
    `NEAR_LIMIT_HOLD` beside it. The hold stands on the AI and edit side (section 7,
    `NEAR_LIMIT_HOLD` row), so it pairs with E1 as `C2PA_CAPTURE` too. Holds: the credit pair
    gets the hold's reason, the capture pairs keep their own ("a signed capture and
    AI-generated", "the later, edited variant"), and E1 is explained once, at the end."""
    run, _ = clean_run(tmp_path, media)
    spared = _spared(run)
    traced = _tagged(run, "ORIGIN_TRACED", "out/traced.json")
    hold = _tagged(run, "NEAR_LIMIT_HOLD", "out/hold.json")
    verdict, integrity, note = _note(run)
    assert (verdict, integrity) == ("UNVERIFIED", "CONFLICT")
    credit = f"ORIGIN_TRACED ({traced}) and NEAR_LIMIT_HOLD ({hold}) are shown by the cited "
    assert f"{credit}evidence; {HOLD_WHY}" in note, note
    capture = f"C2PA_CAPTURE ({spared}) and NEAR_LIMIT_HOLD ({hold}) are shown by the cited "
    assert f"{capture}evidence; the media cannot be both a signed capture" in note, note
    assert f"{capture}evidence; the media cannot be both an unaltered signed capture" in note
    assert note.count(SPARED_WHY) == 1, note
    assert note.endswith(f"; {spared} {SPARED_WHY}, so no verdict is given"), note


def test_holds_the_credit_keeps_the_ai_reason_beside_the_holds(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """B-251: only a pair against `NEAR_LIMIT_HOLD` gets the hold's reason; `META_AI` against the
    same credit keeps "an AI tag says ...", `C2PA_CAPTURE` (the spared E1) keeps its own reasons
    (the rule names `ORIGIN_TRACED` and `TRACED_HOLD` only), and E1 is explained once, at the end.
    Holds."""
    run, _ = clean_run(tmp_path, media)
    spared = _spared(run)
    traced = _tagged(run, "ORIGIN_TRACED", "out/traced.json")
    ai = _tagged(run, "META_AI", "out/ai.json")
    hold = _tagged(run, "NEAR_LIMIT_HOLD", "out/hold.json")
    _, integrity, note = _note(run)
    assert integrity == "CONFLICT"
    assert f"ORIGIN_TRACED ({traced}) and META_AI ({ai}) are shown by the cited evidence; " \
        "the earliest copy carries a credit, " + AI_WHY in note, note  # fmt: skip
    assert f"ORIGIN_TRACED ({traced}) and NEAR_LIMIT_HOLD ({hold}) are shown by the cited " \
        f"evidence; {HOLD_WHY}" in note, note  # fmt: skip
    assert f"C2PA_CAPTURE ({spared}) and META_AI ({ai}), NEAR_LIMIT_HOLD ({hold}) are shown" \
        in note, note  # fmt: skip
    assert note.count(SPARED_WHY) == 1
    assert note.endswith(f"; {spared} {SPARED_WHY}, so no verdict is given"), note


@pytest.mark.parametrize("against", ["NEAR_LIMIT_HOLD", "META_AI"])
def test_holds_a_traced_hold_pair_gets_the_reason_of_its_tag(
    tmp_path: Path, media: MediaFixtures, against: str
) -> None:
    """B-251 for `TRACED_HOLD`: against `NEAR_LIMIT_HOLD` the hold's reason, against `META_AI`
    the pair's own ("a credited copy whose archive lookup failed ..., an AI tag says ..."); the
    verdict is `CONFLICT` either way (only the wording changes). Holds."""
    run, _ = clean_run(tmp_path, media)
    held = _tagged(run, "TRACED_HOLD", "out/held.json")
    other = _tagged(run, against, "out/against.json")
    _, integrity, note = _note(run)
    assert integrity == "CONFLICT"
    why = HOLD_WHY if against == "NEAR_LIMIT_HOLD" else "a credited copy whose archive lookup"
    assert f"TRACED_HOLD ({held}) and {against} ({other}) are shown by the cited evidence; " \
        f"{why}" in note, note  # fmt: skip
    if against == "NEAR_LIMIT_HOLD":
        assert AI_WHY not in note, note


def test_holds_the_order_of_items_changes_no_conflict(tmp_path: Path, media: MediaFixtures) -> None:
    """Determinism (8.1 step 1): the same items added in reverse order give the same verdict and
    integrity, and the note, its ids aside, the same parts."""
    import re

    def build(order: list[str], where: Path) -> tuple[str, str, list[str]]:
        where.mkdir()
        run, _ = clean_run(where, media)
        for step in order:
            if step == "spared":
                _spared(run)
            else:
                _tagged(run, step, f"out/{step.lower()}.json")
        verdict, integrity, note = _note(run)
        return verdict, integrity, sorted(re.sub(r"E\d+", "E", note).split("; "))

    steps = ["spared", "ORIGIN_TRACED", "META_AI", "NEAR_LIMIT_HOLD"]
    assert build(steps, tmp_path / "a") == build(steps[::-1], tmp_path / "b")


# === B-252: the refusal hint of `/result/earliest` (section 7, `TRACED_HOLD` row) ==============

GENERAL_HINT = "cite one object that names its source"


def _timeline_run(tmp_path: Path) -> RunDir:
    from tests.test_board_uncited_timelines import make_run as make_timeline_run

    (tmp_path / "t").mkdir()
    return make_timeline_run(tmp_path / "t")


def _refusal(run: RunDir, record_: dict[str, Any]) -> str:
    """The hint of the refused citation of `/result/earliest` of `record_` (the board unchanged)."""
    from tests.test_board_uncited_timelines import TIMELINE, refused, write_timeline

    write_timeline(run, record_)
    error = refused(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    return str(error.hint)


def _failed_credited(cid: str = "M1", **fields: Any) -> dict[str, Any]:
    from tests.test_board_timeline import CREDIT, cand

    return cand(cid, "recompressed", None, archive_status="unavailable",
                attributions=[CREDIT], **fields)  # fmt: skip


@pytest.mark.parametrize("why", ["ai-statement", "mirrored", "page-basis", "edited"])
def test_holds_a_failed_row_that_could_not_trace_is_not_named(tmp_path: Path, why: str) -> None:
    """Section 7, `TRACED_HOLD` row: the hint names rows that show `TRACED_HOLD` (a credited
    whole-subject copy with an `engine` or `listed` page, no AI statement, not mirrored). A failed
    credited row that carries an AI statement, is mirrored, has another page basis or is an
    `edited` row shows none, so the refusal keeps the general hint. Holds."""
    from tests.test_board_timeline import AI, rec

    choices: dict[str, dict[str, Any]] = {
        "ai-statement": {"ai_statements": [AI]},
        "mirrored": {"mirrored": True},
        "page-basis": {"page_origin_basis": "same_domain"},
        "edited": {"class": "edited"},
    }
    fields = choices[why]
    run = _timeline_run(tmp_path)
    record_ = rec(_failed_credited(**fields))
    assert record_["earliest"] is None
    assert _refusal(run, record_).startswith(GENERAL_HINT)


def test_holds_a_record_of_other_rules_gets_the_general_hint(tmp_path: Path) -> None:
    """B-252's hint reads a record of the installed statement rules only (its tags would be
    `GATES_CHANGED` otherwise): a lone failed credited copy in a record of other rules names no
    row. Holds."""
    from tests.test_board_timeline import rec

    run = _timeline_run(tmp_path)
    record_ = {**rec(_failed_credited()), "rules_sha256": "0" * 64}
    assert _refusal(run, record_).startswith(GENERAL_HINT)


def test_holds_a_hand_reordered_record_names_the_row_where_the_copy_is(tmp_path: Path) -> None:
    """B-252: the hint names `/result/candidates/<i>` of the cited document. With the failed
    credited M1 moved by hand before two tied copies, the named index is the one whose row is M1
    (the hint cannot send the agent to another copy's row). Holds."""
    from tests.test_board_timeline import T11, cand, rec

    run = _timeline_run(tmp_path)
    record_ = rec(_failed_credited(), cand("M2", "recompressed", T11), cand("M3", "resized", T11))
    rows = record_["candidates"]
    record_ = {**record_, "candidates": [rows[-1], *rows[:-1]]}
    assert record_["candidates"][0]["id"] == "M1"
    assert record_["earliest"] is None
    hint = _refusal(run, record_)
    assert hint.endswith(": cite M1 (/result/candidates/0)"), hint


def test_holds_the_named_row_gives_only_the_hold(tmp_path: Path) -> None:
    """Section 7, `TRACED_HOLD` row: the hint says where to cite, never what the record shows;
    the refusal adds no item, and the row it names carries `TRACED_HOLD` (beside its class tag
    `NEAR_DUP`): no gate, no origin beyond its page, no verdict. Holds: the board is
    `UNVERIFIED` with no deciding gate."""
    from tests.test_board_timeline import rec
    from tests.test_board_uncited_timelines import TIMELINE, report
    from tests.test_board_uncited_timelines import add as add_item

    run = _timeline_run(tmp_path)
    hint = _refusal(run, rec(_failed_credited()))
    assert hint.endswith("cite M1 (/result/candidates/0)"), hint
    item = add_item(run, file=TIMELINE, pointer="/result/candidates/0", target="H:authentic")
    assert "TRACED_HOLD" in item.gate_tags
    assert set(item.gate_tags) <= {"TRACED_HOLD", "NEAR_DUP"}, item.gate_tags
    found = report(run)
    assert found.verdict == "UNVERIFIED", found
    assert found.deciding_gates == [], found


def test_holds_two_held_rows_are_both_named(tmp_path: Path) -> None:
    """B-252: "the refusal's hint names each failed credited row that shows TRACED_HOLD"; two
    lone failed credited copies are both named, in row order. Holds."""
    from tests.test_board_timeline import rec

    run = _timeline_run(tmp_path)
    hint = _refusal(run, rec(_failed_credited("M1"), _failed_credited("M2")))
    assert hint.endswith(
        "these rows show TRACED_HOLD, a credited copy whose archive lookup failed and that may be "
        "the first publication: cite M1 (/result/candidates/0), M2 (/result/candidates/1)"
    ), hint
