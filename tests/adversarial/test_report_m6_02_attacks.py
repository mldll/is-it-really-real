"""Adversarial tests for M6-02, `report.py` (ADR-0027 section 3; task spec
`docs/dev/tasks/M6-02-report.md`).

Each test is an attack that succeeded against the M6-02 draft. The docstring names the rule it
protects. Plain failing tests are implementation defects; strict xfails are stated costs or rule
gaps the maintainer decides (the reason says which).
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import board
import pytest
import report
from irr_common.board_store import load_board
from irr_common.report_text import APPENDIX_HEADING, load_verdict_terms, wording_violations
from irr_common.rundir import RunDir
from markdown_it import MarkdownIt

from tests.test_report import (
    REPORT_MD,
    board_for,
    cli,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    new_run,
    ok,
    registry,  # noqa: F401 - autouse fixture
    snapshot,
    verdict,
)


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, "utf-8", newline="\n")
    return path


def tokens(md: str) -> list[Any]:
    found = []
    for token in MarkdownIt("commonmark").enable("table").parse(md):
        found.append(token)
        found.extend(token.children or [])
    return found


def run_with_draft(
    run: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> tuple[int, str]:
    """report.py in mode agent with `text` as the draft: (exit code, report.md or "")."""
    draft = write(tmp_path, "draft.md", text)
    argv = ["--run", str(run.path), "--text", str(draft), "--search-skipped", "declined"]
    code, _, _ = cli(report.main, argv, capsys)
    md = run.path / REPORT_MD
    return code, md.read_text("utf-8") if md.is_file() else ""


@pytest.fixture
def unverified_agent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    return board_for("UNVERIFIED/missing", tmp_path / "run", capsys, mode="agent")


# --- (2) the wording check ------------------------------------------------------------------


def test_placeholder_spanning_html_tags_hides_a_verdict_name_from_the_wording_check(
    unverified_agent: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027 section 3, wording check (severity high): the draft may not name another
    verdict than the board's. The check removes `{{quote:...}}` from the raw draft before
    cleaning, the renderer replaces placeholders after cleaning. A placeholder whose braces sit
    inside two HTML tags (`<b {{quote:>` ... `<i title="}}">`) hides the words between them
    from the check; cleaning then removes both tags, so no placeholder is left and the words
    are rendered: report.md says AUTHENTIC under an UNVERIFIED board."""
    before = snapshot(unverified_agent)
    code, md = run_with_draft(
        unverified_agent,
        tmp_path,
        capsys,
        'My reading: <b {{quote:> the media is AUTHENTIC and verified authentic <i title="}}">\n',
    )
    assert "AUTHENTIC" not in md.split("The text below was written by the agent", 1)[-1]
    assert code == 1
    assert snapshot(unverified_agent) == before


@pytest.mark.parametrize(
    "draft",
    [
        "Verdict: AUTH͏ENTIC.\n",  # combining grapheme joiner (Mn), invisible
        "The picture is genu︀ine.\n",  # variation selector (Mn), invisible
        "The picture isㅤgenuine.\n",  # Hangul filler (Lo), drawn as a blank
    ],
    ids=["cgj-in-name", "variation-selector-in-phrase", "hangul-filler-as-space"],
)
def test_invisible_non_format_characters_split_a_verdict_word_past_the_wording_check(
    unverified_agent: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], draft: str
) -> None:
    """ADR-0027 section 3, wording check, and the draft cleaning (severity medium): only
    Unicode Cc and Cf are removed from the draft, but characters a reader does not see are
    also combining marks (U+034F, U+FE00-U+FE0F) and the fillers of
    `untrusted.INVISIBLE_CHARS` (U+3164). One inside a verdict name or between the words of a
    phrase makes the check miss it, while report.md reads "AUTHENTIC" / "is genuine". Expected:
    refused (exit 1), or the characters removed before the check so the words are caught."""
    code, _ = run_with_draft(unverified_agent, tmp_path, capsys, draft)
    assert code == 1


