# 0032. Rule decisions carried into M7

- Status: accepted
- Approved: maintainer, 2026-11-30 (M7-00, in the maintainer's session, each question with its use case, the
  behaviour today, the options and a recommendation). Q1-Q6 and Q8-Q12: the recommended option. Q7: option (b),
  over the recommended (a); after review showed that (b) also keeps an archive outage's hold for good, the
  maintainer chose (b') the same day. W1-W3: written in M7-05. The maintainer approves decisions, not words:
  Claude writes the EVIDENCE-RULES wording in M7-05 (`docs/dev/WORKFLOW.md`, "Merge policy").
- Date: 2026-11-30
- Task: M7-00; to be implemented by M7-05
- Amends: EVIDENCE-RULES section 5 step 4 and the `FAMILY_SPLIT` rule of section 5, section 7 (`ORIGIN_TRACED`,
  "Rows near a limit"), 8.1 steps 1 and 2, 8.3 steps 0 and 5, section 9 (`STRENGTH_UNCLAMPED`, a new withdrawal
  check), section 10 (invariants); SCRIPT-CONTRACT section 9 (Q2 and Q7 output guards)

## Context

The M6 audits and reviews left sixteen backlog items targeted at M7-00. One, B-258, is a benchmark question
(ADR-0033 section 2). The other fifteen only the maintainer can settle
(`docs/dev/WORKFLOW.md`, "Merge policy": the maintainer approves decisions, Claude writes the wording). Twelve are
rule questions, each pinned where it can be by a strict xfail; three are wording changes that allow nothing new.

Every recommendation below **only lowers or keeps a verdict**, with two exceptions stated under "Consequences": Q9
gives a motion-only keyframe row its copy class, and Q4 can merge or split origins in a way a quote of the page
already reaches. None needs new real data: the M6-05 and M6-12 runs met none of
these shapes. A question left as it is stays a stated gap in EVIDENCE-RULES with its strict xfail.

Questions are grouped by what they protect. "Today" is the behaviour on `main` at 7c34870.

## Questions

### Group A: what counts as measuring the subject

**Q1 (B-270). An intake record that read nothing.**
- Use case: a video on a machine without exiftool. Pillow cannot open it, so `metadata.extractor` is `none`; the C2PA
  SDK fails on a damaged store (`read_error`, `Invalid`). The record lists the file, so the file counts as measured,
  and a credited earliest copy (`ORIGIN_TRACED`) gives `AUTHENTIC` although nobody read the file's metadata.
- Today: any record the predicate reads measures the file (stated gap, strict xfail
  `test_an_intake_record_that_read_nothing_measures_the_subject`).
- Options: (a) keep; (b) a record with `extractor: none` does not measure the file (predicate error "no metadata
  extractor read this subject file: install exiftool and run intake.py again"); (c) as (b), and a C2PA `read_error`
  does not measure it either.
- Recommendation: **(b)**. Without an extractor nothing was read; the remedy is one command. A C2PA store that
  fails to parse is itself a finding (the report shows `Invalid`), and a damaged store on a real file must not block
  every verdict of that file, so (c) is not recommended.

**Q2 (B-271). A Pillow reading after a skill update.**
- Use case: a run spans a skill update. The old exiftool reading was made with the old AI-rules table, so the
  predicate ignores it; a new `intake.py` run on a machine where exiftool is now missing writes a Pillow reading
  with the new table, which measures the file and shows no XMP declaration. `ORIGIN_TRACED` gives `AUTHENTIC`,
  while the exiftool reading would have shown `META_AI`. ADR-0028's "citing only a fallback reading never hides
  what an exiftool reading shows" then holds only for readings made with the installed tables.
- Options: (a) state it as a gap in 8.1 step 1; (b) a fallback reading (`pillow` or `none`) measures a file only
  when the run holds no exiftool reading of that file, whatever its tables (else predicate error "an exiftool
  reading of this file exists; run intake.py again with exiftool").
- Recommendation: **(b)**. It only lowers, and only in runs that once had exiftool. Since `intake.py` writes
  `intake/intake.json` by default, a fallback run would replace the exiftool record and its bytes would be gone. So
  (b) is realised by an output guard as well: `RunDir.write_output` refuses an `irr.intake/1` output that replaces
  an exiftool reading of a subject file with a fallback reading of it (exit 4, "run intake.py with exiftool"). A
  fallback written to another path leaves the exiftool record as the latest line of its own path, where the rule
  sees it.

### Group B: the two origins of an unsigned AI signal (8.1 step 2)

**Q3 (B-274). An uncited near-limit hold.**
- Use case: a timeline's earliest row carries `NEAR_LIMIT_HOLD` (an `ORIGIN_AI` withheld because the row's class
  depends on the build). Citing that row removes its origin from the AI corroboration; leaving it uncited keeps the
  origin. An agent that cites less gets a stronger verdict.
- Options: (a) keep; (b) the corroboration reads the holds of every latest timeline of the run, cited or not, as
  the conflict check already does (ADR-0029 "Consequences").
- Recommendation: **(b)**: the same reading as the conflict check, and citing less never helps. A hold, cited or
  not, removes both origins the row can stand for: the row's own (`row_origin`, as cited holds remove today) and,
  for a row read from a page, the page's origin (Q4). Removing more only lowers.

**Q4 (B-275). One site counted twice through a row without `page_origin_basis`.**
- Use case: an imported candidate's picture is served from `cdn-pictures.org`, its page on `gallery.net` says
  "Made with AI" and does not list the picture. The row's `ORIGIN_AI` carries the picture host's origin; a `read`
  quote of the same page carries `gallery.net`. Two outside origins decide `AI_GENERATED` from one sentence on one
  site (strict xfail `test_origin_ai_read_from_a_page_without_origin_basis_and_a_quote_of_it_are_one_site`).
- Options: (a) keep (stated gap of ADR-0023 section 2.1); (b) for the AI corroboration only, an `ORIGIN_AI` read
  from a page counts under the page's origin, whatever `page_origin_basis` says; (c) such a row gives no
  `ORIGIN_AI`.
- Recommendation: **(b)**. The statement is the page's, so it counts as the page's site; the row keeps its
  picture-host origin for every other purpose (`EARLIER_COPY`, scoring), so nothing else moves. (c) would lose real
  AI labels on galleries that serve pictures from a CDN.

**Q5 (B-276). Origins that say nothing about AI.**
- Use case: a watermark (`WATERMARK_AI`, origin `subject`) plus a supporting gate item for `H:ai_generated` whose
  tag is, for example, a match row's `EARLIER_COPY` from an outside site: the rule counts two origins although only
  one says anything about AI. A gate item citing a partial timeline likewise counts as an origin though its own
  tags hold no AI tag.
- Options: (a) keep; (b) the two origins are counted only over supporting gate items that carry an AI tag
  (`C2PA_AI`, `META_AI`, `ORIGIN_AI`, `WATERMARK_AI` or `FACTCHECK_AI`) or are `read` items with a checked quote
  (ADR-0029 counts a quoted page statement as an origin); a `computed` or `detector` item without an AI tag is no
  origin; (c) as (b) without the `read` exception (only AI-tagged items count).
- Recommendation: **(b)**: "two sources say it is AI", which is what ADR-0029 meant. e2e-0002's four variants keep
  their verdicts: `watermark-gallery-quote` reaches `AI_GENERATED` through a `read` quote of the gallery page,
  which (b) keeps and (c) would turn into `OUT_OF_CONTEXT`, reversing ADR-0029's decision. M7-05 checks every case.
  Stated cost of (b): a `read` quote counts as an origin whatever it says; the quote check proves the words are
  on the page, not that they are about AI. That is the agent's judgement, as ADR-0029 accepted.

### Group C: what the run must have looked at

**Q6 (B-288). No recorded timeline over fetched copies.**
- Use case: Bing finds an edited variant archived in 2016 and the agency copy. The stop test records nothing, and
  the agent skips step 5 (`firstseen.py`). A signed capture needs no timeline, so nothing dates the edited variant
  and the verdict is `AUTHENTIC`; with the timeline it is `CONFLICT` (strict xfail
  `test_a_capture_with_only_stop_tested_copies_hides_an_earlier_edited_variant`).
- Options: (a) keep (procedure only); (b) `AUTHENTIC` is withheld (8.3 step 5, like B-100) while a latest
  `irr.match/1` output of the run holds a row above `different` whose candidate no latest timeline covers: note
  `missing: AUTHENTIC needs a recorded timeline of every copy the run matched: run firstseen.py on <match file>`;
  (c) `verdict` refuses.
- Recommendation: **(b)**. It withholds only `AUTHENTIC`, and the remedy is the step the procedure already asks
  for. Refusing (c) would also block `OUT_OF_CONTEXT` and `AI_GENERATED`, which do not need it.

**Q7 (B-287). A timeline re-run after the archive lost a capture.**
- Use case: the earliest copy is an AI gallery's (`ORIGIN_AI`). `firstseen.py` is run again on the same match
  record after the archive dropped that capture (CDX `[]`, an answer, not an outage); the new record supersedes the
  old one and the credited agency copy becomes the earliest (`ORIGIN_TRACED`, `AUTHENTIC`). Strict xfail
  `test_a_rerun_on_the_same_match_record_after_the_archive_lost_a_capture`.
- Options: (a) keep the stated gap; (b) every timeline the run recorded keeps its conflict-side tags, superseded
  ones included; (b') as (b), except that an outage hold (`NEAR_LIMIT_HOLD` or `TRACED_HOLD` from a lookup that
  answered `unavailable`) of an older timeline is lifted when a later timeline on the same match record answers
  that candidate's lookup. Added after review: under (b) the documented outage remedy, running `firstseen.py`
  again once the archive answers, no longer clears the hold, since the old timeline keeps it and it pairs with the
  new record's `ORIGIN_TRACED` as `CONFLICT`.
- Recommendation: **(a)**. Within a run the 7-day HTTP cache returns the same archive answer, so it needs an
  exclusion between two calls more than a week apart, or a cleared cache; (b) would make every corrected re-run
  lower verdicts for good.

### Group D: copies of a video and rows near a limit (`match.py`)

**Q8 (B-294). A flagged small-residual `edited` row as a copy.**
- Use case: R1's shape. An earlier copy is `crop` on Windows and an `edited` row with the small-residual flag on
  Linux. On Windows it withholds a later row's `LOCAL_EDIT` (the earlier copy is the unedited picture); on Linux
  the flagged `edited` row withholds nothing, so `MANIPULATED` is reached on one build only (strict xfail
  `test_held_a_small_residual_row_withholds_the_same_tags_on_either_build`).
- Options: (a) keep; (b) a flagged small-residual `edited` row counts as a copy wherever copies withhold a tag, as
  a flagged `different` row already does ("Rows near a limit"). This is in addition to what it withholds as an
  `edited` row (`ORIGIN_TRACED`, B-138 (b)). It counts as a copy only for withholding, never as a copy that gives
  a tag (`EARLIER_COPY`, an earliest copy's `ORIGIN_AI` or `ORIGIN_TRACED`): a flagged row never eases a verdict.
- Recommendation: **(b)**: the same verdict on either build, and it only withholds.

**Q9 (B-295). An `edited` keyframe row and the frames between keyframes.**
- Use case: a candidate is the video's real frame at 5.04 s; the keyframe at 5.0 s differs from it where something
  moved, so the row is `edited` and can give `LOCAL_EDIT` (`MANIPULATED`). A frame sampled between keyframes would
  match it as `recompressed`, but frames are sampled only for a candidate that matches no keyframe (strict xfail
  `test_held_an_edited_keyframe_row_is_checked_against_the_frames_between_keyframes`).
- Options: (a) keep; (b) `edited` and hash-only keyframe rows are also compared with sampled frames, and the row
  keeps the better class.
- Recommendation: **(b)**. Motion is not an edit; a video made later from an old still stays `OUT_OF_CONTEXT`
  (ADR-0023 section 3.9). Cost: more frames decoded per video candidate (bounded by the M6-19 limits).

**Q10 (B-296). `match/frames/` in the subject-file origin table.**
- Use case: a detector item citing a sampled frame under `match/frames/` gets an agent-named origin instead of
  `subject`, so it can count as a second origin (bounded by the detector cap).
- Options: (a) keep (stated cost "a copy placed elsewhere"); (b) add `match/frames/` to section 5 step 4 with
  group `schema:irr.intake/1`, as keyframes have.
- Recommendation: **(b)**: the consistent amendment.

### Group E: what `check` reports

**Q11 (B-281). Withdrawals and their ledger records.**
- Use case: a withdrawal is recorded in `board.json` and in `board/withdraw-E<n>.json`. If the two disagree (a
  hand-edited board), `report.py` exits 1, but `check` and `verdict` accept the board, so `verdict.json` and the
  report disagree on whether a verdict exists.
- Options: (a) keep; (b) a new `check` violation `WITHDRAWAL_UNRECORDED` (section 9) when `board.json`'s
  withdrawals and the ledger-recorded withdrawal records disagree, so `verdict` refuses as `report.py` does. That
  covers both directions `report.py` already compares: a withdrawn item without a matching record, and a record
  whose item is not withdrawn.
- Recommendation: **(b)**: one answer from all three commands.

**Q12 (B-302). `FAMILY_SPLIT` and withdrawn items.**
- Use case: an item whose family the rules no longer accept is withdrawn; adding it again under the correct family
  raises `FAMILY_SPLIT` against the withdrawn item, so the only way back is the withdrawn item's wrong family.
- Options: (a) keep; (b) `family_splits` leaves withdrawn items out.
- Recommendation: **(b)**. A withdrawn item counts for nothing (ADR-0031 section 1), so leaving it out of the split
  check cannot add weight.

### Group F: wording only (no rule changes)

- **W1 (B-286).** Section 7, `ORIGIN_TRACED`: say that credit lines are read from the page's content text without
  page chrome (`PageFacts.content_text`, M6-16), as the code does.
- **W2 (B-290).** 8.3 step 0: add `FACTCHECK_AI` and `FACTCHECK_EDIT` to the examples of tags whose loss could let
  a stronger verdict through.
- **W3 (B-299).** Section 9, `STRENGTH_UNCLAMPED`: "by the tags its file shows now" also covers whether the record
  signs the claim's value (R-11, R-11b).

Recommendation: write all three in M7-05; each restates a decided rule (`docs/dev/WORKFLOW.md`, "Merge policy").

## Decision

Decided by the maintainer on 2026-11-30:

| Question | Option | Backlog |
|---|---|---|
| Q1 | (b) a record with `extractor: none` does not measure the file; a C2PA `read_error` alone still does | B-270 |
| Q2 | (b) a fallback reading measures a file only when the run holds no exiftool reading of it; an output guard keeps the exiftool record | B-271 |
| Q3 | (b) the AI corroboration reads the holds of every latest timeline, cited or not; a hold removes the row's and the page's origin | B-274 |
| Q4 | (b) an `ORIGIN_AI` read from a page counts under the page's origin for the AI corroboration | B-275 |
| Q5 | (b) origins of the AI corroboration: AI-tagged gate items and `read` items with a checked quote | B-276 |
| Q6 | (b) `AUTHENTIC` is withheld while a matched copy has no recorded timeline | B-288 |
| Q7 | **(b')** every timeline the run recorded keeps its conflict-side tags, except an outage hold that a later timeline on the same match record answers (not the recommendation; realised by never replacing a timeline, Consequences) | B-287 |
| Q8 | (b) a flagged small-residual `edited` row counts as a copy wherever copies withhold | B-294 |
| Q9 | (b) `edited` and hash-only keyframe rows are also compared with sampled frames; the better class is kept | B-295 |
| Q10 | (b) `match/frames/` joins the subject-file origin table with group `schema:irr.intake/1` | B-296 |
| Q11 | (b) a new `check` violation `WITHDRAWAL_UNRECORDED`, both directions | B-281 |
| Q12 | (b) `family_splits` leaves withdrawn items out | B-302 |
| W1-W3 | wording written in M7-05 | B-286, B-290, B-299 |

M7-05 implements them and the wording, turns each affected strict xfail into a passing test, and runs the
`evidence-auditor`.

## Consequences

- No verdict becomes easier to reach, except in two ways:
  - **Q9.** A motion-only `edited` keyframe row stops giving `MANIPULATED` and takes the copy's real class. As a
    copy it can then give whatever a copy gives: `EARLIER_COPY`, `FACTCHECK_MATCH`, `FACTCHECK_AI` (which decides
    alone), or an earliest copy's `ORIGIN_AI` or `ORIGIN_TRACED`. That is the intended effect: the frame is a copy.
  - **Q4.** An `ORIGIN_AI` row whose picture is on host X and whose page is on Y counts under Y. With another item
    of origin X, that is two origins where today it is one. A run already reaches the same verdict by quoting
    page Y, so no new verdict appears.
- Q1, Q2 and Q6 add notes the agent can act on with one command (`intake.py` with exiftool, `firstseen.py`).
- **Q7 (b')** closes the "newer record at the same path supersedes" gap of 8.1 step 1.
  - **What is kept.** Every timeline the run recorded keeps its conflict-side tags (`ORIGIN_AI`, `LOCAL_EDIT`,
    `NEAR_LIMIT_HOLD`), except an outage hold that a later timeline on the same match record answers.
  - **How it is realised.** A superseded record's bytes are gone once its path is rewritten, so no tag can be
    read from a superseded ledger line. M7-05 therefore keeps every timeline:
    - `RunDir.write_output` refuses to replace a recorded `irr.firstseen/1` output (exit 4);
    - `firstseen.py` writes a re-run to a free path (`timeline/firstseen-<sha8>-2.json`, ...), so each timeline
      stays the latest line of its own path and the existing "every latest timeline" reading covers it.
  - **Stated cost.** A timeline re-run to correct an earlier one (a fixed script, a capture the archive dropped)
    no longer lifts the earlier record's conflict. Only an answered outage does. The remedy is a new run.
  - **Runs from an older build.** A ledger that holds superseded `irr.firstseen/1` lines from before the change
    (a run that spans the update) is a predicate error, the safe side; the remedy is a new run.
  - **What changes for re-checks.** The re-check practice of `docs/dev/validation/README.md` ("Re-checking fixes
    on recorded runs") re-runs a timeline live "onto the same path"; that step now writes a new path. The M6 runs'
    copies may already hold superseded lines, so they become predicate errors if re-measured. ADR-0033's re-checks
    concern runs made on the M7 build, which hold none.
  - **Documents and tests that state supersession** change with M7-05:
    - EVIDENCE-RULES 8.1 step 1 and 8.3 step 5 (the outage remedy);
    - SCRIPT-CONTRACT section 9;
    - `firstseen.py --help`;
    - `references/reading-results.md`;
    - the validation README;
    - the tests that assert supersession.
## Alternatives considered

Listed per question above. Deferring all of them past the release was considered and not recommended: Q1, Q2,
Q4 and Q6 are paths to a wrong `AUTHENTIC` or `AI_GENERATED`, which a public v0.1.0 should not carry as known
gaps when each fix only lowers verdicts.
