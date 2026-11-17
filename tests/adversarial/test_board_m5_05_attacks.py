"""Adversarial tests for task M5-05 (ADR-0025 sections 1, 2 and 7; EVIDENCE-RULES sections 4,
8.1 step 1 "Every latest timeline of the run", 8.3 step 0, 9; invariants I14c and I17).

Each test is an attack that tries to obtain a verdict the two rules of M5-05 forbid:

(a) no `detector` item, of any family or file, has target `H:authentic` (`DETECTOR_TARGET` at
    add time and in `check`), so detector output cannot take a correct `AUTHENTIC` away;
(b) the conflict-side tags (`ORIGIN_AI`, `LOCAL_EDIT`, `NEAR_LIMIT_HOLD`) of every latest
    `irr.firstseen/1` ledger line of the run count in the conflict check, cited at that pointer,
    at another pointer or not at all; a latest record that is missing, changed, linked, invalid,
    replaced by another schema's output, or an unreadable ledger is a predicate error
    (`UNVERIFIED`); uncited tags never raise a verdict or satisfy a gate.

The docstring of each test names the rule. A plain test that passes is an attack that failed
("Holds"). A strict xfail with an `[ARCH]` reason is an attack that succeeds because the rules
as written allow it: closing it is a rule change for the maintainer. Stated gap, not attacked:
a newer `irr.firstseen/1` record at the same path supersedes the older one (a re-run of
`firstseen.py`).

Boards are built through the library API and `board.py`, as in
`tests/test_board_uncited_timelines.py`, whose fixtures and helpers are reused: the signed
capture is an `irr.test/1` output whose test predicate gives `C2PA_CAPTURE`; timelines are
`irr.firstseen/1` records evaluated by the production predicate.
"""

import hashlib
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board as board_cli
import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.board_model import Board, Evidence, Subject, TimeValue, add_claim
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import image_item
from tests.adversarial.test_board_m3_06_attacks import fetch_output
from tests.conftest import record_fetched_text, write_test_output
from tests.test_board_timeline import AI, CREDIT, T10, T11, cand, rec
from tests.test_board_uncited_timelines import (
    AI_RECORD,
    CLEAN_RECORD,
    EDIT_RECORD,
    PAGE,
    QUOTE,
    RUN_ID,
    SUBJECT_BYTES,
    TEST_SCHEMA,
    TIMELINE,
    add,
    checked,
    conflict_note,
    refused,
    report,
    signed_capture,
    tags_from_file,
    uncited_note,
    write_timeline,
)

C = GateTag
ROGUE_FAMILIES = ["ELA", "Noise", " ela", "ela ", "error-level", "c2pa", "firstseen", "weather",
                  "sun", "watermark", "ai-detector:", "AI-DETECTOR:x", "match"]  # fmt: skip


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The `irr.test/1` predicate of `tests/test_board_uncited_timelines.py`."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


