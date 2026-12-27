"""The template report built from a current verdict (task M6-02; ADR-0027 section 3).

`build_report` reads the board and `report/verdict.json` as `report_inputs.current_verdict`
found them, the files the board cites (timelines, match records, intake records), and the
run's recorded searches, weather records and evidence image from the output ledger (latest line
per path, bytes as recorded). It returns the `irr.report/1` result and every file it read.
Nothing here writes a file or decides anything: every value comes from the board, the verdict,
a cited or recorded file, or a fixed template of `report_text`.

Strings that are not the skill's own are cleaned before they are stored (`clean`): Unicode
control and format characters removed (B-023), whitespace collapsed, length bounded with an
ellipsis; then marked untrusted or the agent's (`report_model`).
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

import irr_common
from irr_common import c2pa_trust, outputs
from irr_common.board_model import Evidence, PlaceValue, TimeValue, media_subject
from irr_common.board_rules import VerdictReport
from irr_common.board_store import BOARD_FILE
from irr_common.cli import BadInputError, IrrError
from irr_common.context_model import WEATHER_SCHEMA
from irr_common.envelope import Envelope, InputRef, UntrustedText, parse_json_bytes
from irr_common.evidence_model import EVIDENCE_FILE, EvidenceResult
from irr_common.evidence_model import SCHEMA as EVIDENCE_SCHEMA
from irr_common.factcheck_model import FactcheckResult
from irr_common.firstseen_model import FirstseenResult, TimelineCandidate, may_be_earliest
from irr_common.gates.match import row_origin
from irr_common.hashing import sha256_file
from irr_common.intake_model import IntakeResult
from irr_common.match_model import CLASS_ORDER, NEAR_DUP_CLASSES, MatchCandidate, MatchResult
from irr_common.report_inputs import CurrentVerdict
from irr_common.report_model import (
    AgentText,
    AgentVerdict,
    ClaimRow,
    ClaimValueRow,
    ContextSection,
    CopiesSection,
    CopyRow,
    Credit,
    EvidenceRow,
    FactcheckRow,
    MatchRow,
    MissingRow,
    Note,
    NoteKind,
    ReportResult,
    RevsearchRow,
    RunSection,
    SearchesSection,
    SearchStatus,
    TagRow,
    TimelineCopies,
    VerdictCopy,
    VerdictSection,
    WhySection,
    WithdrawnRow,
)
from irr_common.report_text import (
    BROWSER_ONLY,
    C2PA_CREDIT,
    C2PA_URL,
    CLAIM_OPEN_HINT,
    CLAIM_OPEN_NOTE,
    IPTC_CREDIT,
    IPTC_URL,
    LIMITS,
    MISSING_FALLBACK,
    NEAR_LIMIT,
    NEAR_LIMIT_HOLD_LOOKUP,
    NOT_MEANING,
    OPEN_METEO_CREDIT,
    OPEN_METEO_URL,
    TAG_NEVER_A_GATE,
    UNMATCHED,
    WITHDRAWN_TAG,
    ReportMode,
    SkipReason,
    VerdictTerms,
    missing_hint,
    open_hint,
    skip_notice,
    unverified_sentence,
    verdict_details,
    verdict_sentence,
)
from irr_common.revsearch_model import RevsearchResult
from irr_common.rundir import RunDir

__all__ = [
    "AGENT_TEXT_CHARS",
    "CLAIM_CHARS",
    "CONTEXT_CHARS",
    "FACTCHECK_SCHEMA",
    "NOTE_CHARS",
    "QUOTE_CHARS",
    "QUOTING_KINDS",
    "SEARCH_SCHEMA",
    "URL_CHARS",
    "Built",
    "RecordReader",
    "agent",
    "build_report",
    "clean",
    "evidence_rows",
    "note_kind",
    "untrusted",
]

CONTEXT_CHARS = 1000
QUOTE_CHARS = 500
URL_CHARS = 300
CLAIM_CHARS = 300
PLACE_CHARS = 200
WHY_CHARS = 500
STATEMENT_CHARS = 500
NOTE_CHARS = 2000
AGENT_TEXT_CHARS = 8000
ELLIPSIS = "…"
MATCH_SCHEMA = "irr.match/1"
FIRSTSEEN_SCHEMA = "irr.firstseen/1"
INTAKE_SCHEMA = "irr.intake/1"
REVSEARCH_SCHEMA = "irr.revsearch/1"
FACTCHECK_SCHEMA = "irr.factcheck/1"
SEARCH_SCHEMA = "irr.search/1"
# Rows above `different` (ADR-0019 section 9: a copy has been found).
COPY_CLASSES = frozenset(CLASS_ORDER[: CLASS_ORDER.index("different")])
# The scripts that write the records the searches section counts (M6-02 review, C4).
WRITERS: dict[str, frozenset[str]] = {
    REVSEARCH_SCHEMA: frozenset({"revsearch", "browsersearch"}),
    MATCH_SCHEMA: frozenset({"match"}),
    FACTCHECK_SCHEMA: frozenset({"factcheck"}),
    SEARCH_SCHEMA: frozenset({"search"}),
}
FAILED_STATUSES = frozenset(
    {"blocked", "consent", "timeout", "parse_failed", "unavailable", "text_search"}
)
_CANDIDATE = re.compile(r"/result/candidates/(0|[1-9][0-9]*)(?:/.*)?")
_NOT_COUNTED = re.compile(
    r"^not counted: (E[1-9][0-9]*(?:, E[1-9][0-9]*)*) (?:carries|carry) (.+)$"
)
_OPEN_CLAIM = re.compile(r"^open: (C[1-9][0-9]*) \(")
_NOTE_KINDS: tuple[tuple[str, NoteKind], ...] = (
    ("conflict: ", "conflict"),
    ("predicate error: ", "predicate_error"),
    ("CONTEXT_CONTRA (", "context_contra"),
    ("FACTCHECK_MATCH (", "factcheck_match"),
    ("FACTCHECK_AI (", "factcheck_ai"),
    ("FACTCHECK_EDIT (", "factcheck_edit"),
    ("FACTCHECK_RATED (", "factcheck_rated"),
    ("not counted: ", "not_counted"),
    ("one source: ", "one_source"),
    ("missing: ", "missing"),
    ("open: ", "open"),
)

# Notes that quote a review page's markup (B-208, ADR-0030 section 3).
QUOTING_KINDS = frozenset({"factcheck_match", "factcheck_ai", "factcheck_edit", "factcheck_rated"})


_LINE_BREAKS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")


def clean(text: str, limit: int, *, keep_lines: bool = False) -> str:
    """`text` without Unicode control and format characters (Cc, Cf; B-023), whitespace runs
    collapsed to one space (with `keep_lines`, line breaks kept and runs of blank lines cut to
    one), at most `limit` characters (an ellipsis ends a cut text). Cleaning makes text show
    what it is, not safe to follow."""
    kept: list[str] = []
    for ch in text.replace("\r\n", "\n"):
        if ch in _LINE_BREAKS:
            kept.append("\n" if keep_lines else " ")
        elif ch.isspace():
            kept.append(" ")
        elif unicodedata.category(ch) not in ("Cc", "Cf"):
            kept.append(ch)
    visible = "".join(kept)
    if keep_lines:
        lines = [" ".join(line.split()) for line in visible.split("\n")]
        flat = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    else:
        flat = " ".join(visible.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + ELLIPSIS


def untrusted(text: str, limit: int) -> UntrustedText:
    return UntrustedText(text=clean(text, limit))


def agent(text: str, limit: int, *, keep_lines: bool = False) -> AgentText:
    return AgentText(text=clean(text, limit, keep_lines=keep_lines))


def _number(identifier: str) -> int:
    return int(identifier[1:])


@dataclass
class Built:
    """The report's result and every file it read (path to reference)."""

    result: ReportResult
    read: dict[str, InputRef] = field(default_factory=dict)


