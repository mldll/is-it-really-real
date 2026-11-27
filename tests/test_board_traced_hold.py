"""Tests for task M6-23: a failed lookup never removes the capture side of a conflict
(ADR-0030 section 13, B-250; EVIDENCE-RULES section 7 `TRACED_HOLD` row, 8.1 step 1, I14e).

Where a failed archive lookup (`archive_status: unavailable`) withholds, or may withhold,
`ORIGIN_TRACED`, the firstseen record shows `TRACED_HOLD`: at `/result/earliest` when only the
failed-lookup clause of B-138 a withholds the earliest copy's `ORIGIN_TRACED`, and at
`/result/earliest` and the candidate's own row when a credited whole-subject candidate's lookup
failed. The conflict check reads it, on cited items, on the capture side with the pairs of
`ORIGIN_TRACED` and against `NEAR_LIMIT_HOLD`; it decides no verdict and satisfies no gate.

Use case: a credited first publication (M1) cited for `H:authentic`, the subject's unsigned AI
metadata (`META_AI`) and an outside page saying AI: `CONFLICT` with M1's lookup answered, and
(since M6-23) still `CONFLICT` when it fails.
"""

import contextlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.board_rules import VerdictReport
from irr_common.cli import BadInputError
from irr_common.firstseen_model import TimelineCandidate, may_be_earliest
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.gate_records import RUN_ID
from tests.gate_records import make_run as make_gate_run
from tests.test_board_timeline import AI, CREDIT, T10, T11, T12, cand, earliest_tags, rec, tags
from tests.test_board_uncited_timelines import (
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


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The `irr.test/1` predicate of `tests/test_board_uncited_timelines.py`."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m623") / RUN_ID)


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    return make_run(tmp_path)


def _failed(cid: str, cls: str = "recompressed", **fields: Any) -> dict[str, Any]:
    """A candidate whose archive lookup failed (`archive_status: unavailable`, no date)."""
    return cand(cid, cls, None, archive_status="unavailable", **fields)


M1_FAILED = _failed("M1", attributions=[CREDIT])
M1_FOUND = cand("M1", "recompressed", T10, attributions=[CREDIT])
M2_AI = cand("M2", "recompressed", T11, ai_statements=[AI])
M2_CLEAN = cand("M2", "recompressed", T11)


def _row(record: dict[str, Any], cid: str) -> str:
    index = next(i for i, c in enumerate(record["candidates"]) if c["id"] == cid)
    return f"/result/candidates/{index}"


def _meta_ai(run: RunDir) -> None:
    """The subject's unsigned AI metadata (`META_AI`, origin subject) for `H:ai_generated`."""
    write_test_output(run, "out/meta.json", {"tags": ["META_AI"]})
    add(run, file="out/meta.json", family="exif", target="H:ai_generated", origin="subject")


def _outside_ai_page(run: RunDir, host: str = "a.example.org") -> None:
    add(run, kind="read", quote=AI_QUOTE, strength=10.0, family=None, target="H:ai_generated",
        file=record_fetched_text(run, f"https://{host}/ai", AI_PAGE))  # fmt: skip


def _use_case(
    run: RunDir, record: dict[str, Any], pointer: str = "/result/earliest", meta: bool = True
) -> VerdictReport:
    """The use case's board: the timeline cited at `pointer` for `H:authentic`, `META_AI` of
    the subject (when `meta`), and an outside page saying AI."""
    write_timeline(run, record)
    add(run, file=TIMELINE, pointer=pointer, target="H:authentic")
    if meta:
        _meta_ai(run)
    _outside_ai_page(run)
    return report(run)


def _run(tmp_path: Path, name: str) -> RunDir:
    (tmp_path / name).mkdir()
    return make_run(tmp_path / name)


def _conflict_note(found: VerdictReport) -> str:
    return next(n for n in found.notes if n.startswith("conflict: "))


# --- AC1: the use case ----------------------------------------------------------------------


