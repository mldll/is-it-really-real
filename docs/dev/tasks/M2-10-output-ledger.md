# M2-10: Output ledger, recording side (`RunDir.write_output`)

- Status: done
- Tags: none
- Depends on: M2-00 (ADR-0011 accepted)
- Read first: `docs/decisions/0011-output-ledger.md`, `docs/SCRIPT-CONTRACT.md` sections 3-4,
  `skills/is-it-really-real/scripts/irr_common/rundir.py`, `irr_common/envelope.py`,
  `scripts/board.py` (`verdict` writes `report/verdict.json`)

## Goal

Every script output is recorded in `<run>/.irr/outputs.jsonl` when it is written, so the board
can later tell outputs written by a script from files that merely look like envelopes
(ADR-0011, decisions 1-3). This task builds the recording side and the lookup functions; it
changes no evidence rule (the board starts enforcing them in M2-11). It comes before the M2
scripts so they write through it from the start.

## Deliverables

- `irr_common/outputs.py` (new): ledger model, append, lookup, tracing.
- `irr_common/rundir.py`: `RunDir.write_output`; `RunDir.output_path` refuses `.irr/` like
  `input/`.
- `scripts/board.py`: `verdict` writes `report/verdict.json` through `write_output` (recorded
  like any output; ADR-0011 decision 2 keeps it out of evidence by schema).
- `docs/SCRIPT-CONTRACT.md` section 4: outputs are written with `RunDir.write_output`;
  `docs/ARCHITECTURE.md`: run directory tree gains `.irr/outputs.jsonl`, module list gains
  `outputs.py`.
- `tests/test_irr_common_outputs.py`; repo-contract test that under `skills/` only
  `irr_common/envelope.py` (definition), `irr_common/rundir.py` (`write_output`) and
  `irr_common/board_store.py` (`board.json`, which is not an output to cite) call
  `write_envelope`; `board.py` and every other script write through `RunDir.write_output`.

## Interface

```python
# irr_common/outputs.py
LEDGER_PATH = ".irr/outputs.jsonl"
BOARD_SCHEMA_PREFIXES = ("irr.board/", "irr.verdict/", "irr.check/", "irr.rank/")

class OutputRecord(BaseModel):      # frozen, extra="forbid"
    path: RunRelativePath
    sha256: Sha256Hex
    schema_: str = Field(alias="schema", pattern=SCHEMA_RE)
    tool: str
    tool_version: str

def append_record(run: RunDir, record: OutputRecord) -> None
def read_ledger(run: RunDir) -> list[OutputRecord]             # in file order
def latest_records(run: RunDir) -> dict[str, OutputRecord]      # path -> last line for it
def recorded_output(run: RunDir, path: str, sha256: str, schema: str) -> OutputRecord | None
def traces_to_subject(run: RunDir, path: str, sha256: str,
                      subject: Sequence[InputRef], *, max_depth: int = 16) -> bool

# irr_common/rundir.py
class RunDir:
    def write_output(self, p: str | Path, envelope: Envelope[Any]) -> InputRef
        """Write the envelope (output_path rules), then append its ledger record."""
```

- Ledger lines are canonical JSON (sorted keys, no spaces beyond the canonical form), one per
  line, UTF-8, `\n`. Appending opens the file in append mode and writes one whole line with a
  single `write` call; the `.irr/` directory is created on first use.
- `read_ledger` refuses (BadInputError, exit 2) a ledger that is not valid JSONL or has a line
  that fails the model, naming the line number; a missing ledger is an empty list. Size limit
  16 MiB (RefusedError, exit 4).
- `recorded_output` returns the latest record for `path` when its sha256 and schema match, and
  None otherwise, and None for any schema with a `BOARD_SCHEMA_PREFIXES` prefix.
- `traces_to_subject` reads the envelope at `path` (it must still hash to `sha256`) and follows
  its `inputs` per ADR-0011 decision 3; cycles and depth over `max_depth` return False.

## Acceptance criteria

1. `write_output` writes the envelope and appends exactly one record with the file's sha256,
   schema, tool and tool version; writing the same path twice gives two lines and
   `latest_records` returns the second.
2. `output_path` and `write_output` refuse `.irr/...` and `.IRR/...` (exit 4), as they refuse
   `input/`.
3. `recorded_output` is None for a file whose bytes changed after writing, for a schema
   mismatch, for an unrecorded path, and for `irr.verdict/1` even when recorded.
4. `traces_to_subject` is True for an output whose `inputs` include a subject file, True for an
   output whose input is such an output, False for an output whose inputs are unrelated files,
   False for a cycle of two outputs, False beyond 16 levels.
5. A malformed ledger line is reported with its line number (exit 2); a missing ledger reads
   as empty.
