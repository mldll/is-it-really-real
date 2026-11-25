# M6-18: Fact-check and overlay rules (ADR-0030 sections 1-3)

- Status: ready
- Tags: none (rule texts approved in M6-11; a maintainer-role session may merge when EVIDENCE-RULES equals the
  approved wording, `docs/dev/WORKFLOW.md`)
- Depends on: M6-11
- Read first: ADR-0030; M6-11 "Rule texts for approval" R-1, R-2, R-3; EVIDENCE-RULES section 7 (`NEAR_DUP`,
  `LOCAL_EDIT`, `FACTCHECK_MATCH`), 8.1; `scripts/irr_common/align.py`, `match.py`, `gates/factcheck.py`,
  `factcheck_rules.py`, `data/factcheck-ratings.json`, `board_rules.py`

## Goal

Implement R-1 (a border overlay is `near_duplicate` with `overlay: true`, never `LOCAL_EDIT`), R-2 (a review's own
picture qualifies for `FACTCHECK_MATCH` when the page has one review or one rating class) and R-3 (`FACTCHECK_AI`,
`FACTCHECK_EDIT`), with EVIDENCE-RULES changed word for word as approved. On M6-05's shapes: R2's branded copy gives
`EARLIER_COPY`; R3's review copy gives `FACTCHECK_MATCH`; R4/R5's reviews `FACTCHECK_AI`; R6's `FACTCHECK_EDIT`.

## Deliverables

- `align.py`/`match.py`: the overlay classification (one connected differing region touching the border, at most 5 %
  of the overlap; never for a row near a limit); the row fields `overlay`, `overlay_box`; `match_model.py` schema.
- Gates: `NEAR_DUP` and `EARLIER_COPY` accept overlay rows; `LOCAL_EDIT` refuses them; `FACTCHECK_MATCH` with the
  page-picture alternative; new `FACTCHECK_AI` and `FACTCHECK_EDIT` predicates; 8.1 steps 1-3 and the notes;
  `data/factcheck-ratings.json` entries for the labels met (with its sha in records as today).
- EVIDENCE-RULES: the approved wording of R-1 to R-3, and the invariants list (section 10) extended.
- `references/evidence-for-agents.md` and `reading-results.md`: the new tags and the overlay field.
- ADR-0016 and ADR-0026 get "amended by ADR-0030 sections 1-3" notes.
- Recorded match outputs, fixtures and walkthrough cases that carry `tools.factcheck_ratings_sha256` are refreshed
  for the new ratings table (or regenerated), so no test passes on a stale hash.

## Interface

- `irr.match/1` rows: `overlay: bool` (default false), `overlay_box: [x, y, w, h]` when true; schema version noted.
- Gate tags `FACTCHECK_AI`, `FACTCHECK_EDIT`; notes in "What a contradiction rests on" form:
  `FACTCHECK_AI (E<n>): <publisher> rates "<claim reviewed>" as "<rating>" on a page that shows this picture (<URL>)`,
  the same for `FACTCHECK_EDIT`.

## Acceptance criteria

1. (R2) A synthetic pair whose only difference is a logo in a corner (2.6 % of the overlap): `near_duplicate`,
   `overlay: true`; the firstseen row gives `EARLIER_COPY` against a later time claim; never `LOCAL_EDIT`.
2. The same difference away from the border, or above 5 %, or two regions: `edited` as today.
3. (R3) A review page with one ClaimReview naming no picture, a stamped `og:image`, and the subject shown in the body:
   `FACTCHECK_MATCH` on the body picture's row; with two reviews in different rating classes: none.
4. (R4, R5, R6) Ratings "Made With AI" / "AI Plane Fire" give `FACTCHECK_AI`, decide `AI_GENERATED` (medium) alone; "Altered
   Image" gives `FACTCHECK_EDIT`, decides `MANIPULATED` (medium) alone; both conflict with `C2PA_CAPTURE` as
   specified; mirrored excluding classes hold.
5. The adversarial suites still pass; the `evidence-auditor` subagent finds no verdict the amended rules forbid.
6. EVIDENCE-RULES equals the approved wording (diff checked against M6-11 R-1 to R-3).

## Out of scope

Video frames and alignment (M6-19); signature time and clamps (M6-20).

## Decisions

## Outcome

## Follow-ups
