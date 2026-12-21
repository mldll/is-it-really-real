"""Board integrity check: EVIDENCE-RULES section 9 (`board.py check`, run first by `verdict`).

`check_board` re-applies to every evidence item the add-time rules that need its file (section
3, through the same functions as `board_evidence.add_evidence`): the file is a regular file
inside the run, reached without links, whose sha256 still matches; a pointer resolves (`.json`
only); a quote occurs; the stored cited schema is the file's; a `computed` item cites a
recorded output of this run that traces to the subject, with a family its schema declares; an
item citing a schema with a declared origin carries it (ADR-0011). Each file is read once and
every check, including the recomputed gate tags (`board_gates`), uses those bytes. Stored tags
that differ from the recomputed ones (a hand edit, or predicates that changed since the item
was added, e.g. by a skill update during the run) are the violation `GATES_CHANGED`; a
withdrawn item raises only the violations of its file (`WITHDRAWN_FILE_CODES`, ADR-0031 section
1), so withdrawing an item and adding it again clears the others. A
predicate that fails on an item is the warning `PREDICATE_ERROR`; `CheckResult.predicate_errors`
names those items, and `derive_verdict` answers `UNVERIFIED` while there is one (ADR-0012).
Origin merges get the file checks too. Warnings (exit 0) point at boards that cannot reach a
verdict. Two rules over the run that no predicate sees (I9; ADR-0023 sections 3.1 and 3.8) are
computed here, where the run is held: an item whose `ORIGIN_TRACED`, `ORIGIN_AI` or `LOCAL_EDIT`
comes from an `irr.firstseen/1` record that does not cover every fetch output of the run is the
warning `PARTIAL_TIMELINE` (B-099), and the dated (or failed-lookup) near-duplicate copies of
every cited record are collected (B-100); and the conflict-side tags of every latest
`irr.firstseen/1` output of the run that no item shows are read (`board_timeline`, ADR-0025
section 7, B-183), a latest one whose tags are unknown being the warning `PREDICATE_ERROR`
without an evidence ID; `CheckResult.run_facts` passes them all to `derive_verdict`.

A board without violations cites files that are unchanged and still meet the intake rules. It
says nothing about whether the evidence is right; the verdict follows from the rules
(`board_rules.derive_verdict`), and with any violation a verdict means nothing and is refused.
"""

import re
from collections.abc import Mapping
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from irr_common.board_citations import check_not_a_report
from irr_common.board_evidence import (
    CitationRuleError,
    CitedFileError,
    ComputedSourceError,
    DetectorRuleError,
    ItemRuleError,
    OriginRuleError,
    check_board_output,
    check_citation,
    check_computed_source,
    check_detector_rules,
    check_item_origin,
    check_item_rule,
    check_merge_source,
    check_pointer,
    check_quote,
    claim_mode_problem,
    clamp_reason,
    derived_network,
    envelope_schema,
    evidence_mode_problem,
    family_splits,
    needs_content,
    quote_scope,
    read_cited_file,
    read_input_text,
    required_origin,
    resolve_cited_file,
    span_in_input,
    spared_contradiction,
)
from irr_common.board_gates import evaluate_gate_bytes, gate_notes
from irr_common.board_input import input_problem
from irr_common.board_model import (
    CLAMP_STRENGTH,
    GATE_FLOOR,
    HYPOTHESIS_IDS,
    Board,
    Evidence,
    GateTag,
    OriginMerge,
    PlaceValue,
    TimeValue,
    active_evidence,
    clamp_text,
)
from irr_common.board_rules import (
    GATE_KINDS,
    TIMELINE_TAGS,
    RunFacts,
    TagNote,
    TimelineCopy,
    TimelineError,
    UncitedTag,
    UntimedCopy,
    derive_verdict,
    describe_run_error,
)
from irr_common.board_store import withdrawal_mismatches
from irr_common.board_textmatch import text_facts
from irr_common.board_timeline import RunTimeline, run_timeline_facts
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import InputRef, parse_any_envelope
from irr_common.firstseen_model import FirstseenResult, flagged_copy
from irr_common.gates.fetch import rated_review
from irr_common.gates.firstseen import hold_origins, statement_origin
from irr_common.match_model import NEAR_DUP_CLASSES
from irr_common.networks_model import NetworkSource
from irr_common.outputs import FETCH_SCHEMA, uncovered_fetch_outputs
from irr_common.rundir import RunDir
from irr_common.textmatch_model import TextFacts

__all__ = [
    "VIOLATION_CODES",
    "WARNING_CODES",
    "CheckIssue",
    "CheckResult",
    "check_board",
]

