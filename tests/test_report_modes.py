"""Tests for `report.py`'s three modes, the wording check and the cleaning of the agent's draft
(task M6-02, acceptance criteria 14-16), on boards built as in `tests/test_report.py`."""

from pathlib import Path

import pytest
import report
from irr_common.board_rules import ClaimStatus, Verdict
from irr_common.report_model import ReportResult
from irr_common.report_text import (
    AGENT_LINE,
    APPENDIX_HEADING,
    NO_NOTE,
    NOTE_LABEL,
    load_verdict_terms,
    wording_violations,
)
from irr_common.rundir import RunDir
from markdown_it import MarkdownIt

from tests.test_report import (
    QUOTE,
    REPORT_JSON,
    REPORT_MD,
    board_for,
    cli,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    read_item,
    registry,  # noqa: F401 - autouse fixture
    snapshot,
    verdict,
)

TEMPLATE_HEADINGS = [
    "## 1. Verdict", "## 2. Claimed context", "## 3. Why", "## 4. What is missing",
    "## 5. Earliest copies", "## 6. Evidence", "## 7. Searches run", "## 8. Evidence image",
    "## 9. Credits and limits", "## 10. Run",
]  # fmt: skip
NEUTRAL = "The board's verdict stands. The evidence was weighed by the rules.\n"


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, "utf-8", newline="\n")
    return path


def headings(md: str) -> list[str]:
    return [line for line in md.splitlines() if line.startswith(("# ", "## "))]


def comparable(result: ReportResult) -> dict[str, object]:
    return result.model_dump(mode="json", exclude={"mode", "agent_text", "run"})


@pytest.fixture
def runs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, RunDir]:
    """The same OUT_OF_CONTEXT board in each report mode."""
    made = {}
    for mode in ("agent", "noted", "strict"):
        made[mode] = board_for("OUT_OF_CONTEXT/medium", tmp_path / mode, capsys, mode=mode)
    return made


# --- AC14: the three modes -------------------------------------------------------------------