@pytest.mark.parametrize("m2", [M2_AI, M2_CLEAN], ids=["ai-repost", "clean-repost"])
def test_the_use_case_stays_a_conflict_when_the_credited_copys_lookup_fails(
    tmp_path: Path, m2: dict[str, Any]
) -> None:
    """AC1: answered, M1 is the credited earliest copy (`ORIGIN_TRACED` against `META_AI`);
    failed, the earliest copy (M2) shows `TRACED_HOLD`, so the board is `CONFLICT` again and
    the note names `TRACED_HOLD` against `META_AI`."""
    before = _use_case(_run(tmp_path, "before"), rec(M1_FOUND, m2))
    assert before.integrity == "CONFLICT"
    after = _use_case(_run(tmp_path, "after"), rec(M1_FAILED, m2))
    assert (after.verdict, after.integrity) == ("UNVERIFIED", "CONFLICT")
    note = _conflict_note(after)
    assert "TRACED_HOLD (E1)" in note
    assert "META_AI (E2)" in note


def test_the_earliest_copy_shows_the_hold_beside_a_failed_credited_copy(gate_run: RunDir) -> None:
    """AC1 (gate level): `TRACED_HOLD` at `/result/earliest` (with M2's AI hold when M2 says
    AI), and none where M1 was found (`ORIGIN_TRACED` as before)."""
    assert earliest_tags(gate_run, rec(M1_FAILED, M2_CLEAN)) == frozenset({C.TRACED_HOLD})
    assert earliest_tags(gate_run, rec(M1_FAILED, M2_AI)) == {C.TRACED_HOLD, C.NEAR_LIMIT_HOLD}
    assert earliest_tags(gate_run, rec(M1_FOUND, M2_AI)) == frozenset({C.ORIGIN_TRACED})


# --- AC2: the lone credited copy ------------------------------------------------------------


def test_a_lone_credited_copy_whose_lookup_failed_holds_at_its_row(
    gate_run: RunDir, tmp_path: Path
) -> None:
    """AC2: M1 is the only candidate and its lookup failed, so there is no earliest copy; its
    own row shows `TRACED_HOLD`, and the board citing that row is `CONFLICT`."""
    record = rec(M1_FAILED)
    assert record["earliest"] is None
    pointer = _row(record, "M1")
    assert C.TRACED_HOLD in tags(gate_run, record, pointer, "H:authentic")
    before = _use_case(_run(tmp_path, "before"), rec(M1_FOUND))
    assert before.integrity == "CONFLICT"
    after = _use_case(_run(tmp_path, "after"), record, pointer=pointer)
    assert after.integrity == "CONFLICT"


def test_the_failed_credited_row_holds_beside_other_copies(gate_run: RunDir) -> None:
    """AC2: the failed credited row shows `TRACED_HOLD` at its own row whatever else the record
    holds; a dated credited row shows no hold at its row."""
    record = rec(M1_FAILED, M2_AI)
    assert C.TRACED_HOLD in tags(gate_run, record, _row(record, "M1"), "H:authentic")
    found = rec(M1_FOUND, M2_AI)
    assert C.TRACED_HOLD not in tags(gate_run, found, _row(found, "M1"), "H:authentic")


# --- AC3: placement 1 and its limits ----------------------------------------------------------


@pytest.mark.parametrize(
    "failed",
    [_failed("M3", "edited"), _failed("M3", "near_duplicate", overlay=True),
     _failed("M3", "resized"), _failed("M3", "crop", covers_subject=True)],
    ids=["edited", "overlay", "whole", "covering-crop"],
)  # fmt: skip
def test_a_credited_earliest_copy_withheld_only_by_an_outage_holds(
    gate_run: RunDir, failed: dict[str, Any]
) -> None:
    """AC3, placement 1: a dated credited earliest copy beside a failed `edited`, overlay or
    whole-subject row shows `TRACED_HOLD`, not `ORIGIN_TRACED`."""
    assert earliest_tags(gate_run, rec(M1_FOUND, failed)) == frozenset({C.TRACED_HOLD})