ViolationCode = Literal[
    "FILE_MISSING",
    "FILE_CHANGED",
    "FILE_OUTSIDE_RUN",
    "POINTER_UNRESOLVED",
    "QUOTE_MISSING",
    "COMPUTED_NOT_OUTPUT",
    "OUTPUT_UNTRACED",
    "FAMILY_UNDECLARED",
    "ORIGIN_MISMATCH",
    "SCHEMA_CHANGED",
    "BOARD_OUTPUT_CITED",
    "FAMILY_SPLIT",
    "TARGET_UNKNOWN",
    "MERGE_FILE_MISSING",
    "MERGE_FILE_CHANGED",
    "MERGE_UNSUPPORTED",
    "READ_NOT_FETCHED",
    "ORIGIN_UNRESOLVED",
    "GATES_CHANGED",
    "DETECTOR_ONLY",
    "DETECTOR_TARGET",
    "CONTEXT_RULE",
    "READ_URL_UNRECORDED",
    "OBSERVED_NOT_PICTURE",
    "DETECTOR_MISMATCH",
    "STRENGTH_UNCLAMPED",
    "WITHDRAWAL_UNRECORDED",
    # Claims mode (EVIDENCE-RULES 11.7, M9-04).
    "INPUT_CHANGED",
    "SPAN_NOT_IN_INPUT",
    "TARGET_MODE",
]
WarningCode = Literal[
    "CLAIM_UNTESTED",
    "NO_CONTEXT_CLAIM",
    "WEAK_ONLY",
    "INTEGRITY_CONFLICT",
    "STRENGTH_CLAMPED",
    "PREDICATE_ERROR",
    "UNTRACED_ENVELOPE",
    "PARTIAL_TIMELINE",
    "WIDE_CLAIM",
    "NO_EXIFTOOL",
]
VIOLATION_CODES: frozenset[str] = frozenset(get_args(ViolationCode))
# ADR-0031 section 1: the only item violations a withdrawn item still raises: those of its file
# that make its recomputed tags untrustworthy (an untraced output or a non-envelope yields none,
# B-093; added on 2026-11-28 after the M6-25 audit).
WITHDRAWN_FILE_CODES: frozenset[str] = frozenset(
    {"FILE_MISSING", "FILE_OUTSIDE_RUN", "FILE_CHANGED", "SCHEMA_CHANGED", "BOARD_OUTPUT_CITED",
     "POINTER_UNRESOLVED", "OUTPUT_UNTRACED", "COMPUTED_NOT_OUTPUT"}
)  # fmt: skip
WARNING_CODES: frozenset[str] = frozenset(get_args(WarningCode))
# Claims that make the claimed context testable: AUTHENTIC needs one (EVIDENCE-RULES 8.3, ADR-0008).
_CONTEXT_KINDS = frozenset({"time", "place", "event"})
# ADR-0028 Q9 (B-048): display thresholds of WIDE_CLAIM. 31 days is the longest interval
# `context.py weather` accepts; 50 km is about a metropolitan area.
WIDE_TIME_DAYS = 31
WIDE_PLACE_M = 50_000.0
FIRSTSEEN_SCHEMA = "irr.firstseen/1"
INTAKE_SCHEMA = "irr.intake/1"
_FILE_RECORD = re.compile(r"/result/files/(0|[1-9][0-9]*)(?:/.*)?")


