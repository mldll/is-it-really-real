# 0028. Rule decisions carried into M6: observed items cite pictures, captures need exiftool, one subject file, output guards, and the open echo and context gaps

- Status: proposed
- Date: 2026-11-20
- Task: M6-00 (implemented by M6-06; Q10 by M6-01 and M6-02)
- Stand: ADR-0008, ADR-0011, ADR-0013, ADR-0017, ADR-0021, ADR-0023, ADR-0025, ADR-0026;
  EVIDENCE-RULES sections 1, 4, 5, 7, 8 and 9
- Backlog: B-026, B-046, B-048, B-067, B-068, B-148, B-174, B-189, B-196, B-198, B-199, B-200,
  B-202, B-203, B-206 (decided here or recommended); B-019, B-087, B-143, B-181, B-210 to B-216
  (moved to M6-05's real runs, section "Deferred")

## Context

The backlog holds 17 items targeted at M6-00, ten of them `[ARCH]` questions found by the M2-M5
audits. Each is either a gap where a verdict can be higher than the rules intend (a strict xfail
in `tests/adversarial/` pins most of them) or a guard that one script has and the others lack.
They are collected here so the maintainer can decide them together, item by item, before M6-06
implements them. Every recommendation below only lowers a verdict or refuses an input; none adds
a way to reach a verdict.

Each question gives the use case, today's behaviour, the options and the recommendation.

## Questions

### Q1 (B-026). What may an `observed` item cite?

- **Use case.** The agent writes "the shop sign is in Polish" as `observed` evidence against a
  place claim and cites `intake/intake.json`, or a fetched `.txt`.
- **Today.** Any file in the run. The item has origin `agent` and cap 2, so it never decides, but
  the report would show a JSON file as what was "seen".
- **Options.** (a) any decodable picture in the run (a subject copy under `input/`, a keyframe, a
  crop, a fetched image, a thumbnail); (b) only a `crop.py` crop (ADR-0027 section 5); (c) keep.
- **Recommendation: (a).** An observation is about pixels, so it cites pixels; requiring a crop
  would refuse "the whole picture shows snow". The rule is a sniffed image type (`media.py`) on
  the cited file, at add time and in `check` (`OBSERVED_NOT_PICTURE`, a violation). `inferred`
  items are unchanged (they may cite any file: an inference is about records).

### Q2 (B-067, B-046). A capture from an intake record made without exiftool

- **Use case.** A signed capture whose XMP also declares `trainedAlgorithmicMedia`. exiftool reads
  the XMP and gives `META_AI`, which conflicts with `C2PA_CAPTURE` (`CONFLICT`). The agent runs
  `intake.py` on a machine without exiftool (Pillow fallback, fewer fields, no XMP) and cites
  that record: `C2PA_CAPTURE` alone, `AUTHENTIC` (strict xfail
  `test_conflict_escaped_by_citing_the_measurement_without_exiftool`).
- **Options.** (a) the intake predicate gives no `C2PA_CAPTURE` from a record whose
  `metadata.extractor` is not `exiftool`, and `check` warns `NO_EXIFTOOL` naming the remedy;
  (b) `verdict` or `report.py` re-runs `intake.py` and compares the gate-relevant fields (B-046);
  (c) keep, stated gap.
- **Recommendation: (a).** A capture needs the full reading; the cost is that a person without
  exiftool cannot reach `AUTHENTIC` through C2PA (`doctor.py` already reports exiftool as
  required). (b) is rejected in ADR-0027 section 3: a re-run differs by machine and version for
  reasons that are not tampering.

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

### Q4 (B-174). A `detector` item that misnames the plugin, or cites a failed result

- **Use case.** A plugin `ai-detector:alpha` failed (`status: failed`); the agent cites its result
  object as family `ai-detector:beta` with strength 3 for `H:ai_generated`.
- **Today.** The family must be one the schema declares and the pointer must resolve; the board
  does not read the result's own plugin or status. Detector items never decide alone, but the
  score moves.
- **Options.** (a) a reader of `irr.detectors/1` (like the predicates, file and pointer only)
  that `evidence add` and `check` use: the family must equal the cited result's plugin family and
  the result must be `ok` (`DETECTOR_MISMATCH`, a violation); (b) keep, stated gap.
- **Recommendation: (a).** The same check for `irr.forensics/1` (the family must be the cited
  row's method). It is a file rule like the existing ones (ADR-0009), not a predicate.

### Q5 (B-189, B-206). A script output that replaces `board.json` or another schema's output

- **Use case.** `match.py --out board.json` replaces the board with a match record; `revsearch.py
  --out pages/fetch-1a2b3c4d.json` replaces a recorded fetch output with a revsearch record.
- **Today.** `context.py`, `fetch.py` and `factcheck.py` refuse some of these themselves; the
  other scripts were not probed.
- **Options.** (a) `RunDir.write_output` refuses (exit 4) `board.json` at the run's top level,
  anything under `.irr/`, and any path whose latest ledger line names another schema; a
  SCRIPT-CONTRACT section 9 rule, tested for every script; (b) each script on its own (today).
- **Recommendation: (a).** One guard for all scripts, including `report.py`, `evidence.py` and
  `crop.py`. Replacing an output of the same schema stays allowed (a re-run), except where a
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
  the verdict honest without refusing it.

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

- **Use case.** A sun check is made for C1 (time) and C2 (place); the agent later changes C2 by
  adding a new place claim C3 and cites the old record against C1. The record's place no longer
  matches any place claim the board tests, but the item rule compares only the target claim's
  value.
- **Options.** (a) the item rule (`CONTEXT_RULE`) compares both claim values the record names
  with the board's claims of those IDs, for weather and sun records alike; (b) a stated gap.
- **Recommendation: (a).** `check` reads both claims from the board, not from the predicate
  (I9 keeps predicates blind to the board); a mismatch is the existing `CONTEXT_RULE` violation
  with the message "made for another value of C<n>".

### Q12 (B-203). The detector family `weather` outside the weather record

- **Use case.** A `detector` item of family `weather` cites a fetched page; it is an ordinary
  detector item, and the report would show it as a weather check.
- **Options.** (a) `weather` becomes a bound family like the forensic families: only a
  `detector` item citing an `irr.weather/1` record may name it (`FAMILY_UNDECLARED`); (b) keep.
- **Recommendation: (a).** Family names tell the reader which method spoke; one bound name is
  cheap to enforce.

### Q13 (B-198). A review's ClaimReview names a picture its page does not show

- **Use case.** Aos Fatos (M5-07): the review's markup names the picture, the page's HTML does
  not display it, so the picture is never fetched and `FACTCHECK_MATCH` cannot hold.
- **Options.** (a) `fetch.py` adds the pictures the page's ClaimReviews name to the page-picture
  queue, after the page's own pictures and within the same `--page-pictures` budget; (b) keep.
- **Recommendation: (a).** ADR-0026 section 6 counts the review's own picture as the ClaimReview's
  `image`; fetching it is what the rule already intends. The real Aos Fatos fixture's test changes
  with it (`tests/test_factcheck_real_pages.py`).

## Deferred to M6-05 (decided with real end-to-end runs)

These need numbers or cases that only real runs give; M6-05's runbook collects them and the
maintainer decides afterwards (a new ADR or an amendment here):

- B-019: a floor on "strength above 1" (strict xfail `test_strength_just_above_one_...`): count the
  strengths agents actually use.
- B-087: bundling the C2PA interim trust list: count real signed files that read `Valid` only.
- B-143: a note for an unsigned generative-edit declaration: count such files.
- B-181: runs needing more than `MAX_MATCH_CANDIDATES`: record the candidate counts per run.
- B-210 to B-216: the echo and archive gaps of the M5-06 audit: record every redacted query value,
  search route, split query, results page, encoded value, unlisted archive or proxy, and base64
  redirect met in the runs.

## Decision

Pending the maintainer's answers. M6-06 implements the answers; every change to
`docs/EVIDENCE-RULES.md` waits for the maintainer's approval of its PR (`docs/dev/WORKFLOW.md`,
"Merge policy").

## Consequences

With the recommendations: five strict xfails become passing tests (B-067, B-068, B-196, B-199 and,
with Q8, a new one for B-200); `check` gains the warnings `NO_EXIFTOOL`, `SEVERAL_SUBJECTS`,
`WIDE_CLAIM` and the violations `OBSERVED_NOT_PICTURE`, `DETECTOR_MISMATCH`,
`READ_URL_UNRECORDED`; every script refuses to replace the board or another schema's output.
Costs, stated: no `AUTHENTIC` through C2PA without exiftool; one subject file per run; a signed
capture with an undated edited re-share is held.

## Alternatives considered

Each question lists its options; the main alternative throughout is a stated gap in
EVIDENCE-RULES (keep the behaviour, document it). It was chosen in M5 where a fix would refuse
valid evidence (ADR-0025 A6); here every recommended fix refuses only inputs the rules never
intended to count.
