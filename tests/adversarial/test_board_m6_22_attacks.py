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
from irr_common.board_model import Board, GateTag, PlaceValue, Subject, TimeValue, add_claim
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.gates import intake as intake_gate
from irr_common.intake_model import haversine_m
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import FakeArchive
from tests.adversarial.test_board_m3_06_attacks import (
    RUN_ID,
    SITE_A,
    add,
    at,
    make_run,
    timeline,
)
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import (
    AI,
    CAPTURE,
    COMPOSITE,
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


# === Former rule gaps of R-11, closed by R-11b (ADR-0030 section 12.4) ======================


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
    # R-11b (ADR-0030 section 12.4 (a)): a record that also declares AI signs no value.
    assert (against.gate_tags, against.strength) == (["META_AI"], 2.0)
    weak_earlier_copy(run, media)
    report = run_verdict(run)
    assert report.verdict == "UNVERIFIED", report.notes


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


# === R-11b re-audit ===========================================================================
#
# Wording R-11b (ADR-0030 section 12.4): (1) clamp (2) covers every record of the intake group;
# (2) a contradicting item is spared only when the record signs values of the claim's kind,
# every one outside the claim, a stand-in signature time only before the claim's start;
# (3) a record that carries `C2PA_AI`, `C2PA_AI_EDIT` or `META_AI`, or was read without
# exiftool, signs no value.

START, END = "2025-11-19T16:00:00Z", "2025-11-20T15:59:59Z"  # DAY
NS_BEFORE = "2025-11-19T15:59:59.999999999Z"  # 1 ns before START
NS_AFTER = "2025-11-20T15:59:59.000000001Z"  # 1 ns after END
US_BEFORE = "2025-11-19T15:59:59.999999Z"  # 1 us before START
US_AFTER = "2025-11-20T15:59:59.000001Z"  # 1 us after END
END_NS_ZEROS = "2025-11-20T15:59:59.000000000Z"  # END written with nine digits
MEMORIAL = (25.033, 121.5654)  # the centre of `signed_run`'s place claim C2


def kept(item: Any) -> bool:
    """Whether `item` kept its requested 20 (no clamp); asserts it is one or the other."""
    assert (item.strength, item.clamp) in ((20.0, None), (2.0, "unsigned_value")), item
    return item.clamp is None


def both_ways(run: RunDir, target: str = "C1") -> tuple[bool, bool]:
    """(kept supporting, kept contradicting) for a `c2pa` item citing file 0 of the record."""
    supporting = add(run, target=target, **ADD_INTAKE)
    against = add(run, target=target, direction="contradicts", **ADD_INTAKE)
    return kept(supporting), kept(against)


# --- Bugs (conservative): a signed time outside the claim by less than a microsecond ----------


@pytest.mark.parametrize("when", [NS_BEFORE, NS_AFTER], ids=["1ns-before", "1ns-after"])
def test_a_signed_time_one_nanosecond_outside_the_claim_keeps_the_contradiction(
    tmp_path: Path, media: MediaFixtures, when: str
) -> None:
    """EVIDENCE-RULES section 3, clamp (2), R-11b (2): a contradicting item is spared when "the
    record signs a value of the claim's kind, every one outside the claim". A signed time 1 ns
    before the claim's start, or 1 ns after its end, lies outside the claim. `signs_value`
    tests "outside" with the wrong ends of the microsecond interval of `_span`
    (`hi < start or lo > end`); with a whole-microsecond claim the exact test is
    `lo < start or hi > end`. The record is clamped both ways: the claim's `C2PA_CAPTURE` test is
    exact, so the record shows neither the claim nor its contradiction. Only lowers a strength
    (never a forbidden verdict), but it is not the approved wording."""
    run = signed_run(tmp_path, media, captured(when))
    assert both_ways(run) == (False, True)


def test_a_signature_time_one_nanosecond_before_the_claim_keeps_the_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11b (2): "a signature time standing in for a capture time counts only when it lies
    before the claim's start". 1 ns before the start lies before it; `signs_value` compares the
    interval's ceiling (`signature[1] < start`), which equals the start, so the item is clamped."""
    run = signed_run(tmp_path, media, captured(None, signature=NS_BEFORE))
    assert both_ways(run) == (False, True)


# --- Holds: the edges of a time claim ---------------------------------------------------------


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (START, (True, False)),
        (END, (True, False)),
        (END_NS_ZEROS, (True, False)),
        (US_BEFORE, (False, True)),
        (US_AFTER, (False, True)),
    ],
    ids=["at-start", "at-end", "at-end-nine-digits", "1us-before", "1us-after"],
)
def test_holds_a_signed_time_at_the_edges_of_the_claim(
    tmp_path: Path, media: MediaFixtures, when: str, expected: tuple[bool, bool]
) -> None:
    """Clamp (2): a time on the claim's closed interval spares support only; one a whole
    microsecond outside spares the contradiction only. Never both."""
    run = signed_run(tmp_path, media, captured(when))
    assert both_ways(run) == expected


