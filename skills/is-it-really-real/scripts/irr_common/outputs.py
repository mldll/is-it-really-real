"""The output ledger: which files in a run were written by a script (ADR-0011).

`RunDir.write_output` writes an envelope and then appends one line to `<run>/.irr/outputs.jsonl`
with the file's path, sha256, schema, tool and tool version. The board uses the ledger to tell
outputs a script wrote from files that merely look like envelopes (a hand-written file, a copy
from another run, an edited output), and to follow an output's `inputs` back to the subject.

`fetched_file` finds the recorded `irr.fetch/1` output item that lists a file the run kept
from a server (ADR-0015 section 1), which is where the board takes that file's origin from.

The ledger is a plain file in the run: it catches accidental edits and files injected into the
run, not an agent that appends forged lines on purpose.
"""

import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import (
    FETCH_SCHEMA,
    SCHEMA_RE,
    InputRef,
    RunRelativePath,
    Sha256Hex,
    parse_any_envelope,
    parse_json_bytes,
)
from irr_common.parse_memory import ParseMemory
from irr_common.textnorm import MAX_TEXT_BYTES

if TYPE_CHECKING:  # rundir imports this module for write_output
    from irr_common.fetch_model import CandidateRef, FetchedFile
    from irr_common.rundir import RunDir

__all__ = [
    "BOARD_SCHEMA_PREFIXES",
    "FETCH_SCHEMA",
    "LEDGER_DIR",
    "LEDGER_PATH",
    "MAX_LEDGER_BYTES",
    "UNRECORDED_URL",
    "FetchOutput",
    "FetchedFileRef",
    "ListedItem",
    "OutputRecord",
    "append_record",
    "fetched_file",
    "input_text",
    "latest_records",
    "ledger_file",
    "parse_fetch_output",
    "read_ledger",
    "recorded_bytes",
    "recorded_fetch_results",
    "recorded_output",
    "traces_to_subject",
]

LEDGER_DIR = ".irr"
LEDGER_PATH = f"{LEDGER_DIR}/outputs.jsonl"
MAX_LEDGER_BYTES = 16 * 1024 * 1024
# The board's own outputs are never evidence (ADR-0011 decision 2, backlog B-036).
BOARD_SCHEMA_PREFIXES = (
    "irr.board/", "irr.verdict/", "irr.check/", "irr.rank/", "irr.evidence/", "irr.report/",
    "irr.board-init/", "irr.board-withdraw/",
)  # fmt: skip


