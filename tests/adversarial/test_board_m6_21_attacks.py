"""Adversarial tests for task M6-21: an archive outage never eases an AI verdict (ADR-0030
section 10, wording R-9; EVIDENCE-RULES section 7 `ORIGIN_AI` and `NEAR_LIMIT_HOLD` rows,
8.1 steps 1-2, invariant I14e; ADR-0025 amendment A5 as amended).

The evidence-auditor's attacks on the M6-21 change. A passing test is an attack that held
("Holds."); a failing test is an attack the amended rules forbid and the code allows (a bug); a
strict `xfail` is an attack that succeeds where the approved wording allows it, its reason an
`[ARCH]` question for the maintainer. Each docstring names the rule or invariant it attacks.

I14e is read as a differential property: a board whose timeline shows a whole-subject candidate
(`may_be_earliest`) `unavailable` is `AI_GENERATED` only if the same board with that lookup
answered is. Boards are built through the library API as in
`tests/test_board_uncited_timelines.py`, whose helpers are reused; timelines are
`irr.firstseen/1` records evaluated by the production predicate.
"""

import contextlib
import itertools
from collections.abc import Callable, Iterator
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
from irr_common.firstseen_model import FirstseenResult, TimelineCandidate, may_be_earliest
from irr_common.gates import firstseen as gate
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.gate_records import RUN_ID
from tests.gate_records import make_run as make_gate_run
from tests.test_board_timeline import AI, CREDIT, T10, T11, T12, cand, earliest_tags, rec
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
OUTSIDE = "https://a.example.org/ai"  # another domain than every candidate's
REPOST = "https://site-M2.com/p"  # M2's own page (`cand` spells it so)
WITHDRAWN_AT = "2026-03-04T05:06:07Z"


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The `irr.test/1` predicate of `tests/test_board_uncited_timelines.py`."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m621a") / RUN_ID)


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    return make_run(tmp_path)


def _failed(cid: str, cls: str = "recompressed", **fields: Any) -> dict[str, Any]:
    """A candidate whose archive lookup failed (`archive_status: unavailable`, no date)."""
    return cand(cid, cls, None, archive_status="unavailable", **fields)


def _answered(row: dict[str, Any], at: str) -> dict[str, Any]:
    """`row` with its lookup answered: found at `at`."""
    return dict(row, archived_at=at, archive_status="found")


M2_AI = cand("M2", "recompressed", T11, ai_statements=[AI])
_M1_CREDIT = _failed("M1", attributions=[CREDIT])


# --- 1. Gate level: ORIGIN_AI never survives, the hold never goes missing -----------------------

_AI_EARLIEST: dict[str, dict[str, Any]] = {
    "plain": {},
    "mirrored": {"mirrored": True},
    "video-keyframe": {"keyframe": 3},
    "video-sampled-frame": {"sampled_from": 2, "frame_time_s": 1.5},
    "page-less": {"page_url": None, "page_origin_basis": None},
    "no-basis": {"page_origin_basis": None},
    "same-domain-basis": {"page_origin_basis": "same_domain"},
    "page-picture": {"page_image_index": 0},
    "ai-and-credit": {"attributions": [CREDIT]},
    "flagged": {"near_threshold": True},
}
_FAILED_WHOLE: dict[str, dict[str, Any]] = {
    "credit": _failed("M1", attributions=[CREDIT]),
    "plain": _failed("M1"),
    "identical": _failed("M1", "identical"),
    "resized": _failed("M1", "resized"),
    "crop-covering": _failed("M1", "crop", covers_subject=True),
    "flagged-different": _failed("M1", "different", near_threshold=True),
    "flagged-recompressed": _failed("M1", near_threshold=True),
    "mirrored": _failed("M1", mirrored=True),
    "page-less": _failed("M1", page_url=None, page_origin_basis=None),
    "video-keyframe": _failed("M1", keyframe=0),
    "named-by-review": _failed("M1", named_by="claim_review", page_image_index=1),
    "ai-itself": _failed("M1", ai_statements=[AI]),
}