def test_ac14_agent_mode_is_header_agent_line_draft_then_appendix(
    runs: dict[str, RunDir], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = write(tmp_path, "draft.md", "## My reading\n\n" + NEUTRAL)
    doc, md, _ = make_report(runs["agent"], capsys, "--text", str(draft))
    lines = md.splitlines()
    assert lines[0].startswith("Report mode: agent")
    assert lines[2] == "# Report"
    assert lines[4] == "**Verdict: OUT_OF_CONTEXT** (confidence: medium). Integrity: UNKNOWN."
    assert "- Claim C1 (time): CONTRADICTED" in lines
    agent_at = lines.index(AGENT_LINE)
    draft_at = lines.index("## My reading")
    appendix_at = lines.index(f"# {APPENDIX_HEADING}")
    assert agent_at < draft_at < appendix_at
    assert headings(md)[-6:] == TEMPLATE_HEADINGS[4:]
    assert "## 1. Verdict" not in md
    assert doc.result.mode == "agent"
    assert doc.result.agent_text is not None
    assert doc.result.agent_text.agent is True
    assert "My reading" in doc.result.agent_text.text


def test_ac14_noted_mode_shows_the_note_after_section_4(
    runs: dict[str, RunDir], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    note = write(tmp_path, "note.txt", "The bridge in the picture has a\nrailing that was removed.")
    doc, md, _ = make_report(runs["noted"], capsys, "--note", str(note))
    assert md.startswith("Report mode: noted")
    found = headings(md)
    assert found.index("## 4. What is missing") + 1 == found.index("## Agent's note")
    assert found.index("## Agent's note") + 1 == found.index("## 5. Earliest copies")
    assert f"{NOTE_LABEL}." in md
    assert "> The bridge in the picture has a railing that was removed." in md
    assert doc.result.agent_text is not None
    assert doc.result.agent_text.text == "The bridge in the picture has a railing that was removed."
    doc, md, _ = make_report(runs["noted"], capsys)
    assert f"({NO_NOTE})" in md
    assert doc.result.agent_text is None


def test_ac14_strict_mode_is_the_template_report_only(
    runs: dict[str, RunDir], capsys: pytest.CaptureFixture[str]
) -> None:
    doc, md, _ = make_report(runs["strict"], capsys)
    assert md.startswith("Report mode: strict")
    assert headings(md) == ["# Report", *TEMPLATE_HEADINGS]
    assert AGENT_LINE not in md
    assert doc.result.agent_text is None


def test_ac14_report_json_is_the_same_template_report_in_every_mode(
    runs: dict[str, RunDir], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = write(tmp_path, "draft.md", NEUTRAL)
    note = write(tmp_path, "note.txt", "A note.")
    agent, _, _ = make_report(runs["agent"], capsys, "--text", str(draft))
    noted, _, _ = make_report(runs["noted"], capsys, "--note", str(note))
    strict, _, _ = make_report(runs["strict"], capsys)
    assert comparable(agent.result) == comparable(noted.result) == comparable(strict.result)
    assert [d.result.mode for d in (agent, noted, strict)] == ["agent", "noted", "strict"]


@pytest.mark.parametrize(
    ("mode", "flags"),
    [("agent", []), ("agent", ["--note", "{note}"]), ("noted", ["--text", "{draft}"]),
     ("strict", ["--text", "{draft}"]), ("strict", ["--note", "{note}"]),
     ("agent", ["--text", "{draft}", "--note", "{note}"])],
)  # fmt: skip
def test_ac14_each_wrong_combination_of_mode_and_input_is_exit_2(
    runs: dict[str, RunDir],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    flags: list[str],
) -> None:
    paths = {"{draft}": str(write(tmp_path, "draft.md", NEUTRAL)),
             "{note}": str(write(tmp_path, "note.txt", "A note."))}  # fmt: skip
    run = runs[mode]
    before = snapshot(run)
    argv = ["--run", str(run.path), "--search-skipped", "declined",
            *(paths.get(f, f) for f in flags)]  # fmt: skip
    code, _, err = cli(report.main, argv, capsys)
    assert code == 2, err
    assert snapshot(run) == before


def test_ac14_a_note_over_800_characters_is_exit_2(
    runs: dict[str, RunDir], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    note = write(tmp_path, "note.txt", "a" * 801)
    code, _, err = cli(report.main, ["--run", str(runs["noted"].path), "--search-skipped",
                                     "declined", "--note", str(note)], capsys)  # fmt: skip
    assert code == 2
    assert "800" in err


# --- AC15: the wording check -------------------------------------------------------------------


@pytest.fixture
def unverified(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    return board_for("UNVERIFIED/missing", tmp_path, capsys, mode="agent")


@pytest.mark.parametrize(
    ("draft", "named"),
    [("This picture is AUTHENTIC.", "AUTHENTIC"),
     ("It was verified authentic by the archive.", '"verified authentic" (AUTHENTIC)'),
     ("The picture is AI-generated.", '"is ai-generated" (AI_GENERATED)'),
     ("I think this is not AI-generated.", '"not ai-generated" (AUTHENTIC)'),
     ("The picture is *genuine*, I think.", '"is genuine" (AUTHENTIC)'),
     ("The claim C1 is SUPPORTED.", "SUPPORTED")],
)  # fmt: skip
def test_ac15_under_unverified_another_verdicts_words_are_exit_1_and_named(
    unverified: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], draft: str, named: str
) -> None:
    path = write(tmp_path, "draft.md", draft)
    before = snapshot(unverified)
    code, _, err = cli(report.main, ["--run", str(unverified.path), "--search-skipped",
                                     "declined", "--text", str(path)], capsys)  # fmt: skip
    assert code == 1, err
    assert named in err
    assert snapshot(unverified) == before


def test_ac15_under_unverified_the_boards_verdict_and_neutral_words_pass(
    unverified: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path, "draft.md", "The verdict is UNVERIFIED: the evidence does not decide.")
    doc, _, _ = make_report(unverified, capsys, "--text", str(path))
    assert doc.result.verdict.verdict == "UNVERIFIED"


def test_ac15_under_out_of_context_an_old_photo_passes_and_genuine_is_refused(
    runs: dict[str, RunDir], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = runs["agent"]
    passes = write(tmp_path, "ok.md", "The claim is CONTRADICTED: this is an old photo.")
    make_report(run, capsys, "--text", str(passes))
    refused = write(tmp_path, "no.md", "This is genuine.")
    code, _, err = cli(report.main, ["--run", str(run.path), "--search-skipped", "declined",
                                     "--text", str(refused)], capsys)  # fmt: skip
    assert code == 1
    assert '"is genuine" (AUTHENTIC)' in err


def test_ac15_the_note_of_noted_mode_is_checked_too(
    runs: dict[str, RunDir], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    note = write(tmp_path, "note.txt", "In my view it is AUTHENTIC.")
    code, _, err = cli(report.main, ["--run", str(runs["noted"].path), "--search-skipped",
                                     "declined", "--note", str(note)], capsys)  # fmt: skip
    assert code == 1
    assert "AUTHENTIC" in err


def test_ac15_unit_whole_phrases_and_tokens_only() -> None:
    terms = load_verdict_terms()
    statuses: dict[str, ClaimStatus] = {"C1": "CONTRADICTED"}

    def check(text: str) -> list[str]:
        return wording_violations(text, "OUT_OF_CONTEXT", statuses, terms)

    assert check("AUTHENTIC_CAPTURE is the integrity status") == []
    assert check("H:authentic has no gate") == []
    assert check("this is genuinely old") == []  # "is genuine" inside a longer word
    assert check("It IS GENUINE.") == ['"is genuine" (AUTHENTIC)']
    assert check("it is genu\u200bine") == ['"is genuine" (AUTHENTIC)']  # stripped first
    assert check("C1 is UNVERIFIED") == ['"is unverified" (UNVERIFIED)', "UNVERIFIED"]
    assert wording_violations("C2 is UNVERIFIED", "OUT_OF_CONTEXT",
                              {"C1": "CONTRADICTED", "C2": "UNVERIFIED"}, terms) == []  # fmt: skip


def test_ac15_the_terms_file_lists_every_verdict_with_normalised_phrases() -> None:
    terms = load_verdict_terms()
    assert sorted(terms.phrases) == sorted(
        ["AI_GENERATED", "AUTHENTIC", "MANIPULATED", "OUT_OF_CONTEXT", "UNVERIFIED"]
    )
    assert "verified authentic" in terms.phrases["AUTHENTIC"]
    assert "is an old photo" in terms.phrases["OUT_OF_CONTEXT"]
    assert len(terms.sha256) == 64


# --- AC16: cleaning the draft -------------------------------------------------------------------


@pytest.fixture
def quoted(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """An OUT_OF_CONTEXT board (agent mode) with a read item E2 holding QUOTE."""
    run = board_for("OUT_OF_CONTEXT/medium", tmp_path, capsys, mode="agent")
    read_item(run, capsys, target="H:authentic", strength=2)
    verdict(run, capsys)
    return run


def tokens(md: str) -> list[tuple[str, str]]:
    found = []
    for token in MarkdownIt("commonmark").enable("table").parse(md):
        for t in [token, *(token.children or [])]:
            found.append((t.type, str(t.attrGet("href") or t.attrGet("src") or "")))
    return found


def test_ac16_html_images_links_and_format_characters_are_removed(
    quoted: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = (
        "Look <img src=x onerror=alert(1)> here ![pic](https://x.example/p.png) and "
        "[click](javascript:alert(1)) or [site](https://evil.example/).\n"
        "\u202eReversed\u202c text; <https://example.org/a> stays.\n\n"
        "[ref]: https://evil.example/ref\n<div>\nblock\n</div>\n&#x202E;&amp;\n"
    )
    draft = write(tmp_path, "draft.md", text)
    doc, md, _ = make_report(quoted, capsys, "--text", str(draft))
    body = md.split(AGENT_LINE, 1)[1].split(f"# {APPENDIX_HEADING}", 1)[0]
    assert "<img" not in body
    assert "<div>" not in body
    assert "javascript:" not in body
    assert "evil.example" not in body
    assert "\u202e" not in md
    assert "\u202c" not in md
    assert "Look  here pic and click or site." in body
    assert "<https://example.org/a>" in body
    assert "\\&#x202E;" in body
    found = tokens(body)
    assert not [t for t in found if t[0] in ("html_inline", "html_block", "image")]
    assert [href for kind, href in found if kind == "link_open"] == ["https://example.org/a"]
    assert doc.result.agent_text is not None
    assert "\u202e" not in doc.result.agent_text.text


def test_ac16_a_draft_over_8000_characters_is_exit_2(
    quoted: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = write(tmp_path, "draft.md", "word " * 1800)  # 9000 characters
    before = snapshot(quoted)
    code, _, err = cli(report.main, ["--run", str(quoted.path), "--search-skipped", "declined",
                                     "--text", str(draft)], capsys)  # fmt: skip
    assert code == 2
    assert "8000" in err
    assert snapshot(quoted) == before


def test_ac16_a_quote_placeholder_renders_the_items_quote_escaped_and_marked(
    quoted: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = write(tmp_path, "draft.md", "The page says {{quote:E2}}.")
    doc, md, _ = make_report(quoted, capsys, "--text", str(draft))
    assert f"The page says “{QUOTE}” (E2, untrusted page text)." in md
    assert doc.result.agent_text is not None
    assert QUOTE in doc.result.agent_text.text
    assert "{{quote" not in md


@pytest.mark.parametrize("placeholder", ["{{quote:E99}}", "{{quote:E1}}", "{{quote:x}}"])
def test_ac16_a_placeholder_of_an_unknown_or_quote_less_item_is_exit_2(
    quoted: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], placeholder: str
) -> None:
    draft = write(tmp_path, "draft.md", f"See {placeholder}.")
    before = snapshot(quoted)
    code, _, err = cli(report.main, ["--run", str(quoted.path), "--search-skipped", "declined",
                                     "--text", str(draft)], capsys)  # fmt: skip
    assert code == 2, err
    assert "names no item with a quote" in err
    assert snapshot(quoted) == before


def test_ac16_an_unclosed_code_fence_is_closed_before_the_appendix(
    quoted: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = write(tmp_path, "draft.md", "Text.\n\n```\nunclosed code")
    _, md, _ = make_report(quoted, capsys, "--text", str(draft))
    headings_seen = [
        t for t in MarkdownIt("commonmark").parse(md) if t.type == "heading_open" and t.tag == "h1"
    ]
    assert len(headings_seen) == 2  # "Report" and the appendix, not swallowed by the fence
    assert (quoted.path / REPORT_JSON).is_file()
    assert (quoted.path / REPORT_MD).is_file()


# --- review findings (M6-02): link forms, fences, underscore emphasis -----------------------


@pytest.mark.parametrize(
    "draft",
    ["[a [b] c](https://evil.example/x)", "[a\\]b](https://evil.example/x)",
     "[multi\nline](https://evil.example/x)", "[x](https://evil.example/((y)))",
     '[x](https://evil.example/\n"t")', "[x][fo\\]o]\n\n[fo\\]o]: https://evil.example/ref",
     "![p [q]](https://evil.example/t.png)", "[x][r]\n\n  [r]:\n  https://evil.example/r"],
)  # fmt: skip
def test_no_link_or_image_form_survives_the_draft_cleaning(
    quoted: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], draft: str
) -> None:
    path = write(tmp_path, "draft.md", f"Before.\n\n{draft}\n\nAfter.")
    _, md, _ = make_report(quoted, capsys, "--text", str(path))
    body = md.split(AGENT_LINE, 1)[1].split(f"# {APPENDIX_HEADING}", 1)[0]
    found = tokens(body)
    assert not [t for t in found if t[0] == "image"], found
    assert [href for kind, href in found if kind == "link_open"] == []


@pytest.mark.parametrize(
    "fence", ["````\nx\n```", "```\nx\n~~~", "~~~~\nx\n~~~", "```\nx\n``` trailing"]
)
def test_a_fence_the_draft_leaves_open_is_closed_whatever_its_form(
    quoted: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], fence: str
) -> None:
    path = write(tmp_path, "draft.md", f"Text.\n\n{fence}")
    _, md, _ = make_report(quoted, capsys, "--text", str(path))
    h1 = [
        t for t in MarkdownIt("commonmark").parse(md) if t.type == "heading_open" and t.tag == "h1"
    ]
    assert len(h1) == 2
    assert "## 6. Evidence" in [line for line in md.splitlines() if line.startswith("## ")]
    parsed_h2 = [t for t in MarkdownIt("commonmark").parse(md) if t.type == "heading_open"]
    assert len(parsed_h2) == 2 + 6  # "Report", the appendix heading and sections 5-10


@pytest.mark.parametrize(
    ("draft", "named"),
    [("Verdict: __AUTHENTIC__", "AUTHENTIC"), ("The board says _MANIPULATED_", "MANIPULATED"),
     ("Verdict: _AI_GENERATED_", "AI_GENERATED"), ("C1: __SUPPORTED__", "SUPPORTED"),
     ("Verdict: \uff21\uff35\uff34\uff28\uff25\uff2e\uff34\uff29\uff23", "AUTHENTIC")],
)  # fmt: skip
def test_underscore_emphasis_and_fullwidth_letters_do_not_hide_a_verdict_name(
    unverified: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], draft: str, named: str
) -> None:
    path = write(tmp_path, "draft.md", draft)
    code, _, err = cli(report.main, ["--run", str(unverified.path), "--search-skipped",
                                     "declined", "--text", str(path)], capsys)  # fmt: skip
    assert code == 1, err
    assert named in err


# --- M6-02 review decisions (maintainer, 2026-11-23): C1, C2, C7 ----------------------------


@pytest.mark.parametrize(
    ("verdict_", "statuses", "draft", "refused"),
    [
        # C1: labels in any case, contractions, the negations of AUTHENTIC
        ("UNVERIFIED", {"C1": "UNVERIFIED"}, "Verdict: Authentic.", True),
        ("UNVERIFIED", {"C1": "UNVERIFIED"}, "It's genuine.", True),
        ("UNVERIFIED", {"C1": "UNVERIFIED"}, "The image is not authentic.", True),
        ("UNVERIFIED", {"C1": "UNVERIFIED"}, "We could not establish an authentic capture.", False),
        ("UNVERIFIED", {"C1": "UNVERIFIED"}, "H:authentic has no gate.", False),
        ("AI_GENERATED", {"C1": "UNVERIFIED"}, "Verdict: AI-generated. It's fake.", False),
        # C2: a status word tied to a claim ID is that claim's status
        ("OUT_OF_CONTEXT", {"C1": "CONTRADICTED", "C2": "SUPPORTED"}, "Claim C1 is SUPPORTED.",
         True),
        ("OUT_OF_CONTEXT", {"C1": "CONTRADICTED", "C2": "SUPPORTED"},
         "Claim C2 is SUPPORTED; C1 is CONTRADICTED.", False),
        ("OUT_OF_CONTEXT", {"C1": "CONTRADICTED", "C2": "UNVERIFIED"},
         "The picture is UNVERIFIED.", True),
        ("OUT_OF_CONTEXT", {"C1": "CONTRADICTED", "C2": "UNVERIFIED"},
         "C2 could not be verified.", False),
        ("UNVERIFIED", {"C1": "UNVERIFIED"}, "C1 is SUPPORTED.", True),
        # C7: a match inside a longer phrase of the board's own verdict
        ("AUTHENTIC", {"C1": "SUPPORTED"}, "The picture is not out of context.", False),
        ("OUT_OF_CONTEXT", {"C1": "CONTRADICTED"}, "The picture is not out of context.", True),
        ("UNVERIFIED", {"C1": "UNVERIFIED"}, "The picture is not out of context.", True),
    ],
)  # fmt: skip
def test_review_decisions_on_the_wording_check(
    verdict_: Verdict, statuses: dict[str, ClaimStatus], draft: str, refused: bool
) -> None:
    found = wording_violations(draft, verdict_, statuses, load_verdict_terms())
    assert bool(found) == refused, found
