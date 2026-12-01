"""Report input checks, answer and verdict wording (task M6-15): G12 (the UNVERIFIED sentence and
header), G6 (`report/answer.md`), G9 (an agent heading marked only on an exact clash), G20 (a
refused draft names phrase, line and rule), B-226 (the settings checked against the init
record) and the report side of withdrawn items (ADR-0030 section 8).
"""

import hashlib
import json
import re
from pathlib import Path

import board
import pytest
import report
import run_case
from irr_common.board_store import load_board
from irr_common.envelope import read_envelope
from irr_common.report_model import ReportResult
from irr_common.report_render import ANSWER_EVIDENCE_LINES, ANSWER_MISSING_LINES
from irr_common.report_text import UNVERIFIED_SENTENCE, skip_notice, unverified_sentence
from irr_common.rundir import RunDir

from tests.test_report import (
    REPORT_JSON,
    REPORT_MD,
    VERDICT_CASES,
    board_for,
    cli,
    computed,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    new_run,
    ok,
    registry,  # noqa: F401 - autouse fixture
    verdict,
)

ANSWER_MD = "report/answer.md"


def answer_of(run: RunDir) -> str:
    return (run.path / ANSWER_MD).read_text("utf-8")


def withdraw(run: RunDir, capsys: pytest.CaptureFixture[str], eid: str, why: str) -> None:
    ok(board.main, ["evidence", "withdraw", "--run", str(run.path), "--id", eid, "--why", why],
       capsys)  # fmt: skip


# --- AC5, G12: the UNVERIFIED sentence and header ---------------------------------------------


def test_r3_shape_a_claim_at_the_threshold_without_a_gate_points_against_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M6-05 R3: C1 has score <= -T and no contradicting gate tag."""
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, [], origin="domain:a-site.com")  # 20 against C1, no tag
    assert verdict(run, capsys)["verdict"] == "UNVERIFIED"
    doc, md, _ = make_report(run, capsys)
    sentence = doc.result.verdict.sentence
    assert sentence == (
        "Not decided: the evidence points against the claimed time (likelihood ratio 1/20), but "
        "it does not meet the rules for a verdict (UNVERIFIED). Missing: a contradicting gate "
        "item (computed or read, strength at least 1.5) with EARLIER_COPY, CONTEXT_CONTRA or "
        "FACTCHECK_MATCH for claim C1."
    )
    assert f"**Verdict: UNVERIFIED** (not decided). {sentence}" in md


def test_r6_shape_a_hypothesis_at_ratio_300_without_an_edit_tag_points_to_an_edit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M6-05 R6: H:manipulated reaches ratio 300 with no LOCAL_EDIT or C2PA_AI_EDIT."""
    run = new_run(tmp_path, capsys, "event")
    computed(run, capsys, [], target="H:manipulated", direction="supports", strength=20)
    computed(run, capsys, [], target="H:manipulated", direction="supports", strength=15,
             origin="domain:a-site.com")  # fmt: skip
    verdict(run, capsys)
    doc, _, out = make_report(run, capsys)
    sentence = doc.result.verdict.sentence
    assert sentence.startswith(
        "Not decided: the evidence points to an edit (likelihood ratio 300), but it does not "
        "meet the rules for a verdict (UNVERIFIED). Missing: a supporting gate item"
    )
    assert "LOCAL_EDIT, C2PA_AI_EDIT or FACTCHECK_EDIT" in sentence  # ADR-0030 section 3
    assert sentence in out
    assert "confidence" not in out


