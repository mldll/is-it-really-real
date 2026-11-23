"""Tests for untrusted text in `report.py`'s outputs (task M6-02, acceptance criteria 5-7):
Markdown, control and format characters and over-long text from the claimed context, claim
texts, place names, quotes, `why` and fact-check notes are escaped, stripped and cut in
`report.md` and marked in `report.json`. `report.md` is parsed with markdown-it (CommonMark
with tables) to check that no link, image, HTML or heading comes from them."""

import json
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_gates import GateContext, GateTag, register_gate_note
from irr_common.report_build import CONTEXT_CHARS, clean
from irr_common.report_render import autolink, escape
from irr_common.rundir import RunDir
from markdown_it import MarkdownIt

from tests.conftest import record_fetched_text
from tests.test_report import (
    REPORT_JSON,
    TEST_SCHEMA,
    add,
    computed,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    new_run,
    registry,  # noqa: F401 - autouse fixture
    verdict,
)

CONTROLS = (
    "".join(chr(c) for c in range(0x00, 0x20) if chr(c) not in "\n\t\r")
    + "".join(chr(c) for c in range(0x200B, 0x2010))
    + "".join(chr(c) for c in range(0x202A, 0x202F))
    + "".join(chr(c) for c in range(0x2066, 0x206A))
)
HOSTILE = "**x** [a](javascript:x) <img src=x onerror=alert(1)> | col ![i](https://e.example/i.png)"
OUR_HEADINGS = {
    "Report", "1. Verdict", "2. Claimed context", "3. Why", "4. What is missing",
    "5. Earliest copies", "6. Evidence", "7. Searches run", "8. Evidence image",
    "9. Credits and limits", "10. Run",
}  # fmt: skip


def parsed(md: str) -> list[Any]:
    found = []
    for token in MarkdownIt("commonmark").enable("table").parse(md):
        found.append(token)
        found.extend(token.children or [])
    return found


def assert_inert(md: str) -> None:
    """No HTML, no image, no link but the report's own relative file links and the fixed
    credits; no heading but the report's own."""
    tokens = parsed(md)
    assert not [t for t in tokens if t.type in ("html_inline", "html_block", "image")]
    hrefs = [str(t.attrGet("href")) for t in tokens if t.type == "link_open"]
    assert all(h.startswith("../") for h in hrefs), hrefs
    titles = [
        tokens[i + 1].content
        for i, t in enumerate(tokens)
        if t.type == "heading_open" and i + 1 < len(tokens)
    ]
    assert set(titles) <= OUR_HEADINGS, titles
    assert not any(unicodedata.category(ch) == "Cf" for ch in md)
    assert not any(unicodedata.category(ch) == "Cc" and ch != "\n" for ch in md)


