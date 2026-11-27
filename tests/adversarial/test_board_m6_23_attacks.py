"""Adversarial tests for task M6-23: a failed lookup never removes the capture side of a
conflict (ADR-0030 section 13, B-250; EVIDENCE-RULES section 7 `TRACED_HOLD` row, 8.1 step 1
pairs, invariant I14e).

The evidence-auditor's attacks on the M6-23 change. A passing test is an attack that held
("Holds."); a failing test is an attack the rules forbid and the code allows (a bug); a strict
`xfail` is an attack that succeeds where the rules as written allow it, its reason an `[ARCH]`
question or a "rule gap" for the maintainer. Each docstring names the rule or invariant it
attacks.

`TRACED_HOLD` placements (section 13): (1) at `/result/earliest` when the earliest copy meets
every condition of `ORIGIN_TRACED` and only B-138 a's failed-lookup clause withholds it; (2) at
`/result/earliest` and the candidate's own row when a credited whole-subject candidate that
could trace (`engine` or `listed` page, no AI statement, not mirrored, not flagged, no video)
is `unavailable`. On cited items only, the conflict check reads it on the capture side against
`C2PA_AI`, `ORIGIN_AI`, `META_AI`, `WATERMARK_AI`, `FACTCHECK_AI` and `NEAR_LIMIT_HOLD`; it
decides no verdict, satisfies no gate and adds no origin.

I14e is read as a differential property: a board whose timeline shows a lookup made
`unavailable` (of a whole-subject, `edited` or overlay row) is `AI_GENERATED` only if the same
board with that lookup answered is, the agent citing the same copy (the earliest copy, else,
when the outage leaves none, the row of the copy cited before). Boards are built through the
library API as in `tests/test_board_uncited_timelines.py`, whose helpers are reused; timelines
are `irr.firstseen/1` records evaluated by the production predicate.
"""

import contextlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.board_model import withdraw_evidence
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.firstseen_model import TimelineCandidate, may_be_earliest
from irr_common.gates import firstseen as gate
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.gate_records import RUN_ID
from tests.gate_records import make_run as make_gate_run
from tests.test_board_timeline import AI, CREDIT, T10, T11, T12, cand, rec, tags
from tests.test_board_uncited_timelines import (
    PAGE,
    QUOTE,
    TEST_SCHEMA,
    TIMELINE,
    add,
    make_run,
    report,
    tags_from_file,
    write_timeline,
)

C = GateTag
AI_PAGE = "Fact-checkers said the flood photo was made with an AI tool."
AI_QUOTE = "made with an AI tool"
WITHDRAWN_AT = "2026-03-04T05:06:07Z"
EARLIEST = "/result/earliest"


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The `irr.test/1` predicate of `tests/test_board_uncited_timelines.py`."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m623a") / RUN_ID)


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    return make_run(tmp_path)


def _failed(cid: str, cls: str = "recompressed", **fields: Any) -> dict[str, Any]:
    """A candidate whose archive lookup failed (`archive_status: unavailable`, no date)."""
    return cand(cid, cls, None, archive_status="unavailable", **fields)


def _fail(row: dict[str, Any]) -> dict[str, Any]:
    return dict(row, archived_at=None, archive_status="unavailable")


M1_FOUND = cand("M1", "recompressed", T10, attributions=[CREDIT])
M1_FAILED = _fail(M1_FOUND)
M2_CLEAN = cand("M2", "recompressed", T11)
M2_AI = cand("M2", "recompressed", T11, ai_statements=[AI])


def _row(record: dict[str, Any], cid: str) -> str:
    index = next(i for i, c in enumerate(record["candidates"]) if c["id"] == cid)
    return f"/result/candidates/{index}"


def _pointers(record: dict[str, Any]) -> list[str]:
    rows = [f"/result/candidates/{i}" for i in range(len(record["candidates"]))]
    return ([EARLIEST] if record["earliest"] is not None else []) + rows


def _all_tags(run: RunDir, record: dict[str, Any]) -> dict[str, frozenset[GateTag]]:
    return {p: tags(run, record, p, "H:authentic") for p in _pointers(record)}


def _read(run: RunDir, host: str = "a.example.org", target: str = "H:ai_generated") -> None:
    """A `read` quote of an outside page saying the picture was made with AI."""
    add(run, kind="read", quote=AI_QUOTE, strength=10.0, family=None, target=target,
        file=record_fetched_text(run, f"https://{host}/ai", AI_PAGE))  # fmt: skip


