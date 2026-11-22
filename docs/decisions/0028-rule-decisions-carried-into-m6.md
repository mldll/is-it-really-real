# 0028. Rule decisions carried into M6: observed items cite pictures, captures need exiftool, every subject file counts, output guards, and the open echo and context gaps

- Status: accepted
- Approved: maintainer, 2026-11-20 (M6-00, in the maintainer's session, group by group with a
  use case, the logic, options and the result before and after): every question as recommended,
  except Q3 (several subject files kept, option (b)); Q13 (a) with every guard of ADR-0026
  section 6 required and tested on rows of named pictures
- Date: 2026-11-20
- Task: M6-00 (implemented by M6-06; Q10 by M6-01 and M6-02)
- Implemented: M6-06 (2026-11-20), every question except Q10; Q3 (b) 1 without the M6-06
  condition by M6-09 (2026-11-22); the changes to `docs/EVIDENCE-RULES.md` wait for the
  maintainer's approval of their PRs
- Stand: ADR-0008, ADR-0011, ADR-0013, ADR-0017, ADR-0021, ADR-0023, ADR-0025, ADR-0026;
  EVIDENCE-RULES sections 1, 4, 5, 7, 8 and 9
- Backlog: B-026, B-046, B-048, B-067, B-068, B-148, B-174, B-189, B-196, B-198, B-199, B-200,
  B-202, B-203, B-206 (decided here or recommended); B-019, B-087, B-143, B-181, B-210 to B-216
  (moved to M6-05's real runs, section "Deferred")

## Context

The backlog holds 17 items targeted at M6-00, eight of them tagged `[ARCH]`, found by the M2-M5
audits. Each is either a gap where a verdict can be higher than the rules intend (a strict xfail
in `tests/adversarial/` pins most of them) or a guard that one script has and the others lack.
They are collected here so the maintainer can decide them together, item by item, before M6-06
implements them. Every recommendation below except Q13 only lowers a verdict or refuses an
input. Q13 widens a gate: it lets `FACTCHECK_MATCH`, and through it `OUT_OF_CONTEXT`, hold where
it cannot today, and is presented with that risk. B-221 (a data correction in
`scripts/dev/factchecker-review-domains.json`, no rule) is implemented with them in M6-06.

Each question gives the use case, today's behaviour, the options and the recommendation.

## Questions

### Q1 (B-026). What may an `observed` item cite?

- **Use case.** The agent writes "the shop sign is in Polish" as `observed` evidence against a
  place claim and cites `intake/intake.json`, or a fetched `.txt`.
- **Today.** Any file in the run, although EVIDENCE-RULES section 4 says to "cite a crop or zoom
  file". The item has origin `agent` and cap 3, so it never decides, but the report would show a
  JSON file as what was "seen".
- **Options.** (a) any decodable picture in the run (a subject copy under `input/`, a keyframe, a
  crop, a fetched image, a thumbnail); (b) only a `crop.py` crop (ADR-0027 section 5); (c) keep.
- **Recommendation: (a).** An observation is about pixels, so it cites pixels; requiring a crop
  would refuse "the whole picture shows snow". The rule is a sniffed image type (`media.py`) on
  the cited file, at add time and in `check` (`OBSERVED_NOT_PICTURE`, a violation). A video
  subject is not a picture: an observation about a video cites a keyframe or a crop of one.
  Files under `report/` (the board's outputs, `evidence.jpg` included) are refused for every kind.
  `inferred` items are unchanged (they may cite any file: an inference is about records).
  Side effect: `observed` items citing an envelope, which today only carry the
  `UNTRACED_ENVELOPE` warning, become refusals.

### Q2 (B-067, B-046). A capture from an intake record made without exiftool

- **Use case.** A signed capture whose XMP also declares `trainedAlgorithmicMedia` in a structure
  the Pillow fallback does not read (it reads the first XMP packet only, without structures).
  With exiftool, intake gives `C2PA_CAPTURE` and `META_AI`: `CONFLICT`, so `UNVERIFIED`. The agent
  runs `intake.py` again with exiftool off the `PATH` (`--out intake/pillow.json`) and cites only
  that record: `C2PA_CAPTURE` alone, `AUTHENTIC` (strict xfail
  `test_conflict_escaped_by_citing_the_measurement_without_exiftool`).
- **Constraint.** The fix must not drop the capture from the conflict check: where the fallback
  does see the declaration (first packet), today's `CONFLICT` must stay, or unsigned metadata
  would override a signed capture (8.1 step 1).
- **Options.** (a) a `C2PA_CAPTURE` from a record whose `metadata.extractor` is not `exiftool`
  counts in the conflict check but satisfies no gate (as a partial timeline's tags do, 8.0), and
  the verdict notes `missing: AUTHENTIC needs a C2PA_CAPTURE read with exiftool`; `check` warns
  `NO_EXIFTOOL`; (b) the conflict check also reads every traced intake record of the subject, cited
  or not (as for timelines, ADR-0025 section 7); (c) `verdict` or `report.py` re-runs `intake.py`
  (B-046); (d) keep, stated gap.
- **Recommendation: (a), with (b).** (a) closes the attack; (b) adds that an exiftool record
  anywhere in the run is seen even when the agent cites only the fallback. Before/after: the xfail
  case `AUTHENTIC` → `UNVERIFIED` (missing note); a fallback record that sees the declaration
  `CONFLICT` → `CONFLICT` (unchanged); an exiftool record `AUTHENTIC` → `AUTHENTIC`. Cost: no
  `AUTHENTIC` through C2PA without exiftool (`doctor.py` already reports it as required). (c) is
  rejected in ADR-0027 section 3: a re-run differs by machine and version for reasons that are not
  tampering.

### Q3 (B-068). A board with several subject files

- **Use case.** `board.py init --subject a.jpg --subject b.jpg`: the agent cites `a.jpg`'s signed
  capture and never `b.jpg`'s record, which declares AI; `AUTHENTIC` (strict xfail
  `test_conflict_escaped_in_a_two_file_subject`). `match/diffs/<candidate sha8>.png` is shared by
  the subjects, so a second `match.py` overwrites the first one's mask.
- **Options.** (a) `init` accepts one subject file (a second `--subject` is exit 2: "one picture
  or video per run; check other copies by fetching and matching them"); (b) the conflict check
  reads every subject file's intake tags, as it reads every timeline (ADR-0025 section 7), and
  mask names gain the subject's sha8; (c) keep.
- **Recommendation: (a).** EVIDENCE-RULES section 1 defines the subject as one image or one video;
  no task needed several, and every gate was designed for one. A post with two pictures is two
  runs. `--subject` stays an option that is given once; boards written before keep loading, and
  `check` warns `SEVERAL_SUBJECTS` on them (their verdict is held at `UNVERIFIED` with a note,
  since no rule was designed for them).
- **Decided: (b)** by the maintainer (see "Decision"): several files stay allowed, and every
  rule covers all of them.

### Q4 (B-174). A `detector` item that misnames the plugin, or cites a failed result

- **Use case.** A plugin `ai-detector:alpha` failed (`status: failed`); the agent cites its result
  object as family `ai-detector:beta` with strength 3 for `H:ai_generated`.
- **Today.** The family must be one the schema declares and the pointer must resolve; the board
  does not read the result's own plugin or status. Detector items never decide alone, but the
  score moves.
- **Options.** (a) a reader of `irr.detectors/1` (like the predicates, file and pointer only)
  that `evidence add` and `check` use: the family must equal the cited result's plugin family and
  the result must be `ok` (`DETECTOR_MISMATCH`, a violation); (b) keep, stated gap.
- **Recommendation: (a).** The same check for `irr.forensics/1`: the family must be the cited
  row's method under its family name (method key `copy_move`, `jpeg_dq` → family `copy-move`,
  `jpeg-dq`; one mapping table with a test), and a `detector` item citing a map or mask PNG under
  `forensics/maps/` must name that map's method. It is a file rule like the existing ones
  (ADR-0009), not a predicate.

### Q5 (B-189, B-206). A script output that replaces `board.json` or another schema's output

- **Use case.** `match.py --out board.json` replaces the board with a match record; `revsearch.py
  --out pages/fetch-1a2b3c4d.json` replaces a recorded fetch output with a revsearch record.
- **Today.** `RunDir.output_path` already refuses `.irr/`; `context.py`, `fetch.py` and
  `factcheck.py` refuse some of the rest themselves; the other scripts were not probed.
- **Options.** (a) `RunDir.write_output` refuses (exit 4) `board.json` at the run's top level,
  anything under `.irr/`, and any path whose latest ledger line names another schema; a
  SCRIPT-CONTRACT section 9 rule, tested for every script; (b) each script on its own (today).
- **Recommendation: (a).** One guard for all scripts, including `report.py`, `evidence.py` and
  `crop.py`. Side files outside the ledger (`pages/*.txt`, masks, crops) are not covered by the
  schema rule; an `--out` onto one changes its hash, which `check` already reports as a changed
  cited file, so no verdict is at risk. Replacing an output of the same schema stays allowed (a re-run), except where a
  script already refuses it (`fetch.py`, ADR-0023 amendment 1).

### Q6 (B-196). An `edited` row of unknown order against a signed capture

- **Use case.** A signed capture; an edited copy archived before every other copy gives
  `LOCAL_EDIT` and `CONFLICT`. When the order is unknown (its own archive lookup failed; a
  same-second tie; another copy's lookup failed), there is no `LOCAL_EDIT` and no hold, so the
  verdict is `AUTHENTIC`: an archive outage turns `CONFLICT` into `AUTHENTIC` (strict xfail
  `test_a5_sibling_an_edited_row_of_unknown_order_holds_like_an_ai_copy`).
- **Options.** (a) such an `edited` row shows `NEAR_LIMIT_HOLD` at its candidate, as an AI copy of
  unknown order does (ADR-0025 amendments A3 and A5), which conflicts with `C2PA_CAPTURE`; (b)
  keep.
- **Recommendation: (a).** It only lowers, and it closes the outage path. Cost: a signed capture
  with an edited re-share whose date is unknown gets `UNVERIFIED` until the lookup succeeds (the
  note says so).

### Q7 (B-199). A `read` quote from a fetch whose URL was too long to record

- Decided by the maintainer on 2026-11-19 (in the maintainer's session, as recommended): a `read`
  item may not quote a fetch item whose requested URL or any redirect hop is recorded as
  `(URL too long)`, at add time and in `check` (`READ_URL_UNRECORDED`). EVIDENCE-RULES section 4
  gains the rule; the strict xfail `test_a_url_too_long_to_record_hides_the_echo` becomes a
  passing test. Implemented in M6-06.

### Q8 (B-200). Search words in query parameter names

- **Use case.** A page fetched from `https://site.example/s?the+photo+shows+the+flood+in+X=1`
  repeats the words of the parameter name; the echo rule reads only values, so the quote counts.
- **Options.** (a) the echo rule also reads each parameter name as a value (split as values are,
  4 consecutive words); (b) a stated gap in EVIDENCE-RULES section 4.
- **Recommendation: (a).** Names with four or more words are not a normal site's parameters; the
  rule only refuses quotes.

### Q9 (B-048). A very wide time or place claim

- **Use case.** "The photo was taken between 2000 and 2026" or "in Europe" (radius 2,000 km) is
  `SUPPORTED` by one `C2PA_CAPTURE` item, so `AUTHENTIC` says little.
- **Options.** (a) `check` warns `WIDE_CLAIM` for a time claim longer than 31 days or a place
  claim with `radius_m` over 50,000, and the report shows the claim's width next to its status;
  `SKILL.md` tells the agent to make claims as precise as the context says (B-017); (b) the board
  refuses such claims; (c) keep.
- **Recommendation: (a).** A wide claim is the context's fault, not the agent's: the claimed
  context may itself be vague ("an old photo of the city"). A warning and the visible width keep
  the verdict honest without refusing it. Thresholds: 31 days is the longest window `context.py
  weather` accepts (a claim the context checks cannot test is wide); 50 km is about a metropolitan
  area, the scale at which a place claim ("in Valencia") still names one place. Both are display
  thresholds only and may be tuned with M6-05's claims.

### Q10 (B-148). How far the procedure and the report rely on browser mode alone

- **Use case.** M3-16: browser mode alone found the named earlier copy in 1 of 5 cases where a
  manual search found it in 5; Bing's default view is mostly similar pictures.
- **Options.** (a) keep ADR-0019 section 9's order; the report states which providers ran and,
  when only browser mode ran and no copy was found, says that an earlier copy may exist (ADR-0027
  section 3, item 7); `SKILL.md` asks for the agent's own browser tool (step 5) whenever the
  person agreed; (b) `UNVERIFIED` is forced when only browser mode ran (a rule change); (c) keep
  without the sentence.
- **Recommendation: (a).** A missed copy never makes a verdict wrong in the dangerous direction:
  without an earlier copy no claim is `CONTRADICTED`, and `AUTHENTIC` needs its own gates. The
  sentence tells the reader what the search could not show.

### Q11 (B-202). A context record made for another claim value

- **Use case.** Claims cannot be changed through the CLI (only `claim add`), so the board's
  claims always equal the values a record of this run was made for. The gap is a record made
  elsewhere: the agent copies a weather record of an earlier run (same place C2, another day C1)
  into this run and cites it as a `detector` item against the place claim C2. A `detector` item
  needs no traced output, and the item rule compares only the target claim's value, so the
  record's other day goes unnoticed. For sun records (`computed` items, which need a traced output
  of this run) only a claim value edited by hand in `board.json` reaches the gap.
- **Impact.** Weather items are capped at 3 and only contradict, so the gap never decides a
  verdict; it can add weight against the place claim from a record about another day.
- **Options.** (a) the item rule (`CONTEXT_RULE`) compares both claim values the record names
  with the board's claims of those IDs, for weather and sun records alike; (b) a stated gap.
- **Recommendation: (a).** Cheap, and it makes the item say what the record is about. `check`
  reads both claims from the board, not from the predicate (I9 keeps predicates blind to the
  board); a mismatch is the existing `CONTEXT_RULE` violation with the message "made for another
  value of C<n>". (b) is defensible given the low impact.

### Q12 (B-203). The detector family `weather` outside the weather record

- **Use case.** A `detector` item of family `weather` cites a fetched page; it is an ordinary
  detector item, and the report would show it as a weather check.
- **Options.** (a) `weather` becomes a bound family like the forensic families: only a
  `detector` item citing an `irr.weather/1` record may name it (`FAMILY_UNDECLARED`); (b) keep.
- **Recommendation: (a).** Family names tell the reader which method spoke; one bound name is
  cheap to enforce.

### Q13 (B-198). A review's ClaimReview names a picture its page does not show

- **Use case.** Aos Fatos (M5-07): the review's markup names the picture, the page's HTML does
  not display it, so the picture is never fetched and `FACTCHECK_MATCH` cannot hold although a
  listed fact-checker rated that picture false-context.
- **This widens a gate.** ADR-0026 section 6 chose "a fact-check counts when its page shows the
  picture" and stated the cost "a review page that does not show the picture gives no tag"; the
  maintainer called a false `OUT_OF_CONTEXT` the worst error of this gate. Fetching the named
  picture makes `FACTCHECK_MATCH`, and through it `CONTRADICTED` and `OUT_OF_CONTEXT`, reachable
  for such reviews.
- **Options.** (a) `fetch.py` adds the pictures the page's ClaimReviews name to the page-picture
  queue, after the page's own pictures and within the same `--page-pictures` budget, recorded with
  `page_origin_basis` `listed` (the page's own markup names them) and a new field
  `named_by: claim_review`; ADR-0026 section 6 is amended; (b) keep ADR-0026 as decided: the
  review counts only when the page shows the picture.
- **What still guards (a).** The other conditions of ADR-0026 section 6 stay: a listed IFCN
  publisher, the page's own rating classed `false_context` with no excluding class, a `NEAR_DUP`
  row not near a limit, a `time`, `place` or `event` claim. The risk (a) adds: a review that names
  several pictures in markup (Snopes' "Mixture" covers several) rates them together, and one of
  them may be the subject's genuine twin; the rating class guards most such pages (`mixed` is
  excluding).
- **Recommendation: (a)**, with the risk accepted, or (b) if a false `OUT_OF_CONTEXT` from markup
  alone weighs more for the maintainer than a missed fact-check. It is the one question here that
  raises a verdict.

## Deferred to M6-05 (decided with real end-to-end runs)

These need numbers or cases that only real runs give; M6-05's runbook collects them and the
maintainer decides afterwards (a new ADR or an amendment here):

- B-019: a floor on "strength above 1" (strict xfail `test_strength_just_above_one_...`): count the
  strengths agents actually use.
- B-087: bundling the C2PA interim trust list: count real signed files that read `Valid` only.
- B-143: a note for an unsigned generative-edit declaration: count such files.
- B-181: runs needing more than `MAX_MATCH_CANDIDATES`: record the candidate counts per run.
- B-146: Bing's tile variant without addresses: keep the saved pages that show it.

Each of these is ticked in the backlog with a pointer to M6-05 and re-filed there as an open item
with its data when M6-05's results are recorded (M6-05 acceptance criterion 4), so none is lost
at the milestone close.
- B-210 to B-216: the echo and archive gaps of the M5-06 audit: record every redacted query value,
  search route, split query, results page, encoded value, unlisted archive or proxy, and base64
  redirect met in the runs.

## Decision

Decided by the maintainer on 2026-11-20; M6-06 implements every item, and every change to
`docs/EVIDENCE-RULES.md` waits for the maintainer's approval of its PR (`docs/dev/WORKFLOW.md`,
"Merge policy").

- **Q1 (a).** An `observed` item cites a picture in the run (not a video, not a JSON, text or
  HTML file): `OBSERVED_NOT_PICTURE`. No item of any kind cites a file under `report/`.
- **Q2 (a) and (b).** A `C2PA_CAPTURE` from an intake record whose `metadata.extractor` is not
  `exiftool` counts in the conflict check and satisfies no gate (`missing: AUTHENTIC needs a
  C2PA_CAPTURE read with exiftool`; warning `NO_EXIFTOOL`). The conflict check also reads the
  latest ledger line of every recorded `irr.intake/1` output of the run, cited or not, and adds
  the conflict-side tags it shows for any subject file (`C2PA_AI`, `META_AI`) as if cited, as it
  does for timelines (ADR-0025 section 7); an unreadable one is a predicate error.
- **Q3 (b), not the recommendation.** A subject may stay several files (the maintainer's use
  case: a screenshot and the full-size original, both on the person's disk). Every rule applies to
  all of them:
  1. EVIDENCE-RULES section 1: the subject is "one picture or video, given as one or more files";
     every subject file is measured by intake.
  2. The conflict check reads the intake tags of every subject file, cited or not (with Q2 (b)):
     a capture of one file and an AI declaration (`C2PA_AI`, `META_AI`) of another give
     `CONFLICT`, and so does a capture against a `WATERMARK_AI` of any subject file in the run's
     latest `irr.aigen/1` outputs.
  3. An uncited `C2PA_AI_EDIT` of any subject file withholds `AUTHENTIC` (a verdict-time board
     check like B-100: `missing: AUTHENTIC needs no subject file with a signed AI edit: <file>
     shows C2PA_AI_EDIT`), and `MANIPULATED` still needs a cited gate item.
  4. `match.py` names a difference mask by subject and candidate
     (`match/diffs/<subject sha8>-<candidate sha8>.png`), so one subject's run never overwrites
     another's; masks written before keep their names (read by the path in the record).
  5. The strict xfail `test_conflict_escaped_in_a_two_file_subject` becomes a passing test.
- **Q4 (a).** `DETECTOR_MISMATCH`: a `detector` item's family must be the cited result's plugin
  or method (method keys mapped to family names), the result `ok`, and a cited map the named
  method's.
- **Q5 (a).** `RunDir.write_output` refuses `board.json` and any path whose latest ledger line
  names another schema (exit 4); a SCRIPT-CONTRACT section 9 rule for every script.
- **Q6 (a).** An `edited` row of unknown order shows `NEAR_LIMIT_HOLD` at its candidate.
- **Q7.** As decided on 2026-11-19: `READ_URL_UNRECORDED`.
- **Q8 (a).** Query parameter names are read as values by the echo rule.
- **Q9 (a).** Warning `WIDE_CLAIM` over 31 days or a radius over 50 km; the report shows the width.
- **Q10 (a).** The provider order stays; the report states the searches and the browser-only
  sentence (ADR-0027 section 3 item 7).
- **Q11 (a).** `CONTEXT_RULE` compares both claim values a weather or sun record names with the
  board's claims.
- **Q12 (a).** `weather` is a bound family.
- **Q13 (a), with every guard.** `fetch.py` adds the pictures a page's ClaimReviews name to its
  page-picture queue (after the page's own pictures, within the `--page-pictures` budget; basis
  `listed`, `named_by: claim_review`), and ADR-0026 section 6 is amended. `FACTCHECK_MATCH` on
  such a row holds only when every condition of ADR-0026 section 6 holds, each with its own test
  on a named-picture row that fails it: (1) the review's publisher is a listed IFCN signatory
  (`data/factcheckers.json`); (2) the page's own ClaimReview rating classes `false_context` and
  no excluding class (`altered`, `ai_generated`, `satire`, `mixed`, `true`, `ambiguous`); (3) the
  row is of a `NEAR_DUP` class and not near a limit (`near_threshold` false); (4) the item's
  target is a `time`, `place` or `event` claim; (5) the named picture belongs to the ClaimReview
  whose rating is read (a picture named by one review never takes another review's rating on the
  same page).

### Implementation decisions (M6-06 review, approved by the maintainer on 2026-11-20)

Reviewed with the use case, the logic, the options and the result before and after each; every
recommendation was approved:

- **Q13 budget.** The pictures a page's ClaimReview names take at most `K - 1` of the page's
  `K` pictures, at the end of its queue; its own pictures stop at `K` minus their number
  (`K = 1` keeps the own picture). "After every own picture" never reached the named picture on
  the real Aos Fatos page (13 own pictures).
- **Q3 (b) 3.** A `C2PA_AI_EDIT` of any subject file withholds `AUTHENTIC` whether an item cites
  it (of any kind, target, direction or strength) or not.
- **Q3 (b) 1.** A subject file that no latest intake output measures is a predicate error; in
  M6-06 only when the run holds an intake output, without that condition from M6-09.
- **Re-runs.** `RunDir.write_output` refuses an output that replaces a recorded output of its own
  schema while dropping a subject file the replaced one listed (a narrower `intake.py` or
  `aigen.py` run is no re-run; it is written to another `--out`).
- **Q8.** Parameter names are read as values with every rule; cost: a quote holding a parameter
  name of 8 letters or more as words is refused.
- **B-224, option (a).** A picture only a review page's ClaimReview names (`named_by:
  claim_review`) is a page picture for B-139: it gives no `LOCAL_EDIT` and no `NEAR_LIMIT_HOLD`
  of Q6 (`firstseen.py` copies the marker).
- **Stated gaps accepted:** a byte copy of a forensic map outside `forensics/maps/` escapes the
  map rule; a copy of `report/evidence.jpg` elsewhere, or a text with an image signature, passes
  as a picture for an observation; the first bytes of a large picture are read apart from its
  hash. `report/` outputs are protected in M6-02 (B-225). A run started before M6-06 that cites
  records as `observed` items fails `check` (the remedy is a new run).

## Consequences

With the decisions: four strict xfails become passing tests (B-067, B-068, B-196, B-199), Q8 adds
a test for B-200; `check` gains the warnings `NO_EXIFTOOL`, `WIDE_CLAIM` and the violations `OBSERVED_NOT_PICTURE`, `DETECTOR_MISMATCH`,
`READ_URL_UNRECORDED`; every script refuses to replace the board or another schema's output.
Costs, stated: no `AUTHENTIC` through C2PA without exiftool; every subject file's intake tags count in the conflict check; a signed
capture with an undated edited re-share is held; with Q13, a review's markup alone can name the
picture that decides `OUT_OF_CONTEXT`.

## Alternatives considered

Each question lists its options; the main alternative throughout is a stated gap in
EVIDENCE-RULES (keep the behaviour, document it). It was chosen in M5 where a fix would refuse
valid evidence (ADR-0025 A6); here every recommended fix except Q13 refuses only inputs the rules never
intended to count; Q13 is the one place where the alternative of keeping ADR-0026 as decided is
the conservative choice.
