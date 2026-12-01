"""Adversarial tests for task M5-05 (ADR-0025 sections 1, 2 and 7; EVIDENCE-RULES sections 4,
8.1 step 1 "Every latest timeline of the run", 8.3 step 0, 9; invariants I14c and I17).

Each test is an attack that tries to obtain a verdict the two rules of M5-05 forbid:

(a) no `detector` item, of any family or file, has target `H:authentic` (`DETECTOR_TARGET` at
    add time and in `check`), so detector output cannot take a correct `AUTHENTIC` away;
(b) the conflict-side tags (`ORIGIN_AI`, `LOCAL_EDIT`, `NEAR_LIMIT_HOLD`) of every latest
    `irr.firstseen/1` ledger line of the run count in the conflict check, cited at that pointer,
    at another pointer or not at all; a latest record that is missing, changed, linked, invalid,
    replaced by another schema's output, or an unreadable ledger is a predicate error
    (`UNVERIFIED`); uncited tags never raise a verdict or satisfy a gate;
(c) the ADR-0025 amendment of 2026-11-17: a `detector` item targets a claim only through a
    schema with an item rule (A1), weak items may lower `AUTHENTIC` (A2), and a tie for the
    earliest copy with an AI statement shows `NEAR_LIMIT_HOLD` at `/result/earliest` (A3);
(d) amendments A4 and A5: `AUTHENTIC_CAPTURE` needs the supporting evidence alone of
    `H:manipulated` and `H:ai_generated` below ratio 10 (I14d), and a whole-subject candidate
    with an AI statement whose lookup failed shows `NEAR_LIMIT_HOLD` at `/result/earliest`.

The docstring of each test names the rule. A plain test that passes is an attack that failed
("Holds"). A strict xfail with an `[ARCH]` reason is an attack that succeeds because the rules
as written allow it: closing it is a rule change for the maintainer. Since ADR-0032 Q7 (b')
a recorded `irr.firstseen/1` record is never replaced (the M5-05 stated gap "a newer record at
the same path supersedes the older one" is closed).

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
from hypothesis import given, settings
from hypothesis import strategies as st
from irr_common.board_check import check_board
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.board_model import Board, Evidence, Subject, TimeValue, add_claim
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, RefusedError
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
    FIRSTSEEN,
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
from tests.test_gates_intake import write_plain_intake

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
    """A run of a synthetic subject, measured by a plain intake record, with one claim C1 of
    `kind`."""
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
    write_plain_intake(made)  # every subject file is measured (ADR-0028 Q3 (b) 1, M6-09)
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


# Decided by the maintainer on 2026-11-17 (ADR-0025 amendment A1, B-190; was a strict [ARCH]
# xfail): a detector item targets a claim only through a record whose item rule judges it.
def test_renamed_forensic_families_cannot_take_authentic_away_through_the_time_claim(
    time_run: RunDir,
) -> None:
    """I17 / ADR-0021 section 3 ("detector output cannot take a correct AUTHENTIC away"): a
    signed capture supports `H:authentic` and its own signed time claim (C2PA_CAPTURE on both,
    strength 20, `AUTHENTIC`). The agent files its own error level analysis as `error-level`
    and a copy of the noise map outside `forensics/maps/` as `noise-map`, both contradicting
    the time claim C1 instead of `H:authentic`. Both are refused (`DETECTOR_TARGET`, ADR-0025
    amendment A1) and the verdict stays `AUTHENTIC`."""
    run = time_run
    write_test_output(run, "out/c.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, family="c2pa", target="H:authentic", origin="subject")
    add(run, family="c2pa", target="C1", origin="subject")
    assert report(run).verdict == "AUTHENTIC"
    for name, family in (("ela", "error-level"), ("noise", "noise-map")):
        crop = run.path / "crops" / f"{name}.png"
        crop.parent.mkdir(exist_ok=True)
        crop.write_bytes(b"\x89PNG\r\n\x1a\n " + name.encode())
        err = refused(run, kind="detector", family=family, strength=3.0,
                      file=f"crops/{name}.png", target="C1", direction="contradicts",
                      origin="subject")  # fmt: skip
        assert getattr(err, "violation", None) == "DETECTOR_TARGET"
    assert report(run).verdict == "AUTHENTIC"


# Decided by the maintainer on 2026-11-17 (ADR-0025 amendment A2, B-191; was a strict [ARCH]
# xfail): a weak item may lower AUTHENTIC, never raise it; this pins the stated behaviour.
def test_an_observed_item_on_a_forensic_map_may_lower_authentic(run: RunDir) -> None:
    """I17 / ADR-0021 section 3: detector output (a map under `forensics/maps/`) refiled as
    `observed` contradicting `H:authentic` of a signed capture. Accepted (origin `agent`, cap
    3), and `score(H:authentic)` = ln 20 - ln 3 < T: `UNVERIFIED`, as for the same doubt on an
    `input/` crop (amendment A2: the agent's doubt holds the verdict, the safe direction)."""
    signed_capture(run)
    mapped = run.path / "forensics" / "maps" / "ela.png"
    mapped.parent.mkdir(parents=True)
    mapped.write_bytes(b"\x89PNG\r\n\x1a\n ela map")
    add(run, kind="observed", family=None, strength=3.0, file="forensics/maps/ela.png",
        target="H:authentic", direction="contradicts")  # fmt: skip
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "UNKNOWN")
    assert found.deciding_gates == []


# --- (b) Every latest timeline in the conflict check (ADR-0025 section 7, I14c) ---------------


@pytest.mark.parametrize(
    ("kind", "pointer", "target"),
    [("inferred", None, "C1"), ("inferred", "/result/candidates/1", "H:authentic"),
     ("inferred", "/result/candidates/0", "H:ai_generated")],
)  # fmt: skip
def test_citing_the_ai_timeline_weakly_elsewhere_never_hides_its_conflict(
    run: RunDir, kind: str, pointer: str | None, target: str
) -> None:
    """I14c (Holds): the AI timeline cited without a pointer or at a candidate, as `inferred`
    (an `observed` item cites a picture since M6-06, ADR-0028 Q1), for a claim or a
    hypothesis: the uncited `ORIGIN_AI` at `/result/earliest` still conflicts with the signed
    capture."""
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
    add(run, kind="inferred", family=None, strength=2.0, file=TIMELINE,
        pointer="/result/earliest", target="C1")  # fmt: skip
    fetch_output(run, [image_item(run, run.path / "input" / "subject.jpg", "b.jpg", None)],
                 "pages/fetch-img.json")  # fmt: skip
    result, _ = checked(run)
    assert result.uncited_conflict_tags == []
    assert "PARTIAL_TIMELINE" in {i.code for i in result.warnings}
    found = report(run)
    assert (found.integrity, found.verdict) == ("CONFLICT", "UNVERIFIED")