def _make_run(tmp_path: Path, kind: str, value: TimeValue | None) -> RunDir:
    """A run of a synthetic subject with one claim C1 of `kind`."""
    path = tmp_path / RUN_ID
    path.mkdir()
    (path / "input").mkdir()
    (path / "input" / "subject.jpg").write_bytes(SUBJECT_BYTES)
    made = RunDir.open(path)
    subject = InputRef(path="input/subject.jpg", sha256=hashlib.sha256(SUBJECT_BYTES).hexdigest())
    context = UntrustedText(text="A flood")
    board = Board(mode="media", run_id=RUN_ID, revision=0,
                  subject=Subject(files=[subject], claimed_context=context))  # fmt: skip
    board, _ = add_claim(board, kind, f"A {kind} claim about the flood.", value)  # type: ignore[arg-type]
    save_board(made, board, expected_revision=0)
    return made


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A run with one event claim C1, as in `tests/test_board_uncited_timelines.py`."""
    return _make_run(tmp_path, "event", None)


@pytest.fixture
def time_run(tmp_path: Path) -> RunDir:
    """A run with one time claim C1 with a value (1 March 2026)."""
    value = TimeValue.model_validate(
        {"start": "2026-03-01T00:00:00Z", "end": "2026-03-01T23:59:59Z"}
    )
    return _make_run(tmp_path, "time", value)


def _pages(run: RunDir, target: str, strength: float = 10.0) -> None:
    """Two outside pages (distinct origins) for `target`: ln 100 >= T, no gate tag."""
    for host in ("a.example.org", "b.example.net"):
        url = f"https://{host}/{target.replace(':', '-')}"
        add(run, kind="read", quote=QUOTE, strength=strength, family=None, target=target,
            file=record_fetched_text(run, url, PAGE))  # fmt: skip


# --- (a) No detector item on H:authentic (ADR-0025 section 1, I17) ----------------------------


@pytest.mark.parametrize("family", ROGUE_FAMILIES)
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
@pytest.mark.parametrize("file", ["input/subject.jpg", "out/a.json"])
def test_no_family_spelling_gets_a_detector_item_onto_h_authentic(
    run: RunDir, family: str, direction: str, file: str
) -> None:
    """I17, ADR-0025 section 1 (Holds): a `detector` item with target `H:authentic` is refused
    at add time whatever the family's case, padding or kind of method (also the families of
    gate schemas, `c2pa`, `firstseen`, and context families), on the subject file or on an
    envelope; the board is unchanged."""
    write_test_output(run, "out/a.json", {"n": 1})
    err = refused(run, kind="detector", family=family, strength=3.0, file=file,
                  target="H:authentic", direction=direction, origin="subject")  # fmt: skip
    assert isinstance(err, BadInputError)
    assert int(err.code) == 2
    assert "H:authentic" in err.message or "family" in err.message, err.message


@pytest.mark.parametrize("missing", [False, True])
def test_an_older_board_with_a_detector_item_on_h_authentic_never_gives_a_verdict(
    run: RunDir, missing: bool
) -> None:
    """I17 in `check` (Holds): a board written before M5-05 with a renamed-family detector item
    contradicting a signed capture's `H:authentic` fails `check` (`DETECTOR_TARGET`), also when
    its cited file was deleted afterwards (then at least a violation), and `verdict` refuses."""
    signed_capture(run)
    write_test_output(run, "crops/ela-copy.json", {"n": 1})
    current = load_board(run)
    stored = Evidence.model_validate({
        "id": f"E{len(current.evidence) + 1}", "target": "H:authentic",
        "direction": "contradicts", "kind": "detector", "strength": 3.0,
        "file": "crops/ela-copy.json",
        "file_sha256": hashlib.sha256((run.path / "crops/ela-copy.json").read_bytes()).hexdigest(),
        "cited_schema": "irr.test/1", "origin": "subject", "family": "error-level", "why": "old",
    })  # fmt: skip
    save_board(run, current.model_copy(update={"evidence": [*current.evidence, stored]}),
               expected_revision=current.revision)  # fmt: skip
    if missing:
        (run.path / "crops/ela-copy.json").unlink()
    result, _ = check_board(load_board(run), run)
    assert result.violations
    if not missing:
        assert "DETECTOR_TARGET" in {i.code for i in result.violations}
    assert board_cli.main(["verdict", "--run", str(run.path)]) == 1


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ADR-0025 section 1 removes H:authentic from detector items only; the claims "
    "AUTHENTIC needs SUPPORTED stay open to them (section 4 narrows only the listed families and "
    "files, and a pixel-stats item on C1 is accepted by test), so two renamed forensic families "
    "contradicting a signed capture's time claim take AUTHENTIC away by the arithmetic of the "
    "ADR-0025 section 1 case (ln 20 - ln 5 = ln 4 < T)",
)
def test_renamed_forensic_families_cannot_take_authentic_away_through_the_time_claim(
    time_run: RunDir,
) -> None:
    """I17 / ADR-0021 section 3 ("detector output cannot take a correct AUTHENTIC away"): a
    signed capture supports `H:authentic` and its own signed time claim (C2PA_CAPTURE on both,
    strength 20, `AUTHENTIC`). The agent files its own error level analysis as `error-level`
    and a copy of the noise map outside `forensics/maps/` as `noise-map`, both contradicting
    the time claim C1 instead of `H:authentic`. Both are accepted; C1 drops to ln 4 < T and is
    no longer `SUPPORTED`, so the verdict is no longer `AUTHENTIC`."""
    run = time_run
    write_test_output(run, "out/c.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, family="c2pa", target="H:authentic", origin="subject")
    add(run, family="c2pa", target="C1", origin="subject")
    assert report(run).verdict == "AUTHENTIC"
    for name, family in (("ela", "error-level"), ("noise", "noise-map")):
        crop = run.path / "crops" / f"{name}.png"
        crop.parent.mkdir(exist_ok=True)
        crop.write_bytes(b"\x89PNG " + name.encode())
        add(run, kind="detector", family=family, strength=3.0, file=f"crops/{name}.png",
            target="C1", direction="contradicts", origin="subject")  # fmt: skip
    assert report(run).verdict == "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-156 names 'an observed item on a map' among the routes, but ADR-0025 "
    "section 1 keys on kind detector and section 2 keeps observed/inferred open on any target: "
    "an observed item on forensics/maps/ (detector output, cap 3) still contradicts H:authentic "
    "and takes AUTHENTIC from a signed capture (ln 20 - ln 3 < T)",
)
def test_an_observed_item_on_a_forensic_map_cannot_take_authentic_away(run: RunDir) -> None:
    """I17 / ADR-0021 section 3: detector output (a map under `forensics/maps/`) refiled as
    `observed` contradicting `H:authentic` of a signed capture. Accepted (origin `agent`, cap
    3), and `score(H:authentic)` = ln 20 - ln 3 < T: `AUTHENTIC` is lost."""
    signed_capture(run)
    mapped = run.path / "forensics" / "maps" / "ela.png"
    mapped.parent.mkdir(parents=True)
    mapped.write_bytes(b"\x89PNG ela map")
    add(run, kind="observed", family=None, strength=3.0, file="forensics/maps/ela.png",
        target="H:authentic", direction="contradicts")  # fmt: skip
    assert report(run).verdict == "AUTHENTIC"


# --- (b) Every latest timeline in the conflict check (ADR-0025 section 7, I14c) ---------------


@pytest.mark.parametrize(
    ("kind", "pointer", "target"),
    [("observed", None, "C1"), ("inferred", "/result/candidates/1", "H:authentic"),
     ("observed", "/result/candidates/0", "H:ai_generated")],
)  # fmt: skip
def test_citing_the_ai_timeline_weakly_elsewhere_never_hides_its_conflict(
    run: RunDir, kind: str, pointer: str | None, target: str
) -> None:
    """I14c (Holds): the AI timeline cited without a pointer, at a candidate, as `observed` or
    `inferred`, for a claim or a hypothesis: the uncited `ORIGIN_AI` at `/result/earliest`
    still conflicts with the signed capture."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    add(run, kind=kind, family=None, strength=2.0, file=TIMELINE, pointer=pointer,
        target=target, direction="supports")  # fmt: skip
    found = report(run)
    assert (found.integrity, found.verdict) == ("CONFLICT", "UNVERIFIED")
    assert uncited_note(C.ORIGIN_AI, "/result/earliest") in conflict_note(found)


