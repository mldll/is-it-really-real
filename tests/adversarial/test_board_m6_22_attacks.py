"""Attacks on task M6-22: the clamps by direction and for every intake citation (ADR-0030
section 12, wording R-11, EVIDENCE-RULES section 3).

Invariant under attack (EVIDENCE-RULES section 3): a clamp to 2 spares an item only when its
cited record shows the claim's value in the item's own direction. (1) `match`/`firstseen` on a
time claim: spared only when contradicting with `EARLIER_COPY` or `FACTCHECK_MATCH`. (2) Any
item citing an `irr.intake/1` record on a time or place claim: spared when supporting with
`C2PA_CAPTURE`, or contradicting without `C2PA_CAPTURE` while the record signs a value of the
claim's kind, i.e. "the cited file would carry `C2PA_CAPTURE` for `H:authentic`" and its active
manifest signs a zoned capture time, a stand-in signature time, or a GPS position.

Failing tests are bugs (the code breaks the approved wording); strict xfails are rule gaps for
the maintainer (the code follows the wording, which allows a verdict the principle forbids);
the rest are attacks that failed (the invariant holds).
"""

from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_store import load_board, save_board
from irr_common.envelope import InputRef
from irr_common.gates import intake as intake_gate
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import FakeArchive
from tests.adversarial.test_board_m3_06_attacks import SITE_A, add, at, make_run, timeline
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import (
    AI,
    CAPTURE,
    act,
    declaration,
    manifest,
    record,
    result,
    signed,
    store,
)
from tests.test_m6_20_strength import DAY
from tests.test_m6_22_clamps import INTAKE, OTHER_DAY, captured, signed_run

INSIDE = "2025-11-20T06:12:00Z"  # inside DAY
BEFORE = "2025-11-18T06:12:00Z"  # before DAY's start
AFTER = OTHER_DAY  # after DAY's end
ADD_INTAKE = {"kind": "computed", "family": "c2pa", **INTAKE}


def weak_earlier_copy(run: RunDir, media: MediaFixtures) -> None:
    """A contradicting gate item at 1.5 that carries `EARLIER_COPY` (a copy archived in 2020)."""
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20200101000000"})  # fmt: skip
    item = add(run, target="C1", direction="contradicts", strength=1.5, file=rel,
               pointer=at(doc, "a.jpg"))  # fmt: skip
    assert "EARLIER_COPY" in item.gate_tags


def codes(run: RunDir) -> list[str]:
    result_, _ = check_board(load_board(run), run)
    return [v.code for v in result_.violations]


def hand_edit(run: RunDir, eid: str, **update: Any) -> None:
    board = load_board(run)
    items = [e.model_copy(update=update) if e.id == eid else e for e in board.evidence]
    board = board.model_copy(update={"evidence": items})
    save_board(run, board, expected_revision=board.revision)


# === Broken: a record the predicate does not read still "signs" a value =====================


