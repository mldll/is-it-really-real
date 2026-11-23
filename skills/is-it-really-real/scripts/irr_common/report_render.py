"""`report.md` rendered from the `irr.report/1` result only (task M6-02; ADR-0027 section 3).

Every string the result holds that is not a fixed template is escaped before it reaches the
Markdown (`escape`): the characters `\\`, `` ` ``, `*`, `_`, `[`, `]`, `<`, `>`, `#`, `|`, `&`,
and a leading `-`, `+`, `!`, `=`, `~` or digit-dot (digit-paren), so untrusted text, the agent's
words and file names never become a link, an image, raw HTML, a heading, a list or a table
column. Untrusted text is shown in quote blocks or table cells; a URL is an autolink only when
it is a clean `http(s)` URL (`autolink`). No raw HTML is written.

`clean_draft` prepares the agent's own text for mode `agent`: characters nobody sees removed
(`report_text.seen_text`; line breaks kept), raw HTML, images, links and link definitions
removed (clean `http(s)` autolinks kept), every `[`, `]`, `<`, `&` and code-fence run left
escaped, a heading with one of the report's own titles marked as the agent's, and
`{{quote:E<n>}}` replaced by item E<n>'s stored quote, escaped and marked as page text. What
is left is the agent's Markdown; it is shown under the board's header, never as the board's.
"""

import posixpath
import re
import unicodedata
from collections.abc import Callable, Mapping

from irr_common.evidence_model import HINT as EVIDENCE_HINT
from irr_common.report_model import EvidenceRow, ReportResult
from irr_common.report_text import (
    AGENT_LINE,
    APPENDIX_HEADING,
    EVIDENCE_IMAGE_NOT_MADE,
    NO_NOTE,
    NOTE_HEADING,
    NOTE_LABEL,
    mode_line,
    seen_text,
)

__all__ = [
    "QUOTE_PLACEHOLDER",
    "autolink",
    "clean_draft",
    "escape",
    "render",
    "strip_controls",
]

_SPECIAL = frozenset("\\`*_[]<>#|&")
_LEADING = frozenset("-+!=~")
_LEADING_NUMBER = re.compile(r"^([0-9]+)([.)])")
# `|` too: a table splits its cells before an autolink is read.
_CLEAN_URL = re.compile(r"^https?://[^\s<>\"'`|\\\x00-\x1f\x7f]+$")
_BARE_LINK = re.compile(r"(?i)://|\bwww\.")
QUOTE_PLACEHOLDER = re.compile(r"\{\{\s*quote:([^{}]*)\}\}")


def escape(text: str, *, line_start: bool = False) -> str:
    """`text` (one line) as literal Markdown: the special characters backslash-escaped and,
    where it starts a line (`line_start`: a quote block, a list item), a leading list, heading
    or setext marker escaped. Newlines become spaces (marked strings were collapsed to one line
    before they were stored)."""
    out = "".join(f"\\{ch}" if ch in _SPECIAL else ch for ch in text.replace("\n", " "))
    # GitHub reads a bare `https://` or `www.` in text as a link (GFM extended autolinks).
    out = _BARE_LINK.sub(lambda m: "\\://" if m.group(0) == "://" else m.group(0)[:3] + "\\.", out)
    if not line_start:
        return out
    number = _LEADING_NUMBER.match(out)
    if number:
        return f"{number.group(1)}\\{number.group(2)}{out[number.end() :]}"
    if out[:1] in _LEADING:
        return f"\\{out}"
    return out


def autolink(url: str) -> str:
    """A clean `http(s)` URL (no whitespace, quotes, backslash, angle brackets or controls) as
    an autolink; anything else as escaped text."""
    if _CLEAN_URL.fullmatch(url) and not url.endswith("…"):  # a cut URL leads elsewhere
        return f"<{url}>"
    return escape(url)


def _file_link(path: str, base: str) -> str:
    """A relative link from the report's folder to a run file, or escaped text for a path the
    link syntax cannot hold."""
    if any(ch in path for ch in "<>\\") or any(unicodedata.category(c)[0] == "C" for c in path):
        return escape(path)
    return f"[{escape(path)}](<{posixpath.relpath(path, base)}>)"