class CheckIssue(BaseModel):
    """One finding of `check`: a `violation` (exit 1, `verdict` refuses) or a `warning`.

    `evidence_id` names the evidence item the issue is about, or is None for the board, a claim or
    an origin merge (named in `message`). Violation codes: `FILE_MISSING`, `FILE_CHANGED`,
    `FILE_OUTSIDE_RUN`, `POINTER_UNRESOLVED`, `QUOTE_MISSING`, `COMPUTED_NOT_OUTPUT`,
    `OUTPUT_UNTRACED`, `FAMILY_UNDECLARED`, `ORIGIN_MISMATCH`, `SCHEMA_CHANGED`,
    `BOARD_OUTPUT_CITED`, `FAMILY_SPLIT`, `TARGET_UNKNOWN`, `MERGE_FILE_MISSING`,
    `MERGE_FILE_CHANGED`, `MERGE_UNSUPPORTED` (the merge's cited object does not link its two
    origins), `READ_NOT_FETCHED` (a `read` item cites neither a fetched `.txt` nor an allowed
    recorded output), `ORIGIN_UNRESOLVED` (the cited object or fetched file gives no origin),
    `GATES_CHANGED` (a merge file reached through a link is `FILE_OUTSIDE_RUN` without an evidence
    ID), `DETECTOR_ONLY` (another kind cites a detector-only schema), `DETECTOR_TARGET`
    (detector output for another target or direction; ADR-0021), `CONTEXT_RULE` (the item rule
    of the cited record's schema refuses the item: a weather record cited otherwise than to
    contradict its own time or place claim, a sun record cited otherwise than by a `computed`
    item of family `sun` contradicting its own claim at a rule with a mismatch; ADR-0026
    sections 2 and 3), `STRENGTH_UNCLAMPED` (an item above strength 2 that a clamp of ADR-0030
    section 7 lowers by the tags its file shows now, and by whether the record signs the claim's
    value: a hand edit), `WITHDRAWAL_UNRECORDED` (board.json's withdrawals and the run's
    ledger-recorded withdraw records disagree, either way: ADR-0032 Q11,
    `board_store.withdrawal_mismatches`, the check `report.py` makes), `INPUT_CHANGED` (a claims
    board's `input/text.txt` is missing, outside or changed), `SPAN_NOT_IN_INPUT` (a claim's or
    a not-checked item's span is not in the input), `TARGET_MODE` (an item, target or claim
    kind the board's mode does not take: a hypothesis target, a `detector` or `observed` item,
    a `source` claim in claims mode; a `quote` or `number` claim in media mode; EVIDENCE-RULES
    11.4); `FAMILY_UNDECLARED` also
    reports a detector family on another kind and a `detector` item naming an undeclared
    detector family. Warning codes: `CLAIM_UNTESTED`, `NO_CONTEXT_CLAIM`, `WEAK_ONLY`,
    `INTEGRITY_CONFLICT`,
    `STRENGTH_CLAMPED`, `PREDICATE_ERROR` (the item's gate tags are unknown: the verdict is
    `UNVERIFIED`, ADR-0012; also an item that had a predicate error when added and whose cited
    output no longer traces, ADR-0015 section 7; without an evidence ID, a latest
    `irr.firstseen/1` output of the run whose conflict tags are unknown, ADR-0025 section 7),
    `UNTRACED_ENVELOPE` (an envelope of a schema with
    predicates that is not a traced output of this run: no gate tags, known to be none),
    `PARTIAL_TIMELINE` (the item's `ORIGIN_TRACED`, `ORIGIN_AI` or `LOCAL_EDIT` comes from an
    `irr.firstseen/1` record whose match record does not list every fetch output of the run
    with a fetched image: they count for the conflict check only, B-099). Messages may quote
    board fields (paths, origins).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    level: Literal["violation", "warning"]
    code: ViolationCode | WarningCode
    evidence_id: str | None
    message: str

    @model_validator(mode="after")
    def _code_matches_level(self) -> CheckIssue:
        codes = VIOLATION_CODES if self.level == "violation" else WARNING_CODES
        if self.code not in codes:
            raise ValueError(f"{self.code} is not a {self.level} code")
        return self


class CheckResult(BaseModel):
    """All issues of a board, sorted by level (violations first), code, evidence ID (by number,
    board-level issues first) and message. No violation means the cited files are unchanged
    and still meet the intake rules, not that the evidence is right."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    issues: list[CheckIssue]
    # B-100: the dated or unavailable near-duplicate copies of every cited firstseen record.
    timeline_copies: list[TimelineCopy] = Field(default_factory=list)
    # M5-04: what each item's CONTEXT_CONTRA and FACTCHECK_MATCH rest on, for the verdict.
    tag_notes: list[TagNote] = Field(default_factory=list)
    # M5-05 (ADR-0025 section 7, B-183): conflict-side tags of the run's latest timelines that
    # no item shows, and the latest timelines whose tags are unknown (predicate errors).
    uncited_conflict_tags: list[UncitedTag] = Field(default_factory=list)
    timeline_errors: list[TimelineError] = Field(default_factory=list)
    # M6-06 (ADR-0028 Q2): items whose C2PA_CAPTURE comes from a reading without exiftool.
    no_exiftool: list[str] = Field(default_factory=list)
    # M6-22 (ADR-0030 section 12, R-11c): contradictions clamp (2) spares; the conflict check
    # reads them as showing C2PA_CAPTURE.
    signed_contradictions: list[str] = Field(default_factory=list)
    # M6-25 (ADR-0031 section 1): the derived origin of each withdrawn item (None: unknown),
    # which its NEAR_LIMIT_HOLD withholds instead of the stored one.
    withdrawn_origins: dict[str, str | None] = Field(default_factory=dict)
    # M7-05 (ADR-0032 Q3, Q4, Q6, Q7): what the AI corroboration and 8.3 step 5 read.
    hold_origins: list[str] = Field(default_factory=list)
    ai_origins: dict[str, str] = Field(default_factory=dict)
    untimed_copies: list[UntimedCopy] = Field(default_factory=list)
    lifted_holds: list[UncitedTag] = Field(default_factory=list)
    # M9-05 (ADR-0036 section 4 rule 1): the claims-mode items of a listed influence network.
    network_sources: list[NetworkSource] = Field(default_factory=list)
    # M9-07: the rating class of each claims-mode item carrying FACTCHECK_RATED.
    rating_classes: dict[str, str] = Field(default_factory=dict)
    # M9-06 (ADR-0036 section 4 rule 3): the claims run's latest text comparisons.
    text_facts: TextFacts = Field(default_factory=TextFacts)

    @property
    def violations(self) -> list[CheckIssue]:
        return [i for i in self.issues if i.level == "violation"]

    @property
    def warnings(self) -> list[CheckIssue]:
        return [i for i in self.issues if i.level == "warning"]

    @property
    def predicate_errors(self) -> frozenset[str]:
        """IDs of the items whose gate tags are unknown (`PREDICATE_ERROR`): pass them to
        `derive_verdict`, which then answers `UNVERIFIED` (ADR-0012). The latest timelines of
        the run whose tags are unknown are in `run_facts` (`timeline_errors`)."""
        return frozenset(
            i.evidence_id
            for i in self.issues
            if i.code == "PREDICATE_ERROR" and i.evidence_id is not None
        )

    @property
    def run_facts(self) -> RunFacts:
        """The run facts `derive_verdict` takes (ADR-0023 section 3, ADR-0025 section 7): the
        items with a `PARTIAL_TIMELINE` warning, the cited timelines' dated and failed-lookup
        copies, the uncited conflict-side tags of the run's latest timelines and those whose
        tags are unknown."""
        partial = frozenset(
            i.evidence_id
            for i in self.issues
            if i.code == "PARTIAL_TIMELINE" and i.evidence_id is not None
        )
        return RunFacts(
            partial_timelines=partial,
            timeline_copies=tuple(self.timeline_copies),
            tag_notes=tuple(self.tag_notes),
            uncited_tags=tuple(self.uncited_conflict_tags),
            timeline_errors=tuple(self.timeline_errors),
            no_exiftool=frozenset(self.no_exiftool),
            signed_contradictions=frozenset(self.signed_contradictions),
            withdrawn_origins=_by_number(self.withdrawn_origins),
            hold_origins=frozenset(self.hold_origins),
            ai_origins=tuple(sorted(self.ai_origins.items(), key=lambda kv: int(kv[0][1:]))),
            untimed_copies=tuple(self.untimed_copies),
            lifted_holds=tuple(self.lifted_holds),
            network_sources=tuple(self.network_sources),
            rating_classes=tuple(sorted(self.rating_classes.items())),
            texts=self.text_facts,
        )


def _by_number(origins: Mapping[str, str | None]) -> tuple[tuple[str, str | None], ...]:
    """`withdrawn_origins` in evidence ID order (E2 before E10), whatever the mapping's order:
    `check --json` sorts its keys as text, and run facts read back from it must equal those of
    `check_board`."""
    return tuple(sorted(origins.items(), key=lambda kv: int(kv[0][1:])))


def _violation(code: ViolationCode, evidence_id: str | None, message: str) -> CheckIssue:
    return CheckIssue(level="violation", code=code, evidence_id=evidence_id, message=message)


def _warning(code: WarningCode, evidence_id: str | None, message: str) -> CheckIssue:
    return CheckIssue(level="warning", code=code, evidence_id=evidence_id, message=message)


def _sort_key(issue: CheckIssue) -> tuple[str, str, int, str]:
    number = int(issue.evidence_id[1:]) if issue.evidence_id else 0
    return (issue.level, issue.code, number, issue.message)


def _tags_text(tags: frozenset[GateTag]) -> str:
    return ", ".join(sorted(tags)) or "none"


