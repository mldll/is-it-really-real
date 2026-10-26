# M1-01: Board data model, persistence, claims

- Status: done
- Tags: none
- Depends on: M0-03
- Read first: `docs/EVIDENCE-RULES.md` (sections 1-3), `docs/SCRIPT-CONTRACT.md`

## Goal

A run has a persistent evidence board (`board.json`) with the subject, the claimed context, and
neutral atomic claims. `board.py` can create a board, add claims, and show it.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/board_model.py`
- `skills/is-it-really-real/scripts/irr_common/board_store.py`
- `skills/is-it-really-real/scripts/board.py` with subcommands `init`, `claim add`, `show`
- `tests/test_board_model.py`, `tests/test_board_cli_basic.py`
- Update the script inventory in `docs/ARCHITECTURE.md`

## Interface

```python
# board_model.py (pydantic v2, frozen where practical)
Mode = Literal["media", "claims"]
ClaimKind = Literal["time", "place", "event", "source", "other"]
HypothesisId = Literal["H:authentic", "H:manipulated", "H:ai_generated"]

class TimeValue(BaseModel): start: datetime; end: datetime          # tz-aware, start <= end
class PlaceValue(BaseModel): lat: float | None = None; lon: float | None = None
                             radius_m: float | None = None; name: str | None = None
                             # either (lat, lon, radius_m > 0) or name
class Claim(BaseModel): id: str; kind: ClaimKind; text: str (1..300 chars)
                        value: TimeValue | PlaceValue | None
class Subject(BaseModel): files: list[InputRef]; claimed_context: str (<= 2000 chars)
class Evidence(BaseModel): ...      # all fields from EVIDENCE-RULES section 3; populated from M1-02
class OriginMerge(BaseModel): ...   # into, from_, file, file_sha256, why; populated from M1-04
class Board(BaseModel):
    mode: Mode
    run_id: str
    revision: int                   # incremented on every save
    subject: Subject
    claims: list[Claim]
    evidence: list[Evidence]
    merges: list[OriginMerge]

# board_store.py
BOARD_FILE = "board.json"
BOARD_SCHEMA = "irr.board/1"
def load_board(run: RunDir) -> Board          # reads the envelope; BadInputError if missing/invalid
def save_board(run: RunDir, board: Board, *, expected_revision: int) -> Board
    # refuses (BadInputError) if the file on disk has a different revision (concurrent edit);
    # writes atomically with revision + 1
