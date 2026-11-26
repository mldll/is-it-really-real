# M6-18: Fact-check and overlay rules (ADR-0030 sections 1-3)

- Status: in-progress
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

1. **"Touches the border"** is read on the compared overlap's block grid: a flagged block in the
   grid's outer row or column, or next to (4 neighbours) a block outside the overlap (the edge of
   a warped crop; `align.touches_border`). For a whole-frame copy this is the picture's border;
   for a crop it is the crop's edge. The 5 % is the share of the overlap's valid blocks (the same
   `area` as the 0.5 % region minimum). The overlay test runs only on a row `pixel_class` gives
   `edited` (so one connected region, 0.5-50 %, PSNR of the unflagged blocks at least 28 dB) and
   that `near_threshold` does not flag.
2. **An overlay row has no mask** (`local_difference` null): only `edited` rows write masks;
   `overlay_box` (the region's box in subject pixels) shows where the mark is, and its
   `alignment.psnr_db` is the PSNR over the unflagged blocks (as for `edited`, the comparison the
   class rests on). `match.py` records `overlay_max_area` among its thresholds and marks the row
   "(overlay at the border)" in its summary. `MatchCandidate` refuses a box without the flag and
   the flag without a box (a predicate error for a hand-written record); `firstseen.py` copies
   `overlay` onto the timeline row (null in older records), and `LOCAL_EDIT` refuses an overlay
   row also when its class says `edited`.
3. **Rating precedence.** `classify_rating` gives one class per rating, the first excluding class
   that matches. With the M5 order (`altered`, `ai_generated`, ..., `ambiguous` last) "This is
   not AI-generated" was `ai_generated` and "AI-Doctored" `altered`: harmless while only
   `FACTCHECK_MATCH` read the classes, but it would give `FACTCHECK_AI` on a denial and file
   "AI-Doctored" against the approved table. The order of `excluding` in
   `data/factcheck-ratings.json` is now `satire`, `mixed`, `true`, `ambiguous`, `ai_generated`,
   `altered`: the classes that give no tag first (their relative order kept, so "Half true" stays
   `mixed`), then `ai_generated` before `altered`. `FACTCHECK_MATCH` is unchanged (it needs class
   `false_context`, which no excluding word allows); a rating with an AI and an edit word
   ("Altered and AI-generated") is `ai_generated`. Cost: a rating such as "Fake: AI-generated"
   is `ambiguous` ("fake" is an ambiguous word) and gives no tag. Table version 2.
4. **The approved labels.** "Made With AI", "AI Plane Fire" and "AI-Doctored" are new
   `ai_generated` patterns; "Altered Image" (`altered`) and "Old Photo" (`false_context`) were
   already matched by `altered` and `old photo`, so no pattern was added for them (tests pin all
   five).
5. **R-2's "any other picture the page shows"** is any row carrying the page's reviews (every
   such row's picture came from the page with basis `listed` or `engine`), except a `named_by`
   row (a picture only the markup names, which the page does not show, ADR-0028 Q13). "All its
   reviews fall in one rating class" compares `classify_rating` of every review, so an
   unclassified rating (None) beside a classified one is two classes.
6. **The notes.** `FACTCHECK_AI` and `FACTCHECK_EDIT` notes are shown when the tag decides
   `AI_GENERATED` or `MANIPULATED` (deciding or secondary), in the form of the Interface; the
   `FACTCHECK_MATCH` note keeps "on a page whose own picture is this one". The report gains the
   note kinds `factcheck_ai` and `factcheck_edit` (untrusted, like `factcheck_match`), the tag
   sentences and the missing-hint wording.
7. **Stale hashes.** No committed fixture, recording, case or walkthrough stores
   `tools.factcheck_ratings_sha256` (tests write it from the installed table at run time), so
   nothing needed regenerating for the new table; the walkthrough's output blocks, the three
   golden reports and the e2e-0003 checkpoint were refreshed for the new missing-note wording.
8. **EVIDENCE-RULES beyond the approved blocks**, restating the approved rules where the document
   lists tags (no rule of its own): the "Rows near a limit" list names the two new tags (they
   hold every condition of `FACTCHECK_MATCH`), a sentence under the conflict table, I11 and I15
   name the new tags (I15 would otherwise be false), and the new invariant I25 (a deliverable).

## Outcome

## Follow-ups
