# M6-11: [ARCH] Decisions on the M6-05 findings; create the fix tasks

- Status: ready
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
| G1 | Git Bash rewrites `--pointer /result/...` into `C:/Program Files/Git/result/...`: exit 2 on the first pointer in 15 of 16 runs | `board.py` recognises the rewritten form (the MSYS install prefix before `/result`) and reads it as the pointer, with a note; SKILL.md one-line warning | pending |
| G28 | Windows Python 3.11 release check: 2 `tests/test_settings.py` tests fail; 3.11's `tomllib` parses 4000 nested dotted keys without `RecursionError`, and `irr_common/settings.py` detects a too-deep file only through it | explicit nesting-depth check after parsing (same limit), independent of the interpreter | pending |
| G25 | keys R5: the review's identical copy came under its PageSpeed name (`xAI,P20Plane,...pagespeed...`): Wayback `digest_mismatch`, no archive date, no ORIGIN_AI (the keyless run had the plain name, archived) | `firstseen.py` derives the original name of known rewrite schemes (mod_pagespeed `x<name>,P20...pagespeed.ic.<hash>`) and looks up both | pending |
| G13 | R4: `/result/earliest` was a near-limit `different` row (the review's stamped thumbnail, archived 1 s before the real copy); citing it put NEAR_LIMIT_HOLD on the origin | `firstseen.py` picks `earliest` only from near-duplicate classes not near a limit (as the gates read them) | pending |
| G20 | R4, R7, R9, keys R2/R4/R5: `report.py` refused the first draft (exit 1) and the reason did not reach the transcript | the refusal names the phrase, its line and the rule on stderr | pending |
| G19 | R7: `board.py evidence add --family <run path>/match` accepted | validate `--family` against the known families | pending |
| G9 | R3, R5: an agent heading that repeats a board heading is printed "(the agent's heading) ..." | rename only on an exact clash, or reword the marker | pending |
| G8, G18 | R1, R3-R5: credit excerpts are page chrome (archive lists, footers), repeated; R7: page text glues elements ("2015Updated"), so a quote of the date alone is refused | separate block elements by a space or newline in text extraction; drop repeated and chrome-only credit excerpts | pending |
| G7, G16 | all runs: panel numbers skip (1, 3, 5); claimed times labelled in UTC (a day off); large blank areas when no earlier copy is cited; R6: the compared original not shown; R8: no panel for the deciding signature, no subject panel | number panels in order; label claims in the claim's offset; a signature panel for C2PA gates; show a cited crop's source | pending |
| G6 | all runs: answers of 13-16 lines (limit five); the verdict sentence paraphrased in 14 of 16; outside knowledge in 6 | wording proposal in round 1 of this task | pending |
| G12 | maintainer: "Verdict: No verdict: the cited evidence does not meet the rules of any verdict (UNVERIFIED). Confidence: none." reads as "found nothing" | wording proposal in round 1 of this task | pending |
| G23 | keys R2: the agent said no API keys were set while the Fact Check key was set | wording proposal in round 1 of this task | pending |
| G29 | R6: step 4 (`factcheck.py`) skipped because the review had come through Bing | SKILL.md: step 4 runs in every run | pending |
| G30 | R7 (both runs): `board.py intake --help`, `board.py intake.py` (wrong subcommand forms), exit 2 | `board.py`'s refusal names the script the agent likely meant | pending |
| G31 | R3, R8: one MCP call outside the skill, not named in the transcript | SKILL.md: no tools outside the skill's scripts and the named browser and search steps | pending |

### B. Procedure in the skill text

| # | Finding (runs) | Recommendation | Decision |
|---|---|---|---|
| G2 | R2, R6, R7: the search stops at the first "copy" even when it cannot decide (an `edited` social card, an identical copy on a later review page, an undated copy); Lens or the own browser never ran. keys R2: with Lens run, `OUT_OF_CONTEXT` (high) | "found a copy" for stopping = a near-duplicate row archived before the claimed time (or dated earlier); otherwise go on to the next provider | pending |
| G26 | keys R5, keys R8: no way to withdraw an evidence item, so agents restarted runs (repeated uploads; R8's final run without its search records) | `board.py evidence withdraw <E>` with a reason, logged and shown in the report | pending |
| G11, G14 | R3, R4, R5: agents searched the open web (own browser, Claude Code's WebSearch) and imported the reviews they found | name it in `search-strategy.md` as a fact-check step (text only, results imported, pages untrusted) | pending |
| G10 | I-018 met in R2, R3: a geolocation step could settle the place | keep parked (I-018); note the cases | pending |

### C. Rule questions

| # | Finding (runs) | Recommendation | Decision |
|---|---|---|---|
| G3 | R2: an earlier copy with a broadcaster's corner logo is `edited` (2.6 %, 14 blocks), so no EARLIER_COPY | a difference confined to a corner or edge band (a logo, a caption bar) on an earlier copy counts as `near_duplicate` for EARLIER_COPY, never for LOCAL_EDIT | pending |
| G4 | R3, keys R5/R6 (and M5-07 3 of 8): `FACTCHECK_MATCH` needs the subject to be the review's lead picture; the identical copy in the body does not count | a picture match anywhere on the review page counts when the page's ClaimReview rates the claim | pending |
| G27 | R4, R5, R6 (keys): ratings "Made With AI", "AI Plane Fire", "Altered Image" give no gate | a FACTCHECK_MATCH variant for AI and edit ratings (supports H:ai_generated / H:manipulated) under the same picture-match condition | pending |
| G15 | R6: the agency original aligns (235 inliers, 92 %) but at 16.9-19.1 dB is `different`/`near_duplicate`: no LOCAL_EDIT | for a well-aligned pair, compare after a global tone fit and look for a localised difference before `different` | pending |
| G17 | R7: a 2015 page shows a frame of the video between keyframes (`no_keyframe_near`) | for a candidate that partly aligns with a keyframe, sample frames around it and keep the best | pending |
| G21, G24 | R8: a `Trusted` Pixel capture gives C2PA_CAPTURE for H:authentic only; intake records the signed `signature_time` (and `signed_capture`), unused for the time claim | a `Trusted` capture's signature time supports a time claim of that day (C2PA_CAPTURE on the time claim) | pending |
| G22 | Linux replay R1: the deciding row `crop` 37.75 dB on Windows, `edited` 32.79 dB on Linux, `near_threshold` false on both; R5: an uncited row `edited` 36.3 dB vs `different` 22.1 dB; R3: one `near_threshold` flag differs | flag rows whose class depends on the alignment (two alignments disagree, or a small residual crosses the `edited` limit) as near a limit | pending |
| G5 | R3, R6, R8, keys R3: `computed` 10-20 on an identical copy on a later review page or on unsigned EXIF (gates held) | `check` warns when a `match`-family item cites a row that is later than the claim, or a c2pa item cites unsigned fields | pending |

### D. Deferred items

| Item | M6-05 data | Recommendation | Decision |
|---|---|---|---|
| B-228 (was B-019) | no strength strictly between 1 and 1.5 in 16 runs | keep the strict xfail; revisit at M7-01 with the benchmark | pending |
| B-229 (was B-087) | the one signed subject read `Trusted`, none `Valid` | no bundling now; revisit when a `Valid`-only case appears | pending |
| B-230 (was B-143) | none met | keep open, by: any | pending |
| B-231 (was B-146) | 16 Bing searches, 0 `parse_failed` | keep open with the M3-16 pages, by: any | pending |
| B-232 (was B-181) | largest call 128 rows, no split | no change needed; close | pending |
| B-233-B-239 (was B-210-B-216) | none met (one redacted value without effect) | keep the strict xfails; by: M7-01 (benchmark data) | pending |
| B-226 | (code item moved from M6-05) | a fix task with G19 and G20 (board/report hardening) | pending |
| B-147 (ticked) | 13 Lens searches: 2-3 attempts, 40-60 s, one `blocked`; none near 120 s | keep `VERIFY_WAIT_S` = 120 s | pending |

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

## Outcome

## Follow-ups