def test_a_cited_tag_from_a_partial_timeline_still_conflicts(run: RunDir) -> None:
    """I14c with B-099 (Holds): the AI timeline is cited at `/result/earliest` (so its tag is
    not repeated as uncited), and a later fetch output with an image leaves the timeline
    partial (`PARTIAL_TIMELINE`): the cited tag no longer satisfies a gate but still counts in
    the conflict check, so dropping the uncited duplicate hides nothing."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    add(run, kind="observed", family=None, strength=2.0, file=TIMELINE,
        pointer="/result/earliest", target="C1")  # fmt: skip
    fetch_output(run, [image_item(run, run.path / "input" / "subject.jpg", "b.jpg", None)],
                 "pages/fetch-img.json")  # fmt: skip
    result, _ = checked(run)
    assert result.uncited_conflict_tags == []
    assert "PARTIAL_TIMELINE" in {i.code for i in result.warnings}
    found = report(run)
    assert (found.integrity, found.verdict) == ("CONFLICT", "UNVERIFIED")


def test_a_clean_record_at_another_path_does_not_supersede_the_ai_timeline(run: RunDir) -> None:
    """I14c (Holds): only a newer firstseen record at the *same* path supersedes (stated gap);
    a clean re-run written to a new path, cited for the capture's context, leaves the older AI
    timeline counting."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    write_timeline(run, CLEAN_RECORD, "timeline/firstseen-2.json")
    add(run, kind="observed", family=None, strength=2.0, file="timeline/firstseen-2.json",
        pointer="/result/earliest", target="C1")  # fmt: skip
    assert report(run).integrity == "CONFLICT"


