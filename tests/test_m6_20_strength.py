"""Strength floor and clamps (task M6-20, ADR-0030 section 7, wording R-7), and the R8-shaped
board of ADR-0030 section 6 (AC2).

EVIDENCE-RULES 8.0: a gate item has a strength of at least 1.5; an item of strength below 1.5
is neither a gate, nor an independent origin, nor corroboration. Section 3: two more clamps,
to 2, reported as `STRENGTH_CLAMPED` with the reason, as amended by ADR-0030 section 12 (wording
R-11, `tests/test_m6_22_clamps.py`): a `match` or `firstseen` item on a time claim unless it
contradicts with `EARLIER_COPY` or `FACTCHECK_MATCH`; an item citing an intake record on a time
or place claim unless the record shows the claim's value in the item's direction.
"""

import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateContext, clear_gates_for_tests, register_gate
from irr_common.board_model import (
    CLAMP_STRENGTH,
    GATE_FLOOR,
    Evidence,
    GateTag,
    PlaceValue,
    add_claim,
    strength_clamp,
)
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.adversarial.test_board_m3_04_attacks import FakeArchive
from tests.adversarial.test_board_m3_06_attacks import (
    SITE_A,
    TIME,
    add,
    at,
    make_run,
    timeline,
)
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.adversarial.test_board_verdict_attacks import ev, verdict
from tests.conftest import record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import CAPTURE, act, manifest, record, result, signed, store

C = GateTag
TEST_SCHEMA = "irr.test/1"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


@pytest.fixture
def test_tags() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


# --- AC3: the floor of 1.5 (B-228) ---------------------------------------------------------------


def test_the_floor_is_one_and_a_half() -> None:
    assert GATE_FLOOR == 1.5
    assert CLAMP_STRENGTH == 2.0


@pytest.mark.parametrize(
    ("strength", "gate"),
    [
        (math.nextafter(1.0, 2.0), False),
        (1.4, False),
        (math.nextafter(1.5, 1.0), False),
        (1.5, True),
        (2.0, True),
    ],
)
def test_a_gate_item_needs_strength_one_and_a_half(strength: float, gate: bool) -> None:
    """A tag carrier: `C2PA_AI` on one item decides `AI_GENERATED` only at 1.5 or more (the
    score is lifted by a second, tagless item, so only the gate differs)."""
    items = [
        ev(1, "H:ai_generated", strength=strength, family="c2pa"),
        ev(2, "H:ai_generated", strength=20.0, origin="domain:a.com"),
    ]
    report = verdict(items, {"E1": [C.C2PA_AI]})
    assert (report.verdict == "AI_GENERATED") is gate, report.notes
    if not gate:
        note = next(n for n in report.notes if n.startswith("not counted: E1 carries C2PA_AI"))
        assert f"at strength {strength:g}, which is below the gate floor 1.5" in note


@pytest.mark.parametrize(("strength", "origin"), [(1.4, False), (1.5, True)])
def test_an_independent_origin_needs_one_and_a_half(strength: float, origin: bool) -> None:
    """`SUPPORTED`: gate items from two origins; the second at 1.4 is none."""
    items = [
        ev(1, "C1", strength=20.0, origin="service:open-meteo", family="weather"),
        ev(2, "C1", kind="read", strength=strength, origin="domain:blog.com"),
    ]
    report = verdict(items, {}, claims=("place",))
    assert (report.claims["C1"] == "SUPPORTED") is origin


@pytest.mark.parametrize(("strength", "corroborates"), [(1.4, False), (1.5, True)])
def test_a_corroboration_needs_one_and_a_half(strength: float, corroborates: bool) -> None:
    """`META_AI` and a page of another origin (ADR-0029): the page at 1.4 corroborates
    nothing."""
    items = [
        ev(1, "H:ai_generated", strength=10.0, family="exif"),
        ev(2, "H:ai_generated", kind="read", strength=strength, origin="domain:b.com"),
    ]
    report = verdict(items, {"E1": [C.META_AI]})
    assert (report.verdict == "AI_GENERATED") is corroborates


def test_strength_one_keeps_its_note() -> None:
    report = verdict([ev(1, "H:ai_generated", strength=1.0)], {"E1": [C.C2PA_AI]})
    assert any("at strength 1, which adds no weight and counts for no gate" in n
               for n in report.notes)  # fmt: skip


def test_missing_notes_name_the_floor() -> None:
    report = verdict([], {}, claims=("time",))
    texts = [n for n in report.notes if "gate item" in n]
    assert texts
    assert all("strength above 1" not in n for n in report.notes)
    assert any("(computed or read, strength at least 1.5)" in n for n in texts)


