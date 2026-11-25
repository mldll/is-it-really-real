"""Persistence of the evidence board: `board.json` in the run directory.

The board is stored as an output envelope (`irr.board/1`) whose `result` is the `Board`, so it
carries the same provenance fields as every other output. Every save increments the board's
`revision`; a save is refused when the file changed since the caller loaded it.
"""

import hashlib
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import irr_common
from irr_common import envelope
from irr_common.board_model import (
    BOARD_FILE,
    Board,
    EvidenceId,
    Mode,
    RecordedSetting,
    Withdrawal,
    next_id,
)
from irr_common.cli import BadInputError
from irr_common.envelope import (
    Envelope,
    InputRef,
    check_run_relative_path,
    parse_json_bytes,
    write_envelope,
)
from irr_common.hashing import sha256_file
from irr_common.rundir import RunDir

BOARD_SCHEMA = "irr.board/1"
BOARD_TOOL = "board"
# The board's records in the output ledger (B-226, ADR-0030 section 8): never evidence
# (`outputs.BOARD_SCHEMA_PREFIXES`).
INIT_FILE = "board/init.json"
INIT_SCHEMA = "irr.board-init/1"
WITHDRAW_SCHEMA = "irr.board-withdraw/1"

# next_id is re-exported: the M1-01 interface places it here, the model defines it.
__all__ = [
    "BOARD_FILE",
    "BOARD_SCHEMA",
    "INIT_FILE",
    "INIT_SCHEMA",
    "WITHDRAW_SCHEMA",
    "InitRecord",
    "WithdrawRecord",
    "board_path",
    "load_board",
    "load_board_envelope",
    "load_board_snapshot",
    "next_id",
    "run_setting",
    "save_board",
    "subject_file",
    "withdraw_file",
    "write_board_record",
]


def board_path(run: RunDir) -> Path:
    """Return the path of `board.json`, refusing a symlink (BadInputError) or a path outside."""
    if (run.path / BOARD_FILE).is_symlink():
        raise BadInputError(
            f"{BOARD_FILE} must be a regular file, not a symlink: {run.path / BOARD_FILE}"
        )
    return run.resolve_inside(BOARD_FILE)


def load_board_snapshot(run: RunDir) -> tuple[Envelope[Board], str]:
    """Read and validate `board.json` of `run`; return the envelope and the sha256 of the exact
    bytes that were parsed (for outputs that record the board as an input). See `load_board`.
    """
    path = board_path(run)
    if not path.exists():
        raise BadInputError(
            f"no board in run {run.path}",
            hint="create one with `board.py init --run DIR --subject PATH --context TEXT`",
        )
    try:
        data = path.read_bytes()
    except OSError as err:
        raise BadInputError(f"{path}: cannot read file: {err.strerror or err}") from err
    try:
        doc = Envelope[Board].model_validate(parse_json_bytes(data, str(path)))
    except ValidationError as err:
        if _before_cited_schema(err):
            raise BadInputError(
                f"{path}: board from an older skill version; start a new run",
                hint="evidence items lack cited_schema (ADR-0011); a run uses one skill version",
            ) from err
        raise BadInputError(f"{path}: invalid envelope: {err}") from err
    if doc.schema_ != BOARD_SCHEMA:
        raise BadInputError(f"{path}: schema is {doc.schema_!r}, expected {BOARD_SCHEMA!r}")
    board = doc.result
    if doc.tool != BOARD_TOOL or doc.inputs != board.subject.files:
        raise BadInputError(f"{path}: envelope does not match the board (tool or inputs)")
    if doc.run_id != run.run_id or board.run_id != run.run_id:
        raise BadInputError(f"{path}: board belongs to another run, not {run.run_id}")
    if board.revision < 1:
        raise BadInputError(f"{path}: invalid revision {board.revision}; saved boards start at 1")
    return doc, hashlib.sha256(data).hexdigest()


def _before_cited_schema(err: ValidationError) -> bool:
    """Whether a board failed validation because evidence items lack `cited_schema` (ADR-0011):
    it was written by an earlier skill version."""
    return any(e["type"] == "missing" and e["loc"][-1:] == ("cited_schema",) for e in err.errors())


def load_board_envelope(run: RunDir) -> Envelope[Board]:
    """Read and validate `board.json` of `run` as a whole envelope; see `load_board`."""
    return load_board_snapshot(run)[0]


def load_board(run: RunDir) -> Board:
    """Read and validate the board of `run`.

    Raises BadInputError (exit 2) if `board.json` is missing, a symlink, not a valid
    `irr.board/1` envelope, belongs to another run, or was never saved (revision < 1). A board
    that loads is well-formed; whether its cited files are unchanged is `board.py check`'s job.
    """
    return load_board_envelope(run).result


def _revision_on_disk(run: RunDir) -> int:
    path = board_path(run)
    return load_board(run).revision if path.exists() else 0