@dataclass
class RecordReader:
    """Reads the run's records for a report, as recorded, and keeps a reference to each."""

    run: RunDir
    read: dict[str, InputRef] = field(default_factory=dict)
    latest: dict[str, outputs.OutputRecord] = field(default_factory=dict)

    def cited[ModelT: BaseModel](
        self, ref: InputRef, model: type[ModelT], named_by: str
    ) -> Envelope[ModelT]:
        """A file the board cites, with the sha256 `check` verified (BadInputError, exit 2, if
        it changed since: `check` hashed it moments ago)."""
        path = self.run.resolve_inside(ref.path)
        if not path.is_file() or sha256_file(path) != ref.sha256:
            raise BadInputError(f"{ref.path} has changed since {named_by} cited it")
        doc = self._parse(path.read_bytes(), ref.path, model)
        self.read.setdefault(ref.path, ref)
        return doc

    def recorded(self, schema: str) -> list[tuple[InputRef, bytes]]:
        """Every latest output of `schema` in the ledger, sorted by path, with its bytes;
        BadInputError (exit 2) for one that cannot be read as recorded, or (for the schemas of
        `WRITERS`) whose ledger line names another tool than the script that writes the
        schema. The tool check stops a record written by another script or by hand with a
        careless ledger line, not a determined forger (EVIDENCE-RULES section 4)."""
        found: list[tuple[InputRef, bytes]] = []
        for path, record in sorted(self.latest.items()):
            if record.schema_ != schema:
                continue
            writers = WRITERS.get(schema)
            if writers is not None and record.tool not in writers:
                raise BadInputError(
                    f"{path} ({schema}) was recorded by {clean(record.tool, 40)}, not by "
                    f"{' or '.join(sorted(writers))}",
                    hint="only the search and match scripts' own records count as searches",
                )
            data = outputs.recorded_bytes(self.run, record)
            if data is None:
                raise BadInputError(
                    f"{path} ({schema}) is not the file the ledger records",
                    hint="run the script that wrote it again, then board.py verdict",
                )
            ref = InputRef(path=path, sha256=record.sha256)
            self.read.setdefault(path, ref)
            found.append((ref, data))
        return found

    def recorded_models[ModelT: BaseModel](
        self, schema: str, model: type[ModelT]
    ) -> list[tuple[InputRef, ModelT]]:
        return [
            (ref, self._parse(data, ref.path, model).result) for ref, data in self.recorded(schema)
        ]

    @staticmethod
    def _parse[ModelT: BaseModel](data: bytes, name: str, model: type[ModelT]) -> Envelope[ModelT]:
        try:
            # mypy cannot parametrise a generic with a type variable's class object
            return Envelope[model].model_validate(parse_json_bytes(data, name))  # type: ignore[valid-type]
        except ValidationError as err:
            raise BadInputError(f"{name} is not a {model.__name__} this skill reads") from err