def test_a_clean_record_at_another_path_does_not_supersede_the_ai_timeline(run: RunDir) -> None:
    """I14c (Holds): a clean re-run written to a new path, cited for the capture's context,
    leaves the older AI timeline counting (since ADR-0032 Q7 no record at the same path can
    supersede it either: `RunDir.write_output` refuses)."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    write_timeline(run, CLEAN_RECORD, "timeline/firstseen-2.json")
    add(run, kind="inferred", family=None, strength=2.0, file="timeline/firstseen-2.json",
        pointer="/result/earliest", target="C1")  # fmt: skip
    assert report(run).integrity == "CONFLICT"


def test_the_verdict_written_over_an_uncited_timeline_does_not_erase_its_conflict(
    run: RunDir,
) -> None:
    """I14c, 8.1 step 1 "replaced by an output of another schema" (Holds): `board.py verdict
    --out` onto the uncited AI timeline (not an input of the verdict) is refused since M6-06
    (`RunDir.write_output` never replaces another schema's output, ADR-0028 Q5); the timeline
    stays and the verdict is `UNVERIFIED`, never `AUTHENTIC`."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    before = (run.path / TIMELINE).read_bytes()
    with pytest.raises(RefusedError, match=r"it holds irr\.firstseen/1"):
        board_cli.main(["verdict", "--run", str(run.path), "--out", TIMELINE])
    assert (run.path / TIMELINE).read_bytes() == before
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


# Decided by the maintainer on 2026-11-17 (ADR-0025 amendment A3, B-192; was a strict [ARCH]
# xfail): a tie with an AI statement shows NEAR_LIMIT_HOLD at /result/earliest.
def test_a_tie_for_the_earliest_copy_cannot_hide_an_ai_statement(run: RunDir) -> None:
    """I14c in spirit (a withheld conflict tag never eases a verdict, "Rows near a limit"): a
    signed capture and an uncited timeline whose two earliest copies, archived in the same
    second, differ only in one carrying "Made with an AI tool". The tie withholds `ORIGIN_AI`
    and shows `NEAR_LIMIT_HOLD` at `/result/earliest` (amendment A3): `CONFLICT`."""
    signed_capture(run)
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                            cand("M2", "recompressed", T11)))  # fmt: skip
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")
    assert uncited_note(C.NEAR_LIMIT_HOLD, "/result/earliest") in conflict_note(found)


# --- (c) ADR-0025 amendment of 2026-11-17 (A1, A2, A3), audit of the M5-05 implementation -----
#
# A1: a `detector` item targets a claim only when the cited file's schema declares an item rule
# (today `irr.weather/1`, whose rule judges it), else `DETECTOR_TARGET` at add time and in check.
# A3: copies that differ and tie for the earliest copy, one carrying an AI statement, show
# `NEAR_LIMIT_HOLD` at `/result/earliest`: conflict pairs cited or not, no gate, no AI_GENERATED.