class OutputRecord(BaseModel):
    """One ledger line: a script wrote these bytes (`sha256`) to `path` with this schema.

    A record says which script wrote a file, not that the file still has those bytes (see
    `recorded_output`) or that its result is correct.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    schema_: str = Field(alias="schema", pattern=SCHEMA_RE)
    tool: str = Field(min_length=1)
    tool_version: str = Field(min_length=1)


def sha256_bytes(data: bytes) -> str:
    # Module-level so tests can make a hash cycle, which real sha256 values cannot form.
    return hashlib.sha256(data).hexdigest()


def ledger_file(run: RunDir) -> Path:
    """Return the ledger path, refusing (exit 4) a ledger reached through a link.

    `RunDir.write_output` calls it before writing, so a refused ledger leaves no output behind.

    A symlink or junction for `.irr/` or the ledger, or a ledger with hard links, could send
    appends into another file of the run (an output, `board.json`).
    """
    for rel in (LEDGER_DIR, LEDGER_PATH):
        if (run.path / rel).is_symlink():
            raise RefusedError(
                f"{rel} must not be a symlink: {run.path / rel}",
                hint="the output ledger is a plain file in the run; remove the link",
            )
    path = run.resolve_inside(LEDGER_PATH)
    if path != run.path / LEDGER_DIR / "outputs.jsonl":  # a junction on Windows
        raise RefusedError(f"{LEDGER_PATH} resolves to another file: {path}")
    try:
        links = path.stat().st_nlink
    except FileNotFoundError:
        return path
    except OSError as err:
        raise BadInputError(f"cannot read {LEDGER_PATH}: {err.strerror or err}") from err
    if links != 1:
        raise RefusedError(
            f"{LEDGER_PATH} has {links} hard links: {path}",
            hint="the output ledger is a plain file in the run; remove the other links",
        )
    return path


def append_record(run: RunDir, record: OutputRecord) -> None:
    """Append `record` to the ledger as one canonical JSON line, creating `.irr/` if needed.

    The line is written with a single `write` call in append mode. Raises BadInputError (exit 2)
    if the ledger cannot be written. This does not lock: concurrent writers are not supported
    (backlog B-021).
    """
    path = ledger_file(run)
    data = record.model_dump(mode="json", by_alias=True)
    line = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    try:
        path.parent.mkdir(exist_ok=True)
        with path.open("ab") as handle:
            handle.write(line.encode("utf-8"))
    except OSError as err:
        raise BadInputError(
            f"cannot record output in {LEDGER_PATH}: {err.strerror or err}"
        ) from err


# The parsed ledgers read last (M11-04): the largest allowed ledger always fits.
_LEDGERS: ParseMemory[tuple[OutputRecord, ...]] = ParseMemory(MAX_LEDGER_BYTES)


def _parse_ledger(data: bytes) -> tuple[OutputRecord, ...]:
    """The records of a ledger's bytes, or BadInputError as `read_ledger` states."""
    lines = data.split(b"\n")
    if lines[-1]:
        raise BadInputError(f"{LEDGER_PATH} line {len(lines)}: not terminated by a newline")
    records: list[OutputRecord] = []
    for number, line in enumerate(lines[:-1], start=1):
        source = f"{LEDGER_PATH} line {number}"
        try:
            records.append(OutputRecord.model_validate(parse_json_bytes(line, source)))
        except ValidationError as err:
            raise BadInputError(f"{source}: invalid output record: {err}") from err
    return tuple(records)


def read_ledger(run: RunDir) -> list[OutputRecord]:
    """Return every ledger record in file order; a missing ledger is an empty list.

    Raises BadInputError (exit 2) naming a line that is not a valid record (a last line without
    its newline, the trace of an interrupted write, is reported first) and RefusedError (exit 4)
    for a ledger over `MAX_LEDGER_BYTES` or one reached through a link (`ledger_file`). A valid
    ledger says which outputs were recorded, not that the files still match (`recorded_output`).
    The file is read each time; the same bytes are parsed once per process (M11-04).
    """
    path = ledger_file(run)
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return []
    except OSError as err:
        raise BadInputError(f"cannot read {LEDGER_PATH}: {err.strerror or err}") from err
    if size > MAX_LEDGER_BYTES:
        raise RefusedError(f"{LEDGER_PATH} is over the {MAX_LEDGER_BYTES}-byte limit")
    try:
        data = path.read_bytes()
    except OSError as err:
        raise BadInputError(f"cannot read {LEDGER_PATH}: {err.strerror or err}") from err
    if len(data) > MAX_LEDGER_BYTES:  # grew between stat and read
        raise RefusedError(f"{LEDGER_PATH} is over the {MAX_LEDGER_BYTES}-byte limit")
    records = _LEDGERS.get(data)
    if records is None:
        records = _parse_ledger(data)
        _LEDGERS.put(data, records)
    return list(records)


def latest_records(run: RunDir) -> dict[str, OutputRecord]:
    """Return the last ledger record for each recorded path (the one that counts)."""
    return {record.path: record for record in read_ledger(run)}


def _recorded(
    latest: dict[str, OutputRecord], path: str, sha256: str, schema: str
) -> OutputRecord | None:
    record = latest.get(path)
    if record is None or record.sha256 != sha256 or record.schema_ != schema:
        return None
    if schema.startswith(BOARD_SCHEMA_PREFIXES):
        return None
    return record


def recorded_output(run: RunDir, path: str, sha256: str, schema: str) -> OutputRecord | None:
    """Return the latest record for `path` if it names these bytes and this schema, else None.

    `sha256` and `schema` are those of the file as it is now; the caller hashes and parses it.
    The board's own schemas (`BOARD_SCHEMA_PREFIXES`) are never recorded outputs. A record means
    a script wrote the file, not that the file traces to the subject (`traces_to_subject`).
    """
    return _recorded(latest_records(run), path, sha256, schema)


