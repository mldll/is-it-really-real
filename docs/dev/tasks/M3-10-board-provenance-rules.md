# M3-10: Board rules for the provenance tags (conflict pair, `ORIGIN_AI` corroboration)

- Status: done (PR open for the maintainer: it changes `docs/EVIDENCE-RULES.md`)
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR stays open until the maintainer
  approves it)
- Depends on: M3-09
- Read first: `docs/decisions/0016-matching-timeline-and-provenance-tags.md` (sections 3, 4),
  `docs/EVIDENCE-RULES.md` (sections 7, 8.1, 10), `irr_common/board_rules.py`,
  `tests/test_board_verdict.py`, `tests/test_board_invariants.py`

## Goal

The verdict rules that use the M3 tags, before their predicates exist (M3-06), so the
predicates land on final rules (the order M2-12 → M2-07 followed in M2):

- `ORIGIN_TRACED` together with `C2PA_AI`, `ORIGIN_AI` or `META_AI` on any items is `CONFLICT`
  (backlog B-037), like `C2PA_CAPTURE` with them; and `C2PA_CAPTURE` together with `LOCAL_EDIT`
  is `CONFLICT` (the rest of B-049, ADR-0016 section 4).
- `ORIGIN_AI` decides `AI_GENERATED` only with corroboration from another outside canonical
  origin, under the same rule as `META_AI` (ADR-0016 section 3, ADR-0015 section 6).
- EVIDENCE-RULES section 7 rows for `NEAR_DUP`, `LOCAL_EDIT` (now from `irr.firstseen/1`),
  `EARLIER_COPY` (24 hours, time claims with a value only, B-043), `ORIGIN_TRACED` and
  `ORIGIN_AI` (no linked `read` item, B-015) state the conditions of ADR-0016 and drop
  "finalised in the milestone's `-00` spec"; walkthrough Q8 records the final 24 hours.

## Deliverables