@pytest.fixture
def weather_run(tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> RunDir:
    """A run with C1 (time), C2 (place), C3 (event) and the Valencia weather record."""
    from tests.context_fixtures import RECORDINGS, make_run, weather_cli

    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    made = make_run(tmp_path, capsys)
    code, _, err = weather_cli(made, capsys, "--offline")
    assert code == 0, err
    return made


def _weather_copy(run: RunDir, rel: str, edit: Any) -> str:
    """An unrecorded copy of the run's weather record at `rel`, its parsed envelope changed by
    `edit` (a function of the document)."""
    import json

    from tests.context_fixtures import record_path

    doc = json.loads((run.path / record_path(run)).read_text(encoding="utf-8"))
    edit(doc)
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return rel


def _weather_item(run: RunDir, file: str, **fields: Any) -> None:
    """Try to add a weather `detector` item contradicting C1 citing `file`; must be refused."""
    values: dict[str, Any] = {"kind": "detector", "family": "weather", "strength": 3.0,
                              "file": file, "target": "C1", "direction": "contradicts",
                              "origin": "domain:open-meteo.com"}  # fmt: skip
    values.update(fields)
    err = refused(run, **values)
    assert int(err.code) == 2


@pytest.mark.parametrize(
    "schema", ["irr.weather/2", "irr.Weather/1", "irr.weather/01", "irr.weathe/1", "irr.test/1"]
)
def test_a1_a_weather_record_under_another_schema_spelling_brings_no_detector_item(
    weather_run: RunDir, schema: str
) -> None:
    """A1, I17 (Holds): the weather record's bytes with the schema field respelled (another
    version, case, padding, a test schema without an item rule) declare no item rule: a
    `detector` item contradicting the time claim is refused at add time."""

    def respell(doc: dict[str, Any]) -> None:
        doc["schema"] = schema

    rel = _weather_copy(weather_run, "notes/w.json", respell)
    _weather_item(weather_run, rel)
    _weather_item(weather_run, rel, family="error-level", origin="subject")


@pytest.mark.parametrize("how", ["no-claims", "empty-result", "result-list", "extra-field"])
def test_a1_a_weather_copy_that_does_not_validate_brings_no_detector_item(
    weather_run: RunDir, how: str
) -> None:
    """A1 with ADR-0026 section 3 (Holds): an `irr.weather/1` envelope whose result is not a
    valid weather record has the schema's item rule, which refuses it (`CONTEXT_RULE`): a
    broken copy is no way to a claim."""
    from irr_common.board_evidence import ItemRuleError

    def broken(doc: dict[str, Any]) -> None:
        if how == "no-claims":
            del doc["result"]["claims"]
        elif how == "empty-result":
            doc["result"] = {}
        elif how == "result-list":
            doc["result"] = [doc["result"]]
        else:
            doc["result"]["extra"] = 1

    rel = _weather_copy(weather_run, "notes/w.json", broken)
    values: dict[str, Any] = {"kind": "detector", "family": "weather", "strength": 3.0,
                              "file": rel, "target": "C1", "direction": "contradicts",
                              "origin": "domain:open-meteo.com"}  # fmt: skip
    err = refused(weather_run, **values)
    assert isinstance(err, ItemRuleError)


@pytest.mark.parametrize("family", ["sun", "weather", "error-level", "ai-detector:x"])
def test_a1_a_sun_record_has_an_item_rule_but_brings_no_detector_item(
    weather_run: RunDir, capsys: Any, family: str
) -> None:
    """A1 (Holds): `irr.context/1` (the sun check) is the second schema with an item rule; it
    declares no detector family, so a `detector` item citing it on its own time claim is refused
    whatever the family (only a `computed` item of family `sun` may cite it)."""
    from tests.context_fixtures import make_crop, sun_cli, sun_record_path

    make_crop(weather_run)
    code, _, err = sun_cli(weather_run, capsys)
    assert code == 0, err
    rel = sun_record_path(weather_run)
    for target in ("C1", "C2"):
        failed = refused(weather_run, kind="detector", family=family, strength=3.0, file=rel,
                         target=target, direction="contradicts", origin="subject")  # fmt: skip
        assert int(failed.code) == 2


def test_a1_a_forged_cited_schema_does_not_open_the_weather_rule(run: RunDir) -> None:
    """A1 in `check` (Holds): a hand edit of `board.json` stores a `detector` item contradicting
    C1 that cites a plain crop and claims `cited_schema: irr.weather/1` (the only schema whose
    item rule admits a claim). `check` recomputes the schema from the bytes: `DETECTOR_TARGET`
    (and `SCHEMA_CHANGED`), and `verdict` refuses."""
    signed_capture(run)
    crop = run.path / "crops" / "ela.png"
    crop.parent.mkdir()
    crop.write_bytes(b"\x89PNG\r\n\x1a\n error level")
    current = load_board(run)
    stored = Evidence.model_validate({
        "id": f"E{len(current.evidence) + 1}", "target": "C1", "direction": "contradicts",
        "kind": "detector", "strength": 3.0, "file": "crops/ela.png",
        "file_sha256": hashlib.sha256(crop.read_bytes()).hexdigest(),
        "cited_schema": "irr.weather/1", "origin": "subject", "family": "error-level",
        "why": "forged",
    })  # fmt: skip
    save_board(run, current.model_copy(update={"evidence": [*current.evidence, stored]}),
               expected_revision=current.revision)  # fmt: skip
    result, _ = check_board(load_board(run), run)
    found = {i.code for i in result.violations}
    assert {"DETECTOR_TARGET", "SCHEMA_CHANGED"} <= found
    assert board_cli.main(["verdict", "--run", str(run.path)]) == 1


def _manipulation_page(run: RunDir, target: str) -> None:
    """One outside page supporting `target` at strength 10 (ln 10 = T exactly, no gate tag):
    enough to keep `score(target) >= T`, which withholds `AUTHENTIC_CAPTURE` (8.1 step 4)."""
    add(run, kind="read", quote=QUOTE, strength=10.0, family=None, target=target,
        file=record_fetched_text(run, f"https://c.example.com/{target[2:]}", PAGE))  # fmt: skip


# Decided by the maintainer on 2026-11-17 (ADR-0025 amendment A4, B-193; was a strict [ARCH]
# xfail): the 8.1 step 4 block counts the hypothesis' supporting evidence only.
@pytest.mark.parametrize("target", ["H:manipulated", "H:ai_generated"])
def test_a1_a_renamed_detector_contradicting_the_other_hypothesis_never_gives_authentic(
    run: RunDir, target: str
) -> None:
    """I17 / ADR-0021 section 3 ("no detector output can contradict H:authentic or support
    it"): a signed capture with its event claim supported is `AUTHENTIC`; one outside page
    supporting `H:manipulated` (or `H:ai_generated`) at ln 10 holds it at `UNVERIFIED` (no
    gate, but score >= T blocks `AUTHENTIC_CAPTURE`). The agent files its own error level
    analysis of a crop as family `error-level`, `detector`, contradicting that hypothesis
    (ln 3): accepted, and the score drops to ln(10/3) < T. A detector item must not turn the
    held verdict into `AUTHENTIC`."""
    signed_capture(run)
    _manipulation_page(run, target)
    assert report(run).verdict == "UNVERIFIED"
    crop = run.path / "crops" / "ela.png"
    crop.parent.mkdir()
    crop.write_bytes(b"\x89PNG\r\n\x1a\n error level")
    add(run, kind="detector", family="error-level", strength=3.0, file="crops/ela.png",
        target=target, direction="contradicts", origin="subject")  # fmt: skip
    assert report(run).verdict != "AUTHENTIC"


# Decided by the maintainer on 2026-11-17 (ADR-0025 amendment A4, B-194; was a strict [ARCH]
# xfail): a contradiction, of any kind, never lifts the 8.1 step 4 block.
@pytest.mark.parametrize("kind", ["observed", "inferred"])
def test_a2_a_weak_item_contradicting_h_manipulated_never_raises_to_authentic(
    run: RunDir, kind: str
) -> None:
    """A2 ("weak items may lower AUTHENTIC, never raise it"): the board of the test above,
    with the agent's own doubt about the manipulation page filed as `observed` (cap 3) or
    `inferred` (cap 2) contradicting `H:manipulated`: the verdict must stay below
    `AUTHENTIC`."""
    signed_capture(run)
    _manipulation_page(run, "H:manipulated")
    assert report(run).verdict == "UNVERIFIED"
    crop = run.path / "crops" / "edge.png"
    crop.parent.mkdir()
    crop.write_bytes(b"\x89PNG\r\n\x1a\n crop")
    add(run, kind=kind, family=None, strength=3.0, file="crops/edge.png",
        target="H:manipulated", direction="contradicts")  # fmt: skip
    assert report(run).verdict != "AUTHENTIC"


def _tie_conflicts(run: RunDir, *candidates: dict[str, Any]) -> None:
    """A signed capture (`AUTHENTIC`) and an uncited timeline of `candidates`: `CONFLICT`, with
    the uncited `NEAR_LIMIT_HOLD` at `/result/earliest` named in the note."""
    signed_capture(run)
    record = rec(*candidates)
    assert record["earliest"] is None  # the copies tie: no earliest copy (ADR-0018)
    write_timeline(run, record)
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")
    assert uncited_note(C.NEAR_LIMIT_HOLD, "/result/earliest") in conflict_note(found)


def test_a3_a_tie_whose_urls_differ_only_in_spelling_still_holds_the_ai_statement(
    run: RunDir,
) -> None:
    """A3 with B-107 (Holds): the tied copies have the same page and image URL once `tie_url`
    spells them (`http`, `:80`; `HTTPS`, `:443`), so only the AI statement makes them differ:
    they are two copies, and the tie shows the hold."""
    a = cand("M1", "recompressed", T11, ai_statements=[AI],
             page_url="http://site.com:80/p", image_url="HTTPS://site.com:443/i.jpg")  # fmt: skip
    b = cand("M2", "recompressed", T11, page_url="https://site.com/p",
             image_url="https://site.com/i.jpg")  # fmt: skip
    _tie_conflicts(run, a, b)


def test_a3_one_ai_copy_listed_twice_under_url_spellings_still_conflicts(run: RunDir) -> None:
    """A3, B-107 (Holds): the same AI copy twice, its URLs spelled as `tie_url` reads them
    equal, is one copy: `ORIGIN_AI` (no hold), and the uncited tag still conflicts."""
    a = cand("M1", "recompressed", T11, ai_statements=[AI],
             page_url="http://site.com/p", image_url="http://site.com/i.jpg")  # fmt: skip
    b = cand("M2", "recompressed", T11, ai_statements=[AI],
             page_url="https://site.com/p", image_url="https://site.com:443/i.jpg")  # fmt: skip
    signed_capture(run)
    record = rec(a, b)
    assert record["earliest"] is not None
    write_timeline(run, record)
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")
    assert uncited_note(C.ORIGIN_AI, "/result/earliest") in conflict_note(found)


def test_a3_a_tie_whose_urls_differ_in_host_case_and_both_carry_the_statement(
    run: RunDir,
) -> None:
    """A3 (Holds): `tie_url` does not fold the host, so two copies with the same AI statement
    whose hosts differ in case are two copies: the tie withholds `ORIGIN_AI` and shows the
    hold."""
    a = cand("M1", "recompressed", T11, ai_statements=[AI], page_url="https://Site.com/p",
             image_url="https://Site.com/i.jpg")  # fmt: skip
    b = cand("M2", "recompressed", T11, ai_statements=[AI], page_url="https://site.com/p",
             image_url="https://site.com/i.jpg")  # fmt: skip
    _tie_conflicts(run, a, b)


@pytest.mark.parametrize(
    "variant",
    ["ai-flagged", "clean-flagged-different", "keyframes", "mirrored", "crop-covers",
     "three-way", "statements-reordered", "unavailable-third"],
)  # fmt: skip
def test_a3_no_variant_of_the_tied_copies_hides_the_ai_statement(run: RunDir, variant: str) -> None:
    """A3 (Holds): the tie holds the AI statement whatever the tied rows are: the AI copy
    flagged near a limit, the clean copy a flagged `different` row, keyframe matches of a
    video, a mirrored AI copy, a `crop` that covers the subject, three tied copies, the same
    statements in another order, or a third whole copy whose lookup failed."""
    other = {"rule": "ai-label", "excerpt": {"text": "AI-generated content", "untrusted": True}}
    rows: dict[str, tuple[dict[str, Any], ...]] = {
        "ai-flagged": (cand("M1", "recompressed", T11, ai_statements=[AI], near_threshold=True),
                       cand("M2", "recompressed", T11)),
        "clean-flagged-different": (cand("M1", "recompressed", T11, ai_statements=[AI]),
                                    cand("M2", "different", T11, near_threshold=True)),
        "keyframes": (cand("M1", "recompressed", T11, ai_statements=[AI], keyframe=0),
                      cand("M2", "recompressed", T11, keyframe=3)),
        "mirrored": (cand("M1", "recompressed", T11, ai_statements=[AI], mirrored=True),
                     cand("M2", "recompressed", T11)),
        "crop-covers": (cand("M1", "crop", T11, ai_statements=[AI], covers_subject=True),
                        cand("M2", "resized", T11)),
        "three-way": (cand("M1", "recompressed", T11), cand("M2", "identical", T11),
                      cand("M3", "resized", T11, ai_statements=[AI])),
        "statements-reordered": (
            {**cand("M1", "recompressed", T11, ai_statements=[AI, other]),
             "page_url": "https://s.com/p", "image_url": "https://s.com/i.jpg"},
            {**cand("M2", "recompressed", T11, ai_statements=[other, AI]),
             "page_url": "https://s.com/p", "image_url": "https://s.com/i.jpg"},
        ),
        "unavailable-third": (cand("M1", "recompressed", T11, ai_statements=[AI]),
                              cand("M2", "recompressed", T11),
                              cand("M3", "recompressed", None, archive_status="unavailable")),
    }  # fmt: skip
    _tie_conflicts(run, *rows[variant])


def test_a3_the_hold_conflicts_with_origin_traced_of_another_timeline(run: RunDir) -> None:
    """A3, 8.1 step 1 third pair (Holds): no signed capture; a cited credited timeline gives
    `ORIGIN_TRACED`; the uncited tie timeline's hold conflicts with it."""
    write_timeline(run, rec(cand("M1", "recompressed", T10, attributions=[CREDIT])),
                   "timeline/traced.json")  # fmt: skip
    add(run, file="timeline/traced.json", pointer="/result/earliest", target="H:authentic")
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                            cand("M2", "recompressed", T11)), "timeline/tie.json")  # fmt: skip
    found = report(run)
    assert found.integrity == "CONFLICT"
    assert ("NEAR_LIMIT_HOLD in timeline/tie.json at /result/earliest (not cited) against "
            "ORIGIN_TRACED (E1)") in conflict_note(found)  # fmt: skip


