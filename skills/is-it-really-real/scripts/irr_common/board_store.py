"""Persistence of the evidence board: `board.json` in the run directory.

The board is stored as an output envelope (`irr.board/1`) whose `result` is the `Board`, so it
carries the same provenance fields as every other output. Every save increments the board's
`revision`; a save is refused when the file changed since the caller loaded it.
"""

import hashlib
from pathlib import Path
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    field_validator,
    model_serializer,
)

import irr_common
from irr_common import envelope
from irr_common.board_model import (
    BOARD_FILE,
    Board,
    ClaimsInput,
    Evidence,
    EvidenceId,
    Mode,
    RecordedSetting,
    Withdrawal,
    checked_settings,
    media_subject,
    next_id,
    withdraw_evidence,
)
from irr_common.cli import BadInputError, IrrError, RefusedError
from irr_common.envelope import (
    Envelope,
    InputRef,
    check_run_relative_path,
    parse_json_bytes,
    write_envelope,
)
from irr_common.hashing import sha256_file
from irr_common.outputs import latest_records, read_ledger, recorded_bytes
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
    "is_claims_run",
    "load_board",
    "load_board_envelope",
    "load_board_snapshot",
    "next_id",
    "run_setting",
    "save_board",
    "subject_file",
    "withdraw_file",
    "withdraw_recorded",
    "withdrawal_mismatches",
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
    if doc.tool != BOARD_TOOL or doc.inputs != board.subject_files:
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


def is_claims_run(run: RunDir) -> bool:
    """Whether the run checks a text (its board's mode is `claims`). False also when there is no
    board or it cannot be read, so a script then does what it does in a media run."""
    try:
        return load_board(run).mode == "claims"
    except IrrError:
        return False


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
        inputs=saved.subject_files,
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
    files = media_subject(load_board(run), "this script").files
    ref = next((item for item in files if item.path == path), None)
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
    section 4). A record without a later setting is filled as `board.json` is
    (`checked_settings`), so a run written before that setting still compares equal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Mode
    settings: dict[str, RecordedSetting]
    # M9-04: the claims-mode input as init wrote it (`check` compares the board's with it,
    # `board_input.input_problem`); absent in media mode, so a media record is written as before.
    input: ClaimsInput | None = None

    @field_validator("settings")
    @classmethod
    def _known_settings(cls, recorded: dict[str, RecordedSetting]) -> dict[str, RecordedSetting]:
        return checked_settings(recorded)

    @model_serializer(mode="wrap")
    def _without_input(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict) and data.get("input") is None:
            data.pop("input", None)
        return data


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


def withdrawal_mismatches(run: RunDir, board: Board) -> list[tuple[str | None, str]]:
    """Where `board.json`'s withdrawals and the run's ledger-recorded withdraw records
    (`board/withdraw-E<n>.json`) disagree, as `(evidence ID or None, message)` in ID order
    (ADR-0030 section 8; ADR-0032 Q11): a path the ledger records more than once (a withdrawal
    is final), a latest record that is not a withdraw record or names another item than its
    path, a withdrawn item without a latest record whose content (ID, time, reason) matches
    its withdrawal, and a record whose item is not withdrawn. `report.py` refuses to write on
    the first one, `board.py check` reports each as `WITHDRAWAL_UNRECORDED`, so all three
    commands answer alike. Empty says board.json and the ledger agree, not that the ledger
    was not forged (EVIDENCE-RULES section 4). Raises BadInputError or RefusedError when the
    ledger cannot be read (`outputs.read_ledger`)."""
    found: list[tuple[str | None, str]] = []
    lines: dict[str, int] = {}
    for line in read_ledger(run):
        if line.schema_ == WITHDRAW_SCHEMA:
            lines[line.path] = lines.get(line.path, 0) + 1
    found.extend(
        (None, f"the ledger records {path} {count} times: a withdrawal is final")
        for path, count in sorted(lines.items())
        if count > 1
    )
    recorded: dict[str, WithdrawRecord] = {}
    for path, record in sorted(latest_records(run).items()):
        if record.schema_ != WITHDRAW_SCHEMA:
            continue
        raw = recorded_bytes(run, record)
        try:
            doc = Envelope[WithdrawRecord].model_validate(parse_json_bytes(raw or b"", path))
        except BadInputError, ValidationError:
            found.append((None, f"{path} is not the withdraw record the ledger names"))
            continue
        if path != withdraw_file(doc.result.evidence_id):
            found.append((None, f"{path} names {doc.result.evidence_id}"))
            continue
        recorded[doc.result.evidence_id] = doc.result
    on_board = {e.id: e.withdrawn for e in board.evidence if e.withdrawn is not None}
    for eid in sorted({*recorded, *on_board}, key=lambda i: int(i[1:])):
        kept = recorded.get(eid)
        if kept is None:
            found.append((eid, f"{eid} is withdrawn on the board, but the run records no "
                          f"{withdraw_file(eid)}"))  # fmt: skip
        elif eid not in on_board:
            found.append((eid, f"the run records {withdraw_file(eid)}, but {eid} is not "
                          "withdrawn on the board"))  # fmt: skip
        elif on_board[eid] != kept.withdrawn:
            found.append((eid, f"{eid}: board.json's withdrawal differs from the recorded "
                          f"{withdraw_file(eid)}"))  # fmt: skip
    return found


def write_board_record(
    run: RunDir, path: str, schema: str, board: Board, result: InitRecord | WithdrawRecord
) -> InputRef:
    """Write one of the board's ledger records (`InitRecord`, `WithdrawRecord`) at `path`, with
    the subject files as inputs, and record it in the output ledger (`RunDir.write_output`)."""
    doc = Envelope[InitRecord | WithdrawRecord](
        schema_=schema,
        tool=BOARD_TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=board.subject_files,
        params={},
        warnings=[],
        result=result,
    )
    return run.write_output(path, doc)


def withdraw_recorded(run: RunDir, evidence_id: str, why: str, at: str) -> tuple[Board, Evidence]:
    """`board.py evidence withdraw`: mark `evidence_id` withdrawn (`withdraw_evidence`), save the
    board and record `board/withdraw-E<n>.json` in the output ledger (ADR-0030 section 8), so
    `check` and `report.py` find the two in agreement (ADR-0032 Q11). Returns the saved board
    and the withdrawn item.

    BadInputError (exit 2) for an ID that is not on the board, an item already withdrawn, an
    empty reason, or a withdrawal the ledger already records (a withdrawal is final, also when
    board.json lost it by hand); the record's refusals (`RunDir.check_replace`) come before the
    board changes, so a refused withdrawal changes nothing."""
    board = load_board(run)
    updated, item = withdraw_evidence(board, evidence_id, why, at)
    path = withdraw_file(item.id)
    if any(r.path == path for r in read_ledger(run)):
        raise BadInputError(
            f"{item.id} was already withdrawn: the ledger records {path}",
            hint="a withdrawal is final; board.json was edited by hand, so start a new run",
        )
    run.check_replace(run.output_path(path), WITHDRAW_SCHEMA)
    saved = save_board(run, updated, expected_revision=board.revision)
    withdrawal = item.withdrawn
    if withdrawal is None:  # pragma: no cover - withdraw_evidence always sets it
        raise RefusedError(f"{item.id} was not withdrawn")
    write_board_record(
        run,
        path,
        WITHDRAW_SCHEMA,
        saved,
        WithdrawRecord(evidence_id=item.id, withdrawn=withdrawal, board_revision=saved.revision),
    )
    return saved, item.model_copy(update={"withdrawn": withdrawal})