_AI_FAMILIES = {
    "META_AI": "exif",
    "WATERMARK_AI": "watermark",
    "C2PA_AI": "c2pa",
    "FACTCHECK_AI": "exif",
    "ORIGIN_AI": "exif",
}


def _ai_tag(run: RunDir, tag: str, name: str = "out/ai.json") -> None:
    """One AI tag of the subject (origin `subject`) for `H:ai_generated`, from an `irr.test/1`
    record: the strong ones decide alone, the others need an outside corroboration."""
    write_test_output(run, name, {"tags": [tag]})
    add(run, file=name, family=_AI_FAMILIES[tag], target="H:ai_generated", origin="subject")


def _withdraw(run: RunDir, item_id: str) -> None:
    current = load_board(run)
    updated, _ = withdraw_evidence(current, item_id, "cited the wrong pointer", WITHDRAWN_AT)
    save_board(run, updated, expected_revision=current.revision)


def _sub(tmp_path: Path, name: str) -> RunDir:
    (tmp_path / name).mkdir()
    return make_run(tmp_path / name)


# --- 1. Gate level: the hold where section 13 places it, and nowhere else -----------------------


@pytest.mark.parametrize(
    "failed",
    [_failed("M3", "different", near_threshold=True), _failed("M3", "identical"),
     _failed("M3", "edited", page_image_index=0), _failed("M3", "edited", named_by="claim_review",
                                                          page_image_index=1),
     _failed("M3", "near_duplicate", overlay=True, mirrored=True)],
    ids=["flagged-different", "identical", "edited-page-picture", "edited-review-named",
         "mirrored-overlay"],
)  # fmt: skip
def test_placement_1_whatever_the_failed_withholder(
    gate_run: RunDir, failed: dict[str, Any]
) -> None:
    """Section 13 placement 1 ("only the failed-lookup clause of B-138 a ... withholds it"),
    Holds: the credited dated earliest copy M1 beside any row that B-138 a reads as a
    withholder (a flagged `different` row, which `may_be_earliest` takes as whole; an
    `identical` row; an `edited` page picture or review-named picture, which never give
    `LOCAL_EDIT` but still withhold; a mirrored overlay row) shows `TRACED_HOLD`, never
    `ORIGIN_TRACED`."""
    found = tags(gate_run, rec(M1_FOUND, failed), EARLIEST, "H:authentic")
    assert C.TRACED_HOLD in found
    assert C.ORIGIN_TRACED not in found


@pytest.mark.parametrize(
    "rows",
    [(M1_FOUND, cand("M3", "near_duplicate", T10, overlay=True), _failed("M4")),
     (M1_FOUND, cand("M3", "edited", T10), _failed("M4", "edited")),
     (cand("M1", "recompressed", T11, attributions=[CREDIT]),
      cand("M3", "near_duplicate", T10, overlay=True), _failed("M4")),
     (cand("M1", "recompressed", T10, attributions=[CREDIT], sampled_from=0, frame_time_s=1.0),
      _failed("M4")),
     (M1_FOUND, _failed("M4", sampled_from=2, frame_time_s=0.5)),
     (M1_FOUND, cand("M2", "recompressed", T11, keyframe=1), _failed("M4")),
     (cand("M1", "recompressed", T10, attributions=[CREDIT], page_origin_basis=None),
      _failed("M4"))],
    ids=["overlay-same-second", "edited-same-second", "overlay-earlier", "video-sampled-earliest",
         "video-sampled-failed-row", "video-other-row", "no-basis"],
)  # fmt: skip
def test_no_placement_1_beside_a_known_order_a_video_or_no_basis(
    gate_run: RunDir, rows: tuple[dict[str, Any], ...]
) -> None:
    """Section 13 placement 1 limits (B-138 b known order, B-127 and ADR-0030 section 4
    video, B-096 no page basis), Holds: an overlay row or an `edited` row archived in the same
    second as or before the credited earliest copy, a video subject told by a frame sampled near
    a keyframe (`sampled_from`) on any row, and an earliest copy without a page basis give no
    `TRACED_HOLD` at any pointer, though a lookup failed: the failed row is uncredited, so only
    placement 1 could place it, and an answered lookup would leave `ORIGIN_TRACED` withheld."""
    for pointer, found in _all_tags(gate_run, rec(*rows)).items():
        assert C.TRACED_HOLD not in found, pointer
        assert C.ORIGIN_TRACED not in found, pointer