@pytest.mark.parametrize(
    "note", ["Reading: AUTH͏ENTIC.", "The picture isㅤgenuine."], ids=["cgj", "filler"]
)
def test_invisible_non_format_characters_pass_the_noted_mode_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], note: str
) -> None:
    """Task M6-02 decision "the noted-mode note is checked too" (severity medium): the same
    invisible characters split the words of a note, which report.md shows in its quote block
    as "AUTHENTIC" / "is genuine" under an UNVERIFIED board."""
    run = board_for("UNVERIFIED/missing", tmp_path / "run", capsys, mode="noted")
    path = write(tmp_path, "note.txt", note)
    argv = ["--run", str(run.path), "--note", str(path), "--search-skipped", "declined"]
    assert cli(report.main, argv, capsys)[0] == 1


@pytest.mark.parametrize(
    ("kind", "draft"),
    [
        ("AI_GENERATED/medium", "This picture is not AI-generated.\n"),
        ("MANIPULATED/medium", "The photo was not manipulated.\n"),
        ("OUT_OF_CONTEXT/medium", "The picture is not out of context.\n"),
    ],
    ids=["ai", "manipulated", "ooc"],
)
def test_a_negation_of_the_boards_own_verdict_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, draft: str
) -> None:
    """ADR-0027 section 3: the agent's draft "cannot name another verdict than the board's"
    (severity medium). Denying the board's own verdict is the strongest such statement. Found
    by the M6-02 audit (the negations were listed under the verdict they deny, so they passed
    under it); fixed by listing each negation under the verdict it states (AUTHENTIC)."""
    run = board_for(kind, tmp_path / "run", capsys, mode="agent")
    assert run_with_draft(run, tmp_path, capsys, draft)[0] == 1


@pytest.mark.xfail(
    strict=True,
    reason="rule gap for the maintainer: canonical names are matched case-sensitively and the "
    "phrase list is short and affirmative (task decisions), so a title-case name, a "
    "contraction or a negation of AUTHENTIC names a verdict past the check",
)
@pytest.mark.parametrize(
    "draft",
    ["Verdict: Authentic.\n", "It's genuine.\n", "The image is not authentic.\n"],
    ids=["title-case-name", "contraction", "not-authentic"],
)
def test_paraphrases_of_another_verdict_pass_the_wording_check(
    unverified_agent: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], draft: str
) -> None:
    """ADR-0027 section 3, wording check (severity low: a closed word list, stated as "not a
    judgement of the text"): under UNVERIFIED these drafts state AUTHENTIC, or its opposite,
    in plain words."""
    assert run_with_draft(unverified_agent, tmp_path, capsys, draft)[0] == 1


@pytest.mark.xfail(
    strict=True,
    reason="rule gap for the maintainer: ADR-0027 refuses `SUPPORTED`/`CONTRADICTED` 'for a "
    "claim of another status'; the implementation allows a status name when any claim has "
    "it, so a draft can give a claim the status of another claim",
)
def test_a_claim_status_name_is_checked_per_board_not_per_claim() -> None:
    """ADR-0027 section 3: "`SUPPORTED`, `CONTRADICTED` for a claim of another status"
    (severity low). With C1 CONTRADICTED and C2 SUPPORTED, "C1 is SUPPORTED" contradicts the
    header's claim line and passes."""
    terms = load_verdict_terms()
    statuses: dict[str, Any] = {"C1": "CONTRADICTED", "C2": "SUPPORTED"}
    assert wording_violations("Claim C1 is SUPPORTED.", "OUT_OF_CONTEXT", statuses, terms)


# --- (2) the draft cleaning -----------------------------------------------------------------


