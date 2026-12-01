"""Every latest timeline, intake and watermark record of the run in the conflict check
(ADR-0025 section 7, B-183; ADR-0028 Q2 and Q3).

At `check` and `verdict` time the board reads the latest ledger line of every recorded
`irr.firstseen/1` output of the run, cited or not, and evaluates its predicates (target
`H:authentic`, no claim value: the conflict check needs no claim) at `/result/earliest` and at
every `/result/candidates/<i>`. The conflict-side tags it shows there (`ORIGIN_AI`,
`LOCAL_EDIT`, `NEAR_LIMIT_HOLD`; `board_rules.UNCITED_CONFLICT_TAGS`) that no item of the board
shows at the same file and pointer are `UncitedTag`s: 8.1 step 1 reads them as if cited, so an
agent cannot hide a conflict by citing a record at another pointer or not at all.

Every timeline of a run is kept (ADR-0032 Q7 (b')): `RunDir.write_output` never replaces a
recorded one, so a path the ledger records more than one `irr.firstseen/1` line at (a run of an
older build) is a `TimelineError`, as is a timeline replaced by another schema's output (what it
showed is then unknown). The one exception is the outage lift: the outage-only holds
(`gates.firstseen.outage_only`) of a timeline whose every failed lookup a later latest timeline
on the same match record answers are not read, cited or not (`RunTimeline.lifted`). A record
that is not a traced output (it does not trace to the subject, or names another run) counts
too, since its tags can only lower a verdict. A latest line whose file is missing, holds other
bytes than recorded, is reached through a link, does not validate, or on which a predicate
fails is a `TimelineError`, a predicate error (8.3 step 0): deleting or editing a timeline
never removes a conflict. A ledger that cannot be read is one too (fails closed).

The same holds, since M6-06 (ADR-0028 Q2 (b) and Q3 (b)), for every latest `irr.intake/1`
output, read at every `/result/files/<i>` (the conflict-side `C2PA_AI` and `META_AI`, and
`C2PA_AI_EDIT`, which withholds `AUTHENTIC`), and every latest `irr.aigen/1` output, read at
every `/result/pictures/<i>/watermarks/<j>` (`WATERMARK_AI`): an AI declaration or watermark
of any subject file conflicts with a capture of another, and citing a fallback reading of a
file never hides what an exiftool reading of it shows. Every subject file must be in a latest
intake output that validates (ADR-0028 Q3 (b) 1; since M6-09 also in a run that holds no intake
output at all): one that is not is a `TimelineError` named by the file. A record counts only
when the intake predicate reads it (the file among the envelope's inputs, measured with the
installed trust list and rule tables): one it ignores shows no tags, so it measures nothing.

Since M7-05 the same reading gives what the AI corroboration and 8.3 step 5 need: every origin
a `NEAR_LIMIT_HOLD` of a latest timeline removes, a held row's and its page's (ADR-0032 Q3), and
every copy row of a latest `irr.match/1` output that no latest timeline covers (ADR-0032 Q6:
it withholds `AUTHENTIC`); and a subject file read with no metadata extractor, or only without
exiftool while the run holds an exiftool reading of it, is not measured (ADR-0032 Q1, Q2).

This is a board rule over the run's ledger, outside the predicates (which see only the cited
file, I9). It adds no evidence, satisfies no gate and only lowers a verdict.
"""

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from irr_common.aigen_model import AigenResult
from irr_common.board_gates import GateTag, evaluate_uncited
from irr_common.board_rules import UNCITED_CONFLICT_TAGS, TimelineError, UncitedTag, UntimedCopy
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import InputRef, parse_any_envelope
from irr_common.firstseen_model import FirstseenResult
from irr_common.gates.firstseen import hold_origins, outage_only
from irr_common.gates.intake import read_files
from irr_common.intake_model import IntakeResult
from irr_common.match_model import CLASS_ORDER
from irr_common.outputs import LEDGER_PATH, OutputRecord, read_ledger, recorded_bytes
from irr_common.rundir import RunDir

__all__ = [
    "AIGEN_SCHEMA",
    "FIRSTSEEN_SCHEMA",
    "INTAKE_SCHEMA",
    "MATCH_SCHEMA",
    "RUN_SCHEMAS",
    "RunTimeline",
    "run_timeline_facts",
    "run_timeline_tags",
]