@pytest.mark.parametrize(
    "rows",
    [(M1_FOUND, cand("M3", "edited", T10)),
     (M1_FOUND, cand("M3", "edited", T10), _failed("M4")),
     (cand("M1", "recompressed", T10, attributions=[CREDIT], mirrored=True), _failed("M3")),
     (cand("M1", "recompressed", T10, attributions=[CREDIT], page_url=None,
           page_origin_basis=None), _failed("M3")),
     (cand("M1", "recompressed", T10, attributions=[CREDIT], page_origin_basis="same_domain"),
      _failed("M3")),
     (cand("M1", "recompressed", T10, attributions=[CREDIT], keyframe=0),
      _failed("M3", keyframe=2)),
     (cand("M1", "recompressed", T10, attributions=[CREDIT], near_threshold=True),
      _failed("M3")),
     (cand("M1", "recompressed", T10), _failed("M3"))],
    ids=["earlier-edited-no-outage", "earlier-edited-and-an-outage", "mirrored", "page-less", "same-domain", "video", "flagged",
         "uncredited"],
)  # fmt: skip
def test_no_hold_where_ordinary_conditions_withhold_origin_traced(
    gate_run: RunDir, rows: tuple[dict[str, Any], ...]
) -> None:
    """AC3: a dated earlier `edited` row (B-138 b, a known order, also beside a failed whole
    row: the known order withholds the tag whatever the outage), a mirrored, page-less or
    `same_domain` earliest copy, a video subject, a flagged earliest copy or one without a
    credit gives neither `ORIGIN_TRACED` nor `TRACED_HOLD` at `/result/earliest`."""
    found = earliest_tags(gate_run, rec(*rows))
    assert C.ORIGIN_TRACED not in found
    assert C.TRACED_HOLD not in found


@pytest.mark.parametrize(
    "m1",
    [_failed("M1", attributions=[CREDIT], mirrored=True),
     _failed("M1", attributions=[CREDIT], page_url=None, page_origin_basis=None),
     _failed("M1", attributions=[CREDIT], page_origin_basis="same_domain"),
     _failed("M1", attributions=[CREDIT], ai_statements=[AI]),
     _failed("M1", attributions=[CREDIT], near_threshold=True),
     _failed("M1", "near_duplicate", attributions=[CREDIT]),
     _failed("M1", "crop", covers_subject=False, attributions=[CREDIT]),
     cand("M1", "recompressed", None, archive_status="none", attributions=[CREDIT]),
     cand("M1", "recompressed", None, archive_status="digest_mismatch", attributions=[CREDIT])],
    ids=["mirrored", "page-less", "same-domain", "ai-and-credit", "flagged", "near-duplicate",
         "crop-not-covering", "none", "digest-mismatch"],
)  # fmt: skip
def test_placement_2_needs_a_failed_whole_copy_that_could_trace(
    gate_run: RunDir, m1: dict[str, Any]
) -> None:
    """AC3, placement 2 limits: a failed row that could not give `ORIGIN_TRACED` as the
    earliest copy (mirrored, page-less, `same_domain`, an AI statement, flagged, not
    whole-subject) or an answered lookup (`none`, `digest_mismatch`) shows no `TRACED_HOLD`."""
    record = rec(m1, M2_CLEAN)
    assert C.TRACED_HOLD not in earliest_tags(gate_run, record)
    assert C.TRACED_HOLD not in tags(gate_run, record, _row(record, "M1"), "H:authentic")


def test_a_video_subject_gives_no_hold(gate_run: RunDir) -> None:
    """AC3: a still's credit does not name who published a video (B-127): no hold either."""
    record = rec(_failed("M1", attributions=[CREDIT], keyframe=0), cand("M2", "recompressed", T11,
                 keyframe=1))  # fmt: skip
    assert C.TRACED_HOLD not in earliest_tags(gate_run, record)


# --- AC4: section 10's use case without META_AI -----------------------------------------------


