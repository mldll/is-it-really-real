"""The current verdict of a run, as the board's outputs require it (ADR-0027 section 3, B-034).

`board.py verdict` writes `report/verdict.json`; `evidence.py` (M6-03) and `report.py` (M6-02)
draw and render only from a verdict that is current. `current_verdict` re-runs `check_board`
and `derive_verdict` read-only (the functions `board.py verdict` uses) and compares them with
the stored file: the output ledger's latest line for `report/verdict.json` names these bytes as
`irr.verdict/1`, no violation, the same `result` and warnings, the same `inputs` as
`verdict_inputs` gives for the board now, and every `inputs` hash equal to its file's.
Anything else, a missing file included, is `StaleVerdictError` (exit 1, "run board.py verdict
first"), and the caller writes nothing. Nothing here writes `verdict.json`: one writer per file.

A current verdict says the stored file is what the rules derive from the board and the cited
files now, not that the evidence is right. Standard library and pydantic only (no Pillow).
"""

from dataclasses import dataclass

from pydantic import ValidationError

from irr_common import outputs
from irr_common.board_check import CheckIssue, CheckResult, check_board
from irr_common.board_model import Board, GateTag
from irr_common.board_rules import VerdictReport, derive_verdict
from irr_common.board_store import BOARD_FILE, load_board_snapshot
from irr_common.cli import BadInputError, ExitCode, IrrError
from irr_common.envelope import Envelope, InputRef, parse_json_bytes
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.rundir import RunDir

__all__ = [
    "STALE_HINT",
    "VERDICT_FILE",
    "VERDICT_SCHEMA",
    "CurrentVerdict",
    "StaleVerdictError",
    "current_verdict",
    "issue_text",
    "refuse_claims_mode",
    "verdict_inputs",
]

VERDICT_FILE = "report/verdict.json"
VERDICT_SCHEMA = "irr.verdict/1"
STALE_HINT = "run board.py verdict first"


class StaleVerdictError(IrrError):
    """`report/verdict.json` is missing, unreadable, or not what the board derives now (exit
    1): the board's outputs are made only from a current verdict."""

    default_code = ExitCode.CHECK_FAILED

    def __init__(self, why: str) -> None:
        super().__init__(f"{VERDICT_FILE} {why}: {STALE_HINT}", hint=STALE_HINT)


@dataclass(frozen=True)
class CurrentVerdict:
    """A verdict found current: the board and its sha256, the stored envelope, the reference
    of `verdict.json` (for the `inputs` of an output made from it), the check that passed and
    the gate tags it recomputed (by evidence ID)."""

    board: Board
    board_sha256: str
    verdict: Envelope[VerdictReport]
    ref: InputRef
    check: CheckResult
    tags: dict[str, frozenset[GateTag]]


def issue_text(issue: CheckIssue) -> str:
    """A check issue as a verdict envelope's warning: `CODE[ E<n>]: message`."""
    where = f" {issue.evidence_id}" if issue.evidence_id else ""
    return f"{issue.code}{where}: {issue.message}"


def verdict_inputs(board: Board, board_sha: str) -> list[InputRef]:
    """board.json and every cited file (evidence and merges) with its sha256, sorted by path.

    `board.py verdict` records these after `check` has verified the hashes against the files.
    """
    refs = {BOARD_FILE: board_sha}
    for file, sha256 in [
        *((e.file, e.file_sha256) for e in board.evidence),
        *((m.file, m.file_sha256) for m in board.merges),
    ]:
        refs.setdefault(file, sha256)
    return [InputRef(path=path, sha256=sha) for path, sha in sorted(refs.items())]


def _stored(run: RunDir) -> tuple[Envelope[VerdictReport], InputRef]:
    lexical = run.path / VERDICT_FILE
    if lexical.parent.is_symlink() or lexical.is_symlink():
        raise StaleVerdictError("is reached through a link")
    path = run.resolve_inside(VERDICT_FILE)  # exit 4 for a path that leads out of the run
    if not path.is_file():
        raise StaleVerdictError("is missing")
    try:
        data = path.read_bytes()
    except OSError as err:
        raise StaleVerdictError(f"cannot be read ({err.strerror or err})") from err
    try:
        doc = Envelope[VerdictReport].model_validate(parse_json_bytes(data, VERDICT_FILE))
    except (BadInputError, ValidationError) as err:
        raise StaleVerdictError("is not a verdict this skill version reads") from err
    if doc.schema_ != VERDICT_SCHEMA:
        raise StaleVerdictError(f"holds {doc.schema_}, not {VERDICT_SCHEMA}")
    if doc.run_id != run.run_id:
        raise StaleVerdictError(f"is the verdict of run {doc.run_id}")
    return doc, InputRef(path=VERDICT_FILE, sha256=sha256_bytes(data))


def _unchanged(run: RunDir, ref: InputRef) -> bool:
    try:
        path = run.resolve_inside(ref.path)
    except IrrError:
        return False
    return path.is_file() and sha256_file(path) == ref.sha256


def refuse_claims_mode(board: Board, why: str) -> None:
    """BadInputError (exit 2) for a claims-mode board (ADR-0036), for a reader of media-mode runs
    only: it checks a text and holds no picture. `why` says what the reader does not do. A media
    board passes."""
    if board.mode == "claims":
        raise BadInputError(
            f"this is a claims-mode run, which has no picture: {why}",
            hint="report.py --run <run> writes the report of a claims-mode run",
        )


def current_verdict(run: RunDir) -> CurrentVerdict:
    """The run's `report/verdict.json` when it is current (see the module docstring), else
    `StaleVerdictError` (exit 1), for a run of either mode (`CurrentVerdict.board.mode`; a
    reader of media runs only refuses the other, `refuse_claims_mode`). A board that cannot be
    read is BadInputError (exit 2), as for `board.py`."""
    load_board_snapshot(run)  # an unreadable board is exit 2 before a missing verdict is exit 1
    doc, ref = _stored(run)
    record = outputs.latest_records(run).get(VERDICT_FILE)
    if record is None or (record.sha256, record.schema_) != (ref.sha256, VERDICT_SCHEMA):
        raise StaleVerdictError("is not the file board.py verdict last recorded")
    snapshot, board_sha = load_board_snapshot(run)
    board = snapshot.result
    result, tags = check_board(board, run)
    if result.violations:
        raise StaleVerdictError(
            f"cannot be current: board.py check finds {len(result.violations)} violation(s)"
        )
    if doc.inputs != verdict_inputs(board, board_sha):
        raise StaleVerdictError("was derived from another board or other cited files")
    if any(not _unchanged(run, i) for i in doc.inputs):
        raise StaleVerdictError("names a file that has changed since")
    if doc.params.get("board_revision") != board.revision:
        raise StaleVerdictError(f"is not for board revision {board.revision}")
    if doc.warnings != [issue_text(w) for w in result.warnings]:
        raise StaleVerdictError("does not carry the warnings board.py check gives now")
    derived = derive_verdict(board, tags, result.predicate_errors, result.run_facts)
    if derived != doc.result:
        raise StaleVerdictError("differs from the verdict the board derives now")
    return CurrentVerdict(board, board_sha, doc, ref, result, dict(tags))
