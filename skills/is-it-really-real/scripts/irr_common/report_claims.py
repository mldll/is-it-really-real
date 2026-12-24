"""The report on a claims-mode run: its result, `report.md` and `answer.md` (task M9-08;
ADR-0036, ADR-0035 section 5).

`build_claims_report` makes the `irr.report/1` result from the board and its current verdict, and
from how the verdict counts them (`board_rules_claims.claims_counts`, the same code the verdict
runs), so the counted origins and the reasons an item was not counted are never read back from a
note's words. `render_claims` and `render_claims_answer` write the Markdown from that result
only. Nothing here writes a file or decides anything.

What a site on a network list is called comes from its list, or from the publisher of the report
a project-written entry cites (`report_text.network_lines`); the template says nothing else about
the site. Escaping and cleaning are those of the media report (`report_render`, `report_build`).
"""

from collections.abc import Sequence
from typing import get_args

import irr_common
from irr_common import origin as origins
from irr_common.board_model import CLAIMS_GATE_TAGS, Evidence
from irr_common.board_rules import ClaimsVerdict, VerdictReport
from irr_common.board_rules_claims import ClaimsCounts, Uncounted, claims_counts
from irr_common.board_store import BOARD_FILE
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef
from irr_common.networks_model import PROJECT_LIST, NetworkSource
from irr_common.origin import NETWORK_PREFIX
from irr_common.report_build import (
    CLAIM_CHARS,
    NOTE_CHARS,
    QUOTING_KINDS,
    URL_CHARS,
    agent,
    clean,
    evidence_rows,
    note_kind,
    untrusted,
)
from irr_common.report_claims_model import (
    ClaimItem,
    ClaimsAgentVerdict,
    ClaimsClaimRow,
    ClaimsReportResult,
    ClaimsVerdictSection,
    InputSection,
    NetworkOriginRow,
    NetworkRow,
    NotCheckedRow,
)
from irr_common.report_inputs import CurrentVerdict
from irr_common.report_model import (
    AgentText,
    Credit,
    MissingRow,
    Note,
    RunSection,
    WhySection,
)
from irr_common.report_render import (
    autolink,
    code_span,
    confidence_words,
    credits_lines,
    escape,
    evidence_lines,
    missing_lines,
    note_lines,
    rules_line,
    run_lines,
    why_lines,
)
from irr_common.report_text import (
    AGENT_LINE,
    APPENDIX_HEADING,
    CLAIMS_LIMITS,
    CLAIMS_NEW_LABEL_LINE,
    CLAIMS_NOT_MEANING,
    CLAIMS_WITHDRAWN_SENTENCE,
    CLAIMS_WITHDRAWN_TAG,
    MISSING_FALLBACK,
    NOT_CHECKED_REASONS,
    NOTE_HEADING,
    OPEN_AGENT_LINE,
    PUBLISHER_SHORT,
    SHARED_SHORT,
    UNCOUNTED_SHORT,
    UNLISTED_SHORT,
    WITHDRAWN_HEADING,
    ReportMode,
    VerdictTerms,
    claims_hint,
    claims_verdict_sentence,
    mode_line,
    network_lines,
    network_origin_line,
    uncounted_origin_line,
    uncounted_tag_line,
)
from irr_common.rundir import RunDir

__all__ = [
    "CLAIMS_TITLES",
    "SPAN_CHARS",
    "build_claims_report",
    "claims_verdict_of",
    "render_claims",
    "render_claims_answer",
]

SPAN_CHARS = 200
_VERDICT, _CLAIMS, _NOT_CHECKED = "Verdict", "Claims", "Not checked"
_NETWORKS, _EVIDENCE, _WHY = "Sources on network lists", "Evidence", "Why"
_MISSING, _CREDITS, _RUN = "What is missing", "Credits and limits", "Run"
# The report's own headings, which a draft may not pass its own for (`clean_draft`).
CLAIMS_TITLES = frozenset(
    ("Report", APPENDIX_HEADING, NOTE_HEADING, WITHDRAWN_HEADING, _VERDICT, _CLAIMS,
     _NOT_CHECKED, _NETWORKS, _EVIDENCE, _WHY, _MISSING, _CREDITS, _RUN)
)  # fmt: skip


