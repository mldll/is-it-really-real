"""Tests for task M6-21: an archive outage never eases an AI verdict (ADR-0030 section 10,
wording R-9; EVIDENCE-RULES section 7 `ORIGIN_AI` and `NEAR_LIMIT_HOLD` rows, invariant I14e).

While a whole-subject candidate of a firstseen record (`may_be_earliest`) is `unavailable`, its
`/result/earliest` gives no `ORIGIN_AI`, and shows `NEAR_LIMIT_HOLD` when the earliest copy
carries an AI statement. Use case: a real photo first published with an agency credit (M1),
later reposted by a site calling it "AI-generated" (M2); M1's Wayback lookup fails.

Boards are built through the library API as in `tests/test_board_uncited_timelines.py`, whose
helpers are reused; timelines are `irr.firstseen/1` records evaluated by the production
predicate.
"""

import contextlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.cli import BadInputError
from irr_common.firstseen_model import TimelineCandidate, may_be_earliest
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


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The `irr.test/1` predicate of `tests/test_board_uncited_timelines.py`."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m621") / RUN_ID)


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    return make_run(tmp_path)


def _failed(cid: str, cls: str = "recompressed", **fields: Any) -> dict[str, Any]:
    """A candidate whose archive lookup failed (`archive_status: unavailable`, no date)."""
    return cand(cid, cls, None, archive_status="unavailable", **fields)


M1_FAILED_CREDIT = _failed("M1", attributions=[CREDIT])
M1_FAILED_PLAIN = _failed("M1")
M1_FOUND_CREDIT = cand("M1", "recompressed", T10, attributions=[CREDIT])
M2_AI = cand("M2", "recompressed", T11, ai_statements=[AI])


# --- 1, 2. Gate level -------------------------------------------------------------------------


@pytest.mark.parametrize("m1", [M1_FAILED_CREDIT, M1_FAILED_PLAIN], ids=["credit", "plain"])
def test_a_failed_whole_copy_withholds_origin_ai_and_holds(
    gate_run: RunDir, m1: dict[str, Any]
) -> None:
    """AC1, AC2: M1 (whole, `unavailable`, a credit or no statement) and M2 (whole, found, an
    AI statement): `/result/earliest` (M2) shows `NEAR_LIMIT_HOLD`, not `ORIGIN_AI`; a credited
    M1 also shows `TRACED_HOLD` there (ADR-0030 section 13, M6-23)."""
    record = rec(m1, M2_AI)
    assert record["earliest"]["candidate"] == "M2"
    traced = {C.TRACED_HOLD} if m1["attributions"] else set()
    assert earliest_tags(gate_run, record) == frozenset({C.NEAR_LIMIT_HOLD, *traced})


def test_with_the_credited_copy_found_earlier_origin_traced_is_unchanged(
    gate_run: RunDir,
) -> None:
    """AC1: with M1's lookup answered (archived before M2), M1 is the earliest copy and gives
    `ORIGIN_TRACED` as before M6-21."""
    record = rec(M1_FOUND_CREDIT, M2_AI)
    assert earliest_tags(gate_run, record) == frozenset({C.ORIGIN_TRACED})


def test_without_the_failed_copy_origin_ai_is_unchanged(gate_run: RunDir) -> None:
    """AC4: no `unavailable` whole-subject candidate: the AI earliest copy gives `ORIGIN_AI`."""
    assert earliest_tags(gate_run, rec(M2_AI)) == frozenset({C.ORIGIN_AI})
    assert earliest_tags(gate_run, rec(M1_FOUND_CREDIT | {"archived_at": T12}, M2_AI)) == {
        C.ORIGIN_AI
    }


@pytest.mark.parametrize(
    "failed",
    [_failed("M1", "edited"), _failed("M1", "near_duplicate"),
     _failed("M1", "crop", covers_subject=False),
     cand("M1", "recompressed", None, archive_status="none"),
     cand("M1", "recompressed", None, archive_status="digest_mismatch")],
    ids=["edited", "near-duplicate", "crop-not-covering", "none", "digest-mismatch"],
)  # fmt: skip
def test_a_failed_row_that_cannot_be_the_earliest_copy_withholds_nothing(
    gate_run: RunDir, failed: dict[str, Any]
) -> None:
    """AC4: an `unavailable` `edited` or `near_duplicate` row (or a crop that does not cover the
    subject) can never be the earliest copy, and an answered lookup (`none`,
    `digest_mismatch`) is no outage: `ORIGIN_AI` stays."""
    assert earliest_tags(gate_run, rec(failed, M2_AI)) == frozenset({C.ORIGIN_AI})