@pytest.mark.parametrize(
    "m1",
    [_failed("M1", "identical", attributions=[CREDIT]),
     _failed("M1", "resized", attributions=[CREDIT], page_origin_basis="listed"),
     _failed("M1", "crop", covers_subject=True, attributions=[CREDIT]),
     _failed("M1", attributions=[CREDIT], page_image_index=0),
     _failed("M1", attributions=[CREDIT], mirrored=None),
     _failed("M1", attributions=[CREDIT], near_threshold=False)],
    ids=["identical", "resized-listed", "covering-crop", "page-picture", "mirrored-unknown",
         "flag-false"],
)  # fmt: skip
@pytest.mark.parametrize("others", ["alone", "clean-repost", "ai-repost"])
def test_placement_2_shows_at_the_row_and_the_earliest_copy(
    gate_run: RunDir, m1: dict[str, Any], others: str
) -> None:
    """Section 13 placement 2 ("at `/result/earliest` and at the candidate's own row"), Holds:
    a failed credited whole-subject row of every whole class, with a `listed` basis, as a page
    picture, with `mirrored` unknown (null) or `near_threshold` false, shows `TRACED_HOLD` at
    its own row and, when there is an earliest copy, there; alone (no earliest copy), beside a
    clean repost and beside a repost saying AI."""
    extra = {"alone": (), "clean-repost": (M2_CLEAN,), "ai-repost": (M2_AI,)}[others]
    record = rec(m1, *extra)
    found = _all_tags(gate_run, record)
    assert C.TRACED_HOLD in found[_row(record, "M1")]
    assert (EARLIEST in found) is bool(extra)
    if extra:
        assert C.TRACED_HOLD in found[EARLIEST]
    for pointer, shown in found.items():
        assert C.ORIGIN_TRACED not in shown, pointer
        if pointer not in (EARLIEST, _row(record, "M1")):
            assert C.TRACED_HOLD not in shown, pointer


@pytest.mark.parametrize(
    "m1",
    [_failed("M1", attributions=[CREDIT], sampled_from=0, frame_time_s=0.0),
     _failed("M1", attributions=[CREDIT], ai_statements=[AI], page_origin_basis="listed"),
     _failed("M1", attributions=[CREDIT], mirrored=True, page_origin_basis="listed"),
     _failed("M1", "different", near_threshold=True, attributions=[CREDIT]),
     _failed("M1", "edited", attributions=[CREDIT]),
     _failed("M1", "near_duplicate", overlay=True, attributions=[CREDIT]),
     _failed("M1", attributions=[CREDIT], page_origin_basis=None)],
    ids=["video-sampled", "ai-and-credit", "mirrored", "flagged-different", "edited",
         "overlay-near-duplicate", "no-basis"],
)  # fmt: skip
def test_no_placement_2_for_a_failed_row_that_could_not_trace(
    gate_run: RunDir, m1: dict[str, Any]
) -> None:
    """Section 13 placement 2 limits ("would meet the conditions of `ORIGIN_TRACED` as the
    earliest copy"), Holds: a failed credited row of a video (a sampled frame), with an AI
    statement too, mirrored, a flagged `different` row, an `edited` or overlay row (not whole),
    or without a page basis shows no `TRACED_HOLD` anywhere when the earliest copy (a clean
    repost) is uncredited."""
    record = rec(m1, M2_CLEAN)
    for pointer, found in _all_tags(gate_run, record).items():
        assert C.TRACED_HOLD not in found, pointer


def test_a_hand_reordered_record_places_the_hold_alike(gate_run: RunDir) -> None:
    """Section 13 with I9 (the predicate reads the cited file only), Holds: the record with its
    candidates written in reverse order (the failed credited row last, then first) shows the
    hold at the same rows: the placements read every row, wherever it stands."""
    record = rec(M2_CLEAN, M1_FAILED, cand("M3", "recompressed", T12))
    flipped = dict(record, candidates=list(reversed(record["candidates"])))
    for r in (record, flipped):
        found = _all_tags(gate_run, r)
        assert C.TRACED_HOLD in found[EARLIEST]
        assert C.TRACED_HOLD in found[_row(r, "M1")]
        assert C.TRACED_HOLD not in found[_row(r, "M3")]