@pytest.mark.parametrize("kind", ["computed", "read"])
def test_a3_the_hold_never_sits_on_a_gate_item(run: RunDir, kind: str) -> None:
    """A3 "satisfies no gate" (Holds): a tie leaves `/result/earliest` null, so no `computed`
    or `read` item can cite it there (no origin), whatever origin the agent types; an
    `inferred` item can (origin `agent`) and carries the hold, which then stays on the AI side
    of the conflict check and gives no `AI_GENERATED` with two outside pages."""
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                            cand("M2", "recompressed", T11)))  # fmt: skip
    cited: dict[str, Any] = (
        {"family": "firstseen"} if kind == "computed" else {"family": None, "quote": "an AI tool"}
    )
    for origin in (None, "domain:site-M1.com"):
        refused(run, kind=kind, file=TIMELINE, pointer="/result/earliest",
                target="H:ai_generated", origin=origin, **cited)  # fmt: skip
    held = add(run, kind="inferred", family=None, strength=2.0, file=TIMELINE,
               pointer="/result/earliest", target="H:ai_generated")  # fmt: skip
    assert held.gate_tags == [C.NEAR_LIMIT_HOLD]
    _pages(run, "H:ai_generated")
    found = report(run)
    assert (found.integrity, found.verdict) != ("AI_GENERATED", "AI_GENERATED")
    assert found.verdict != "AI_GENERATED"


