# M7-05: Board rules of ADR-0032

- Status: done
- Tags: none
- Depends on: M7-00 (ADR-0032 accepted)
- Read first: `docs/decisions/0032-rule-decisions-carried-into-m7.md`, `docs/EVIDENCE-RULES.md` (section 5 step 4,
  section 7, 8.1 steps 1 and 2, 8.3 steps 0 and 5, section 9), `docs/decisions/0029-open-notes-and-two-origin-ai.md`,
  `docs/decisions/0031-rule-decisions-from-m6-12.md`, `docs/SCRIPT-CONTRACT.md` (section 9, output guards)

## Goal

The board, `match.py` and the run directory apply the twelve decisions of ADR-0032. `docs/EVIDENCE-RULES.md` states
them, with the three wording changes W1-W3. The strict xfails that pinned each gap pass as tests or are removed with
their gap. Every decision only lowers or keeps a verdict, except Q9, which gives a motion-only keyframe row its copy
class. This is the last code change to the rules before the frozen benchmark build (M7-06).

## Deliverables

- `irr_common/board_*` and `irr_common/gates/*` (exact modules found by the implementer): Q1, Q2, Q3, Q4, Q5, Q6,
  Q8, Q10, Q11, Q12.
- `irr_common/align.py` or `match.py` (`_best_outcome` and the sampled-frame path of M6-19): Q9.
- `irr_common/rundir.py` (`write_output`, `check_rerun`): the Q2 and Q7 output guards; `firstseen.py` (default
  output path): Q7.
- `docs/EVIDENCE-RULES.md`: every decision and W1-W3; invariants in section 10 for the new rules.
- `docs/SCRIPT-CONTRACT.md` section 9: the two new guards; the sentence "only a re-run on the same match record
  replaces a timeline" goes.
- `docs/ARCHITECTURE.md` (timeline paths).
- `skills/is-it-really-real/references/evidence-for-agents.md` and `reading-results.md` (the new notes and remedies;
  the outage remedy now names the new path).
- `firstseen.py --help`.
- `SKILL.md` where a step's command changes (Q7's re-run path).
- `docs/dev/validation/README.md` ("Re-checking fixes on recorded runs": a live timeline re-run writes a new
  path, and copies of runs whose ledger holds superseded timeline lines cannot be re-measured).
- Tests that assert supersession move to the decided behaviour: `tests/test_board_uncited_timelines.py`,
  `tests/adversarial/test_board_m5_05_attacks.py`, `tests/adversarial/test_board_m6_17_attacks.py`,
  `tests/test_output_guard.py`, and any other the change makes fail. Each change is listed in the PR.
- Tests: one per acceptance criterion; the strict xfails named below become passing tests.

## Interface

- **Q1.** In the "every subject file is measured" check, a latest `irr.intake/1` record whose file entry has
  `metadata.extractor == "none"` does not measure that file. Predicate-error reason:
  `no metadata extractor read this subject file (extractor none): install exiftool and run intake.py again`. A C2PA
  `read_error` alone does not change measuring.