# --- 2. Board level: the conflict check reads it, and nothing else does ------------------------


@pytest.mark.parametrize(
    ("kind", "target", "direction", "strength", "withdrawn"),
    [("computed", "H:authentic", "supports", 20.0, False),
     ("computed", "H:authentic", "supports", 20.0, True),
     ("computed", "H:ai_generated", "supports", 20.0, False),
     ("computed", "H:ai_generated", "contradicts", 20.0, False),
     ("computed", "H:manipulated", "supports", 1.2, False),
     ("computed", "C1", "supports", 1.0, False),
     ("computed", "C1", "contradicts", 20.0, True),
     ("inferred", "H:authentic", "supports", 1.5, False),
     ("inferred", "H:ai_generated", "contradicts", 1.0, True)],
    ids=["authentic", "authentic-withdrawn", "for-ai", "against-ai", "weak-manipulated",
         "claim-strength-1", "against-claim-withdrawn", "inferred", "inferred-withdrawn"],
)  # fmt: skip
@pytest.mark.parametrize("shape", ["earliest", "lone-row"])
def test_the_hold_conflicts_whatever_the_citing_item(
    tmp_path: Path, kind: str, target: str, direction: str, strength: float, withdrawn: bool,
    shape: str,
) -> None:  # fmt: skip
    """8.1 step 1 ("whatever their kind, target, direction and strength") and ADR-0030 section
    8 (a withdrawn item's tags still count in the conflict check) with section 13, Holds: the
    use case (`META_AI` of the subject and an outside page saying AI, so `AI_GENERATED`
    without the citation) with the held copy cited at `/result/earliest` beside a clean
    repost, or at the lone failed copy's own row, by any kind, target, direction or strength,
    withdrawn or not, is `CONFLICT`, never `AI_GENERATED`."""
    run = _sub(tmp_path, "b")
    record = rec(M1_FAILED, M2_CLEAN) if shape == "earliest" else rec(M1_FAILED)
    write_timeline(run, record)
    pointer = EARLIEST if shape == "earliest" else _row(record, "M1")
    item = add(run, kind=kind, file=TIMELINE, pointer=pointer, target=target,
               direction=direction, strength=strength)  # fmt: skip
    assert C.TRACED_HOLD in item.gate_tags
    if withdrawn:
        _withdraw(run, item.id)
    _ai_tag(run, "META_AI")
    _read(run)
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")


@pytest.mark.parametrize("ai", sorted(_AI_FAMILIES))
def test_the_hold_pairs_with_every_ai_tag(tmp_path: Path, ai: str) -> None:
    """8.1 step 1 table (`TRACED_HOLD` against `C2PA_AI`, `ORIGIN_AI`, `META_AI`,
    `WATERMARK_AI`, `FACTCHECK_AI`), Holds: the lone failed credited row cited for
    `H:authentic` beside each AI tag (the strong ones decide `AI_GENERATED` alone without the
    citation) and an outside page is `CONFLICT`."""
    run = _sub(tmp_path, "b")
    record = rec(M1_FAILED)
    write_timeline(run, record)
    add(run, file=TIMELINE, pointer=_row(record, "M1"), target="H:authentic")
    _ai_tag(run, ai)
    _read(run)
    found = report(run)
    assert found.integrity == "CONFLICT"
    assert f"TRACED_HOLD (E1) and {ai} (E2)" in found.notes[0]


@pytest.mark.parametrize("second", [rec(cand("M1", "recompressed", T10, ai_statements=[AI])),
                                    rec(_failed("M1", ai_statements=[AI]), M2_CLEAN)],
                         ids=["uncited-origin-ai", "uncited-near-limit-hold"])  # fmt: skip
def test_the_cited_hold_pairs_with_an_uncited_ai_side(run: RunDir, second: dict[str, Any]) -> None:
    """8.1 step 1 (uncited conflict-side tags of every latest timeline) with section 13, Holds:
    the held earliest copy cited for `H:authentic`, and a second, uncited timeline whose
    earliest copy says AI (`ORIGIN_AI`) or whose failed AI copy holds (`NEAR_LIMIT_HOLD`), is
    `CONFLICT`: the AI side of an uncited record pairs with the cited capture-side hold."""
    write_timeline(run, rec(M1_FAILED, M2_CLEAN))
    add(run, file=TIMELINE, pointer=EARLIEST, target="H:authentic")
    write_timeline(run, second, rel="timeline/firstseen-2.json")
    assert report(run).integrity == "CONFLICT"