def _number(identifier: str) -> int:
    return int(identifier[1:])


def claims_verdict_of(report: VerdictReport) -> ClaimsVerdict:
    """The verdict of a claims-mode report; ValueError for a media-mode one."""
    found = next((v for v in get_args(ClaimsVerdict) if v == report.verdict), None)
    if report.mode != "claims" or found is None:
        raise ValueError("a media-mode verdict is not a claims-mode verdict")
    verdict: ClaimsVerdict = found
    return verdict


# --- the result ------------------------------------------------------------------------------


def _input(current: CurrentVerdict) -> InputSection:
    given = current.board.input
    if given is None or given.text is None:  # pragma: no cover - check refuses such a board
        raise BadInputError("the run holds no input text (board.py input set)")
    return InputSection(
        url=untrusted(given.url, URL_CHARS) if given.url is not None else None,
        origin=given.origin,
        fetched=given.fetch is not None,
        transcribed=given.transcribed,
        text=given.text,
    )


def _claims(current: CurrentVerdict, counts: ClaimsCounts) -> list[ClaimsClaimRow]:
    board, report = current.board, current.verdict.result
    evidence = sorted(board.evidence, key=lambda e: _number(e.id))
    return [
        ClaimsClaimRow(
            id=claim.id,
            kind=claim.kind,
            text=agent(claim.text, CLAIM_CHARS),
            span=untrusted(claim.span or "", SPAN_CHARS),
            status=report.claims[claim.id],
            origins_for=counts.origins[(claim.id, "supports")],
            origins_against=counts.origins[(claim.id, "contradicts")],
            items=[
                ClaimItem(id=e.id, direction=e.direction, withdrawn=e.withdrawn is not None)
                for e in evidence
                if e.target == claim.id
            ],
        )
        for claim in sorted(board.claims, key=lambda c: _number(c.id))
    ]


def _publisher_text(found: Uncounted | None) -> str | None:
    """Who publishes the sites behind the reason, when one publisher's domains are (M10-01)."""
    return None if found is None or found.publisher is None else found.publisher.text


def _plain(found: Uncounted, weightless: frozenset[str]) -> str:
    """The plain words of one item the rules left out."""
    item = found.item
    if found.reason == "network" or found.reason == "input_origin":
        return uncounted_origin_line(
            item.id,
            found.reason,
            found.origin,
            attributed=found.network is not None,
            shared=found.shared,
            publisher=_publisher_text(found),
            publisher_alone=found.publisher is not None and found.publisher.alone,
        )
    return uncounted_tag_line(
        item.id,
        found.reason,
        tag=str(found.tag),
        target=item.target,
        direction=item.direction,
        kind=item.kind,
        strength=item.strength,
        rating=found.rating,
        weighs=item.id not in weightless,
    )


def _tag_reasons(uncounted: Sequence[Uncounted]) -> dict[tuple[str, str], str]:
    """(evidence ID, tag) to why the tag does not count: an item taken out by its origin loses
    every claims-mode tag."""
    reasons: dict[tuple[str, str], str] = {}
    for found in uncounted:
        tags = [found.tag] if found.tag is not None else sorted(CLAIMS_GATE_TAGS)
        for tag in tags:
            words = (SHARED_SHORT if found.shared else UNCOUNTED_SHORT)[found.reason]
            if found.publisher is not None and found.publisher.alone:
                words = PUBLISHER_SHORT
            if found.reason == "network" and found.network is None and not found.shared:
                words = UNLISTED_SHORT
            reasons.setdefault((found.item.id, str(tag)), words)
    return reasons