def _check_evidence(
    item: Evidence,
    board: Board,
    run: RunDir,
    networks: dict[str, NetworkSource] | None = None,
    ratings: dict[str, str] | None = None,
) -> tuple[
    list[CheckIssue], frozenset[GateTag], list[TimelineCopy], list[TagNote], bool, str | None
]:
    """The file rules for one item, its tags recomputed from the verified bytes, for a cited
    `irr.firstseen/1` record its dated or failed-lookup near-duplicate copies (B-100), and the
    notes of its tags (`board_gates.gate_notes`, M5-04).

    The tags, copies and notes are empty when the file is missing, outside the run or changed:
    then nothing about its content can be trusted.

    A withdrawn item (ADR-0030 section 8, ADR-0031 section 1) keeps only the violations of
    `WITHDRAWN_FILE_CODES`, the ones that make its recomputed tags untrustworthy, since those
    tags still count in the conflict check (among them an output that no longer traces or is no
    envelope, which yields no tags); it raises none about how it would count (strength, stored
    tags, origin, a family the schema does not declare, the citation, detector, quote and item
    rules), since it
    counts for nothing. Its warnings, tags, copies, notes and spared contradiction are computed
    as for an active item. Passing says the withdrawn item's file is still the one cited, not
    that the item would be accepted today.

    The last value is the origin the rules derive for the item (`required_origin`), its stored
    origin when the agent chooses it, or None when none can be derived (or the file fails):
    `check_board` passes it on for withdrawn items, whose `NEAR_LIMIT_HOLD` withholds it
    (`RunFacts.withdrawn_origins`), since no `ORIGIN_MISMATCH` checks their stored origin.

    In claims mode, an item whose derived origin is a listed network's (`network:<id>`) is
    entered in `networks` with its listed domain and lists (`NetworkSource`, M9-05), and one
    carrying `FACTCHECK_RATED` in `ratings` with its review's rating class (M9-07).
    """
    eid = item.id
    try:
        path, canonical = resolve_cited_file(run, item.file)
        keep = needs_content(item.kind, canonical, pointer=item.pointer, quote=item.quote)
        sha256, data = read_cited_file(path, canonical, keep=keep, keep_small=True)
    except CitedFileError as err:
        code: ViolationCode = "FILE_OUTSIDE_RUN" if err.outside else "FILE_MISSING"
        return [_violation(code, eid, err.message)], frozenset(), [], [], False, None
    except RefusedError as err:  # over the size limit: intake checked it, so it grew since
        message = f"{item.file} changed: {err.message}"
        return [_violation("FILE_CHANGED", eid, message)], frozenset(), [], [], False, None
    except BadInputError as err:  # pragma: no cover - the model refuses board.json citations
        return [_violation("FILE_MISSING", eid, err.message)], frozenset(), [], [], False, None
    if sha256 != item.file_sha256:
        return (
            [
                _violation(
                    "FILE_CHANGED",
                    eid,
                    f"{item.file} changed since it was cited (sha256 {sha256[:12]}, recorded "
                    f"{item.file_sha256[:12]})",
                )
            ],
            frozenset(),
            [],
            [],
            False,
            None,
        )
    issues: list[CheckIssue] = []
    gate_tags: frozenset[GateTag] = frozenset()
    copies: list[TimelineCopy] = []
    notes: list[TagNote] = []
    schema = envelope_schema(data, canonical) if data is not None else None
    if schema != item.cited_schema:  # only a hand edit of board.json: the bytes are unchanged
        issues.append(
            _violation(
                "SCHEMA_CHANGED",
                eid,
                f"stored cited schema ({item.cited_schema or 'none'}) differs from the schema of "
                f"{item.file} ({schema or 'none'}); it is recorded at add time, never set",
            )
        )
    try:
        check_board_output(schema, canonical)
        check_not_a_report(canonical)
    except BadInputError as err:
        issues.append(_violation("BOARD_OUTPUT_CITED", eid, err.message))
    try:
        check_citation(
            path,
            canonical,
            data,
            kind=item.kind,
            family=item.family,
            schema=schema,
            pointer=item.pointer,
        )
    except CitationRuleError as err:
        issues.append(_violation(err.violation, eid, err.message))
    try:
        check_detector_rules(
            kind=item.kind,
            family=item.family,
            target=item.target,
            direction=item.direction,
            schema=schema,
            canonical=canonical,
        )
    except DetectorRuleError as err:
        issues.append(_violation(err.violation, eid, err.message))
    derived: str | None = None
    try:
        expected = required_origin(
            run,
            kind=item.kind,
            canonical=canonical,
            sha256=sha256,
            data=data,
            schema=schema,
            pointer=item.pointer,
            quote=item.quote,
            claims=board.mode == "claims",
        )
        derived = item.origin if expected is None else expected
        check_item_origin(expected, item.origin, canonical, item.kind)
        if (
            networks is not None
            and item.withdrawn is None  # a withdrawn item counts for nothing (ADR-0031 1)
            and expected is not None
            and expected.startswith("network:")
        ):
            match = derived_network(
                run,
                kind=item.kind,
                canonical=canonical,
                sha256=sha256,
                data=data,
                schema=schema,
                pointer=item.pointer,
            )
            if match is not None:
                networks[eid] = match.source(eid)
    except OriginRuleError as err:
        issues.append(_violation(err.violation, eid, err.message))
    except (BadInputError, RefusedError) as err:  # malformed fetch outputs or ledger
        issues.append(_violation("ORIGIN_UNRESOLVED", eid, err.message))
    if data is not None:
        if item.kind == "computed":
            try:
                check_computed_source(data, canonical, run, board, item.family)
            except ComputedSourceError as err:
                issues.append(_violation(err.violation, eid, err.message))
        if item.pointer is not None:
            try:
                check_pointer(data, canonical, item.pointer)
            except BadInputError as err:
                issues.append(_violation("POINTER_UNRESOLVED", eid, err.message))
        if item.quote is not None:
            try:
                scope = quote_scope(item.kind, schema, item.pointer)
                check_quote(data, canonical, item.quote, scope)
            except BadInputError as err:
                issues.append(_violation("QUOTE_MISSING", eid, err.message))
        gates = evaluate_gate_bytes(data, item, board, run)
        gate_tags = gates.tags
        if ratings is not None and GateTag.FACTCHECK_RATED in gate_tags and schema == FETCH_SCHEMA:
            rated = rated_review(parse_any_envelope(data, canonical), item.pointer)
            if rated is not None:
                ratings[eid] = rated.rating_class
        notes = [
            TagNote(evidence_id=eid, tag=tag, text=text)
            for tag, text in gate_notes(data, item, board, gate_tags)
        ]
        try:
            check_item_rule(data, item, board, gate_tags)
        except ItemRuleError as err:
            issues.append(_violation(err.violation, eid, err.message))
        issues.extend(_warning("UNTRACED_ENVELOPE", eid, n) for n in gates.notes)
        issues.extend(_warning("PREDICATE_ERROR", eid, w) for w in gates.warnings)
        if item.predicate_error_at_add and gates.notes and not gates.warnings:
            # ADR-0015 section 7: an upstream re-run must not turn unknown tags into none.
            issues.append(
                _warning(
                    "PREDICATE_ERROR",
                    eid,
                    f"{eid}: predicate error when added; the cited output no longer traces: "
                    "start a new run",
                )
            )
        if schema == INTAKE_SCHEMA:
            issues.extend(_no_exiftool(item, data, canonical))
        if schema == FIRSTSEEN_SCHEMA:
            timeline = _timeline(data, canonical)
            if timeline is not None:
                inputs, result = timeline
                copies = _timeline_copies(canonical, result)
                partial = _partial_timeline(item, run, inputs, gate_tags)
                if partial is not None:
                    issues.append(partial)
            elif not gates.warnings:
                # B-100 reads every cited record's copies, whatever the pointer: unknown copies
                # are a predicate error (ADR-0012), never "none".
                issues.append(
                    _warning(
                        "PREDICATE_ERROR",
                        eid,
                        f"{eid}: {item.file} is an irr.firstseen/1 record that does not "
                        "validate: its copies are unknown (EVIDENCE-RULES 8.3 step 5)",
                    )
                )
    withdrawn = item.withdrawn is not None
    stored = frozenset(item.gate_tags)
    lost = stored - gate_tags
    if stored != gate_tags and not withdrawn:
        issues.append(
            _violation(
                "GATES_CHANGED",
                eid,
                f"stored gate tags ({_tags_text(stored)}) differ from the tags {item.file} "
                f"shows now ({_tags_text(gate_tags)}); gate tags are computed, never set; if "
                "the skill was updated during this run, predicates or their data changed: run "
                f"the script that wrote {item.file} again onto a new path (--out), withdraw "
                f"{eid} and add it again citing the new record, or start a new run "
                "(ADR-0031 section 1)",
            )
        )
    if withdrawn:  # ADR-0031 section 1: only what makes its recomputed tags untrustworthy
        issues = [i for i in issues if i.level == "warning" or i.code in WITHDRAWN_FILE_CODES]
        if lost:  # a lost tag could hide a conflict (decided on 2026-11-28)
            issues.append(
                _violation(
                    "GATES_CHANGED",
                    eid,
                    f"stored gate tags ({_tags_text(stored)}) differ from the tags {item.file} "
                    f"shows now ({_tags_text(gate_tags)}): withdrawn {eid} no longer shows "
                    f"{_tags_text(lost)}, and a withdrawn item's tags still count in the "
                    "conflict check, so a lost tag could hide a conflict; start a new run "
                    "(ADR-0031 section 1)",
                )
            )
    spared = False
    if not any(i.level == "violation" for i in issues):
        if not withdrawn:  # a withdrawn item counts for nothing, so no strength is checked
            issues.extend(_unclamped(item, board, run, data))
        # The spared test reads the item's tags: the recomputed ones, since a withdrawn item's
        # stored tags are no longer compared (no GATES_CHANGED; ADR-0031 section 1). For an
        # active item without violations the two are equal. Nor is a withdrawn item's family
        # checked (no FAMILY_UNDECLARED), so it is left out: a family can only add the
        # `no_earlier_copy` clamp, which would take the capture side away; without it the item
        # is spared at least as often, which only adds a conflict (the M6-25 re-audit, A).
        update: dict[str, object] = {"gate_tags": sorted(gate_tags)}
        if withdrawn:
            update["family"] = None
        recomputed = item.model_copy(update=update)
        spared = spared_contradiction(board, run, recomputed, data)
    return issues, gate_tags, copies, notes, spared, derived