@pytest.mark.parametrize(
    ("record", "pointer"),
    [(rec(M1_FAILED), "/result/candidates/0"), (rec(M1_FAILED, M2_CLEAN), EARLIEST),
     (rec(M1_FOUND, _failed("M3", "edited")), EARLIEST)],
    ids=["lone-row", "placement-2-earliest", "placement-1-earliest"],
)  # fmt: skip
def test_the_hold_satisfies_no_capture_gate(
    run: RunDir, record: dict[str, Any], pointer: str
) -> None:
    """Section 13 ("satisfies no gate"), I13 and 8.1 step 4, Holds: each placement of the hold
    cited for `H:authentic` at strength 20 and for the claim, with two outside pages for
    `H:authentic` and for the claim, no AI evidence: no `AUTHENTIC_CAPTURE`, no `AUTHENTIC`, no
    deciding gate."""
    write_timeline(run, record)
    for target in ("H:authentic", "C1"):
        item = add(run, file=TIMELINE, pointer=pointer, target=target)
        assert C.TRACED_HOLD in item.gate_tags
        for host in ("a.example.org", "b.example.net"):
            add(run, kind="read", quote=QUOTE, strength=10.0, family=None, target=target,
                file=record_fetched_text(run, f"https://{host}/{target[-2:]}", PAGE))  # fmt: skip
    found = report(run)
    assert found.integrity != "AUTHENTIC_CAPTURE"
    assert found.verdict != "AUTHENTIC"
    assert found.deciding_gates == []