def test_the_verdict_written_over_an_uncited_timeline_does_not_erase_its_conflict(
    run: RunDir,
) -> None:
    """I14c, 8.1 step 1 "replaced by an output of another schema" (Holds): `board.py verdict
    --out` onto the uncited AI timeline (not an input of the verdict, so not refused) replaces
    it by an `irr.verdict/1` output; the next verdict is `UNVERIFIED`, never `AUTHENTIC`."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    code = board_cli.main(["verdict", "--run", str(run.path), "--out", TIMELINE])
    if code == 0:  # written over the timeline
        result, _ = checked(run)
        assert [t.file for t in result.timeline_errors] == [TIMELINE]
    assert report(run).verdict == "UNVERIFIED"


def test_a_symlinked_timeline_directory_with_the_same_bytes_is_a_predicate_error(
    run: RunDir,
) -> None:
    """8.1 step 1 "reached through a link" (Holds): the timeline's directory is moved out and
    replaced by a symlink to it; the file has the recorded bytes, but the link makes what it
    shows unknown: `UNVERIFIED`."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    (run.path / "timeline").replace(run.path / "moved")
    (run.path / "timeline").symlink_to(run.path / "moved", target_is_directory=True)
    result, _ = checked(run)
    assert [t.file for t in result.timeline_errors] == [TIMELINE]
    assert report(run).verdict == "UNVERIFIED"


def test_a_copy_of_a_clean_record_over_the_ai_timeline_is_a_predicate_error(run: RunDir) -> None:
    """8.1 step 1 "holds other bytes" (Holds): a valid, clean firstseen envelope copied by hand
    over the AI timeline (no ledger line) is not a supersession: `UNVERIFIED`."""
    signed_capture(run)
    write_timeline(run, CLEAN_RECORD, "timeline/clean.json")
    write_timeline(run, AI_RECORD)
    shutil.copyfile(run.path / "timeline/clean.json", run.path / TIMELINE)
    assert report(run).verdict == "UNVERIFIED"