def _why(
    report: VerdictReport, uncounted: Sequence[Uncounted], weightless: frozenset[str]
) -> tuple[WhySection, list[MissingRow]]:
    """The verdict's notes, with its `not counted:` notes in plain words (one per item and
    reason, where the first of them stands), and what is missing with a hint."""
    notes: list[Note] = []
    missing: list[MissingRow] = []
    plain = [
        Note(kind="not_counted", text=_plain(u, weightless), untrusted=False) for u in uncounted
    ]
    for raw in report.notes:
        kind = note_kind(raw)
        if kind == "not_counted":
            notes += plain
            plain = []
            continue
        text = clean(raw, NOTE_CHARS)
        notes.append(Note(kind=kind, text=text, untrusted=kind in QUOTING_KINDS))
        if kind in ("missing", "open"):
            missing.append(MissingRow(note=text, hint=claims_hint(raw) or MISSING_FALLBACK))
    secondary = [clean(s, NOTE_CHARS) for s in report.secondary_findings]
    return WhySection(deciding=report.deciding_gates, notes=notes, secondary=secondary), missing


def _network_origins(
    evidence: Sequence[Evidence], sources: Sequence[NetworkSource]
) -> list[NetworkOriginRow]:
    """The items whose origin names a network but which `sources` (the verdict's) does not hold."""
    named = {s.evidence for s in sources}
    rows = []
    for item in sorted(evidence, key=lambda e: _number(e.id)):
        if item.id in named or not item.origin.startswith(NETWORK_PREFIX):
            continue
        found = origins.listed_network(item.origin.removeprefix(NETWORK_PREFIX))
        if found is None:  # a network the installed lists no longer hold
            continue
        rows.append(
            NetworkOriginRow(
                evidence=item.id,
                withdrawn=item.withdrawn is not None,
                network=found.id,
                network_name=found.name,
                lists=[e.name for e in found.lists if e.id != PROJECT_LIST],
            )
        )
    return rows


def _network_credits(network: str, lists: Sequence[str]) -> list[Credit]:
    """The credit of each of the network's published lists named in `lists` (its licence asks for
    it)."""
    found = origins.listed_network(network)
    return [
        Credit(text=f"{entry.attribution} ({entry.licence})", url=entry.url)
        for entry in (() if found is None else found.lists)
        if entry.name in lists and entry.attribution is not None and entry.url
    ]


def _credits(sources: Sequence[NetworkSource], other: Sequence[NetworkOriginRow]) -> list[Credit]:
    """The published network lists the report names and the reports the project's own entries
    cite."""
    found: list[Credit] = []
    for row in other:
        found += _network_credits(row.network, row.lists)
    for source in sources:
        found += _network_credits(source.network, source.lists)
        found += [
            Credit(text=f'{c.publisher}, "{c.title}", {c.date}', url=c.url) for c in source.cited
        ]
    return list({(c.text, c.url): c for c in found}.values())


def build_claims_report(
    run: RunDir,
    current: CurrentVerdict,
    *,
    mode: ReportMode,
    agent_text: AgentText | None,
    terms: VerdictTerms,
    agent_verdict: ClaimsAgentVerdict | None = None,
) -> tuple[ClaimsReportResult, list[InputRef]]:
    """The report's result for a current claims-mode verdict and the files it was read from.
    `agent_text` is the cleaned draft or note, `agent_verdict` the agent's verdict of an open run
    (it sets `judgement`)."""
    board, report = current.board, current.verdict.result
    counts = claims_counts(board, current.tags, current.check.run_facts)
    listed = {u.item.id: u for u in counts.uncounted if u.reason == "network"}
    network_origins = _network_origins(board.evidence, report.network_sources)
    verdict = claims_verdict_of(report)
    why, missing = _why(report, counts.uncounted, counts.weightless)
    result = ClaimsReportResult(
        mode=mode,
        judgement="strict" if agent_verdict is None else "open",
        input=_input(current),
        verdict=ClaimsVerdictSection(
            verdict=verdict,
            confidence=report.confidence,
            sentence=claims_verdict_sentence(verdict, report.confidence),
            not_meaning=CLAIMS_NOT_MEANING,
        ),
        agent_verdict=agent_verdict,
        claims=_claims(current, counts),
        not_checked=[
            NotCheckedRow(id=n.id, span=untrusted(n.span, SPAN_CHARS), reason=n.reason)
            for n in sorted(board.not_checked, key=lambda n: _number(n.id))
        ],
        network_sources=[
            NetworkRow(
                **source.model_dump(),
                shared=source.evidence in listed and listed[source.evidence].shared,
                publisher=_publisher_text(listed.get(source.evidence)),
            )
            for source in report.network_sources
        ],
        network_origins=network_origins,
        evidence=evidence_rows(
            current, _tag_reasons(counts.uncounted), CLAIMS_WITHDRAWN_TAG, {}, {}
        ),
        why=why,
        missing=missing,
        credits=_credits(report.network_sources, network_origins),
        limits=CLAIMS_LIMITS,
        run=RunSection(
            run_id=run.run_id,
            skill_version=irr_common.__version__,
            board_revision=board.revision,
            verdict_sha256=current.ref.sha256,
        ),
        agent_text=agent_text,
        tools={"verdict_terms_sha256": terms.sha256},
    )
    return result, [InputRef(path=BOARD_FILE, sha256=current.board_sha256), current.ref]