def _without_hold(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(gate, "_traced_held", lambda *_: False)


def _uncited_board(run: RunDir, ai: str) -> VerdictReport:
    _ai_tag(run, ai)
    _read(run)
    write_timeline(run, rec(M1_FAILED, M2_AI))
    write_timeline(run, rec(M1_FOUND, _failed("M3", "edited")), rel="timeline/firstseen-2.json")
    return report(run)


@pytest.mark.parametrize("ai", sorted(_AI_FAMILIES))
def test_an_uncited_hold_is_never_read(tmp_path: Path, ai: str) -> None:
    """Section 13 ("an uncited record's `TRACED_HOLD` is not read") and 8.1 step 1, Holds: two
    uncited timelines showing the hold (placement 2 beside an AI repost, placement 1 beside a
    failed edited row) beside each AI tag and an outside page give exactly the report of the
    same board with the hold switched off in the predicate."""
    held = _uncited_board(_sub(tmp_path, "held"), ai).model_dump()
    with pytest.MonkeyPatch.context() as patch:
        _without_hold(patch)
        plain = _uncited_board(_sub(tmp_path, "plain"), ai).model_dump()
    assert held == plain


# --- 3. Successful attacks the rules as written allow ------------------------------------------


def _edit_board(run: RunDir, edited: dict[str, Any]) -> VerdictReport:
    """The credited earliest copy M1 cited for `H:authentic`, an `edited` variant M3 in the same
    timeline, and an independent edit tag (`LOCAL_EDIT`, strength 20) for `H:manipulated`; no
    AI evidence anywhere."""
    write_timeline(run, rec(M1_FOUND, edited))
    add(run, file=TIMELINE, pointer=EARLIEST, target="H:authentic")
    write_test_output(run, "out/edit.json", {"tags": ["LOCAL_EDIT"]})
    add(run, file="out/edit.json", family="pixel", target="H:manipulated", origin="subject")
    return report(run)


# Decided by the maintainer on 2026-11-27 (ADR-0030 section 13, B-251; was a strict xfail).
def test_rule_gap_an_edited_rows_outage_turns_manipulated_into_an_ai_conflict(
    tmp_path: Path,
) -> None:
    """8.1 step 1 (`TRACED_HOLD` against `NEAR_LIMIT_HOLD`, "a withheld ORIGIN_AI", ADR-0030
    section 13) and the conflict reason ("an AI tag says the media is AI-generated"). The
    board of `_edit_board` with M3 archived after M1 is `MANIPULATED` (`ORIGIN_TRACED` forms no
    pair with `LOCAL_EDIT`). With M3's lookup failed, M1 shows `TRACED_HOLD` (placement 1) and
    M3's own row, uncited, shows the edit-side `NEAR_LIMIT_HOLD` of an edit of unknown order
    (ADR-0028 Q6); they pair, so the board is `CONFLICT` and `UNVERIFIED`, its note saying an AI
    tag calls the media AI-generated although no record says AI. Before M6-23 the outage board
    was `MANIPULATED`. Only lowers (not an I14e breach); every credited earliest copy cited
    beside a failed `edited` row is now a conflict. Decided by the maintainer on 2026-11-27: keep
    the pairing (it only lowers), and give the pair against the hold its own reason. Asserted:
    the outage board is `CONFLICT` and its note says what the hold stands for, not "an AI tag
    says the media is AI-generated"."""
    before = _edit_board(_sub(tmp_path, "before"), cand("M3", "edited", T12))
    assert (before.verdict, before.integrity) == ("MANIPULATED", "MANIPULATED")
    after = _edit_board(_sub(tmp_path, "after"), _failed("M3", "edited"))
    assert (after.verdict, after.integrity) == ("UNVERIFIED", "CONFLICT")
    [note] = [n for n in after.notes if n.startswith("conflict: ")]
    assert "an AI tag says" not in note, note
    assert "cannot rule out an AI-labelled copy or a later edit" in note, note


def _lone_board(
    run: RunDir, m1: dict[str, Any], others: tuple[dict[str, Any], ...]
) -> VerdictReport:
    """The agent cites the credited copy at `/result/earliest` for `H:authentic` (left out when
    the pointer is refused: no earliest copy), with `META_AI` and an outside page saying AI."""
    write_timeline(run, rec(m1, *others))
    with contextlib.suppress(BadInputError):
        add(run, file=TIMELINE, pointer=EARLIEST, target="H:authentic")
    _ai_tag(run, "META_AI")
    _read(run)
    return report(run)


# Decided by the maintainer on 2026-11-27 (ADR-0030 section 13, B-252 option (a); was a strict
# [ARCH] xfail): the refusal names the row, and the agent who cites it keeps the conflict.
@pytest.mark.parametrize(
    "others",
    [(), (cand("M2", "recompressed", T11), cand("M3", "resized", T11))],
    ids=["lone-copy", "tie-after-outage"],
)
def test_arch_an_outage_that_leaves_no_earliest_copy_drops_the_cited_capture_side(
    tmp_path: Path, others: tuple[dict[str, Any], ...]
) -> None:
    """I14e, first sentence, against section 13's "on cited items only" ("a lone such copy
    leaves no earliest copy, so its row can be cited"). Answered, the credited copy M1 is the
    earliest copy and the agent's citation of `/result/earliest` gives `ORIGIN_TRACED` against
    `META_AI`: `CONFLICT`. With M1's lookup failed and M1 the only copy, or the two later
    copies tied (they differ, so no earliest copy, ADR-0018), the same citation is refused
    (`no derivable origin: no source at /result/earliest`) and the record's only `TRACED_HOLD`
    is at M1's row, which no item cites and the conflict check does not read uncited: the board
    is `AI_GENERATED`. An agent following `references/reading-results.md` re-cites the row and
    gets `CONFLICT` (`tests/test_board_traced_hold.py`). Since B-252 (a) the refusal's hint names
    M1's row; the board of an agent who follows it is `CONFLICT`, as before the outage."""
    before = _lone_board(_sub(tmp_path, "before"), M1_FOUND, others)
    assert before.integrity == "CONFLICT"
    run = _sub(tmp_path, "after")
    record = rec(M1_FAILED, *others)
    write_timeline(run, record)
    with pytest.raises(BadInputError) as refused:
        add(run, file=TIMELINE, pointer=EARLIEST, target="H:authentic")
    row = next(i for i, c in enumerate(record["candidates"]) if c["id"] == "M1")
    assert f"M1 (/result/candidates/{row})" in str(refused.value.hint)
    add(run, file=TIMELINE, pointer=f"/result/candidates/{row}", target="H:authentic")
    _ai_tag(run, "META_AI")
    _read(run)
    assert report(run).integrity == "CONFLICT"


# --- 4. Properties ----------------------------------------------------------------------------

# Weighted towards credited whole copies and edited rows: the shapes section 13 is about.
_CLASSES = ["identical", "recompressed", "recompressed", "recompressed", "resized", "crop",
            "near_duplicate", "edited", "edited", "different"]  # fmt: skip
_AI_SIDES = ["META_AI", "WATERMARK_AI", "C2PA_AI", "FACTCHECK_AI", "ORIGIN_AI-cited", None]


@st.composite
def _rows(draw: st.DrawFn, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
    """1-4 candidates of any class and statements; dated rows and rows answered with one of
    `statuses` (none, digest_mismatch, unavailable)."""
    rows: list[dict[str, Any]] = []
    for n in range(1, draw(st.integers(1, 4)) + 1):
        cls = draw(st.sampled_from(_CLASSES))
        fields: dict[str, Any] = {
            "covers_subject": cls != "crop" or draw(st.booleans()),
            "near_threshold": draw(st.sampled_from([None, None, False, True])),
            "attributions": draw(st.sampled_from([[], [CREDIT], [CREDIT]])),
            "ai_statements": draw(st.sampled_from([[], [], [AI]])),
            "overlay": cls == "near_duplicate" and draw(st.booleans()),
            "mirrored": draw(st.sampled_from([False, False, False, True, None])),
            "page_origin_basis": draw(
                st.sampled_from(["engine", "engine", "listed", "same_domain", None])
            ),
        }
        if draw(st.integers(0, 19)) == 0:
            fields["keyframe"] = n
        status = draw(st.sampled_from(["found", "found", *statuses]))
        at = draw(st.sampled_from([T10, T11, T12])) if status == "found" else None
        rows.append(cand(f"M{n}", cls, at, archive_status=status, **fields))
    return rows


def _withholder(row: dict[str, Any]) -> bool:
    """A dated row whose lookup B-138 a reads: whole-subject, `edited` or overlay."""
    parsed = TimelineCandidate.model_validate(row)
    return row["archived_at"] is not None and (
        may_be_earliest(parsed) or parsed.cls == "edited" or bool(parsed.overlay)
    )


def _board(
    run: RunDir, record: dict[str, Any], copy: str | None, cite: tuple[str, str, float, bool],
    ai: str | None,
) -> VerdictReport:  # fmt: skip
    """A board over `record`: the capture citation `cite` (target, direction, strength,
    withdrawn) at `/result/earliest`, else at the row of candidate `copy` (the copy cited
    before the outage) when the record has no earliest copy; the AI side `ai` (a subject tag,
    or the earliest copy cited for `H:ai_generated`); an outside page saying AI."""
    write_timeline(run, record)
    target, direction, strength, withdrawn = cite
    pointer = EARLIEST if record["earliest"] is not None else None
    if pointer is None and copy is not None:
        pointer = _row(record, copy)
    if pointer is not None:
        with contextlib.suppress(BadInputError):
            item = add(run, file=TIMELINE, pointer=pointer, target=target, direction=direction,
                       strength=strength)  # fmt: skip
            if withdrawn:
                _withdraw(run, item.id)
    if ai == "ORIGIN_AI-cited":
        with contextlib.suppress(BadInputError):
            add(run, file=TIMELINE, pointer=EARLIEST, target="H:ai_generated")
    elif ai is not None:
        _ai_tag(run, ai)
    _read(run)
    return report(run)


_CITES = st.tuples(
    st.sampled_from(["H:authentic", "H:ai_generated", "C1", "H:manipulated"]),
    st.sampled_from(["supports", "contradicts"]),
    st.sampled_from([20.0, 1.0]),
    st.booleans(),
)


@pytest.mark.slow
@settings(max_examples=200, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(rows=_rows(("none", "digest_mismatch")), data=st.data(), cite=_CITES,
       ai=st.sampled_from(_AI_SIDES))  # fmt: skip
def test_i14e_no_outage_eases_ai_generated(
    tmp_path_factory: pytest.TempPathFactory,
    rows: list[dict[str, Any]],
    data: st.DataObject,
    cite: tuple[str, str, float, bool],
    ai: str | None,
) -> None:
    """I14e ("An archive lookup that failed never makes `AI_GENERATED` easier to reach"), as a
    differential property, Holds: over generated records (every class, credit, AI statement,
    page basis, mirrored, flagged and video rows), making any non-empty set of dated
    whole-subject, `edited` or overlay rows `unavailable` at once, with the credited copy cited
    the same way (any target, direction, strength 20 or 1, withdrawn or not) at the earliest
    copy (else at the row of the copy cited before), and any AI side (each subject tag, or the
    earliest copy's `ORIGIN_AI`), the outage board is `AI_GENERATED` only where the answered
    board is."""
    eligible = [i for i, r in enumerate(rows) if _withholder(r)]
    if not eligible:
        return
    chosen = data.draw(st.sets(st.sampled_from(eligible), min_size=1))
    before_record = rec(*rows)
    copy = None if before_record["earliest"] is None else before_record["earliest"]["candidate"]
    after_rows = [_fail(r) if i in chosen else r for i, r in enumerate(rows)]
    before = _board(make_run(tmp_path_factory.mktemp("b")), before_record, copy, cite, ai)
    after = _board(make_run(tmp_path_factory.mktemp("a")), rec(*after_rows), copy, cite, ai)
    if after.verdict == "AI_GENERATED":
        assert before.verdict == "AI_GENERATED", (rows, chosen, cite, ai, after.notes)


def _summary(found: VerdictReport) -> tuple[Any, ...]:
    return (found.verdict, found.integrity, found.confidence, found.claims, found.notes)


def _cite_everywhere(
    run: RunDir, record: dict[str, Any], targets: list[str], ai: str | None
) -> VerdictReport:
    """Every pointer of `record` cited, each for its drawn target; the AI side; an outside
    page."""
    write_timeline(run, record)
    for pointer, target in zip(_pointers(record), targets, strict=False):
        with contextlib.suppress(BadInputError):
            add(run, file=TIMELINE, pointer=pointer, target=target)
    if ai is not None and ai != "ORIGIN_AI-cited":
        _ai_tag(run, ai)
    _read(run)
    return report(run)


_TARGETS = st.lists(st.sampled_from(["H:authentic", "H:ai_generated", "C1"]), min_size=5,
                    max_size=5)  # fmt: skip


@pytest.mark.slow
@settings(max_examples=60, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(rows=_rows(("none", "digest_mismatch")), targets=_TARGETS, ai=st.sampled_from(_AI_SIDES))
def test_without_an_outage_no_report_changes(
    tmp_path_factory: pytest.TempPathFactory,
    rows: list[dict[str, Any]],
    targets: list[str],
    ai: str | None,
) -> None:
    """Section 13 scope ("a failed archive lookup (`archive_status: unavailable`)"), Holds:
    over generated records whose lookups were all answered (dated, `none` or
    `digest_mismatch`), a board citing every pointer gives the same verdict, integrity,
    confidence, claim statuses and notes as with the M6-23 placements switched off."""
    record = rec(*rows)
    found = _summary(_cite_everywhere(make_run(tmp_path_factory.mktemp("h")), record, targets, ai))
    with pytest.MonkeyPatch.context() as patch:
        _without_hold(patch)
        plain = _cite_everywhere(make_run(tmp_path_factory.mktemp("p")), record, targets, ai)
    assert found == _summary(plain)


@pytest.mark.slow
@settings(max_examples=80, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(rows=_rows(("unavailable", "unavailable", "none")), targets=_TARGETS,
       ai=st.sampled_from(_AI_SIDES))  # fmt: skip
def test_the_hold_only_lowers_and_never_lets_ai_generated_through(
    tmp_path_factory: pytest.TempPathFactory,
    rows: list[dict[str, Any]],
    targets: list[str],
    ai: str | None,
) -> None:
    """Section 13 ("it decides no verdict, satisfies no gate and adds no origin"; "the change
    only lowers a verdict"), Holds: over generated records with failed lookups and a board
    citing every pointer, the board with the hold equals the board with it switched off, or is
    `CONFLICT` and `UNVERIFIED` with the same claim statuses (no origin, gate or status gained);
    and a board on which a cited item shows `TRACED_HOLD` is never `AI_GENERATED`."""
    record = rec(*rows)
    run = make_run(tmp_path_factory.mktemp("h"))
    found = _cite_everywhere(run, record, targets, ai)
    with pytest.MonkeyPatch.context() as patch:
        _without_hold(patch)
        plain = _cite_everywhere(make_run(tmp_path_factory.mktemp("p")), record, targets, ai)
    if _summary(found) != _summary(plain):
        assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT"), found.notes
        assert found.claims == plain.claims
    if any(C.TRACED_HOLD in e.gate_tags for e in load_board(run).evidence):
        assert found.verdict != "AI_GENERATED"