def _is_link(path: Path) -> bool:
    isjunction = getattr(os.path, "isjunction", None)  # Python 3.12+
    return path.is_symlink() or bool(isjunction is not None and isjunction(path))


def _read_envelope_bytes(run: RunDir, path: str) -> bytes | None:
    """The bytes at `path` in the run, or None if they cannot be a traced envelope.

    Like a cited file on the board, the file must be reached without any symlink or junction
    (checked per path component, before anything is resolved), have one hard link, and be at
    most `MAX_TEXT_BYTES`.
    """
    try:
        current = run.path
        for part in path.split("/"):
            current = current / part
            if _is_link(current):
                return None
        resolved = run.resolve_inside(path)
        if resolved != current or not resolved.is_file():
            return None
        info = resolved.stat()
        if info.st_nlink != 1 or info.st_size > MAX_TEXT_BYTES:
            return None
        return resolved.read_bytes()
    except OSError, BadInputError, RefusedError:
        return None


def recorded_bytes(run: RunDir, record: OutputRecord) -> bytes | None:
    """The current bytes of the output `record` names, or None when they cannot be read as
    recorded: missing, reached through a symlink or junction, with another hard link, over
    `MAX_TEXT_BYTES`, or other bytes than the record's sha256. None says what the output held is
    unknown, never that it held nothing."""
    data = _read_envelope_bytes(run, record.path)
    if data is None or sha256_bytes(data) != record.sha256:
        return None
    return data


def input_text(run: RunDir, ref: InputRef) -> str | None:
    """The checked text of a claims run (`board.input.text`), read as a recorded output is, or
    None when the file is missing, linked, changed or not UTF-8 (`check` reports it)."""
    data = _read_envelope_bytes(run, ref.path)
    if data is None or sha256_bytes(data) != ref.sha256:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def traces_to_subject(
    run: RunDir,
    path: str,
    sha256: str,
    subject: Sequence[InputRef],
    *,
    max_depth: int = 16,
) -> bool:
    """Return True if the envelope at `path` lists a subject file among its `inputs`, directly
    or through recorded outputs (ADR-0011 decision 3), within `max_depth` levels.

    The file at `path` counts as level 1. It and every intermediate output must be a recorded output
    (`recorded_output`: latest ledger line, same bytes and schema, not a board schema), reached
    without links like a cited file. A subject input matches on path and sha256. Cycles, missing or
    changed files, and chains longer than `max_depth` give False; a malformed ledger raises as
    `read_ledger` does. It says where an output's inputs came from, not that any result is correct.
    """
    latest = latest_records(run)
    wanted = {(ref.path, ref.sha256) for ref in subject}
    # Shallowest level each file was expanded at: a file seen again at the same or a deeper
    # level cannot reach the subject within fewer levels, so it is skipped (cycles included).
    expanded: dict[tuple[str, str], int] = {}

    def visit(ref: InputRef, level: int) -> bool:
        key = (ref.path, ref.sha256)
        if level > max_depth or expanded.get(key, max_depth + 1) <= level:
            return False
        expanded[key] = level
        data = _read_envelope_bytes(run, ref.path)
        if data is None or sha256_bytes(data) != ref.sha256:
            return False
        try:
            doc = parse_any_envelope(data, ref.path)
        except BadInputError:
            return False
        if _recorded(latest, ref.path, ref.sha256, doc["schema"]) is None:
            return False
        inputs = [InputRef.model_validate(item) for item in doc["inputs"]]
        if any((item.path, item.sha256) in wanted for item in inputs):
            return True
        return any(visit(item, level + 1) for item in inputs)

    try:
        start = InputRef(path=path, sha256=sha256)
    except ValidationError:
        return False
    return visit(start, 1)


# What `fetch.py` records for a requested URL or redirect hop longer than MAX_URL_CHARS: no part
# of it can be compared, so a `read` quote of that fetch is refused (READ_URL_UNRECORDED,
# ADR-0028 Q7, B-199).
UNRECORDED_URL = "(URL too long)"