# --- report.md -------------------------------------------------------------------------------


def _header(r: ClaimsReportResult) -> list[str]:
    given = r.input
    where = "pasted text" if given.url is None else autolink(given.url.text)
    how = ", transcribed" if given.transcribed else ""
    return [
        "- Mode: claims (the statements of a text are checked)",
        f"- Judgement: {r.judgement}",
        f"- Report: {r.mode}",
        f"- Input: {where}{how}",
    ]


def _verdict_lines(r: ClaimsReportResult) -> list[str]:
    """The verdict line(s): the agent's first in an open run (ADR-0035 section 5), then the
    rules'."""
    v, av = r.verdict, r.agent_verdict
    lines = [f"## {_VERDICT}", ""]
    if av is not None:
        lines += [_agent_verdict_line(av), ""]
        if av.new_label and av.why_new is not None:
            why = escape(av.why_new.text)
            lines += [CLAIMS_NEW_LABEL_LINE.format(nearest=av.nearest, why=why), ""]
    differs = av is not None and av.differs
    return [
        *lines,
        rules_line(v.verdict, v.confidence, differs),
        "",
        v.sentence,
        "",
        v.not_meaning,
    ]


def _agent_verdict_line(av: ClaimsAgentVerdict) -> str:
    words = confidence_words(av.nearest, av.confidence)
    return f"**Agent's verdict: {av.value}** ({words}) - {escape(av.sentence.text)}"


def _origins(row: ClaimsClaimRow) -> str:
    parts = [
        f"{len(found)} {word} ({', '.join(found)})" if found else f"0 {word}"
        for found, word in ((row.origins_for, "for"), (row.origins_against, "against"))
    ]
    return "; ".join(parts)


def _items(row: ClaimsClaimRow) -> str:
    words = {"supports": "for", "contradicts": "against"}
    shown = [f"{i.id} ({'withdrawn' if i.withdrawn else words[i.direction]})" for i in row.items]
    return ", ".join(shown) or "none"


def _claims_lines(r: ClaimsReportResult) -> list[str]:
    lines = [f"## {_CLAIMS}", ""]
    if not r.claims:
        return [*lines, "No claim was made of the text."]
    return [
        *lines,
        "| Claim | Kind | Text (the agent's words) | Words of the text (untrusted) | Status | "
        "Counted origins | Items |",
        "|---|---|---|---|---|---|---|",
        *(
            f"| {c.id} | {c.kind} | {escape(c.text.text)} | {_quoted(c.span.text)} | "
            f"{c.status} | {escape(_origins(c))} | {_items(c)} |"
            for c in r.claims
        ),
    ]


