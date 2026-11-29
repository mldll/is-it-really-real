"""The answer's earliest-copy line beside deciding partial copies (task M6-26, from M6-12 F5).

`/result/earliest` counts only copies of an earliest class (`firstseen_model.EARLIEST_CLASSES`).
When a cited item shows a dated copy of another class (a `near_duplicate` with an overlay, a crop
that does not cover the subject) and no cited timeline has an earliest copy, `answer.md` says so
and names the earliest dated copy a cited item shows, instead of a bare "none found" right under
the copies that decide the verdict.
"""

import json
from pathlib import Path

import pytest
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.test_board_timeline import cand, rec
from tests.test_report import (
    add,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    new_run,
    registry,  # noqa: F401 - autouse fixture
    verdict,
)
from tests.test_report_m6_15 import answer_of, withdraw

TIME = ("time", "Taken on 1 October 2026.", json.dumps({"start": "2026-10-01T00:00Z",
                                                         "end": "2026-10-01T23:59Z"}))  # fmt: skip
EARLY, LATER = "2026-01-19T07:57:09Z", "2026-01-19T08:17:00Z"


def earliest_line(run: RunDir) -> str:
    [line] = [ln for ln in answer_of(run).splitlines() if ln.startswith("Earliest copy:")]
    return line


def cite(run: RunDir, capsys: pytest.CaptureFixture[str], rel: str, index: int, site: str) -> None:
    add(run, capsys, target="C1", direction="contradicts", kind="computed", strength=20,
        file=rel, pointer=f"/result/candidates/{index}", family="firstseen",
        origin=f"domain:{site}")  # fmt: skip


def r2_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], m85: str | None = EARLY
) -> tuple[RunDir, dict[str, object]]:
    """M6-12 R2: the BBC copy (M85, `near_duplicate` with an overlay) and the nv.ua crop (M100,
    not covering the subject) decide `EARLIER_COPY`; no copy of an earliest class."""
    run = new_run(tmp_path, capsys, TIME)
    bbc = cand("M85", "near_duplicate", m85, overlay=True)
    crop = cand("M100", "crop", LATER, covers_subject=False)
    record = rec(crop, bbc)
    write_test_output(run, "timeline/firstseen-b750fc6d.json", record, schema="irr.firstseen/1")
    ids = [c["id"] for c in record["candidates"]]
    for cid, site in (("M100", "site-M100.com"), ("M85", "site-M85.com")):
        cite(run, capsys, "timeline/firstseen-b750fc6d.json", ids.index(cid), site)
    return run, record


def test_ac1_the_r2_shape_names_the_earliest_dated_cited_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, record = r2_run(tmp_path, capsys)
    assert record["earliest"] is None
    result = verdict(run, capsys)
    assert result["verdict"] == "OUT_OF_CONTEXT", result
    make_report(run, capsys)
    assert earliest_line(run) == (
        "Earliest copy: none of an earliest class (a whole copy or a crop that covers the "
        "subject); earliest dated copy cited: M85 of `timeline/firstseen-b750fc6d.json`, "
        f"archived {EARLY}, site-m85.com (near_duplicate)"
    )


def test_ac1_the_order_is_archived_date_then_timeline_then_candidate_number(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same time in two timelines: the first path wins; in one timeline, the lower
    candidate number (M9 before M10, not by text)."""
    run = new_run(tmp_path, capsys, TIME)
    for rel, ids in (("timeline/firstseen-bbbb.json", ("M2",)),
                     ("timeline/firstseen-aaaa.json", ("M10", "M9"))):  # fmt: skip
        record = rec(*(cand(i, "near_duplicate", EARLY, overlay=True) for i in ids))
        write_test_output(run, rel, record, schema="irr.firstseen/1")
        listed = [c["id"] for c in record["candidates"]]
        for i in ids:
            cite(run, capsys, rel, listed.index(i), f"site-{i}.com")
    verdict(run, capsys)
    make_report(run, capsys)
    assert "copy cited: M9 of `timeline/firstseen-aaaa.json`, archived" in earliest_line(run)


def test_ac1_an_undated_cited_copy_is_never_named_and_the_dated_one_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run, _ = r2_run(tmp_path, capsys, m85=None)
    verdict(run, capsys)
    make_report(run, capsys)
    line = earliest_line(run)
    assert "copy cited: M100 of `timeline/firstseen-b750fc6d.json`" in line
    assert f"archived {LATER}, site-m100.com (crop)" in line
    assert "M85" not in line


def test_ac1_a_withdrawn_item_shows_no_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A withdrawn item adds nothing (ADR-0030 section 8): its copy is not named."""
    run, _ = r2_run(tmp_path, capsys)
    withdraw(run, capsys, "E2", "The overlay copy is a later edition.")
    verdict(run, capsys)
    make_report(run, capsys)
    line = earliest_line(run)
    assert "copy cited: M100 of" in line
    assert "M85" not in line


def test_ac2_an_earliest_copy_keeps_the_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A copy of an earliest class is the earliest copy: the line names it as before, even
    when a cited partial copy is dated earlier."""
    run = new_run(tmp_path, capsys, TIME)
    whole = cand("M3", "recompressed", LATER)
    bbc = cand("M85", "near_duplicate", EARLY, overlay=True)
    record = rec(whole, bbc)
    assert record["earliest"] is not None
    write_test_output(run, "timeline/firstseen.json", record, schema="irr.firstseen/1")
    listed = [c["id"] for c in record["candidates"]]
    cite(run, capsys, "timeline/firstseen.json", listed.index("M85"), "site-M85.com")
    cite(run, capsys, "timeline/firstseen.json", listed.index("M3"), "site-M3.com")
    verdict(run, capsys)
    make_report(run, capsys)
    assert earliest_line(run) == (
        f"Earliest copy: M3 of `timeline/firstseen.json`, archived {LATER}, site-m3.com"
    )


def test_ac3_nothing_dated_and_cited_is_none_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Undated cited copies, and a dated copy no item cites: "none found"."""
    run = new_run(tmp_path, capsys, TIME)
    undated = cand("M85", "near_duplicate", None, overlay=True)
    uncited = cand("M100", "crop", LATER, covers_subject=False)
    record = rec(undated, uncited)
    write_test_output(run, "timeline/firstseen.json", record, schema="irr.firstseen/1")
    listed = [c["id"] for c in record["candidates"]]
    cite(run, capsys, "timeline/firstseen.json", listed.index("M85"), "site-M85.com")
    verdict(run, capsys)
    make_report(run, capsys)
    assert earliest_line(run) == "Earliest copy: none found"


def test_ac3_a_cited_edited_row_is_never_named_a_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only rows of a copy class (section 5) are named: a dated cited `edited` row is not."""
    run = new_run(tmp_path, capsys, TIME)
    record = rec(cand("M5", "edited", EARLY))
    write_test_output(run, "timeline/firstseen.json", record, schema="irr.firstseen/1")
    add(run, capsys, target="H:manipulated", direction="supports", kind="computed",
        strength=20, file="timeline/firstseen.json", pointer="/result/candidates/0",
        family="firstseen", origin="domain:site-m5.com")  # fmt: skip
    verdict(run, capsys)
    make_report(run, capsys)
    assert earliest_line(run) == "Earliest copy: none found"