- **Q2.** A latest intake record whose `metadata.extractor` is `pillow` or `none` measures a file only when no
  latest `irr.intake/1` output of the run holds an `exiftool` reading of that file (matched by the file's sha256),
  whatever tables it was made with. Reason: `an exiftool reading of this subject file exists in the run: run
  intake.py again with exiftool`. Output guard: `write_output` (through `check_rerun`, which reads the old record
  before writing) refuses, with exit 4, an `irr.intake/1` output that replaces a recorded one in which a subject
  file has an `exiftool` reading while the new one reads that file with `pillow` or `none` (`refused: <path> holds
  an exiftool reading of <file>; run intake.py with exiftool, or write the fallback reading to another path`).
- **Q3.** Every `NEAR_LIMIT_HOLD` shown in a latest `irr.firstseen/1` output of the run, cited or not, removes
  from the AI corroboration (8.1 step 2) both origins the row can stand for: its `row_origin` (the origin a cited
  hold removes today, `_View.hold_origin`) and, when the row was read from a page, the page's canonical origin
  (Q4). A cited hold removes the same two.
- **Q4.** For the AI corroboration only, the origin of an `ORIGIN_AI` tag is the canonical origin of the page its
  statement was read from (the row's `page_url` after redirects), whatever `page_origin_basis` says. Scoring, other
  gates and `check`'s origin comparison keep `row_origin`.
- **Q5.** The two origins of the AI corroboration are counted over supporting gate items for `H:ai_generated` that
  carry `C2PA_AI`, `META_AI`, `ORIGIN_AI`, `WATERMARK_AI` or `FACTCHECK_AI`, and `read` items whose quote passed the
  quote check. A `computed`, `observed` or `detector` item without one of these tags counts as no origin. The open
  note for `H:ai_generated` names the rule (`... needs a second origin that says it is AI-generated ...`).
- **Q6.** 8.3 step 5 withholds `AUTHENTIC` while a latest `irr.match/1` output of the run, cited or not, holds a row
  of a class above `different` whose candidate no latest `irr.firstseen/1` output of the run covers. "Covers" means
  the timeline's inputs name that match record and its rows include the candidate's ID. Note:
  `missing: AUTHENTIC needs a recorded timeline of every copy the run matched: <match file> candidate <id> has none;
  run firstseen.py on <match file>`, one per match file, naming the first uncovered candidate. Rows near a limit
  count as copies here.
- **Q7 (b').** `RunDir.write_output` refuses, with exit 4, to replace a recorded output of schema
  `irr.firstseen/1` (`refused: <path> holds a recorded timeline; every timeline of a run is kept (ADR-0032 Q7):
  write to a new path`). `firstseen.py` without `--out` writes to the first free path of
  `timeline/firstseen-<sha8>.json`, `timeline/firstseen-<sha8>-2.json`, and so on. A ledger with more than one
  `irr.firstseen/1` line at one path is a predicate error: `a superseded timeline at <path> can no longer be read:
  start a new run`. `--stop-test` keeps writing nothing. **Outage lift:** a hold that an older latest timeline
  shows because a candidate's lookup answered `unavailable` (`NEAR_LIMIT_HOLD` or `TRACED_HOLD` from an outage, not
  from a near-limit class) is not read when a later latest timeline (later ledger line) on the same match record
  (equal `inputs` hash of the `irr.match/1` record) holds an answered lookup (`archived`, `none` or
  `digest_mismatch`) for the same candidate. Every other tag of the older timeline stays.
- **Q8.** In "Rows near a limit", a row flagged small-residual with class `edited` counts as a copy wherever a copy
  withholds a tag (another row's `LOCAL_EDIT` and the rest of that list), in addition to what it withholds as an
  `edited` row (`ORIGIN_TRACED`, B-138 (b)). It never counts as a copy that gives a tag (`EARLIER_COPY`, an earliest
  copy's `ORIGIN_AI` or `ORIGIN_TRACED`). Its own `LOCAL_EDIT` stays withheld (M6-19).
- **Q9.** For a video subject, a candidate whose best keyframe outcome is `edited` or hash-only is also compared
  with the sampled frames near the keyframes, within the M6-19 frame limits. The row keeps the better class, where
  the order is `match.py`'s existing class order, and records which frame gave it, as M6-19 rows do.
- **Q10.** Section 5 step 4's subject-file origin table gains `match/frames/` with group `schema:irr.intake/1`.
- **Q11.** New `check` violation `WITHDRAWAL_UNRECORDED`, in both directions `report.py` already compares: a
  withdrawn item with no latest ledger-recorded `board/withdraw-E<n>.json` whose content matches the withdrawal in
  `board.json`, and a recorded withdrawal record whose item is not withdrawn. `report.py` and `check` share one
  helper. `verdict` refuses, as for every violation. The hint names the remedy (`withdraw the item again with
  board.py withdraw`).
- **Q12.** `family_splits` (the `FAMILY_SPLIT` board check) leaves withdrawn items out.
- **W1-W3.** Wording only: W1 is section 7 `ORIGIN_TRACED`, credit lines read from the page's content text without
  page chrome; W2 is 8.3 step 0, adding `FACTCHECK_AI` and `FACTCHECK_EDIT` to the list of tags whose loss could let
  a stronger verdict through; W3 is section 9 `STRENGTH_UNCLAMPED`, adding that whether the record signs the claim's
  value is read too.

## Acceptance criteria

1. Q1: an intake record with `extractor: none` for a subject file gives a predicate error, so the verdict is
   `UNVERIFIED`. The same record with `extractor: exiftool` and a C2PA `read_error` does not. Strict xfail
   `test_an_intake_record_that_read_nothing_measures_the_subject` passes (rewritten to the decided behaviour).
2. Q2: `intake.py` without exiftool, re-run onto the default path over an exiftool record of the same file, exits 4
   and leaves the record. The same fallback written to another path gives a predicate error while the exiftool
   record (made with another AI-rules table) is a latest output. A run with only a Pillow reading still measures
   the file, unchanged from today.
3. Q3: an uncited `NEAR_LIMIT_HOLD` row of a latest timeline removes its row origin and its page origin from the AI
   corroboration. The verdict is equal whether the row is cited by a `computed` item or not cited (an `inferred`
   citing item meets B-255 and is not used here).
4. Q4: strict xfail `test_origin_ai_read_from_a_page_without_origin_basis_and_a_quote_of_it_are_one_site` passes.
   The row's `EARLIER_COPY` origin is unchanged.
5. Q5: a watermark plus an outside `computed` item without an AI tag does not give `AI_GENERATED`. The four
   `e2e-0002` variants keep their expected verdicts.
6. Q6: strict xfail `test_a_capture_with_only_stop_tested_copies_hides_an_earlier_edited_variant` passes. The same
   board with a timeline over the match record gives `CONFLICT` as before. `OUT_OF_CONTEXT` and `AI_GENERATED` are
   never withheld by this rule.
7. Q7: replacing a recorded timeline is refused with exit 4. `firstseen.py` run twice on one match record writes two
   paths, and both count in the conflict check. Strict xfail
   `test_a_rerun_on_the_same_match_record_after_the_archive_lost_a_capture` passes: the second run lands on a new
   path, and the first record's `ORIGIN_AI` still gives `CONFLICT`. A hand-made ledger with two firstseen lines at
   one path gives the predicate error. Outage lift: a first timeline whose earliest candidate's lookup was
   `unavailable` (a hold) and a second on the same match record that answers it give the verdict the second alone
   gives. The same second timeline on another match record lifts nothing.
8. Q8: strict xfail `test_held_a_small_residual_row_withholds_the_same_tags_on_either_build` passes.
9. Q9: strict xfail `test_held_an_edited_keyframe_row_is_checked_against_the_frames_between_keyframes` passes. A
   real local edit on a video frame (a synthetic fixture with an inserted object) stays `edited`.
10. Q10: a detector item citing `match/frames/...` gets origin `subject` with group `schema:irr.intake/1`.
11. Q11: a board whose withdrawal differs from its ledger record, and a record whose item is not withdrawn, each raise
    `WITHDRAWAL_UNRECORDED`, and `verdict` refuses. A board whose withdrawals match their records is unaffected.
12. Q12: re-adding a withdrawn item's target and file under a corrected family raises no `FAMILY_SPLIT`.
13. Every offline case (`scripts/dev/run_case.py`, all cases and variants) reaches its expected verdict, and the
    property tests of section 10 pass with the new invariants.
14. `docs/EVIDENCE-RULES.md` states each decision. The PR body's "EVIDENCE-RULES edits" table maps every edit to
    ADR-0032 Qn or Wn. The `evidence-auditor` reports nothing blocking.

## Out of scope

- Any rule question beyond ADR-0032; a question that review raises is asked of the maintainer first
  (`docs/dev/WORKFLOW.md`, "Merge policy").
- The benchmark (M7-01) and re-running real runs.

## Decisions

- **Q2 matching.** An exiftool reading of a file anywhere among the run's latest intake outputs
  (matched by sha256, any tables, traced or not) stops a `pillow` or `none` reading from
  measuring it. The output guard compares the replaced and the new record by sha256 too.
- **Q3 rows of an earliest hold without an earliest copy.** A `NEAR_LIMIT_HOLD` at
  `/result/earliest` of a record with no earliest copy (a tie, or a failed whole-subject AI
  lookup) stands for the whole-subject candidates carrying an AI statement that tie for the first
  date or whose lookup failed; their row and page origins are removed (the safe side: every row
  the withheld `ORIGIN_AI` could belong to). A row URL without a registrable domain gives no
  origin (no item can cite such a row). Cited holds at other paths than a latest timeline are
  read from the cited bytes in `check` (`_firstseen_origins`).
- **Q4 rows without a page.** A row with no `page_url` keeps its row origin (its statements are
  the picture's own metadata).
- **Q5 wording.** The `missing:` note now reads "... and a second origin that says it is
  AI-generated: ... each carrying an AI tag or a read item with a checked quote", and names the
  supporting gate items without an AI tag ("carries no AI tag and is no such origin"). The two
  report hints for that note changed with it; the `e2e-0003` checkpoint and three report goldens
  were regenerated (note and hint text only).
- **Q6 reading.** Match records are read leniently (`result.candidates[].id`, `class`,
  `near_threshold`). Coverage is by (path, sha256) of the timeline's `irr.match/1` input. A latest
  match record that cannot be read as recorded or does not parse withholds `AUTHENTIC` with its
  own note (`... cannot be read as recorded, so its copies are unknown; start a new run`); first
  skipped, changed after the evidence-auditor showed that deleting or editing the record lifted
  Q6 (it withholds only `AUTHENTIC`, as Q6 does, rather than being a predicate error). A new
  report hint covers the new note.
- **Q7 outage lift.** A hold is lifted only when every candidate whose lookup the older timeline
  failed is answered (`found`, `none`, `digest_mismatch`) by later latest timelines on the same
  match record (equal sha256 of the `irr.match/1` input); a partial answer lifts nothing (the
  conservative reading of "for the same candidate"). Outage-only holds: every `TRACED_HOLD`; at
  `/result/earliest` a `NEAR_LIMIT_HOLD` neither a flagged row (`_held`) nor a tie gives; at a
  candidate one of `_edit_order_unknown` whose unknown order is a failed lookup, not a
  same-second copy. Lifted holds are left out of the uncited tags, stripped from citing items in
  `derive_verdict` (`RunFacts.lifted_holds`), and remove no origin (Q3); the older timeline's
  failed-lookup copies no longer withhold `AUTHENTIC` (B-100). The free default path is the first
  of `firstseen-<sha8>.json`, `-2`, `-3`, ... that no ledger line names (case-insensitive) and no
  file occupies. The guard sits in `RunDir.check_rerun_inputs`, which `firstseen.py` calls before
  any request.
- **Q8 scope.** The timeline row does not record which limit flagged an `edited` row, so every
  flagged `edited` row counts as a copy for withholding (`firstseen_model.flagged_copy`). It is not
  made a possible earliest copy (`may_be_earliest` unchanged): an earliest flagged row would give
  no tag anyway, an `edited` row already withholds `ORIGIN_TRACED` (B-138 b) and a record with a
  flagged row already holds `ORIGIN_AI` (`_held`), and changing the earliest copy's selection
  would make recorded timelines fail `_check_earliest`. The strict xfail compared every tag; the
  Linux record still shows `NEAR_LIMIT_HOLD` at M1 (a record with a flagged row holds every
  `edited` row), which only withholds, so the test compares the tags less the hold and asserts
  that neither build gives `LOCAL_EDIT`.
- **Q9 hash-only.** "Hash-only" is a `near_duplicate` outcome that is not an overlay row (no
  pixel comparison confirmed it). A sampled outcome replaces the keyframes' only when its class
  ranks strictly before it in `CLASS_ORDER`; a hash-only row is a copy, so only a copy class
  (`identical`, `recompressed`, `resized`, `crop`) replaces it, never `edited` (review finding:
  `edited` ranks before `near_duplicate`, and turning a copy into an edit is an easing no decision
  covers). The existing flag rule (a flagged outcome never gives way to an unflagged `edited` one)
  applies to every case.
- **Q7 and B-100.** A failed lookup that a later timeline on the same match record answers is
  read by B-100 (8.3 step 5) as the answering rows, cited or not: acceptance criterion 7 asks for
  "the verdict the second alone gives", and the first draft dropped the failed copy, which the
  evidence-auditor showed let an uncited answer dating the copy before the claim give
  `AUTHENTIC`. Reading the answer keeps that date withholding `AUTHENTIC` (the safe side of
  criterion 7). I14c now names the outage lift as its one exception.
- **Q11 shared helper.** `board_store.withdrawal_mismatches` returns every disagreement (paths
  recorded twice, a record that is not a withdraw record or names another item, a withdrawn item
  without a matching record, a record whose item is not withdrawn); `report.py` raises on the
  first, `check` reports each as `WITHDRAWAL_UNRECORDED`. A ledger that cannot be read is one too
  when the board withdraws an item. `board.py evidence withdraw`'s body moved into
  `board_store.withdraw_recorded`, which tests now use so their boards carry the record.
- **Test changes from decided behaviour** (listed in the PR): the six strict xfails pass as
  tests; `test_only_the_latest_ledger_line_of_each_output_counts` became
  `test_a_recorded_timeline_is_never_superseded`; tests whose corroborating item carried no AI tag
  now give it one (Q5) or expect no `AI_GENERATED`; tests that withdrew by hand now record the
  withdrawal; the M6-25 test that asserted `FAMILY_SPLIT` on a withdrawn item now asserts the
  opposite (Q12); report tests that expected `verdict` to accept an edited withdrawal now expect
  `WITHDRAWAL_UNRECORDED`.

## Outcome

The twelve decisions of ADR-0032 and W1-W3 are in the board (`board_timeline.run_timeline_facts`,
`board_rules._ai_generated` and 8.3 step 5 notes, `board_check`, `board_store`), the output guards
(`RunDir.check_rerun`), `firstseen.py` (free default path), `match.py` (Q9) and
`docs/EVIDENCE-RULES.md` (with invariants I26, I27). The six strict xfails pass as tests; new tests
are in `tests/test_board_adr_0032.py` and the modules named in its docstring, and the
evidence-auditor's attacks in `tests/adversarial/test_board_m7_05_attacks.py`. Beyond the literal
decisions, all on the lowering side: a hash-only keyframe row takes only a copy class (Q9), B-100
reads an answered lookup's row (Q7), and an unreadable match record withholds `AUTHENTIC` (Q6);
two auditor rule questions stay strict xfails (Follow-ups).

## Follow-ups

- [ARCH] Q11's remedy wording ("withdraw the item again with board.py evidence withdraw") cannot
  succeed in any mismatch: `withdraw_evidence` refuses an item already withdrawn and
  `withdraw_recorded` refuses a path the ledger records; only a new run works (what `report.py`
  says). The spec dictated the wording; the maintainer may want it to name the new run only.
- [ARCH] Q3 with an earliest copy: `hold_rows` returns only the earliest copy, so for an A5
  hold (an AI statement on an `unavailable` whole-subject row while another copy is the
  earliest) that row's own and page origins are not removed. This matches the literal Q3 ("as
  cited holds remove today"); widening it only lowers.
- [ARCH] (evidence-auditor, strict xfail
  `test_an_outage_in_the_first_run_lets_a_dropped_capture_lift_origin_ai`) The outage lift drops
  an older timeline's hold that stood for an `ORIGIN_AI` the outage withheld; when the answer
  dates the failed copy after the older AI-labelled earliest copy, that `ORIGIN_AI` would have
  been shown. With the Q7 use case (the archive then drops the AI capture) an outage in the first
  run turns the `CONFLICT` (b') keeps into `AUTHENTIC`. Option: re-read the older timeline with
  the answers in place of its failed lookups.
- [ARCH] (evidence-auditor, strict xfail `test_a_narrower_match_rerun_removes_a_matched_copy_from_q6`)
  Q6 reads the latest match record of each path, and `check_rerun` lets `match.py --fetch <one>`
  replace the default match record with a narrower one, so a matched copy leaves Q6. Options: guard
  match re-runs as Q2 and Q7 guard intake and timelines, or have Q6 read every fetch output with
  an image (a fetch output never matched escapes Q6 too).
- Property tests for I26 and I27 (e.g. non-empty `untimed_copies` never gives `AUTHENTIC`;
  adding `hold_origins` never raises a verdict) in `tests/test_board_invariants.py`; and a test of
  a lifted `TRACED_HOLD` (the cited and candidate-pointer lifts are tested).
