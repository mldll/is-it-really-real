# M2-10: Output ledger, recording side (`RunDir.write_output`)

- Status: ready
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

## Outcome

## Follow-ups
