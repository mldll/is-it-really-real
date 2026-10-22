# M0-03: `irr_common` core - output envelope, run directory, hashing, CLI helpers

- Status: ready
- Tags: none
- Depends on: M0-01
- Read first: `docs/SCRIPT-CONTRACT.md`, `docs/ARCHITECTURE.md` (run directory, code layout)

## Goal

Every script can create or open a run directory safely, write a validated JSON envelope
atomically, hash files, and exit with the contract's exit codes and messages, using one shared
implementation.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/jsonio.py`
- `skills/is-it-really-real/scripts/irr_common/envelope.py`
- `skills/is-it-really-real/scripts/irr_common/rundir.py`
- `skills/is-it-really-real/scripts/irr_common/hashing.py`
- `skills/is-it-really-real/scripts/irr_common/cli.py`
- `tests/test_irr_common_jsonio.py`, `tests/test_irr_common_envelope.py`,
  `tests/test_irr_common_rundir.py`, `tests/test_irr_common_hashing.py`,
  `tests/test_irr_common_cli.py`
- Runtime dependency `pydantic>=2.7` (`uv add pydantic`); enable the `pydantic.mypy` plugin in
  `pyproject.toml`.

## Interface

```python
# jsonio.py
def canonical_dumps(obj: object) -> str          # sorted keys, indent=2, ensure_ascii=False, trailing "\n"
def atomic_write_text(path: Path, text: str) -> None   # temp file in same dir + os.replace; fsync

# hashing.py
def sha256_bytes(data: bytes) -> str
def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str    # streaming, lowercase hex

# envelope.py
SCHEMA_RE = r"^irr\.[a-z0-9_-]+/\d+$"
class InputRef(BaseModel): path: str; sha256: str
class NetworkRequest(BaseModel): method: str; url: str; status: int | None; from_cache: bool; bytes: int; sha256: str | None
class NetworkLog(BaseModel): used: bool = False; requests: list[NetworkRequest] = []
class Envelope(BaseModel, Generic[ResultT]):
    schema_: str  (serialised as "schema")
    tool: str; tool_version: str; created_at: datetime (UTC, serialised with "Z")
    run_id: str | None; inputs: list[InputRef]; params: dict[str, JsonValue]
    network: NetworkLog; warnings: list[str]; result: ResultT
def utc_now() -> datetime                         # single clock; tests monkeypatch it
def write_envelope(path: Path, envelope: Envelope[Any]) -> None
def read_envelope(path: Path, result_model: type[ResultT]) -> Envelope[ResultT]
def read_any_envelope(path: Path) -> dict[str, Any]   # validates envelope fields, leaves result as dict

# rundir.py
RUN_ID_RE = r"^\d{8}T\d{6}Z-[0-9a-f]{8}$"
class PathOutsideRunError(IrrError)              # exit code 4
class RunDir:
    @classmethod
    def create(cls, root: Path, subject: Path, run_id: str | None = None) -> "RunDir"
    @classmethod
    def open(cls, path: Path) -> "RunDir"         # must exist and contain a valid run-id name
    path: Path; run_id: str
    def subdir(self, name: str) -> Path           # created on demand; name is one safe segment
    def resolve_inside(self, p: str | Path) -> Path   # relative to run dir; rejects escapes, incl. via symlinks
    def relative(self, p: Path) -> str            # POSIX-style path relative to run dir
    def copy_input(self, src: Path) -> InputRef   # copy into input/, keep name (dedupe with suffix), make read-only

# cli.py
class ExitCode(IntEnum): OK=0; CHECK_FAILED=1; BAD_INPUT=2; UNAVAILABLE=3; REFUSED=4; INTERNAL=70
class IrrError(Exception): code: ExitCode; message: str; hint: str | None
class BadInputError(IrrError), UnavailableError(IrrError), RefusedError(IrrError)
def add_run_arguments(parser: argparse.ArgumentParser, *, out_default: str | None) -> None   # --run, --out
def run_main(main: Callable[[list[str] | None], int], argv: list[str] | None = None) -> NoReturn
    # calls main; IrrError -> "error: <message>" (+ "hint: <hint>") on stderr, exit its code;
    # unexpected exception -> traceback on stderr, exit 70
def print_summary(lines: Sequence[str], out_path: Path | None, max_lines: int = 25) -> None
    # truncates with "... (N more lines)"; final line "-> <path>" when out_path is given
```

Run ID: `YYYYMMDDTHHMMSSZ-<first 8 hex chars of sha256(subject)>` using `utc_now()`.

## Acceptance criteria

1. `canonical_dumps` output is byte-identical for dicts with the same content in different key
   orders, keeps non-ASCII characters, and ends with a newline.
2. `atomic_write_text` never leaves a partially written target: if writing fails mid-way (simulate
   with a failing write), the previous file content is intact and no temp file remains.
3. `sha256_file` equals `hashlib.sha256(data).hexdigest()` for empty, small and multi-chunk files.
4. An `Envelope` round-trips through `write_envelope`/`read_envelope` unchanged; the JSON key is
   `schema` (not `schema_`); `created_at` ends with `Z`; an invalid schema string, naive datetime,
   or missing field raises a validation error.
5. `RunDir.create` produces a run ID matching `RUN_ID_RE` derived from the subject hash and the
   patched clock; creating a second run with the same ID raises `BadInputError`.
6. `resolve_inside` rejects `..` escapes, absolute paths outside the run, and a symlink inside
   the run that points outside (raises `PathOutsideRunError`, exit code 4); accepts nested
   relative paths.
7. `copy_input` stores the file under `input/`, returns its correct sha256 and relative path,
   makes it read-only, and does not overwrite an existing different file with the same name.
8. `run_main` maps each `IrrError` subclass to its exit code with `error:`/`hint:` lines on stderr,
   and an unexpected exception to exit 70 with a traceback (tested via `subprocess` or
   `pytest.raises(SystemExit)` + `capsys`).
9. `print_summary` truncates to `max_lines` and ends with `-> <path>`.
10. `mypy --strict` passes; no module in `irr_common` imports anything outside the standard
    library and pydantic.

## Out of scope

HTTP (M0-04), perceptual hashes (M2-01), board models (M1).

## Decisions

## Outcome

## Follow-ups