def test_an_empty_board_gives_the_plain_sentence_and_no_confidence_in_the_header(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time")
    verdict(run, capsys)
    doc, md, _ = make_report(run, capsys)
    assert (
        doc.result.verdict.sentence
        == UNVERIFIED_SENTENCE
        == (
            "Not decided: the evidence found does not meet the rules for any verdict yet "
            "(UNVERIFIED). This is no finding that the media is real or fake."
        )
    )
    head = md.split("## 2.")[0]
    assert "**Verdict: UNVERIFIED** (not decided)." in head
    assert "confidence: none" not in md
    assert "Confidence: none" not in md


def test_the_agent_header_of_an_unverified_run_has_no_confidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("UNVERIFIED/missing", tmp_path, capsys, mode="agent")
    draft = tmp_path / "draft.md"
    draft.write_text("A short reading.\n", "utf-8")
    _, md, _ = make_report(run, capsys, "--text", str(draft))
    assert "**Verdict: UNVERIFIED** (not decided). Integrity: UNKNOWN." in md
    assert "confidence" not in md.split("---")[0]


def test_a_decided_header_keeps_its_confidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("OUT_OF_CONTEXT/high", tmp_path, capsys)
    _, md, _ = make_report(run, capsys)
    assert "**OUT_OF_CONTEXT** (confidence: high)." in md


@pytest.mark.parametrize(
    ("notes", "scores", "expected"),
    [
        ([], {}, UNVERIFIED_SENTENCE),
        (
            ["open: C2 (place) is UNVERIFIED: SUPPORTED needs supporting gate items (computed or "
             "read, strength at least 1.5) from two distinct canonical origins (it has 1), or a "
             "supporting gate item carrying C2PA_CAPTURE; CONTRADICTED needs a contradicting "
             "gate item; score(C2) <= -2.303; cited by E1 (supports, read, domain:a.com)"],
            {"C2": 2.995732273553991},
            "Not decided: the evidence points to the claimed place (likelihood ratio 20), but it "
            "does not meet the rules for a verdict (UNVERIFIED). Missing: supporting gate items "
            "(computed or read, strength at least 1.5) from two distinct canonical origins (it has "
            "1), or a supporting gate item carrying C2PA_CAPTURE.",
        ),
        (
            ["open: C1 (event) is UNVERIFIED: SUPPORTED needs score(C1) >= 2.303, likelihood "
             "ratio >= 10 (it is 0.693 (ratio 2)); CONTRADICTED needs score(C1) <= -2.303 "
             "(likelihood ratio <= 1/10); no evidence cites it"],
            {"C1": 0.693},
            UNVERIFIED_SENTENCE,
        ),
    ],
)  # fmt: skip
def test_the_direction_is_read_mechanically_from_the_open_note(
    notes: list[str], scores: dict[str, float], expected: str
) -> None:
    assert unverified_sentence(notes, scores) == expected


def test_the_note_with_the_largest_score_names_the_direction() -> None:
    claim = (
        "open: C1 (time) is UNVERIFIED: SUPPORTED needs x, score(C1) >= 2.303; "
        "CONTRADICTED needs a contradicting gate item for claim C1; no evidence cites it"
    )
    hypothesis = ("open: H:ai_generated reaches the threshold (it is 4.605 (ratio 100)) but "
                  "AI_GENERATED needs a supporting gate item")  # fmt: skip
    text = unverified_sentence([claim, hypothesis], {"C1": -7.155, "H:ai_generated": 4.605})
    assert "points against the claimed time (likelihood ratio 1/1280)" in text
    text = unverified_sentence([claim, hypothesis], {"C1": -3.0, "H:ai_generated": 4.605})
    assert "points to AI generation (likelihood ratio 100)" in text


# --- AC6, G6: report/answer.md ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "expected", "confidence"), VERDICT_CASES, ids=[c[0] for c in VERDICT_CASES]
)
def test_answer_md_holds_board_facts_only_for_every_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, expected: str, confidence: str
) -> None:
    run = board_for(kind, tmp_path, capsys)
    doc, _, out = make_report(run, capsys)
    answer = answer_of(run)
    assert doc.params["answer_sha256"] == hashlib.sha256(answer.encode("utf-8")).hexdigest()
    assert "answer: report/answer.md" in out
    lines = answer.splitlines()
    mark = ("**Verdict: UNVERIFIED** (not decided)." if expected == "UNVERIFIED"
            else f"**{expected}** (confidence: {confidence}).")  # fmt: skip
    assert lines[0] == f"{mark} {doc.result.verdict.sentence}"
    blocks = answer.split("\n\n")
    evidence_block, missing_block = blocks[1].splitlines(), blocks[2].splitlines()
    heading = "Strongest evidence (it decides nothing):" if expected == "UNVERIFIED" else (
        "Deciding evidence:")  # fmt: skip
    assert evidence_block[0] == heading
    assert 1 <= len(evidence_block[1:]) <= ANSWER_EVIDENCE_LINES
    ids = {e.id for e in doc.result.evidence}
    for line in evidence_block[1:]:
        found = re.match(r"^- (E[1-9][0-9]*) \(", line)
        assert found, line
        assert found.group(1) in ids, line
    if expected != "UNVERIFIED":
        deciding = {i for u in doc.result.why.deciding for i in u.evidence_ids}
        assert {re.match(r"^- (E\d+)", ln).group(1) for ln in evidence_block[1:]} <= (  # type: ignore[union-attr]
            deciding | {i for u in doc.result.why.deciding for i in u.corroborated_by}
        )
    assert missing_block[0] == "Missing:"
    assert 1 <= len(missing_block[1:]) <= ANSWER_MISSING_LINES
    notes = [m.note for m in doc.result.missing]
    for line in missing_block[1:]:
        assert line == "- nothing the board lists" or any(
            line[2:].rstrip("…").replace("\\", "")[:60] in n for n in notes
        ), line
    assert blocks[3] == "Earliest copy: none found"
    assert blocks[4] == f"Files: no evidence image, `{REPORT_MD}`, run `{run.path.as_posix()}`"
    assert blocks[5].strip() == skip_notice("declined")
    assert len(blocks) == 6