class FetchedFileRef(BaseModel):
    """The fetch item that lists a fetched file: the `irr.fetch/1` output (`fetch_path`,
    `fetch_sha256`), the item's pointer in it and its final URL. It says which server returned
    the bytes, not that what they state is true."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fetch_path: RunRelativePath
    fetch_sha256: Sha256Hex
    pointer: str
    final_url: str
    requested_urls: tuple[str, ...] = ()  # of every item listing the file (B-089)
    redirects: tuple[str, ...] = ()  # every redirect hop of those items (M5-06), sorted


@dataclass(frozen=True, slots=True)
class ListedItem:
    """What the board's rules read of one `fetch_model.FetchItem`, in a form nobody can change
    (its lists are tuples or counts). The fields mean what the item's fields mean."""

    requested_url: str
    final_url: str | None
    outcome: str
    kind: str | None
    requested_as: str | None
    page_origin_basis: str | None
    body: FetchedFile | None
    text: FetchedFile | None
    candidate: CandidateRef | None
    redirects: tuple[str, ...]
    review_count: int  # of `claim_reviews`


@dataclass(frozen=True, slots=True)
class FetchOutput:
    """An envelope whose result validates as `FetchResult`: its schema, its run and its items.
    It says how the bytes parse; whether the run's ledger records them is the caller's check."""

    schema: str
    run_id: str | None
    items: tuple[ListedItem, ...]


# The fetch outputs parsed last (M11-04), up to 64 MiB of files.
_FETCH_OUTPUTS: ParseMemory[FetchOutput] = ParseMemory(64 * 1024 * 1024)


def parse_fetch_output(data: bytes, source: str) -> FetchOutput:
    """The envelope `data` with a result that validates as `FetchResult`; `source` names the
    bytes in errors. Raises BadInputError for no valid envelope and pydantic's ValidationError
    for another result. The schema and run ID are returned, not checked. The same bytes are
    parsed once per process."""
    known = _FETCH_OUTPUTS.get(data)
    if known is not None:
        return known
    from irr_common.fetch_model import FetchResult  # pydantic only; kept out of every script

    doc = parse_any_envelope(data, source)
    result = FetchResult.model_validate(doc["result"])
    output = FetchOutput(
        schema=doc["schema"],
        run_id=doc["run_id"],
        items=tuple(
            ListedItem(
                requested_url=item.requested_url,
                final_url=item.final_url,
                outcome=item.outcome,
                kind=item.kind,
                requested_as=item.requested_as,
                page_origin_basis=item.page_origin_basis,
                body=item.body,
                text=item.text,
                candidate=item.candidate,
                redirects=tuple(item.redirects),
                review_count=len(item.claim_reviews),
            )
            for item in result.items
        ),
    )
    _FETCH_OUTPUTS.put(data, output)
    return output


def recorded_fetch_results(run: RunDir) -> list[tuple[OutputRecord, FetchOutput]]:
    """Every recorded `irr.fetch/1` output of this run (latest ledger line per path, current
    bytes, this run's ID, a result that validates), with its items, in path order.
    Outputs that do not meet this are skipped: they list nothing."""
    found: list[tuple[OutputRecord, FetchOutput]] = []
    for record in sorted(latest_records(run).values(), key=lambda r: r.path):
        if record.schema_ != FETCH_SCHEMA:
            continue
        data = _read_envelope_bytes(run, record.path)
        if data is None or sha256_bytes(data) != record.sha256:
            continue
        try:
            output = parse_fetch_output(data, record.path)
        except BadInputError, ValidationError:
            continue
        if output.schema != FETCH_SCHEMA or output.run_id != run.run_id:
            continue
        found.append((record, output))
    return found