@pytest.mark.parametrize(
    "failed",
    [_failed("M1", "identical"), _failed("M1", "resized"),
     _failed("M1", "crop", covers_subject=True),
     _failed("M1", "different", near_threshold=True)],
    ids=["identical", "resized", "crop-covering", "flagged-different"],
)  # fmt: skip
def test_every_row_that_may_be_the_earliest_copy_withholds(
    gate_run: RunDir, failed: dict[str, Any]
) -> None:
    """R-9 scope: `identical`, `recompressed`, `resized`, `crop` with `covers_subject`, or a
    flagged `different` row, whose lookup failed, withholds `ORIGIN_AI` (and holds)."""
    assert earliest_tags(gate_run, rec(failed, M2_AI)) == frozenset({C.NEAR_LIMIT_HOLD})


def test_a_failed_copy_beside_a_dated_ai_earliest_copy_with_ai_holds(gate_run: RunDir) -> None:
    """R-9 replaces the A5 reading "a failed AI copy beside a dated AI earliest copy keeps
    `ORIGIN_AI`": the failed copy may be the earlier one, so the AI earliest copy holds."""
    assert earliest_tags(gate_run, rec(M2_AI, _failed("M3", ai_statements=[AI]))) == {
        C.NEAR_LIMIT_HOLD
    }


def test_a_failed_copy_beside_a_clean_earliest_copy_shows_nothing_new(gate_run: RunDir) -> None:
    """The hold is added only where `ORIGIN_AI` was withheld: a clean earliest copy beside a
    failed clean copy shows no tag (as before M6-21)."""
    assert earliest_tags(gate_run, rec(cand("M2", "recompressed", T11), M1_FAILED_PLAIN)) == (
        frozenset()
    )


# --- 3. Verdict level -------------------------------------------------------------------------


def _ai_board(run: RunDir, record: dict[str, Any]) -> None:
    """The use case's board: the timeline's earliest copy cited (computed, its own outside
    origin) for `H:ai_generated`, and a `read` quote of another domain saying it is AI."""
    write_timeline(run, record)
    add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    page = "Fact-checkers said the flood photo was made with an AI tool."
    add(run, kind="read", quote="made with an AI tool", strength=10.0, family=None,
        target="H:ai_generated",
        file=record_fetched_text(run, "https://a.example.org/ai", page))  # fmt: skip


def test_the_use_case_board_is_ai_generated_without_m1(run: RunDir) -> None:
    """Control: with M2 alone, `ORIGIN_AI` and an outside quote give `AI_GENERATED`."""
    _ai_board(run, rec(M2_AI))
    assert report(run).verdict == "AI_GENERATED"


@pytest.mark.parametrize("m1", [M1_FAILED_CREDIT, M1_FAILED_PLAIN], ids=["credit", "plain"])
def test_the_outage_never_gives_ai_generated(run: RunDir, m1: dict[str, Any]) -> None:
    """AC3: M1's lookup failed: the cited earliest copy (M2) carries the hold, not `ORIGIN_AI`,
    so the verdict is not `AI_GENERATED` (`UNKNOWN`), and the note names the hold. A credited M1
    also puts `TRACED_HOLD` on the same item, so the board is `CONFLICT` (ADR-0030 section 13,
    M6-23: the run cannot tell which publication came first); the verdict is `UNVERIFIED`
    either way."""
    _ai_board(run, rec(m1, M2_AI))
    found = report(run)
    assert found.verdict == "UNVERIFIED"
    if m1["attributions"]:
        assert found.integrity == "CONFLICT"
        assert any("TRACED_HOLD (E1) and NEAR_LIMIT_HOLD (E1)" in n for n in found.notes)
        return
    assert found.integrity == "UNKNOWN"
    assert any(
        n.startswith("missing: AI_GENERATED") and "NEAR_LIMIT_HOLD" in n for n in found.notes
    ), found.notes


def test_with_the_lookup_answered_the_credited_copy_gives_no_ai_verdict(run: RunDir) -> None:
    """AC3: M1 found and earliest (credited): `ORIGIN_TRACED` at the cited earliest copy, no AI
    tag: not `AI_GENERATED` either."""
    _ai_board(run, rec(M1_FOUND_CREDIT, M2_AI))
    found = report(run)
    assert found.verdict != "AI_GENERATED"
    assert found.integrity != "AI_GENERATED"