def test_answer_md_names_the_earliest_copy_and_the_evidence_image(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.test_report import OOC  # the offline case with a timeline

    keep = tmp_path / "runs"
    outcomes = run_case.run_case(OOC, keep)
    assert all(o.problem is None for o in outcomes)
    run = keep / "main" / run_case.RUN_ID
    answer = (run / ANSWER_MD).read_text("utf-8")
    doc = read_envelope(run / REPORT_JSON, ReportResult)
    earliest = next(c for t in doc.result.copies.timelines for c in t.copies if c.earliest)
    assert f"Earliest copy: {earliest.candidate} of `" in answer
    assert f"`, archived {earliest.archived_at}, " in answer
    image = doc.result.evidence_image
    shown = f"`{image.path}`" if image is not None else "no evidence image"
    assert f"Files: {shown}, `report/report.md`, run `{run.as_posix()}`" in answer
    assert "Reverse image search was not run" not in answer


def test_answer_md_follows_another_out_and_answer_is_a_reserved_stem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("AUTHENTIC/high", tmp_path, capsys)
    ok(report.main, ["--run", str(run.path), "--out", "report/second.json",
                     "--search-skipped", "declined"], capsys)  # fmt: skip
    assert (run.path / "report" / "second-answer.md").is_file()
    code, _, _ = cli(report.main, ["--run", str(run.path), "--out", "report/answer.json",
                                   "--search-skipped", "declined"], capsys)  # fmt: skip
    assert code == 4
    code, _, _ = cli(report.main, ["--run", str(run.path), "--out", "report/x-answer.json",
                                   "--search-skipped", "declined"], capsys)  # fmt: skip
    assert code == 4


# --- G9: an agent heading is marked only on an exact clash ---------------------------------------


@pytest.mark.parametrize(
    ("line", "marked"),
    [
        ("## Verdict", False),
        ("## Evidence", False),
        ("# report", False),
        ("## 1. Verdict", True),
        ("## 6. Evidence", True),
        ("# Report", True),
        ("## 6\\. Evidence", True),
        ("# From the board and the cited files", True),
        ("### Withdrawn", True),
    ],
)
def test_an_agent_heading_is_marked_only_when_it_equals_a_board_heading(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], line: str, marked: bool
) -> None:
    run = board_for("UNVERIFIED/missing", tmp_path, capsys, mode="agent")
    draft = tmp_path / "draft.md"
    draft.write_text(f"{line}\n\nMy reading.\n", "utf-8")
    _, md, _ = make_report(run, capsys, "--text", str(draft))
    hashes, _, title = line.partition(" ")
    if marked:
        assert f"{hashes} (the agent's heading) {title}" in md
    else:
        assert f"\n{line}\n" in md
        assert "(the agent's heading)" not in md


# --- AC2, G20: a refused draft names phrase, line and rule -----------------------------------


@pytest.mark.parametrize(
    ("text", "phrase", "rule"),
    [
        ("Short reading.\nThe picture is AUTHENTIC.\n", "line 2: AUTHENTIC",
         "a verdict name other than the board's verdict"),
        ("First.\n\nSecond.\nVerdict: authentic\n", 'line 4: "Verdict: authentic" (AUTHENTIC)',
         "the word verdict followed by another verdict (AUTHENTIC)"),
        ("C1 is SUPPORTED by two pages.\n", "line 1: SUPPORTED",
         "names a claim status the claim does not have"),
        ("One.\nIt is a genuine photo of the flood.\n", 'line 2: "genuine photo" (AUTHENTIC)',
         "a phrase listed for AUTHENTIC in data/report-verdict-terms.json"),
    ],
)  # fmt: skip
def test_a_refused_draft_names_phrase_line_and_rule_on_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, phrase: str, rule: str
) -> None:
    run = board_for("UNVERIFIED/missing", tmp_path, capsys, mode="agent")
    draft = tmp_path / "draft.md"
    draft.write_text(text, "utf-8")
    code, _, err = cli(report.main, ["--run", str(run.path), "--text", str(draft),
                                     "--search-skipped", "declined"], capsys)  # fmt: skip
    assert code == 1
    line = next(ln for ln in err.splitlines() if phrase in ln)
    assert line.strip().startswith(f"--text {phrase}: ")
    assert rule in line
    assert not (run.path / REPORT_MD).exists()
    assert not (run.path / ANSWER_MD).exists()


def test_a_phrase_split_over_two_lines_is_named_across_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("UNVERIFIED/missing", tmp_path, capsys, mode="agent")
    draft = tmp_path / "draft.md"
    draft.write_text("It is a genuine\nphoto of the flood.\n", "utf-8")
    code, _, err = cli(report.main, ["--run", str(run.path), "--text", str(draft),
                                     "--search-skipped", "declined"], capsys)  # fmt: skip
    assert code == 1
    assert '--text across lines: "genuine photo" (AUTHENTIC)' in err