def non_tracing_intake(tmp_path: Path, media: MediaFixtures) -> tuple[RunDir, str]:
    """A run whose subject is `media.camera`, plus a recorded `irr.intake/1` output of another
    file placed in `input/` (not a subject file): the output does not trace to the subject, so
    `evaluate_gate_bytes` gives it no tags (`UNTRACED_ENVELOPE`). Its record is a `Trusted`
    capture signed the day after the claim."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    other = run.copy_input(media.recompressed)
    rec = record(store("Trusted", captured(AFTER)), path=other.path, sha256=other.sha256)
    inputs = [InputRef(path=other.path, sha256=other.sha256)]
    write_test_output(run, "intake/other.json", result(rec), inputs=inputs, schema="irr.intake/1")
    return run, "intake/other.json"


def test_an_intake_record_that_does_not_trace_to_the_subject_signs_no_value(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """EVIDENCE-RULES section 3, clamp (2): "a record signs a value of a claim's kind when the
    cited file would carry C2PA_CAPTURE for H:authentic". A recorded intake output that does not
    trace to the subject gets no tags at all (EVIDENCE-RULES section 4, ADR-0011), so it would
    not carry `C2PA_CAPTURE`; yet `board_gates.signs_claim_value` skips the tracing check that
    `evaluate_gate_bytes` applies, and a `read` item quoting it against the time claim keeps 10
    (the same record cited for the claim is clamped: tags are empty)."""
    run, rel = non_tracing_intake(tmp_path, media)
    item = add(run, target="C1", direction="contradicts", kind="read", family=None,
               strength=10.0, file=rel, pointer="/result/files/0", origin=None,
               quote="digitalCapture")  # fmt: skip
    assert item.gate_tags == []
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_a_non_tracing_intake_record_with_a_weak_earlier_copy_is_no_out_of_context(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Same invariant, at the verdict: ADR-0030 section 12 rejected option (b) because "an
    inflated contradiction from a record that signs nothing would keep 20 and, with a weak
    tagged contradiction, reach OUT_OF_CONTEXT". A record the predicate does not read signs
    nothing; with it at 10 and an `EARLIER_COPY` row at 1.5, C1 scores -ln(15) <= -T."""
    run, rel = non_tracing_intake(tmp_path, media)
    add(run, target="C1", direction="contradicts", kind="read", family=None, strength=10.0,
        file=rel, pointer="/result/files/0", origin=None, quote="digitalCapture")  # fmt: skip
    weak_earlier_copy(run, media)
    report = run_verdict(run)
    assert report.verdict != "OUT_OF_CONTEXT", report.notes


# === Rule gaps (strict xfail): the wording allows what the principle forbids ===============


@pytest.mark.xfail(
    strict=True,
    reason="rule gap (wording R-11 / ADR-0030 section 6): a bare capture's signature time is an "
    "upper bound of the capture, so one after the claim's end does not contradict the claim; "
    "R-11 counts it as a signed value outside the claim and the contradiction keeps 20",
)
def test_a_signature_time_after_the_claim_is_no_signed_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Principle of EVIDENCE-RULES section 3: a clamp spares an item only when its record shows
    the claim's value in the item's own direction. A signature time after the claimed day is
    an upper bound consistent with a capture on that day (ADR-0030 section 6), so it shows
    nothing against the claim; only one before the claim's start does."""
    run = signed_run(tmp_path, media, captured(None, signature=AFTER))
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_holds_a_signature_time_before_the_claim_keeps_its_weight_against_it(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Counterpart of the gap above: an upper bound before the claim's start does contradict."""
    run = signed_run(tmp_path, media, captured(None, signature=BEFORE))
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (item.strength, item.clamp) == (20.0, None)


@pytest.mark.xfail(
    strict=True,
    reason="rule gap (wording R-11): a manifest that signs two capture times, one inside the "
    "claim and one outside, has no C2PA_CAPTURE and signs a value, so the contradiction keeps "
    "20 while the same record also shows the claim's value",
)
def test_a_record_that_also_signs_the_claimed_time_gives_no_full_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """EVIDENCE-RULES section 3: spared only when the record shows the claim's value in the
    item's direction. The `c2pa.created` action's `when` lies inside the claim and the EXIF
    assertion's `DateTimeOriginal` outside: the record shows the claimed day and another one,
    yet only the contradiction survives, at full weight."""
    mixed = manifest("urn:active", act(dst=CAPTURE, when=INSIDE),
                     capture=signed(exif="2025:11:21 14:12:00", offset="+08:00"))  # fmt: skip
    run = signed_run(tmp_path, media, mixed)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    supporting = add(run, target="C1", **ADD_INTAKE)
    assert (supporting.strength, supporting.clamp) == (2.0, "unsigned_value")
    assert (against.strength, against.clamp) == (2.0, "unsigned_value")


@pytest.mark.xfail(
    strict=True,
    reason="rule gap (wording R-11 vs ADR-0013 sections 5-6): the spared contradiction rests on "
    "a signed capture whose record also declares AI in the file's metadata (META_AI, a conflict "
    "pair with C2PA_CAPTURE for H:authentic); the claim item carries no C2PA_CAPTURE, so no "
    "pair is shown and a weak EARLIER_COPY row reaches OUT_OF_CONTEXT instead of CONFLICT",
)
def test_a_signed_value_from_a_conflicting_record_cannot_decide_out_of_context(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """EVIDENCE-RULES 8.1 step 1 and ADR-0013 section 5: a citation cannot keep the signed
    capture of a file and leave out the AI declaration that conflicts with it. Clamp (2) treats
    the record as a signed capture ("would carry C2PA_CAPTURE for H:authentic"), and its
    signed time outside the claim keeps 20; citing the same record for `H:authentic` gives
    `CONFLICT`, citing it only against the claim gives `OUT_OF_CONTEXT`."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    rec = record(store("Trusted", captured(AFTER)), [declaration()], path=subject.path,
                 sha256=subject.sha256)  # fmt: skip
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (against.gate_tags, against.strength) == (["META_AI"], 20.0)
    weak_earlier_copy(run, media)
    report = run_verdict(run)
    assert report.verdict == "UNVERIFIED", report.notes


@pytest.mark.xfail(
    strict=True,
    reason="rule gap (wording R-11): clamp (2) names irr.intake/1 only; irr.keyframes/1 counts "
    "in the intake group and records the container creation_time, which anyone can set, and a "
    "read item quoting it for a time claim keeps 10",
)
def test_a_container_creation_time_is_no_signed_value(tmp_path: Path, media: MediaFixtures) -> None:
    """EVIDENCE-RULES section 3, last sentence of clamp (2): "A time or GPS position that the
    manifest does not sign (EXIF or XMP of the file) is never a signed value, whatever family
    cites it." A video's `creation_time` (`irr.keyframes/1`, origin `subject`, group
    `irr.intake/1`) is a time of the file the manifest does not sign, yet it escapes the clamp
    because the item cites another schema of the same group."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    video = {
        "duration_s": 3.0, "width": 64, "height": 48, "codec": "h264", "fps": 25.0,
        "rotation": 0, "creation_time": {"text": INSIDE, "untrusted": True},
        "ffmpeg_version": "6.1.1",
    }  # fmt: skip
    keyframes = {"video": video, "frames": [], "dropped_duplicates": 0, "capped": False}
    rel = "intake/keyframes/0123abcd/keyframes.json"
    write_test_output(run, rel, keyframes, schema="irr.keyframes/1")
    item = add(run, target="C1", kind="read", family=None, strength=10.0, file=rel,
               pointer="/result/video", origin=None, quote=INSIDE)  # fmt: skip
    assert item.strength == 2.0