- `irr_common/board_rules.py`: the conflict check reads `C2PA_CAPTURE` or `ORIGIN_TRACED`
  against `C2PA_AI`, `ORIGIN_AI`, `META_AI`, and `C2PA_CAPTURE` against `LOCAL_EDIT`; the
  conflict note names the pair;
  8.1 step 2 treats `ORIGIN_AI` like `META_AI` (each needs another supporting gate item with an
  outside canonical origin different from every `META_AI` and `ORIGIN_AI` item's).
- `docs/EVIDENCE-RULES.md` sections 7, 8.1 (steps 1, 2), 10 (I15: `ORIGIN_AI` without an outside
  corroboration never yields `AI_GENERATED`; I1 and I11 restated for the new pair);
  `docs/BOARD-WALKTHROUGH.md` (Q8 closed; Q10 extended to the second pair; demo output
  regenerated if a scenario changes).
- `scripts/dev/board_demo.py`: the stand-in predicates for M3 tags follow ADR-0016 (for example
  `LOCAL_EDIT` on the firstseen stand-in).
- Tests in `tests/test_board_verdict.py` (both pairs, every kind, corroboration cases) and
  `tests/test_board_invariants.py` (I15; the generator emits `ORIGIN_TRACED` and `ORIGIN_AI`).

## Interface

Conflict pairs (8.1 step 1, any items of any kind, target, direction and strength):

| Capture side | Against |
|---|---|
| `C2PA_CAPTURE` | `C2PA_AI`, `ORIGIN_AI`, `META_AI`, `LOCAL_EDIT` |
| `ORIGIN_TRACED` | `C2PA_AI`, `ORIGIN_AI`, `META_AI` |

Note text: `conflict: <capture tag> (E<n>) and <other tag> (E<m>) are shown by the cited
evidence; the verdict is UNVERIFIED until one is explained` (the existing wording, with the
pair's tags).

## Acceptance criteria

1. `ORIGIN_TRACED` on a supporting `H:authentic` item plus `META_AI` on any item → integrity
   `CONFLICT`, verdict `UNVERIFIED` with a note naming `ORIGIN_TRACED` and `META_AI`; the same
   with the AI tag on an `observed` or strength-1 item (8.0 exception).
2. `ORIGIN_AI` alone above `T` → integrity `UNKNOWN`, not `AI_GENERATED`; with a second
   supporting gate item of another outside origin → `AI_GENERATED`; with a second item of origin
   `agent`, `subject` or the `ORIGIN_AI` item's own origin → not.
3. `C2PA_AI` alone still decides `AI_GENERATED` (unchanged).
4. I15 holds on generated boards; I1-I14 still hold.
5. The section 7 table matches ADR-0016 word for word in conditions; a test pins the table's
   tag set to `GateTag` (as today).
6. `C2PA_CAPTURE` on any item plus `LOCAL_EDIT` on a supporting `H:manipulated` gate item above
   `T` → `CONFLICT`, not `MANIPULATED`.

## Out of scope

The predicates themselves (M3-06), `C2PA_AI_EDIT` in 8.1 step 3 (M3-11).

## Decisions

- **Conflict pairs.** They live in one table, `board_rules._CONFLICT_PAIRS`, each with its
  reason. The note keeps the existing form (`conflict: <capture> (E<n>) and <tag> (E<m>) are
  shown by the cited evidence; <reason>, so no verdict is given`) and joins every pair that
  holds with "; ". The spec's sample wording ("until one is explained") was not adopted: the
  existing tests and walkthrough use "so no verdict is given".
- **Where `LOCAL_EDIT` is reported.** `LOCAL_EDIT` joins the tags the conflict check reads on
  items of every kind. A `LOCAL_EDIT` on a weak item is therefore reported as "it still counts
  for the conflict check", like the AI tags; the expectation of
  `test_weak_item_with_a_misplaced_tag_is_not_told_to_cite_as_computed` changed accordingly.
- **Corroboration.** `META_AI` and `ORIGIN_AI` share one corroboration set: a supporting gate
  item with an outside counted origin that no `META_AI` or `ORIGIN_AI` item has. One such item
  corroborates both, and each tag gets its own gate use.
- **`C2PA_AI` alone.** `C2PA_AI` is now the only AI tag that decides alone (`_AI_STRONG_TAGS`).
  Tests that used `ORIGIN_AI` as a lone gate now use `C2PA_AI`:
  - `test_ai_generated_wins_over_manipulated`;
  - the `AI_GENERATED` row of `GATES`;
  - the `ORIGIN_AI` case of `test_confidence_high_needs_two_origins_and_2t`.

  `ORIGIN_AI` has its own tests.
- **Invariants.**
  - The I1 and I11 oracles read both pairs (`shows_conflict`, `CONFLICT_TAGS`).
  - The `ai-origin` template adds an outside corroborating page.
  - I15 is a property over generated boards: an `AI_GENERATED` without `C2PA_AI` always has a
    corroborating item of an outside origin outside the weak tags' origins. The generator
    already samples every `GateTag`, `ORIGIN_TRACED` and `ORIGIN_AI` included.
- **Demo.** The stand-in for the firstseen predicates now reads `archived_at` (renamed from
  `first_seen`) and gives `LOCAL_EDIT` for an `edited` copy archived before every
  near-duplicate copy of the record. The walkthrough output was regenerated (key name only).
- **Out of scope.** `C2PA_AI_EDIT` (M3-11) stays out of the conflict pairs, as the spec says.
  `C2PA_CAPTURE` and `C2PA_AI_EDIT` cannot both come from one store (a generative edit blocks
  `C2PA_CAPTURE`), but they could from two files of one subject (B-068).

- **Audit fix (medium).** The origins a corroborator must avoid are those of every item
  carrying `META_AI` or `ORIGIN_AI`, of any kind, target, direction or strength, not only of
  the supporting gate items. Otherwise the AI-statement page, cited as `observed`, at strength
  1, contradicting or for another target, corroborated itself; and two AI-statement pages
  corroborated each other at `high` confidence (7 attack tests). This was also a pre-existing
  gap of the `META_AI` rule. The I15 oracle uses the same set.
  - A review edit that had narrowed 8.1 step 2 to "supporting gate items" was reverted before
    the PR: the stricter wording is the one implemented.
  - I15 now says "without `C2PA_AI`".

## Outcome

- **Conflict pairs** (`C2PA_CAPTURE` or `ORIGIN_TRACED` with the AI tags; `C2PA_CAPTURE` with
  `LOCAL_EDIT`) are read on items of every kind, and the note names each pair.
- **`ORIGIN_AI`** decides `AI_GENERATED` only with an outside corroboration, like `META_AI`.
- **`docs/EVIDENCE-RULES.md`:** section 7 rows for the M3 tags state ADR-0016's conditions;
  8.1 steps 1-2 and I1, I11 and I15 are updated.
- **Walkthrough:** Q8 is closed (24 h) and Q10 is extended; the demo stand-in dates by
  `archived_at` and gives `LOCAL_EDIT`.
- **Reviewer:** approved, with non-blocking points fixed.
- **Evidence-auditor:** 1 real gap (fixed); 98 attacks hold
  (`tests/adversarial/test_board_m3_10_attacks.py`).

## Follow-ups

- **Conflict reason wording:** the `ORIGIN_TRACED` reason ("an attributed earliest copy says a
  person's capture") comes from ADR-0016 section 4 and says more than the predicate checks: a
  credit can name the person who generated an AI work. Revisit with the M3-06 predicate and the
  M3-08 cases.
