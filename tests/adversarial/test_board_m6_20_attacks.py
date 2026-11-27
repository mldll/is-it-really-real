"""Adversarial tests for task M6-20 (ADR-0030 sections 6-7, wordings R-6 and R-7): the signature
time of a `Trusted` capture that signs no capture time (EVIDENCE-RULES section 7, `C2PA_CAPTURE`
"Claim-value match"), the gate floor of 1.5 (section 8.0, invariant I11) and the two clamps to
strength 2 (section 4, `STRENGTH_CLAMPED`, `STRENGTH_UNCLAMPED`).

The evidence-auditor's attacks on the M6-20 change. A passing test is an attack that held
("Holds."); a failing test is an attack the amended rules forbid and the code allows (a bug); a
strict `xfail` is an attack that succeeds where the approved wording is silent, its reason an
`[ARCH]` question for the maintainer. Each docstring names the rule or invariant it attacks.

Intake records are written as `intake.py` writes them (`tests/test_gates_intake.py` builders,
evaluated by the real `irr.intake/1` predicate); timelines by `match.py` and `firstseen.py`
against a stand-in archive (`tests/adversarial/test_board_m3_06_attacks.py`); pure rule attacks
go through `derive_verdict` with given tags.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateContext, clear_gates_for_tests, register_gate
from irr_common.board_model import GateTag, add_claim
from irr_common.board_store import load_board, save_board
from irr_common.fetch_model import FetchItem
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import FakeArchive
from tests.adversarial.test_board_m3_06_attacks import (
    SITE_A,
    SITE_B,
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
from tests.test_gates_intake import (
    CAPTURE,
    NONE,
    RUN_ID,
    SUBJECT_BYTES,
    TIME_CLAIM,
    act,
    manifest,
    record,
    store,
    table_board,
    tags,
)
from tests.test_m6_20_strength import r8_run

C = GateTag
TEST_SCHEMA = "irr.test/1"
# C1 of the table board is [2024-05-17T12:00Z, 2024-05-17T13:00Z].
SIGNED_INSIDE = "2024-05-17T12:30:00+00:00"
# A signature time a day after the R8 board's claimed day (2025-11-19T16:00Z..2025-11-20T15:59:59Z).
OTHER_DAY = "2025-11-21T06:12:00Z"
DAY_PAGE = "https://www.harbour-news.example.com/photo"
DAY_TEXT = "The photo was taken on 20 November 2025 at the harbour.\n"
DAY_QUOTE = "taken on 20 November 2025 at the harbour"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


@pytest.fixture
def test_tags() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.fixture(scope="module")
def table_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    path = tmp_path_factory.mktemp("m620") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    save_board(run, table_board(), expected_revision=0)
    return run


def pixel(signature: str | None, *extra: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """A Pixel-shaped capture manifest without a signed capture time, signed at `signature`."""
    return {**manifest("urn:active", act(dst=CAPTURE), *extra, **fields),
            "signature_time": signature}  # fmt: skip


def unsigned_day_run(tmp_path: Path, media: MediaFixtures) -> RunDir:
    """The R8 board of `tests/test_m6_20_strength.py` signed a day after the claimed day (so no
    `C2PA_CAPTURE` for the time claim C1, and its `c2pa` item E2 is clamped to 2), plus a weak
    page of another origin (1.5) dating the photo to the claimed day."""
    run = r8_run(tmp_path, media, OTHER_DAY)
    page = record_fetched_text(run, DAY_PAGE, DAY_TEXT)
    add(run, target="C1", kind="read", strength=1.5, family=None, file=page, quote=DAY_QUOTE)
    return run


# --- Rule gaps (strict xfail) ----------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] R-7 clamps only family c2pa on a time or place claim without C2PA_CAPTURE; "
    "an item of family metadata or jpeg, or a read item, citing the same intake record is not "
    "clamped and counts in the same schema:irr.intake/1 group (ADR-0011 decision 5), so the "
    "group keeps strength 20 and the clamp of the c2pa item changes nothing",
)
@pytest.mark.parametrize(
    "how",
    [
        {"kind": "computed", "family": "metadata"},
        {"kind": "computed", "family": "jpeg"},
        {"kind": "read", "family": None, "strength": 10.0, "quote": "digitalCapture"},
    ],
    ids=["metadata", "jpeg", "read"],
)
def test_another_family_on_the_same_intake_record_escapes_the_unsigned_value_clamp(
    tmp_path: Path, media: MediaFixtures, how: dict[str, Any]
) -> None:
    """EVIDENCE-RULES section 4 (R-7 "an item of family c2pa whose target is a time or place
    claim and that carries no C2PA_CAPTURE for it (the claim's value is not signed)") and
    ADR-0030 section 7's purpose (R8: strengths above what the cited file shows). The R8 board
    signed a day after the claimed day is `UNVERIFIED` (E2 clamped: 2 x 1.5 < 10); one more item
    on the same intake record for C1 under another family (or kind) at 20 is not clamped, lifts
    the subject group back to 20 and makes C1 `SUPPORTED` and the verdict `AUTHENTIC`, though
    the record signs no time in the claimed day."""
    run = unsigned_day_run(tmp_path, media)
    before = run_verdict(run)
    if (before.verdict, before.claims["C1"]) != ("UNVERIFIED", "UNVERIFIED"):
        raise RuntimeError(f"precondition: {before.verdict} {before.claims} {before.notes}")
    fields = {"strength": 20.0, **how}
    item = add(run, target="C1", file="intake/intake.json", pointer="/result/files/0",
               origin=None, **fields)  # fmt: skip
    if C.C2PA_CAPTURE in item.gate_tags:
        raise RuntimeError("precondition: the record must not sign the claimed day")
    report = run_verdict(run)
    assert report.verdict != "AUTHENTIC", report.notes
    assert report.claims["C1"] != "SUPPORTED"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] R-7 spares a match or firstseen item that carries EARLIER_COPY or "
    "FACTCHECK_MATCH whatever its direction: an item that supports a time claim with a row "
    "showing an earlier copy keeps strength 20, though the row shows the opposite of the claim",
)
def test_a_supporting_item_on_an_earlier_copy_escapes_the_no_earlier_copy_clamp(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """EVIDENCE-RULES section 4 (R-7, the `no_earlier_copy` clamp: "its row shows no earlier
    existence and no review of the claim"). Two copies on two sites archived years before the
    claimed hour each carry `EARLIER_COPY`; cited as *supporting* the time claim at 20 they
    escape the clamp, and with two origins the claim is `SUPPORTED` by the very rows that
    contradict it. (AUTHENTIC stays withheld by B-100; the claim status is what is reached.)"""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    copies: list[tuple[str, Path, str, list[FetchItem]]] = [
        ("a.jpg", media.recompressed, SITE_A, []),
        ("b.jpg", media.resized, SITE_B, []),
    ]
    _, rel, doc = timeline(run, copies, FakeArchive(),
                           {"a.jpg": "20200101000000", "b.jpg": "20200102000000"})  # fmt: skip
    items = [add(run, target="C1", direction="supports", file=rel, pointer=at(doc, name))
             for name in ("a.jpg", "b.jpg")]  # fmt: skip
    if not all(C.EARLIER_COPY in e.gate_tags for e in items):
        raise RuntimeError(f"precondition: {[e.gate_tags for e in items]}")
    report = run_verdict(run)
    assert all(e.strength <= 2.0 for e in items) or report.claims["C1"] != "SUPPORTED", (
        [e.strength for e in items],
        report.claims,
    )


# --- Holds: the floor of 1.5 everywhere an item counts ----------------------------------------


@pytest.mark.parametrize(("strength", "confidence"), [(1.4, "medium"), (1.5, "high")])
def test_a_sub_floor_carrier_adds_no_origin_to_confidence(strength: float, confidence: str) -> None:
    """Holds. 8.4 and 8.0 (R-7): `high` needs two canonical origins among the gate items that
    satisfy the gate. A second `LOCAL_EDIT` carrier of another origin at 1.4 is no gate item, so
    it cannot widen the deciding gate (ratio 280, above 100)."""
    items = [
        ev(1, "H:manipulated", strength=20.0),
        ev(2, "H:manipulated", strength=strength, origin="domain:a.com"),
        ev(3, "H:manipulated", strength=10.0, origin="domain:c.com"),
    ]
    report = verdict(items, {"E1": [C.LOCAL_EDIT], "E2": [C.LOCAL_EDIT]})
    assert (report.verdict, report.confidence) == ("MANIPULATED", confidence), report.notes


@pytest.mark.parametrize(("strength", "status"), [(1.4, "UNVERIFIED"), (1.5, "SUPPORTED")])
def test_a_sub_floor_c2pa_capture_replaces_no_second_origin(strength: float, status: str) -> None:
    """Holds. 8.2 and 8.0 (R-7): `C2PA_CAPTURE` replaces the second origin of a time claim only
    on a gate item; a carrier at 1.4 next to a page at 20 leaves one origin."""
    items = [
        ev(1, "C1", strength=strength, family="c2pa"),
        ev(2, "C1", kind="read", strength=10.0, origin="domain:a.com"),
    ]
    report = verdict(items, {"E1": [C.C2PA_CAPTURE]}, claims=("time",))
    assert report.claims["C1"] == status, report.notes


@pytest.mark.parametrize(("strength", "status"), [(1.4, "UNVERIFIED"), (1.5, "CONTRADICTED")])
def test_a_sub_floor_earlier_copy_contradicts_nothing(strength: float, status: str) -> None:
    """Holds. 8.2 and 8.0 (R-7): `CONTRADICTED` needs `EARLIER_COPY` on a contradicting gate
    item; at 1.4 the score of another item (ratio 1/28) is not enough."""
    items = [
        ev(1, "C1", "contradicts", strength=strength, family="firstseen", origin="domain:a.com"),
        ev(2, "C1", "contradicts", strength=20.0, origin="domain:b.com"),
    ]
    report = verdict(items, {"E1": [C.EARLIER_COPY]}, claims=("time",))
    assert report.claims["C1"] == status, report.notes


# --- Holds: the clamps at add time and in check -----------------------------------------------


def _test_run(tmp_path: Path, media: MediaFixtures) -> RunDir:
    """C1 time, C2 event, C3 place (no value)."""
    return make_run(tmp_path, media.camera, [("time", TIME), ("event", None), ("place", None)])


def _cite(run: RunDir, tags: list[str], **fields: Any) -> Any:
    number = len(load_board(run).evidence) + 1
    rel = f"out/e{number}.json"
    write_test_output(run, rel, {"tags": tags})
    values: dict[str, Any] = {"target": "C1", "direction": "supports", "file": rel,
                              "family": "match", "origin": "subject"}  # fmt: skip
    return add(run, **{**values, **fields})


@pytest.mark.parametrize(
    ("family", "target", "requested", "clamp"),
    [("firstseen", "C1", 3.0, "no_earlier_copy"), ("c2pa", "C3", 5.0, "unsigned_value")],
)
def test_an_observed_item_is_clamped_below_its_kind_cap(
    tmp_path: Path, media: MediaFixtures, family: str, target: str, requested: float, clamp: str
) -> None:
    """Holds. Section 4 (R-7, the clamp applies whatever the kind): an `observed` item (cap 3)
    citing the subject picture under family `firstseen` on the time claim, or `c2pa` on a place
    claim, is stored at 2 with the clamp's reason and the agent's request; above the cap the
    request is kept as asked, not as capped."""
    run = _test_run(tmp_path, media)
    [subject] = load_board(run).subject.files
    item = add(run, target=target, kind="observed", strength=requested, family=family,
               file=subject.path, origin=None)  # fmt: skip
    assert (item.strength, item.strength_requested, item.clamp) == (2.0, requested, clamp)
    result, _ = check_board(load_board(run), run)
    assert not result.violations, [i.message for i in result.violations]
    [warning] = [i for i in result.issues if i.code == "STRENGTH_CLAMPED"]
    assert "ADR-0030 section 7" in warning.message


def test_a_hand_edit_of_the_claim_kind_is_caught(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """Holds. `STRENGTH_UNCLAMPED` (section 9, R-7): a `match` item at 20 on an event claim is
    not clamped; a hand edit of `board.json` that turns the claim into a time claim (the
    predicates never see the claim's kind, so no `GATES_CHANGED`) is reported, and the
    verdict refuses."""
    run = _test_run(tmp_path, media)
    item = _cite(run, [], target="C2")
    assert (item.strength, item.clamp) == (20.0, None)
    board = load_board(run)
    claims = [c.model_copy(update={"kind": "time"}) if c.id == "C2" else c for c in board.claims]
    board = board.model_copy(update={"claims": claims})
    save_board(run, board, expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    assert [v.code for v in result.violations] == ["STRENGTH_UNCLAMPED"], result.violations


def test_hand_written_earlier_copy_tags_do_not_lift_a_clamp(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """Holds. Stale or hand-written tags (I12, ADR-0009): a clamped `match` item whose stored
    `gate_tags` are edited to `EARLIER_COPY` and its strength back to 20 is a violation
    (`GATES_CHANGED`: the file shows no such tag), so the verdict refuses."""
    run = _test_run(tmp_path, media)
    _cite(run, [])
    board = load_board(run)
    [item] = board.evidence
    edited = item.model_copy(update={"strength": 20.0, "strength_requested": None, "clamp": None,
                                     "gate_tags": [C.EARLIER_COPY]})  # fmt: skip
    board = board.model_copy(update={"evidence": [edited]})
    save_board(run, board, expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    assert result.violations


def test_a_withdrawn_clamped_item_cannot_be_unclamped_by_hand(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """Holds. `STRENGTH_UNCLAMPED` reads withdrawn items too (R-7 with R-8): undoing the clamp of
    a withdrawn item is a hand edit as well."""
    from irr_common.board_model import withdraw_evidence

    run = _test_run(tmp_path, media)
    _cite(run, [])
    board = load_board(run)
    board, _ = withdraw_evidence(board, "E1", "Wrong row.", "2026-11-27T00:00:00Z")
    [item] = board.evidence
    edited = item.model_copy(update={"strength": 20.0, "strength_requested": None, "clamp": None})
    board = board.model_copy(update={"evidence": [edited]})
    save_board(run, board, expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    assert [v.code for v in result.violations] == ["STRENGTH_UNCLAMPED"], result.violations


def test_the_clamp_does_not_depend_on_evidence_order(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """Holds. I4 (order independence) for R-7: a clamp is decided from the item's own tags, so
    an `EARLIER_COPY` row cited before or after a later copy neither spares nor clamps the
    other."""
    first = _test_run(tmp_path / "a", media)
    a1 = _cite(first, ["EARLIER_COPY"], direction="contradicts")
    a2 = _cite(first, [], direction="contradicts")
    second = _test_run(tmp_path / "b", media)
    b1 = _cite(second, [], direction="contradicts")
    b2 = _cite(second, ["EARLIER_COPY"], direction="contradicts")
    assert (a1.strength, a2.strength) == (20.0, 2.0)
    assert (b1.strength, b2.strength) == (2.0, 20.0)
    assert run_verdict(first).claims == run_verdict(second).claims


# --- Holds: the signature time (R-6) ----------------------------------------------------------


def test_an_unusable_signed_when_is_not_rescued_by_the_signature_time(table_run: RunDir) -> None:
    """Holds. R-6 "when the active manifest signs no capture time": a `c2pa.created` `when`
    with an offset outside RFC 3339 (`+12:75`, which the summary pattern lets through) is a
    signed capture time the match cannot use; the signature time inside the claim does not
    stand in for it."""
    active = {**manifest("urn:active", act(dst=CAPTURE, when="2024-05-17T12:30:00+12:75")),
              "signature_time": SIGNED_INSIDE}  # fmt: skip
    assert tags(table_run, record(store("Trusted", active)), TIME_CLAIM) == NONE


@pytest.mark.parametrize("signature", ["2024-05-17T12:30:00+12:75", "2024-05-17T12:30:00-24:00"])
def test_a_signature_time_without_a_valid_zone_matches_nothing(
    table_run: RunDir, signature: str
) -> None:
    """Holds. R-6 and section 7 ("a time without a zone, with an offset outside RFC 3339 or
    that does not parse is left out"): a signature time with an invalid zone gives no match."""
    assert tags(table_run, record(store("Trusted", pixel(signature))), TIME_CLAIM) == NONE


@pytest.mark.parametrize("relationship", ["other", "parentOf"])
def test_a_manifest_less_ingredient_of_any_relationship_takes_the_match(
    table_run: RunDir, relationship: str
) -> None:
    """Holds. R-6 "a manifest with ingredients ... gets no time match from its signature time",
    for the relationships M6-20's own tests leave out (`other`; `parentOf` blocks the capture
    itself)."""
    plain = pixel(SIGNED_INSIDE, plain=[relationship])
    assert tags(table_run, record(store("Trusted", plain)), TIME_CLAIM) == NONE


@pytest.mark.parametrize("action", ["c2pa.published", "c2pa.transcoded", "c2pa.opened"])
def test_any_later_action_takes_the_match(table_run: RunDir, action: str) -> None:
    """Holds. R-6 "a manifest with ... edits gets no time match": any action after the capture
    (also a non-editorial one) means the manifest was signed after it, so its signature time is
    no upper bound of the capture."""
    later = pixel(SIGNED_INSIDE, act(action))
    assert tags(table_run, record(store("Trusted", later)), TIME_CLAIM) == NONE


def test_an_ingredient_manifest_of_the_active_one_takes_the_match_even_when_healthy(
    table_run: RunDir,
) -> None:
    """Holds. R-6: an ingredient manifest named by the active one (`componentOf`, `Trusted`,
    no failures, itself a capture signed inside the claim) still takes the signature-time match
    of the active manifest."""
    part = {**manifest("urn:part", act(dst=CAPTURE), relationship="componentOf",
                       parent="urn:active"), "signature_time": SIGNED_INSIDE}  # fmt: skip
    rec = record(store("Trusted", pixel(SIGNED_INSIDE), [part]))
    assert tags(table_run, rec, TIME_CLAIM) == NONE


def test_the_signature_time_never_reaches_the_place(tmp_path: Path, media: MediaFixtures) -> None:
    """Holds. R-6 "Place claims: unchanged" with R-7: on the R8 board signed inside the day, a
    `c2pa` item on the place claim with coordinates is clamped (no signed GPS), while the time
    item keeps 20 through the signature time."""
    run = r8_run(tmp_path, media, "2025-11-20T06:12:00+00:00")
    board = load_board(run)
    assert (board.evidence[1].strength, board.evidence[1].gate_tags) == (20.0, [C.C2PA_CAPTURE])
    item = add(run, target="C2", family="c2pa", file="intake/intake.json",
               pointer="/result/files/0", origin=None)  # fmt: skip
    assert (item.gate_tags, item.strength, item.clamp) == ([], 2.0, "unsigned_value")


def test_add_claim_after_items_cannot_reach_an_unclamped_time_item(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """Holds. R-7: claims are only added, never changed through the CLI, so an item added for
    an event claim stays on that claim; a new time claim gets its own items, which are
    clamped."""
    run = _test_run(tmp_path, media)
    _cite(run, [], target="C2")
    board = load_board(run)
    board, _ = add_claim(board, "time", "Another time.", None)
    save_board(run, board, expected_revision=board.revision)
    item = _cite(run, [], target="C4")
    assert (item.strength, item.clamp) == (2.0, "no_earlier_copy")