def test_the_credited_and_the_ai_copy_of_unknown_order_conflict(run: RunDir) -> None:
    """AC4: M1 failed and credited, M2 says AI; the earliest copy cited for `H:ai_generated`
    with an outside AI page: the item carries both holds, so the board is `CONFLICT`
    (`TRACED_HOLD` against `NEAR_LIMIT_HOLD`), never `AI_GENERATED`."""
    write_timeline(run, rec(M1_FAILED, M2_AI))
    item = add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    assert set(item.gate_tags) == {C.TRACED_HOLD, C.NEAR_LIMIT_HOLD}
    _outside_ai_page(run)
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "CONFLICT")
    assert "TRACED_HOLD (E1) and NEAR_LIMIT_HOLD (E1)" in _conflict_note(found)


# --- AC5: no gate, uncited changes nothing --------------------------------------------------


def test_the_hold_satisfies_no_gate(run: RunDir) -> None:
    """AC5: the earliest copy carrying `TRACED_HOLD` cited for `H:authentic` with two outside
    pages for `H:authentic` and the claim: no `AUTHENTIC_CAPTURE`, no deciding gate."""
    page = "Residents said the flood photo was taken by a local reporter last week."
    write_timeline(run, rec(M1_FAILED, M2_CLEAN))
    held = add(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    assert held.gate_tags == [C.TRACED_HOLD]
    for target in ("H:authentic", "C1"):
        for host in ("a.example.org", "b.example.net"):
            add(run, kind="read", quote="taken by a local reporter", strength=10.0, family=None,
                target=target,
                file=record_fetched_text(run, f"https://{host}/{target[-2:]}", page))  # fmt: skip
    found = report(run)
    assert found.integrity != "AUTHENTIC_CAPTURE"
    assert found.verdict != "AUTHENTIC"
    assert found.deciding_gates == []


def test_an_uncited_hold_changes_no_verdict(run: RunDir) -> None:
    """AC5: `META_AI` and an outside page give `AI_GENERATED`; a timeline that shows
    `TRACED_HOLD`, uncited, changes nothing (the capture side is read on cited items only)."""
    _meta_ai(run)
    _outside_ai_page(run)
    before = report(run).model_dump()
    assert before["verdict"] == "AI_GENERATED"
    write_timeline(run, rec(M1_FAILED, M2_CLEAN))
    assert report(run).model_dump() == before


# --- AC6 and AC7: properties ------------------------------------------------------------------

_CLASSES = ["identical", "recompressed", "resized", "crop", "near_duplicate", "edited",
            "different"]  # fmt: skip


@st.composite
def _rows(draw: st.DrawFn, failed: bool) -> list[dict[str, Any]]:
    """2-4 candidates; with `failed`, some lookups fail, else every lookup is answered."""
    rows = []
    for n in range(1, draw(st.integers(2, 4)) + 1):
        cls = draw(st.sampled_from(_CLASSES))
        fields: dict[str, Any] = {
            "covers_subject": cls != "crop" or draw(st.booleans()),
            "near_threshold": cls == "different" or draw(st.integers(0, 5)) == 0,
            "attributions": draw(st.sampled_from([[], [CREDIT]])),
            "ai_statements": draw(st.sampled_from([[], [AI]])),
            "overlay": cls == "near_duplicate" and draw(st.booleans()),
            "mirrored": draw(st.integers(0, 5)) == 0,
        }
        if n == 1 or draw(st.booleans()):
            rows.append(cand(f"M{n}", cls, draw(st.sampled_from([T10, T11, T12])), **fields))
        else:
            statuses = ["none", "digest_mismatch", *(["unavailable"] if failed else [])]
            status = draw(st.sampled_from(statuses))
            rows.append(cand(f"M{n}", cls, None, archive_status=status, **fields))
    return rows


@settings(max_examples=200, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(rows=_rows(failed=False), data=st.data())
def test_without_an_outage_no_tag_changes(
    gate_run: RunDir, rows: list[dict[str, Any]], data: st.DataObject
) -> None:
    """AC6: without an `unavailable` candidate no pointer shows `TRACED_HOLD` (the other tags
    are pinned by the existing suites, which pass unchanged on such records)."""
    record = rec(*rows)
    pointer = data.draw(st.sampled_from(
        ["/result/earliest", *(f"/result/candidates/{i}" for i in range(len(rows)))]
    ))  # fmt: skip
    if pointer == "/result/earliest" and record["earliest"] is None:
        return
    assert C.TRACED_HOLD not in tags(gate_run, record, pointer, "H:authentic")


def _whole_dated(rows: list[dict[str, Any]]) -> list[int]:
    return [
        i
        for i, r in enumerate(rows)
        if r["archived_at"] is not None and may_be_earliest(TimelineCandidate.model_validate(r))
    ]


def _fail(rows: list[dict[str, Any]], i: int) -> list[dict[str, Any]]:
    failed = dict(rows[i], archived_at=None, archive_status="unavailable")
    return [failed if n == i else r for n, r in enumerate(rows)]


def _ai_side(run: RunDir, kind: str) -> None:
    """One AI declaration that needs corroboration, of the subject or an outside origin."""
    if kind == "META_AI":
        _meta_ai(run)
    else:
        write_test_output(run, "out/wm.json", {"tags": ["WATERMARK_AI"]})
        add(run, file="out/wm.json", family="watermark", target="H:ai_generated",
            origin="subject")  # fmt: skip


def _verdict(
    run: RunDir, record: dict[str, Any], cite: str | None, ai: str | None
) -> VerdictReport:
    """A board over `record`: the credited copy cited for `cite` (the earliest copy; when there
    is none, the credited copy whose lookup failed, as the same copy the agent cited before the
    outage, else the first credited row), an AI declaration `ai` (or the earliest copy's
    `ORIGIN_AI`), and an outside AI page."""
    write_timeline(run, record)
    if cite is not None:
        rows = list(enumerate(record["candidates"]))
        credited = [
            i for i, c in rows if c["attributions"] and c["archive_status"] == "unavailable"
        ]
        credited += [i for i, c in rows if c["attributions"] and i not in credited]
        pointers = ["/result/earliest", *(f"/result/candidates/{i}" for i in credited)]
        for pointer in pointers:
            try:
                add(run, file=TIMELINE, pointer=pointer, target=cite)
                break
            except BadInputError:
                continue
    if ai is not None:
        _ai_side(run, ai)
    else:
        with contextlib.suppress(BadInputError):
            add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    _outside_ai_page(run)
    return report(run)


@pytest.mark.slow
@settings(max_examples=80, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(
    rows=_rows(failed=False),
    data=st.data(),
    cite=st.sampled_from([None, "H:authentic", "H:ai_generated"]),
    ai=st.sampled_from([None, "META_AI", "WATERMARK_AI"]),
)
def test_i14e_a_failed_lookup_never_moves_the_verdict_to_ai_generated(
    tmp_path_factory: pytest.TempPathFactory,
    rows: list[dict[str, Any]],
    data: st.DataObject,
    cite: str | None,
    ai: str | None,
) -> None:
    """AC7, I14e: making a whole-subject, `edited` or overlay candidate `unavailable` never
    moves the verdict to `AI_GENERATED`, whatever the AI declaration and the citation."""
    candidates = [
        i for i, r in enumerate(rows)
        if r["archived_at"] is not None
        and (i in _whole_dated(rows) or r["class"] == "edited" or r["overlay"])
    ]  # fmt: skip
    if not candidates:
        return
    i = data.draw(st.sampled_from(candidates))
    before = _verdict(make_run(tmp_path_factory.mktemp("before")), rec(*rows), cite, ai)
    after = _verdict(make_run(tmp_path_factory.mktemp("after")), rec(*_fail(rows, i)), cite, ai)
    if after.verdict == "AI_GENERATED":
        assert before.verdict == "AI_GENERATED", (rows, i, after.notes)


def test_the_test_dates_are_ordered() -> None:
    assert T10 < T11 < T12