@pytest.fixture
def hostile(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A board whose context, claim texts, place name, quote and why carry Markdown, control
    and format characters, and an over-long context."""
    context = f"# Heading\n{HOSTILE}{CONTROLS} " + "long " * 360
    place = json.dumps({"name": f"Lau{CONTROLS}sanne {HOSTILE}"[:200]})
    run = new_run(
        tmp_path,
        capsys,
        ("time", f"- Taken {HOSTILE} on 1 March{CONTROLS}", ""),
        ("place", f"1. Taken in {HOSTILE}", place),
        context=context,
    )
    page_quote = "Read **this** [now](javascript:alert(1)) <b>please</b> | it matters"
    record_fetched_text(run, "https://example.com/hostile", f"Page. {page_quote}\n",
                        rel="pages/hostile.txt")  # fmt: skip
    add(run, capsys, target="C1", direction="supports", kind="read", strength=2,
        file="pages/hostile.txt", quote=page_quote, origin="domain:example.com",
        why=f"# Because {HOSTILE}")  # fmt: skip
    verdict(run, capsys)
    return run


def test_ac5_untrusted_markdown_controls_and_length_are_escaped_stripped_and_cut(
    hostile: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    doc, md, _ = make_report(hostile, capsys)
    assert_inert(md)
    assert "javascript:" not in [str(t.attrGet("href")) for t in parsed(md)]
    assert "\\*\\*x\\*\\* \\[a\\](javascript:x) \\<img src=x onerror=alert(1)\\> \\| col" in md
    r = doc.result
    # Marked in report.json, cleaned and bounded.
    assert r.context.claimed.untrusted is True
    assert CONTEXT_CHARS - 2 <= len(r.context.claimed.text) <= CONTEXT_CHARS
    assert r.context.claimed.text.endswith("…")
    assert r.context.claims[0].text.agent is True
    assert r.evidence[0].why.agent is True
    assert r.evidence[0].quote is not None
    assert r.evidence[0].quote.untrusted is True
    raw = (hostile.path / REPORT_JSON).read_text("utf-8")
    data = json.loads(raw)

    def strings(value: Any) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, dict):
            return [s for v in value.values() for s in strings(v)]
        if isinstance(value, list):
            return [s for v in value for s in strings(v)]
        return []

    for text in strings(data["result"]):
        assert not any(unicodedata.category(ch) in ("Cc", "Cf") for ch in text), text[:60]


def test_ac6_claim_texts_and_place_names_appear_without_control_or_format_characters(
    hostile: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    doc, md, _ = make_report(hostile, capsys)
    claims = doc.result.context.claims
    assert claims[0].text.text.startswith("- Taken **x**")
    assert claims[0].text.text.endswith("on 1 March")
    place = claims[1].value
    assert place is not None
    assert place.name is not None
    assert place.name.untrusted is True
    # Controls that are whitespace (U+000B, U+000C, U+001C-U+001F) collapse to one space.
    assert place.name.text.startswith("Lau sanne **x**")
    assert "| C1 | time | \\- Taken" not in md  # a cell is not a line start
    assert "| C1 | time | - Taken \\*\\*x\\*\\*" in md
    assert "name (untrusted): Lau sanne \\*\\*x\\*\\*" in md


def test_ac7_a_factcheck_match_note_is_marked_untrusted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def note(ctx: GateContext) -> str:
        return f"publisher Example Check rated the claim: {ctx.target_object['rated']}"

    register_gate_note(TEST_SCHEMA, GateTag.FACTCHECK_MATCH, note)
    run = new_run(tmp_path, capsys, "event")
    computed(run, capsys, ["FACTCHECK_MATCH"],
             extra={"rated": f"**False** [x](javascript:x){CONTROLS}"})  # fmt: skip
    verdict(run, capsys)
    doc, md, _ = make_report(run, capsys)
    assert doc.result.verdict.verdict == "OUT_OF_CONTEXT"
    [found] = [n for n in doc.result.why.notes if n.kind == "factcheck_match"]
    assert found.untrusted is True
    assert found.text.startswith("FACTCHECK_MATCH (E1): publisher Example Check")
    assert not any(n.untrusted for n in doc.result.why.notes if n.kind != "factcheck_match")
    assert "> FACTCHECK\\_MATCH (E1): publisher Example Check rated the claim: \\*\\*False" in md
    assert_inert(md)
    raw = json.loads((run.path / REPORT_JSON).read_text("utf-8"))
    assert [n["untrusted"] for n in raw["result"]["why"]["notes"]
            if n["kind"] == "factcheck_match"] == [True]  # fmt: skip


def test_escape_and_autolink_units() -> None:
    assert escape("# head", line_start=True) == "\\# head"
    assert escape("- item", line_start=True) == "\\- item"
    assert escape("12. item", line_start=True) == "12\\. item"
    assert escape("3) item", line_start=True) == "3\\) item"
    assert escape("v1.2") == "v1.2"
    assert escape("a | b & c") == "a \\| b \\& c"
    assert autolink("https://example.org/a?b=1") == "<https://example.org/a?b=1>"
    assert autolink("javascript:alert(1)") == "javascript:alert(1)"
    assert autolink("https://example.org/a b") == "https\\://example.org/a b"  # no GFM link
    assert autolink("https://example.org/<x>") == "https\\://example.org/\\<x\\>"
    assert escape("see www.example.org") == "see www\\.example.org"
    assert autolink("https://example.org/very-long…") == "https\\://example.org/very-long…"
    assert clean("a\u200bb\u202ec\n\td", 100) == "abc d"
    assert clean("x" * 20, 10) == "x" * 9 + "…"


def test_untrusted_copy_urls_credits_and_statements_stay_inert(
    hostile: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 rendered from hostile copy rows (a URL with `|`, credits and AI statements
    with Markdown): no link but the clean autolink, no cell split, nothing else active."""
    from irr_common.envelope import UntrustedText
    from irr_common.report_model import CopiesSection, CopyRow, TimelineCopies
    from irr_common.report_render import render

    doc, _, _ = make_report(hostile, capsys)
    row = CopyRow(
        candidate="M1", archived_at=None, url=UntrustedText(text="https://a.example/x|y|z"),
        domain="a.example", match_class="identical", earliest=True,
        credits=[UntrustedText(text=f"# {HOSTILE}")],
        ai_statements=[UntrustedText(text=f"1. {HOSTILE}")],
    )  # fmt: skip
    clean_row = row.model_copy(update={"url": UntrustedText(text="https://b.example/ok")})
    copies = CopiesSection(
        timelines=[TimelineCopies(file="timeline/x.json", copies=[row, clean_row])],
        verdict_copies=[],
    )
    md = render(doc.result.model_copy(update={"copies": copies}), "report")
    tokens = parsed(md)
    assert not [t for t in tokens if t.type in ("html_inline", "html_block", "image")]
    hrefs = [str(t.attrGet("href")) for t in tokens if t.type == "link_open"]
    assert [h for h in hrefs if not h.startswith("../")] == ["https://b.example/ok"]
    assert "https\\://a.example/x\\|y\\|z" in md
    titles = [tokens[i + 1].content for i, t in enumerate(tokens) if t.type == "heading_open"]
    assert set(titles) <= OUR_HEADINGS
