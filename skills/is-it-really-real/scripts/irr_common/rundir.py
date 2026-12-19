"""Run directories: creation, opening, sub-directories and path guards.

A run directory holds every file a run produces (docs/ARCHITECTURE.md, "Run directory").
All paths a script reads from or writes to inside a run go through `RunDir.resolve_inside`,
which refuses anything that would end up outside the run, including via symlinks.
"""

import contextlib
import hashlib
import os
import re
import shutil
import stat
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from irr_common import envelope, outputs
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import RUN_ID_RE, Envelope, InputRef, write_envelope
from irr_common.hashing import sha256_file

__all__ = ["RUN_ID_RE", "PathOutsideRunError", "RunDir"]


def _subject_inputs(data: bytes, name: str) -> set[tuple[str, str]]:
    """The subject inputs (`input/...` path, sha256) of the envelope `data`."""
    document = envelope.parse_any_envelope(data, name)
    return {
        (str(ref["path"]), str(ref["sha256"]))
        for ref in document["inputs"]
        if str(ref["path"]).casefold().startswith("input/")
    }


def _extractors(files: Any) -> dict[str, set[str]]:
    """`metadata.extractor` of each file record of an intake `result.files` list, by sha256."""
    found: dict[str, set[str]] = {}
    for item in files:
        found.setdefault(str(item["sha256"]), set()).add(str(item["metadata"]["extractor"]))
    return found


def _intake_files(data: bytes, name: str) -> Any:
    """`result.files` of the intake envelope `data`."""
    return envelope.parse_any_envelope(data, name)["result"]["files"]


def _paths_by_sha(files: Any) -> dict[str, str]:
    return {str(item["sha256"]): str(item["path"]) for item in files}


_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# The board's file at the run's top level (`board_model.BOARD_FILE`; not imported: the board
# model imports this layer). No script output may replace it (SCRIPT-CONTRACT section 9).
_BOARD_FILE = "board.json"
_REPORT_DIR = "report"  # the board's outputs: verdict, evidence image, report (B-225)
_BOARD_RECORDS_DIR = "board"  # board.py's init and withdraw records (B-226, ADR-0030 section 8)
_BOARD_RECORD_SCHEMAS = ("irr.board-init/", "irr.board-withdraw/")
# Every recorded timeline of a run is kept (ADR-0032 Q7): `check_rerun` refuses to replace one.
_TIMELINE_SCHEMA = "irr.firstseen/1"
_INTAKE_SCHEMA = "irr.intake/1"
_FALLBACK_EXTRACTORS = frozenset({"pillow", "none"})  # readings without exiftool (ADR-0032 Q2)
# The records the board reads for the conflict check, cited or not (`board_timeline`): one that
# cannot be read as recorded is a predicate error, so `check_rerun` never lets a write replace it.
_FAIL_CLOSED_SCHEMAS = frozenset({_TIMELINE_SCHEMA, "irr.intake/1", "irr.aigen/1"})
_READ_ONLY = stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH


class PathOutsideRunError(RefusedError):
    """A path resolves outside the run directory (exit 4)."""


_EXTENDED = "\\\\?\\"  # Windows extended-length prefix: \\?\
_EXTENDED_UNC = _EXTENDED + "UNC\\"


def without_extended_prefix(path: str) -> str:
    r"""`path` without a Windows extended-length prefix (`\\?\C:\x` -> `C:\x`,
    `\\?\UNC\server\share` -> `\\server\share`); any other path unchanged.

    On Python 3.14 on Windows, `Path.resolve()` of a path whose folder another process is
    creating at that moment can return the prefixed form (M4-06: 12 of 3,200 calls in a
    4-process stress test), which `Path.is_relative_to` does not match against the plain run
    path. This only rewrites the string: the plain form can name another file (a trailing dot
    or space, a device name), so `_resolve` decides when removing the prefix is safe."""
    if path.startswith(_EXTENDED_UNC):
        return "\\\\" + path[len(_EXTENDED_UNC) :]
    if path.startswith(_EXTENDED):
        return path[len(_EXTENDED) :]
    return path