FIRSTSEEN_SCHEMA = "irr.firstseen/1"
INTAKE_SCHEMA = "irr.intake/1"
AIGEN_SCHEMA = "irr.aigen/1"
MATCH_SCHEMA = "irr.match/1"  # read for ADR-0032 Q6 only (copies no timeline covers)
# The schemas whose every latest output of the run the conflict check reads, in this order.
RUN_SCHEMAS = (FIRSTSEEN_SCHEMA, INTAKE_SCHEMA, AIGEN_SCHEMA)
# The conflict check needs no claim: the tags are read for this target, with no claim value.
_TARGET = "H:authentic"
_EARLIEST = "/result/earliest"
_REASON_MAX = 200


@dataclass(frozen=True)
class RunTimeline:
    """What `run_timeline_facts` reads from the run's latest timeline, intake, watermark and
    match outputs (see the module docstring), each sorted.

    `uncited`: conflict-side tags no item shows, lifted outage holds left out. `errors`: the
    outputs (and subject files) whose tags are unknown. `hold_origins`: every origin a
    `NEAR_LIMIT_HOLD` of a latest timeline removes from the AI corroboration, a held row's and
    its page's (ADR-0032 Q3), lifted holds left out. `untimed`: matched copies no latest
    timeline covers (ADR-0032 Q6). `lifted`: outage holds of an older latest timeline that a
    later one on the same match record answered (ADR-0032 Q7 (b')). `answered`: for each failed
    lookup so answered, `(timeline, candidate)` and the answering rows as `(later timeline,
    archived_at)`: B-100 reads those answers in place of the failed copy, so an answer that dates
    the copy before a time claim still withholds `AUTHENTIC` (M7-05 audit).
    """

    uncited: tuple[UncitedTag, ...] = ()
    errors: tuple[TimelineError, ...] = ()
    hold_origins: frozenset[str] = frozenset()
    untimed: tuple[UntimedCopy, ...] = ()
    lifted: tuple[UncitedTag, ...] = ()
    answered: tuple[tuple[tuple[str, str], tuple[tuple[str, str | None], ...]], ...] = ()


def run_timeline_tags(
    run: RunDir,
    shown: Set[tuple[str, str, str]],
    subject: Sequence[InputRef] = (),
) -> tuple[list[UncitedTag], list[TimelineError]]:
    """The conflict-side tags of every latest `irr.firstseen/1`, `irr.intake/1` and
    `irr.aigen/1` output of `run` that no item shows, and the outputs whose tags are unknown
    (`run_timeline_facts`, which also gives what the AI corroboration and 8.3 step 5 read)."""
    found = run_timeline_facts(run, shown, subject)
    return list(found.uncited), list(found.errors)


@dataclass
class _Timeline:
    """One latest timeline: its ledger position, match record, rows and tags by pointer."""

    path: str
    line: int
    match: tuple[str, str] | None
    result: FirstseenResult
    tags: dict[str, frozenset[GateTag]]