# --- sections --------------------------------------------------------------------------------


def _value(
    claim_value: TimeValue | PlaceValue | None,
) -> tuple[ClaimValueRow | None, float | None, Any]:
    if isinstance(claim_value, TimeValue):
        dumped = claim_value.model_dump(mode="json")
        days = (claim_value.end - claim_value.start).total_seconds() / 86400
        return ClaimValueRow(start=dumped["start"], end=dumped["end"]), round(days, 4), "days"
    if isinstance(claim_value, PlaceValue):
        name = untrusted(claim_value.name, PLACE_CHARS) if claim_value.name is not None else None
        row = ClaimValueRow(
            lat=claim_value.lat, lon=claim_value.lon, radius_m=claim_value.radius_m, name=name
        )
        if claim_value.radius_m is None:
            return row, None, None
        return row, round(claim_value.radius_m / 1000, 4), "km"
    return None, None, None


def _context(current: CurrentVerdict) -> ContextSection:
    board, report = current.board, current.verdict.result
    rows = []
    for claim in sorted(board.claims, key=lambda c: _number(c.id)):
        value, width, unit = _value(claim.value)
        rows.append(
            ClaimRow(
                id=claim.id,
                kind=claim.kind,
                text=agent(claim.text, CLAIM_CHARS),
                value=value,
                status=report.claims.get(claim.id, "UNVERIFIED"),
                width=width,
                width_unit=unit,
            )
        )
    return ContextSection(
        claimed=untrusted(media_subject(board, "report.py").claimed_context.text, CONTEXT_CHARS),
        claims=rows,
    )


def note_kind(note: str) -> NoteKind:
    """The kind of a verdict note by its prefix (`VerdictReport.notes`)."""
    for prefix, kind in _NOTE_KINDS:
        if note.startswith(prefix):
            return kind
    raise ValueError(f"a verdict note of unknown form: {note[:80]!r}")


