"""The board rules of ADR-0032 (task M7-05): one test per acceptance criterion that has no
home in an existing module (Q2-Q7). Q1 is in `tests/adversarial/test_board_m6_09_attacks.py`,
Q8 and Q9 in `tests/adversarial/test_board_m6_19_attacks.py`, Q10 in
`tests/test_board_detectors.py`, Q11 and Q12 in `tests/test_board_withdrawn_checks.py`.

Invariants I26 and I27 of EVIDENCE-RULES section 10 are held by these tests together with the
ones named above. Every decision only lowers or keeps a verdict (except Q9, a motion-only
keyframe row's copy class): each test shows the lowered verdict and, where the spec asks, the
control that keeps the verdict it had.
"""

from pathlib import Path
from typing import Any

import pytest
from irr_common.board_gates import GateTag
from irr_common.board_model import Board, Claim, Subject
from irr_common.board_rules import RunFacts, UntimedCopy, derive_verdict
from irr_common.board_store import load_board
from irr_common.cli import RefusedError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m6_09_attacks import STALE, subject_files
from tests.adversarial.test_board_m6_21_attacks import AI_PAGE, AI_QUOTE
from tests.conftest import need_tool, record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_board_timeline import AI, T10, T11, T12, cand, rec
from tests.test_board_uncited_timelines import (
    FIRSTSEEN,
    TIMELINE,
    add,
    make_run,
    report,
    signed_capture,
    traced_origin,
    write_timeline,
)
from tests.test_board_uncited_timelines import registry as registry
from tests.test_gates_intake import SCHEMA as INTAKE
from tests.test_gates_intake import record, result
from tests.test_intake import hide_tools, run_intake
from tests.test_intake import make_run as intake_run

EXIFTOOL_EXISTS = (
    "an exiftool reading of this subject file exists in the run: run intake.py again with exiftool"
)


def _reading(run: RunDir, extractor: str, **tools: Any) -> dict[str, Any]:
    """An intake result of every subject file of `run` read by `extractor`, no declarations."""
    records = []
    for f in subject_files(run):
        item = record(path=f.path, sha256=f.sha256)
        if extractor != "exiftool":
            item["metadata"] = {**item["metadata"], "extractor": extractor,
                                "exiftool_version": None}  # fmt: skip
        records.append(item)
    if extractor != "exiftool":
        tools = {"exiftool": None, **tools}
    return result(*records, tools=tools)


# --- Q2: a fallback reading after an exiftool reading --------------------------------------------


def test_q2_a_fallback_reading_cannot_replace_an_exiftool_record(tmp_path: Path) -> None:
    """The output guard (SCRIPT-CONTRACT section 9): a `pillow` or `none` reading onto the path
    of a recorded exiftool reading of the same file is refused (exit 4); the record stays."""
    run = make_run(tmp_path, measured=False)
    write_test_output(run, "intake/intake.json", _reading(run, "exiftool"), schema=INTAKE)
    before = (run.path / "intake/intake.json").read_bytes()
    for extractor in ("pillow", "none"):
        with pytest.raises(RefusedError) as caught:
            write_test_output(run, "intake/intake.json", _reading(run, extractor), schema=INTAKE)
        assert caught.value.code == 4
        assert caught.value.message == (
            "intake/intake.json holds an exiftool reading of input/subject.jpg; run intake.py "
            "with exiftool, or write the fallback reading to another path"
        )
    assert (run.path / "intake/intake.json").read_bytes() == before
    # An exiftool reading may replace an exiftool reading (a plain re-run).
    write_test_output(run, "intake/intake.json", _reading(run, "exiftool"), schema=INTAKE)


