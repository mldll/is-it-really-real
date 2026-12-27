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
from collections.abc import Callable, Mapping, Sequence

from irr_common.evidence_model import HINT as EVIDENCE_HINT
from irr_common.report_model import (
    AgentText,
    Credit,
    EvidenceRow,
    MissingRow,
    ReportResult,
    RunSection,
    WhySection,
)
from irr_common.report_text import (
    AGENT_LINE,
    APPENDIX_HEADING,
    DIFFERS,
    EARLIEST_NONE,
    EVIDENCE_IMAGE_NOT_MADE,
    NEW_LABEL_LINE,
    NO_NOTE,
    NOTE_HEADING,
    NOTE_LABEL,
    OPEN_AGENT_LINE,
    SKIP_LINE,
    SKIP_WHY_LINE,
    WITHDRAWN_HEADING,
    WITHDRAWN_SENTENCE,
    mode_line,
    seen_text,
)

__all__ = [
    "ANSWER_EVIDENCE_LINES",
    "ANSWER_MISSING_LINES",
    "QUOTE_PLACEHOLDER",
    "autolink",
    "clean_draft",
    "code_span",
    "confidence_words",
    "credits_lines",
    "escape",
    "evidence_lines",
    "missing_lines",
    "note_lines",
    "page_link",
    "quotes_of",
    "render",
    "render_answer",
    "rules_line",
    "run_lines",
    "short",
    "strip_controls",
    "why_lines",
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


# Visible ASCII, as `fetch.py` records addresses, without the characters of a Markdown link or of
# emphasis by stars. `_` stays: many ordinary addresses hold it, and an autolink shows it as it is.
_PAGE_URL = re.compile(r"https?://[!-)+-Z\\^-~]+")
_WWW = re.compile(r"(?i)(?<![a-z0-9])(www)\.")


def page_link(url: str) -> str:
    """A recorded page address as an autolink when it is plain (`_CLEAN_URL` and `_PAGE_URL`), else
    as escaped text (M11-05). An address with an entity (`&#47;`) is not plain: GitHub decodes it
    inside an autolink, so the link would lead to another address than the recorded one.

    The text holds no part that GitHub links by itself either: a `www.` after `_`, which `escape`
    leaves alone, is escaped, and `@` is set as code, since GitHub links a mail address also when
    its `@` is escaped. `~` is escaped too, since a pair of them strikes the text through."""
    if _CLEAN_URL.fullmatch(url) and _PAGE_URL.fullmatch(url) and not _ENTITY.search(url):
        return f"<{url}>"
    text = _WWW.sub(r"\1\\.", escape(url)).replace("~", "\\~")
    return re.sub("@+", r"`\g<0>`", text)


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
# The report's own headings exactly as `render` writes them (G9, M6-15).
_BOARD_TITLES = frozenset(
    (
        "Report", APPENDIX_HEADING, NOTE_HEADING, "1. Verdict", "2. Claimed context", "3. Why",
        "4. What is missing", "5. Earliest copies", "6. Evidence", "7. Searches run",
        "8. Evidence image", "9. Credits and limits", "10. Run", WITHDRAWN_HEADING,
    )
)  # fmt: skip


def _not_a_board_heading(line: str, titles: frozenset[str]) -> str:
    """A draft line whose text equals one of the report's own headings (`titles`) exactly (as
    `render` writes it, with its number; G9, M6-15) is marked as the agent's, so the draft
    cannot pass for the board's part. Any other heading, also "Verdict" or "Evidence", stays as
    written."""
    found = _HEADING_TEXT.match(line)
    if found is None:
        return line
    prefix, hashes, rest = found.group(1), found.group(2) or "", found.group(3)
    title = re.sub(r"^([0-9]{1,2})\\\.", r"\1.", rest.strip().rstrip("#").strip())
    if title not in titles:
        return line
    return f"{prefix}{hashes}(the agent's heading) {rest.lstrip()}"


def clean_draft(
    text: str, quote: Callable[[str], str], titles: frozenset[str] = _BOARD_TITLES
) -> str:
    """The agent's draft as `report.md` shows it (see the module docstring). `quote(eid)`
    gives the Markdown for `{{quote:<eid>}}` and raises for an unknown or quote-less item;
    `titles` are the headings of the report's own sections (a claims run has others)."""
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
    text = "\n".join(_not_a_board_heading(line, titles) for line in text.split("\n"))
    return QUOTE_PLACEHOLDER.sub(lambda m: quote(m.group(1).strip()), text).strip("\n")


# --- the sections ------------------------------------------------------------------------------


def _verdict_lines(r: ReportResult) -> list[str]:
    v = r.verdict
    kinds = {c.id: c.kind for c in r.context.claims}
    return [
        "## 1. Verdict",
        "",
        f"{_verdict_mark(r)} {v.sentence}",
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


def why_lines(why: WhySection, heading: str = "3. Why") -> list[str]:
    """The deciding gates, the verdict's notes (less those the missing section lists) and the
    secondary findings, for either mode."""
    lines = [f"## {heading}", "", "Deciding gates:", ""]
    if not why.deciding:
        lines.append("- none: no gate decided a verdict")
    for use in why.deciding:
        extra = f"; corroborated by {', '.join(use.corroborated_by)}" if use.corroborated_by else ""
        origins = escape(", ".join(use.origins))
        ids = ", ".join(use.evidence_ids)
        lines.append(f"- {use.tag} for {use.target}: {ids} (origins {origins}{extra})")
    shown = [n for n in why.notes if n.kind not in ("missing", "open")]  # section 4 lists them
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
    lines += [f"- {escape(s, line_start=True)}" for s in why.secondary] or ["- none"]
    return lines


def missing_lines(
    rows: list[MissingRow], verdict: str, heading: str = "4. What is missing"
) -> list[str]:
    """What the verdict lacks, each note with its hint, for either mode."""
    lines = [f"## {heading}", ""]
    if not rows:
        return [*lines, f"Nothing the board lists: the verdict is {verdict}."]
    for row in rows:
        lines += [f"- {escape(row.note, line_start=True)}", f"  - What would settle it: {row.hint}"]
    return lines


def note_lines(note: AgentText | None) -> list[str]:
    """The agent's note of mode `noted`, headed as the agent's, for either mode."""
    text = note.text if note is not None else None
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
        lines += ["Copies the verdict read for the time claims:", ""]
        for vc in r.copies.verdict_copies:
            when = vc.archived_at or "archive lookup failed"
            lines.append(f"- {vc.candidate} of {escape(vc.file)}: {when}")
    return lines


# ADR-0030 sections 7 and 12: why a strength was clamped to 2, in the evidence table.
_CLAMP_WORDS = {
    "no_earlier_copy": "clamped: no earlier copy or review against the claim",
    "unsigned_value": "clamped: no signed value of the claim in this direction",
}


def _strength(e: EvidenceRow) -> str:
    if e.strength_requested is not None:
        why = "capped" if e.clamp is None else _CLAMP_WORDS[e.clamp]
        return f"{e.strength:g} (requested {e.strength_requested:g}, {why})"
    return f"{e.strength:g}"


def _tags(e: EvidenceRow) -> str:
    parts = [
        f"{t.tag} (counted)" if t.counted else f"{t.tag} (not counted: {t.reason})" for t in e.tags
    ]
    return "; ".join(parts) if parts else "none"


def evidence_lines(
    rows: Sequence[EvidenceRow],
    base: str,
    heading: str = "6. Evidence",
    withdrawn: str = WITHDRAWN_SENTENCE,
    pages: Mapping[str, str] | None = None,
) -> list[str]:
    """The evidence section of either mode: the table, each item's reason, quote and cited row,
    and the withdrawn items under the sentence `withdrawn`. `pages` (claims mode, M11-05) gives the
    address of an item's page by its ID, shown under the quote."""
    lines = [f"## {heading}", ""]
    if not rows:
        return [*lines, "No evidence item is on the board."]
    lines += [
        "| Item | Target | Direction | Kind | Strength | Origin | Family | Gate tags | File |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for e in rows:
        where = _file_link(e.file, base) + (f" at {escape(e.pointer)}" if e.pointer else "")
        shown_id = f"{e.id} (withdrawn)" if e.withdrawn is not None else e.id
        lines.append(
            f"| {shown_id} | {e.target} | {e.direction} | {e.kind} | {_strength(e)} | "
            f"{_cell(e.origin)} | {_cell(e.family or '')} | {_cell(_tags(e))} | {where} |"
        )
    lines.append("")
    for e in rows:
        lines += [f"{e.id}, why (the agent's words): {escape(e.why.text)}", ""]
        if e.quote is not None:
            lines += [f"{e.id}, quote (untrusted page text):", "", _quote(e.quote.text), ""]
        address = (pages or {}).get(e.id)
        if address is not None:
            of = "page" if e.withdrawn is None else "page of the withdrawn item"
            lines += [f"{e.id}, {of} (untrusted address): {page_link(address)}", ""]
        if e.match is not None:
            m = e.match
            line = f"{e.id}, cited row {m.candidate}: class {m.match_class}"
            if m.sentence:
                line += f"; {m.sentence}"
            lines += [line, ""]
    gone = [e for e in rows if e.withdrawn is not None]
    if gone:
        lines += [f"### {WITHDRAWN_HEADING}", "", withdrawn, ""]
        for e, w in ((e, e.withdrawn) for e in gone if e.withdrawn is not None):
            lines.append(
                f"- {e.id}, withdrawn {escape(w.at)} (the agent's reason): {escape(w.why.text)}"
            )
        lines.append("")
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
    if s.factchecks:
        lines += [
            "A fact-check record of mode api or import lists reviews to fetch; a links record "
            "lists only search links. No fact-check record is a reverse search.",
        ]
    if s.skip_notice:
        lines += ["", f"**{s.skip_notice}**"]
        if s.skip_why is not None:
            lines += ["", escape(SKIP_WHY_LINE.format(why=s.skip_why.text), line_start=True)]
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


def credits_lines(
    credits: list[Credit], limits: str, heading: str = "9. Credits and limits"
) -> list[str]:
    """The data credits and the limits paragraph, for either mode."""
    lines = [f"## {heading}", ""]
    lines += [f"- {escape(c.text)}: {autolink(c.url)}" for c in credits]
    if credits:
        lines.append("")
    return [*lines, limits]


def run_lines(run: RunSection, heading: str = "10. Run") -> list[str]:
    """The run, the skill version and what the report was made from, for either mode."""
    return [
        f"## {heading}",
        "",
        f"- Run: {escape(run.run_id)}",
        f"- Skill version: {escape(run.skill_version)}",
        f"- Board revision: {run.board_revision}",
        f"- sha256 of verdict.json: {run.verdict_sha256}",
    ]


def _verdict_mark(r: ReportResult) -> str:
    """`**AUTHENTIC** (confidence: high).`, or `**Verdict: UNVERIFIED** (not decided).`: the
    word confidence only for a decided verdict (G12, M6-15)."""
    v = r.verdict
    if v.verdict == "UNVERIFIED":
        return "**Verdict: UNVERIFIED** (not decided)."
    return f"**{v.verdict}** (confidence: {v.confidence})."


def _agent_header(r: ReportResult) -> list[str]:
    v = r.verdict
    kinds = {c.id: c.kind for c in r.context.claims}
    mark = (
        _verdict_mark(r)
        if v.verdict == "UNVERIFIED"
        else f"**Verdict: {v.verdict}** (confidence: {v.confidence})."
    )
    return [
        f"{mark} Integrity: {v.integrity}.",
        "",
        *(f"- Claim {cid} ({kinds.get(cid, '?')}): {s}" for cid, s in r.claims.items()),
        *([""] if r.claims else []),
        AGENT_LINE,
    ]


def confidence_words(verdict: str, confidence: str | None) -> str:
    """`medium`, or `not decided` for `UNVERIFIED` (no confidence; G12, M6-15)."""
    return "not decided" if verdict == "UNVERIFIED" or confidence is None else confidence


def rules_line(verdict: str, confidence: str, differs: bool) -> str:
    """The rules' verdict line of either mode, with `DIFFERS` when `differs`."""
    line = f"The rules give: {verdict} ({confidence_words(verdict, confidence)})."
    return f"{line} {DIFFERS}" if differs else line


def _rules_line(r: ReportResult) -> str:
    """`The rules give: OUT_OF_CONTEXT (medium).`, and `DIFFERS` when the agent's verdict
    differs from the rules' (ADR-0035 section 2)."""
    v = r.verdict
    differs = r.agent_verdict is not None and r.agent_verdict.differs
    return rules_line(v.verdict, v.confidence, differs)


def _open_header(r: ReportResult) -> list[str]:
    """The header of an open run (ADR-0035 section 5, M8-03): the agent's verdict with its
    confidence and sentence, a new label's nearest verdict and why none of the five fits, the
    rules' verdict and whether they differ, the rules' integrity and claim statuses, then the
    agent line. The agent's words are escaped as page text is."""
    av = r.agent_verdict
    if av is None:  # pragma: no cover - the model sets it exactly in an open run
        raise ValueError("an open run renders the agent's verdict")
    kinds = {c.id: c.kind for c in r.context.claims}
    claims = ", ".join(f"{cid} ({kinds.get(cid, '?')}) {s}" for cid, s in r.claims.items())
    lines = [
        f"**Agent's verdict: {av.value}** ({confidence_words(av.nearest, av.confidence)}) - "
        f"{escape(av.sentence.text)}",
        "",
    ]
    if av.new_label and av.why_new is not None:
        why = escape(av.why_new.text)
        lines += [NEW_LABEL_LINE.format(nearest=av.nearest, why=why), ""]
    return [
        *lines,
        _rules_line(r),
        "",
        f"Integrity (rules): {r.verdict.integrity}; claims (rules): {claims or 'none'}",
        "",
        OPEN_AGENT_LINE,
    ]


def render(result: ReportResult, base: str, *, draft: str | None = None) -> str:
    """`report.md` for `result`; `base` is the run-relative folder of `report.md` (relative
    links start there). Mode `agent` takes the cleaned `draft` (`clean_draft`)."""
    sections: list[list[str]]
    appendix = [
        _copies_lines(result),
        evidence_lines(result.evidence, base),
        _searches_lines(result),
        _image_lines(result, base),
        credits_lines(result.credits, result.limits),
        run_lines(result.run),
    ]
    head = [mode_line(result.mode, result.judgement), "", "# Report"]
    if result.mode == "agent":
        if draft is None:
            raise ValueError("mode agent renders a draft")
        sections = [
            head,
            _open_header(result) if result.judgement == "open" else _agent_header(result),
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
            why_lines(result.why),
            missing_lines(result.missing, result.verdict.verdict),
        ]
        if result.mode == "noted":
            middle.append(note_lines(result.agent_text))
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


# --- report/answer.md (G6, M6-15) ------------------------------------------------------------

ANSWER_EVIDENCE_LINES = 3
ANSWER_MISSING_LINES = 2
ANSWER_LINE_CHARS = 300


def short(text: str, limit: int = ANSWER_LINE_CHARS) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def _answer_items(r: ReportResult) -> tuple[str, list[EvidenceRow]]:
    """The heading and items of the answer's evidence lines: the items of the deciding gates
    (gate items, then corroborations, in the verdict's order), or for `UNVERIFIED` the
    strongest items that are not withdrawn (strength, then ID), at most
    `ANSWER_EVIDENCE_LINES`."""
    by_id = {e.id: e for e in r.evidence}
    if r.why.deciding:
        ids = [i for use in r.why.deciding for i in (*use.evidence_ids, *use.corroborated_by)]
        rows = [by_id[i] for i in dict.fromkeys(ids) if i in by_id]
        return "Deciding evidence:", rows[:ANSWER_EVIDENCE_LINES]
    active = [e for e in r.evidence if e.withdrawn is None]
    rows = sorted(active, key=lambda e: (-e.strength, int(e.id[1:])))
    return "Strongest evidence (it decides nothing):", rows[:ANSWER_EVIDENCE_LINES]


def _answer_item(e: EvidenceRow) -> str:
    counted = [t.tag for t in e.tags if t.counted]
    tags = f", {', '.join(counted)}" if counted else ""
    head = f"{e.id} ({e.kind}, {e.origin}, strength {e.strength:g}{tags}) {e.direction} {e.target}"
    return escape(short(f"{head}: {e.why.text}"), line_start=True)


def code_span(path: str) -> str:
    """A path as a code span, so it can be copied as it is; escaped text when it holds a
    backtick or a character nobody sees."""
    if "`" in path or any(unicodedata.category(c)[0] == "C" for c in path):
        return escape(path)
    return f"`{path}`"


def _earliest(r: ReportResult) -> str:
    """The earliest copy of the cited timelines: of each timeline's earliest copy, the one
    archived first (an undated one last; then by timeline path), named with its timeline."""
    found = [(t.file, c) for t in r.copies.timelines for c in t.copies if c.earliest]
    if not found:
        return _earliest_cited(r)
    file, c = min(found, key=lambda fc: (fc[1].archived_at is None, fc[1].archived_at or "", fc[0]))
    when = f"archived {c.archived_at}" if c.archived_at else "not dated"
    return f"{c.candidate} of {code_span(file)}, {when}, {escape(c.domain)}"


def _earliest_cited(r: ReportResult) -> str:
    """Without an earliest copy (M6-26): the earliest dated copy a cited item shows (not a
    withdrawn one), by archived date, then timeline path, then candidate number, with its
    class; "none found" when no cited copy is dated. Such a copy (a near-duplicate, or a crop
    that does not cover the subject) is not the earliest copy of `firstseen.py`, which counts
    only an earliest class: it says when the archive first held that copy, nothing about the
    rest of the picture."""
    shown = {
        (e.file, e.match.candidate)
        for e in r.evidence
        if e.withdrawn is None and e.match is not None
    }
    dated = [
        (c.archived_at, t.file, int(c.candidate[1:]), c)
        for t in r.copies.timelines
        for c in t.copies
        if c.archived_at is not None and (t.file, c.candidate) in shown
    ]
    if not dated:
        return "none found"
    when, file, _, c = min(dated, key=lambda d: d[:3])
    return (
        f"{EARLIEST_NONE}; earliest dated copy cited: {c.candidate} of {code_span(file)}, "
        f"archived {when}, {escape(c.domain)} ({c.match_class})"
    )


def _open_answer_lines(r: ReportResult) -> list[str]:
    """The two first lines of an open run's answer (M8-03): the agent's verdict, its confidence
    and sentence (and a new label's nearest verdict), then the rules' verdict and whether they
    differ."""
    av = r.agent_verdict
    if av is None:  # pragma: no cover - the model sets it exactly in an open run
        raise ValueError("an open run's answer starts with the agent's verdict")
    nearest = f" Nearest: {av.nearest}." if av.new_label else ""
    first = (
        f"Agent's verdict: {av.value} ({confidence_words(av.nearest, av.confidence)}) - "
        f"{escape(av.sentence.text)}{nearest}"
    )
    return [first, _rules_line(r)]


def render_answer(r: ReportResult, *, report_md: str, run_dir: str) -> str:
    """`report/answer.md`, from the report's result only: the verdict and its sentence; at most
    `ANSWER_EVIDENCE_LINES` evidence lines (an open run begins with the agent's verdict and the
    rules', `_open_answer_lines`, M8-03) (`_answer_items`) and `ANSWER_MISSING_LINES` lines of
    what is missing (the first rows of section 4); the earliest copy of the cited timelines, else
    the earliest dated copy a cited item shows (`_earliest_cited`), else "none found"; the files;
    the skip notice when no reverse search ran. Board facts only, no advice: the agent relays it
    in the person's language (SKILL.md, "Answer")."""
    heading, items = _answer_items(r)
    missing = [
        escape(short(re.sub(r"^(?:missing|open): ", "", m.note)), line_start=True)
        for m in r.missing[:ANSWER_MISSING_LINES]
    ]
    image = r.evidence_image.path if r.evidence_image is not None else None
    first = (
        _open_answer_lines(r)
        if r.judgement == "open"
        else [f"{_verdict_mark(r)} {r.verdict.sentence}"]
    )
    lines = [
        *first,
        "",
        heading,
        *([f"- {_answer_item(e)}" for e in items] or ["- none"]),
        "",
        "Missing:",
        *([f"- {m}" for m in missing] or ["- nothing the board lists"]),
        "",
        f"Earliest copy: {_earliest(r)}",
        "",
        f"Files: {code_span(image) if image else 'no evidence image'}, {code_span(report_md)}, "
        f"run {code_span(run_dir)}",
    ]
    if r.searches.skip_notice:
        lines += ["", SKIP_LINE.format(notice=r.searches.skip_notice)]
        if r.searches.skip_why is not None:
            why = SKIP_WHY_LINE.format(why=r.searches.skip_why.text)
            lines += [escape(why, line_start=True)]
    return "\n".join(lines) + "\n"