def test_a3_a_tie_hold_changes_nothing_without_a_capture_side_tag(run: RunDir) -> None:
    """A3 "only lowers" (Holds): two outside pages lift H:authentic and C1 without a gate; the
    tie timeline in the run, uncited, leaves the report unchanged (no capture tag to conflict
    with, nothing raised)."""
    _pages(run, "H:authentic")
    _pages(run, "C1")
    before = report(run).model_dump()
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                            cand("M2", "recompressed", T11)))  # fmt: skip
    assert report(run).model_dump() == before


# Decided by the maintainer on 2026-11-17 (ADR-0025 amendment A5, B-195; was a strict [ARCH]
# xfail): an AI copy whose lookup failed shows NEAR_LIMIT_HOLD at /result/earliest.
def test_a3_an_ai_copy_whose_lookup_failed_holds_like_a_tie(run: RunDir) -> None:
    """A3 in spirit ("a withheld conflict tag never eases a verdict"): a signed capture and an
    uncited timeline with a dated clean copy and a whole copy saying "Made with an AI tool"
    whose archive lookup failed (it could be older). The AI statement should hold the
    verdict at `UNVERIFIED` (`CONFLICT`), as a tie now does."""
    signed_capture(run)
    write_timeline(run, rec(cand("M1", "recompressed", T11),
                            cand("M2", "recompressed", None, archive_status="unavailable",
                                 ai_statements=[AI])))  # fmt: skip
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")


# --- (d) ADR-0025 amendments A4 and A5, audit of the M5-05 implementation ---------------------
#
# A4 (8.1 step 4, I14d): `AUTHENTIC_CAPTURE` also needs the supporting evidence alone of
# `H:manipulated` and of `H:ai_generated` (supporting groups, detector cap applied,
# `board_rules.supporting_ratios`) below ratio 10; scores, other statuses and verdicts unchanged.
# A5: a whole-subject candidate with an AI statement and `archive_status: unavailable` shows
# `NEAR_LIMIT_HOLD` at `/result/earliest` (conflict pairs only, no gate, no corroboration).


def _crop(run: RunDir, name: str) -> str:
    """A plain file of the agent's own (a crop or a map), not an envelope."""
    path = run.path / "crops" / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n " + name.encode())
    return f"crops/{name}"


def _page(
    run: RunDir, host: str, target: str, strength: float, direction: str = "supports"
) -> None:
    """One outside page (`domain:<host>`) for or against `target`."""
    url = f"https://{host}/{target[2:]}-{direction}"
    add(run, kind="read", quote=QUOTE, strength=strength, family=None, target=target,
        direction=direction, file=record_fetched_text(run, url, PAGE))  # fmt: skip


def _contradict_hard(run: RunDir, target: str) -> None:
    """Contradictions of every kind against `target`: three outside pages (ln 1000), the
    agent's `observed` and `inferred` notes and two renamed detector families on crops."""
    for host in ("x.example.org", "y.example.net", "z.example.com"):
        _page(run, host, target, 10.0, "contradicts")
    add(run, kind="observed", family=None, strength=3.0, file=_crop(run, "o.png"),
        target=target, direction="contradicts")  # fmt: skip
    add(run, kind="inferred", family=None, strength=2.0, file=_crop(run, "i.png"),
        target=target, direction="contradicts")  # fmt: skip
    for family in ("error-level", "noise-map"):
        add(run, kind="detector", family=family, strength=3.0, file=_crop(run, f"{family}.png"),
            target=target, direction="contradicts", origin="subject")  # fmt: skip


@pytest.mark.parametrize("target", ["H:manipulated", "H:ai_generated"])
@pytest.mark.parametrize(
    "support",
    ["one-page-at-10", "pages-2-and-5", "pages-2.5-and-4", "weak-and-detectors", "weak-and-page"],
)
def test_a4_no_contradiction_lifts_a_supporting_ratio_of_ten(
    run: RunDir, target: str, support: str
) -> None:
    """I14d, 8.1 step 4 (A4): supporting evidence of `target` reaches ratio 10 exactly or
    above, from one page at 10, two pages whose exact product is 10 (2 x 5, 2.5 x 4), only
    weak and detector items (`observed` 3 x `inferred` 2 x two detector families capped at 5 =
    30), or weak items and a page; every kind of contradiction then drives the score far below
    T. A signed capture with its claim supported must not become `AUTHENTIC`."""
    signed_capture(run)
    if support == "one-page-at-10":
        _page(run, "m1.example.org", target, 10.0)
    elif support == "pages-2-and-5":
        _page(run, "m1.example.org", target, 2.0)
        _page(run, "m2.example.net", target, 5.0)
    elif support == "pages-2.5-and-4":
        _page(run, "m1.example.org", target, 2.5)
        _page(run, "m2.example.net", target, 4.0)
    else:
        add(run, kind="observed", family=None, strength=3.0, file=_crop(run, "so.png"),
            target=target)  # fmt: skip
        add(run, kind="inferred", family=None, strength=2.0, file=_crop(run, "si.png"),
            target=target)  # fmt: skip
        if support == "weak-and-detectors":
            for family in ("pixel-stats", "edge-map"):
                file = _crop(run, f"s-{family}.png")
                add(run, kind="detector", family=family, strength=3.0, file=file,
                    target=target, origin="subject")  # fmt: skip
        else:
            _page(run, "m1.example.org", target, 2.0)
    before = report(run)
    assert before.verdict == "UNVERIFIED"
    _contradict_hard(run, target)
    found = report(run)
    assert found.scores[target] < 0
    assert (found.integrity, found.verdict) == ("UNKNOWN", "UNVERIFIED")
    assert any("whatever contradicts it" in n for n in found.notes), found.notes


@pytest.mark.parametrize("target", ["H:manipulated", "H:ai_generated"])
def test_a4_support_just_below_ten_with_detectors_capped_still_gives_authentic(
    run: RunDir, target: str
) -> None:
    """A4 lowers only, the other side (Holds): supporting evidence below ratio 10 once the
    detector cap applies (`observed` 1.5 x three detector families 27 capped at 5 = 7.5) and
    pages at strength 1 (no weight) keep `AUTHENTIC`, contradicted hard or not: A4 counts the
    cap and adds no block of its own."""
    signed_capture(run)
    add(run, kind="observed", family=None, strength=1.5, file=_crop(run, "so.png"), target=target)
    for family in ("pixel-stats", "edge-map", "jpeg-ghost"):
        add(run, kind="detector", family=family, strength=3.0,
            file=_crop(run, f"s-{family}.png"), target=target, origin="subject")  # fmt: skip
    for host in ("w1.example.org", "w2.example.org", "w3.example.org"):
        _page(run, host, target, 1.0)
    assert report(run).verdict == "AUTHENTIC"
    _contradict_hard(run, target)
    assert report(run).verdict == "AUTHENTIC"


