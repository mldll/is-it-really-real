# M6-12: [MAINTAINER] Release checks and a reduced re-validation after the M6-05 fixes

- Status: done
- Tags: [MAINTAINER]
- Depends on: M6-13, M6-14, M6-15, M6-16, M6-17, M6-18, M6-19, M6-20, M6-21, M6-22, M6-23, M6-24
- Read first: `docs/dev/validation/M6-05-real-end-to-end-runs.md` (items, results, expected verdicts);
  `docs/dev/tasks/M6-11-decisions-from-m6-05.md` (the fixes and which M6-05 item each must fix); ADR-0030

## Goal

Confirm on one commit of `main`, after every M6-05 fix is merged, that the gaps are closed: each M6-05 item reaches
its expected verdict, the platforms agree, and the release checks pass. Two tiers (decided by the maintainer in
M6-11): an offline re-check of all 16 M6-05 runs that a local Claude session runs without the maintainer, and four
live sessions only for the items whose fix changes what the agent does.

## Deliverables (by the implementing session)

- Runbook `docs/dev/validation/M6-12-<slug>.md` from the template, with:
  - **Tier A (local Claude session, no maintainer time):** copies of the 16 M6-05 runs (`$HOME\irr-m6-05\nokeys` and
    `keys`) re-measured with the new skill: `match.py` and `firstseen.py` into new paths, `board.py verdict` on the
    copy, and for each item the tags the fixed rules now give on the rows M6-05 found (R1 the deciding copy on
    Windows and in the Linux container; R2 the branded copy (overlay); R3 the review's body copy (FACTCHECK_MATCH);
    R4 the review's copy at its own match row (FACTCHECK_AI; `/result/earliest` stays the flagged thumbnail, G13); R5 the pagespeed name (archive date) and the
    review (FACTCHECK_AI); R6 the review (FACTCHECK_EDIT); R7 the 2015 frame (sampled frame); R8 the signature time).
    A cited item that the new tags need is added in the copy by the session, citing the row the M6-05 agent found,
    and recorded as such.
  - **Tier B (the maintainer, one session each, with the Fact Check key, a fresh work folder with the new skill):**
    R2 (search order, Lens in the person's browser, the overlay), R5 (text web search, FACTCHECK_AI, the pagespeed
    name), R7 (sampled video frames), R8 (signature time, landmark place, `answer.md`). Prompts from the M6-05
    items' `case.md`; the one question answered yes / yes / yes.
  - The Linux replay of the four tier-B runs; the release checks (Linux full suite, Windows 3.11 and the newest
    Python), run by the session one after another on an idle machine.
  - Results tables: per item the expected verdict, tier A's tags and verdict, tier B's verdict, answer and image by
    eye, time, departures; the release checks.

## Acceptance criteria

1. The runbook has exact commands for both tiers, the replay and the release checks, and empty results tables.
2. Each M6-05 item names the fix that should reach its expected verdict and the observation that shows it.
3. Verify passes (docs only).

## Out of scope

New items; the benchmark (M7-01); fixing what the re-validation finds (follow-up tasks).

## Decisions

- Runbook: `docs/dev/validation/M6-12-release-checks-after-m6-05-fixes.md`. Tier A replays each copy's own HTTP
  cache (`firstseen.py --offline`); only a timeline whose lookups the cache lacks (keyed R5's original-name lookup, M6-14;
  keyless R7's 2015 row, never dated in M6-05) runs again live, onto the same path. It asks only the Wayback Machine about public image addresses and sends no picture.
- Tier A also runs R1's re-measurement in the Linux container (step A.4), the M6-19 check the spec names for R1.
  The release checks cover M6-13's and M6-19's Windows criteria (the Python 3.11 settings depth, and the classes
  of the matching fixtures with the refinement).
- Tier A sees the board's tags only on cited rows, so it re-cites M6-05's items on the re-measured records (withdraw
  and add, with the same target, direction, kind and strength). It adds an item only where a fix needs one that no
  M6-05 item covers, and records it as added.
- Re-cites keep the pointer kind (`/result/earliest` stays there, since `ORIGIN_AI` and `ORIGIN_TRACED` are given only
  there); fact-check tags are read from match rows only. M6-05 items that `check` now flags (`STRENGTH_UNCLAMPED`, a
  family no longer accepted) are withdrawn and re-added with the same requested strength, so the board clamps them.
- R1 passes on two platforms only with the same class on both builds: a flagged `edited` row against an unflagged copy
  class still splits the verdicts.
- Tier A cannot show M6-16's page text (pages are written at fetch time), so R7's date quote moves to tier B. Keyed R4
  and keyed R7 never fetched the deciding page, so their expected result there is a search miss.
- "The newest Python" on Windows is 3.14, the newest installed on the machine (as in M6-05).
- Tier B's setup step (B.1) failed outside the repository (`git archive`), so it now moves into the repository
  first, and B.3 puts the prompt on the clipboard with a here-string (2026-11-28).
- The release checks move to M6-28, so that they run on the last code commit of M6 (the maintainer, 2026-11-28).

## Outcome

Results in the runbook, "Results" (2026-11-28). 0 wrong verdicts.

- **Tier A:** 13 of the 16 M6-05 runs reach their expected verdict, 5 of them projected (F1). Two are the expected
  search misses (keyed R4 and R7), and keyless R7 is a miss (F2). R1's deciding row has the same class on Windows
  and Linux.
- **Tier B:** 3 of 4 live runs pass (R2, R5, R8), and R7 is a miss (F4). The procedure held in every run: one
  question, the search order and stop test, step 4, one timeline, no restart, and the answer relayed.
- **The Linux replay of the four tier-B runs:** the verdicts, match classes and timelines are equal; the other
  differences are as expected.
- **The release checks** moved to M6-28, after the fix tasks M6-25 to M6-27 (decided by the maintainer on
  2026-11-28, with ADR-0031).

## Follow-ups

F1 to F5 in the runbook, "Follow-ups": M6-25, M6-26, M6-27, B-254, I-024.