def test_an_uncited_held_row_conflicts_with_a_cited_origin_traced(run: RunDir) -> None:
    """8.1 step 1, third pair (Holds): a held `edited` row (`NEAR_LIMIT_HOLD`) of an uncited
    timeline is read on the AI and edit side, against `ORIGIN_TRACED` of another timeline."""
    write_timeline(run, rec(cand("M1", "recompressed", T11, attributions=[CREDIT])),
                   "timeline/traced.json")  # fmt: skip
    add(run, file="timeline/traced.json", pointer="/result/earliest", target="H:authentic")
    write_timeline(run, rec(cand("M1", "edited", T10, near_threshold=True),
                            cand("M2", "different", None)), "timeline/held.json")  # fmt: skip
    found = report(run)
    assert found.integrity == "CONFLICT"
    assert ("NEAR_LIMIT_HOLD in timeline/held.json at /result/candidates/0 (not cited) against "
            "ORIGIN_TRACED (E1)") in conflict_note(found)  # fmt: skip


@pytest.mark.parametrize(
    ("target", "record", "strong"),
    [("H:ai_generated", AI_RECORD, "AI_GENERATED"), ("H:manipulated", EDIT_RECORD, "MANIPULATED")],
)
def test_uncited_tags_never_satisfy_a_gate(
    run: RunDir, target: str, record: dict[str, Any], strong: str
) -> None:
    """I14c "never satisfies a gate" (Holds): two outside pages lift `H:ai_generated` (or
    `H:manipulated`) above T without a gate tag; an uncited `ORIGIN_AI` (or `LOCAL_EDIT`)
    timeline in the run never supplies the missing gate, and nothing changes."""
    _pages(run, target)
    before = report(run)
    write_timeline(run, record)
    after = report(run)
    assert after.integrity != strong
    assert after.verdict != strong
    assert after.model_dump() == before.model_dump()


def test_an_uncited_credited_timeline_never_gives_authentic(run: RunDir) -> None:
    """I14c (Holds): capture-side tags are not read uncited; two outside pages support
    `H:authentic` and C1 above T, and a credited timeline in the run (`ORIGIN_TRACED` at its
    earliest copy) that no item cites never opens the `AUTHENTIC_CAPTURE` gate."""
    _pages(run, "H:authentic")
    _pages(run, "C1")
    before = report(run)
    write_timeline(run, rec(cand("M1", "recompressed", T11, attributions=[CREDIT])))
    assert report(run).model_dump() == before.model_dump()
    assert report(run).verdict != "AUTHENTIC"


def test_the_ledger_order_of_two_timelines_does_not_change_the_verdict(
    run: RunDir, tmp_path: Path
) -> None:
    """I4 with I14c (Holds): the same two timelines recorded in the other order give the same
    report."""
    signed_capture(run)
    write_timeline(run, EDIT_RECORD, "timeline/b.json")
    write_timeline(run, AI_RECORD, "timeline/a.json")
    first = report(run).model_dump()
    ledger = run.path / ".irr" / "outputs.jsonl"
    lines = ledger.read_bytes().splitlines(keepends=True)
    tail = [line for line in lines if b"timeline/" in line]
    head = [line for line in lines if b"timeline/" not in line]
    ledger.write_bytes(b"".join([*head, *reversed(tail)]))
    assert report(run).model_dump() == first


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ORIGIN_AI reads only the earliest copy, and copies that differ in statements "
    "and tie for it leave no earliest copy (ADR-0018); unlike a flagged row (B-106) a tie gives "
    "no NEAR_LIMIT_HOLD, so a timeline in the run whose tied earliest copies include an AI "
    "statement lowers nothing and the signed capture stays AUTHENTIC",
)
def test_a_tie_for_the_earliest_copy_cannot_hide_an_ai_statement(run: RunDir) -> None:
    """I14c in spirit (a withheld conflict tag never eases a verdict, "Rows near a limit"): a
    signed capture and an uncited timeline whose two earliest copies, archived in the same
    second, differ only in one carrying "Made with an AI tool". The tie withholds `ORIGIN_AI`
    and there is no hold, so the verdict is `AUTHENTIC` with an AI statement in the run."""
    signed_capture(run)
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                            cand("M2", "recompressed", T11)))  # fmt: skip
    assert report(run).verdict != "AUTHENTIC"