def _unclamped(item: Evidence, board: Board, run: RunDir, data: bytes | None) -> list[CheckIssue]:
    """`STRENGTH_UNCLAMPED`: an item above strength 2 that a clamp of ADR-0030 sections 7 and 12
    lowers to 2 by what its file shows now (`board_evidence.clamp_reason`; the stored tags equal
    the recomputed ones, or `GATES_CHANGED` was reported first). `evidence add` stores the
    clamp, so only a hand edit of `board.json`, or an item added by an older skill version,
    reaches this (the model checks the kind caps itself, but not tags, which need the file).
    Never run for a withdrawn item, which counts for nothing (ADR-0031 section 1)."""
    kind = next((c.kind for c in board.claims if c.id == item.target), None)
    reason = clamp_reason(board, run, item, data)
    if reason is None or item.strength <= CLAMP_STRENGTH:
        return []
    return [
        _violation(
            "STRENGTH_UNCLAMPED",
            item.id,
            f"{item.id} has strength {item.strength:g}, above {CLAMP_STRENGTH:g}, as "
            f"{clamp_text(reason, item, kind)}; strengths are clamped when an item is added "
            "(EVIDENCE-RULES section 3, ADR-0030 sections 7 and 12): a hand edit of board.json, "
            "or an "
            "item added before the clamp existed; withdraw it and add it again",
        )
    ]