6. `board.py verdict` records `report/verdict.json` in the ledger.
7. Repo contract: the allowlist above holds (`board.py`'s current direct call is replaced).
8. Determinism: the same sequence of writes gives a byte-identical ledger.

## Out of scope

Enforcement on the board (`computed` intake, gate evaluation, `check` codes, families): M2-11.
Locking against concurrent writers (backlog B-021 applies to the ledger too).

## Decisions

- **Links.** `.irr/` or `.irr/outputs.jsonl` reached through a symlink or a Windows junction,
  or a ledger with hard links, is refused (RefusedError, exit 4) on read and append, so a link
  cannot redirect ledger lines into another file of the run (an output, `board.json`), nor a
  forged ledger be read through one (reviewer finding).
- **Truncated last line.** A ledger whose last line has no newline is malformed (exit 2, naming
  that line): appends write whole lines, so a missing newline is an interrupted write or an
  edit, and appending after it would merge two records into one bad line.
- **Record keys.** Ledger lines must use the key `schema` (the model has no `populate_by_name`,
  so `schema_` is refused), matching envelope files.
- **`write_output` creates parents and maps OSError.** It creates missing parent directories
  and turns a write failure (a parent that is a file, a name too long) into BadInputError (exit
  2), the handling `board.py verdict` had; the board-specific hint became the generic "choose
  another --out path inside the run". If appending the record fails after the write, the file
  stays unrecorded (the board ignores it from M2-11), which fails closed.
- **sha256 of the file on disk.** `write_output` hashes the written file, not the serialised
  bytes, so the record names exactly what the board will hash later.
- **Tracing.** Level 1 is the file at `path`; a chain of 16 outputs where only the last one
  lists the subject traces with the default `max_depth=16`, 17 does not. Every file on the
  chain, the one at `path` included, must be a recorded output (board schemas excluded): ADR-0011
  decision 3 defines tracing for recorded outputs only, so a hand-written envelope listing the
  subject or a verdict citing `intake.json` never traces, whatever the caller checks first
  (evidence-auditor finding; the spec's interface left level 1 to the caller). Files are read
  like cited files on the board: no symlink or junction in any path component (checked before
  resolving), one hard link, at most `MAX_TEXT_BYTES` (16 MiB); anything else gives False rather
  than an error, since tracing is a yes/no question about the run (a malformed ledger still
  raises, as in `read_ledger`). Files are memoised by `(path, sha256)` with the shallowest level
  they were expanded at, so a diamond does not blow up and a long route seen first cannot hide a
  shorter one (tests).
- **Ledger checked before writing.** `write_output` checks the ledger (`outputs.ledger_file`)
  before writing the envelope, so a refused ledger leaves no unrecorded output and `board.py
  verdict` keeps the earlier `report/verdict.json` (evidence-auditor finding).
- **Repo contract.** The test parses every Python file under `skills/` with `ast` and flags
  calls to `write_envelope` (bare or as an attribute) and `from ... import write_envelope`;
  each allowlisted file must still call it, so the list cannot go stale.
- `scripts/dev/board_demo.py` (outside `skills/`) still calls `write_envelope`; M2-11 moves it to
  `write_output` with the other test envelopes, as its spec says.

## Outcome

- `irr_common/outputs.py` holds the ledger model, append, read, lookup (`recorded_output`) and
  `traces_to_subject`; `RunDir.write_output` writes and records every output, and `output_path`
  refuses `.irr/`. `board.py verdict` writes `report/verdict.json` through it.
- Deviation from the spec: `traces_to_subject` also requires the file at `path` to be a recorded
  output (ADR-0011 decision 3), and reads files like cited files on the board (no links).
- Tests: `tests/test_irr_common_outputs.py`, `tests/adversarial/test_output_ledger_attacks.py`,
  the verdict ledger test and the `write_envelope` allowlist in `tests/test_repo_contracts.py`.

## Follow-ups

- (M2-11) The ledger records `RunDir.relative` of the resolved output path (symlinked
  directories inside the run followed; on Windows the on-disk case). The board must canonicalise
  a cited path the same way before calling `recorded_output`, or lookups miss (fails closed).
- (M2-11 or later) `output_path` does not refuse `board.json`; only `board.py verdict` guards
  it. A script given `--out board.json` would replace the board through `write_output`.
- (M2-11) On case-insensitive or normalising file systems (macOS, Windows) one file can have two
  ledger keys (`resolve()` keeps the given case on macOS), and Windows names such as `.irr.` or
  an 8.3 short name may reach `.irr/` past the case-folded check. A stale line then only
  re-accepts bytes a script really wrote; not reproducible on Linux.
- (optional) `write_output` does not check that `envelope.run_id` is this run's; the board
  already refuses envelopes of another run.
- (optional) A malformed ledger line's pydantic error text is echoed on stderr, as for invalid
  envelopes; consider shortening it since the ledger is untrusted.