def test_a_refused_note_names_its_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = board_for("UNVERIFIED/missing", tmp_path, capsys, mode="noted")
    note = tmp_path / "note.txt"
    note.write_text("A note.\nThis is fake.\n", "utf-8")
    code, _, err = cli(report.main, ["--run", str(run.path), "--note", str(note),
                                     "--search-skipped", "declined"], capsys)  # fmt: skip
    assert code == 1
    assert '--note line 2: "is fake" (MANIPULATED): a phrase listed for MANIPULATED' in err


# --- AC3 (report side), AC4: withdrawn items and the recorded settings ---------------------------


def test_the_report_lists_a_withdrawn_item_under_withdrawn(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    computed(run, capsys, ["EARLIER_COPY"], strength=10, origin="domain:b-site.org")
    withdraw(run, capsys, "E2", "Cited the wrong copy.")
    assert verdict(run, capsys)["verdict"] == "OUT_OF_CONTEXT"
    doc, md, _ = make_report(run, capsys)
    [row] = [e for e in doc.result.evidence if e.withdrawn is not None]
    assert (row.id, row.withdrawn.why.text) == ("E2", "Cited the wrong copy.")  # type: ignore[union-attr]
    assert [t.counted for t in row.tags] == [False]
    assert "| E2 (withdrawn) |" in md
    assert "### Withdrawn" in md
    assert "- E2, withdrawn 2026-03-04T05:06:07Z (the agent's reason): Cited the wrong copy." in md
    assert "E2" not in answer_of(run).split("\n\n")[1]


@pytest.mark.parametrize("edit", ["un-withdraw", "reason", "withdraw-by-hand"])
def test_a_hand_edited_withdrawal_makes_report_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], edit: str
) -> None:
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    computed(run, capsys, ["EARLIER_COPY"], strength=10, origin="domain:b-site.org")
    if edit != "withdraw-by-hand":
        withdraw(run, capsys, "E2", "Cited the wrong copy.")
    path = run.path / "board.json"
    doc = json.loads(path.read_text("utf-8"))
    item = doc["result"]["evidence"][1]
    if edit == "un-withdraw":
        item["withdrawn"] = None
    elif edit == "reason":
        item["withdrawn"]["why"] = "Another reason."
    else:
        item["withdrawn"] = {"at": "2026-03-04T05:06:07Z", "why": "By hand."}
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", "utf-8")
    expected = {
        "un-withdraw": "the run records board/withdraw-E2.json, but E2 is not withdrawn",
        "reason": "E2: board.json's withdrawal differs from the recorded board/withdraw-E2.json",
        "withdraw-by-hand": "E2 is withdrawn on the board, but the run records no "
        "board/withdraw-E2.json",
    }[edit]
    # ADR-0032 Q11: check and verdict refuse too (WITHDRAWAL_UNRECORDED), as report.py does.
    code, out, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 1
    assert "WITHDRAWAL_UNRECORDED" in out + err
    assert expected in out + err
    code, _, err = cli(report.main, ["--run", str(run.path), "--search-skipped", "declined"],
                       capsys)  # fmt: skip
    assert code == 1  # no verdict.json: the refused verdict wrote none
    with pytest.raises(report.RecordMismatchError, match=re.escape(expected)):
        report.check_board_records(run, load_board(run))  # the check report.py makes


def test_a_run_without_its_init_record_makes_report_exit_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("UNVERIFIED/missing", tmp_path, capsys)
    ledger = run.path / ".irr" / "outputs.jsonl"
    kept = [ln for ln in ledger.read_text("utf-8").splitlines(True) if "board/init.json" not in ln]
    ledger.write_text("".join(kept), "utf-8")
    code, _, err = cli(report.main, ["--run", str(run.path), "--search-skipped", "declined"],
                       capsys)  # fmt: skip
    assert code == 1
    assert "no recorded board/init.json" in err


def test_a_hand_edited_setting_is_named_when_report_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B-226: the strict run's recorded setting changed by hand in board.json."""
    run = board_for("UNVERIFIED/missing", tmp_path, capsys, mode="strict")
    path = run.path / "board.json"
    doc = json.loads(path.read_text("utf-8"))
    doc["result"]["settings"]["report"]["value"] = "agent"
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", "utf-8")
    verdict(run, capsys)
    draft = tmp_path / "draft.md"
    draft.write_text("My own reading.\n", "utf-8")
    code, _, err = cli(report.main, ["--run", str(run.path), "--text", str(draft),
                                     "--search-skipped", "declined"], capsys)  # fmt: skip
    assert code == 1
    assert "board.json's settings differ from those board.py init recorded (report)" in err