@pytest.mark.parametrize("when", [NS_BEFORE, NS_AFTER], ids=["1ns-before", "1ns-after"])
def test_holds_a_time_one_nanosecond_outside_never_supports_the_claim(
    tmp_path: Path, media: MediaFixtures, when: str
) -> None:
    """The safe half of the nanosecond case: no `C2PA_CAPTURE`, so support is clamped."""
    run = signed_run(tmp_path, media, captured(when))
    supporting = add(run, target="C1", **ADD_INTAKE)
    assert (supporting.gate_tags, kept(supporting)) == ([], False)


@pytest.mark.parametrize(
    ("signature", "expected"),
    [(START, (True, False)), (US_BEFORE, (False, True)), (END, (True, False))],
    ids=["at-start", "1us-before", "at-end"],
)
def test_holds_a_signature_time_at_the_edges_of_the_claim(
    tmp_path: Path, media: MediaFixtures, signature: str, expected: tuple[bool, bool]
) -> None:
    """R-11b (2): a stand-in signature time at the start is inside the claim (support only);
    one a microsecond before contradicts only."""
    run = signed_run(tmp_path, media, captured(None, signature=signature))
    assert both_ways(run) == expected


def test_holds_two_signed_times_disagreeing_on_the_zone_clamp_the_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11b (2), "every one": a `DateTimeOriginal` whose own zone disagrees with
    `OffsetTimeOriginal` (B-061) is left out of the spans but still signed, so the record cannot
    show every signed time outside the claim."""
    active = {**captured(), "signed_capture": signed(exif=INSIDE, offset="+08:00")}
    run = signed_run(tmp_path, media, active)
    assert both_ways(run) == (False, False)


# --- Holds: a place claim at exactly its radius -----------------------------------------------


@pytest.mark.parametrize(("edge", "expected"), [(0, (True, False)), (-1, (False, True))],
                         ids=["at-radius", "one-float-beyond-radius"])  # fmt: skip
def test_holds_a_signed_position_at_exactly_the_radius(
    tmp_path: Path, media: MediaFixtures, edge: int, expected: tuple[bool, bool]
) -> None:
    """Clamp (2) for a place claim: `C2PA_CAPTURE` matches at `distance <= radius_m` and the
    contradiction is spared at `distance > radius_m`, from one `haversine_m` call each. A radius
    equal to the distance is a match only; the next float below it a contradiction only."""
    import math

    gps = (25.04, 121.5654)
    distance = haversine_m(*MEMORIAL, *gps)
    radius = distance if edge == 0 else math.nextafter(distance, 0.0)
    place = PlaceValue(lat=MEMORIAL[0], lon=MEMORIAL[1], radius_m=radius)
    run = signed_run(tmp_path, media, captured(capture=signed(lat=gps[0], lon=gps[1])),
                     place=place)  # fmt: skip
    assert both_ways(run, "C2") == expected


# --- Holds: AI-side tags of the cited record (R-11b (3)) -------------------------------------


@pytest.mark.parametrize(
    ("active", "ingredients"),
    [
        # A generative edit recorded on the active capture manifest itself.
        (manifest("urn:active", act(dst=CAPTURE, when=AFTER), act("c2pa.edited", dst=COMPOSITE)),
         []),
        # A chain: the active capture's parent manifest records the generative edit.
        (manifest("urn:active", act(dst=CAPTURE, when=AFTER)),
         [manifest("urn:parent", act(dst=CAPTURE), act("c2pa.edited", dst=COMPOSITE),
                   relationship="parentOf", parent="urn:active")]),
        # An AI component placed into the capture.
        (manifest("urn:active", act(dst=CAPTURE, when=AFTER)),
         [manifest("urn:part", act(dst=AI), relationship="componentOf", parent="urn:active")]),
    ],
    ids=["edit-on-active", "edit-on-chain", "ai-component"],
)  # fmt: skip
def test_holds_a_record_with_a_generative_edit_signs_no_value(
    tmp_path: Path,
    media: MediaFixtures,
    active: dict[str, Any],
    ingredients: list[dict[str, Any]],
) -> None:
    """R-11b (3): a record carrying `C2PA_AI_EDIT` signs nothing. Every such record also fails
    `C2PA_CAPTURE` for `H:authentic` (an AI-involved type is not capture-compatible; a chain
    means a `parentOf` ingredient), so the AI-side test is a second, redundant barrier."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    rec = record(store("Trusted", active, ingredients), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is False


# --- Holds: a keyframes record of another file ------------------------------------------------