def _why(report: VerdictReport, kinds: dict[str, str]) -> tuple[WhySection, list[MissingRow]]:
    notes: list[Note] = []
    missing: list[MissingRow] = []
    for raw in report.notes:
        kind = note_kind(raw)
        text = clean(raw, NOTE_CHARS)
        notes.append(Note(kind=kind, text=text, untrusted=kind in QUOTING_KINDS))
        if kind == "missing":
            missing.append(MissingRow(note=text, hint=missing_hint(raw) or MISSING_FALLBACK))
        elif kind == "open":
            missing.append(MissingRow(note=text, hint=open_hint(raw) or MISSING_FALLBACK))
    secondary = [clean(s, NOTE_CHARS) for s in report.secondary_findings]
    named = {m.group(1) for raw in report.notes if (m := _OPEN_CLAIM.match(raw))}
    if report.verdict != "UNVERIFIED":
        missing += [
            MissingRow(note=CLAIM_OPEN_NOTE.format(claim=cid, kind=kinds.get(cid, "?")),
                       hint=CLAIM_OPEN_HINT)
            for cid, status in sorted(report.claims.items(), key=lambda kv: _number(kv[0]))
            if status == "UNVERIFIED" and cid not in named
        ]  # fmt: skip
    return WhySection(deciding=report.deciding_gates, notes=notes, secondary=secondary), missing


def _shown_url(row: TimelineCandidate | MatchCandidate) -> str:
    """The URL whose domain names the row's origin (`row_origin`)."""
    if row.page_url is not None and row.page_origin_basis is not None:
        return row.page_url
    return row.image_final_url or row.image_url


def _domain(row: BaseModel) -> str:
    origin = row_origin(row.model_dump(mode="json", by_alias=True))
    return "no domain" if origin is None else origin.removeprefix("domain:")


def _copies(
    current: CurrentVerdict, timelines: dict[str, Envelope[FirstseenResult]]
) -> CopiesSection:
    sections = []
    for path, doc in sorted(timelines.items()):
        result = doc.result
        earliest = result.earliest.candidate if result.earliest is not None else None
        rows = sorted(
            (c for c in result.candidates if c.cls in NEAR_DUP_CLASSES),
            key=lambda c: (c.archived_at is None, c.archived_at or "", _number(c.id)),
        )
        sections.append(
            TimelineCopies(
                file=path,
                copies=[
                    CopyRow(
                        candidate=c.id,
                        archived_at=c.archived_at,
                        url=untrusted(_shown_url(c), URL_CHARS),
                        domain=_domain(c),
                        match_class=c.cls,
                        earliest=c.id == earliest,
                        credits=[  # each excerpt once (M6-16), also from older timelines
                            untrusted(text, STATEMENT_CHARS)
                            for text in dict.fromkeys(s.excerpt.text for s in c.attributions)
                        ],
                        ai_statements=[
                            untrusted(s.excerpt.text, STATEMENT_CHARS) for s in c.ai_statements
                        ],
                    )
                    for c in rows
                ],
            )
        )
    copies = sorted(
        current.check.run_facts.timeline_copies,
        key=lambda c: (c.file, _number(c.candidate)),
    )
    return CopiesSection(
        timelines=sections,
        verdict_copies=[
            VerdictCopy(file=c.file, candidate=c.candidate, archived_at=c.archived_at)
            for c in copies
        ],
    )


def _not_counted(report: VerdictReport) -> dict[tuple[str, str], str]:
    """(evidence ID, tag) to the reason of the verdict's `not counted:` note naming them."""
    reasons: dict[tuple[str, str], str] = {}
    for note in report.notes:
        match = _NOT_COUNTED.match(note)
        if match is None:
            continue
        reason = match.group(2)
        tag = reason.split(" ", 1)[0]
        for eid in match.group(1).split(", "):
            reasons.setdefault((eid, tag), clean(reason, NOTE_CHARS))
    return reasons


def _match_row(row: TimelineCandidate | MatchCandidate) -> MatchRow:
    reason = row.unmatched_reason if isinstance(row, MatchCandidate) else None
    near = bool(row.near_threshold)
    parts = [*([UNMATCHED[reason]] if reason else []), *([NEAR_LIMIT] if near else [])]
    return MatchRow(
        candidate=row.id,
        match_class=row.cls,
        unmatched_reason=reason,
        near_threshold=near,
        sentence="; ".join(parts) if parts else None,
    )


