# M6-11: [ARCH] Decisions on the M6-05 findings; create the fix tasks

- Status: done
- Tags: [ARCH]
- Depends on: M6-05
- Read first: `docs/dev/validation/M6-05-real-end-to-end-runs.md` (results, departures, deferred data, Linux
  replay, release checks); `docs/EVIDENCE-RULES.md`; `skills/is-it-really-real/SKILL.md` and
  `references/search-strategy.md`; ADR-0028 ("Deferred to M6-05")

## Goal

M6-05 ran the skill on 8 fresh items (16 runs) and found 0 wrong verdicts but 5-6 misses per round, each with a
named cause. This task goes through every finding with the maintainer, records one decision per finding, and
then creates the fix tasks (`ready` specs, in `docs/dev/PLAN.md` before M6-12). The aim set by the maintainer:
the verdicts should reach the expected verdict with no misses, through surgical changes; the evidence model, the
board and the workflow stay as they are. The fix tasks run in the regular workflow without the maintainer; M6-12
then re-runs the release checks and a reduced validation on the same items.

## Deliverables

- This spec: a decision for each finding below (G1-G31) and each backlog item in "Deferred items", recorded
  during the rounds with the maintainer (3-5 items per round).
- Fix tasks M6-13 onwards: `ready` specs and lines in `docs/dev/PLAN.md` (before M6-12); rule changes as ADR
  amendments where a decision changes `docs/EVIDENCE-RULES.md` (approved by the maintainer in this task).
- The backlog items B-226 and B-228 to B-239: ticked with a pointer to their task, or re-targeted.

## Findings

Run IDs are M6-05's items (R1-R8; "keys" = the run with the Fact Check key). Recommendation first, then the
maintainer's decision.

### A. Code and wording, no rule change