def _resolve(path: Path) -> Path:
    r"""`path.resolve()`, without an extended-length prefix that `resolve()` added itself.

    The prefix is removed only when (1) the caller's path did not carry one (`\\?\` or `\\.\`:
    a path given in that form keeps it and is compared as given, so it never matches the plain
    run path and is refused), and (2) the plain path names the same file: `os.path.abspath`
    leaves it unchanged. Under the prefix Windows takes a trailing dot or space, or a device name,
    literally; without it, it normalises them (`link.` opens `link`, `input.` opens `input`), so
    a path that changes under `abspath` would be checked as one file and opened as another
    (review of the M4-06 fix). CPython's `realpath` keeps the prefix by the same test."""
    resolved = path.resolve()
    text = str(resolved)
    plain = without_extended_prefix(text)
    if plain == text or str(path).startswith(("\\\\?\\", "\\\\.\\")):
        return resolved
    if os.path.abspath(plain) != plain:  # noqa: PTH100 - Windows name normalisation, no link following
        return resolved
    return type(resolved)(plain)


class RunDir:
    """An existing run directory. Construct with `RunDir.create` or `RunDir.open`."""

    def __init__(self, path: Path, run_id: str):
        self.path = path
        self.run_id = run_id

    @classmethod
    def create(cls, root: Path, subject: Path, run_id: str | None = None) -> RunDir:
        """Create a new run directory `<root>/<run-id>` for `subject`.

        The run ID is `YYYYMMDDTHHMMSSZ-<first 8 hex of sha256(subject)>` from `utc_now()`
        unless given. Raises BadInputError if the subject is not a file, the run ID is
        malformed, or the directory already exists (runs are never reused silently).
        """
        if not subject.is_file():
            raise BadInputError(f"subject is not a readable file: {subject}")
        return cls.create_named(root, sha256_file(subject) if run_id is None else "", run_id)

    @classmethod
    def create_named(cls, root: Path, sha256: str, run_id: str | None = None) -> RunDir:
        """Create a new run directory `<root>/<run-id>` named after `sha256`: the run ID is
        `YYYYMMDDTHHMMSSZ-<first 8 hex of sha256>` from `utc_now()` unless given (a claims run
        is named after its input text or URL, ADR-0036). Raises BadInputError as `create`."""
        if run_id is None:
            # Called through the module so tests patch one clock for envelopes and run IDs.
            stamp = envelope.utc_now().strftime("%Y%m%dT%H%M%SZ")
            run_id = f"{stamp}-{sha256[:8]}"
        if not re.fullmatch(RUN_ID_RE, run_id):
            raise BadInputError(f"invalid run ID {run_id!r}", hint="expected YYYYMMDDTHHMMSSZ-hex8")
        root.mkdir(parents=True, exist_ok=True)
        path = _resolve(root) / run_id
        try:
            path.mkdir()
        except FileExistsError as err:
            raise BadInputError(
                f"run directory already exists: {path}",
                hint="pass --run to continue that run, or wait a second for a new run ID",
            ) from err
        return cls(path, run_id)

    @classmethod
    def open(cls, path: Path) -> RunDir:
        """Open an existing run directory whose name is a valid run ID.

        Raises BadInputError if it does not exist, is not a directory, or is badly named. A run
        opened by a `\\\\?\\` path keeps that form, and paths inside it are compared in it.
        """
        if not path.is_dir():
            raise BadInputError(f"run directory does not exist: {path}")
        resolved = _resolve(path)
        if not re.fullmatch(RUN_ID_RE, resolved.name):
            raise BadInputError(
                f"not a run directory (name is not a run ID): {path}",
                hint="expected a directory named YYYYMMDDTHHMMSSZ-hex8",
            )
        return cls(resolved, resolved.name)

    def subdir(self, name: str) -> Path:
        """Return `<run>/<name>`, creating it if needed. `name` must be one safe path segment."""
        if not _SEGMENT_RE.fullmatch(name):
            raise BadInputError(f"invalid sub-directory name {name!r}")
        path = self.resolve_inside(name)
        path.mkdir(exist_ok=True)
        return path

    def resolve_inside(self, p: str | Path) -> Path:
        """Resolve `p` (relative to the run, or absolute) and require it to stay inside the run.

        Symlinks (and directory junctions on Windows, which `Path.resolve` follows too) are
        followed, so a link inside the run that points outside is refused. The
        path need not exist. Raises PathOutsideRunError (exit 4) on any escape and
        BadInputError (exit 2) for unresolvable paths (symlink loops, NUL bytes). A path that
        passes this check is inside the run now; it does not stop later symlink changes.
        """
        if "\0" in str(p):
            # Checked here, not left to resolve(): some Python versions on Windows accept it.
            raise BadInputError(f"path contains a NUL byte: {p!r}")
        candidate = Path(p)
        if not candidate.is_absolute():
            candidate = self.path / candidate
        try:
            resolved = _resolve(candidate)
        except (OSError, RuntimeError, ValueError) as err:  # symlink loop, NUL byte
            raise BadInputError(f"cannot resolve path {p!r}: {err}") from err
        if not resolved.is_relative_to(self.path):
            raise PathOutsideRunError(
                f"path is outside the run directory: {p}",
                hint=f"use a path inside {self.path}",
            )
        return resolved

    def spelled_first(self, given: str) -> str:
        """How the caller spelled the first part of `given` inside the run: the part of
        `given` (with `.` and `..` collapsed lexically) right after the last prefix of it that
        resolves to the run directory, or "" when none does.

        Resolving gives an existing folder's own spelling where the file system ignores case
        (Windows: `REPORT/` resolves to `report/`), so a check of the resolved path alone gives
        another exit code on Windows than on Linux (B-227); this reads what was typed. The
        prefix itself may be spelled in any way that leads to the run (case, drive, links, 8.3
        short names, `../<run-id>/`), and links further down are read by the name the caller
        typed. It says nothing about where the path leads (`output_path` checks that).

        A Git Bash spelling that reaches a script unconverted (`MSYS_NO_PATHCONV=1`: `/c/...`,
        `/tmp/...`) is not mapped to a Windows path: it is read as a path of the platform,
        which on Windows is `\\c\\...` or `\\tmp\\...` on the run's drive (`resolve_inside`
        joins a path without a drive to the run's path).
        """
        raw = Path(os.path.normpath(given))
        parts = raw.parts
        # An anchored path's first part is its anchor (`/`, `C:\`, or on Windows `\` without a
        # drive), never a name typed inside the run. Joining to the run's path keeps an absolute
        # prefix as it is and puts a driveless `\c\...` on the run's drive, as resolve_inside does.
        first = 1 if raw.anchor else 0
        spelled = ""
        for i in range(first, len(parts)):
            prefix = self.path.joinpath(*parts[:i])
            try:
                if _resolve(prefix) == self.path:
                    spelled = parts[i]
            except OSError, RuntimeError, ValueError:  # a loop or a bad name: not the run
                continue
        return spelled

    def output_path(self, p: str | Path) -> Path:
        """Resolve an output path (`--out`) inside the run; nothing is created.

        Refused with RefusedError (exit 4): a path outside the run (`resolve_inside`), any
        path under `input/`, which holds only the read-only copies of the subject, and any path
        under `.irr/`, which holds the output ledger (both compared case-insensitively).
        BadInputError (exit 2) for the run directory itself, a directory, or a path that is not
        a valid run-relative path (`check_run_relative_path`: no control characters, which could
        forge lines in a summary, and no colons). The caller (`write_output`) creates the
        parent directories right before writing, so a refused command leaves nothing behind.
        The check says where the output goes, not that writing it there is safe from later
        changes (a script must also refuse paths it reads as inputs).
        """
        resolved = self.resolve_inside(p)
        parts = resolved.relative_to(self.path).parts
        if not parts:
            raise BadInputError(f"output path names the run directory itself: {p}")
        try:
            envelope.check_run_relative_path("/".join(parts))
        except ValueError as err:
            raise BadInputError(f"invalid output path {str(p)!r}: {err}") from err
        if parts[0].casefold() == "input":
            raise RefusedError(
                f"refusing to write an output into input/: {p}",
                hint="input/ holds only the subject copies; write outputs elsewhere in the run",
            )
        if parts[0].casefold() == outputs.LEDGER_DIR:
            raise RefusedError(
                f"refusing to write an output into {outputs.LEDGER_DIR}/: {p}",
                hint=f"{outputs.LEDGER_DIR}/ holds the output ledger; write outputs elsewhere",
            )
        if resolved.is_dir():
            raise BadInputError(f"output path is a directory: {p}")
        return resolved

    def check_replace(self, out: Path, schema: str) -> None:
        """Refuse (RefusedError, exit 4) to write an output of `schema` at `out` (a path
        `output_path` returned) when `out` is the board's `board.json` at the run's top level,
        when `out` lies under `report/` and `schema` is not one of the board's own
        (`outputs.BOARD_SCHEMA_PREFIXES`: `board.py verdict`, `evidence.py`, `report.py`; B-225,
        M6-02), when `out` lies under `board/` and `schema` is not one of board.py's own records
        (`irr.board-init/1`, `irr.board-withdraw/1`; B-226, ADR-0030 section 8), or when the
        output ledger's latest line for that path names another schema
        (ADR-0028 Q5, SCRIPT-CONTRACT section 9); all compared case-insensitively. A ledger
        that cannot be read refuses too, with its own error (`outputs.read_ledger`: what the
        path holds is unknown). A re-run onto an output of the
        same schema passes (a script may still refuse it, as `fetch.py` does). Side files
        outside the ledger (page texts, masks, crops) are not covered: replacing one changes
        its hash, which `board.py check` reports for any item citing it.
        """
        rel = self.relative(out)
        folded = rel.casefold()
        if folded == _BOARD_FILE:
            raise RefusedError(
                f"refusing to write over {_BOARD_FILE}",
                hint="the board is written only by board.py; choose another --out path",
            )
        if folded.split("/", 1)[0] == _REPORT_DIR and not schema.startswith(
            outputs.BOARD_SCHEMA_PREFIXES
        ):
            raise RefusedError(
                f"refusing to write {schema} under {_REPORT_DIR}/: {rel}",
                hint=f"{_REPORT_DIR}/ holds the board's outputs only; choose another --out path",
            )
        if folded.split("/", 1)[0] == _BOARD_RECORDS_DIR and not schema.startswith(
            _BOARD_RECORD_SCHEMAS
        ):
            raise RefusedError(
                f"refusing to write {schema} under {_BOARD_RECORDS_DIR}/: {rel}",
                hint=f"{_BOARD_RECORDS_DIR}/ holds board.py's own records; choose another --out",
            )
        latest = {key.casefold(): record for key, record in outputs.latest_records(self).items()}
        previous = latest.get(folded)
        if previous is not None and previous.schema_ != schema:
            raise RefusedError(
                f"refusing to replace {rel}: it holds {previous.schema_}",
                hint="a recorded output of another script stays in the run; choose another --out",
            )

    def check_rerun(self, out: Path, envelope: Envelope[Any]) -> None:
        """Refuse (RefusedError, exit 4) to replace a recorded output of the same schema with
        one whose `inputs` leave out a subject file (`input/...`, path and sha256) that the
        replaced output lists (M6-06 audit, ADR-0028 Q3 (b)): a narrower run (`intake.py
        --file a` onto the record of a and b, `aigen.py --file a --out` onto b's record) is no
        re-run, and the conflict check reads only the latest output of each path. A recorded
        timeline (`irr.firstseen/1`) is never replaced (ADR-0032 Q7): every timeline of a run
        is kept, so its conflict-side tags always count, and `firstseen.py` writes a re-run to
        a free path. An intake record (`irr.intake/1`) whose exiftool reading of a file would
        be replaced by a reading of the same file (by sha256) without exiftool (`pillow` or
        `none`) is refused too (ADR-0032 Q2): the fallback reading is written to another path,
        where the exiftool record stays a latest output the board reads. A replaced intake or
        watermark record (the records the board reads for the conflict check, cited or not)
        that cannot be read as recorded is refused too: replacing it would remove the predicate
        error it is (fail closed; M6-17 audit). For other schemas a replaced output that cannot
        be read as recorded does not refuse here (the board reads them only when cited, and a
        cited file that changed is a violation whatever replaces it)."""
        self.check_rerun_inputs(out, envelope.schema_, envelope.inputs)
        if envelope.schema_ == _INTAKE_SCHEMA:
            self._check_intake_fallback(out, envelope)

    def _check_intake_fallback(self, out: Path, envelope: Envelope[Any]) -> None:
        """ADR-0032 Q2: refuse an intake record that replaces an exiftool reading of a file
        with a `pillow` or `none` reading of it (see `check_rerun`)."""
        rel = self.relative(out)
        latest = {key.casefold(): record for key, record in outputs.latest_records(self).items()}
        previous = latest.get(rel.casefold())
        if previous is None or previous.schema_ != _INTAKE_SCHEMA:
            return
        data = outputs.recorded_bytes(self, previous)
        if data is None:  # pragma: no cover - check_rerun_inputs refused it (fail closed)
            return
        try:
            old_files = _intake_files(data, rel)
            old = _extractors(old_files)
            names = _paths_by_sha(old_files)
            result = envelope.result
            new_result = (
                result.model_dump(mode="json", by_alias=True)
                if hasattr(result, "model_dump")
                else result
            )
            new = _extractors(new_result["files"])
        except (BadInputError, KeyError, TypeError, ValueError) as err:
            raise RefusedError(
                f"refusing to replace {rel}: it cannot be read as recorded",
                hint="write the output to another --out path; the run keeps both",
            ) from err
        for sha, extractors in sorted(new.items()):
            if "exiftool" in old.get(sha, set()) and extractors & _FALLBACK_EXTRACTORS:
                raise RefusedError(
                    f"{rel} holds an exiftool reading of {names[sha]}; run intake.py with "
                    "exiftool, or write the fallback reading to another path",
                    hint="install exiftool (doctor.py says how), or pass --out with a new path",
                )

    def check_rerun_inputs(self, out: Path, schema: str, inputs: Sequence[InputRef]) -> None:
        """`check_rerun` for an output of `schema` with `inputs` that is not built yet (a
        script can refuse before its network work)."""
        rel = self.relative(out)
        latest = {key.casefold(): record for key, record in outputs.latest_records(self).items()}
        previous = latest.get(rel.casefold())
        if previous is None or previous.schema_ != schema:
            return
        if schema == _TIMELINE_SCHEMA:  # ADR-0032 Q7: every timeline of a run is kept
            raise RefusedError(
                f"{rel} holds a recorded timeline; every timeline of a run is kept (ADR-0032 "
                "Q7): write to a new path",
                hint="run firstseen.py without --out: it writes the first free "
                "timeline/firstseen-<sha8>[-<n>].json",
            )
        data = outputs.recorded_bytes(self, previous)
        if data is None:
            if schema in _FAIL_CLOSED_SCHEMAS:
                raise RefusedError(
                    f"refusing to replace {rel}: it no longer holds the bytes the ledger records",
                    hint="write the output to another --out path; the run keeps both",
                )
            return
        try:
            old = _subject_inputs(data, rel)
        except (BadInputError, KeyError, TypeError, ValueError) as err:
            if schema in _FAIL_CLOSED_SCHEMAS:
                raise RefusedError(
                    f"refusing to replace {rel}: it cannot be read as recorded",
                    hint="write the output to another --out path; the run keeps both",
                ) from err
            return
        kept = {(ref.path, ref.sha256) for ref in inputs}
        dropped = sorted(path for path, sha in old if (path, sha) not in kept)
        if dropped:
            raise RefusedError(
                f"refusing to replace {rel}: it measured {', '.join(dropped)}, which this "
                "output does not",
                hint="write the narrower output to another --out path; the run keeps both",
            )

    def write_output(self, p: str | Path, envelope: Envelope[Any]) -> InputRef:
        """Write `envelope` to `p` (`output_path` rules), then record it in the output ledger.

        Creates missing parent directories, writes atomically, and appends one ledger line
        (`irr_common.outputs`) with the written file's sha256, schema, tool and tool version.
        Returns the output's reference for the `inputs` of later outputs. Refusals are those of
        `output_path`, `outputs.ledger_file` and `check_replace` (all checked before anything is
        written: never over `board.json` or another schema's recorded output); a path
        that cannot be written (a parent that is a file, a name too long) raises BadInputError (exit
        2). If recording fails after the write, the file stays but is not a recorded output, so the
        board ignores it. Recording says which script wrote the file, not that its result is
        correct.
        """
        out = self.output_path(p)
        rel = self.relative(out)
        outputs.ledger_file(self)  # refuse a linked ledger before anything is written
        self.check_replace(out, envelope.schema_)
        self.check_rerun(out, envelope)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            write_envelope(out, envelope)
        except OSError as err:
            raise BadInputError(
                f"cannot write {rel}: {err.strerror or err}",
                hint="choose another --out path inside the run",
            ) from err
        ref = InputRef(path=rel, sha256=sha256_file(out))
        outputs.append_record(
            self,
            outputs.OutputRecord.model_validate(
                {
                    "path": ref.path,
                    "sha256": ref.sha256,
                    "schema": envelope.schema_,
                    "tool": envelope.tool,
                    "tool_version": envelope.tool_version,
                }
            ),
        )
        return ref

    def relative(self, p: Path) -> str:
        """Return `p` as a POSIX-style path relative to the run directory (guarded)."""
        return self.resolve_inside(p).relative_to(self.path).as_posix()

    def write_input(self, name: str, data: bytes) -> InputRef:
        """Write `data` as `input/<name>`, read-only, and return its reference (the claims-mode
        input text, ADR-0036). Writing the same bytes again returns the existing file; other
        bytes under that name are refused (BadInputError, exit 2): an input is never replaced.
        A failed write leaves no partial file. PathOutsideRunError if `input/` or the target is
        a symlink."""
        if not _SEGMENT_RE.fullmatch(name):
            raise BadInputError(f"invalid input file name {name!r}")
        input_dir = self.subdir("input")
        if input_dir != self.path / "input":
            raise PathOutsideRunError(
                "input/ is a symlink", hint="input/ must be a plain directory in the run"
            )
        target = input_dir / name
        if target.is_symlink():
            raise PathOutsideRunError(
                f"refusing to write onto a symlink in input/: {target}",
                hint="remove the symlink; input/ holds plain copies only",
            )
        digest = hashlib.sha256(data).hexdigest()
        if target.exists():
            if target.is_file() and sha256_file(target) == digest:
                return InputRef(path=self.relative(target), sha256=digest)
            raise BadInputError(
                f"input/{name} already holds another text", hint="a run checks one input"
            )
        try:
            with target.open("xb") as fout:
                fout.write(data)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                target.unlink()
            raise
        target.chmod(_READ_ONLY)
        return InputRef(path=self.relative(target), sha256=sha256_file(target))

    def copy_input(self, src: Path) -> InputRef:
        """Copy `src` into `input/` as a read-only file and return its reference.

        The original name is kept; if a different file already has that name, a suffix
        (`-2`, `-3`, ...) is added. Copying the same content twice returns the existing copy.
        A failed copy leaves no partial file. Raises BadInputError if `src` is not a readable
        file and PathOutsideRunError if `input/` or the target name is a symlink.
        """
        if not src.is_file():
            raise BadInputError(f"input is not a readable file: {src}")
        digest = sha256_file(src)
        input_dir = self.subdir("input")
        if input_dir != self.path / "input":
            raise PathOutsideRunError(
                "input/ is a symlink", hint="input/ must be a plain directory in the run"
            )
        stem, suffix = Path(src.name).stem, Path(src.name).suffix
        n = 1
        while True:
            name = src.name if n == 1 else f"{stem}-{n}{suffix}"
            target = input_dir / name
            if target.is_symlink():
                raise PathOutsideRunError(
                    f"refusing to copy onto a symlink in input/: {target}",
                    hint="remove the symlink; input/ holds plain copies only",
                )
            if target.exists():
                if target.is_file() and sha256_file(target) == digest:
                    return InputRef(path=self.relative(target), sha256=digest)
                n += 1
                continue
            try:
                with src.open("rb") as fin, target.open("xb") as fout:
                    shutil.copyfileobj(fin, fout)
            except BaseException:
                with contextlib.suppress(FileNotFoundError):
                    target.unlink()
                raise
            target.chmod(_READ_ONLY)
            return InputRef(path=self.relative(target), sha256=sha256_file(target))