def save_board(run: RunDir, board: Board, *, expected_revision: int) -> Board:
    """Write `board` as revision `expected_revision + 1` and return the saved board.

    `expected_revision` is the revision the caller loaded (0 for a new board). If the file on
    disk has another revision (another process saved in between, or there is no board yet,
    or one already exists for a new board), BadInputError (exit 2) is raised and nothing is
    written. The write is atomic. The check and the write are not one locked step: two
    writers racing within the same moment can still both pass the check; the last one wins.
    """
    if board.run_id != run.run_id:
        raise BadInputError(f"board belongs to run {board.run_id}, not {run.run_id}")
    on_disk = _revision_on_disk(run)
    if on_disk != expected_revision:
        if expected_revision == 0:
            raise BadInputError(f"a board already exists in {run.path} (revision {on_disk})")
        raise BadInputError(
            f"board changed since it was loaded: revision {on_disk} on disk, "
            f"expected {expected_revision}",
            hint="reload the board and repeat the command",
        )
    saved = board.model_copy(update={"revision": expected_revision + 1})
    doc = Envelope[Board](
        schema_=BOARD_SCHEMA,
        tool=BOARD_TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=list(saved.subject.files),
        params={},
        warnings=[],
        result=saved,
    )
    try:
        # Encoding happens before any file is created, so a failure writes nothing.
        write_envelope(board_path(run), doc)
    except UnicodeEncodeError as err:
        raise BadInputError("board contains text that is not valid Unicode") from err
    return saved


def subject_file(run: RunDir, path: str) -> InputRef:
    """Return the board's reference for the subject file at run-relative `path` (`input/NAME`).

    Raises BadInputError (exit 2) when `path` is not a run-relative path under `input/`, names no
    subject file of the board, is not a regular file, or no longer has the sha256 recorded at
    `board.py init`; PathOutsideRunError (exit 4) when it resolves outside the run (a symlink).
    A match says the file is the copy the run was started with, not that its content is genuine.
    """
    try:
        check_run_relative_path(path)
    except ValueError as err:
        raise BadInputError(f"invalid file path {path!r}: {err}") from err
    if not path.startswith("input/"):
        raise BadInputError(
            f"not a file under input/: {path}",
            hint="pass a subject copy as input/NAME (see `board.py show`)",
        )
    ref = next((item for item in load_board(run).subject.files if item.path == path), None)
    if ref is None:
        raise BadInputError(
            f"not a subject file of the board: {path}",
            hint="subject files are added by `board.py init`; see `board.py show`",
        )
    resolved = run.resolve_inside(path)
    if not resolved.is_file():
        raise BadInputError(f"subject file is missing or not a regular file: {path}")
    if sha256_file(resolved) != ref.sha256:
        raise BadInputError(
            f"subject file changed since board.py init: {path}",
            hint="start a new run with the file to check",
        )
    return ref


def run_setting(run: RunDir, name: str) -> RecordedSetting:
    """Return setting `name` as the run recorded it at `board.py init` (value and source).

    Scripts read a run's settings only here, never the settings files or variables again, so
    a change to them after `init` does not change the run (ADR-0027 section 7). Raises
    BadInputError (exit 2) when the board does not load; a KeyError for an unknown name is a
    bug. The value chooses presentation or procedure; it says nothing about the verdict.
    """
    return load_board(run).settings[name]


class InitRecord(BaseModel):
    """The `result` of `board/init.json` (`irr.board-init/1`): the board's mode and settings as
    `board.py init` recorded them (B-226). `report.py` compares them with `board.json`, so a
    hand edit of the recorded settings is caught; a forged ledger line is not (EVIDENCE-RULES
    section 4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Mode
    settings: dict[str, RecordedSetting]


class WithdrawRecord(BaseModel):
    """The `result` of `board/withdraw-E<n>.json` (`irr.board-withdraw/1`): which item
    `board.py evidence withdraw` withdrew, when and why, and the board revision it saved
    (ADR-0030 section 8). It records the agent's act, not that the item was wrong."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: EvidenceId
    withdrawn: Withdrawal
    board_revision: Annotated[int, Field(strict=True, ge=1)]


def withdraw_file(evidence_id: str) -> str:
    """The run-relative path of the withdraw record of `evidence_id`."""
    return f"board/withdraw-{evidence_id}.json"


def write_board_record(
    run: RunDir, path: str, schema: str, board: Board, result: "InitRecord | WithdrawRecord"
) -> InputRef:
    """Write one of the board's ledger records (`InitRecord`, `WithdrawRecord`) at `path`, with
    the subject files as inputs, and record it in the output ledger (`RunDir.write_output`)."""
    doc = Envelope[InitRecord | WithdrawRecord](
        schema_=schema,
        tool=BOARD_TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=list(board.subject.files),
        params={},
        warnings=[],
        result=result,
    )
    return run.write_output(path, doc)