@pytest.mark.parametrize("variant", sorted(_AI_EARLIEST))
@pytest.mark.parametrize("failed", sorted(_FAILED_WHOLE))
def test_r9_no_variant_of_either_copy_lets_origin_ai_survive_or_drops_the_hold(
    gate_run: RunDir, variant: str, failed: str
) -> None:
    """R-9 `ORIGIN_AI` row ("never while a whole-subject candidate ... is `unavailable`") and
    `NEAR_LIMIT_HOLD` row ("a record whose earliest copy carries an AI statement while a
    whole-subject candidate's archive lookup failed"), Holds: every shape of the AI earliest
    copy (mirrored, a video keyframe or sampled frame, page-less, without or with a
    `same_domain` basis, a page picture, credited too, flagged) beside every shape of the failed
    whole-subject row (a credit, no statement, each whole class, a flagged `different` row, a
    mirrored, page-less, video or review-named row, one with its own AI statement) gives
    exactly `NEAR_LIMIT_HOLD` at `/result/earliest`: never `ORIGIN_AI`, never `ORIGIN_TRACED`
    beside the hold."""
    earliest = dict(M2_AI, **_AI_EARLIEST[variant])
    record = rec(_FAILED_WHOLE[failed], earliest)
    assert record["earliest"]["candidate"] == "M2"
    assert earliest_tags(gate_run, record) == frozenset({C.NEAR_LIMIT_HOLD})


def test_r9_several_failed_rows_and_their_order_change_nothing(gate_run: RunDir) -> None:
    """R-9, Holds: two failed whole-subject rows (numbered before and after the AI earliest
    copy, so the record lists the earliest copy first and both failed rows last) and a failed
    non-whole row give the hold alone, as one failed row does; the candidate numbering, and so
    the list order, never matters."""
    for rows in (
        (_failed("M1"), M2_AI, _failed("M3", "resized")),
        (cand("M5", "recompressed", T11, ai_statements=[AI]), _failed("M1"), _failed("M9")),
        (_failed("M1", "edited"), M2_AI, _failed("M3", attributions=[CREDIT])),
    ):
        assert earliest_tags(gate_run, rec(*rows)) == frozenset({C.NEAR_LIMIT_HOLD}), rows


def test_r9_a_hand_reordered_record_gives_the_same_tags(gate_run: RunDir) -> None:
    """R-9 and I9 (the predicate reads only the cited file), Holds: a record whose candidate
    list is written in another order than `firstseen.py` sorts it (the failed row first) still
    validates and gives the hold, not `ORIGIN_AI`: the withholding reads every row, wherever it
    stands."""
    record = rec(_failed("M1", attributions=[CREDIT]), M2_AI)
    record["candidates"] = list(reversed(record["candidates"]))
    assert record["candidates"][0]["archive_status"] == "unavailable"
    assert earliest_tags(gate_run, record) == frozenset({C.NEAR_LIMIT_HOLD})


