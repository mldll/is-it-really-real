"""Persistence of the evidence board: `board.json` in the run directory.

The board is stored as an output envelope (`irr.board/1`) whose `result` is the `Board`, so it
carries the same provenance fields as every other output. Every save increments the board's
`revision`; a save is refused when the file changed since the caller loaded it.
"""

import hashlib
from pathlib import Path

from pydantic import ValidationError

import irr_common
from irr_common import envelope
from irr_common.board_model import BOARD_FILE, Board, next_id
from irr_common.cli import BadInputError
from irr_common.envelope import Envelope, parse_json_bytes, write_envelope
from irr_common.rundir import RunDir

BOARD_SCHEMA = "irr.board/1"
BOARD_TOOL = "board"

# next_id is re-exported: the M1-01 interface places it here, the model defines it.
__all__ = [
    "BOARD_FILE",
    "BOARD_SCHEMA",
    "board_path",
    "load_board",
    "load_board_envelope",
    "load_board_snapshot",
    "next_id",
    "save_board",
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