# --- AC4: the clamps (pure rule) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("family", "kind", "tags", "expected"),
    [
        ("match", "time", [], "no_earlier_copy"),
        ("firstseen", "time", [], "no_earlier_copy"),
        ("firstseen", "time", [C.NEAR_DUP, C.ORIGIN_TRACED], "no_earlier_copy"),
        # Supporting: a contradiction tag spares only a contradiction (ADR-0030 section 12).
        ("firstseen", "time", [C.EARLIER_COPY], "no_earlier_copy"),
        ("match", "time", [C.FACTCHECK_MATCH], "no_earlier_copy"),
        ("match", "place", [], None),
        ("firstseen", "event", [], None),
        ("firstseen", None, [], None),
        ("c2pa", "time", [], "unsigned_value"),
        ("c2pa", "place", [C.C2PA_AI], "unsigned_value"),
        ("c2pa", "time", [C.C2PA_CAPTURE], None),
        ("c2pa", "place", [C.C2PA_CAPTURE], None),
        ("c2pa", "event", [], None),
        ("c2pa", None, [], None),
        ("metadata", "time", [], "unsigned_value"),  # since ADR-0030 section 12: any family
        (None, "time", [], "unsigned_value"),
        ("wayback", "time", [], None),
    ],
)
def test_strength_clamp(
    family: str | None, kind: str | None, tags: list[GateTag], expected: str | None
) -> None:
    """Supporting items; the `c2pa`, `metadata` and family-less rows cite an intake record (the
    clamp reads the cited schema since ADR-0030 section 12, `tests/test_m6_22_clamps.py`)."""
    schema = "irr.intake/1" if family in ("c2pa", "metadata", None) else "irr.match/1"
    found = strength_clamp(family=family, cited_schema=schema, direction="supports",
                           claim_kind=kind, tags=tags, signs_value=False)  # fmt: skip
    assert found == expected


def _item(**fields: Any) -> dict[str, Any]:
    return {**ev(1, "C1", family="match").model_dump(), **fields}


def test_the_model_keeps_a_clamp_only_as_stored_by_the_board() -> None:
    good = _item(strength=2.0, strength_requested=20.0, clamp="no_earlier_copy")
    assert Evidence.model_validate(good).clamp == "no_earlier_copy"
    for bad in (
        _item(strength=3.0, strength_requested=20.0, clamp="no_earlier_copy"),
        _item(strength=2.0, strength_requested=None, clamp="no_earlier_copy"),
        _item(strength=2.0, strength_requested=2.0, clamp="no_earlier_copy"),
        _item(strength=2.0, strength_requested=20.0, clamp="unsigned_value"),  # family match
        _item(strength=2.0, strength_requested=20.0, clamp="no_earlier_copy", target="H:authentic"),
        _item(strength=2.0, strength_requested=20.0),  # no clamp: not the kind cap
    ):
        with pytest.raises(ValidationError):
            Evidence.model_validate(bad)


# --- AC4: the clamps at add time, reported by check ---------------------------------------------


def _run(tmp_path: Path, media: MediaFixtures) -> RunDir:
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    board = load_board(run)
    board, _ = add_claim(board, "place", "A place claim.", PlaceValue(name="Lausanne"))
    board, _ = add_claim(board, "event", "An event claim.", None)
    save_board(run, board, expected_revision=board.revision)
    return run


def _cite(run: RunDir, tags: list[str], **fields: Any) -> Evidence:
    number = len(load_board(run).evidence) + 1
    rel = f"out/e{number}.json"
    write_test_output(run, rel, {"tags": tags})
    values: dict[str, Any] = {"target": "C1", "direction": "supports", "file": rel,
                              "family": "match", "origin": "subject"}  # fmt: skip
    return add(run, **{**values, **fields})


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
@pytest.mark.parametrize(
    ("family", "target", "tags", "clamp"),
    [
        ("match", "C1", [], "no_earlier_copy"),
        ("firstseen", "C1", ["NEAR_DUP"], "no_earlier_copy"),
        ("firstseen", "C1", ["EARLIER_COPY"], "against-only"),
        ("match", "C1", ["FACTCHECK_MATCH"], "against-only"),
        ("match", "C2", [], None),
        ("match", "C3", [], None),
        # A c2pa family on a record that is not an intake record: no clamp (ADR-0030 s12).
        ("c2pa", "C1", [], None),
        ("c2pa", "H:authentic", [], None),
    ],
)
def test_add_clamps_to_two_and_check_reports_the_reason(
    tmp_path: Path,
    media: MediaFixtures,
    test_tags: None,
    family: str,
    target: str,
    tags: list[str],
    clamp: str | None,
    direction: str,
) -> None:
    run = _run(tmp_path, media)
    item = _cite(run, tags, family=family, target=target, direction=direction)
    if clamp == "against-only":  # ADR-0030 section 12: the tag spares only a contradiction
        clamp = None if direction == "contradicts" else "no_earlier_copy"
    if clamp is None:
        assert (item.strength, item.strength_requested, item.clamp) == (20.0, None, None)
        return
    assert (item.strength, item.strength_requested, item.clamp) == (2.0, 20.0, clamp)
    result, _ = check_board(load_board(run), run)
    assert not result.violations
    [warning] = [i for i in result.issues if i.code == "STRENGTH_CLAMPED"]
    assert warning.evidence_id == "E1"
    assert warning.message.startswith("strength 20 was clamped to 2, ")
    expected = ("carries neither EARLIER_COPY nor FACTCHECK_MATCH" if direction == "contradicts"
                else "an earlier copy or a review of the claim only contradicts it")  # fmt: skip
    assert expected in warning.message
    assert "ADR-0030 sections 7 and 12" in warning.message


