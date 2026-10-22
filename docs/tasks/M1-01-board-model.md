# M1-01: Board data model, persistence, claims

- Status: ready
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

## Outcome

## Follow-ups