def _network_lines(r: ClaimsReportResult) -> list[str]:
    lines: list[str] = []
    for source in r.network_sources:
        network = origins.listed_network(source.network)
        lists = () if network is None else network.lists
        project = {e.name for e in lists if e.id == PROJECT_LIST}
        lines += [
            f"- {escape(line)}"
            for line in network_lines(
                source, frozenset(project), shared=source.shared, publisher=source.publisher
            )
        ]
    for row in r.network_origins:
        line = network_origin_line(row.evidence, row.network_name, row.lists, row.withdrawn)
        lines.append(f"- {escape(line)}")
    return lines


def _quoted(text: str) -> str:
    """Untrusted words in quotation marks they cannot close: their own curly quotes are shown
    straight (`report.json` keeps them)."""
    return "“" + escape(text.replace("“", '"').replace("”", '"')) + "”"


def render_claims(r: ClaimsReportResult, base: str, *, draft: str | None = None) -> str:
    """`report.md` of a claims-mode run (M9-08): header, verdict, claims, what was not checked,
    the sources on network lists, evidence, why, what is missing, credits and limits, the run. In
    mode `agent` the cleaned `draft` stands after the verdict and the rest is the appendix; in
    `noted` the note follows what is missing. `base` is the run-relative folder of `report.md`."""
    sections: list[list[str]] = [_claims_lines(r)]
    if r.not_checked:
        sections.append(
            [
                f"## {_NOT_CHECKED}",
                "",
                *(
                    f"- {_quoted(n.span.text)} (untrusted): {NOT_CHECKED_REASONS[n.reason]}"
                    for n in r.not_checked
                ),
            ]
        )
    if r.network_sources or r.network_origins:
        sections.append([f"## {_NETWORKS}", "", *_network_lines(r)])
    sections += [
        evidence_lines(r.evidence, base, _EVIDENCE, CLAIMS_WITHDRAWN_SENTENCE),
        why_lines(r.why, _WHY),
        missing_lines(r.missing, r.verdict.verdict, _MISSING),
    ]
    if r.mode == "noted":
        sections.append(note_lines(r.agent_text))
    sections += [credits_lines(r.credits, r.limits, _CREDITS), run_lines(r.run, _RUN)]
    head = [
        [mode_line(r.mode, r.judgement), "", "# Report"],
        _header(r),
        _verdict_lines(r),
    ]
    if r.mode == "agent":
        if draft is None:
            raise ValueError("mode agent renders a draft")
        line = OPEN_AGENT_LINE if r.judgement == "open" else AGENT_LINE
        head += [[line], ["---"], [draft], ["---"], [f"# {APPENDIX_HEADING}"]]
    return "\n\n".join("\n".join(s) for s in [*head, *sections]) + "\n"


# --- answer.md -------------------------------------------------------------------------------


def render_claims_answer(r: ClaimsReportResult, *, report_md: str, run_dir: str) -> str:
    """`answer.md` of a claims-mode run: the verdict line(s), one line per claim with its status,
    how many statements were not checked, who lists a cited site when any, and the files. The
    words left unchecked are not repeated: they may be about a private person (SKILL.md,
    "Answer"). Board facts only; the agent relays them in the person's language."""
    v, av = r.verdict, r.agent_verdict
    lines: list[str] = []
    if av is not None:
        nearest = f" Nearest: {av.nearest}." if av.new_label else ""
        words = confidence_words(av.nearest, av.confidence)
        lines.append(f"Agent's verdict: {av.value} ({words}) - {escape(av.sentence.text)}{nearest}")
        lines.append(rules_line(v.verdict, v.confidence, av.differs))
    else:
        lines.append(f"{rules_line(v.verdict, v.confidence, False)} {v.sentence}")
    lines += [
        "",
        "Claims (in the agent's words, each with its status by the rules):",
        *([f"- {c.id} ({c.kind}) {c.status}: {escape(c.text.text)}" for c in r.claims]
          or ["- none"]),
        "",
        f"Not checked: {len(r.not_checked)} statement(s) of the text",
    ]  # fmt: skip
    if r.network_sources or r.network_origins:
        lines += ["", "Sources on network lists:", *_network_lines(r)]
    lines += ["", f"Files: {code_span(report_md)}, run {code_span(run_dir)}"]
    return "\n".join(lines) + "\n"
