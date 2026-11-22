"""Every latest timeline, intake and watermark record of the run in the conflict check
(ADR-0025 section 7, B-183; ADR-0028 Q2 and Q3).

At `check` and `verdict` time the board reads the latest ledger line of every recorded
`irr.firstseen/1` output of the run, cited or not, and evaluates its predicates (target
`H:authentic`, no claim value: the conflict check needs no claim) at `/result/earliest` and at
every `/result/candidates/<i>`. The conflict-side tags it shows there (`ORIGIN_AI`,
`LOCAL_EDIT`, `NEAR_LIMIT_HOLD`; `board_rules.UNCITED_CONFLICT_TAGS`) that no item of the board
shows at the same file and pointer are `UncitedTag`s: 8.1 step 1 reads them as if cited, so an
agent cannot hide a conflict by citing a record at another pointer or not at all.

Only the latest ledger line of each path counts (a record superseded by a newer firstseen
record at the same path lowers nothing; one replaced by another schema's output is a
`TimelineError`, since what it showed is then unknown). A record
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

This is a board rule over the run's ledger, outside the predicates (which see only the cited
file, I9). It adds no evidence, satisfies no gate and only lowers a verdict.
"""

from collections.abc import Mapping, Sequence, Set

from pydantic import ValidationError

from irr_common.aigen_model import AigenResult
from irr_common.board_gates import evaluate_uncited
from irr_common.board_rules import UNCITED_CONFLICT_TAGS, TimelineError, UncitedTag
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import InputRef, parse_any_envelope
from irr_common.firstseen_model import FirstseenResult
from irr_common.gates.intake import read_files
from irr_common.intake_model import IntakeResult
from irr_common.outputs import LEDGER_PATH, OutputRecord, read_ledger, recorded_bytes
from irr_common.rundir import RunDir

__all__ = ["AIGEN_SCHEMA", "FIRSTSEEN_SCHEMA", "INTAKE_SCHEMA", "RUN_SCHEMAS", "run_timeline_tags"]

FIRSTSEEN_SCHEMA = "irr.firstseen/1"
INTAKE_SCHEMA = "irr.intake/1"
AIGEN_SCHEMA = "irr.aigen/1"
# The schemas whose every latest output of the run the conflict check reads, in this order.
RUN_SCHEMAS = (FIRSTSEEN_SCHEMA, INTAKE_SCHEMA, AIGEN_SCHEMA)
# The conflict check needs no claim: the tags are read for this target, with no claim value.
_TARGET = "H:authentic"
_EARLIEST = "/result/earliest"
_REASON_MAX = 200


def run_timeline_tags(
    run: RunDir,
    shown: Set[tuple[str, str, str]],
    subject: Sequence[InputRef] = (),
) -> tuple[list[UncitedTag], list[TimelineError]]:
    """The conflict-side tags of every latest `irr.firstseen/1`, `irr.intake/1` and
    `irr.aigen/1` output of `run` that no item shows, and the outputs whose tags are unknown
    (see the module docstring), each sorted. Each file of `subject` that no latest intake output
    measures is an error too, also in a run that holds no intake output at all (ADR-0028
    Q3 (b) 1, M6-09: what its metadata and C2PA store declare is unknown).

    `shown` holds `(file, pointer, tag)` for every tag an item of the board shows (file as
    the item cites it, run-relative): those are in the conflict check already. Files are read,
    never written; the result depends only on the run's ledger, its files and the registered
    predicates.
    """
    try:
        records = read_ledger(run)
    except (BadInputError, RefusedError) as err:
        return [], [
            TimelineError(
                file=LEDGER_PATH,
                reason=f"the output ledger cannot be read ({err.message}), so the run's "
                "timelines are unknown",
            )
        ]
    latest = {record.path: record for record in records}
    once: dict[str, str] = {}  # path -> the first watched schema recorded there
    for record in records:
        if record.schema_ in RUN_SCHEMAS:
            once.setdefault(record.path, record.schema_)
    tags: set[UncitedTag] = set()
    errors: list[TimelineError] = []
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
        found, error = _record_tags(run, record.path, record.schema_, recorded_bytes(run, record))
        if error is not None:
            errors.append(
                TimelineError(file=record.path, output_schema=record.schema_, reason=error)
            )
            continue
        tags.update(t for t in found if (t.file, t.pointer, t.tag) not in shown)
    measured = _measured(run, latest)
    for ref in subject:  # ADR-0028 Q3 (b) 1: every subject file is measured (M6-09)
        if (ref.path, ref.sha256) not in measured:
            errors.append(
                TimelineError(
                    file=ref.path,
                    output_schema=INTAKE_SCHEMA,
                    reason="no latest irr.intake/1 output of the run measures this subject "
                    "file (one that lists it among its inputs, made with the installed trust "
                    "list and rule tables): what its metadata and C2PA store show is unknown; "
                    "run intake.py",
                )
            )
    ordered = sorted(tags, key=lambda t: (t.file, _pointer_key(t.pointer), t.tag))
    return ordered, sorted(errors, key=lambda e: (e.file, e.reason))


def _measured(run: RunDir, latest: Mapping[str, OutputRecord]) -> set[tuple[str, str]]:
    """The (path, sha256) of every file a latest intake output of the run measures: one that
    reads as recorded and validates (the others are errors already), and whose record of the
    file the intake predicate reads (`gates.intake.read_files`: the file among the envelope's
    inputs, measured with the installed tables; M6-09 audit)."""
    found: set[tuple[str, str]] = set()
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
            found.update(read_files(inputs, result.files, result.tools))
        except (BadInputError, ValidationError, KeyError, TypeError):
            continue
    return found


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
) -> tuple[list[UncitedTag], str | None]:
    """The conflict-side tags of one latest output of `schema`, or why they are unknown."""
    if data is None:
        return [], (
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
        return [], f"the record does not validate ({reason}): what it shows is unknown"
    found: list[UncitedTag] = []
    for pointer in _pointers(schema, result):
        evaluation = evaluate_uncited(document, path, pointer, _TARGET)
        if evaluation.warnings:
            return [], "; ".join(evaluation.warnings)
        found.extend(
            UncitedTag(file=path, pointer=pointer, tag=tag)
            for tag in sorted(evaluation.tags & UNCITED_CONFLICT_TAGS)
        )
    return found, None