def run_timeline_facts(
    run: RunDir,
    shown: Set[tuple[str, str, str]],
    subject: Sequence[InputRef] = (),
) -> RunTimeline:
    """Read every latest `irr.firstseen/1`, `irr.intake/1`, `irr.aigen/1` and `irr.match/1`
    output of `run` (see the module docstring and `RunTimeline`). Each file of `subject` that no
    latest intake output measures is an error too, also in a run that holds no intake output at
    all (ADR-0028 Q3 (b) 1, M6-09: what its metadata and C2PA store declare is unknown); so is a
    path the ledger records more than one timeline at (ADR-0032 Q7: a superseded timeline can
    no longer be read).

    `shown` holds `(file, pointer, tag)` for every tag an item of the board shows (file as
    the item cites it, run-relative): those are in the conflict check already. Files are read,
    never written; the result depends only on the run's ledger, its files and the registered
    predicates. What it reads only lowers a verdict: an empty result does not mean the run's
    records show nothing, only that none of them withholds anything here.
    """
    try:
        records = read_ledger(run)
    except (BadInputError, RefusedError) as err:
        return RunTimeline(
            errors=(
                TimelineError(
                    file=LEDGER_PATH,
                    reason=f"the output ledger cannot be read ({err.message}), so the run's "
                    "timelines are unknown",
                ),
            )
        )
    latest = {record.path: record for record in records}
    line_of = {record.path: n for n, record in enumerate(records)}
    once: dict[str, str] = {}  # path -> the first watched schema recorded there
    timelines_at: dict[str, int] = {}
    for record in records:
        if record.schema_ in RUN_SCHEMAS:
            once.setdefault(record.path, record.schema_)
        if record.schema_ == FIRSTSEEN_SCHEMA:
            timelines_at[record.path] = timelines_at.get(record.path, 0) + 1
    errors: list[TimelineError] = [
        TimelineError(
            file=path,
            reason=f"a superseded timeline at {path} can no longer be read: start a new run",
        )
        for path, count in sorted(timelines_at.items())
        if count > 1  # ADR-0032 Q7: every timeline is kept, so this is a run of an older build
    ]
    found: list[UncitedTag] = []
    timelines: list[_Timeline] = []
    for record in sorted(latest.values(), key=lambda r: r.path):
        if record.schema_ not in RUN_SCHEMAS:
            if record.path in once:  # overwritten by another script's output
                schema = once[record.path]
                errors.append(
                    TimelineError(
                        file=record.path,
                        output_schema=schema,
                        reason=f"a recorded {schema} output replaced by an output of "
                        f"{record.schema_}: what the {_WHAT[schema]} showed is unknown",
                    )
                )
            continue
        read = _record_tags(run, record.path, record.schema_, recorded_bytes(run, record))
        if isinstance(read, str):
            errors.append(
                TimelineError(file=record.path, output_schema=record.schema_, reason=read)
            )
            continue
        document, result, by_pointer = read
        found.extend(
            UncitedTag(file=record.path, pointer=pointer, tag=tag)
            for pointer, tags in by_pointer.items()
            for tag in sorted(tags & UNCITED_CONFLICT_TAGS)
        )
        if isinstance(result, FirstseenResult):
            match = _match_input(document, latest)
            timelines.append(
                _Timeline(record.path, line_of[record.path], match, result, by_pointer)
            )
    lifted, answered = _lifted_holds(timelines)
    lifted_keys = {(u.file, u.pointer, u.tag) for u in lifted}
    uncited = {
        t
        for t in found
        if (t.file, t.pointer, t.tag) not in shown and (t.file, t.pointer, t.tag) not in lifted_keys
    }
    holds: set[str] = set()
    for timeline in timelines:
        for pointer, tags in timeline.tags.items():
            if (
                GateTag.NEAR_LIMIT_HOLD in tags
                and (timeline.path, pointer, GateTag.NEAR_LIMIT_HOLD) not in lifted_keys
            ):
                holds |= hold_origins(timeline.result, pointer)
    measured, extractors = _measured(run, latest)
    for ref in subject:  # ADR-0028 Q3 (b) 1: every subject file is measured (M6-09)
        reason = _unmeasured_reason(ref, measured, extractors)
        if reason is not None:
            errors.append(TimelineError(file=ref.path, output_schema=INTAKE_SCHEMA, reason=reason))
    return RunTimeline(
        uncited=tuple(sorted(uncited, key=lambda t: (t.file, _pointer_key(t.pointer), t.tag))),
        errors=tuple(sorted(errors, key=lambda e: (e.file, e.reason))),
        hold_origins=frozenset(holds),
        untimed=tuple(_untimed_copies(run, latest, timelines)),
        lifted=tuple(sorted(lifted, key=lambda t: (t.file, _pointer_key(t.pointer), t.tag))),
        answered=tuple(
            sorted((key, tuple(sorted(rows, key=str))) for key, rows in answered.items())
        ),
    )


_ANSWERED = frozenset({"found", "none", "digest_mismatch"})
_HOLDS = (GateTag.NEAR_LIMIT_HOLD, GateTag.TRACED_HOLD)


def _match_input(
    document: Mapping[str, Any], latest: Mapping[str, OutputRecord]
) -> tuple[str, str] | None:
    """The (path, sha256) of the `irr.match/1` record among a timeline's inputs, or None."""
    for ref in document.get("inputs", ()):
        record = latest.get(str(ref.get("path")))
        if record is not None and record.schema_ == MATCH_SCHEMA:
            return str(ref["path"]), str(ref["sha256"])
    return None