def test_q2_intake_without_exiftool_onto_the_default_path_exits_4(
    tmp_path: Path, media: MediaFixtures, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    need_tool("exiftool")
    run = intake_run(tmp_path, [media.camera], capsys)
    code, _, err = run_intake(run, capsys)
    assert code == 0, err
    before = (run.path / "intake/intake.json").read_bytes()
    lines = len((run.path / ".irr" / "outputs.jsonl").read_text("utf-8").splitlines())
    hide_tools(monkeypatch, "exiftool")
    code, _, err = run_intake(run, capsys)
    assert code == 4, err
    assert "holds an exiftool reading of input/" in err
    assert (run.path / "intake/intake.json").read_bytes() == before
    assert len((run.path / ".irr" / "outputs.jsonl").read_text("utf-8").splitlines()) == lines
    code, _, err = run_intake(run, capsys, "--out", "intake/pillow.json")
    assert code == 0, err  # another path is allowed: both stay latest outputs


def test_q2_a_fallback_reading_beside_an_exiftool_reading_of_other_tables_is_an_error(
    tmp_path: Path,
) -> None:
    """The exiftool record was made with another AI-rules table (a skill update), so the
    predicate reads nothing of it; the fallback reading at another path was made with the
    installed tables. Today it would measure the file; since Q2 it does not: predicate error."""
    run = make_run(tmp_path, measured=False)
    old = _reading(run, "exiftool", ai_rules_sha256=STALE)
    write_test_output(run, "intake/intake.json", old, schema=INTAKE)
    write_test_output(run, "intake/pillow.json", _reading(run, "pillow"), schema=INTAKE)
    traced_origin(run)
    found = report(run)
    assert found.verdict == "UNVERIFIED"
    assert any(EXIFTOOL_EXISTS in n for n in found.notes), found.notes


@pytest.mark.parametrize("extractor", ["pillow", "exiftool"])
def test_q2_a_run_with_one_reading_still_measures_the_file(tmp_path: Path, extractor: str) -> None:
    """A run with only a Pillow reading measures the file, unchanged (control)."""
    run = make_run(tmp_path, measured=False)
    write_test_output(run, "intake/intake.json", _reading(run, extractor), schema=INTAKE)
    traced_origin(run)
    assert report(run).verdict == "AUTHENTIC"


def test_q2_an_exiftool_reading_beside_a_fallback_measures_the_file(tmp_path: Path) -> None:
    run = make_run(tmp_path, measured=False)
    write_test_output(run, "intake/pillow.json", _reading(run, "pillow"), schema=INTAKE)
    write_test_output(run, "intake/intake.json", _reading(run, "exiftool"), schema=INTAKE)
    traced_origin(run)
    assert report(run).verdict == "AUTHENTIC"


# --- Q3: an uncited near-limit hold removes the row's and the page's origin ----------------------

CDN = "https://cdn-pictures.org/i/42.png"
GALLERY_PAGE = "https://gallery.net/art/42"


def _meta_ai(run: RunDir) -> None:
    write_test_output(run, "out/meta.json", {"tags": ["META_AI"]})
    add(run, file="out/meta.json", family="exif", target="H:ai_generated", origin="subject")


def _quote(run: RunDir, url: str) -> None:
    add(run, kind="read", quote=AI_QUOTE, strength=10.0, family=None, target="H:ai_generated",
        file=record_fetched_text(run, url, AI_PAGE))  # fmt: skip


def _gallery_row(cid: str, archived_at: str | None, **fields: Any) -> dict[str, Any]:
    """A row whose picture is served from a CDN and whose page (no `page_origin_basis`) is on
    gallery.net: the row's origin is the CDN's, its page's is gallery.net's."""
    return cand(cid, "recompressed", archived_at, page_url=GALLERY_PAGE, image_url=CDN,
                image_final_url=CDN, page_origin_basis=None, **fields)  # fmt: skip


@pytest.mark.parametrize("cited", ["not-cited", "cited"])
def test_q3_a_near_limit_hold_removes_its_row_and_page_origin_cited_or_not(
    tmp_path: Path, cited: str
) -> None:
    """`META_AI` of the subject and a quote of the gallery page: `AI_GENERATED` (control). A
    latest timeline whose earliest copy is that page's row, flagged (`near_threshold`) and
    carrying an AI statement, shows `NEAR_LIMIT_HOLD`: the hold removes the row's origin (the
    CDN) and its page's (gallery.net), so the quote no longer corroborates. The verdict is the
    same whether a `computed` item cites the hold or not (before Q3 the uncited hold removed
    nothing, the cited one only the CDN)."""
    run = make_run(tmp_path)
    _meta_ai(run)
    _quote(run, GALLERY_PAGE)
    assert report(run).verdict == "AI_GENERATED"
    write_timeline(run, rec(_gallery_row("M1", T10, ai_statements=[AI], near_threshold=True)))
    if cited == "cited":
        item = add(run, file=TIMELINE, pointer="/result/earliest", target="C1", strength=2.0)
        assert item.gate_tags == [GateTag.NEAR_LIMIT_HOLD]
        assert item.origin == "domain:cdn-pictures.org"
    found = report(run)
    assert found.verdict == "UNVERIFIED", found.notes
    assert any("domain:gallery.net" in n and "NEAR_LIMIT_HOLD" in n for n in found.notes)


# --- Q4: an ORIGIN_AI read from a page counts under the page's origin ---------------------------


@pytest.mark.parametrize(("quoted", "decides"), [(GALLERY_PAGE, False),
                                                 ("https://a.example.org/ai", True)])  # fmt: skip
def test_q4_origin_ai_from_a_page_and_a_quote_of_that_page_are_one_site(
    tmp_path: Path, quoted: str, decides: bool
) -> None:
    """The row's `ORIGIN_AI` (origin: the CDN, as the row has no `page_origin_basis`) and a
    quote of the same gallery page are one site for the AI corroboration: no `AI_GENERATED`.
    A quote of another site corroborates (control). The item keeps the CDN origin."""
    run = make_run(tmp_path)
    write_timeline(run, rec(_gallery_row("M1", T10, ai_statements=[AI])))
    item = add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated")
    assert item.gate_tags == [GateTag.ORIGIN_AI]
    assert item.origin == "domain:cdn-pictures.org"
    _quote(run, quoted)
    assert (report(run).verdict == "AI_GENERATED") is decides


# --- Q5: only origins that say "AI" corroborate ---------------------------------------------------


@pytest.mark.parametrize(("tags", "decides"), [([], False), (["EARLIER_COPY"], False),
                                               (["ORIGIN_AI"], True)])  # fmt: skip
def test_q5_a_watermark_and_an_outside_item_without_an_ai_tag_is_not_ai_generated(
    tmp_path: Path, tags: list[str], decides: bool
) -> None:
    run = make_run(tmp_path)
    write_test_output(run, "out/w.json", {"tags": ["WATERMARK_AI"]})
    add(run, file="out/w.json", family="watermark", target="H:ai_generated", origin="subject")
    write_test_output(run, "out/x.json", {"tags": tags})
    add(run, file="out/x.json", family="firstseen", target="H:ai_generated",
        origin="domain:outside.example.com", strength=10.0)  # fmt: skip
    found = report(run)
    assert (found.verdict == "AI_GENERATED") is decides, found.notes
    if not decides:
        [note] = [n for n in found.notes if n.startswith("open: H:ai_generated")]
        assert "needs a supporting gate item" in note
        assert "a second origin that says it is AI-generated" in note


# --- Q6: a matched copy without a recorded timeline withholds AUTHENTIC -------------------------

MATCH = "match/match-1a2b3c4d.json"


def _match(run: RunDir, rel: str = MATCH) -> InputRef:
    rows = [{"id": "M1", "class": "recompressed"},
            {"id": "M2", "class": "different", "near_threshold": True},
            {"id": "M3", "class": "different"}, {"id": "M4", "class": "undecodable"}]  # fmt: skip
    return write_test_output(run, rel, {"candidates": rows}, schema="irr.match/1")


def _timeline_over(run: RunDir, match: InputRef, record: dict[str, Any], rel: str) -> str:
    inputs = [*load_board(run).subject_files, match]
    write_test_output(run, rel, record, schema=FIRSTSEEN, inputs=inputs)
    return rel


def test_q6_a_capture_with_untimed_copies_is_not_authentic(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    signed_capture(run)
    match = _match(run)
    found = report(run)
    assert found.verdict == "UNVERIFIED"
    note = (
        f"missing: AUTHENTIC needs a recorded timeline of every copy the run matched: {MATCH} "
        f"candidate M1 has none; run firstseen.py on {MATCH}"
    )
    assert note in found.notes
    # A timeline over M1 only: the flagged different row M2 counts as a copy here.
    _timeline_over(run, match, rec(cand("M1", "recompressed", T11)), "timeline/a.json")
    found = report(run)
    assert any(f"{MATCH} candidate M2 has none" in n for n in found.notes), found.notes
    # A timeline of another match record (other bytes) covers nothing.
    other = _match(run, "match/other.json")
    assert other.sha256 == match.sha256
    flagged = cand("M2", "different", None, near_threshold=True)
    _timeline_over(run, InputRef(path=MATCH, sha256="0" * 64),
                   rec(cand("M1", "recompressed", T11), flagged), "timeline/b.json")  # fmt: skip
    assert report(run).verdict == "UNVERIFIED"
    _timeline_over(run, other, rec(cand("M1", "recompressed", T11), flagged), "timeline/c.json")
    found = report(run)
    assert any(f"{MATCH} candidate M2 has none" in n for n in found.notes)  # other.json only
    _timeline_over(run, match, rec(cand("M1", "recompressed", T11), flagged), "timeline/d.json")
    assert report(run).verdict == "AUTHENTIC"


def _plain_board(*evidence: Any) -> Board:
    return Board(
        mode="media", run_id="20260101T000000Z-0000000a", revision=1,
        subject=Subject(files=[InputRef(path="input/s.jpg", sha256="a" * 64)],
                        claimed_context=UntrustedText(text="A flood")),
        claims=[Claim(id="C1", kind="time", text="In 2026.")], evidence=list(evidence),
    )  # fmt: skip


def test_q6_never_withholds_out_of_context_or_ai_generated() -> None:
    from tests.test_board_verdict import ev

    untimed = RunFacts(untimed_copies=(UntimedCopy(file=MATCH, candidate="M1"),))
    ooc = ev(1, "C1", direction="contradicts", strength=20.0, origin="domain:a.com",
             family="firstseen", tags=[GateTag.EARLIER_COPY]).evidence  # fmt: skip
    board = _plain_board(ooc)
    tags = {"E1": frozenset({GateTag.EARLIER_COPY})}
    assert derive_verdict(board, tags, facts=untimed).verdict == "OUT_OF_CONTEXT"
    ai = ev(1, "H:ai_generated", strength=20.0, origin="subject", family="c2pa",
            tags=[GateTag.C2PA_AI]).evidence  # fmt: skip
    board = _plain_board(ai)
    tags = {"E1": frozenset({GateTag.C2PA_AI})}
    assert derive_verdict(board, tags, facts=untimed).verdict == "AI_GENERATED"


# --- Q7: every timeline is kept; an answered outage lifts its hold ------------------------------


def _failed(cid: str, **fields: Any) -> dict[str, Any]:
    return cand(cid, "recompressed", None, archive_status="unavailable", **fields)


FIRST = rec(_failed("M1", ai_statements=[AI]), cand("M2", "recompressed", T11))
SECOND = rec(cand("M1", "recompressed", None, archive_status="none", ai_statements=[AI]),
             cand("M2", "recompressed", T11))  # fmt: skip


def test_q7_an_answered_outage_lifts_the_older_timelines_hold(tmp_path: Path) -> None:
    """The first timeline's whole-subject AI copy M1 could not be looked up (`unavailable`):
    `NEAR_LIMIT_HOLD` at its earliest copy, against the signed capture: `CONFLICT`. A second
    timeline on the same match record answers M1 (`none`): the hold is not read and the verdict
    is the one the second alone gives (`AUTHENTIC`)."""
    alone = tmp_path / "alone"
    alone.mkdir()
    control = make_run(alone)
    signed_capture(control)
    _timeline_over(control, _match_of_two(control), SECOND, "timeline/firstseen-1a2b3c4d.json")
    assert report(control).verdict == "AUTHENTIC"
    run = make_run(tmp_path)
    signed_capture(run)
    match = _match_of_two(run)
    first = _timeline_over(run, match, FIRST, "timeline/firstseen-1a2b3c4d.json")
    found = report(run)
    assert found.integrity == "CONFLICT"
    assert f"NEAR_LIMIT_HOLD in {first} at /result/earliest (not cited)" in found.notes[0]
    _timeline_over(run, match, SECOND, "timeline/firstseen-1a2b3c4d-2.json")
    assert report(run).verdict == "AUTHENTIC"


def test_q7_a_timeline_on_another_match_record_lifts_nothing(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    signed_capture(run)
    _timeline_over(run, _match_of_two(run), FIRST, "timeline/firstseen-1a2b3c4d.json")
    other = _match_of_two(run, "match/match-other.json", extra=True)
    _timeline_over(run, other, SECOND, "timeline/firstseen-other.json")
    assert report(run).integrity == "CONFLICT"


def test_q7_an_outage_not_answered_for_every_candidate_lifts_nothing(tmp_path: Path) -> None:
    """The later timeline answers M1 but the first also failed M3: the hold stays."""
    run = make_run(tmp_path)
    signed_capture(run)
    match = _match_of_two(run, extra=True)
    first = rec(_failed("M1", ai_statements=[AI]), cand("M2", "recompressed", T11), _failed("M3"))
    _timeline_over(run, match, first, "timeline/firstseen-1a2b3c4d.json")
    second = rec(cand("M1", "recompressed", None, archive_status="none", ai_statements=[AI]),
                 cand("M2", "recompressed", T11), _failed("M3"))  # fmt: skip
    _timeline_over(run, match, second, "timeline/firstseen-1a2b3c4d-2.json")
    assert report(run).integrity == "CONFLICT"


def test_q7_a_later_timeline_never_lifts_a_hold_of_a_flagged_row(tmp_path: Path) -> None:
    """Only an outage hold is lifted: a hold from a row near a limit stays (Q7 (b'))."""
    run = make_run(tmp_path)
    signed_capture(run)
    match = _match_of_two(run)
    first = rec(_failed("M1"), cand("M2", "recompressed", T11, ai_statements=[AI],
                                     near_threshold=True))  # fmt: skip
    _timeline_over(run, match, first, "timeline/firstseen-1a2b3c4d.json")
    second = rec(cand("M1", "recompressed", T12), cand("M2", "recompressed", T11))  # clean
    _timeline_over(run, match, second, "timeline/firstseen-1a2b3c4d-2.json")
    assert report(run).integrity == "CONFLICT"


def _match_of_two(run: RunDir, rel: str = MATCH, *, extra: bool = False) -> InputRef:
    rows = [{"id": "M1", "class": "recompressed"}, {"id": "M2", "class": "recompressed"}]
    if extra:
        rows.append({"id": "M3", "class": "recompressed"})
    return write_test_output(run, rel, {"candidates": rows}, schema="irr.match/1")


def test_q7_a_lifted_hold_is_not_read_on_an_item_citing_it(tmp_path: Path) -> None:
    """The outage lift holds for a cited hold too: the first timeline cited at its earliest copy
    (for the event claim, so it decides nothing else) gives `CONFLICT` until the second
    timeline answers M1; then the item no longer carries the hold."""
    run = make_run(tmp_path)
    signed_capture(run)
    match = _match_of_two(run)
    first = _timeline_over(run, match, FIRST, "timeline/firstseen-1a2b3c4d.json")
    item = add(run, file=first, pointer="/result/earliest", target="C1", strength=2.0,
               kind="inferred", family=None, origin="agent")  # fmt: skip
    assert GateTag.NEAR_LIMIT_HOLD in item.gate_tags
    assert report(run).integrity == "CONFLICT"
    _timeline_over(run, match, SECOND, "timeline/firstseen-1a2b3c4d-2.json")
    assert report(run).verdict == "AUTHENTIC"


def test_q7_an_edited_rows_outage_hold_is_lifted_at_its_candidate(tmp_path: Path) -> None:
    """A hold at `/result/candidates/<i>`: an `edited` row whose own lookup failed shows
    `NEAR_LIMIT_HOLD` (its order is unknown) against the capture; a later timeline that dates it
    after the copy (no `LOCAL_EDIT`, no hold) lifts it."""
    run = make_run(tmp_path)
    signed_capture(run)
    rows = [{"id": "M1", "class": "edited"}, {"id": "M2", "class": "recompressed"}]
    match = write_test_output(run, MATCH, {"candidates": rows}, schema="irr.match/1")
    failed = cand("M1", "edited", None, archive_status="unavailable")
    _timeline_over(run, match, rec(failed, cand("M2", "recompressed", T10)),
                   "timeline/firstseen-1a2b3c4d.json")  # fmt: skip
    assert report(run).integrity == "CONFLICT"
    _timeline_over(run, match, rec(cand("M1", "edited", T12), cand("M2", "recompressed", T10)),
                   "timeline/firstseen-1a2b3c4d-2.json")  # fmt: skip
    assert report(run).verdict == "AUTHENTIC"