def _no_exiftool(item: Evidence, data: bytes, canonical: str) -> list[CheckIssue]:
    """ADR-0028 Q2 (B-067): the warning `NO_EXIFTOOL` for an item citing an intake record whose
    `metadata.extractor` is not `exiftool` (the record at `/result/files/<i>`, or any record of
    the envelope for another pointer). Such a record's `C2PA_CAPTURE` counts in the conflict
    check only (`RunFacts.no_exiftool`): the Pillow fallback reads fewer fields, so it can miss
    the AI declaration that conflicts with the capture. A record that does not parse gives no
    warning (its predicate reports it)."""
    try:
        files = parse_any_envelope(data, canonical)["result"]["files"]
        found = _FILE_RECORD.fullmatch(item.pointer or "")
        records = [files[int(found.group(1))]] if found else list(files)
        extractors = sorted({str(r["metadata"]["extractor"]) for r in records})
    except BadInputError, KeyError, TypeError, IndexError, ValueError:
        return []
    other = [e for e in extractors if e != "exiftool"]
    if not other:
        return []
    return [
        _warning(
            "NO_EXIFTOOL",
            item.id,
            f"{item.id}: {item.file} was read without exiftool ({', '.join(other)}): no "
            "C2PA_CAPTURE from a reading without exiftool; install exiftool and run intake.py "
            "again",
        )
    ]


def _timeline(data: bytes, canonical: str) -> tuple[list[InputRef], FirstseenResult] | None:
    """The inputs and result of an `irr.firstseen/1` envelope, or None when it does not parse
    (the predicate then reports the error)."""
    try:
        doc = parse_any_envelope(data, canonical)
        if doc["schema"] != FIRSTSEEN_SCHEMA:
            return None
        inputs = [InputRef.model_validate(i) for i in doc["inputs"]]
        return inputs, FirstseenResult.model_validate(doc["result"])
    except BadInputError, ValidationError, KeyError, TypeError:
        return None


def _timeline_copies(canonical: str, result: FirstseenResult) -> list[TimelineCopy]:
    return [
        TimelineCopy(file=canonical, candidate=c.id, archived_at=c.archived_at)
        for c in result.candidates
        if (c.cls in NEAR_DUP_CLASSES or flagged_copy(c))  # M4-14, ADR-0032 Q8: withholds too
        and (c.archived_at is not None or c.archive_status == "unavailable")
    ]


def _partial_timeline(
    item: Evidence, run: RunDir, inputs: list[InputRef], tags: frozenset[GateTag]
) -> CheckIssue | None:
    """B-099: the `PARTIAL_TIMELINE` warning for an item whose timeline tags come from a record
    that does not cover every fetch output of the run, else None."""
    shown = tags & TIMELINE_TAGS
    if not shown:
        return None
    try:
        missing = uncovered_fetch_outputs(run, inputs)
    except (BadInputError, RefusedError) as err:  # a malformed ledger: coverage unknown
        missing = [f"(ledger unreadable: {err.message})"]
    if not missing:
        return None
    more = f" and {len(missing) - 3} more" if len(missing) > 3 else ""
    return _warning(
        "PARTIAL_TIMELINE",
        item.id,
        f"{item.id}: {item.file} does not cover every fetch output of the run "
        f"({', '.join(missing[:3])}{more} not compared by its match record); its "
        f"{_tags_text(shown)} count only for the conflict check: run match.py without --fetch, "
        "then firstseen.py, and cite the new record",
    )


def _check_merge(number: int, merge: OriginMerge, run: RunDir) -> list[CheckIssue]:
    what = f"merge {number} ({merge.from_} copies {merge.into})"
    try:
        path, canonical = resolve_cited_file(run, merge.file)
        sha256, data = read_cited_file(path, canonical, keep=False, keep_small=True)
    except CitedFileError as err:
        code: ViolationCode = "FILE_OUTSIDE_RUN" if err.outside else "MERGE_FILE_MISSING"
        return [_violation(code, None, f"{what}: {err.message}")]
    except RefusedError as err:  # a JSON document over the size limit
        return [_violation("MERGE_UNSUPPORTED", None, f"{what}: {err.message}")]
    except BadInputError as err:  # pragma: no cover - the model refuses board.json citations
        return [_violation("MERGE_FILE_MISSING", None, f"{what}: {err.message}")]
    if sha256 != merge.file_sha256:
        return [
            _violation(
                "MERGE_FILE_CHANGED", None, f"{what}: {merge.file} changed since it was cited"
            )
        ]
    try:
        check_merge_source(
            run,
            canonical=canonical,
            sha256=sha256,
            data=data,
            pointer=merge.pointer,
            into=merge.into,
            from_=merge.from_,
        )
    except BadInputError as err:
        return [_violation("MERGE_UNSUPPORTED", None, f"{what}: {err.message}")]
    return []


def _withdrawals(board: Board, run: RunDir) -> list[CheckIssue]:
    """ADR-0032 Q11: `WITHDRAWAL_UNRECORDED` for each disagreement between board.json's
    withdrawals and the run's recorded withdraw records (`withdrawal_mismatches`, the helper
    `report.py` uses), so `verdict` refuses where `report.py` does. A ledger that cannot be read
    is one too when the board withdraws an item (its records cannot be compared)."""
    hint = "; withdraw the item again with board.py evidence withdraw, or start a new run"
    try:
        found = withdrawal_mismatches(run, board)
    except (BadInputError, RefusedError) as err:
        if not any(e.withdrawn is not None for e in board.evidence):
            return []
        found = [(None, f"the output ledger cannot be read ({err.message}), so the withdrawals "
                  "cannot be compared with their records")]  # fmt: skip
    return [_violation("WITHDRAWAL_UNRECORDED", eid, message + hint) for eid, message in found]


def _wide_claims(board: Board) -> list[CheckIssue]:
    """ADR-0028 Q9 (B-048): the warning `WIDE_CLAIM` for a time claim longer than 31 days or a
    place claim with a radius over 50 km. A verdict about such a claim says little: one signed
    capture supports "between 2000 and 2026". It changes no status (display only)."""
    issues: list[CheckIssue] = []
    for claim in board.claims:
        value = claim.value
        width: str | None = None
        if isinstance(value, TimeValue):
            days = (value.end - value.start).total_seconds() / 86_400
            width = f"{days:g} days" if days > WIDE_TIME_DAYS else None
        elif isinstance(value, PlaceValue) and value.radius_m is not None:
            radius = value.radius_m
            width = f"a radius of {radius / 1000:g} km" if radius > WIDE_PLACE_M else None
        if width is not None:
            message = f"{claim.id} spans {width}; a verdict says little about it"
            issues.append(_warning("WIDE_CLAIM", None, message))
    return issues