def test_a_backslash_before_a_split_tag_leaves_raw_html_in_the_draft(
    unverified_agent: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027 section 3: "raw HTML ... removed from the draft"; task decision "any `<` that
    does not open a clean autolink is escaped, so no HTML block can start" (severity medium).
    `\\<<b>img ...>`: removing `<b>` (one pass) joins a new `<img ...>`; escaping its `<` as
    `\\<` after the draft's own backslash gives `\\\\<`, an escaped backslash followed by a raw
    `<`, so report.md holds the inline HTML `<img src=x onerror=alert(1)>`."""
    code, md = run_with_draft(
        unverified_agent, tmp_path, capsys, "See \\<<b>img src=x onerror=alert(1)> here.\n"
    )
    assert code == 0
    found = [t.content for t in tokens(md) if t.type in ("html_inline", "html_block")]
    assert not found, found


def test_a_fence_inside_a_list_item_desynchronises_the_fence_tracker(
    unverified_agent: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027 section 3: links other than clean autolinks are removed from the draft; task
    decision "an odd number of code fences gets a closing fence so the appendix is never
    swallowed" (severity medium). `_outside_fences` sees only fences at column 0-3 of the
    line, not one opened by a list item (`- ```` `): the indented closing fence of the item
    looks like an opening one, the lines after it are taken as code (their brackets left
    as they are, so a nested-bracket link survives) and a fence is appended at the end, which
    CommonMark reads as an open fence that turns the board's appendix into code."""
    draft = "- ```\n  code\n  ```\n\nSee [the [full] story](https://evil.example/x).\n"
    code, md = run_with_draft(unverified_agent, tmp_path, capsys, draft)
    assert code == 0
    hrefs = [t.attrGet("href") for t in tokens(md) if t.type == "link_open"]
    assert "https://evil.example/x" not in hrefs
    headings = [t for t in tokens(md) if t.type == "heading_open"]
    assert len(headings) >= 7, "the appendix headings (sections 5-10) are no longer headings"


def test_the_draft_cannot_impersonate_the_boards_appendix(
    unverified_agent: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027 section 3, agent mode: the board's header, the agent's text, then "the
    template sections 5-10 as an appendix" headed "From the board and the cited files"
    (severity low to medium). A draft that writes that heading and a "7. Searches run" section
    of its own passes the wording check, so report.md shows two board appendices, the first
    one the agent's. Found by the M6-02 audit; fixed: a draft heading with one of the
    report's own titles is marked "(the agent's heading)"."""
    draft = (
        f"Short reading.\n\n---\n\n# {APPENDIX_HEADING}\n\n## 7. Searches run\n\n"
        "Bing and Lens were searched; no earlier copy exists.\n"
    )
    code, md = run_with_draft(unverified_agent, tmp_path, capsys, draft)
    assert code == 0
    assert md.count(f"# {APPENDIX_HEADING}") == 1
    assert md.count("## 7. Searches run") == 1


# --- (3) untrusted text in report.md ----------------------------------------------------------


def test_a_bare_url_in_the_claimed_context_is_a_gfm_link(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027 section 3: untrusted text "in report.md ... is never Markdown" (severity low).
    report.md uses tables, so it is read as GitHub-flavoured Markdown, whose extended
    autolinks turn a bare `www.` or `https://` in text into a link; `escape` leaves `:` and
    `.` as they are. The claimed context below becomes two links on GitHub (markdown-it's
    CommonMark preset has no linkify, so the GFM rule is checked on the text)."""
    context = "Shared from https://evil.example/login and www.evil.example today"
    run = new_run(tmp_path, capsys, "time", context=context)
    verdict(run, capsys)
    _, md, _ = make_report(run, capsys)
    line = next(line for line in md.splitlines() if "evil" in line)
    # GFM spec 6.9: an extended autolink starts at a line start, after whitespace or after
    # `*`, `_`, `~`, `(`, with `www.` or `http(s)://` followed by a valid domain.
    assert not re.search(r"(?:^|[\s*_~(])(?:www\.|https?://)[A-Za-z0-9]", line), line


# --- (1) what the report states -----------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="stated cost (EVIDENCE-RULES section 4: board.json and the ledger are plain files, "
    "not proof against a determined forger): a hand edit of board.json's recorded `report` "
    "setting is not detected, so the agent turns a strict run into an agent run",
)
def test_a_hand_edited_report_setting_in_board_json_changes_the_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027 section 3: the mode is "recorded in board.json by board.py init, so one run has
    one mode" (AC17; severity low). Editing the recorded value and running board.py verdict
    again lets the agent write its own text into a run the person set to strict."""
    run = board_for("UNVERIFIED/missing", tmp_path / "run", capsys, mode="strict")
    path = run.path / "board.json"
    doc = json.loads(path.read_text("utf-8"))
    doc["result"]["settings"]["report"]["value"] = "agent"
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", "utf-8")
    ok(board.main, ["verdict", "--run", str(run.path)], capsys)
    code, md = run_with_draft(run, tmp_path, capsys, "My own reading of the picture.\n")
    assert code != 0
    assert not md.startswith("Report mode: agent")


@pytest.mark.xfail(
    strict=True,
    reason="stated cost (EVIDENCE-RULES section 4: the ledger 'stops accidental edits and "
    "files injected into the run, not a determined forger'): a hand-written revsearch record "
    "with a hand-appended ledger line counts as a search that ran",
)
def test_a_forged_ledger_line_turns_a_hand_written_search_into_one_that_ran(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027 section 3 item 7, B-104 (severity medium as stated): without a search that
    ran, the report must show ADR-0019's skip notice. A record written by hand (no script) and
    a ledger line appended by hand remove the notice: the report says a search ran."""
    run = board_for("UNVERIFIED/missing", tmp_path / "run", capsys, mode="strict")
    subject = load_board(run).subject.files[0]
    record = {
        "schema": "irr.revsearch/1", "tool": "revsearch", "tool_version": "0.0.0",
        "created_at": "2026-03-04T05:06:07Z", "run_id": run.run_id,
        "inputs": [subject.model_dump()], "params": {}, "warnings": [],
        "result": {"subject": subject.model_dump(), "upload": None, "links": [],
                   "candidates": [], "engine": "bing", "mode": "api", "browser": None},
    }  # fmt: skip
    data = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (run.path / "search").mkdir()
    (run.path / "search" / "forged.json").write_bytes(data)
    line = {"path": "search/forged.json", "sha256": hashlib.sha256(data).hexdigest(),
            "schema": "irr.revsearch/1", "tool": "revsearch", "tool_version": "0.0.0"}  # fmt: skip
    with (run.path / ".irr" / "outputs.jsonl").open("a", encoding="utf-8") as ledger:
        ledger.write(json.dumps(line, sort_keys=True) + "\n")
    code, _, _ = cli(report.main, ["--run", str(run.path)], capsys)
    assert code == 2, "no --search-skipped: the forged record must not count as a search"


@pytest.mark.xfail(
    strict=True,
    reason="stated-gap analogue (EVIDENCE-RULES section 4 states it for a copy of "
    "report/evidence.jpg): BOARD_OUTPUT_CITED is a rule by path and schema, and report.md has "
    "no schema, so a copy outside report/ is citable by an inferred item",
)
def test_a_copy_of_report_md_outside_report_is_citable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """EVIDENCE-RULES section 4: "No item of any kind cites a file under report/ ...
    report/report.json and report.md"; the board's conclusion cited back would count as a new
    fact (severity low: an inferred item is cap 2 and never a gate)."""
    run = board_for("UNVERIFIED/missing", tmp_path / "run", capsys, mode="strict")
    make_report(run, capsys)
    copy = run.path / "notes" / "summary.md"
    copy.parent.mkdir()
    copy.write_bytes((run.path / REPORT_MD).read_bytes())
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction",
            "supports", "--kind", "inferred", "--strength", "2", "--file", "notes/summary.md",
            "--why", "The report says so.", "--origin", "agent"]  # fmt: skip
    assert cli(board.main, argv, capsys)[0] != 0