def next_id(prefix: Literal["C", "E"], existing: Iterable[str]) -> str
```

CLI:

```
board.py init --run DIR --subject PATH [--subject PATH ...] --context TEXT [--mode media]
board.py claim add --run DIR --kind KIND --text TEXT [--value JSON]
board.py show --run DIR [--json]
```

- `init` creates the run directory with `RunDir.create` (run ID from the first subject unless
  `--run` names an existing empty directory with a valid run ID), copies subjects with
  `copy_input`, writes `board.json`. Fails with exit 2 if a board already exists.
- `claim add` validates `--value` against the kind (`time` → `TimeValue`, `place` → `PlaceValue`;
  others must not have a value), prints the new claim ID.
- `show` prints claims and (later) evidence counts; `--json` prints the board envelope.

## Acceptance criteria

1. `init` creates `input/` copies with correct hashes and a valid `board.json` envelope
   (`schema` `irr.board/1`, `revision` 1); running it again on the same run exits 2.
2. `claim add` assigns `C1`, `C2`, ... in order; IDs never reuse after reload.
3. Invalid values exit 2 with a precise message: naive datetimes, `start > end`, latitude outside
   [-90, 90], `radius_m <= 0`, place with neither coordinates nor name, value given for `event`.
4. Text longer than 300 characters is rejected (exit 2), not truncated.
5. `save_board` with a stale `expected_revision` raises `BadInputError` and leaves the file unchanged.
6. `show --json` output round-trips through `load_board` unchanged.
7. Board JSON is deterministic: same operations produce byte-identical `result` content
   (excluding envelope timestamps).

## Out of scope

Evidence (M1-02), gates (M1-03), merges and scoring (M1-04), verdicts (M1-05/06).

## Decisions

1. `Subject.claimed_context` is stored as `UntrustedText` (`{"text": ..., "untrusted": true}`,
   new in `irr_common/envelope.py`) instead of a bare string: the claimed context is external text
   (a caption or post), so SCRIPT-CONTRACT section 4 and CLAUDE.md rule 6 apply. Limit 2000
   characters, rejected (not truncated) above it; an empty context is allowed (media shared
   without a caption). See the `Subject` docstring.
2. Claim times are normalised to UTC on input and written with `Z`; only ISO-8601 strings are
   accepted (pydantic would otherwise read numbers as Unix timestamps). See `TimeValue`.
3. `PlaceValue` accepts a circle, a name, or both; partial coordinates are rejected; the name is
   at most 200 characters and not blank. Coordinates are strict finite numbers (no strings,
   booleans, NaN or infinity). See `PlaceValue`.
4. `init --run DIR`: a directory whose name is not a run ID is a directory for runs
   (`RunDir.create` makes `<DIR>/<run-id>`); a directory named as a run ID is used if it is empty
   and created with that ID if missing (instead of nesting a new run inside it). A run-ID
   directory that is not empty is refused (exit 2), as the spec requires. Documented in the
   `init` help.
5. `--mode` accepts only `media` until claims mode is designed (M8-00); the model already has
   `Mode = Literal["media", "claims"]`.
6. Subject files with identical content are recorded once (`copy_input` returns the same copy),
   in the order given. All subjects and the context length are checked before the run
   directory is created.
7. Interface additions: `parse_claim_value`, `add_claim` and `format_validation_error` in
   `board_model.py`; `board_path` and `load_board_envelope` in `board_store.py`. `next_id` is
   defined in `board_model.py` and re-exported from `board_store.py` (the spec's location).
8. `Evidence` and `OriginMerge` already carry every field of EVIDENCE-RULES sections 3 and 5 with
   shape checks only (ID and target patterns, finite strength >= 1, run-relative path, sha256,
   pointer syntax, `why` 1..500, sorted unique gate tags). Whether a target exists on the board
   is not checked at load time: M1-06 reports it as the `TARGET_UNKNOWN` violation.
9. `save_board` reads the on-disk revision and then writes atomically; the two steps are not
   locked (see the docstring). `load_board` and `save_board` refuse a `board.json` symlink and a
   board whose `run_id` (envelope or result) differs from the run directory's.
10. The relative-path check of `InputRef` became `envelope.check_run_relative_path` /
    `RunRelativePath`, reused by `Evidence.file` and `OriginMerge.file`.

11. Reviewer findings fixed: text that cannot be encoded as UTF-8 (lone surrogates from
    undecodable argv bytes) is rejected with exit 2 by `UntrustedText`, and `save_board` maps any
    leftover encoding failure to exit 2 before a file is created; `init` validates the context
    before creating the run. Times whose UTC conversion overflows (`0001-01-01T00:00+01:00`)
    exit 2. `show` drops control and format characters (ANSI escapes, bidi overrides,
    zero-width) from claim text and the context preview (`board.one_line`).
12. Evidence-auditor findings fixed (tests in `tests/adversarial/`): ISO-8601 is parsed with
    `datetime.fromisoformat`, so numeric strings are not read as Unix timestamps; subjects are
    deduplicated by sha256 before copying; `check_run_relative_path` also refuses colons (Windows
    drive paths) and control characters, and `init` refuses such subject file names before
    creating the run; pointers must use only `~0`/`~1` escapes; `RUN_ID_RE` uses ASCII digits;
    `add_claim` never reuses an ID that an evidence target still names; blank means "no visible
    character"; `revision` is a strict integer; board envelopes must have `tool` `board` and
    `inputs` equal to the subject files; `envelope._load_json` refuses duplicate keys and
    NaN/Infinity and maps digit-limit and recursion errors to exit 2 (part of B-003; the size
    limit is still open).
13. The add-time rules of EVIDENCE-RULES sections 3-4 that need no file are enforced by the
    `Evidence` model, so a hand-edited `board.json` cannot skip them: strength at most
    `KIND_CAPS[kind]`, `strength_requested` only with a clamped strength, `read` needs `quote`,
    `detector`/`computed` need `family`. `KIND_CAPS` therefore lives in `board_model.py`
    (M1-02's spec names it in `board_evidence.py`; M1-02 imports it).
14. Two auditor findings belong to later tasks and are strict `xfail` tests naming their owner:
    agent-set gate tags on load (M1-03 computes tags, M1-06 `check` reports `GATES_CHANGED`) and
    non-normalised origins (M1-02 `normalize_origin`). Noted in those specs under "Carried over".

15. Decisions 1 (claimed context as untrusted text), 3 (circle and name together) and 13
    (file-free add-time rules enforced at load) were approved by the maintainer on 2026-10-26.

## Outcome

`irr_common/board_model.py` (board, subject, claim, time/place values, evidence and merge
shapes, `add_claim`, `next_id`), `irr_common/board_store.py` (`board.json` as an `irr.board/1`
envelope, revision-checked atomic saves) and `scripts/board.py` (`init`, `claim add`, `show`).
Deviations: the claimed context is stored as untrusted text (Decision 1), and the Evidence model
already enforces the file-free add-time rules (Decision 13). Tests: `tests/test_board_model.py`,
`tests/test_board_cli_basic.py`, `tests/adversarial/test_board_*.py`.

## Follow-ups

- `save_board` has no lock: two writers that both read revision N within the same moment can
  both pass the check (last one wins). Add an exclusive lock file if concurrent agents on one
  run become realistic - by: any.
- `board.py init` requires an empty run directory. If `intake.py` (M2-06) creates the run before
  the board, `init` must accept a run that has intake outputs but no board - by: M2-00.
- Done: `PlaceValue` accepts a circle and a name together (Decision 3); the maintainer confirmed
  the inclusive reading on 2026-10-26 and EVIDENCE-RULES section 2 now says so.
- `Evidence.origin` checks only length; the origin forms of EVIDENCE-RULES section 5 belong to
  `normalize_origin` - by: M1-02.
- `PlaceValue.name` and claim text accept control characters (shown stripped by `show`); reject
  Unicode Cc characters at input if they cause trouble elsewhere - by: any.
- `envelope._load_json` still has no size limit (rest of B-003) - by: any.