def _cited_row(
    item: Evidence,
    matches: dict[str, Envelope[MatchResult]],
    timelines: dict[str, Envelope[FirstseenResult]],
) -> MatchRow | None:
    if item.pointer is None:
        return None
    rows: list[TimelineCandidate] | list[MatchCandidate]
    if item.file in matches:
        rows = matches[item.file].result.candidates
    elif item.file in timelines:
        result = timelines[item.file].result
        rows = result.candidates
        if item.pointer == "/result/earliest" or item.pointer.startswith("/result/earliest/"):
            if result.earliest is None:
                return None
            found = [c for c in result.candidates if c.id == result.earliest.candidate]
            return _match_row(found[0]) if found else None
    else:
        return None
    match = _CANDIDATE.fullmatch(item.pointer)
    if match is None or int(match.group(1)) >= len(rows):
        return None
    return _match_row(rows[int(match.group(1))])


def _lookup_failed(timeline: Envelope[FirstseenResult] | None) -> bool:
    """Whether a cited timeline has a candidate whose failed archive lookup (`unavailable`) can
    hold: one that may be the earliest copy, a near-duplicate copy, an `edited` row or an overlay
    row. A `NEAR_LIMIT_HOLD` it shows may then clear once `firstseen.py` runs again (it may also
    stay, or come from a flagged row as well; the reason says only what to try)."""
    return timeline is not None and any(
        c.archive_status == "unavailable"
        and (may_be_earliest(c) or c.cls in NEAR_DUP_CLASSES or c.cls == "edited" or c.overlay)
        for c in timeline.result.candidates
    )


def _evidence(
    current: CurrentVerdict,
    matches: dict[str, Envelope[MatchResult]],
    timelines: dict[str, Envelope[FirstseenResult]],
) -> list[EvidenceRow]:
    reasons = _not_counted(current.verdict.result)
    return evidence_rows(current, reasons, WITHDRAWN_TAG, matches, timelines)


def evidence_rows(
    current: CurrentVerdict,
    reasons: Mapping[tuple[str, str], str],
    withdrawn_tag: str,
    matches: dict[str, Envelope[MatchResult]],
    timelines: dict[str, Envelope[FirstseenResult]],
) -> list[EvidenceRow]:
    """Section "Evidence" of either mode: every item with its recomputed tags, each counted
    unless `reasons` ((evidence ID, tag) to why not) or a fixed rule says otherwise; the tags of a
    withdrawn item carry `withdrawn_tag`."""
    rows = []
    for item in sorted(current.board.evidence, key=lambda e: _number(e.id)):
        tags = []
        for tag in sorted(current.tags.get(item.id, frozenset())):
            reason = TAG_NEVER_A_GATE.get(tag) or reasons.get((item.id, str(tag)))
            if tag == "NEAR_LIMIT_HOLD" and _lookup_failed(timelines.get(item.file)):
                reason = NEAR_LIMIT_HOLD_LOOKUP
            if item.withdrawn is not None:
                reason = withdrawn_tag
            tags.append(TagRow(tag=tag, counted=reason is None, reason=reason))
        rows.append(
            EvidenceRow(
                id=item.id,
                target=item.target,
                direction=item.direction,
                kind=item.kind,
                strength=item.strength,
                strength_requested=item.strength_requested,
                clamp=item.clamp,
                origin=item.origin,
                family=item.family,
                tags=tags,
                file=item.file,
                pointer=item.pointer,
                why=agent(item.why, WHY_CHARS),
                # A withdrawn item's quote is not checked (ADR-0031 section 1): not shown.
                quote=(
                    untrusted(item.quote, QUOTE_CHARS)
                    if item.quote is not None and item.withdrawn is None
                    else None
                ),
                match=_cited_row(item, matches, timelines),
                withdrawn=(
                    WithdrawnRow(at=item.withdrawn.at, why=agent(item.withdrawn.why, WHY_CHARS))
                    if item.withdrawn is not None
                    else None
                ),
            )
        )
    return rows


