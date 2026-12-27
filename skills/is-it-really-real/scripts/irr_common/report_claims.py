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

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import get_args

import irr_common
from irr_common import origin as origins
from irr_common import outputs
from irr_common.board_model import CLAIMS_GATE_TAGS, Board, Evidence
from irr_common.board_rules import ClaimsVerdict, VerdictReport
from irr_common.board_rules_claims import ClaimsCounts, Uncounted, claims_counts
from irr_common.board_store import BOARD_FILE
from irr_common.board_textmatch import paired_origins
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.factcheck_model import FactcheckResult
from irr_common.networks_model import PROJECT_LIST, NetworkSource
from irr_common.origin import NETWORK_PREFIX
from irr_common.report_build import (
    CLAIM_CHARS,
    FACTCHECK_SCHEMA,
    NOTE_CHARS,
    QUOTING_KINDS,
    SEARCH_SCHEMA,
    URL_CHARS,
    RecordReader,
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
    ClaimsEvidenceRow,
    ClaimsReportResult,
    ClaimsVerdictSection,
    InputSection,
    NetworkOriginRow,
    NetworkRow,
    NotCheckedRow,
    TextSearchRow,
    UndecidedBy,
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
    NO_TEXT_SEARCH,
    NOT_CHECKED_REASONS,
    NOTE_HEADING,
    ONE_OFFICE_LINE,
    OPEN_AGENT_LINE,
    PRIVATE_QUERY,
    PUBLISHER_SHORT,
    SHARED_SHORT,
    TEXT_SEARCHES_LINE,
    TEXT_SEARCHES_UNSEEN,
    UNCOUNTED_SHORT,
    UNDECIDED_LINES,
    UNLISTED_SHORT,
    WITHDRAWN_HEADING,
    ReportMode,
    VerdictTerms,
    claims_hint,
    claims_verdict_sentence,
    mode_line,
    network_lines,
    network_origin_line,
    office_record_line,
    uncounted_origin_line,
    uncounted_tag_line,
)
from irr_common.rundir import RunDir
from irr_common.search_model import SearchResult
from irr_common.textnorm import text_words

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
_SEARCHES = "Text searches"
# The report's own headings, which a draft may not pass its own for (`clean_draft`).
CLAIMS_TITLES = frozenset(
    ("Report", APPENDIX_HEADING, NOTE_HEADING, WITHDRAWN_HEADING, _VERDICT, _CLAIMS,
     _NOT_CHECKED, _NETWORKS, _EVIDENCE, _SEARCHES, _WHY, _MISSING, _CREDITS, _RUN)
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
            office_alone=list(alone.items) if alone is not None else [],
            office_sole=alone is not None and alone.sole,
            undecided=(
                UndecidedBy(reason=why.reason, direction=why.direction) if why is not None else None
            ),
        )
        for claim in sorted(board.claims, key=lambda c: _number(c.id))
        for alone in (counts.office_alone.get(claim.id),)
        for why in (counts.undecided.get(claim.id),)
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


_OPEN_NOTE = re.compile(r"^open: (C[1-9][0-9]*) \(")