| # | Finding (runs) | Recommendation | Decision |
|---|---|---|---|
| G1 | Git Bash rewrites `--pointer /result/...` into `C:/Program Files/Git/result/...`: exit 2 on the first pointer in 15 of 16 runs | `board.py` recognises the rewritten form (the MSYS install prefix before `/result`) and reads it as the pointer, with a note; SKILL.md one-line warning | approved (round 1): M6-13 |
| G28 | Windows Python 3.11 release check: 2 `tests/test_settings.py` tests fail; 3.11's `tomllib` parses 4000 nested dotted keys without `RecursionError`, and `irr_common/settings.py` detects a too-deep file only through it | explicit nesting-depth check after parsing (same limit), independent of the interpreter | approved (round 1): M6-13 |
| G25 | keys R5: the review's identical copy came under its PageSpeed name (`xAI,P20Plane,...pagespeed...`): Wayback `digest_mismatch`, no archive date, no ORIGIN_AI (the keyless run had the plain name, archived) | `firstseen.py` derives the original name of known rewrite schemes (mod_pagespeed `x<name>,P20...pagespeed.ic.<hash>`) and looks up both | approved (round 1): M6-14 |
| G13 | R4: `/result/earliest` was a near-limit `different` row (the review's stamped thumbnail, archived 1 s before the real copy); citing it put NEAR_LIMIT_HOLD on the origin | `firstseen.py` picks `earliest` only from near-duplicate classes not near a limit (as the gates read them) | approved (round 1), then **corrected after review**: no rule change (it would reverse the decision of 2026-11-13); R4 is reached by `FACTCHECK_AI` (R-3); M6-14 adds a `reading-results.md` line: cite the copy's own row, not `/result/earliest` |
| G20 | R4, R7, R9, keys R2/R4/R5: `report.py` refused the first draft (exit 1) and the reason did not reach the transcript | the refusal names the phrase, its line and the rule on stderr | approved (round 1): M6-15 |
| G19 | R7: `board.py evidence add --family <run path>/match` accepted | validate `--family` against the known families | approved (round 1): M6-15 |
| G9 | R3, R5: an agent heading that repeats a board heading is printed "(the agent's heading) ..." | rename only on an exact clash, or reword the marker | approved (round 1): M6-15 |
| G8, G18 | R1, R3-R5: credit excerpts are page chrome (archive lists, footers), repeated; R7: page text glues elements ("2015Updated"), so a quote of the date alone is refused | separate block elements by a space or newline in text extraction; drop repeated and chrome-only credit excerpts | approved (round 1): M6-16 |
| G7, G16 | all runs: panel numbers skip (1, 3, 5); claimed times labelled in UTC (a day off); large blank areas when no earlier copy is cited; R6: the compared original not shown; R8: no panel for the deciding signature, no subject panel | number panels in order; label claims in the claim's offset; a signature panel for C2PA gates; show a cited crop's source | approved (round 1): M6-16 |
| G6 | all runs: answers of 13-16 lines (limit five); the verdict sentence paraphrased in 14 of 16; outside knowledge in 6 | wording proposal in round 1 of this task | approved (round 1): M6-15, see Decisions |
| G12 | maintainer: "Verdict: No verdict: the cited evidence does not meet the rules of any verdict (UNVERIFIED). Confidence: none." reads as "found nothing" | wording proposal in round 1 of this task | approved, option B (round 1): M6-15, see Decisions |
| G23 | keys R2: the agent said no API keys were set while the Fact Check key was set | wording proposal in round 1 of this task | approved (round 1): M6-15, see Decisions |
| G29 | R6: step 4 (`factcheck.py`) skipped because the review had come through Bing | SKILL.md: step 4 runs in every run | approved (round 2): M6-17 |
| G30 | R7 (both runs): `board.py intake --help`, `board.py intake.py` (wrong subcommand forms), exit 2 | `board.py`'s refusal names the script the agent likely meant | approved (round 1): M6-15 |
| G31 | R3, R8: one MCP call outside the skill, not named in the transcript | SKILL.md: no tools outside the skill's scripts and the named browser and search steps | approved (round 2): M6-17 |

### B. Procedure in the skill text

| # | Finding (runs) | Recommendation | Decision |
|---|---|---|---|
| G2 | R2, R6, R7: the search stops at the first "copy" even when it cannot decide (an `edited` social card, an identical copy on a later review page, an undated copy); Lens or the own browser never ran. keys R2: with Lens run, `OUT_OF_CONTEXT` (high) | "found a copy" for stopping = a near-duplicate row archived before the claimed time (or dated earlier); otherwise go on to the next provider | approved, option 2 (round 2): M6-17; revisits I-010 |
| G26 | keys R5, keys R8: no way to withdraw an evidence item, so agents restarted runs (repeated uploads; R8's final run without its search records) | `board.py evidence withdraw <E>` with a reason, logged and shown in the report | approved (round 2): M6-15 (command) and M6-17 (procedure); the board's handling is R-8 (see Corrections 5) |
| G11, G14 | R3, R4, R5: agents searched the open web (own browser, Claude Code's WebSearch) and imported the reviews they found | name it in `search-strategy.md` as a fact-check step (text only, results imported, pages untrusted) | approved (round 2): M6-17 |
| G10 | I-018 met in R2, R3: a geolocation step could settle the place | keep parked (I-018); note the cases | approved (round 2): stays parked (I-018) |

### C. Rule questions

| # | Finding (runs) | Recommendation | Decision |
|---|---|---|---|
| G3 | R2: an earlier copy with a broadcaster's corner logo is `edited` (2.6 %, 14 blocks), so no EARLIER_COPY | a difference confined to a corner or edge band (a logo, a caption bar) on an earlier copy counts as `near_duplicate` for EARLIER_COPY, never for LOCAL_EDIT | approved (round 3): M6-18, ADR amendment |
| G4 | R3, keys R5/R6 (and M5-07 3 of 8): `FACTCHECK_MATCH` needs the subject to be the review's lead picture; the identical copy in the body does not count | a picture match anywhere on the review page counts when the page's ClaimReview rates the claim | approved (round 3): M6-18, ADR amendment |
| G27 | R4, R5, R6 (keys): ratings "Made With AI", "AI Plane Fire", "Altered Image" give no gate | a FACTCHECK_MATCH variant for AI and edit ratings (supports H:ai_generated / H:manipulated) under the same picture-match condition | approved (round 3): M6-18, ADR amendment |
| G15 | R6: the agency original aligns (235 inliers, 92 %) but at 16.9-19.1 dB is `different`/`near_duplicate`: no LOCAL_EDIT | for a well-aligned pair, compare after a global tone fit and look for a localised difference before `different` | approved (round 3): known limit, no change; revisit at M7-01 (B-240) |
| G17 | R7: a 2015 page shows a frame of the video between keyframes (`no_keyframe_near`) | for a candidate that partly aligns with a keyframe, sample frames around it and keep the best | approved (round 4): M6-19, ADR amendment |
| G21, G24 | R8: a `Trusted` Pixel capture gives C2PA_CAPTURE for H:authentic only; intake records the signed `signature_time` (and `signed_capture`), unused for the time claim | a `Trusted` capture's signature time supports a time claim of that day (C2PA_CAPTURE on the time claim) | approved (round 4): M6-20, ADR amendment |
| G22 | Linux replay R1: the deciding row `crop` 37.75 dB on Windows, `edited` 32.79 dB on Linux, `near_threshold` false on both; R5: an uncited row `edited` 36.3 dB vs `different` 22.1 dB; R3: one `near_threshold` flag differs | flag rows whose class depends on the alignment (two alignments disagree, or a small residual crosses the `edited` limit) as near a limit | approved (round 4): M6-19, ADR amendment |
| G5 | R3, R6, R8, keys R3: `computed` 10-20 on an identical copy on a later review page or on unsigned EXIF (gates held) | `check` warns when a `match`-family item cites a row that is later than the claim, or a c2pa item cites unsigned fields | approved (round 4): M6-20, ADR amendment |

### D. Deferred items

| Item | M6-05 data | Recommendation | Decision |
|---|---|---|---|
| B-228 (was B-019) | no strength strictly between 1 and 1.5 in 16 runs | keep the strict xfail; revisit at M7-01 with the benchmark | approved (round 5): floor 1.5, M6-20, ADR amendment |
| B-229 (was B-087) | the one signed subject read `Trusted`, none `Valid` | no bundling now; revisit when a `Valid`-only case appears | approved (round 5): no bundling, by: any |
| B-230 (was B-143) | none met | keep open, by: any | approved (round 5): keep, by: any |
| B-231 (was B-146) | 17 Bing searches, 0 `parse_failed` | keep open with the M3-16 pages, by: any | approved (round 5): keep, by: any |
| B-232 (was B-181) | largest call 128 rows, no split | no change needed; close | approved (round 5): close |
| B-233-B-239 (was B-210-B-216) | none met (one redacted value without effect) | keep the strict xfails; by: M7-01 (benchmark data) | approved (round 5): keep the xfails, by: M7-01 |
| B-226 | (code item moved from M6-05) | a fix task with G19 and G20 (board/report hardening) | approved (round 5): M6-15 (settings in the ledger at init, decided 2026-11-23) |
| B-147 (ticked) | 13 Lens searches: 2-3 attempts, 40-60 s, one `blocked`; none near 120 s | keep `VERIFY_WAIT_S` = 120 s | approved (round 5): keep 120 s |

## Acceptance criteria

1. Every finding G1-G31 and every item in "Deferred items" has a recorded decision.
2. Every decision that needs work has a task in `docs/dev/PLAN.md` (before M6-12) with a `ready` spec whose
   acceptance criteria name the M6-05 item it must fix.
3. Rule changes are ADR amendments approved by the maintainer in this task.

## Out of scope

Implementing the fixes (the M6-13+ tasks do); the benchmark (M7-01). M6-11's last step turns M6-12's outline
into a `ready` spec (acceptance criteria and out of scope included).

## Decisions

Recorded per round with the maintainer.

### Round 1 (2026-11-25): code and wording fixes

Approved as recommended. Tasks:

- **M6-13 Windows and portability** (G1, G28): `board.py` reads a `--pointer` that Git Bash rewrote (the MSYS
  install prefix before `/result/...`) as the JSON pointer it was, with a note; SKILL.md warns in one line.
  `irr_common/settings.py` checks the nesting depth itself, so Python 3.11 refuses a too-deep file as 3.14 does.
- **M6-14 Timeline** (G25; G13 corrected after review, see "Corrections"): for known rewritten picture names (mod_pagespeed `x<name>,P20...pagespeed.ic.<hash>`)
  it also looks up the original name.
- **M6-15 Board and report input checks, answer and verdict wording** (G19, G20, G30, G9, G6, G12, G23): `--family`
  validated; a refused draft names the phrase, line and rule; a wrong subcommand names the likely script; the
  "(the agent's heading)" prefix only on an exact clash; and:
  - **G12, option B.** UNVERIFIED reads "Not decided" and the report header drops "confidence: none" for UNVERIFIED
    (`**Verdict: UNVERIFIED** (not decided)`). When the board writes an `open:` note that a claim or hypothesis
    "reaches the threshold" without its gate, the sentence states the direction mechanically from that note:
    "Not decided: the evidence points against the claimed time (likelihood ratio 1/1280), but it does not meet the
    rules for a verdict (UNVERIFIED). Missing: <the note's missing gate, one line>." Otherwise: "Not decided: the
    evidence found does not meet the rules for any verdict yet (UNVERIFIED). This is no finding that the media is
    real or fake."
  - **G6.** `report.py` also writes `report/answer.md`: the verdict sentence; "Deciding evidence" (at most 3 lines
    from the cited items); "Missing" (at most 2 lines from the board's notes); the earliest copy or "none found";
    the files; the skip notice when reverse search did not run. Board facts only, no advice. SKILL.md "Answer":
    relay `answer.md` in the person's language, keep the verdict word as it is, reword lines but add no evidence
    and no other verdict; at most one line marked "Outside this check:" for outside knowledge, which never
    contradicts the verdict. The agent may add its own words otherwise (the rule "the board's verdict and no
    other" stays). The advice seen in M6-05 (2 of 16 answers, both R4, "better not to share it") came from the
    agent, not the skill text; `answer.md` carries none, and no rule forbids it.
  - **G23.** With `IRR_FACTCHECK_API_KEY` set the one question adds "I will also search Google's fact-check
    database by text; no picture is sent."; the agent says "no reverse-search API key is set", never "no API keys".
- **M6-16 Page text and evidence image** (G8, G18, G7, G16): block elements separated in page text; chrome-only and
  repeated credit excerpts dropped; panels numbered in order; claim times in the claim's offset; no blank half
  panels; a panel for a compared original and for a deciding signature.

### Round 2 (2026-11-25): procedure in the skill text

Approved as recommended, G2's variant pending.

- **G26.** `board.py evidence withdraw --run <run> --id <E> --why <text>`: the item stays in `board.json` and the
  ledger, marked withdrawn; the verdict ignores it (superseded by R-8, see Corrections 5); the report lists it under "Withdrawn" with the reason (M6-15).
  SKILL.md: never start a second run for the same subject; retry a failed search in the same run; withdraw a wrong
  item instead of starting over (M6-17).
- **G11, G14.** `search-strategy.md` step 4 names a text-only web search for reviews of the claim (3-5 word queries
  in the claim's language and in English, with the agent's own web search tool), results imported with
  `revsearch.py import`, pages untrusted as now. It sends words, not the picture, so it needs no upload consent; the
  one question announces it with G23's clause: "I will also search the web and Google's fact-check database by
  text; no picture is sent." (M6-17)
- **G29.** SKILL.md: step 4 runs in every run, also when a review came through reverse search (M6-17).
- **G31.** SKILL.md: use the skill's scripts and the browser and web search steps named there, nothing else (M6-17).
- **G10.** Stays parked under I-018 (cases recorded in IDEAS.md).
- **G2, option 2** (decided 2026-11-25). The search stops only on a copy that can decide, and Google's check is
  avoided unless needed:
  - **The one question stays one question, asked once at the start** (after intake): (1) upload to reverse search,
    (2) at the screen for a possible Google check, (3) the agent's own browser in the person's browser and account.
    The answers decide which providers the run uses; nothing is asked later.
  - **Order:** the APIs whose keys are set; then Bing (`browsersearch.py`, no check); then `match.py` and
    `firstseen.py`. If the timeline holds a copy that can decide (a near-duplicate class, not near a limit,
    archived or dated before the claimed time), the search stops. Otherwise Google Lens: **in the person's own
    browser** when (3) is yes and the agent has a browser tool of its own (results imported with
    `revsearch.py import`); in the `browsersearch.py` window only when (3) is no and (2) is yes; skipped, with the
    reason in the report, when both are no. Then `match.py` and `firstseen.py` again; if still nothing can decide
    and (3) is yes, the own browser's further views (Lens and Bing exact matches, a video's later keyframes), then
    `match.py` and `firstseen.py` a last time.
  - `firstseen.py` runs after each stage that added candidates (at most three times), not once; earlier records are
    superseded by the last (cached Wayback answers make repeats quick).
  - Data: in M6-05 the `browsersearch.py` window showed Google's check in 13 of 13 Lens searches (a new temporary
    profile per search, ADR-0019); Lens in the person's signed-in Chrome showed none (R8, and a re-check on
    2026-11-25). The window stays the fallback for agents without a browser tool. I-010 ("own browser as the
    default provider", rejected 2026-11-05) is accepted for Lens in this form; IDEAS.md records it.

### Round 3 (2026-11-25): rule questions, part 1

Approved as recommended. Rule changes go into **M6-18 Fact-check and overlay rules** (G3, G4, G27), with ADR
amendments whose exact text the maintainer approves in this task (below, before the task starts).

- **G3.** A difference confined to a corner or an edge band (small, touching the border: a logo, a caption bar, a
  watermark) gives `near_duplicate` with `overlay: true` on the row. Such a row counts for `NEAR_DUP` and
  `EARLIER_COPY`, never for `LOCAL_EDIT`. (R2: a broadcaster's branded card, 2.6 % in the lower-left corner.)
- **G4.** For `FACTCHECK_MATCH`, when the review names no picture, any picture the page shows (a page picture, basis
  `listed` or `engine`, not near a limit) qualifies, if the page carries exactly one review or all its reviews
  fall in one rating class; every other condition stays. (R3: a byte-identical copy in the review's body; M5-07:
  3 of 8.)
- **G27.** `FACTCHECK_AI` (rating class `ai_generated`, supports `H:ai_generated`, decides `AI_GENERATED` at medium
  confidence alone) and `FACTCHECK_EDIT` (rating class `altered`, supports `H:manipulated`, decides `MANIPULATED`
  at medium confidence alone), under `FACTCHECK_MATCH`'s conditions as amended by G4; their own class is not
  excluding for them. `data/factcheck-ratings.json` classifies the per-article labels met in M6-05 ("Made With
  AI", "AI Plane Fire", "Altered Image", "AI-Doctored", "Old Photo"). (R4, R5, R6.)
- **G15.** Known limit, no change: matching after a tone fit was switched off in M4-14 for good reasons, and G27
  reaches R6 through the fact-check. Revisit with M7-01's benchmark.
- **Process (option b).** The maintainer approves each rule change's exact ADR amendment and EVIDENCE-RULES wording in
  this task. The task that implements it may then merge its PR itself when the merged rule text equals the
  approved text (`docs/dev/WORKFLOW.md` keeps "leave open" for any other change of EVIDENCE-RULES).

### Round 4 (2026-11-25): rule questions, part 2

Approved as recommended; ADR amendment texts approved in this task before the tasks start (option b).

- **G17 (M6-19).** When a candidate matches no keyframe of a video, `match.py` samples frames around the keyframe
  nearest to it by perceptual hash (about +-2 s at 4 frames a second, at most about 20 per candidate), matches
  them and keeps the best with its time. EVIDENCE-RULES: "a candidate matching one keyframe" becomes "one frame (a
  keyframe or a sampled frame)". (R7: a 2015 news page's frame of the video between keyframes.)
- **G22 (M6-19).** After RANSAC, the alignment is refined deterministically (least squares on the inliers), so the
  platforms agree; "Rows near a limit" also flags an `edited` row whose differing area is small (about 1.5 % or
  less) while its PSNR outside that area meets a copy threshold. (Linux replay R1: `crop` on Windows, `edited` on
  Linux, unflagged.)
- **G21, G24 (M6-20).** For a `Trusted` camera-capture manifest (a `c2pa.created` action with a capture source type,
  no ingredients), the signature time counts as a signed upper bound of the capture time: `C2PA_CAPTURE` supports a
  time claim whose window contains it. `references/evidence-for-agents.md`: a place claim can rest on a landmark
  identified in the picture, a page that documents the landmark's location and the file's GPS (no rule change).
  (R8: a `Trusted` Pixel capture with no signed capture time or GPS.)
- **G5 (M6-20).** The board clamps to strength 2 (`STRENGTH_CLAMPED`): a `match` or `firstseen` item against a time
  claim whose cited row has no archive date or a later one; a `c2pa` item on a time or place claim with no signed
  value for it. (R3, R6, R8: strengths above what the file shows; they now feed G12's sentence.)

### Round 5 (2026-11-25): deferred items and M6-12

Approved as recommended. B-228: a gate item or independent origin needs strength at least 1.5 (M6-20, ADR
amendment). B-229 no bundling; B-230, B-231 kept (by: any); B-232 closed (largest call 128 of 400 rows); B-233 to
B-239 keep their strict xfails (by: M7-01, benchmark data); B-226 in M6-15 (the maintainer's decision of 2026-11-23:
settings in the ledger at init, `report.py` refuses a mismatch); B-147 `VERIFY_WAIT_S` stays 120 s. M6-12: release
checks, the M6-05 items re-run with the new skill, and the Linux replay (scope settled with the maintainer below).

## Rule texts for approval (option b)

Each block names the ADR that records the amendment and the exact `docs/EVIDENCE-RULES.md` wording. The implementing
task may merge its PR itself when the merged wording equals the approved wording below (tests and code follow it).
Status: **approved by the maintainer on 2026-11-25** (R-1 to R-7 as drafted; R-8 with the
corrections after the review); recorded in ADR-0030.

### R-1 (G3, M6-18): an overlay at the border is no edit

**ADR-0030 "Rule decisions from M6-05"**, section 1. Context: R2, an earlier copy that is a broadcaster's social card
(a logo in a corner) was `edited` and decided nothing.

`match.py` (ADR-0016 section 1 amended): a pair that would be `edited` whose differing blocks all lie in one connected
region that touches the picture's border and covers at most 5 % of the overlap is classed `near_duplicate`, with
`overlay: true` and the region's box on the row. The overlay test is decided before the near-limit tests of ADR-0030 section 5; a row near a limit by
the existing flags (within 1.5 dB of a PSNR limit, 0.2 points of the region minimum, the tone-mapped fallback) is never
re-classed.

EVIDENCE-RULES, the `NEAR_DUP` row, appended: "A `near_duplicate` row with `overlay: true` (a difference confined to
one region at the border, at most 5 % of the overlap: a logo, a caption bar, a watermark; ADR-0030 section 1) counts
like any `NEAR_DUP` class."
EVIDENCE-RULES, the `LOCAL_EDIT` row, appended to the conditions: "and the candidate is not a row with `overlay:
true` (a border overlay is a publisher's mark, not an edit of the scene; ADR-0030 section 1)".

### R-2 (G4, M6-18): a review's own picture

**ADR-0030 section 2** (amends ADR-0026 section 6). Context: R3, M5-07 (3 of 8): the subject was shown in the
review's body, while the lead picture was the fact-checker's stamped card.

EVIDENCE-RULES, the `FACTCHECK_MATCH` row: "or, when R names none, a lead picture of the page (`og:image`,
`twitter:image`)" becomes "or, when R names none, a lead picture of the page (`og:image`, `twitter:image`) or any
other picture the page shows (a page picture with basis `listed` or `engine`), the latter only when the page carries
exactly one review or all its reviews fall in one rating class (ADR-0030 section 2)".

### R-3 (G27, M6-18): fact-check ratings of AI and of edits

**ADR-0030 section 3** (amends ADR-0026 section 6 and 8.1 steps 2-3). Context: R4, R5, R6: a listed fact-checker's
review shows the subject and rates it AI-made or altered; no gate read it.

EVIDENCE-RULES, two new rows after `FACTCHECK_MATCH`:
- "`FACTCHECK_AI` | `irr.match/1` (pointer `/result/candidates/<i>`) | every condition of `FACTCHECK_MATCH` (as
  amended by ADR-0030 section 2), except that R's rating is in the class `ai_generated` and the excluding classes
  are `false_context`, `altered`, `satire`, `mixed`, `true` and `ambiguous`; it supports `H:ai_generated` only |
  M6"
- "`FACTCHECK_EDIT` | `irr.match/1` (pointer `/result/candidates/<i>`) | every condition of `FACTCHECK_MATCH` (as
  amended by ADR-0030 section 2), except that R's rating is in the class `altered` and the excluding classes are
  `false_context`, `ai_generated`, `satire`, `mixed`, `true` and `ambiguous`; it supports `H:manipulated` only |
  M6"

8.1 step 2, first bullet: "`C2PA_AI`, or" becomes "`C2PA_AI` or `FACTCHECK_AI`, or".
8.1 step 3: "carries `LOCAL_EDIT` or `C2PA_AI_EDIT`" becomes "carries `LOCAL_EDIT`, `C2PA_AI_EDIT` or
`FACTCHECK_EDIT`".
Conflict pairs (8.1 step 1): `C2PA_CAPTURE` and `ORIGIN_TRACED` against `FACTCHECK_AI` as against `ORIGIN_AI`;
`C2PA_CAPTURE` against `FACTCHECK_EDIT` as against `LOCAL_EDIT`.
"What a contradiction rests on" gains the same note form for `FACTCHECK_AI` and `FACTCHECK_EDIT`.
`data/factcheck-ratings.json`: "Made With AI", "AI Plane Fire", "AI-Doctored" in `ai_generated`; "Altered Image" in
`altered`; "Old Photo" in `false_context` (the labels met in M6-05).
Confidence (8.4): unchanged (one review is one origin: medium; with a second origin's gate item, high).

### R-4 (G17, M6-19): a frame of a video, not only a keyframe

**ADR-0030 section 4** (amends ADR-0023 section 3.9). Context: R7, a 2015 news page shows a frame of the video
between two keyframes (`no_keyframe_near`).

`match.py`: for a video subject, a candidate that matches no keyframe is compared with frames sampled around the
keyframe nearest to it by perceptual hash (every 0.25 s within 2 s, at most 17 frames); the best is kept with its
time (`frame_time_s`, `keyframe: null`, `sampled_from` the keyframe index). Same thresholds and flags as a
keyframe.
EVIDENCE-RULES, the `EARLIER_COPY` row: "a candidate matching one keyframe of a video counts" becomes "a candidate
matching one frame of a video counts (a keyframe, or a frame `match.py` sampled near one; ADR-0030 section 4)".

### R-5 (G22, M6-19): alignment stability

**ADR-0030 section 5** (amends ADR-0023 section 4.3). Context: the Linux replay of R1, a deciding row `crop` on
Windows and `edited` on Linux, unflagged.

`match.py`: after RANSAC, the transform is refined by a least-squares fit on the inliers (deterministic), and the
classes are decided on the refined transform.
EVIDENCE-RULES, "Rows near a limit", the sentence "its class was decided within 1.5 dB of a PSNR limit or 0.2
points of the region minimum, or by the tone-mapped fallback" gains: ", or it is an `edited` row that is not an overlay
row (its difference does not touch the border; ADR-0030 section 1) whose differing blocks cover at most 1.5 % of the overlap while the PSNR outside them meets its copy class's limit (a residual of
the alignment can cross the `edited` limit on another build; ADR-0030 section 5)".

### R-6 (G21, G24, M6-20): the signature time of a camera capture

**ADR-0030 section 6** (amends ADR-0013 section 4 and ADR-0017). Context: R8, a `Trusted` Pixel capture whose
manifest signs no capture time; its signature time is the moment of capture.

EVIDENCE-RULES, "Claim-value match" of `C2PA_CAPTURE` for a time claim: after "(each `c2pa.created` action's `when`,
and the EXIF assertion's `DateTimeOriginal` with `OffsetTimeOriginal`)" add: "; when the active manifest signs no
capture time, its signature time (`signature_time`, the time the signer put on the claim signature) stands in for
it, as an upper bound of the capture: the claim's `[start, end]` must contain it. This holds only for the active
manifest of a capture as `C2PA_CAPTURE` defines it (a `c2pa.created` action with a capture source type and no
`parentOf` ingredient); a manifest with ingredients or edits gets no time match from its signature time (ADR-0030
section 6)".
Place claims: unchanged (no signed GPS, no `C2PA_CAPTURE` for the place).

### R-7 (G5, B-228, M6-20): strength clamps and the floor

**ADR-0030 section 7** (amends ADR-0007 and ADR-0008, resolves B-019/B-228). Context: R3, R6, R8 strengths above
what the cited file shows; `nextafter(1, 2)` as a gate item.

EVIDENCE-RULES 8.0: "and a strength above 1" becomes "and a strength of at least 1.5"; "on items of strength 1"
becomes "on items of strength below 1.5"; the last sentence becomes "An item of strength below 1.5 is neither a
gate, nor an independent origin, nor corroboration (ADR-0030 section 7; strength 1 adds no weight, ln 1 = 0)."
EVIDENCE-RULES section 4, after "Strength above the kind's cap is clamped": "Two more clamps, to 2, reported as
`STRENGTH_CLAMPED` with the reason (ADR-0030 section 7): an item of family `match` or `firstseen` whose target is
a time claim and that carries neither `EARLIER_COPY` nor `FACTCHECK_MATCH` (its row shows no earlier existence
and no review of the claim); an item of family `c2pa` whose target is a time or place claim and that
carries no `C2PA_CAPTURE` for it (the claim's value is not signed)."

### R-8 (G26, M6-15): a withdrawn evidence item

**ADR-0030 section 8** (amends ADR-0011). Context: keyed R5 and R8, agents restarted the run because a wrong item
could not be taken back.

EVIDENCE-RULES section 3, new paragraph: "**Withdrawn items** (ADR-0030 section 8). `board.py evidence withdraw`
marks an item withdrawn with a reason and a time; the item stays in `board.json` and the ledger, and the report lists
it under "Withdrawn". A withdrawn item adds no score, satisfies no gate, is no origin and no corroboration. Its tags
still count in the conflict check (8.1 step 1), and a timeline it cites still withholds `AUTHENTIC` (8.3 step 5):
withdrawing never hides a conflict or an earlier copy. A withdrawn item cannot be withdrawn again or superseded."

### Not a rule change (for the record)

G21's place guidance (`references/evidence-for-agents.md`), G2's search order (skill text; recorded in ADR-0030
section 9), G25 (which name `firstseen.py` looks up), G12 and G6 (report wording) change no rule above. G13's
rule part was dropped (correction 2): `/result/earliest` keeps the maintainer's decision of 2026-11-13.

### Corrections after the reviewer (2026-11-25, approved by the maintainer)

1. R-7's first clamp clamped every `match` item against a time claim (match rows carry no archive date), which
   would have switched off `FACTCHECK_MATCH` against time claims; it now spares items carrying `EARLIER_COPY` or
   `FACTCHECK_MATCH`.
2. G13 is not changed: taking flagged rows out of `/result/earliest` reverses the decision of 2026-11-13 ("a flagged
   row never eases a verdict"). R4 reaches `AI_GENERATED` through `FACTCHECK_AI` (R-3), which needs no origin count;
   M6-14 keeps G25 and a `reading-results.md` line.
3. Option b is written into `docs/dev/WORKFLOW.md` ("Merge policy"): a maintainer-role session may merge a PR that
   implements ADR-0030's approved wording word for word (M6-15, M6-18, M6-19, M6-20); contributor sessions leave
   such PRs open.
4. R-1 and R-5: the overlay test comes first; R-5 flags only `edited` rows that are not overlays; R-1's "never
   re-classed" means the existing near-limit flags. M6-19 depends on M6-18 and tests a border logo of 1.5 % or less.
5. G26's `evidence withdraw` is rule R-8 (ADR-0030 section 8): no score, gate, origin or corroboration; its tags
   still count in the conflict check and its timeline still withholds `AUTHENTIC`. M6-15 implements it under option b.

Also: answer (1) gates every reverse search, Lens in the person's own browser included; answer (3) alone allows no
upload (privacy, `CLAUDE.md` rule 7).

## Outcome

Five decision rounds with the maintainer on 2026-11-25: every finding G1-G31 and every deferred item has a recorded
decision. Rule changes: ADR-0030 (accepted; exact EVIDENCE-RULES wording approved above, R-1 to R-8). Tasks created
with `ready` specs: M6-13 to M6-20 (the fixes) and M6-12 (the maintainer's re-validation, two tiers); backlog items
re-targeted or ticked in `docs/dev/PLAN.md`; I-010 accepted for Lens in `docs/dev/IDEAS.md`. Projected on the M6-05
data, all eight items reach their expected verdict; M6-12 checks it.

## Follow-ups