# === Holds: a contradiction is kept only when the record truly signs a value ===============


@pytest.mark.parametrize(
    ("active", "state", "ingredients", "fields"),
    [
        (captured(AFTER), "Valid", [], {}),
        (captured(AFTER), "Invalid", [], {}),
        (captured(AFTER, failures=["claimSignature.mismatch"]), "Trusted", [], {}),
        (captured(AFTER), "Trusted", [], {"truncated": True}),
        (captured(AFTER), "Trusted", [], {"dropped": 1}),
        (captured(AFTER), "Trusted",
         [manifest("urn:parent", act(dst=CAPTURE), relationship="parentOf",
                   parent="urn:active")], {}),
        (captured(AFTER), "Trusted",
         [manifest("urn:p1", act(dst=CAPTURE), relationship="parentOf", parent="urn:active"),
          manifest("urn:p2", act(dst=CAPTURE), relationship="parentOf", parent="urn:active")],
         {}),
        ({**manifest("urn:active", act(dst=CAPTURE, when=AFTER), act(name="c2pa.edited",
                                                                       dst=AI)),
          "signature_time": None}, "Trusted", [], {}),
        (captured(None, signature=AFTER), "Trusted",
         [manifest("urn:part", act(dst=CAPTURE), relationship="componentOf",
                   parent="urn:active")], {}),
        (captured(None, signature=AFTER, plain=["componentOf"]), "Trusted", [], {}),
        ({**captured(None, signature=AFTER),
          "actions": [act(dst=CAPTURE), act(name="c2pa.color_adjustments")]}, "Trusted", [], {}),
        (captured("2025-11-21T06:12:00+25:00"), "Trusted", [], {}),
        (captured("2025-11-21T06:12:00"), "Trusted", [], {}),
        (captured(None, signature="2025-11-21T06:12:00"), "Trusted", [], {}),
    ],
    ids=[
        "valid", "invalid", "manifest-failure", "truncated", "dropped", "parent-manifest",
        "fork", "ai-edit-action", "signature-with-component-manifest",
        "signature-with-plain-component", "signature-of-an-edit", "offset-out-of-range",
        "zone-less-when", "zone-less-signature",
    ],
)  # fmt: skip
def test_holds_a_record_that_signs_no_usable_value_clamps_a_contradiction(
    tmp_path: Path,
    media: MediaFixtures,
    active: dict[str, Any],
    state: str,
    ingredients: list[dict[str, Any]],
    fields: dict[str, Any],
) -> None:
    """Clamp (2): a contradiction is spared only when the record would carry `C2PA_CAPTURE` for
    `H:authentic` and signs a zoned time or a stand-in signature time (bare capture only)."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    rec = record(store(state, active, ingredients, **fields), path=subject.path,
                 sha256=subject.sha256)  # fmt: skip
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


@pytest.mark.parametrize(
    "tools",
    [
        {"trust_list_sha256": "0" * 64},
        {"ai_rules_sha256": "0" * 64},
        {"source_types_sha256": "0" * 64},
        {"source_types_sha256": None},
    ],
    ids=["trust-list", "ai-rules", "source-types", "no-source-types"],
)
def test_holds_a_record_measured_with_other_tables_signs_no_value(
    tmp_path: Path, media: MediaFixtures, tools: dict[str, Any]
) -> None:
    """Clamp (2): a record the predicate does not read (other tables, `GATES_CHANGED` cause)
    signs no value."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    rec = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec, tools=tools), schema="irr.intake/1")
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_holds_a_record_whose_trust_list_hash_differs_from_the_envelope_signs_no_value(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    c2pa = {**store("Trusted", captured(AFTER)), "trust_list_sha256": "0" * 64}
    rec = record(c2pa, path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


@pytest.mark.parametrize(
    "pointer",
    [None, "/result", "/result/files", "/result/files/0/c2pa", "/result/files/0/c2pa/active"],
)
def test_holds_a_pointer_other_than_a_file_record_signs_no_value(
    tmp_path: Path, media: MediaFixtures, pointer: str | None
) -> None:
    run = signed_run(tmp_path, media, captured(AFTER))
    item = add(run, target="C1", direction="contradicts", kind="computed", family="c2pa",
               file="intake/intake.json", pointer=pointer, origin=None)  # fmt: skip
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


@pytest.mark.parametrize("what", ["path", "sha256"])
def test_holds_a_record_of_a_file_outside_the_envelope_inputs_signs_no_value(
    tmp_path: Path, media: MediaFixtures, what: str
) -> None:
    """A record whose path or sha256 is not among the envelope's inputs is not read."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    ident = {"path": subject.path, "sha256": subject.sha256}
    ident[what] = "input/elsewhere.jpg" if what == "path" else "0" * 64
    good = record(path=subject.path, sha256=subject.sha256)
    bad = record(store("Trusted", captured(AFTER)), path=ident["path"], sha256=ident["sha256"])
    write_test_output(run, "intake/intake.json", result(good, bad), schema="irr.intake/1")
    item = add(run, target="C1", direction="contradicts", kind="computed", family="c2pa",
               file="intake/intake.json", pointer="/result/files/1", origin=None)  # fmt: skip
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_holds_a_place_claim_signed_only_in_exif_is_clamped(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """The file's own GPS (`metadata.capture`, not signed) is never a signed value."""
    run = signed_run(tmp_path, media, captured(AFTER))
    item = add(run, target="C2", direction="contradicts", **ADD_INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_holds_a_copy_of_the_intake_record_at_another_path_is_still_clamped(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Clamp (2) is keyed on the cited schema, not the path: a second recorded intake output
    of the same file that signs nothing in the day clamps both ways."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    rec = record(store("Trusted", captured(None)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/copy.json", result(rec), schema="irr.intake/1")
    fields = {"kind": "computed", "family": "metadata", "file": "intake/copy.json",
              "pointer": "/result/files/0", "origin": None}  # fmt: skip
    for direction in ("supports", "contradicts"):
        item = add(run, target="C1", direction=direction, **fields)
        assert (item.strength, item.clamp) == (2.0, "unsigned_value"), direction


def test_holds_stated_cost_a_signed_time_outside_the_claim_with_a_weak_earlier_copy(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """ADR-0030 "Consequences", section 12, stated cost: a contradiction with a signed value
    outside the claim keeps its strength and, beside a contradicting gate item carrying
    `EARLIER_COPY`, can reach `OUT_OF_CONTEXT`. Without the earlier copy it cannot (no
    contradiction tag on a gate item, EVIDENCE-RULES 8.2)."""
    run = signed_run(tmp_path, media, captured(AFTER))
    add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert run_verdict(run).claims["C1"] == "UNVERIFIED"
    weak_earlier_copy(run, media)
    assert run_verdict(run).verdict == "OUT_OF_CONTEXT"


# === Holds: add and check agree =============================================================


def test_holds_check_accepts_a_kept_contradiction(tmp_path: Path, media: MediaFixtures) -> None:
    run = signed_run(tmp_path, media, captured(AFTER))
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert item.strength == 20.0
    result_, _ = check_board(load_board(run), run)
    assert not result_.violations
    assert not [i for i in result_.issues if i.code == "STRENGTH_CLAMPED"]


@pytest.mark.parametrize(
    ("active", "direction", "flipped"),
    [
        (captured(INSIDE), "supports", "contradicts"),  # C2PA_CAPTURE spares a support only
        (captured(AFTER), "contradicts", "supports"),  # a signed value outside spares against
    ],
    ids=["capture-flipped-to-against", "outside-flipped-to-for"],
)
def test_holds_a_hand_flipped_direction_is_unclamped(
    tmp_path: Path, media: MediaFixtures, active: dict[str, Any], direction: str, flipped: str
) -> None:
    """`STRENGTH_UNCLAMPED`: check recomputes the clamp with the item's stored direction."""
    run = signed_run(tmp_path, media, active)
    item = add(run, target="C1", direction=direction, **ADD_INTAKE)
    assert (item.strength, item.clamp) == (20.0, None)
    assert codes(run) == []
    hand_edit(run, item.id, direction=flipped)
    assert codes(run) == ["STRENGTH_UNCLAMPED"]


def test_holds_a_hand_flipped_earlier_copy_is_unclamped(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20200101000000"})  # fmt: skip
    item = add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    assert (item.strength, item.clamp) == (20.0, None)
    hand_edit(run, item.id, direction="supports")
    assert codes(run) == ["STRENGTH_UNCLAMPED"]


def test_holds_a_hand_lifted_clamp_on_a_non_signing_contradiction_is_unclamped(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = signed_run(tmp_path, media, captured(None))
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")
    hand_edit(run, item.id, strength=20.0, strength_requested=None, clamp=None)
    assert codes(run) == ["STRENGTH_UNCLAMPED"]


def test_holds_a_kept_contradiction_whose_record_stops_being_read_is_a_violation(
    tmp_path: Path, media: MediaFixtures, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The item's tags stay empty when the installed trust anchors change (no `GATES_CHANGED`),
    but the record is no longer read, so it signs no value: check must not let the 20 stand."""
    run = signed_run(tmp_path, media, captured(AFTER))
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (item.gate_tags, item.strength) == ([], 20.0)
    monkeypatch.setattr(intake_gate, "installed_trust_sha256", lambda: "f" * 64)
    assert "STRENGTH_UNCLAMPED" in codes(run)


def test_holds_the_order_of_items_does_not_change_the_verdict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    verdicts = []
    for n, order in enumerate((("contradicts", "supports"), ("supports", "contradicts"))):
        run = signed_run(tmp_path / str(n), media, captured(AFTER))
        for direction in order:
            add(run, target="C1", direction=direction, **ADD_INTAKE)
        report = run_verdict(run)
        verdicts.append((report.verdict, report.claims, report.scores))
    assert verdicts[0] == verdicts[1]