@pytest.mark.parametrize(("requested", "stored"), [(2.0, 2.0), (1.5, 1.5), (30.0, 2.0)])
def test_a_clamp_only_lowers(
    tmp_path: Path, media: MediaFixtures, test_tags: None, requested: float, stored: float
) -> None:
    """At or below 2 nothing changes; above the kind cap the clamp to 2 still wins and the
    agent's request is kept."""
    run = _run(tmp_path, media)
    item = _cite(run, [], strength=requested)
    assert item.strength == stored
    assert item.strength_requested == (requested if requested > 2 else None)


def test_an_inferred_item_at_its_cap_of_two_is_not_clamped(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """The clamp reads the family whatever the kind, but lowers only strengths above 2: an
    `inferred` item at its cap of 2 is stored unchanged."""
    run = _run(tmp_path, media)
    rel = "out/pic.json"
    write_test_output(run, rel, {"tags": []})
    item = add(run, target="C1", kind="inferred", strength=2.0, family="firstseen", file=rel)
    assert item.clamp is None  # 2 is not above 2


def test_a_hand_edit_that_undoes_a_clamp_is_a_violation(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    run = _run(tmp_path, media)
    _cite(run, [])
    board = load_board(run)
    [item] = board.evidence
    edited = item.model_copy(update={"strength": 20.0, "strength_requested": None, "clamp": None})
    board = board.model_copy(update={"evidence": [edited]})
    save_board(run, board, expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    [violation] = result.violations
    assert violation.code == "STRENGTH_UNCLAMPED"
    assert "an earlier copy or a review of the claim only contradicts it" in violation.message


def test_the_report_names_the_clamp(tmp_path: Path, media: MediaFixtures, test_tags: None) -> None:
    from irr_common.report_render import _strength

    run = _run(tmp_path, media)
    item = _cite(run, [], target="C1")
    row = build_row(item)
    assert (
        _strength(row) == "2 (requested 20, clamped: no earlier copy or review against the claim)"
    )


def build_row(item: Evidence) -> Any:
    from irr_common.report_model import AgentText, EvidenceRow

    return EvidenceRow(
        id=item.id, target=item.target, direction=item.direction, kind=item.kind,
        strength=item.strength, strength_requested=item.strength_requested, clamp=item.clamp,
        origin=item.origin, family=item.family, tags=[], file=item.file, pointer=None,
        why=AgentText(text="x"), quote=None, match=None,
    )  # fmt: skip


# --- AC4 on real timelines: EARLIER_COPY spares the item ------------------------------------------


@pytest.mark.parametrize(
    ("archived", "strength", "expected"),
    [("20240516115959", 20.0, "OUT_OF_CONTEXT"), ("20240516120000", 2.0, "UNVERIFIED")],
    ids=["earlier-copy", "no-earlier-copy"],
)
def test_a_timeline_item_on_a_time_claim(
    tmp_path: Path, media: MediaFixtures, archived: str, strength: float, expected: str
) -> None:
    """A capture 24 h and 1 s before the claim's start is an earlier copy (strength kept); one
    of exactly 24 h is none, so the item is clamped to 2 (R3, R6: a later identical copy cited
    at 10-20 against the time claim)."""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": archived})  # fmt: skip
    item = add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    assert item.strength == strength
    assert run_verdict(run).verdict == expected


# --- AC2: an R8-shaped board ---------------------------------------------------------------------

# A day in Taipei (+08:00) and a signature time inside it (14:12 local).
DAY = {"start": "2025-11-19T16:00:00Z", "end": "2025-11-20T15:59:59Z"}
SIGNED = "2025-11-20T06:12:00+00:00"
LANDMARK = "https://www.memorials.example.org/harbour-memorial"
LANDMARK_TEXT = "The Harbour Memorial stands on the quay at 25.0330 N, 121.5654 E.\n"
LANDMARK_QUOTE = "The Harbour Memorial stands on the quay"


def r8_run(tmp_path: Path, media: MediaFixtures, signature: str) -> RunDir:
    """A `Trusted` Pixel capture without signed time or GPS, signed at `signature`, a day
    claim and a place claim with coordinates."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    board = load_board(run)
    place = PlaceValue(lat=25.033, lon=121.5654, radius_m=500.0)
    board, _ = add_claim(board, "place", "At the Harbour Memorial.", place)
    save_board(run, board, expected_revision=board.revision)
    [subject] = load_board(run).subject_files
    active = {**manifest("urn:active", act(dst=CAPTURE)), "signature_time": signature}
    rec = record(store("Trusted", active), path=subject.path, sha256=subject.sha256)
    rec["metadata"]["capture"] = {}
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    intake = {"file": "intake/intake.json", "pointer": "/result/files/0", "origin": None}
    add(run, target="H:authentic", family="c2pa", **intake)
    add(run, target="C1", family="c2pa", **intake)
    add(run, target="C2", family="metadata", strength=2.0, **intake)  # the file's GPS
    page = record_fetched_text(run, LANDMARK, LANDMARK_TEXT)
    add(run, target="C2", kind="read", strength=5.0, family=None, file=page,
        quote=LANDMARK_QUOTE)  # fmt: skip
    return run


def test_an_r8_board_is_authentic(tmp_path: Path, media: MediaFixtures) -> None:
    run = r8_run(tmp_path, media, SIGNED)
    board = load_board(run)
    assert [e.strength for e in board.evidence] == [20.0, 20.0, 2.0, 5.0]
    assert [e.gate_tags for e in board.evidence[:2]] == [[C.C2PA_CAPTURE], [C.C2PA_CAPTURE]]
    report = run_verdict(run)
    assert (report.verdict, report.confidence) == ("AUTHENTIC", "medium"), report.notes
    assert report.claims == {"C1": "SUPPORTED", "C2": "SUPPORTED"}


def test_an_r8_board_signed_on_another_day_is_not(tmp_path: Path, media: MediaFixtures) -> None:
    """The signature time a day later: no time match, and the `c2pa` item on the time claim
    is clamped to 2 (its value is not signed)."""
    run = r8_run(tmp_path, media, "2025-11-21T06:12:00Z")
    e2 = load_board(run).evidence[1]
    assert (e2.gate_tags, e2.strength, e2.clamp) == ([], 2.0, "unsigned_value")
    report = run_verdict(run)
    assert report.verdict == "UNVERIFIED"
    assert report.claims["C1"] == "UNVERIFIED"


def test_an_r8_board_with_a_c2pa_item_on_the_place_is_clamped(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R8 as run in M6-05: `computed` 20 on the place from the signed record that signs no
    GPS. Clamped to 2, reported, and the verdict still rests on the page and the file's GPS."""
    run = r8_run(tmp_path, media, SIGNED)
    item = add(run, target="C2", family="c2pa", file="intake/intake.json",
               pointer="/result/files/0", origin=None)  # fmt: skip
    assert (item.strength, item.strength_requested, item.clamp) == (2.0, 20.0, "unsigned_value")
    assert run_verdict(run).verdict == "AUTHENTIC"


def test_the_signed_exif_case_is_unchanged(tmp_path: Path, media: MediaFixtures) -> None:
    """A manifest that signs `DateTimeOriginal` keeps the match of ADR-0013 section 4."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject_files
    capture = signed(exif="2025:11:20 14:12:00", offset="+08:00")
    active = {**manifest("urn:active", act(dst=CAPTURE), capture=capture),
              "signature_time": "2025-12-01T00:00:00Z"}  # fmt: skip
    rec = record(store("Trusted", active), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    item = add(run, target="C1", family="c2pa", file="intake/intake.json",
               pointer="/result/files/0", origin=None)  # fmt: skip
    assert item.gate_tags == [C.C2PA_CAPTURE]
    assert item.strength == 20.0


def test_derive_verdict_is_untouched_by_the_clamp_field() -> None:
    """The clamp is stored at add time; the rules read the stored strength only."""
    item = Evidence.model_validate(
        {**_item(), "strength": 2.0, "strength_requested": 20.0, "clamp": "no_earlier_copy"}
    )
    other = ev(2, "C1", strength=20.0, origin="domain:a.com")
    report = derive_verdict(load_board_for([item, other]), {"E1": frozenset(), "E2": frozenset()})
    assert report.scores["C1"] == pytest.approx(math.log(40))


def load_board_for(items: list[Evidence]) -> Any:
    from tests.adversarial.test_board_verdict_attacks import make_board

    return make_board(items, ("time",))