def test_a_signed_ai_declaration_is_unchanged_by_the_outage(run: RunDir) -> None:
    """AC3: an AI verdict resting on `C2PA_AI` (no corroboration needed) is unchanged by the
    uncited outage timeline: its hold is on the AI side of the conflict check."""
    write_test_output(run, "out/c.json", {"tags": ["C2PA_AI"]})
    add(run, family="c2pa", target="H:ai_generated", origin="subject")
    before = report(run)
    assert before.verdict == "AI_GENERATED"
    write_timeline(run, rec(M1_FAILED_CREDIT, M2_AI))
    after = report(run)
    assert (after.verdict, after.integrity) == (before.verdict, before.integrity)


# --- 5. I14e as a property ----------------------------------------------------------------------

_CLASSES = ["identical", "recompressed", "resized", "crop", "near_duplicate", "edited",
            "different"]  # fmt: skip
_DATES = [T10, T11, T12]


@st.composite
def _records(draw: st.DrawFn) -> tuple[list[dict[str, Any]], int]:
    """Firstseen candidates (2-4 rows) and the index of a dated whole-subject row to fail."""
    count = draw(st.integers(2, 4))
    rows = []
    for n in range(1, count + 1):
        cls = draw(st.sampled_from(_CLASSES))
        dated = draw(st.booleans()) or n == 1
        fields: dict[str, Any] = {
            "covers_subject": cls != "crop" or draw(st.booleans()),
            "near_threshold": cls == "different" or draw(st.integers(0, 5)) == 0,
            "attributions": draw(st.sampled_from([[], [CREDIT]])),
            "ai_statements": draw(st.sampled_from([[], [AI]])),
            "overlay": cls == "near_duplicate" and draw(st.booleans()),
        }
        if dated:
            row = cand(f"M{n}", cls, draw(st.sampled_from(_DATES)), **fields)
        else:
            status = draw(st.sampled_from(["none", "unavailable", "digest_mismatch"]))
            row = cand(f"M{n}", cls, None, archive_status=status, **fields)
        rows.append(row)
    whole = [
        i
        for i, r in enumerate(rows)
        if r["archived_at"] is not None and may_be_earliest(TimelineCandidate.model_validate(r))
    ]
    if not whole:  # make the first row a dated whole copy
        kept = {k: rows[0][k] for k in ("attributions", "ai_statements")}
        rows[0] = cand("M1", "recompressed", T11, **kept)
        whole = [0]
    return rows, draw(st.sampled_from(whole))


def _fail(rows: list[dict[str, Any]], i: int) -> list[dict[str, Any]]:
    failed = dict(rows[i], archived_at=None, archive_status="unavailable")
    return [failed if n == i else r for n, r in enumerate(rows)]


@settings(max_examples=200, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(case=_records())
def test_i14e_a_failed_lookup_never_adds_origin_ai(
    gate_run: RunDir, case: tuple[list[dict[str, Any]], int]
) -> None:
    """I14e (gate level): making a whole-subject candidate `unavailable` leaves no `ORIGIN_AI`
    at `/result/earliest`, and the hold stands wherever the new earliest copy carries an AI
    statement."""
    rows, i = case
    after = rec(*_fail(rows, i))
    tags = earliest_tags(gate_run, after)
    assert C.ORIGIN_AI not in tags
    if after["earliest"] is not None and after["earliest"]["ai_statements"]:
        assert C.NEAR_LIMIT_HOLD in tags


def _verdict(run: RunDir, record: dict[str, Any]) -> str:
    """The verdict of the use case's board over `record` (the earliest copy cited when there is
    one; a refused citation is left out)."""
    write_timeline(run, record)
    with contextlib.suppress(BadInputError):
        add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    add(run, kind="read", quote=QUOTE, strength=10.0, family=None, target="H:ai_generated",
        file=record_fetched_text(run, "https://a.example.org/ai", PAGE))  # fmt: skip
    return report(run).verdict


@pytest.mark.slow
@settings(max_examples=60, deadline=None,
          suppress_health_check=[HealthCheck.function_scoped_fixture])  # fmt: skip
@given(case=_records())
def test_i14e_a_failed_lookup_never_moves_the_verdict_to_ai_generated(
    tmp_path_factory: pytest.TempPathFactory, case: tuple[list[dict[str, Any]], int]
) -> None:
    """I14e (verdict level): over generated records, the use case's board (the earliest copy
    cited for `H:ai_generated`, an outside quote) is never `AI_GENERATED` with the failed
    lookup, whatever it was with the lookup answered."""
    rows, i = case
    before = _verdict(make_run(tmp_path_factory.mktemp("before")), rec(*rows))
    after = _verdict(make_run(tmp_path_factory.mktemp("after")), rec(*_fail(rows, i)))
    assert after != "AI_GENERATED", before
