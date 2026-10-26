# M1-04: Origins, independence and scoring

- Status: ready
- Tags: none
- Depends on: M1-03
- Read first: `docs/EVIDENCE-RULES.md` (sections 4-6, invariants I3 and I4)

## Goal

Scores reflect independent evidence only: copies from one origin count once, declared copy
relationships between origins are respected, detector output has a bounded total effect, and
the result does not depend on the order of operations.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/board_rules.py` (scoring part)
- `board.py origins merge` subcommand
- `tests/test_board_scoring.py`

## Interface

```python
T = math.log(10)
DETECTOR_AGGREGATE_CAP = math.log(5)

class GroupContribution(BaseModel):
    target: str; direction: str; origin: str          # canonical origin
    family_or_kind: str; evidence_ids: list[str]       # sorted
    strength: float                                    # max of the group, after caps
    contribution: float                                # signed ln(strength), after detector cap share

class TargetScore(BaseModel):
    target: str; score: float; groups: list[GroupContribution]   # groups sorted deterministically

def canonical_origins(board: Board) -> dict[str, str]
    # union-find over merges; representative = lexicographically smallest member
def score_targets(board: Board) -> dict[str, TargetScore]
```

CLI:

```
board.py origins merge --run DIR --into ORIGIN --from ORIGIN --file REL --why TEXT
```

The cited file follows the same validation as evidence files (inside the run, hashed). Merging an
origin into itself, or creating a merge that already holds, exits 2.

Detector cap: within each target and direction, if the sum of `detector` group contributions
exceeds ln(5), scale those contributions proportionally so their sum equals ln(5); record the
scaled values in `contribution`.

## Acceptance criteria

1. Five `read` items with strengths 3, 9, 4, 9, 2 from `domain:a.com` supporting C1 with the same
   family/kind produce one group with strength 9 and score ln(9).
2. The same five items spread over five domains produce score ln(3·9·4·9·2).
3. After `origins merge --into domain:a.com --from domain:b.com`, items from both collapse into
   one group; merges are transitive (a←b, b←c gives one group).
4. Supports and contradicts are grouped separately and subtract.
5. Four `detector` groups of strength 3 each in one direction contribute exactly ln(5) in total.
6. Scores, groups and canonical origins are identical for every permutation of evidence and merge
   insertion order (Hypothesis property test, invariant I4).
7. Merge validation: missing file, file outside run, self-merge and duplicate merge exit 2.

## Carried over

From M1-02:

- `tests/adversarial/test_board_evidence_attacks.py::test_family_on_read_items_does_not_split_one_origin`
  is a strict `xfail`: intake stores a `family` on `read`/`observed`/`inferred` items; grouping
  must use the kind for those kinds (or intake must refuse the family). Drop the marker.
- Families are spelled canonically (`board_model.FAMILY_RE`) but not from a closed table;
  decide whether one is needed.

## Out of scope

Statuses, gates in verdicts, confidence (M1-05).

## Decisions

## Outcome

## Follow-ups