def _lifted_holds(
    timelines: Sequence[_Timeline],
) -> tuple[list[UncitedTag], dict[tuple[str, str], list[tuple[str, str | None]]]]:
    """ADR-0032 Q7 (b'): the outage holds (`gates.firstseen.outage_only`) of each latest
    timeline whose every failed lookup (`unavailable`) a later latest timeline (a later ledger
    line) on the same match record (equal sha256 of its `irr.match/1` input) answers (`found`,
    `none` or `digest_mismatch` for the same candidate ID); and those answered lookups with the
    answering rows' `(timeline, archived_at)`, as
    `(timeline, candidate)`. Every other tag of the older timeline stays."""
    lifted: list[UncitedTag] = []
    answered: dict[tuple[str, str], list[tuple[str, str | None]]] = {}
    for old in timelines:
        failed = [c.id for c in old.result.candidates if c.archive_status == "unavailable"]
        if old.match is None or not failed:
            continue
        later = [
            t for t in timelines if t.line > old.line and t.match is not None
            and t.match[1] == old.match[1]
        ]  # fmt: skip
        rows = [(t.path, c) for t in later for c in t.result.candidates
                if c.archive_status in _ANSWERED]  # fmt: skip
        if not all(any(c.id == cid for _, c in rows) for cid in failed):
            continue
        for cid in failed:
            answered[(old.path, cid)] = [(path, c.archived_at) for path, c in rows if c.id == cid]
        lifted.extend(
            UncitedTag(file=old.path, pointer=pointer, tag=tag)
            for pointer, tags in old.tags.items()
            for tag in _HOLDS
            if tag in tags and outage_only(old.result, pointer, tag)
        )
    return lifted, answered


def _copy_row(row: Mapping[str, Any]) -> bool:
    """A match row that is a copy for ADR-0032 Q6: a class above `different` in `match.py`'s
    order, or a flagged `different` row (rows near a limit count as copies here)."""
    cls = row.get("class")
    if cls == "different":
        return bool(row.get("near_threshold"))
    return cls in CLASS_ORDER and CLASS_ORDER.index(cls) < CLASS_ORDER.index("different")


def _untimed_copies(
    run: RunDir, latest: Mapping[str, OutputRecord], timelines: Sequence[_Timeline]
) -> list[UntimedCopy]:
    """ADR-0032 Q6: every copy row of a latest `irr.match/1` output that no latest timeline
    covers: one whose inputs name that match record (path and sha256) and whose rows include the
    candidate's ID. A match record that cannot be read as recorded or does not parse gives one
    unreadable entry (M7-05 audit: its copies are unknown, so it withholds `AUTHENTIC` too)."""
    covered: dict[tuple[str, str], set[str]] = {}
    for timeline in timelines:
        if timeline.match is not None:
            ids = {c.id for c in timeline.result.candidates}
            covered.setdefault(timeline.match, set()).update(ids)
    found: list[UntimedCopy] = []
    for record in sorted(latest.values(), key=lambda r: r.path):
        if record.schema_ != MATCH_SCHEMA:
            continue
        data = recorded_bytes(run, record)
        try:
            if data is None:
                raise BadInputError("missing or changed since it was recorded")
            rows = parse_any_envelope(data, record.path)["result"]["candidates"]
            copies = [str(r["id"]) for r in rows if _copy_row(r)]
        except (BadInputError, KeyError, TypeError, AttributeError):
            found.append(UntimedCopy(file=record.path, candidate="", readable=False))
            continue
        dated = covered.get((record.path, record.sha256), set())
        found.extend(UntimedCopy(file=record.path, candidate=i) for i in copies if i not in dated)
    return sorted(found, key=lambda c: (c.file, c.readable, c.candidate[1:].zfill(9)))


# ADR-0032 Q1, Q2: the remedies a run error names for a subject file no reading measures.
_UNMEASURED = (
    "no latest irr.intake/1 output of the run measures this subject file (one that lists it "
    "among its inputs, made with the installed trust list and rule tables): what its metadata "
    "and C2PA store show is unknown; run intake.py"
)
_NO_EXTRACTOR = (
    "no metadata extractor read this subject file (extractor none): install exiftool and run "
    "intake.py again"
)
_EXIFTOOL_EXISTS = (
    "an exiftool reading of this subject file exists in the run: run intake.py again with exiftool"
)
_FALLBACK = frozenset({"pillow", "none"})


def _unmeasured_reason(
    ref: InputRef,
    measured: Mapping[tuple[str, str], Set[str]],
    extractors: Mapping[str, Set[str]],
) -> str | None:
    """Why no latest intake output measures subject file `ref`, or None when one does.

    `measured` maps each (path, sha256) the intake predicate reads to the extractors of those
    readings; `extractors` maps each sha256 to the extractors of every latest intake output's
    file record of it, read or not (whatever tables it was made with). An `exiftool` reading
    measures. A `pillow` reading measures only while no latest output holds an `exiftool`
    reading of the same bytes (ADR-0032 Q2: citing a fallback never hides what exiftool
    showed). A `none` reading never measures (ADR-0032 Q1: nothing was read); a C2PA
    `read_error` alone does not change measuring.
    """
    found = measured.get((ref.path, ref.sha256), frozenset())
    if "exiftool" in found:
        return None
    exiftool_elsewhere = "exiftool" in extractors.get(ref.sha256, frozenset())
    if "pillow" in found and not exiftool_elsewhere:
        return None
    if found & _FALLBACK and exiftool_elsewhere:
        return _EXIFTOOL_EXISTS
    if "none" in found:
        return _NO_EXTRACTOR
    return _UNMEASURED


