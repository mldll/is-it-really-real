# M6-18: Fact-check and overlay rules (ADR-0030 sections 1-3)

- Status: awaiting-maintainer (implementation merged in PR #154; the maintainer accepted Decision 8 and decided
  Follow-ups 1-3 on 2026-11-26, ADR-0030 section 11; the follow-up PR #155 waits for the approval of wording R-10)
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

9. **Contracted negations** (reviewer and evidence-auditor, finding B1). Under R-3 a class decides
   alone, so a denial missing from `ambiguous` was a wrong verdict ("This photo hasn't been
   altered" gave `FACTCHECK_EDIT`, "We couldn't find evidence it was AI-generated" gave
   `FACTCHECK_AI`). Added to `ambiguous`: hasn't, haven't, hadn't, couldn't, can't, cannot,
   don't, won't, wouldn't, shouldn't, each with and without the apostrophe. Only tags are
   withheld by this. "without" and "nothing" were left out: "Shared without context" is a
   false-context label.

10. **Follow-up round** (maintainer, 2026-11-26, after PR #154; ADR-0030 section 11). Decision 8's
   restating edits are accepted as merged. Follow-up 1: option (a), an overlay row withholds
   `ORIGIN_TRACED` exactly where an `edited` row does (`gates/firstseen._edited_or_overlay`).
   First round (superseded for Follow-ups 2 and 3 by the second round below):
   Follow-up 2: denial phrases in `ambiguous` (ratings table version 3). The phrases are
   "wrongly", "falsely" and "incorrectly", each followed by "labelled", "labeled", "described",
   "claimed" or "called"; then "unfounded" and "nope". The question offered bare "wrongly"; the
   phrases are used instead, so a later false-context pattern such as "falsely attributed" is
   not withheld. "Made with AI? Untrue" stays a stated cost.
   Follow-up 3: the R-2 body-picture alternative requires `tie_url(R.url) ==
   tie_url(page_final_url)`; a picture R names and the lead pictures are unchanged. The three
   strict xfails are now tests. New tests:
   `test_the_denial_phrases_leave_other_ratings_their_class` and
   `test_held_the_review_of_the_page_itself_still_lends_its_rating`. The EVIDENCE-RULES wording
   is drafted as ADR-0030 "Wording R-10" for approval. After the review and audit of the
   follow-up: each phrase is also listed with a hyphen ("wrongly-labelled"; normalisation keeps
   dashes, auditor), `scripts/dev/factcheck_tables.why_no_factcheck` applies the same-page
   condition (reviewer, blocking), and the cost on false-context ratings that use a listed
   phrase was stated in ADR-0030 and pinned by a test (reviewer, blocking); the second round
   removed both the phrases and that cost.
   Second round (maintainer, 2026-11-26, from the decision brief with the measured before and
   after): items 2 and 3 changed to option (a). The phrases left `ambiguous`; the table's new
   `denials` list ("wrongly", "falsely", "incorrectly", "mistakenly", "erroneously",
   "mislabel*", "untrue", "incorrect", "baseless", "unfounded", "nope") makes a rating of class
   `ai_generated` or `altered` `ambiguous`, and is never read for another class
   (`factcheck_rules.classify_rating`). The same-page check compares `gates.match.page_key`
   (fragment dropped, repeated and trailing slashes merged). Checked on real data: the five
   M6-05 review pages (R2-R6, fetched 2026-11-26) carry one review each whose `url` is the page's
   own, and the recorded Snopes page writes `//fact-check/`. R-10 was redrafted from the
   resulting EVIDENCE-RULES diff.

## Outcome

Implemented R-1 to R-3 with tests for every acceptance criterion (`tests/test_m6_18_overlay.py`,
`tests/test_m6_18_factcheck.py`; R-2 flips four tests that pinned "a second picture of the page
gives no tag"). The approved EVIDENCE-RULES sentences are in the file word for word (AC6). Besides
them, the document restates the rules where it lists tags (Decision 8): the "Rows near a limit" list,
a sentence under the conflict table, the display condition of the notes, I11, I15 and the new I25.
These edits go beyond the approved wording, so the PR is left for the maintainer (ADR-0030,
"Merge").

Reviewer: changes required. Its finding on negations is fixed (Decision 9). The `ORIGIN_TRACED`
finding is a question for the maintainer (Follow-ups 1). Its non-blocking items are in
Follow-ups.

Evidence-auditor (AC5): every adversarial suite that existed before passes. The audit file is
`tests/adversarial/test_board_m6_18_attacks.py`. Its bug B1 is fixed (Decision 9), and its
tests pass. Q1-Q3 were strict xfails for the maintainer (Follow-ups 1-3); decided on 2026-11-26
(Decision 10), they are now tests.

Follow-up PR (ADR-0030 section 11, decided by the maintainer on 2026-11-26): overlay rows withhold
`ORIGIN_TRACED` (`gates/firstseen.py`), denial phrases in the ratings table (version 3), and the
same-page condition for R-2's body pictures (`gates/match.py`, `scripts/dev/factcheck_tables.py`).
In a second round the denials moved to a `denials` list read only for AI and edit ratings,
and the same-page comparison ignores fragments and repeated or trailing slashes. The
EVIDENCE-RULES wording is drafted as ADR-0030 "Wording R-10". The PR waits for the
maintainer's approval of it; then this task is done.

## Follow-ups

1. **Decided (a), ADR-0030 section 11 (1).** **An overlay row no longer withholds `ORIGIN_TRACED`** (B-138 a and b;
   `test_an_overlay_copy_withholds_origin_traced_as_the_edited_row_did`). While classed `edited`,
   a stamped copy archived no later than the credited earliest copy, or one whose lookup failed,
   withheld `ORIGIN_TRACED`. As `near_duplicate` it does not, so `AUTHENTIC` can pass where it
   could not before. R-1 says the row "counts like any `NEAR_DUP` class". ADR-0030's
   Consequences ("withholds nothing it withheld before as an `edited` row only through
   `LOCAL_EDIT`") can be read either way. Options:
   - (a) Overlay rows withhold `ORIGIN_TRACED` as `edited` rows do. This is stricter, and changes
     the `ORIGIN_TRACED` row's text. Recommended: it never eases a verdict.
   - (b) Accept it as a stated cost.
2. **Decided: a denial list for AI and edit ratings (second round; see Follow-up 10), ADR-0030 section 11 (2).** **Denials without a listed negation word** (auditor Q1,
   `test_a_lexical_denial_gives_no_factcheck_tag`). "Wrongly labelled as AI-generated", "Falsely
   claimed to be altered", "... are unfounded", "AI-generated? Nope." still give `FACTCHECK_AI` or
   `FACTCHECK_EDIT`. Adding "incorrect" or "untrue" to `ambiguous` would also withhold
   false-context ratings such as "Incorrect".
3. **Decided: require the same page, compared by `page_key` (second round; see Follow-up 11), ADR-0030 section 11 (3).** **A review of another page** (auditor Q3, reviewer non-blocking 1;
   `test_a_body_picture_takes_no_rating_of_a_review_about_another_page`). A page's only
   ClaimReview whose `url` is another article of the same fact-checker lends its rating to every
   body picture under R-2. The rule checks the publisher, not the page. An option is to require
   R's `url`, compared after `tie_url`, to be the page's own final URL for the R-2 alternative.
4. The 5 % limit and the border test carry no near-limit margin. A row at 4.9 % can be `edited`
   on another OpenCV build. This is within R-1 ("the existing flags"); review it beside M6-19's
   1.5 % flag.
5. EVIDENCE-RULES 8.3 step 0 does not list `FACTCHECK_AI` or `FACTCHECK_EDIT` among the tags whose
   loss could let a stronger verdict through. These are examples, but the list should be
   completed with the maintainer's next wording change.
6. `MatchCandidate` ties `overlay_box` to `overlay` but not `overlay` to `near_duplicate`. A
   hand-written `identical` row with `overlay: true` validates. `LOCAL_EDIT` still refuses it, so
   this is harmless.
7. `scripts/dev/factcheck_tables.py` (`why_no_factcheck`) explains only `FACTCHECK_MATCH`. For an AI
   or edit review the dev table says "no false_context review".
8. For a video, `match.best` ranks an `edited` keyframe before an overlay `near_duplicate` one.
   It can also drop `overlay` when that row ties with a hash-only `near_duplicate`. The class
   itself is unchanged.
9. Two domains of one publisher (AP `ap.org` and `apnews.com`; Reuters) count as two origins, so
   two reviews of one publisher give `high` confidence. This was already the case for
   `FACTCHECK_MATCH`.
10. **Decided (second round, option (a)), ADR-0030 section 11 (2).** The denial list
    itself. The first round's phrases in `ambiguous` took `FACTCHECK_MATCH` from false-context
    ratings that use them and missed other wordings; the `denials` list is read only for
    `ai_generated` and `altered`.
11. **Decided (second round, option (a)), ADR-0030 section 11 (3).** The same-page comparison
    was exact after `tie_url`, and the recorded Snopes page failed it (`//fact-check/`);
    `page_key` merges the fragment and repeated and trailing slashes.
12. Second-round audit. Two findings were fixed:
    - Three invisible nonspacing marks survived cleaning, so `Wrong͏ly labelled as
      AI-generated` (U+034F inside the word) decided `AI_GENERATED`. `untrusted.INVISIBLE_CHARS`
      now strips U+034F, U+17B4-17B5, U+180B-180D and U+180F, for every untrusted text.
    - The split spellings of the listed `mislabel*` ("mis-label*", "mis label*") were missed.
      They are added to the table.
13. **Decided: English only for now, a stated cost** (maintainer, 2026-11-26). **Denials in the
    table's other languages** (pinned by `test_a_denial_in_another_language_still_gives_factcheck_ai`). `denials` holds English words,
    while the `ai_generated` class reads five more languages. "Faussement présenté comme généré
    par IA" and "Fälschlicherweise als KI-generiert bezeichnet" give `FACTCHECK_AI`.
    - The option kept for later: add the plain equivalents (fr faussement, à tort; de fälschlicherweise,
      irrtümlich; es falsamente, erróneamente; pt falsamente, erroneamente).
    - Like the English words, they would be read only for AI and edit ratings.

