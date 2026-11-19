"""Every latest timeline of the run in the conflict check (ADR-0025 section 7, B-183).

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

This is a board rule over the run's ledger, outside the predicates (which see only the cited
file, I9). It adds no evidence, satisfies no gate and only lowers a verdict. The timelines read
here are not added to the verdict envelope's `inputs` (the board and the cited files), as the
fetch outputs B-099 reads are not (M5-05).
"""

from collections.abc import Set

from pydantic import ValidationError

from irr_common.board_gates import evaluate_uncited
from irr_common.board_rules import UNCITED_CONFLICT_TAGS, TimelineError, UncitedTag
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import parse_any_envelope
from irr_common.firstseen_model import FirstseenResult
from irr_common.outputs import LEDGER_PATH, read_ledger, recorded_bytes
from irr_common.rundir import RunDir

__all__ = ["FIRSTSEEN_SCHEMA", "run_timeline_tags"]

FIRSTSEEN_SCHEMA = "irr.firstseen/1"
# The conflict check needs no claim: the tags are read for this target, with no claim value.
_TARGET = "H:authentic"
_EARLIEST = "/result/earliest"
_REASON_MAX = 200


def run_timeline_tags(
    run: RunDir, shown: Set[tuple[str, str, str]]
) -> tuple[list[UncitedTag], list[TimelineError]]:
    """The conflict-side tags of every latest `irr.firstseen/1` output of `run` that no item
    shows, and the outputs whose tags are unknown (see the module docstring), each sorted.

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
    once_timelines = {record.path for record in records if record.schema_ == FIRSTSEEN_SCHEMA}
    tags: set[UncitedTag] = set()
    errors: list[TimelineError] = []
    for record in sorted(latest.values(), key=lambda r: r.path):
        if record.schema_ != FIRSTSEEN_SCHEMA:
            if record.path in once_timelines:  # overwritten by another script's output
                errors.append(
                    TimelineError(
                        file=record.path,
                        reason=f"a recorded irr.firstseen/1 output replaced by an output of "
                        f"{record.schema_}: what the timeline showed is unknown",
                    )
                )
            continue
        found, error = _record_tags(run, record.path, recorded_bytes(run, record))
        if error is not None:
            errors.append(TimelineError(file=record.path, reason=error))
            continue
        tags.update(t for t in found if (t.file, t.pointer, t.tag) not in shown)
    ordered = sorted(tags, key=lambda t: (t.file, _pointer_key(t.pointer), t.tag))
    return ordered, errors


def _pointer_key(pointer: str) -> tuple[int, int]:
    if pointer == _EARLIEST:
        return (0, 0)
    return (1, int(pointer.rsplit("/", 1)[1]))


def _record_tags(run: RunDir, path: str, data: bytes | None) -> tuple[list[UncitedTag], str | None]:
    """The conflict-side tags of one latest firstseen output, or why they are unknown."""
    if data is None:
        return [], (
            "missing, changed since it was recorded, or reached through a link: what it shows "
            "is unknown"
        )
    try:
        document = parse_any_envelope(data, path)
        if document["schema"] != FIRSTSEEN_SCHEMA:
            raise BadInputError(f"its schema is {document['schema']}, not {FIRSTSEEN_SCHEMA}")
        result = FirstseenResult.model_validate(document["result"])
    except (BadInputError, ValidationError, KeyError, TypeError) as err:
        reason = err.message if isinstance(err, BadInputError) else type(err).__name__
        if len(reason) > _REASON_MAX:  # parser text may quote the record's own values
            reason = reason[: _REASON_MAX - 3] + "..."
        return [], f"the record does not validate ({reason}): what it shows is unknown"
    pointers = [_EARLIEST, *(f"/result/candidates/{i}" for i in range(len(result.candidates)))]
    found: list[UncitedTag] = []
    for pointer in pointers:
        evaluation = evaluate_uncited(document, path, pointer, _TARGET)
        if evaluation.warnings:
            return [], "; ".join(evaluation.warnings)
        found.extend(
            UncitedTag(file=path, pointer=pointer, tag=tag)
            for tag in sorted(evaluation.tags & UNCITED_CONFLICT_TAGS)
        )
    return found, None