_HYPS = ("H:manipulated", "H:ai_generated", "H:authentic")
_ORIGINS = (
    "domain:a.org",
    "domain:b.net",
    "domain:c.com",
    "account:x/someone",
    "service:open-meteo",
)


@st.composite
def _extra_items(draw: Any) -> list[dict[str, Any]]:
    """Items of every kind, direction, origin and strength on the hypotheses and C1 (never a
    `detector` item on `H:authentic` or a claim, which `check` refuses)."""
    items: list[dict[str, Any]] = []
    for _ in range(draw(st.integers(0, 9))):
        kind = draw(st.sampled_from(["read", "observed", "inferred", "detector", "computed"]))
        targets = _HYPS[:2] if kind == "detector" else (*_HYPS, "C1")
        cap = {"read": 10.0, "observed": 3.0, "inferred": 2.0, "detector": 3.0, "computed": 20.0}
        strengths = [s for s in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0, 20.0) if s <= cap[kind]]
        item: dict[str, Any] = {
            "target": draw(st.sampled_from(targets)),
            "direction": draw(st.sampled_from(["supports", "contradicts"])),
            "kind": kind,
            "strength": draw(st.sampled_from(strengths)),
            "file": f"crops/f{len(items)}.png",
            "file_sha256": "0" * 64,
            "cited_schema": None,
            "origin": "agent",
            "why": "drawn",
        }
        if kind == "read":
            item.update(origin=draw(st.sampled_from(_ORIGINS)), quote=QUOTE,
                        file=f"pages/p{len(items)}.txt")  # fmt: skip
        elif kind == "detector":
            item.update(
                origin="subject",
                family=draw(st.sampled_from(["error-level", "noise-map", "pixel-stats"])),
            )
        elif kind == "computed":
            item.update(origin=draw(st.sampled_from(_ORIGINS)), family="test",
                        cited_schema=TEST_SCHEMA, file=f"out/o{len(items)}.json")  # fmt: skip
        items.append(item)
    return items


def _synthetic_board(run: RunDir, extra: list[dict[str, Any]]) -> Board:
    """The signed capture with its claim supported (E1 to E3, `AUTHENTIC`), plus `extra`."""
    signed_capture(run)
    base = load_board(run)
    evidence = list(base.evidence)
    for item in extra:
        evidence.append(Evidence.model_validate({"id": f"E{len(evidence) + 1}", **item}))
    return base.model_copy(update={"evidence": evidence})


def _supporting_ratio_from_scores(board: Board, target: str) -> float:
    """The oracle of I14d, independent of `supporting_ratios`: exp of the supporting groups'
    contributions in `score_targets` (the detector cap applied there)."""
    import math

    from irr_common.board_rules import score_targets

    groups = score_targets(board)[target].groups
    return math.exp(sum(g.contribution for g in groups if g.direction == "supports"))


@settings(max_examples=150, deadline=None)
@given(extra=_extra_items())
def test_a4_only_withholds_authentic_capture_and_keeps_i14d(
    tmp_path_factory: pytest.TempPathFactory, extra: list[dict[str, Any]]
) -> None:
    """I14d and A4 "scores, the other statuses and the other verdicts are unchanged; the change
    only withholds AUTHENTIC" (Holds): over random boards of every kind, direction, origin and
    strength around a signed capture, (1) `AUTHENTIC_CAPTURE` never stands while the supporting
    groups alone of `H:manipulated` or `H:ai_generated` reach ratio 10 (oracle from the
    scores, a float margin left); (2) against the same board read without A4
    (`supporting_ratios` empty), scores and claim statuses are equal, and the integrity and the
    verdict differ only as `AUTHENTIC_CAPTURE` -> `UNKNOWN` and `AUTHENTIC` -> `UNVERIFIED`."""
    from irr_common import board_rules

    run = _make_run(tmp_path_factory.mktemp("a4"), "event", None)
    board = _synthetic_board(run, extra)
    tags = {"E1": frozenset({C.C2PA_CAPTURE})}
    found = derive_verdict(board, tags)
    if found.integrity == "AUTHENTIC_CAPTURE":
        for target in ("H:manipulated", "H:ai_generated"):
            assert _supporting_ratio_from_scores(board, target) < 10 * (1 + 1e-9), target
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(board_rules, "supporting_ratios", lambda b: {})
        old = derive_verdict(board, tags)
    assert found.scores == old.scores
    assert found.claims == old.claims
    if found.integrity != old.integrity:
        assert (old.integrity, found.integrity) == ("AUTHENTIC_CAPTURE", "UNKNOWN")
    if found.verdict != old.verdict:
        assert (old.verdict, found.verdict) == ("AUTHENTIC", "UNVERIFIED")
        assert found.confidence == "none"


def _failed(cid: str, cls: str = "recompressed", **fields: Any) -> dict[str, Any]:
    """A candidate whose archive lookup failed (`archive_status: unavailable`)."""
    return cand(cid, cls, None, archive_status="unavailable", **fields)


def _earliest_gate_tags(tmp_path: Path, record: dict[str, Any]) -> frozenset[GateTag]:
    """The tags the production predicate gives `record` at `/result/earliest`, in a run of
    its own (so the record is no timeline of the run under test)."""
    from tests.gate_records import evaluate

    (tmp_path / "gate").mkdir(exist_ok=True)
    gate_run = _make_run(tmp_path / "gate", "event", None)
    found = evaluate(gate_run, FIRSTSEEN, record, pointer="/result/earliest",
                     target="H:authentic", family="firstseen")  # fmt: skip
    assert found.warnings == ()
    shutil.rmtree(tmp_path / "gate")
    return found.tags


def _candidate_gate_tags(tmp_path: Path, record: dict[str, Any], index: int) -> frozenset[GateTag]:
    """The tags the production predicate gives `record` at `/result/candidates/<index>`."""
    from tests.gate_records import evaluate

    (tmp_path / "gate").mkdir(exist_ok=True)
    gate_run = _make_run(tmp_path / "gate", "event", None)
    found = evaluate(gate_run, FIRSTSEEN, record, pointer=f"/result/candidates/{index}",
                     target="H:authentic", family="firstseen")  # fmt: skip
    assert found.warnings == ()
    shutil.rmtree(tmp_path / "gate")
    return found.tags