def _measured(
    run: RunDir, latest: Mapping[str, OutputRecord]
) -> tuple[dict[tuple[str, str], set[str]], dict[str, set[str]]]:
    """For every latest intake output of the run that reads as recorded and validates (the
    others are errors already): the (path, sha256) of each file whose record the intake
    predicate reads (`gates.intake.read_files`: the file among the envelope's inputs, measured
    with the installed tables; M6-09 audit), with the `metadata.extractor` of each such reading;
    and, by sha256, the extractor of every file record, read by the predicate or not (ADR-0032
    Q2: an exiftool reading counts whatever tables it was made with)."""
    found: dict[tuple[str, str], set[str]] = {}
    every: dict[str, set[str]] = {}
    for record in latest.values():
        if record.schema_ != INTAKE_SCHEMA:
            continue
        data = recorded_bytes(run, record)
        if data is None:
            continue
        try:
            document = parse_any_envelope(data, record.path)
            result = IntakeResult.model_validate(document["result"])
            inputs = list(document["inputs"])
            read = read_files(inputs, result.files, result.tools)
        except (BadInputError, ValidationError, KeyError, TypeError):
            continue
        for item in result.files:
            extractor = str(item.metadata.extractor)
            every.setdefault(item.sha256, set()).add(extractor)
            if (item.path, item.sha256) in read:
                found.setdefault((item.path, item.sha256), set()).add(extractor)
    return found, every


_WHAT = {FIRSTSEEN_SCHEMA: "timeline", INTAKE_SCHEMA: "intake record", AIGEN_SCHEMA: "record"}


def _pointer_key(pointer: str) -> tuple[int, ...]:
    if pointer == _EARLIEST:
        return (0,)
    return (1, *(int(part) for part in pointer.split("/") if part.isdigit()))


def _pointers(schema: str, result: object) -> list[str]:
    """Every pointer of a validated record that the conflict check reads."""
    if isinstance(result, FirstseenResult):
        return [_EARLIEST, *(f"/result/candidates/{i}" for i in range(len(result.candidates)))]
    if isinstance(result, IntakeResult):
        return [f"/result/files/{i}" for i in range(len(result.files))]
    if isinstance(result, AigenResult):
        return [
            f"/result/pictures/{i}/watermarks/{j}"
            for i, picture in enumerate(result.pictures)
            for j in range(len(picture.watermarks))
        ]
    return []  # pragma: no cover - every schema of RUN_SCHEMAS has a model


_MODELS: dict[str, type[FirstseenResult] | type[IntakeResult] | type[AigenResult]] = {
    FIRSTSEEN_SCHEMA: FirstseenResult,
    INTAKE_SCHEMA: IntakeResult,
    AIGEN_SCHEMA: AigenResult,
}


def _record_tags(
    run: RunDir, path: str, schema: str, data: bytes | None
) -> tuple[Mapping[str, Any], object, dict[str, frozenset[GateTag]]] | str:
    """The document, validated result and tags by pointer of one latest output of `schema`, or
    why its tags are unknown."""
    if data is None:
        return (
            "missing, changed since it was recorded, or reached through a link: what it shows "
            "is unknown"
        )
    try:
        document = parse_any_envelope(data, path)
        if document["schema"] != schema:
            raise BadInputError(f"its schema is {document['schema']}, not {schema}")
        result = _MODELS[schema].model_validate(document["result"])
    except (BadInputError, ValidationError, KeyError, TypeError) as err:
        reason = err.message if isinstance(err, BadInputError) else type(err).__name__
        if len(reason) > _REASON_MAX:  # parser text may quote the record's own values
            reason = reason[: _REASON_MAX - 3] + "..."
        return f"the record does not validate ({reason}): what it shows is unknown"
    by_pointer: dict[str, frozenset[GateTag]] = {}
    for pointer in _pointers(schema, result):
        evaluation = evaluate_uncited(document, path, pointer, _TARGET)
        if evaluation.warnings:
            return "; ".join(evaluation.warnings)
        by_pointer[pointer] = frozenset(evaluation.tags)
    return document, result, by_pointer