@pytest.mark.parametrize("traced", [True, False], ids=["traced", "of-another-file"])
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_holds_a_keyframes_record_of_another_file_is_clamped(
    tmp_path: Path, media: MediaFixtures, traced: bool, direction: str
) -> None:
    """R-11b (1): `irr.keyframes/1` registers no signed-value function, so every item citing
    one on a time claim is clamped, whatever video it describes."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    other = run.copy_input(media.recompressed)
    video = {
        "duration_s": 3.0, "width": 64, "height": 48, "codec": "h264", "fps": 25.0,
        "rotation": 0, "creation_time": {"text": AFTER, "untrusted": True},
        "ffmpeg_version": "6.1.1",
    }  # fmt: skip
    keyframes = {"video": video, "frames": [], "dropped_duplicates": 0, "capped": False}
    rel = "intake/keyframes/0123abcd/keyframes.json"
    inputs = None if traced else [InputRef(path=other.path, sha256=other.sha256)]
    write_test_output(run, rel, keyframes, schema="irr.keyframes/1", inputs=inputs)
    item = add(run, target="C1", direction=direction, kind="read", family=None, strength=10.0,
               file=rel, pointer="/result/video", origin=None, quote=AFTER)  # fmt: skip
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


# --- Holds: add and check -----------------------------------------------------------------


def test_holds_a_hand_edited_cited_schema_does_not_escape_the_clamp(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """A hand edit that drops `cited_schema` to lift clamp (2) leaves a board that no longer
    loads (a `computed` item citing an envelope needs its schema), so no verdict uses it."""
    run = signed_run(tmp_path, media, captured(None))
    item = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(item) is False
    hand_edit(run, item.id, cited_schema=None, strength=20.0, strength_requested=None,
              clamp=None)  # fmt: skip
    with pytest.raises(BadInputError, match="cited_schema is needed"):
        load_board(run)


# --- Several subject files -------------------------------------------------------------------


def two_file_run(
    tmp_path: Path,
    media: MediaFixtures,
    first: dict[str, Any] | None,
    second: dict[str, Any] | None,
    *,
    second_declares_ai: bool = False,
) -> RunDir:
    """A run whose subject is two files (`media.camera`, `media.no_meta`) with the day claim C1
    and one intake record of both: file 0's C2PA store `first`, file 1's `second` (and an AI
    declaration in file 1's own metadata when `second_declares_ai`)."""
    run = RunDir.create(tmp_path / "runs", media.camera, run_id=RUN_ID)
    files = [run.copy_input(media.camera), run.copy_input(media.no_meta)]
    subject = Subject(files=files, claimed_context=UntrustedText(text="X"))
    board = Board(mode="media", run_id=RUN_ID, revision=0, subject=subject)
    board, _ = add_claim(board, "time", "A time claim.", TimeValue.model_validate(DAY))
    save_board(run, board, expected_revision=0)
    recs = [
        record(first, path=files[0].path, sha256=files[0].sha256),
        record(second, [declaration()] if second_declares_ai else [], path=files[1].path,
               sha256=files[1].sha256),
    ]  # fmt: skip
    write_test_output(run, "intake/intake.json", result(*recs), schema="irr.intake/1")
    return run


def ai_beside_capture(tmp_path: Path, media: MediaFixtures, ai: str) -> RunDir:
    """`two_file_run` with file 0 a clean signed capture of the next day and file 1 declaring
    AI in its own metadata (`meta-ai`) or a signed AI picture (`c2pa-ai`)."""
    second = store("Trusted", manifest("urn:ai", act(dst=AI))) if ai == "c2pa-ai" else None
    return two_file_run(tmp_path, media, store("Trusted", captured(AFTER)), second,
                        second_declares_ai=ai == "meta-ai")  # fmt: skip


def weak_earlier_copy_of_file_0(
    run: RunDir, media: MediaFixtures, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`weak_earlier_copy` on a two-file subject: `match.py` compares with subject file 0."""
    import match

    from tests.adversarial import test_board_m3_06_attacks as m3_06

    first = load_board(run).subject.files[0].path

    def run_match(run_: RunDir, *fetches: str, out: str | None = None) -> str:
        _, path = match.run_match(run_, fetches=list(fetches), file=first, out=out)
        return run_.relative(path)

    monkeypatch.setattr(m3_06, "run_match", run_match)
    weak_earlier_copy(run, media)


@pytest.mark.parametrize("ai", ["meta-ai", "c2pa-ai"])
def test_holds_a_capture_of_one_file_conflicts_with_an_ai_file_for_h_authentic(
    tmp_path: Path, media: MediaFixtures, ai: str
) -> None:
    """Premise of the gap below (EVIDENCE-RULES 8.1 step 1): file 0 cited for `H:authentic`
    carries `C2PA_CAPTURE`, and the uncited AI tag of file 1 makes it `CONFLICT`."""
    run = ai_beside_capture(tmp_path, media, ai)
    probe = add(run, target="H:authentic", **ADD_INTAKE)
    assert probe.gate_tags == ["C2PA_CAPTURE"]
    assert run_verdict(run).integrity == "CONFLICT"


@pytest.mark.parametrize("ai", ["meta-ai", "c2pa-ai"])
def test_a_signed_capture_of_one_file_beside_an_ai_file_cannot_decide_out_of_context(
    tmp_path: Path, media: MediaFixtures, monkeypatch: pytest.MonkeyPatch, ai: str
) -> None:
    """R-11b (3), ADR-0030 section 12.4 (a), and EVIDENCE-RULES 8.1 step 1 ("a capture of one
    subject file conflicts with an AI declaration or a watermark of another"): file 0 is a clean
    signed capture of the next day, file 1 of the same subject declares AI (`META_AI`) or is a
    signed AI picture (`C2PA_AI`). Citing file 0 for `H:authentic` gives `CONFLICT` (holds test
    above); citing it only against the time claim keeps 20 and, with a weak earlier copy (1.5),
    gives `OUT_OF_CONTEXT`: the case 12.4 (a) closed for one file, open across files."""
    run = ai_beside_capture(tmp_path, media, ai)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    weak_earlier_copy_of_file_0(run, media, monkeypatch)
    report = run_verdict(run)
    assert kept(against) is False or report.verdict != "OUT_OF_CONTEXT", report.notes


def test_one_subject_file_signing_the_claimed_time_holds_back_a_contradiction_of_another(
    tmp_path: Path, media: MediaFixtures, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-11b (2) and ADR-0030 section 12.4 (c): "a record contradicts only when every signed
    value lies outside the claim", and EVIDENCE-RULES section 1: every rule covers all subject
    files. File 0 signs the next day, file 1 of the same subject signs the claimed day (it would
    carry `C2PA_CAPTURE` for C1). A contradiction citing file 0 keeps 20 and, with a weak
    earlier copy, gives `OUT_OF_CONTEXT` while the subject signs the claimed time too."""
    run = two_file_run(tmp_path, media, store("Trusted", captured(AFTER)),
                       store("Trusted", captured(INSIDE)))  # fmt: skip
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    weak_earlier_copy_of_file_0(run, media, monkeypatch)
    report = run_verdict(run)
    assert kept(against) is False or report.verdict != "OUT_OF_CONTEXT", report.notes


# --- A second reading of the cited file --------------------------------------------------------


def two_readings(tmp_path: Path, media: MediaFixtures) -> RunDir:
    """A run with two latest intake outputs of the one subject file: `intake/intake.json`, a
    clean signed capture of the next day, and `intake/second.json`, the same store whose
    reading also found an AI declaration in the file's own metadata (another exiftool version,
    say)."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    path, sha256 = subject.path, subject.sha256
    clean = record(store("Trusted", captured(AFTER)), path=path, sha256=sha256)
    declared = record(store("Trusted", captured(AFTER)), [declaration()], path=path, sha256=sha256)
    write_test_output(run, "intake/intake.json", result(clean), schema="irr.intake/1")
    write_test_output(run, "intake/second.json", result(declared), schema="irr.intake/1")
    return run


def test_holds_an_uncited_second_reading_declaring_ai_conflicts_for_h_authentic(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Premise of the gap below (EVIDENCE-RULES 8.1 step 1, "citing only a fallback reading of
    a file never hides what an exiftool reading of it shows"): the clean reading cited for
    `H:authentic` meets the uncited `META_AI` of the second reading."""
    run = two_readings(tmp_path, media)
    probe = add(run, target="H:authentic", **ADD_INTAKE)
    assert probe.gate_tags == ["C2PA_CAPTURE"]
    assert run_verdict(run).integrity == "CONFLICT"


def test_a_clean_reading_beside_one_that_declares_ai_cannot_decide_out_of_context(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11b (3), ADR-0030 section 12.4 (a): a record that declares AI signs no value. Here the
    file's second latest reading declares AI; citing the clean reading against the time claim
    keeps 20 and, with a weak earlier copy, gives `OUT_OF_CONTEXT`, where citing it for
    `H:authentic` gives `CONFLICT`."""
    run = two_readings(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    weak_earlier_copy(run, media)
    report = run_verdict(run)
    assert kept(against) is False or report.verdict != "OUT_OF_CONTEXT", report.notes


# --- A partial exiftool reading ---------------------------------------------------------------


def test_an_exiftool_reading_with_an_error_signs_no_value(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11b (3), the reason given in `gates/intake.py`: "a conflicting or partial reading signs
    nothing". exiftool exits 1 on a file it cannot fully read and its tags are kept with the
    note "tags may be incomplete" (`metadata._exiftool_tags`); the record is still
    `extractor: exiftool`, so a contradiction citing it keeps 20."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    rec = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    rec["metadata"]["notes"] = [
        "exiftool reported an error reading the file; tags may be incomplete"
    ]
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is False


# --- A record of a file that is not a subject file, in a traced envelope ------------------------


@pytest.mark.xfail(
    strict=True,
    reason="rule gap (pre-existing, needs a hand-written intake envelope): EVIDENCE-RULES "
    "section 7 defines the record's file as 'a subject file of the envelope (among its inputs, "
    "under input/)', not a subject file of the board (backlog B-247)",
)
def test_a_record_of_a_non_subject_input_in_a_traced_envelope_signs_no_value(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Clamp (2): "the cited file would carry C2PA_CAPTURE for H:authentic", and section 1: the
    subject is the board's subject files. An intake envelope whose inputs are the subject and
    another file under `input/` traces to the subject; the record of the other file (not a
    subject file of the board) at `/result/files/1` carries `C2PA_CAPTURE` for `H:authentic`
    and keeps 20 against the time claim. `intake.py` measures the board's subject files only,
    so this needs an envelope written by hand into the ledger (the ledger stops accidents, not
    a forger)."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    other = run.copy_input(media.recompressed)
    plain = record(path=subject.path, sha256=subject.sha256)
    signed_other = record(store("Trusted", captured(AFTER)), path=other.path, sha256=other.sha256)
    inputs = [subject, InputRef(path=other.path, sha256=other.sha256)]
    write_test_output(run, "intake/intake.json", result(plain, signed_other), inputs=inputs,
                      schema="irr.intake/1")  # fmt: skip
    fields = {**ADD_INTAKE, "pointer": "/result/files/1"}
    probe = add(run, target="H:authentic", **fields)
    against = add(run, target="C1", direction="contradicts", **fields)
    assert (probe.gate_tags, kept(against)) == ([], False)


# --- Holds: kept contradictions of several files count once -----------------------------------


def test_holds_no_contradiction_is_kept_on_a_two_file_board(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11c (B), ADR-0030 section 12.5: on a board with more than one subject file no
    contradicting item is spared, even when every file signs a time outside the claim; the
    clamped items of the intake group count once (ln 2)."""
    import math

    run = two_file_run(tmp_path, media, store("Trusted", captured(AFTER)),
                       store("Trusted", captured(AFTER)))  # fmt: skip
    first = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    second = add(run, target="C1", direction="contradicts",
                 **{**ADD_INTAKE, "pointer": "/result/files/1"})  # fmt: skip
    assert (kept(first), kept(second)) == (False, False)
    score = run_verdict(run).scores["C1"]
    assert math.isclose(score, -math.log(2.0)), score


def test_holds_a_read_item_cannot_quote_an_unrecorded_intake_summary(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Clamp (2) is keyed on the cited schema: a `read` item quoting a summary of the record in
    a plain `.txt` (no schema) would escape it at 10, but only a fetched `.txt` or a recorded
    output can be quoted (`READ_NOT_FETCHED`)."""
    run = signed_run(tmp_path, media, captured(None))
    summary = run.path / "intake" / "summary.txt"
    summary.write_text(f"Signed capture time: {AFTER}\n", encoding="utf-8")
    with pytest.raises(BadInputError) as refused:
        add(run, target="C1", direction="contradicts", kind="read", family=None,
            strength=10.0, file="intake/summary.txt", origin="subject", quote=AFTER)  # fmt: skip
    assert "fetched" in refused.value.message, refused.value.message


# --- An open AI watermark on the signed capture ------------------------------------------------


def watermarked_capture(tmp_path: Path, media: MediaFixtures) -> RunDir:
    """A run whose one subject file is a clean signed capture of the next day (intake) and
    carries a matched open AI watermark (a recorded `irr.aigen/1` output, not cited)."""
    from tests.test_gates_aigen import picture as aigen_picture
    from tests.test_gates_aigen import record as aigen_record

    run = signed_run(tmp_path, media, captured(AFTER))
    [subject] = load_board(run).subject.files
    ident = {"path": subject.path, "sha256": subject.sha256}
    marked = aigen_record(aigen_picture(**ident), subject=ident)
    write_test_output(run, "aigen/aigen.json", marked, schema="irr.aigen/1")
    return run


def test_holds_a_watermarked_capture_conflicts_for_h_authentic(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Premise of the gap below (EVIDENCE-RULES 8.1 step 1): `C2PA_CAPTURE` and an uncited
    `WATERMARK_AI` of the same file are a conflict pair."""
    run = watermarked_capture(tmp_path, media)
    probe = add(run, target="H:authentic", **ADD_INTAKE)
    assert probe.gate_tags == ["C2PA_CAPTURE"]
    assert run_verdict(run).integrity == "CONFLICT"


def test_a_watermarked_signed_capture_cannot_decide_out_of_context(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11b (3), ADR-0030 section 12.4 (a): a signed capture that also declares AI signs no
    value. An open AI watermark on the same picture counts exactly like `META_AI` (section 7),
    yet the capture's signed time outside the claim keeps 20 and, with a weak earlier copy,
    gives `OUT_OF_CONTEXT`, while the same record cited for `H:authentic` gives `CONFLICT`."""
    run = watermarked_capture(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    weak_earlier_copy(run, media)
    report = run_verdict(run)
    assert kept(against) is False or report.verdict != "OUT_OF_CONTEXT", report.notes


# === R-11c audit ==============================================================================
#
# Wording R-11c (ADR-0030 section 12.5): (A) a contradicting item that clamp (2) spares counts as
# showing `C2PA_CAPTURE` in the conflict check (EVIDENCE-RULES 8.1 step 1); (B) on a board with
# more than one subject file no contradicting item is spared; (C) an exiftool reading with the
# note "tags may be incomplete" signs no value. Attacks on the new conflict-check path: hiding a
# spared contradiction from it, a conflict it creates that citing the record would not, and
# `check` and `verdict` reading the fact differently.


def spared_beside_watermark(tmp_path: Path, media: MediaFixtures) -> RunDir:
    """`watermarked_capture` with E1, a `c2pa` item citing the clean signed capture against the
    day claim (kept at 20, spared), and E2, a weak earlier copy (1.5)."""
    run = watermarked_capture(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (against.id, kept(against)) == ("E1", True)
    weak_earlier_copy(run, media)
    return run


def check_result(run: RunDir) -> Any:
    result_, _ = check_board(load_board(run), run)
    return result_


def test_holds_r11c_a_spared_contradiction_is_a_signed_contradiction_of_check(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11c (A): `check` names the spared item in `signed_contradictions` and warns of the
    conflict (`INTEGRITY_CONFLICT`); the verdict is `UNVERIFIED` with integrity `CONFLICT`."""
    run = spared_beside_watermark(tmp_path, media)
    result_ = check_result(run)
    assert result_.signed_contradictions == ["E1"]
    assert result_.run_facts.signed_contradictions == frozenset({"E1"})
    assert "INTEGRITY_CONFLICT" in [w.code for w in result_.warnings]
    report = run_verdict(run)
    assert (report.verdict, report.integrity, report.confidence) == (
        "UNVERIFIED",
        "CONFLICT",
        "none",
    )


def test_holds_r11c_a_withdrawn_spared_contradiction_still_counts_in_the_conflict_check(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11c (A) with ADR-0030 section 8 ("withdrawing never hides a conflict"): withdrawing the
    spared item leaves it in `signed_contradictions` and the conflict stands."""
    from irr_common.board_model import withdraw_evidence

    run = spared_beside_watermark(tmp_path, media)
    board = load_board(run)
    board, _ = withdraw_evidence(board, "E1", "cited by mistake", "2026-11-27T00:00:00Z")
    save_board(run, board, expected_revision=board.revision)
    assert check_result(run).signed_contradictions == ["E1"]
    assert run_verdict(run).integrity == "CONFLICT"


def test_holds_r11c_check_json_and_verdict_read_the_fact_alike(
    tmp_path: Path, media: MediaFixtures, capsys: pytest.CaptureFixture[str]
) -> None:
    """`board.py check --json` carries `signed_contradictions`; a `CheckResult` read back from
    it gives the same run facts as `check_board`, and `derive_verdict` on them gives exactly the
    report `board.py verdict --json` writes (integrity `CONFLICT`)."""
    import json

    import board as board_cli
    from irr_common.board_check import CheckResult
    from irr_common.board_rules import VerdictReport, derive_verdict
    from irr_common.report_inputs import current_verdict

    from tests.test_board_cli_check_verdict import cli

    run = spared_beside_watermark(tmp_path, media)
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0, out
    round_trip = CheckResult.model_validate(json.loads(out)["result"])
    direct, tags = check_board(load_board(run), run)
    assert round_trip.signed_contradictions == ["E1"]
    assert round_trip.run_facts == direct.run_facts
    code, out, _ = cli(["verdict", "--run", str(run.path), "--json"], capsys)
    assert code == 0, out
    written = VerdictReport.model_validate(json.loads(out)["result"])
    derived = derive_verdict(load_board(run), tags, round_trip.predicate_errors,
                             round_trip.run_facts)  # fmt: skip
    assert written == derived
    assert written.integrity == "CONFLICT"
    assert json.loads(cli(["check", "--run", str(run.path), "--json"], capsys)[1])["schema"] == (
        board_cli.CHECK_SCHEMA
    )
    current_verdict(run)  # report.py re-derives the same verdict: not stale


def test_holds_r11c_a_spared_contradiction_with_a_violation_gives_no_verdict(
    tmp_path: Path, media: MediaFixtures, capsys: pytest.CaptureFixture[str]
) -> None:
    """An item with a violation is not computed as spared (its tags are unknown), but
    `verdict` refuses the board, so the missing conflict never reaches a verdict."""
    from irr_common.cli import ExitCode

    from tests.test_board_cli_check_verdict import cli

    run = spared_beside_watermark(tmp_path, media)
    hand_edit(run, "E1", gate_tags=[GateTag.C2PA_CAPTURE])
    result_ = check_result(run)
    assert "GATES_CHANGED" in [v.code for v in result_.violations]
    assert result_.signed_contradictions == []
    code, out, _ = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED, out
    assert not (run.path / "report" / "verdict.json").exists()


@pytest.mark.parametrize(("kind", "strength"), [("computed", 1.0), ("inferred", 1.0)])
def test_holds_r11c_a_weak_or_non_gate_spared_contradiction_still_conflicts(
    tmp_path: Path, media: MediaFixtures, kind: str, strength: float
) -> None:
    """8.1 step 1 reads any item "of any kind, target, direction and strength": a spared
    contradiction below the gate floor, or of a kind that satisfies no gate, counts too."""
    run = watermarked_capture(tmp_path, media)
    family = "c2pa" if kind == "computed" else None
    add(run, target="C1", direction="contradicts", kind=kind, family=family, strength=strength,
        **INTAKE)  # fmt: skip
    assert check_result(run).signed_contradictions == ["E1"]
    assert run_verdict(run).integrity == "CONFLICT"


def test_holds_r11c_a_spared_place_contradiction_beside_a_watermark_conflicts(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11c (A) for a place claim: signed GPS beyond the radius spares the contradiction, and
    it meets the uncited `WATERMARK_AI` of the same file."""
    from tests.test_gates_aigen import picture as aigen_picture
    from tests.test_gates_aigen import record as aigen_record

    run = signed_run(tmp_path, media, captured(capture=signed(lat=25.2, lon=121.5654)))
    [subject] = load_board(run).subject.files
    ident = {"path": subject.path, "sha256": subject.sha256}
    write_test_output(run, "aigen/aigen.json", aigen_record(aigen_picture(**ident), subject=ident),
                      schema="irr.aigen/1")  # fmt: skip
    against = add(run, target="C2", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is True
    assert check_result(run).signed_contradictions == [against.id]
    assert run_verdict(run).integrity == "CONFLICT"


def h_authentic_probe(run: RunDir) -> str:
    """The integrity when the same record is cited for `H:authentic` instead."""
    add(run, target="H:authentic", **ADD_INTAKE)
    return run_verdict(run).integrity


@pytest.mark.parametrize("scene", ["clean", "watermark", "second-reading"])
def test_holds_r11c_a_spared_contradiction_conflicts_only_where_h_authentic_does(
    tmp_path: Path, media: MediaFixtures, scene: str
) -> None:
    """R-11c (A) only lowers: a spared contradiction gives `CONFLICT` exactly where citing its
    record for `H:authentic` does, so it creates no conflict the agent could not already
    create, and it never stands in for `C2PA_CAPTURE` anywhere else (no `AUTHENTIC_CAPTURE`,
    no deciding gate)."""
    from collections.abc import Callable

    builds: dict[str, Callable[[Path], RunDir]] = {
        "clean": lambda p: signed_run(p, media, captured(AFTER)),
        "watermark": lambda p: watermarked_capture(p, media),
        "second-reading": lambda p: two_readings(p, media),
    }
    build = builds[scene]
    spared_run = build(tmp_path / "a")
    add(spared_run, target="C1", direction="contradicts", **ADD_INTAKE)
    report = run_verdict(spared_run)
    expected = h_authentic_probe(build(tmp_path / "b")) == "CONFLICT"
    assert (report.integrity == "CONFLICT") == expected
    assert report.integrity in ("CONFLICT", "UNKNOWN"), report.integrity
    assert not [u for u in report.deciding_gates if u.tag == "C2PA_CAPTURE"]


def test_holds_r11c_an_unreadable_watermark_record_is_a_predicate_error(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Editing the uncited watermark record that would meet the spared contradiction does not
    hide the conflict: a latest output that holds other bytes than the ledger records is a
    predicate error (8.3 step 0), so no `OUT_OF_CONTEXT`."""
    run = spared_beside_watermark(tmp_path, media)
    path = run.path / "aigen" / "aigen.json"
    path.write_bytes(path.read_bytes().replace(b"watermark", b"Watermark", 1))
    report = run_verdict(run)
    assert report.verdict == "UNVERIFIED", report.notes
    assert check_result(run).timeline_errors


def test_holds_r11c_the_board_order_does_not_change_the_conflict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """The verdict reads `signed_contradictions` as a set: a hand-reversed evidence list of
    `board.json` gives the same report."""
    run = spared_beside_watermark(tmp_path, media)
    before = run_verdict(run)
    board = load_board(run)
    board = board.model_copy(update={"evidence": list(reversed(board.evidence))})
    save_board(run, board, expected_revision=board.revision)
    assert run_verdict(run) == before


def test_holds_r11c_an_exiftool_warning_alone_still_signs_a_value(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11c (C) names only the error note ("tags may be incomplete"); a warning keeps every tag
    exiftool found, so the contradiction is spared (and counts in the conflict check). The note
    the gate tests is the one `irr_common.metadata` writes."""
    from irr_common import intake_model, metadata

    assert intake_model.NOTE_EXIFTOOL_ERROR == metadata.NOTE_EXIFTOOL_ERROR
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    rec = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    rec["metadata"]["notes"] = [metadata.NOTE_EXIFTOOL_WARNING]
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is True
    assert check_result(run).signed_contradictions == [against.id]


@pytest.mark.xfail(
    strict=True,
    reason="rule gap (wording): EVIDENCE-RULES 8.1 step 1 gives the note format "
    "'<capture tag> (E<n>)', which names a spared contradiction as showing C2PA_CAPTURE although "
    "its own gate tags (in check, show and the report's evidence table) hold none; nothing says "
    "it counts because clamp (2) spared it (R-11c (A))",
)
def test_r11c_the_conflict_note_says_why_a_contradiction_counts_as_a_capture(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11c (A), the conflict note: E1 contradicts the day claim and carries no tag; the note
    reads "WATERMARK_AI in aigen/aigen.json at ... (not cited) against C2PA_CAPTURE (E1); the
    media cannot be both a signed capture and AI-generated". A reader who looks up E1 finds a
    contradicting item without `C2PA_CAPTURE`; the note should say E1 is a signed contradiction
    (clamp (2) spared it) that counts as the capture."""
    run = spared_beside_watermark(tmp_path, media)
    assert load_board(run).evidence[0].gate_tags == []
    [note] = [n for n in run_verdict(run).notes if n.startswith("conflict: ")]
    assert "C2PA_CAPTURE (E1)" in note
    assert "contradict" in note, note


def ai_edit_in_second_reading(tmp_path: Path, media: MediaFixtures) -> RunDir:
    """A run with two latest intake outputs of the one subject file: `intake/intake.json`, a
    clean signed capture of the next day, and `intake/second.json`, whose reading of the same
    store also records a generative edit on the active manifest (`C2PA_AI_EDIT`)."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    path, sha256 = subject.path, subject.sha256
    clean = record(store("Trusted", captured(AFTER)), path=path, sha256=sha256)
    edited = manifest("urn:active", act(dst=CAPTURE, when=AFTER), act("c2pa.edited", dst=COMPOSITE))
    write_test_output(run, "intake/intake.json", result(clean), schema="irr.intake/1")
    write_test_output(run, "intake/second.json",
                      result(record(store("Trusted", edited), path=path, sha256=sha256)),
                      schema="irr.intake/1")  # fmt: skip
    return run


def test_holds_r11c_an_uncited_ai_edit_withholds_authentic_for_the_clean_reading(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Premise of the gap below (8.3 step 5, ADR-0028 Q3): citing the clean reading for
    `H:authentic` gives `AUTHENTIC_CAPTURE`, no conflict (`C2PA_AI_EDIT` forms no pair), and the
    uncited `C2PA_AI_EDIT` of the second reading withholds `AUTHENTIC`."""
    run = ai_edit_in_second_reading(tmp_path, media)
    probe = add(run, target="H:authentic", **ADD_INTAKE)
    assert probe.gate_tags == ["C2PA_CAPTURE"]
    report = run_verdict(run)
    assert (report.integrity, report.verdict) == ("AUTHENTIC_CAPTURE", "UNVERIFIED")


@pytest.mark.xfail(
    strict=True,
    reason="rule gap: R-11b (a) lets a record carrying C2PA_AI_EDIT sign no value, but only the "
    "cited record; R-11c (A) reads a spared contradiction in the conflict check, where "
    "C2PA_AI_EDIT forms no pair, so a generative edit shown by another latest reading of the "
    "same file neither clamps the contradiction nor stops OUT_OF_CONTEXT",
)
def test_r11c_an_uncited_ai_edit_of_the_cited_file_stops_out_of_context(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11b (a) and the agent-facing wording of R-11c ("such a contradiction counts as a signed
    capture in the conflict check, so an AI signal anywhere in the run stops the verdict",
    `references/evidence-for-agents.md`): the cited clean reading keeps 20 against the day
    claim and, with a weak earlier copy (1.5), gives `OUT_OF_CONTEXT`, while the second latest
    reading of the same file records a generative edit, which would have clamped it had it been
    the cited record."""
    run = ai_edit_in_second_reading(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    weak_earlier_copy(run, media)
    report = run_verdict(run)
    assert kept(against) is False or report.verdict != "OUT_OF_CONTEXT", report.notes