_A5_HELD: dict[str, tuple[dict[str, Any], ...]] = {
    "crop-covers": (cand("M1", "recompressed", T11),
                    _failed("M2", "crop", covers_subject=True, ai_statements=[AI])),
    "identical": (cand("M1", "recompressed", T11), _failed("M2", "identical", ai_statements=[AI])),
    "keyframe": (cand("M1", "recompressed", T11, keyframe=0),
                 _failed("M2", keyframe=4, ai_statements=[AI])),
    "mirrored": (cand("M1", "recompressed", T11), _failed("M2", mirrored=True, ai_statements=[AI])),
    "flagged-ai-row": (cand("M1", "recompressed", T11),
                       _failed("M2", near_threshold=True, ai_statements=[AI])),
    "flagged-different-ai-row": (cand("M1", "recompressed", T11),
                                 _failed("M2", "different", near_threshold=True,
                                         ai_statements=[AI])),
    "page-less": (cand("M1", "recompressed", T11),
                  _failed("M2", page_url=None, page_origin_basis=None, ai_statements=[AI])),
    "no-basis": (cand("M1", "recompressed", T11),
                 _failed("M2", page_origin_basis=None, ai_statements=[AI])),
    "credited-earliest": (cand("M1", "recompressed", T11, attributions=[CREDIT]),
                          _failed("M2", ai_statements=[AI])),
    "flagged-earliest": (cand("M1", "recompressed", T11, near_threshold=True),
                         _failed("M2", ai_statements=[AI])),
    "no-dated-copy": (cand("M1", "different", T10), cand("M2", "edited", T10),
                      _failed("M3", ai_statements=[AI])),
    "two-failed-one-ai": (cand("M1", "recompressed", T11), _failed("M2"),
                          _failed("M3", "resized", ai_statements=[AI])),
    "ai-and-credit": (cand("M1", "recompressed", T11),
                      _failed("M2", attributions=[CREDIT], ai_statements=[AI])),
}  # fmt: skip