def _old_tags(record: dict[str, Any], run: RunDir) -> frozenset[GateTag]:
    """The tags at `/result/earliest` with `_whole_unavailable` read as false: the predicate as
    it was before M6-21 (both new branches are behind it)."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(gate, "_whole_unavailable", lambda result: False)
        return earliest_tags(run, record)


_CLASSES = ["identical", "recompressed", "resized", "crop", "near_duplicate", "edited",
            "different"]  # fmt: skip


@st.composite
def _rows(draw: st.DrawFn) -> list[dict[str, Any]]:
    """1-4 firstseen candidates of any class, date, status and statements, with at least one
    dated row."""
    rows: list[dict[str, Any]] = []
    for n in range(1, draw(st.integers(1, 4)) + 1):
        cls = draw(st.sampled_from(_CLASSES))
        fields: dict[str, Any] = {
            "covers_subject": cls != "crop" or draw(st.booleans()),
            "near_threshold": draw(st.sampled_from([None, False, True])),
            "attributions": draw(st.sampled_from([[], [CREDIT]])),
            "ai_statements": draw(st.sampled_from([[], [AI]])),
            "mirrored": draw(st.sampled_from([False, True])),
        }
        status = draw(st.sampled_from(["found", "none", "unavailable", "digest_mismatch"]))
        at = draw(st.sampled_from([T10, T11, T12])) if status == "found" else None
        rows.append(cand(f"M{n}", cls, at, archive_status=status, **fields))
    return rows


def _no_whole_unavailable(rows: list[dict[str, Any]]) -> bool:
    return not any(
        r["archive_status"] == "unavailable"
        and may_be_earliest(TimelineCandidate.model_validate(r))
        for r in rows
    )


@settings(max_examples=300, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(rows=_rows())
def test_i14e_without_a_failed_whole_row_the_tags_are_those_before_m6_21(
    gate_run: RunDir, rows: list[dict[str, Any]]
) -> None:
    """R-9 scope ("while a whole-subject candidate ... is `unavailable`"), Holds: over generated
    records with no `unavailable` whole-subject row (a failed `edited`, `near_duplicate`, partial
    crop or unflagged `different` row allowed, and `none` or `digest_mismatch` answers), the
    tags at `/result/earliest` equal those of the predicate before M6-21."""
    if not _no_whole_unavailable(rows):
        return
    record = rec(*rows)
    assert earliest_tags(gate_run, record) == _old_tags(record, gate_run)


@settings(max_examples=300, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(rows=_rows())
def test_i14e_with_a_failed_whole_row_origin_ai_never_shows_and_the_hold_always_does(
    gate_run: RunDir, rows: list[dict[str, Any]]
) -> None:
    """I14e (gate level), Holds: over generated records (mirrored, flagged and video-less rows,
    several failed rows, ties) with an `unavailable` whole-subject row, `/result/earliest` never
    gives `ORIGIN_AI` (nor `ORIGIN_TRACED`, B-138 a), and shows `NEAR_LIMIT_HOLD` whenever the
    earliest copy carries an AI statement."""
    if _no_whole_unavailable(rows):
        return
    record = rec(*rows)
    found = earliest_tags(gate_run, record)
    assert not found & {C.ORIGIN_AI, C.ORIGIN_TRACED}
    earliest = FirstseenResult.model_validate(record).earliest
    if earliest is not None and earliest.ai_statements:
        assert C.NEAR_LIMIT_HOLD in found


# --- 2. Verdict level: the hold is no gate and no corroboration ---------------------------------


def _read(run: RunDir, url: str, target: str = "H:ai_generated") -> None:
    """A `read` quote of the page at `url` saying the picture was made with AI."""
    add(run, kind="read", quote=AI_QUOTE, strength=10.0, family=None, target=target,
        file=record_fetched_text(run, url, AI_PAGE))  # fmt: skip


def _meta_ai(run: RunDir) -> None:
    """The subject's own unsigned AI metadata (`META_AI`, origin subject) for
    `H:ai_generated`: it decides `AI_GENERATED` only with an outside corroboration."""
    write_test_output(run, "out/meta.json", {"tags": ["META_AI"]})
    add(run, file="out/meta.json", family="exif", target="H:ai_generated", origin="subject")


@pytest.mark.parametrize(
    "url",
    [REPOST, "https://www.site-m2.com/other", "https://news.SITE-M2.com/x",
     "http://site-m2.com:80/y", "https://site-m2.com./z"],
    ids=["same-page", "www", "subdomain-upper", "http-port", "trailing-dot"],
)  # fmt: skip
def test_r9_the_held_copy_and_its_own_site_never_corroborate_meta_ai(run: RunDir, url: str) -> None:
    """8.1 step 2 ("every item of the canonical origin of an item carrying NEAR_LIMIT_HOLD"
    supplies no origin) with the R-9 hold, Holds: `META_AI` of the subject, the AI earliest
    copy M2 cited for `H:ai_generated` (it carries the hold while M1's lookup failed), and a
    quote of M2's own site, spelled as its page, its `www.` or an upper-case subdomain, `http`
    with the default port or a trailing dot. Without the outage this board is `AI_GENERATED`
    (`ORIGIN_AI` plus the site's quote); with it the held copy's origin, and every spelling of
    it, supplies no origin, so `AI_GENERATED` is not reached."""
    _meta_ai(run)
    write_timeline(run, rec(_failed("M1", attributions=[CREDIT]), M2_AI))
    held = add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    assert held.gate_tags == [C.NEAR_LIMIT_HOLD]
    _read(run, url)
    found = report(run)
    assert found.verdict != "AI_GENERATED"
    assert found.integrity != "AI_GENERATED"


def test_r9_control_the_same_board_without_the_outage_is_ai_generated(run: RunDir) -> None:
    """Control for the test above (Holds): with M1 answered later than M2, M2's `ORIGIN_AI`
    and its site's quote corroborate `META_AI`."""
    _meta_ai(run)
    write_timeline(run, rec(cand("M1", "recompressed", T12, attributions=[CREDIT]), M2_AI))
    item = add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    assert item.gate_tags == [C.ORIGIN_AI]
    _read(run, REPOST)
    assert report(run).verdict == "AI_GENERATED"


@pytest.mark.parametrize(
    ("kind", "target", "direction", "strength"),
    [("computed", "H:authentic", "supports", 20.0),
     ("computed", "H:ai_generated", "contradicts", 20.0),
     ("computed", "H:manipulated", "supports", 1.2)],
    ids=["for-authentic", "contradicting", "weak"],
)  # fmt: skip
def test_r9_the_hold_removes_its_origin_whatever_the_citing_item(
    run: RunDir, kind: str, target: str, direction: str, strength: float
) -> None:
    """8.1 step 2 ("of any kind, target or direction"), Holds: the held earliest copy cited for
    `H:authentic`, against `H:ai_generated`, or as a weak item for `H:manipulated`, still
    removes its site's origin, so `META_AI` plus a quote of M2's site is not `AI_GENERATED`."""
    _meta_ai(run)
    write_timeline(run, rec(_failed("M1"), M2_AI))
    add(run, kind=kind, file=TIMELINE, pointer="/result/earliest", target=target,
        direction=direction, strength=strength)  # fmt: skip
    _read(run, REPOST)
    assert report(run).verdict != "AI_GENERATED"


def test_r9_the_hold_is_no_ai_gate_with_any_number_of_outside_pages(run: RunDir) -> None:
    """R-9 `NEAR_LIMIT_HOLD` row ("it decides no verdict and satisfies no gate"), Holds: the
    held earliest copy cited for `H:ai_generated` and three outside pages saying AI (ratio far
    above 100), no other AI tag: not `AI_GENERATED`, no deciding gate."""
    write_timeline(run, rec(_failed("M1", attributions=[CREDIT]), M2_AI))
    add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    for host in ("a.example.org", "b.example.net", "c.example.com"):
        _read(run, f"https://{host}/ai")
    found = report(run)
    assert found.verdict != "AI_GENERATED"
    assert found.integrity != "AI_GENERATED"
    assert found.deciding_gates == []


def test_r9_an_uncited_held_timeline_is_still_read_on_the_ai_side(run: RunDir) -> None:
    """8.1 step 1 ("every latest timeline of the run") with the R-9 hold, Holds: a cited
    credited earliest copy of one timeline (`ORIGIN_TRACED`, dated) and, uncited, a second
    timeline whose AI earliest copy is held by a failed lookup: the hold pairs with
    `ORIGIN_TRACED` (`CONFLICT`), as the withheld `ORIGIN_AI` would; the outage does not hide
    the AI side."""
    write_timeline(run, rec(cand("M1", "recompressed", T10, attributions=[CREDIT])))
    add(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    write_timeline(run, rec(_failed("M1"), M2_AI), rel="timeline/firstseen-2.json")
    assert report(run).integrity == "CONFLICT"


def test_r9_the_hold_is_no_capture_gate(run: RunDir) -> None:
    """R-9 `NEAR_LIMIT_HOLD` row ("satisfies no gate"), Holds: the held AI earliest copy cited
    for `H:authentic`, with two outside pages for `H:authentic` and for the claim: no
    `AUTHENTIC_CAPTURE` (no deciding gate)."""
    write_timeline(run, rec(_failed("M1", attributions=[CREDIT]), M2_AI))
    held = add(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    assert held.gate_tags == [C.NEAR_LIMIT_HOLD]
    for target in ("H:authentic", "C1"):
        for host in ("a.example.org", "b.example.net"):
            add(run, kind="read", quote=QUOTE, strength=10.0, family=None, target=target,
                file=record_fetched_text(run, f"https://{host}/{target}", PAGE))  # fmt: skip
    found = report(run)
    assert found.integrity != "AUTHENTIC_CAPTURE"
    assert found.verdict != "AUTHENTIC"
    assert found.deciding_gates == []


@pytest.mark.parametrize("failed", [True, False], ids=["outage", "answered"])
def test_i14e_a_withdrawn_citation_of_the_earliest_copy_eases_nothing(
    run: RunDir, failed: bool
) -> None:
    """I14e with R-8 (a withdrawn item is no gate, no origin; its tags still count in the
    conflict check), Holds: `META_AI`, a quote of M2's site, and the earliest copy cited for
    `H:ai_generated` then withdrawn. With M1 answered later, the withdrawn `ORIGIN_AI` counts
    for nothing and the board is `AI_GENERATED` (`META_AI` and M2's site); with M1's lookup
    failed the withdrawn item carries the hold, and the board is `AI_GENERATED` only if the
    answered board is. Observed: the withdrawn item still removes its site's origin (the safe
    reading of "an item carrying NEAR_LIMIT_HOLD"), so the outage board is not
    `AI_GENERATED`; withdrawing a held citation never gains what the outage withheld."""
    _meta_ai(run)
    m1 = _M1_CREDIT if failed else _answered(_M1_CREDIT, T12)
    write_timeline(run, rec(m1, M2_AI))
    item = add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    _read(run, REPOST)
    current = load_board(run)
    updated, _ = withdraw_evidence(current, item.id, "cited the wrong pointer", WITHDRAWN_AT)
    save_board(run, updated, expected_revision=current.revision)
    found = report(run)
    assert (found.verdict == "AI_GENERATED") is not failed


# --- 3. I14e as a differential property over board shapes ---------------------------------------

# (before, after): the same candidates with one whole-subject lookup answered, then failed.
_PAIRS: dict[str, tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]] = {
    "use-case": ((_answered(_M1_CREDIT, T10), M2_AI), (_M1_CREDIT, M2_AI)),
    "plain-first": ((cand("M1", "recompressed", T10), M2_AI), (_failed("M1"), M2_AI)),
    "credit-later": ((_answered(_M1_CREDIT, T12), M2_AI), (_M1_CREDIT, M2_AI)),
    "credit-first-clean-repost": (
        (_answered(_M1_CREDIT, T10), cand("M2", "recompressed", T11)),
        (_M1_CREDIT, cand("M2", "recompressed", T11)),
    ),
    "ai-first-credit-repost": (
        (cand("M1", "recompressed", T10, ai_statements=[AI]),
         cand("M2", "recompressed", T11, attributions=[CREDIT])),
        (_failed("M1", ai_statements=[AI]),
         cand("M2", "recompressed", T11, attributions=[CREDIT])),
    ),
    "only-copy-credited": ((_answered(_M1_CREDIT, T10),), (_M1_CREDIT,)),
    "tie-then-failed": (
        (_answered(_M1_CREDIT, T11), M2_AI),
        (_M1_CREDIT, M2_AI),
    ),
}  # fmt: skip
_CITES = (None, "H:ai_generated", "H:authentic")
_READS = (("outside",), ("repost",), ("outside", "repost"))


def _board(
    run: RunDir, rows: tuple[dict[str, Any], ...], cite: str | None, meta: bool,
    reads: tuple[str, ...],
) -> VerdictReport:  # fmt: skip
    """A board over a timeline of `rows`: its earliest copy cited for `cite` (a refused
    citation, where there is no earliest copy, is left out), `META_AI` of the subject when
    `meta`, and AI quotes of an outside page and of M2's page."""
    write_timeline(run, rec(*rows))
    if cite is not None:
        with contextlib.suppress(BadInputError):
            add(run, file=TIMELINE, pointer="/result/earliest", target=cite)
    if meta:
        _meta_ai(run)
    for name in reads:
        _read(run, OUTSIDE if name == "outside" else REPOST)
    return report(run)


def _shapes() -> Iterator[tuple[str, str | None, bool, tuple[str, ...]]]:
    yield from itertools.product(sorted(_PAIRS), _CITES, (False, True), _READS)


def _eased(
    factory: Callable[[str], Path], pair: str, cite: str | None, meta: bool,
    reads: tuple[str, ...],
) -> tuple[VerdictReport, VerdictReport]:  # fmt: skip
    before_rows, after_rows = _PAIRS[pair]
    before = _board(make_run(factory("before")), before_rows, cite, meta, reads)
    after = _board(make_run(factory("after")), after_rows, cite, meta, reads)
    return before, after


def _withheld_traced(before: VerdictReport) -> bool:
    """Whether the board without the outage was `CONFLICT` through a cited `ORIGIN_TRACED`
    (the B-138 a path, out of scope of M6-21: the xfail below)."""
    return before.integrity == "CONFLICT" and any("ORIGIN_TRACED" in n for n in before.notes)


@pytest.mark.slow
def test_i14e_no_board_shape_is_eased_by_the_outage_but_through_origin_traced(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """I14e ("An archive lookup that failed never makes `AI_GENERATED` easier to reach"), as a
    differential property, Holds except one path: over 7 record pairs (the use case, an
    uncredited or later credited first copy, a clean repost, an AI first copy and a credited
    repost, a lone credited copy, a same-second tie) and every board of the earliest copy
    cited for `H:ai_generated`, for `H:authentic` or not at all, with or without `META_AI`,
    with AI quotes of an outside page, of M2's own page or both, the board with the failed
    lookup is `AI_GENERATED` only where the board without it is, or where the board without it
    was `CONFLICT` through a cited `ORIGIN_TRACED` (the path the strict xfail below names)."""
    eased = []
    for shape in _shapes():
        before, after = _eased(tmp_path_factory.mktemp, *shape)
        if (
            after.integrity == "AI_GENERATED"
            and before.integrity != "AI_GENERATED"
            and not _withheld_traced(before)
        ):
            eased.append((shape, before.integrity, before.notes))
    assert eased == []


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] I14e's first sentence ('An archive lookup that failed never makes "
    "AI_GENERATED easier to reach') is wider than its mechanism (no ORIGIN_AI, a hold on the AI "
    "side): the failed lookup of a cited credited earliest copy withholds ORIGIN_TRACED (B-138 "
    "a, EVIDENCE-RULES section 7 ORIGIN_TRACED row), which removes the capture side of the "
    "ORIGIN_TRACED / META_AI conflict pair, so META_AI plus an outside page turns CONFLICT into "
    "AI_GENERATED; nothing in the rules holds the withheld ORIGIN_TRACED on the capture side "
    "(B-138 a, out of scope of M6-21)",
)
@pytest.mark.parametrize("m2", ["ai-repost", "clean-repost"])
def test_i14e_a_failed_credited_first_copy_turns_conflict_into_ai_generated(
    tmp_path_factory: pytest.TempPathFactory, m2: str
) -> None:
    """I14e, first sentence (B-138 a): the use case with `META_AI` as the AI declaration. The
    agency's credited first publication M1 is cited at `/result/earliest` for `H:authentic`
    (`ORIGIN_TRACED`); the subject carries `META_AI`; an outside page says AI. With M1's
    lookup answered the board is `CONFLICT` (`ORIGIN_TRACED` against `META_AI`). With it failed
    the same board (the earliest copy now M2, a repost calling the picture AI or saying
    nothing) loses `ORIGIN_TRACED`; the hold on M2 removes only M2's own origin, so `META_AI`
    (subject) and the outside page (another domain) are two origins and the verdict is
    `AI_GENERATED`: the outage made it easier to reach."""
    repost = M2_AI if m2 == "ai-repost" else cand("M2", "recompressed", T11)
    shape = ((_answered(_M1_CREDIT, T10), repost), (_M1_CREDIT, repost))
    before = _board(make_run(tmp_path_factory.mktemp("before")), shape[0], "H:authentic", True,
                    ("outside",))  # fmt: skip
    after = _board(make_run(tmp_path_factory.mktemp("after")), shape[1], "H:authentic", True,
                   ("outside",))  # fmt: skip
    assert before.integrity == "CONFLICT"
    assert after.integrity != "AI_GENERATED"
