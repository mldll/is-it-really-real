# M1-04: Origins, independence and scoring

- Status: done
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
    family_or_kind: str; kind: str                     # added in M1-04 (Decision 2)
    detector_contribution: float                       # added in M1-04 (Decision 2)
    evidence_ids: list[str]                            # sorted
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
scaled values in `contribution`. (As built, only each group's detector excess is scaled:
Decision 2.)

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
2. **Mixed groups and the detector cap.** The group key is section 5's, without the kind, so a
   `computed` and a `detector` item of one origin and family are one group. Inside a group the
   weight `ln(max)` is split (`board_rules._split`): `ln` of the strongest non-detector item,
   plus the excess of the strongest item over it when that item is detector output. Only the
   excess shares the detector cap. Two earlier versions failed review: labelling a mixed group
   by its strongest item let a detector item pull computed or read evidence under the cap, so
   adding a contradiction *raised* the score (reviewer); putting the kind into the key fixed
   that but counted one origin and family twice, against section 5 and I3 (evidence-auditor).
   The split satisfies both, keeps every direction's total non-decreasing when an item is added
   (property test) and changes no rule. `GroupContribution` gains `kind` (the strongest item's
   kind, ties naming the weaker kind) and `detector_contribution` (the scaled excess).
3. **Exact arithmetic.** Parts, sums and the cap are `fractions.Fraction` values built from the
   float logarithms (exact), and each score is rounded to a float once. A float version failed
   the evidence-auditor three times: scaled detector parts could sum to ln 5 plus one ulp and
   lift a score over `T`; the clamp loop correcting that could hang; and the rounded split
   parts did not add up to `ln(max)`, so adding a supporting item could lower a score below `T`.
   With exact sums the cap holds exactly, nothing loops, and the property tests compare
   exactly (no tolerance). Cost is negligible (2000 items in 0.03 s).
   Consequence of the split, by design: when the detector cap is active, adding a `computed`
   item weaker than a detector item of its group can raise the score (up to the group's
   maximum), because that weight is not detector output; the group still counts at most
   `ln(max)` (I3). Tie-break of `kind`: in a tie the non-detector kind names the group (the
   weight sits in the non-detector part), among non-detectors the weaker kind.
4. **Closed family table: not now.** For `read`/`observed`/`inferred` the kind groups (1); for
   `detector` the aggregate cap bounds any split. For `computed` an agent can still split one
   output into invented families (`match`, `match-a`, ...) and count it several times. The fix
   needs the producing scripts (M2 onwards): each schema declares the families it measures, or
   the family is derived from the envelope. Recorded as a strict `xfail` owned by M2-00
   (`tests/adversarial/test_board_scoring_attacks.py`) and a follow-up below.
5. **Merge intake** is `board_evidence.add_merge` (same file rules as evidence; next to them).
   Origins are normalised first, so `domain:www.a.com` into `domain:a.com` is a self-merge. A
   merge "already holds" when both origins share a canonical origin: the same merge, the
   reverse merge, or one implied transitively. Origins need no evidence yet.
6. **Scored targets**: every claim (by number), then the three hypotheses, then any evidence
   target not on the board (a `check` violation, still shown); a target without evidence
   scores 0.
7. **Determinism**: groups sorted by `(direction, origin, family_or_kind)`, evidence IDs by
   number, score one exact `Fraction` sum rounded once (Decision 3); union-find roots are always the smallest member, so
   neither merge order nor the side of a merge matters.
8. `board.py show` lists merges (`<from> copies <into> (<file>)`).
9. **M1-02 fix found by the auditor:** `resolve_cited_file` maps an `OSError` on the cited path
   (a name over the file system's limit) to exit 2; it exited 70 for `evidence add` and
   `origins merge`.

## Outcome

`irr_common/board_rules.py` holds `canonical_origins` (union-find, smallest member) and
`score_targets` (section 5 grouping, group maximum, detector cap on each group's detector
excess, exact rational sums rounded once). `board_evidence.add_merge` and `board.py origins merge`
record merges with the evidence file rules; `show` lists them. Deviations from the Interface:
`GroupContribution` gains `kind` and `detector_contribution` (Decisions 2-3). Also fixed an M1-02
exit-70 path in `resolve_cited_file` (Decision 9).

## Follow-ups

- (M2-00) Check the family of `computed` items against the cited output (per-schema declared
  families, or derived from the envelope), so one output cannot count once per invented
  family; turn `test_invented_families_do_not_multiply_one_computed_output` into a passing test.
- (M1-08) Show the maintainer that a merge's cited file is checked for existence, place and
  hash only, never content: an agent can merge two independent contradicting origins citing
  any file and so weaken a contradiction. Decide whether merges need a content rule (e.g. the
  file must be fetched from one of the two origins, once B-013 records URLs).
- (M3-00, with B-013) Origins of `observed`/`inferred` items are agent-typed too; the same weak
  evidence filed under invented origins forms several groups (bounded by the kind caps).
- (M1-05) Use `TargetScore.score` for thresholds, never a re-added sum of the rounded group
  fields (`contribution`, `detector_contribution`), which can differ in the last digit.
- (any) `FAMILY_RE` could refuse kind names (`read`, `observed`, `inferred`) as families; today
  such a family joins that kind's group, which can only undercount.
- (M1-06) `check` could report self-merges and duplicate merges in a hand-edited `board.json`
  (scoring handles them harmlessly).