def fetched_file(run: RunDir, path: str, sha256: str) -> FetchedFileRef | None:
    """The fetch item listing the file at run-relative `path` with bytes `sha256`, or None when
    no recorded `irr.fetch/1` output of this run lists it (ADR-0015 section 1).

    Only the latest ledger line of each path counts, with the output's current bytes, its
    schema, this run's ID and a result that validates as `FetchResult` (anything else lists
    nothing). An item lists a file as its `body` or `text`, by path and sha256, and only with a
    final URL. File names include the final URL (M3-02), so every item listing one file shares
    its final URL; items listing it with different final URLs make the fetch outputs malformed:
    BadInputError (exit 2). A malformed ledger raises as `read_ledger` does.
    """
    matches: list[FetchedFileRef] = []
    for record, result in recorded_fetch_results(run):
        for index, item in enumerate(result.items):
            for listed in (item.body, item.text):
                if listed is None or listed.path != path or listed.sha256 != sha256:
                    continue
                if item.final_url is not None:
                    matches.append(
                        FetchedFileRef(
                            fetch_path=record.path,
                            fetch_sha256=record.sha256,
                            pointer=f"/result/items/{index}",
                            final_url=item.final_url,
                            requested_urls=(item.requested_url,),
                            redirects=item.redirects,
                        )
                    )
    if len({m.final_url for m in matches}) > 1:
        raise BadInputError(
            f"{path} is listed by fetch items with different final URLs "
            f"({', '.join(sorted({m.final_url for m in matches})[:3])}): malformed fetch outputs",
            hint="fetch.py names files after their final URL; start a new run",
        )
    if not matches:
        return None
    requested = tuple(sorted({m.requested_urls[0] for m in matches}))
    hops = tuple(sorted({hop for m in matches for hop in m.redirects}))
    return matches[0].model_copy(update={"requested_urls": requested, "redirects": hops})


MATCH_SCHEMA = "irr.match/1"


def _required_fetch_output(run: RunDir, record: OutputRecord) -> bool:
    """Whether a recorded `irr.fetch/1` output must be covered by a timeline (B-099): it holds
    a fetched image item with a body, or it cannot be read as this run's valid fetch output
    (missing, reached through a link out of the run, changed since recorded, malformed): what
    it held is then unknown, so it fails closed. An intact output of another run is never
    required (`match.py` refuses to compare it)."""
    try:
        path = run.resolve_inside(record.path)
        data = path.read_bytes() if path.is_file() else None
    except OSError, BadInputError, RefusedError:
        data = None
    if data is None or sha256_bytes(data) != record.sha256:
        return True
    try:
        output = parse_fetch_output(data, record.path)
    except BadInputError, ValidationError:
        return True
    if output.run_id != run.run_id:
        return False
    return any(
        item.kind == "image" and item.outcome == "fetched" and item.body is not None
        for item in output.items
    )


def uncovered_fetch_outputs(run: RunDir, inputs: Sequence[InputRef]) -> list[str]:
    """The recorded `irr.fetch/1` outputs that a timeline with these `inputs` does not cover
    (ADR-0023 section 3.1, B-099), sorted by path; empty when it covers the run.

    Every latest ledger line of schema `irr.fetch/1` is read (links and hard links do not hide
    it, `_required_fetch_output`); one must be covered when it holds a fetched image item with
    a body (what `match.py` compares; an output with page items only, such as a claim's news
    page, need not be) or cannot be read as recorded (fails closed). It is covered when an
    `irr.match/1` record among `inputs` (latest ledger line, same bytes, reached without links)
    lists it among its own inputs with the path and sha256 of its latest ledger line. A record
    made before a later fetch, or from a `--fetch` subset, does not cover the run; this says
    which outputs the timeline compared, not whether any copy in them is the earliest one.
    """
    latest = latest_records(run)
    required = [
        record
        for record in sorted(latest.values(), key=lambda r: r.path)
        if record.schema_ == FETCH_SCHEMA and _required_fetch_output(run, record)
    ]
    if not required:
        return []
    listed: set[tuple[str, str]] = set()
    for ref in inputs:
        if _recorded(latest, ref.path, ref.sha256, MATCH_SCHEMA) is None:
            continue
        data = _read_envelope_bytes(run, ref.path)
        if data is None or sha256_bytes(data) != ref.sha256:
            continue
        try:
            doc = parse_any_envelope(data, ref.path)
            match_inputs = [InputRef.model_validate(item) for item in doc["inputs"]]
        except BadInputError, ValidationError:
            continue
        if doc["schema"] != MATCH_SCHEMA or doc["run_id"] != run.run_id:
            continue
        listed.update((item.path, item.sha256) for item in match_inputs)
    return [r.path for r in required if (r.path, r.sha256) not in listed]