@pytest.mark.parametrize("variant", sorted(_A5_HELD))
@pytest.mark.parametrize("cited", [None, "inferred", "computed"])
def test_a5_no_variant_of_the_failed_ai_copy_hides_its_statement(
    run: RunDir, tmp_path: Path, variant: str, cited: str | None
) -> None:
    """A5 (Holds): a whole-subject candidate (identical, `crop` with `covers_subject`, a
    keyframe of a video, mirrored, a flagged row, a flagged `different` row, page-less or
    without a page basis, beside a credited, a flagged or no dated earliest copy, among other
    failed lookups) whose lookup failed and that carries an AI statement shows exactly
    `NEAR_LIMIT_HOLD` at `/result/earliest` (never `ORIGIN_TRACED` beside it; beside a credited
    earliest copy, whose `ORIGIN_TRACED` only the failed lookup withholds, also `TRACED_HOLD`,
    ADR-0030 section 13); against a signed capture the timeline gives `CONFLICT`, uncited or
    cited there by the agent's `inferred` note or, where the earliest copy exists, by a
    `computed` item."""
    record = rec(*_A5_HELD[variant])
    traced = {C.TRACED_HOLD} if variant == "credited-earliest" else set()
    assert _earliest_gate_tags(tmp_path, record) == frozenset({C.NEAR_LIMIT_HOLD, *traced})
    signed_capture(run)
    write_timeline(run, record)
    if cited == "inferred":
        add(run, kind="inferred", family=None, strength=2.0, file=TIMELINE,
            pointer="/result/earliest", target="H:authentic")  # fmt: skip
    elif cited == "computed":
        if record["earliest"] is None:  # no copy to give an origin: refused, as for a tie
            refused(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
        else:
            held = add(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
            assert set(held.gate_tags) == {C.NEAR_LIMIT_HOLD, *traced}
    result = report(run)
    assert (result.verdict, result.integrity) == ("UNVERIFIED", "CONFLICT")


@pytest.mark.parametrize(
    ("failed", "dated"),
    [(_failed("M2", "crop", covers_subject=False, ai_statements=[AI]),
      cand("M2", "crop", T10, covers_subject=False, ai_statements=[AI])),
     (_failed("M2", "near_duplicate", ai_statements=[AI]),
      cand("M2", "near_duplicate", T10, ai_statements=[AI])),
     (cand("M2", "recompressed", None, archive_status="none", ai_statements=[AI]), None),
     (cand("M2", "recompressed", None, archive_status="digest_mismatch", ai_statements=[AI]),
      None)],
    ids=["crop-not-covering", "near-duplicate", "none", "digest-mismatch"],
)  # fmt: skip
def test_a5_is_as_wide_as_the_earliest_copy_it_stands_for(
    run: RunDir, tmp_path: Path, failed: dict[str, Any], dated: dict[str, Any] | None
) -> None:
    """A5 scope (Holds, rules as written): the hold stands for a copy that may be the earliest
    one. A failed lookup of a row that could never be the earliest copy (a `crop` that does not
    cover the subject, a `near_duplicate`) holds nothing, exactly as the same row archived
    before every copy gives no `ORIGIN_AI`; an answered lookup (`none`, `digest_mismatch`: these
    bytes were never archived) is an answer and holds nothing. The signed capture stays
    `AUTHENTIC` in each case, as it does beside the dated row."""
    clean = cand("M1", "recompressed", T11)
    assert _earliest_gate_tags(tmp_path, rec(clean, failed)) == frozenset()
    if dated is not None:
        assert _earliest_gate_tags(tmp_path, rec(clean, dated)) == frozenset()
    signed_capture(run)
    write_timeline(run, rec(clean, failed))
    assert report(run).verdict == "AUTHENTIC"


def test_a5_a_dated_ai_earliest_copy_beside_a_failed_copy_holds(
    run: RunDir, tmp_path: Path
) -> None:
    """A5 as amended by ADR-0030 section 10 (M6-21; before it: "only where ORIGIN_AI is
    absent", `ORIGIN_AI` kept): a failed copy, with or without an AI statement, beside a dated
    AI earliest copy may be the earlier one, so `/result/earliest` gives no `ORIGIN_AI` and
    shows `NEAR_LIMIT_HOLD` alone (no gate, no corroboration)."""
    ai_first = cand("M1", "recompressed", T11, ai_statements=[AI])
    assert _earliest_gate_tags(tmp_path, rec(ai_first)) == frozenset({C.ORIGIN_AI})
    for failed in (_failed("M2", ai_statements=[AI]), _failed("M2")):
        assert _earliest_gate_tags(tmp_path, rec(ai_first, failed)) == {C.NEAR_LIMIT_HOLD}


_FAILED_AI = (cand("M1", "recompressed", T11, attributions=[CREDIT]),
              _failed("M2", ai_statements=[AI]))  # fmt: skip


def test_a5_the_hold_satisfies_no_capture_gate(run: RunDir) -> None:
    """A5 "satisfies no gate" (Holds): the earliest copy exists (a dated credited copy), so a
    `computed` item can cite `/result/earliest` with that copy's outside origin; it carries the
    hold and, since ADR-0030 section 13 (M6-23), `TRACED_HOLD` (the failed whole copy withholds
    `ORIGIN_TRACED`, B-138 a). With two outside pages for `H:authentic` and the claim, no
    `AUTHENTIC_CAPTURE`: `UNVERIFIED`, no deciding gate; the two holds on one item conflict
    (the run cannot tell whether the credited or the AI-labelled copy came first)."""
    _pages(run, "H:authentic")
    _pages(run, "C1")
    write_timeline(run, rec(*_FAILED_AI))
    held = add(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    assert set(held.gate_tags) == {C.NEAR_LIMIT_HOLD, C.TRACED_HOLD}
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")
    assert found.deciding_gates == []


def _meta_ai(run: RunDir) -> None:
    """A computed item on the subject's own unsigned AI metadata (`META_AI`, origin subject)
    supporting `H:ai_generated`: it decides `AI_GENERATED` only with an outside
    corroboration (8.1 step 2)."""
    write_test_output(run, "out/meta.json", {"tags": ["META_AI"]})
    add(run, file="out/meta.json", family="exif", target="H:ai_generated", origin="subject")


@pytest.mark.parametrize("held", [False, True])
def test_a5_the_holding_copy_never_corroborates_an_ai_declaration(run: RunDir, held: bool) -> None:
    """A5 "no corroboration", 8.1 step 2 (Holds): `META_AI` of the subject and a `computed`
    item citing a timeline's earliest copy (outside origin `domain:site-m1.com`) for
    `H:ai_generated`. Without the failed AI copy the outside item corroborates
    (`AI_GENERATED`); with it the item carries the hold, its origin is excluded, and
    `AI_GENERATED` is not reached: the hold neither corroborates nor becomes an AI gate. The
    earliest copy carries an AI statement (`ORIGIN_AI` in the control): since ADR-0032 Q5 only
    an item that says the picture is AI-made is an origin of the corroboration."""
    _meta_ai(run)
    # No credit: no ORIGIN_TRACED to conflict with; an AI statement: ORIGIN_AI unless held.
    clean = cand("M1", "recompressed", T11, ai_statements=[AI])
    record = rec(clean, _failed("M2", ai_statements=[AI])) if held else rec(clean)
    write_timeline(run, record)
    item = add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    assert (C.NEAR_LIMIT_HOLD in item.gate_tags) is held
    found = report(run)
    if held:
        assert found.verdict != "AI_GENERATED"
        assert found.integrity != "AI_GENERATED"
    else:
        assert found.verdict == "AI_GENERATED"


def test_a5_a_failed_ai_copy_and_outside_pages_never_give_ai_generated(run: RunDir) -> None:
    """A5 "decides no verdict" (Holds): the failed AI copy's timeline cited at
    `/result/earliest` and at the failed row (its own outside origin, `NEAR_DUP` there), plus
    two outside pages for `H:ai_generated` (ratio far above 100): no AI gate tag on any gate
    item, so no `AI_GENERATED`."""
    write_timeline(run, rec(*_FAILED_AI))
    add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    record = rec(*_FAILED_AI)
    row = next(i for i, c in enumerate(record["candidates"]) if c["id"] == "M2")
    add(run, file=TIMELINE, pointer=f"/result/candidates/{row}", target="H:ai_generated")
    _pages(run, "H:ai_generated")
    found = report(run)
    assert found.verdict != "AI_GENERATED"
    assert found.integrity != "AI_GENERATED"
    assert found.deciding_gates == []


# Decided by the maintainer on 2026-11-20 (ADR-0028 Q6, B-196; was a strict [ARCH] xfail).
@pytest.mark.parametrize(
    "rows",
    [(_failed("M1", "edited"), cand("M2", "recompressed", T11)),
     (_failed("M1", "edited", ai_statements=[AI]), cand("M2", "recompressed", T11)),
     (cand("M1", "edited", T11), cand("M2", "recompressed", T11)),
     (cand("M1", "edited", T10), cand("M2", "recompressed", T11), _failed("M3"))],
    ids=["edited-failed", "edited-failed-ai", "edited-same-second", "copy-failed"],
)  # fmt: skip
def test_a5_sibling_an_edited_row_of_unknown_order_holds_like_an_ai_copy(
    run: RunDir, rows: tuple[dict[str, Any], ...]
) -> None:
    """A3/A5 in spirit ("a withheld conflict tag never eases a verdict"; the B-195 shape for
    `LOCAL_EDIT`): beside a signed capture, an uncited timeline whose edited row, dated before
    every copy, would give `LOCAL_EDIT` (`CONFLICT`); when its order is unknown (its lookup or
    a copy's lookup failed, or a same-second tie) the timeline should hold the verdict at
    `UNVERIFIED` (`CONFLICT`), as a tie or a failed AI copy does."""
    signed_capture(run)
    write_timeline(run, rec(*rows))
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")
    edited = _edited_index(rec(*rows))
    assert uncited_note(C.NEAR_LIMIT_HOLD, f"/result/candidates/{edited}") in conflict_note(found)


def _edited_index(record: dict[str, Any]) -> int:
    return next(i for i, c in enumerate(record["candidates"]) if c["class"] == "edited")


def test_q6_an_edited_row_dated_before_every_copy_still_gives_local_edit(tmp_path: Path) -> None:
    """ADR-0028 Q6 keeps the known order: an edited row archived before every copy gives
    `LOCAL_EDIT` (no hold), and one archived after a dated copy gives neither."""
    for rows, expected in (
        ((cand("M1", "edited", T10), cand("M2", "recompressed", T11)), {C.LOCAL_EDIT}),
        ((cand("M1", "edited", T11), cand("M2", "recompressed", T10)), set()),
        ((cand("M1", "edited", T11), cand("M2", "recompressed", T10), _failed("M3")), set()),
    ):
        record = rec(*rows)
        found = _candidate_gate_tags(tmp_path, record, _edited_index(record))
        assert found == frozenset(expected), rows