def _why(report: VerdictReport, counts: ClaimsCounts) -> tuple[WhySection, list[MissingRow]]:
    """The verdict's notes, with its `not counted:` notes in plain words (one per item and
    reason, where the first of them stands), and what is missing with a hint. The hint of an
    undecided claim with one counted origin adds that a second may not exist (M10-05)."""
    notes: list[Note] = []
    missing: list[MissingRow] = []
    plain = [
        Note(kind="not_counted", text=_plain(u, counts.weightless), untrusted=False)
        for u in counts.uncounted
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
            hint = claims_hint(raw) or MISSING_FALLBACK
            opened = _OPEN_NOTE.match(raw)
            if opened is not None and counts.one_origin(opened[1]):
                hint = f"{hint} {ONE_OFFICE_LINE}"
            missing.append(MissingRow(note=text, hint=hint))
    secondary = [clean(s, NOTE_CHARS) for s in report.secondary_findings]
    return WhySection(deciding=report.deciding_gates, notes=notes, secondary=secondary), missing


def _network_rows(
    run: RunDir, current: CurrentVerdict, counts: ClaimsCounts
) -> tuple[list[NetworkRow], list[InputRef]]:
    """The verdict's network sources, and the text comparisons read for them. An item that is one
    through a merge only names the listed site its own page is joined with directly: by a text
    pair (a supporting item; 11.5 lets none join a contradicting one) or by a recorded merge of
    its own origin. Without one it is joined through other pages, and the row holds its group
    (M10-05). This says which pages the board counts together, not who copied whom."""
    board = current.board
    listed = {u.item.id: u for u in counts.uncounted if u.reason == "network"}
    items = {e.id: e for e in board.evidence}
    pairs: dict[str, frozenset[str]] = {}
    read: list[InputRef] = []
    if any(found.shared for found in listed.values()):
        pairs, read = paired_origins(board, run, current.check.run_facts.texts)
    rows: list[NetworkRow] = []
    for given in current.verdict.result.network_sources:
        source, through = given, list[str]()
        found = listed.get(given.evidence)
        shared = found is not None and found.shared
        if shared:
            item = items[given.evidence]
            joined = {m.from_ if m.into == item.origin else m.into
                      for m in board.merges if item.origin in (m.into, m.from_)}  # fmt: skip
            if item.direction == "supports":
                joined |= pairs.get(item.id, frozenset())
            direct = [
                match.source(item.id)
                for origin in sorted(joined)
                if (match := origins.network_origin(origin)) is not None
            ]
            if direct:
                source = min(
                    direct, key=lambda s: (s.domain != given.domain, s.network != given.network)
                )
            else:
                through = [
                    origin
                    for origin in counts.groups.get(item.id, ())
                    if not origin.startswith(NETWORK_PREFIX)
                    and origins.network_origin(origin) is None
                ]
        rows.append(
            NetworkRow(
                **source.model_dump(),
                shared=shared,
                publisher=_publisher_text(found),
                through=through,
            )
        )
    return rows, read


# English words that tell nothing of whom a statement is about ("said" and "will" are names too).
_COMMON = frozenset(
    [
        "a",
        "about",
        "all",
        "also",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "do",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "him",
        "his",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "out",
        "saw",
        "she",
        "so",
        "some",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "which",
        "who",
        "with",
        "would",
        "you",
        "your",
    ]
)


def _plain_words(text: str) -> tuple[str, ...]:
    """The words of `text` without accents and apostrophes ("O'Neil" is "oneil")."""
    joined = re.sub(r"(?<=\w)['\u2019](?=\w)", "", text)
    letters = unicodedata.normalize("NFD", joined)
    bare = "".join(ch for ch in letters if unicodedata.category(ch) != "Mn")
    return text_words(unicodedata.normalize("NFC", bare))


def _marks(text: str) -> set[str]:
    """What `_private_words` compares: the words of `text` that are not `_COMMON`, and each pair of
    wide letters (scripts without spaces)."""
    words = _plain_words(text)
    wide = (w for w in words if unicodedata.east_asian_width(w[0]) in "WF")
    return ({*words} | {w[i : i + 2] for w in wide for i in range(len(w) - 1)}) - _COMMON


def _private_words(board: Board) -> frozenset[str]:
    """The words of the statements about a private person that no claim holds too (`_marks`)."""
    private: set[str] = set()
    for entry in board.not_checked:
        if entry.reason == "private":
            private |= _marks(entry.span)
    for claim in board.claims:
        private -= _marks(f"{claim.text}\n{claim.span or ''}")
    return frozenset(private)


def _query(text: str | None, private: frozenset[str]) -> tuple[UntrustedText | None, bool]:
    """A recorded query as the report shows it, or None and True when it holds one of the
    `private` words, also inside a longer word (`#JanNovak`) or in a shorter form. A query in other
    words, or in another language, is shown: this keeps the report from repeating words, not from
    every hint."""
    if text is None:
        return None, False
    asked = _marks(text)
    for word in private:
        for other in asked:
            alike = min(len(word), len(other)) > 3 and (word in other or other in word)
            if word == other or alike:
                return None, True
    return untrusted(text, SPAN_CHARS), False


def _text_searches(run: RunDir, board: Board) -> tuple[list[TextSearchRow], list[InputRef]]:
    """The run's latest records of searches by text, by record and query, and those read: every
    `irr.search/1`, and each `irr.factcheck/1` that is not about a picture. A search outside the
    scripts leaves no record, so no row says it was not made. A query with words of a statement
    about a private person is withheld (`_query`)."""
    reader = RecordReader(run, latest=outputs.latest_records(run))
    private = _private_words(board)
    rows: list[TextSearchRow] = []
    for ref, found in reader.recorded_models(SEARCH_SCHEMA, SearchResult):
        query, withheld = _query(found.query.text, private)
        rows.append(
            TextSearchRow(
                record=ref.path,
                tool="search",
                mode="links" if found.links else "import",
                engine=found.engine,
                query=query,
                language=found.language,
                results=None if found.links else len(found.candidates),
                withheld=withheld,
            )
        )
    for ref, asked in reader.recorded_models(FACTCHECK_SCHEMA, FactcheckResult):
        if asked.image_url is not None:
            continue
        query, withheld = _query(None if asked.query is None else asked.query.text, private)
        rows.append(
            TextSearchRow(
                record=ref.path,
                tool="factcheck",
                mode=asked.mode,
                engine=None,
                query=query,
                language=asked.language,
                results=None if asked.mode == "links" else len(asked.reviews),
                withheld=withheld,
            )
        )
    rows.sort(key=lambda r: (r.record, r.query.text if r.query is not None else ""))
    return rows, list(reader.read.values())


_FETCH_ITEM = re.compile(r"/result/items/(0|[1-9][0-9]*)(?:/.*)?")


def _pages(run: RunDir, board: Board) -> dict[str, tuple[str, InputRef]]:
    """By evidence ID, the recorded final address of the fetched page each item cites, withdrawn
    ones too, and the fetch output that records it: the page whose file the item cites, or that of
    the `irr.fetch/1` item its pointer lies in. An item that cites a picture or no fetched file
    has none, nor has a file that fetch outputs list under several addresses."""
    files: dict[tuple[str, str], dict[str, InputRef]] = {}
    items: dict[tuple[str, str, int], tuple[str, InputRef]] = {}
    for record, output in outputs.recorded_fetch_results(run):
        ref = InputRef(path=record.path, sha256=record.sha256)
        for index, item in enumerate(output.items):
            if item.kind != "page" or item.final_url is None:
                continue
            items[(record.path, record.sha256, index)] = (item.final_url, ref)
            for listed in (item.body, item.text):
                if listed is not None:
                    found = files.setdefault((listed.path, listed.sha256), {})
                    found.setdefault(item.final_url, ref)
    pages: dict[str, tuple[str, InputRef]] = {}
    for cited in board.evidence:
        listed_as = files.get((cited.file, cited.file_sha256), {})
        pointed = _FETCH_ITEM.fullmatch(cited.pointer or "")
        page = None
        if len(listed_as) == 1:
            [page] = listed_as.items()
        elif pointed is not None:
            page = items.get((cited.file, cited.file_sha256, int(pointed[1])))
        if page is not None:
            pages[cited.id] = page
    return pages


def _address(url: str) -> UntrustedText:
    """A page address as the report holds it. A character nobody sees, or a space, becomes U+FFFD
    and is not dropped: without it another address would stand there, and could be a link."""
    seen = ("\ufffd" if ch.isspace() or unicodedata.category(ch)[0] in "CZ" else ch for ch in url)
    return untrusted("".join(seen), URL_CHARS)


def _evidence(
    current: CurrentVerdict,
    reasons: Mapping[tuple[str, str], str],
    pages: Mapping[str, tuple[str, InputRef]],
) -> list[ClaimsEvidenceRow]:
    return [
        ClaimsEvidenceRow(**dict(row), page=_address(pages[row.id][0]) if row.id in pages else None)
        for row in evidence_rows(current, reasons, CLAIMS_WITHDRAWN_TAG, {}, {})
    ]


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
    check = current.check
    counts = claims_counts(board, current.tags, check.run_facts, check.predicate_errors)
    networks, comparisons = _network_rows(run, current, counts)
    searches, records = _text_searches(run, current.board)
    pages = _pages(run, board)
    network_origins = _network_origins(board.evidence, report.network_sources)
    verdict = claims_verdict_of(report)
    why, missing = _why(report, counts)
    result = ClaimsReportResult(
        mode=mode,
        judgement="strict" if agent_verdict is None else "open",
        input=_input(current),
        verdict=ClaimsVerdictSection(
            verdict=verdict,
            confidence=report.confidence,
            sentence=claims_verdict_sentence(
                verdict, report.confidence, office_alone=bool(counts.office_alone)
            ),
            not_meaning=CLAIMS_NOT_MEANING,
        ),
        agent_verdict=agent_verdict,
        claims=_claims(current, counts),
        not_checked=[
            NotCheckedRow(
                id=n.id,
                span=untrusted(n.span, SPAN_CHARS) if n.reason != "private" else None,
                reason=n.reason,
            )
            for n in sorted(board.not_checked, key=lambda n: _number(n.id))
        ],
        network_sources=networks,
        network_origins=network_origins,
        evidence=_evidence(current, _tag_reasons(counts.uncounted), pages),
        text_searches=searches,
        why=why,
        missing=missing,
        credits=_credits(networks, network_origins),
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
    board_ref = InputRef(path=BOARD_FILE, sha256=current.board_sha256)
    fetched = {ref.path: ref for _, ref in pages.values()}
    return result, [
        board_ref, current.ref, *comparisons, *records, *(fetched[p] for p in sorted(fetched))
    ]  # fmt: skip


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


def _office_lines(r: ClaimsReportResult) -> list[str]:
    """One line per claim that only a statistics office's own record supports (M11-01)."""
    return [
        office_record_line(c.id, c.office_alone, sole=c.office_sole)
        for c in r.claims
        if c.office_alone
    ]


def _undecided_lines(r: ClaimsReportResult) -> list[str]:
    """One line per undecided claim of a strict run: which condition of the rules failed (M11-05).
    In an open run the agent says in its own words what is missing."""
    if r.judgement == "open":
        return []
    return [
        UNDECIDED_LINES[(c.undecided.reason, c.undecided.direction)].format(claim=c.id)
        for c in r.claims
        if c.undecided is not None
    ]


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
        *(part for line in _office_lines(r) for part in ("", line)),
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
                source,
                frozenset(project),
                shared=source.shared,
                publisher=source.publisher,
                through=source.through,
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


def _not_checked_line(row: NotCheckedRow) -> str:
    """The words left unchecked and why; a private statement by its ID only (M10-05)."""
    reason = NOT_CHECKED_REASONS[row.reason]
    if row.span is None:
        return f"- {row.id} ({row.reason}): {reason}"
    return f"- {_quoted(row.span.text)} (untrusted): {reason}"


def _shown_query(row: TextSearchRow) -> str:
    if row.query is not None:
        return _quoted(row.query.text)
    return PRIVATE_QUERY if row.withheld else "not recorded"


def _searches_lines(r: ClaimsReportResult) -> list[str]:
    lines = [f"## {_SEARCHES}", ""]
    if not r.text_searches:
        return [*lines, f"{NO_TEXT_SEARCH} {TEXT_SEARCHES_UNSEEN}"]
    return [
        *lines,
        "| Search | Engine | Query (untrusted) | Language | Results | Record |",
        "|---|---|---|---|---|---|",
        *(
            f"| {s.tool}.py {s.mode} | {escape(s.engine or 'none')} | "
            f"{_shown_query(s)} | "
            f"{s.language or 'none'} | {'none recorded' if s.results is None else s.results} | "
            f"{escape(s.record)} |"
            for s in r.text_searches
        ),
        "",
        TEXT_SEARCHES_LINE,
    ]


def render_claims(r: ClaimsReportResult, base: str, *, draft: str | None = None) -> str:
    """`report.md` of a claims-mode run (M9-08): header, verdict, claims, what was not checked,
    the sources on network lists, evidence, the text searches, why, what is missing, credits and
    limits, the run. In mode `agent` the cleaned `draft` stands after the verdict and the rest is
    the appendix; in `noted` the note follows what is missing. `base` is the run-relative folder
    of `report.md`."""
    sections: list[list[str]] = [_claims_lines(r)]
    if r.not_checked:
        sections.append(
            [
                f"## {_NOT_CHECKED}",
                "",
                *(_not_checked_line(n) for n in r.not_checked),
            ]
        )
    if r.network_sources or r.network_origins:
        sections.append([f"## {_NETWORKS}", "", *_network_lines(r)])
    sections += [
        evidence_lines(
            r.evidence,
            base,
            _EVIDENCE,
            CLAIMS_WITHDRAWN_SENTENCE,
            {e.id: e.page.text for e in r.evidence if e.page is not None},
        ),
        _searches_lines(r),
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
    which claims rest on a statistics office's own record, why a claim of a strict run is undecided
    (M11-05), how many statements were not checked, who
    lists a cited site when any, and the files. The words left unchecked are not repeated: they
    may be about a private person (SKILL.md, "Answer"). Board facts only; the agent relays them in
    the person's language."""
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
        *(part for line in (*_office_lines(r), *_undecided_lines(r)) for part in ("", line)),
        "",
        f"Not checked: {len(r.not_checked)} statement(s) of the text",
    ]  # fmt: skip
    if r.network_sources or r.network_origins:
        lines += ["", "Sources on network lists:", *_network_lines(r)]
    lines += ["", f"Files: {code_span(report_md)}, run {code_span(run_dir)}"]
    return "\n".join(lines) + "\n"