def _quote(text: str) -> str:
    return f"> {escape(text, line_start=True)}"


def _cell(text: str) -> str:
    return escape(text) if text else " "


# --- the agent's draft -----------------------------------------------------------------------

_LINK_DEFINITION = re.compile(r"^ {0,3}\[[^\]\n]*\]:[^\n]*$", re.MULTILINE)
_TARGET = r"\((?:[^()\n]|\([^()\n]*\))*\)"  # a link target, one level of parentheses inside
_IMAGE = re.compile(rf"!\[([^\]\n]*)\](?:{_TARGET}|\[[^\]\n]*\])")
_LINK = re.compile(rf"\[([^\[\]\n]*)\]{_TARGET}")
_HTML = re.compile(r"<(?:!--.*?--|[/!?]?[A-Za-z][^<>]*|[/!?][^<>]*)>", re.DOTALL)
_ENTITY = re.compile(r"&(?=#[0-9]{1,8};|#[xX][0-9A-Fa-f]{1,8};|[A-Za-z][A-Za-z0-9]{1,31};)")
_AUTOLINK_AT = re.compile(r"<https?://[^\s<>\"'`|\\]+>")


def strip_controls(text: str) -> str:
    """`text` without control and format characters (Unicode Cc, Cf) and the other characters
    a reader does not see (`untrusted.INVISIBLE_CHARS`, private-use and unassigned code points,
    the combining grapheme joiner U+034F); line breaks kept as `\\n`, a tab as four spaces and
    a blank filler (U+3164 and the like) as a space."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n")
    text = text.replace("\u2029", "\n").replace("\t", "    ")
    return seen_text(text)


def _keep_autolink(match: re.Match[str]) -> str:
    inner = match.group(0)[1:-1]
    return match.group(0) if _CLEAN_URL.fullmatch(inner) else ""


def _unescaped(chars: str) -> re.Pattern[str]:
    """A character of `chars` not already escaped (an even number of backslashes before it)."""
    return re.compile(rf"(?<!\\)((?:\\\\)*)([{re.escape(chars)}])")


_BRACKETS = _unescaped("[]")
_OPEN_ANGLE = _unescaped("<")
_AMPERSAND = _unescaped("&")
_FENCE_RUN = re.compile(r"`{3,}|~{3,}")
_HEADING_TEXT = re.compile(
    r"^((?:[ \t]*(?:>|[*+-]|[0-9]{1,9}[.)])(?=[ \t]))*[ \t]*)(#{1,6}[ \t]+)?(.*)$"
)
_BOARD_TITLES = frozenset(
    t.casefold()
    for t in (
        "Report", APPENDIX_HEADING, NOTE_HEADING, "Verdict", "Claimed context", "Why",
        "What is missing", "Earliest copies", "Evidence", "Searches run", "Evidence image",
        "Credits and limits", "Run",
    )
)  # fmt: skip


def _not_a_board_heading(line: str) -> str:
    """A draft line whose text is one of the report's own headings (with or without its
    number) is marked as the agent's, so the draft cannot pass for the board's part."""
    found = _HEADING_TEXT.match(line)
    if found is None:
        return line
    prefix, hashes, rest = found.group(1), found.group(2) or "", found.group(3)
    title = re.sub(r"^[0-9]{1,2}\\?\.\s*", "", rest.strip().rstrip("#").strip())
    if title.casefold() not in _BOARD_TITLES:
        return line
    return f"{prefix}{hashes}(the agent's heading) {rest.lstrip()}"


def clean_draft(text: str, quote: Callable[[str], str]) -> str:
    """The agent's draft as `report.md` shows it (see the module docstring). `quote(eid)`
    gives the Markdown for `{{quote:<eid>}}` and raises for an unknown or quote-less item."""
    text = strip_controls(text)
    text = _LINK_DEFINITION.sub("", text)
    text = _IMAGE.sub(lambda m: m.group(1), text)
    while (linked := _LINK.sub(lambda m: m.group(1), text)) != text:
        text = linked
    # Removing a tag can join a new one (`<<b>img ...>`): repeat until nothing is removed.
    while (stripped := _HTML.sub(_keep_autolink, text)) != text:
        text = stripped
    # Any `<` left that does not open a kept autolink is literal (no raw HTML block can start);
    # any `&` too (a character reference would decode to a hidden character).
    text = _OPEN_ANGLE.sub(
        lambda m: m.group(0) if _AUTOLINK_AT.match(text, m.end() - 1) else f"{m.group(1)}\\<",
        text,
    )
    text = _AMPERSAND.sub(r"\1\\&", text)
    # No fenced code: a fence the draft leaves open (in any container) would turn the board's
    # appendix into code. Every bracket is literal: no link, image or reference form survives.
    text = _FENCE_RUN.sub(lambda m: "".join(f"\\{ch}" for ch in m.group(0)), text)
    text = _BRACKETS.sub(r"\1\\\2", text)
    text = "\n".join(_not_a_board_heading(line) for line in text.split("\n"))
    return QUOTE_PLACEHOLDER.sub(lambda m: quote(m.group(1).strip()), text).strip("\n")


# --- the sections ------------------------------------------------------------------------------


def _verdict_lines(r: ReportResult) -> list[str]:
    v = r.verdict
    kinds = {c.id: c.kind for c in r.context.claims}
    return [
        "## 1. Verdict",
        "",
        f"**{v.verdict}** (confidence: {v.confidence}). {v.sentence}",
        "",
        *([" ".join(v.details), ""] if v.details else []),
        v.not_meaning,
        "",
        f"- Integrity: {v.integrity}",
        *(f"- Claim {cid} ({kinds.get(cid, '?')}): {s}" for cid, s in r.claims.items()),
    ]


def _value_text(r: ReportResult, index: int) -> str:
    claim = r.context.claims[index]
    value = claim.value
    if value is None:
        return "none"
    parts: list[str] = []
    if value.start is not None and value.end is not None:
        parts.append(f"{value.start} to {value.end}")
    if value.lat is not None and value.lon is not None and value.radius_m is not None:
        parts.append(f"within {value.radius_m:g} m of {value.lat:g}, {value.lon:g}")
    if value.name is not None:
        parts.append(f"name (untrusted): {value.name.text}")
    if claim.width is not None:
        parts.append(
            f"{claim.width:g} days wide"
            if claim.width_unit == "days"
            else f"radius {claim.width:g} km"
        )
    return "; ".join(parts)


def _context_lines(r: ReportResult) -> list[str]:
    lines = [
        "## 2. Claimed context",
        "",
        "The context as it was given (untrusted text):",
        "",
        _quote(r.context.claimed.text) if r.context.claimed.text else "> (empty)",
        "",
    ]
    if not r.context.claims:
        return [*lines, "No claim was made of the context."]
    lines += [
        "| Claim | Kind | Text (the agent's words) | Value | Status |",
        "|---|---|---|---|---|",
    ]
    for i, c in enumerate(r.context.claims):
        lines.append(
            f"| {c.id} | {c.kind} | {_cell(c.text.text)} | {_cell(_value_text(r, i))} | "
            f"{c.status} |"
        )
    return lines


def _why_lines(r: ReportResult) -> list[str]:
    lines = ["## 3. Why", "", "Deciding gates:", ""]
    if not r.why.deciding:
        lines.append("- none: no gate decided a verdict")
    for use in r.why.deciding:
        extra = f"; corroborated by {', '.join(use.corroborated_by)}" if use.corroborated_by else ""
        origins = escape(", ".join(use.origins))
        ids = ", ".join(use.evidence_ids)
        lines.append(f"- {use.tag} for {use.target}: {ids} (origins {origins}{extra})")
    shown = [n for n in r.why.notes if n.kind not in ("missing", "open")]  # section 4 lists them
    lines += ["", "Notes of the verdict:", ""]
    if not shown:
        lines.append("- none")
    for note in shown:
        if note.untrusted:
            lines += [
                "- A note that quotes a page (untrusted text):",
                "",
                f"  {_quote(note.text)}",
                "",
            ]
        else:
            lines.append(f"- {escape(note.text, line_start=True)}")
    lines += ["", "Secondary findings:", ""]
    lines += [f"- {escape(s, line_start=True)}" for s in r.why.secondary] or ["- none"]
    return lines


def _missing_lines(r: ReportResult) -> list[str]:
    lines = ["## 4. What is missing", ""]
    if not r.missing:
        return [*lines, f"Nothing the board lists: the verdict is {r.verdict.verdict}."]
    for row in r.missing:
        lines += [f"- {escape(row.note, line_start=True)}", f"  - What would settle it: {row.hint}"]
    return lines


def _note_lines(r: ReportResult) -> list[str]:
    text = r.agent_text.text if r.agent_text is not None else None
    return [
        f"## {NOTE_HEADING}",
        "",
        f"{NOTE_LABEL}.",
        "",
        _quote(text) if text else f"({NO_NOTE})",
    ]


def _copies_lines(r: ReportResult) -> list[str]:
    lines = ["## 5. Earliest copies", ""]
    if not r.copies.timelines:
        lines.append("No timeline (firstseen.py record) is cited.")
    for timeline in r.copies.timelines:
        lines += [f"Timeline {escape(timeline.file)} (cited):", ""]
        if not timeline.copies:
            lines += ["No copy of a near-duplicate class.", ""]
            continue
        lines += [
            "| Copy | Archived (UTC) | Domain | Class | Earliest | URL (untrusted) |",
            "|---|---|---|---|---|---|",
        ]
        statements: list[str] = []
        for c in timeline.copies:
            archived = c.archived_at or "not dated"
            lines.append(
                f"| {c.candidate} | {archived} | {_cell(c.domain)} | {c.match_class} | "
                f"{'yes' if c.earliest else 'no'} | {autolink(c.url.text)} |"
            )
            statements += [f"> {c.candidate} credit: {escape(s.text)}" for s in c.credits]
            statements += [
                f"> {c.candidate} AI statement: {escape(s.text)}" for s in c.ai_statements
            ]
        lines.append("")
        if statements:
            lines += ["Credits and AI statements on the copies' pages (untrusted excerpts):", ""]
            for statement in statements:
                lines += [statement, ""]
    if r.copies.verdict_copies:
        lines += ["Copies the verdict read for the time claims (B-100):", ""]
        for vc in r.copies.verdict_copies:
            when = vc.archived_at or "archive lookup failed"
            lines.append(f"- {vc.candidate} of {escape(vc.file)}: {when}")
    return lines


def _strength(e: EvidenceRow) -> str:
    if e.strength_requested is not None:
        return f"{e.strength:g} (requested {e.strength_requested:g}, capped)"
    return f"{e.strength:g}"


def _tags(e: EvidenceRow) -> str:
    parts = [
        f"{t.tag} (counted)" if t.counted else f"{t.tag} (not counted: {t.reason})" for t in e.tags
    ]
    return "; ".join(parts) if parts else "none"


def _evidence_lines(r: ReportResult, base: str) -> list[str]:
    lines = ["## 6. Evidence", ""]
    if not r.evidence:
        return [*lines, "No evidence item is on the board."]
    lines += [
        "| Item | Target | Direction | Kind | Strength | Origin | Family | Gate tags | File |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for e in r.evidence:
        where = _file_link(e.file, base) + (f" at {escape(e.pointer)}" if e.pointer else "")
        lines.append(
            f"| {e.id} | {e.target} | {e.direction} | {e.kind} | {_strength(e)} | "
            f"{_cell(e.origin)} | {_cell(e.family or '')} | {_cell(_tags(e))} | {where} |"
        )
    lines.append("")
    for e in r.evidence:
        lines += [f"{e.id}, why (the agent's words): {escape(e.why.text)}", ""]
        if e.quote is not None:
            lines += [f"{e.id}, quote (untrusted page text):", "", _quote(e.quote.text), ""]
        if e.match is not None:
            m = e.match
            line = f"{e.id}, cited row {m.candidate}: class {m.match_class}"
            if m.sentence:
                line += f"; {m.sentence}"
            lines += [line, ""]
    return lines[:-1]


def _searches_lines(r: ReportResult) -> list[str]:
    s = r.searches
    lines = ["## 7. Searches run", ""]
    if s.reverse:
        lines += [
            "| Reverse search | Engine | Mode | Status | Candidates | Copies | Ran |",
            "|---|---|---|---|---|---|---|",
            *(
                f"| {escape(row.file)} | {_cell(row.engine or 'none')} | {row.mode} | "
                f"{row.status} | {row.candidates} | {row.copies} | {'yes' if row.ran else 'no'} |"
                for row in s.reverse
            ),
            "",
        ]
    else:
        lines += ["The run holds no reverse-search record.", ""]
    if s.factchecks:
        lines += [
            "| Fact-check search | Mode | Reviews |",
            "|---|---|---|",
            *(f"| {escape(f.file)} | {f.mode} | {f.reviews} |" for f in s.factchecks),
            "",
        ]
    else:
        lines += ["The run holds no fact-check search record.", ""]
    lines += [
        "A search ran when an api, browser or import record gave a usable answer; a links record "
        "and a failed search did not run.",
    ]
    if s.skip_notice:
        lines += ["", f"**{s.skip_notice}**"]
    if s.browser_only_notice:
        lines += ["", s.browser_only_notice]
    return lines


def _image_lines(r: ReportResult, base: str) -> list[str]:
    lines = ["## 8. Evidence image", ""]
    if r.evidence_image is None:
        return [*lines, EVIDENCE_IMAGE_NOT_MADE]
    path = r.evidence_image.path
    if any(ch in path for ch in "<>\\"):
        return [*lines, f"The evidence image: {escape(path)}", "", EVIDENCE_HINT]
    rel = posixpath.relpath(path, base)
    return [*lines, f"![The evidence image](<{rel}>)", "", EVIDENCE_HINT]


def _credits_lines(r: ReportResult) -> list[str]:
    lines = ["## 9. Credits and limits", ""]
    lines += [f"- {c.text}: {autolink(c.url)}" for c in r.credits]
    if r.credits:
        lines.append("")
    return [*lines, r.limits]


def _run_lines(r: ReportResult) -> list[str]:
    return [
        "## 10. Run",
        "",
        f"- Run: {escape(r.run.run_id)}",
        f"- Skill version: {escape(r.run.skill_version)}",
        f"- Board revision: {r.run.board_revision}",
        f"- sha256 of verdict.json: {r.run.verdict_sha256}",
    ]


def _agent_header(r: ReportResult) -> list[str]:
    v = r.verdict
    kinds = {c.id: c.kind for c in r.context.claims}
    return [
        f"**Verdict: {v.verdict}** (confidence: {v.confidence}). Integrity: {v.integrity}.",
        "",
        *(f"- Claim {cid} ({kinds.get(cid, '?')}): {s}" for cid, s in r.claims.items()),
        *([""] if r.claims else []),
        AGENT_LINE,
    ]


def render(result: ReportResult, base: str, *, draft: str | None = None) -> str:
    """`report.md` for `result`; `base` is the run-relative folder of `report.md` (relative
    links start there). Mode `agent` takes the cleaned `draft` (`clean_draft`)."""
    sections: list[list[str]]
    appendix = [
        _copies_lines(result),
        _evidence_lines(result, base),
        _searches_lines(result),
        _image_lines(result, base),
        _credits_lines(result),
        _run_lines(result),
    ]
    head = [mode_line(result.mode), "", "# Report"]
    if result.mode == "agent":
        if draft is None:
            raise ValueError("mode agent renders a draft")
        sections = [
            head,
            _agent_header(result),
            ["---"],
            [draft],
            ["---"],
            [f"# {APPENDIX_HEADING}"],
            *appendix,
        ]
    else:
        middle: list[list[str]] = [
            _verdict_lines(result),
            _context_lines(result),
            _why_lines(result),
            _missing_lines(result),
        ]
        if result.mode == "noted":
            middle.append(_note_lines(result))
        sections = [head, *middle, *appendix]
    return "\n\n".join("\n".join(s) for s in sections) + "\n"


def quotes_of(evidence: Mapping[str, str | None]) -> Callable[[str], str]:
    """The placeholder filler of `clean_draft` for the board's items (ID to stored quote):
    `“<escaped quote>” (E<n>, untrusted page text)`; KeyError for an unknown or quote-less item."""

    def fill(eid: str) -> str:
        quote = evidence.get(eid)
        if quote is None:
            raise KeyError(eid)
        return f"“{escape(quote)}” ({eid}, untrusted page text)"

    return fill