def _mode_issues(board: Board, run: RunDir) -> list[CheckIssue]:
    """The claims-mode violations of EVIDENCE-RULES 11.7 (`TARGET_MODE` in both modes): an item,
    target or claim kind the mode does not take (`evidence_mode_problem`,
    `claim_mode_problem`); in claims mode `INPUT_CHANGED` when `input/text.txt` is missing,
    outside the run or changed (spans are then not checked), or the input is not what `init`
    or `input set` writes (`board_input.input_problem`), and `SPAN_NOT_IN_INPUT` for each
    claim and not-checked span the input does not hold."""
    issues: list[CheckIssue] = []
    for claim in board.claims:
        # A loaded board has a span exactly in claims mode (`Board`): only the kind can differ.
        problem = claim_mode_problem(board, claim.kind, claim.span)
        if problem is not None:
            issues.append(_violation("TARGET_MODE", None, f"{claim.id}: {problem}"))
    for item in board.evidence:
        problem = evidence_mode_problem(board, item.target, item.kind)
        if problem is not None:
            issues.append(_violation("TARGET_MODE", item.id, problem))
    if board.input is None or board.input.text is None:
        return issues
    try:
        data = read_input_text(board, run)
    except (BadInputError, RefusedError) as err:
        issues.append(_violation("INPUT_CHANGED", None, err.message))
        return issues
    problem = input_problem(board, run, data)
    if problem is not None:
        issues.append(_violation("INPUT_CHANGED", None, problem))
    spans = [(c.id, c.span) for c in board.claims] + [(n.id, n.span) for n in board.not_checked]
    for owner, span in spans:
        if span is not None and not span_in_input(data, span):
            issues.append(
                _violation(
                    "SPAN_NOT_IN_INPUT",
                    None,
                    f"the span of {owner} is not in {board.input.text.path}",
                )
            )
    return issues


def _board_warnings(
    board: Board, tags: Mapping[str, frozenset[GateTag]], facts: RunFacts
) -> list[CheckIssue]:
    issues: list[CheckIssue] = []
    if board.mode == "media" and not any(c.kind in _CONTEXT_KINDS for c in board.claims):
        issues.append(
            _warning(
                "NO_CONTEXT_CLAIM",
                None,
                "no time, place or event claim on the board: the claimed context is not tested "
                "and the verdict cannot be AUTHENTIC; turn the claimed context into claims",
            )
        )
    issues.extend(_wide_claims(board))
    active = active_evidence(board)  # a withdrawn item tests and supports nothing
    cited = {e.target for e in active}
    for claim in board.claims:
        if claim.id not in cited:
            issues.append(
                _warning("CLAIM_UNTESTED", None, f"{claim.id} ({claim.kind}) has no evidence")
            )
    claim_ids = [c.id for c in board.claims]
    hypotheses = HYPOTHESIS_IDS if board.mode == "media" else ()
    for target in [*claim_ids, *hypotheses]:
        support = [e for e in active if e.target == target and e.direction == "supports"]
        if support and all(e.kind not in GATE_KINDS or e.strength < GATE_FLOOR for e in support):
            ids = ", ".join(e.id for e in sorted(support, key=lambda e: int(e.id[1:])))
            issues.append(
                _warning(
                    "WEAK_ONLY",
                    None,
                    f"{target} is supported only by weak evidence ({ids}): observed, inferred "
                    "or detector items, or items of strength below 1.5, satisfy no gate "
                    "(EVIDENCE-RULES "
                    "8.0)",
                )
            )
    kinds = {c.id: c.kind for c in board.claims}
    for item in board.evidence:
        if item.strength_requested is None:
            continue
        why = (
            f"the cap of {item.kind} evidence"
            if item.clamp is None
            else (
                f"{clamp_text(item.clamp, item, kinds.get(item.target))} (ADR-0030 sections 7 "
                "and 12)"
            )
        )
        issues.append(
            _warning(
                "STRENGTH_CLAMPED",
                item.id,
                f"strength {item.strength_requested:g} was clamped to {item.strength:g}, {why}",
            )
        )
    report = derive_verdict(board, tags, facts=facts)
    if report.integrity == "CONFLICT":
        note = next(n for n in report.notes if n.startswith("conflict: "))
        issues.append(_warning("INTEGRITY_CONFLICT", None, note))
    return issues