def _mode_status(result: RevsearchResult) -> tuple[Any, SearchStatus]:
    mode = result.mode or ("links" if result.engine is None else "import")
    if mode == "links":
        return mode, "links"
    if mode == "browser":
        return mode, result.browser.outcome if result.browser is not None else "unavailable"
    return mode, "ok" if result.candidates else "no_results"


def _searches(
    reader: RecordReader, skip_reason: SkipReason | None, skip_why: AgentText | None = None
) -> SearchesSection:
    """Section 7. `skip_reason` states why no reverse search ran (refused when one ran, required
    when none did); `skip_why` is the agent's reason, given with `chosen` only (M9-01: an open
    run's agent left the search out, ADR-0035 section 4; `report.py` checks the pair). A stated
    reason says why no search ran, not that leaving it out was right."""
    match_rows = [
        row
        for _, result in reader.recorded_models(MATCH_SCHEMA, MatchResult)
        for row in result.candidates
    ]
    rows: list[RevsearchRow] = []
    for ref, result in reader.recorded_models(REVSEARCH_SCHEMA, RevsearchResult):
        mode, status = _mode_status(result)
        ids = {c.id for c in result.candidates}
        copies = sum(
            1
            for row in match_rows
            if row.candidate is not None
            and row.candidate.revsearch_sha256 == ref.sha256
            and row.candidate.id in ids
            and row.cls in COPY_CLASSES
        )
        rows.append(
            RevsearchRow(
                file=ref.path,
                engine=result.engine,
                mode=mode,
                status=status,
                candidates=len(result.candidates),
                copies=copies,
                ran=mode != "links" and status in ("ok", "no_results"),
            )
        )
    factchecks = [
        FactcheckRow(file=ref.path, mode=result.mode, reviews=len(result.reviews))
        for ref, result in reader.recorded_models(FACTCHECK_SCHEMA, FactcheckResult)
    ]
    ran = [r for r in rows if r.ran]
    if ran and skip_reason is not None:
        raise BadInputError(
            f"--search-skipped {skip_reason}: the run holds a reverse search that ran "
            f"({ran[0].file})",
            hint="leave --search-skipped out; it is for runs where no reverse search ran",
        )
    if not ran and skip_reason is None:
        raise BadInputError(
            "no reverse search ran in this run: pass --search-skipped declined, no-provider, "
            "failed or chosen to state why",
            hint="declined: the person did not agree to the upload; no-provider: no provider "
            "was available; failed: every provider ended with an error; chosen (open run, with "
            "--search-skipped-why): you left it out",
        )
    if skip_reason == "failed" and not any(r.status in FAILED_STATUSES for r in rows):
        raise BadInputError(
            "--search-skipped failed: the run holds no failed search",
            hint="use declined or no-provider, or run the search",
        )
    browser_only = (
        bool(ran) and all(r.mode == "browser" for r in ran) and not any(r.copies for r in ran)
    )
    return SearchesSection(
        reverse=rows,
        factchecks=factchecks,
        skip_reason=skip_reason,
        skip_notice=skip_notice(skip_reason) if skip_reason is not None else None,
        browser_only_notice=BROWSER_ONLY if browser_only else None,
        skip_why=skip_why,
    )


def _evidence_image(reader: RecordReader, current: CurrentVerdict) -> InputRef | None:
    """The picture of `report/evidence.json` when it is the recorded `irr.evidence/1` output
    made from this verdict and every file it names is unchanged, else None."""
    record = reader.latest.get(EVIDENCE_FILE)
    if record is None or record.schema_ != EVIDENCE_SCHEMA:
        return None
    data = outputs.recorded_bytes(reader.run, record)
    if data is None:
        return None
    try:
        doc = Envelope[EvidenceResult].model_validate(parse_json_bytes(data, EVIDENCE_FILE))
    except BadInputError, ValidationError:
        return None
    if current.ref not in doc.inputs:
        return None
    for ref in [*doc.inputs, doc.result.image]:
        try:
            path = reader.run.resolve_inside(ref.path)
        except IrrError:  # a path leading out of the run: not current
            return None
        if not path.is_file() or sha256_file(path) != ref.sha256:
            return None
    reader.read.setdefault(EVIDENCE_FILE, InputRef(path=EVIDENCE_FILE, sha256=record.sha256))
    reader.read.setdefault(doc.result.image.path, doc.result.image)
    return doc.result.image


