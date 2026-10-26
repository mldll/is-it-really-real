# M1-04: Origins, independence and scoring

- Status: in-progress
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

1. **Family-or-kind** (`board_rules.group_label`): `computed` and `detector` items group by
   family, `read`/`observed`/`inferred` items by kind, even when intake stored a family on them.
   Intake keeps accepting such a family (it is harmless now). The M1-02 strict `xfail` is a
   passing test.
2. **Mixed groups.** A `computed` and a `detector` item of one origin and family form one group
   (the key has no kind, as section 5 says; merging only lowers the score). The group's `kind`
   (a field added to `GroupContribution`) is the kind of its strongest item, ties going to the
   weaker kind, so a tie never takes detector output out of the detector cap. A detector item
   below a stronger computed item of its group adds nothing, so nothing escapes the cap.
3. **Closed family table: not now.** For `read`/`observed`/`inferred` the kind groups (1); for
   `detector` the aggregate cap bounds any split. For `computed` an agent can still split one
   output into invented families (`match`, `match-a`, ...) and count it several times. The fix
   needs the producing scripts (M2 onwards): each schema declares the families it measures, or
   the family is derived from the envelope. Recorded as a strict `xfail` owned by M2-00
   (`tests/adversarial/test_board_scoring_attacks.py`) and a follow-up below.
4. **Merge intake** is `board_evidence.add_merge` (same file rules as evidence; next to them).
   Origins are normalised first, so `domain:www.a.com` into `domain:a.com` is a self-merge. A
   merge "already holds" when both origins share a canonical origin: the same merge, the
   reverse merge, or one implied transitively. Origins need no evidence yet.
5. **Scored targets**: every claim (by number), then the three hypotheses, then any evidence
   target not on the board (a `check` violation, still shown); a target without evidence
   scores 0.
6. **Determinism**: groups sorted by `(direction, origin, family_or_kind)`, evidence IDs by
   number, score summed with `math.fsum`; union-find roots are always the smallest member, so
   neither merge order nor the side of a merge matters.
7. `board.py show` lists merges (`<from> copies <into> (<file>)`).

## Outcome

## Follow-ups

- (M2-00) Check the family of `computed` items against the cited output (per-schema declared
  families, or derived from the envelope), so one output cannot count once per invented
  family; turn `test_invented_families_do_not_multiply_one_computed_output` into a passing test.