def check_board(board: Board, run: RunDir) -> tuple[CheckResult, dict[str, frozenset[GateTag]]]:
    """Check `board` against the files of `run` (EVIDENCE-RULES section 9).

    Returns the issues and every item's gate tags recomputed from the bytes that were checked
    (empty for an item whose file is missing, outside the run or changed). These tags, never
    the stored ones, are what `derive_verdict` may use, and only when there is no violation,
    together with `CheckResult.predicate_errors` (the items whose tags are unknown) and
    `CheckResult.run_facts` (partial timelines and cited timeline copies, ADR-0023 section 3;
    the uncited conflict tags of the run's latest timelines, ADR-0025 section 7).
    Cited files are read, never written; the result depends only on the board, the files and
    the registered predicates.
    """
    issues: list[CheckIssue] = []
    tags: dict[str, frozenset[GateTag]] = {}
    copies: set[TimelineCopy] = set()
    notes: list[TagNote] = []
    signed_contradictions: list[str] = []
    withdrawn_origins: dict[str, str | None] = {}
    networks: dict[str, NetworkSource] | None = {} if board.mode == "claims" else None
    ratings: dict[str, str] = {}
    known = {c.id for c in board.claims}
    for item in board.evidence:
        if item.target.startswith("C") and item.target not in known:
            issues.append(
                _violation(
                    "TARGET_UNKNOWN", item.id, f"target {item.target} is not a claim on the board"
                )
            )
        item_issues, tags[item.id], item_copies, item_notes, spared, derived = _check_evidence(
            item, board, run, networks, ratings
        )
        if item.withdrawn is not None:
            withdrawn_origins[item.id] = derived
        if spared:
            signed_contradictions.append(item.id)
        issues.extend(item_issues)
        copies.update(item_copies)
        notes.extend(item_notes)
    for eid, message in family_splits(board).items():
        issues.append(_violation("FAMILY_SPLIT", eid, message))
    for number, merge in enumerate(board.merges, start=1):
        issues.extend(_check_merge(number, merge, run))
    issues.extend(_withdrawals(board, run))
    issues.extend(_mode_issues(board, run))
    shown = {(e.file, e.pointer or "", tag) for e in board.evidence for tag in tags[e.id]}
    # The run's timelines, intake and watermark records concern a picture: media mode only (a
    # claims run holds none, ADR-0036 section 1; the scripts that write them refuse it).
    found = (
        run_timeline_facts(run, shown, board.subject.files)
        if board.subject is not None
        else RunTimeline()
    )
    uncited, errors = list(found.uncited), list(found.errors)
    # ADR-0032 Q7 (b'): a failed lookup a later timeline answered is read as that answer
    # (B-100 then sees its date, cited or not; M7-05 audit), never simply dropped.
    answers = dict(found.answered)
    read: set[TimelineCopy] = set()
    for copy in copies:
        key = (copy.file, copy.candidate)
        if copy.archived_at is not None or key not in answers:
            read.add(copy)
            continue
        read.update(
            TimelineCopy(file=path, candidate=copy.candidate, archived_at=at)
            for path, at in answers[key]
            if at is not None
        )
    ordered = sorted(read, key=lambda c: (c.file, int(c.candidate[1:]), c.archived_at or ""))
    lifted = {(u.file, u.pointer, u.tag) for u in found.lifted}
    held, ai_origins = _firstseen_origins(board, run, tags, lifted)
    issues.extend(
        _warning(
            "PREDICATE_ERROR",
            None,
            f"{t.file}: {describe_run_error(t)}, whose conflict "
            f"tags are unknown: {t.reason}; the verdict is UNVERIFIED (ADR-0025 section 7): "
            "start a new run",
        )
        for t in errors
    )
    network_sources = sorted((networks or {}).values(), key=lambda n: int(n.evidence[1:]))
    texts = text_facts(board, run)  # claims mode only (M9-06); empty for a media board
    partial = CheckResult(issues=issues).run_facts.partial_timelines
    fallback = sorted(
        {
            i.evidence_id
            for i in issues
            if i.code == "NO_EXIFTOOL"
            and i.evidence_id is not None
            and GateTag.C2PA_CAPTURE in tags[i.evidence_id]
        },
        key=lambda eid: int(eid[1:]),
    )
    facts = RunFacts(
        partial_timelines=partial,
        timeline_copies=tuple(ordered),
        uncited_tags=tuple(uncited),
        timeline_errors=tuple(errors),
        no_exiftool=frozenset(fallback),
        signed_contradictions=frozenset(signed_contradictions),
        withdrawn_origins=_by_number(withdrawn_origins),
        hold_origins=found.hold_origins | held,
        ai_origins=tuple(sorted(ai_origins.items(), key=lambda kv: int(kv[0][1:]))),
        untimed_copies=found.untimed,
        lifted_holds=found.lifted,
        network_sources=tuple(network_sources),
        rating_classes=tuple(sorted(ratings.items())),
        texts=texts,
    )
    issues.extend(_board_warnings(board, tags, facts))
    result = CheckResult(
        issues=sorted(issues, key=_sort_key),
        timeline_copies=ordered,
        tag_notes=notes,
        uncited_conflict_tags=uncited,
        timeline_errors=errors,
        no_exiftool=fallback,
        signed_contradictions=sorted(signed_contradictions, key=lambda eid: int(eid[1:])),
        withdrawn_origins=withdrawn_origins,
        hold_origins=sorted(facts.hold_origins),
        ai_origins=ai_origins,
        untimed_copies=list(found.untimed),
        lifted_holds=list(found.lifted),
        network_sources=network_sources,
        rating_classes=ratings,
        text_facts=texts,
    )
    return result, tags


def _firstseen_origins(
    board: Board,
    run: RunDir,
    tags: Mapping[str, frozenset[GateTag]],
    lifted: set[tuple[str, str, GateTag]],
) -> tuple[frozenset[str], dict[str, str]]:
    """For items citing an `irr.firstseen/1` record (read again; unchanged bytes only): the
    origins each cited `NEAR_LIMIT_HOLD` that is not lifted removes from the AI corroboration,
    a held row's and its page's (ADR-0032 Q3; a latest timeline's are in the run facts
    already, this adds a cited record at another path), and the page origin each `ORIGIN_AI`
    counts under there (ADR-0032 Q4: `statement_origin`, only for a row with a page)."""
    held: set[str] = set()
    pages: dict[str, str] = {}
    for item in board.evidence:
        shown = tags.get(item.id, frozenset())
        pointer = item.pointer or ""
        hold = (
            GateTag.NEAR_LIMIT_HOLD in shown
            and (item.file, pointer, GateTag.NEAR_LIMIT_HOLD) not in lifted
        )
        if item.cited_schema != FIRSTSEEN_SCHEMA or not (hold or GateTag.ORIGIN_AI in shown):
            continue
        try:
            path, canonical = resolve_cited_file(run, item.file)
            sha256, data = read_cited_file(path, canonical, keep=True)
        except CitedFileError, RefusedError, BadInputError:
            continue
        if sha256 != item.file_sha256 or data is None:
            continue
        timeline = _timeline(data, canonical)
        if timeline is None:
            continue
        _, result = timeline
        if hold:
            held |= hold_origins(result, pointer)
        if GateTag.ORIGIN_AI in shown and pointer == "/result/earliest" and result.earliest:
            page = statement_origin(result.earliest.model_dump(mode="json", by_alias=True))
            if page is not None:
                pages[item.id] = page
    return frozenset(held), pages