def _credits(reader: RecordReader, intakes: Iterable[IntakeResult]) -> list[Credit]:
    credits: list[Credit] = []
    if reader.recorded(WEATHER_SCHEMA):
        credits.append(Credit(text=OPEN_METEO_CREDIT, url=OPEN_METEO_URL))
    files = [f for intake in intakes for f in intake.files]
    if any(f.c2pa.present for f in files):
        credits.append(Credit(text=C2PA_CREDIT, url=C2PA_URL))
    notes = c2pa_trust.load_source_type_notes()
    if any(uri in notes for f in files for uri in f.c2pa.source_types):
        credits.append(Credit(text=IPTC_CREDIT, url=IPTC_URL))
    return credits


def build_report(
    run: RunDir,
    current: CurrentVerdict,
    *,
    mode: ReportMode,
    agent_text: AgentText | None,
    skip_reason: SkipReason | None,
    terms: VerdictTerms,
    agent_verdict: AgentVerdict | None = None,
    skip_why: AgentText | None = None,
) -> Built:
    """The template report of a current verdict (see the module docstring), with `agent_text`
    (the cleaned draft or note) stored as the agent's, and in an open run the agent's verdict
    (`agent_verdict`, which sets `judgement` open; M8-03). BadInputError (exit 2) for a cited or
    recorded file that cannot be read as cited or recorded, and for a `--search-skipped`
    reason that does not fit the run's searches."""
    reader = RecordReader(run, latest=outputs.latest_records(run))
    reader.read[current.ref.path] = current.ref
    reader.read[BOARD_FILE] = InputRef(path=BOARD_FILE, sha256=current.board_sha256)
    report = current.verdict.result
    timelines: dict[str, Envelope[FirstseenResult]] = {}
    matches: dict[str, Envelope[MatchResult]] = {}
    intakes: dict[str, Envelope[IntakeResult]] = {}
    for item in sorted(current.board.evidence, key=lambda e: _number(e.id)):
        ref = InputRef(path=item.file, sha256=item.file_sha256)
        named_by = item.id
        if item.cited_schema == FIRSTSEEN_SCHEMA and item.file not in timelines:
            timelines[item.file] = reader.cited(ref, FirstseenResult, named_by)
        elif item.cited_schema == MATCH_SCHEMA and item.file not in matches:
            matches[item.file] = reader.cited(ref, MatchResult, named_by)
        elif item.cited_schema == INTAKE_SCHEMA and item.file not in intakes:
            intakes[item.file] = reader.cited(ref, IntakeResult, named_by)
    why, missing = _why(report, {c.id: c.kind for c in current.board.claims})
    # A claims-mode run has its own builder (`report_claims.build_claims_report`).
    verdict, integrity = report.media_verdict(), report.media_integrity()
    result = ReportResult(
        mode=mode,
        verdict=VerdictSection(
            verdict=verdict,
            confidence=report.confidence,
            sentence=(
                unverified_sentence(report.notes, report.scores)
                if verdict == "UNVERIFIED"
                else verdict_sentence(verdict, report.confidence)
            ),
            details=verdict_details(
                verdict, integrity, [str(u.tag) for u in report.deciding_gates]
            ),
            integrity=integrity,
            not_meaning=NOT_MEANING[verdict],
        ),
        claims=dict(sorted(report.claims.items(), key=lambda kv: _number(kv[0]))),
        context=_context(current),
        why=why,
        missing=missing,
        copies=_copies(current, timelines),
        evidence=_evidence(current, matches, timelines),
        searches=_searches(reader, skip_reason, skip_why),
        evidence_image=_evidence_image(reader, current),
        credits=_credits(reader, (d.result for _, d in sorted(intakes.items()))),
        limits=LIMITS,
        run=RunSection(
            run_id=run.run_id,
            skill_version=irr_common.__version__,
            board_revision=current.board.revision,
            verdict_sha256=current.ref.sha256,
        ),
        agent_text=agent_text,
        tools={"verdict_terms_sha256": terms.sha256},
        judgement="strict" if agent_verdict is None else "open",
        agent_verdict=agent_verdict,
    )
    return Built(result, dict(sorted(reader.read.items())))
