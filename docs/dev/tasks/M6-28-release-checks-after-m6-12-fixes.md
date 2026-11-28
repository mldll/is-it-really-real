# M6-28: [MAINTAINER] Release checks and the tier-A re-check after M6-25 to M6-27

- Status: todo
- Tags: [MAINTAINER] (a local Claude session runs the checks; the machine is idle for the release checks)
- Depends on: M6-25, M6-26, M6-27 (merged)
- Read first: `docs/dev/validation/M6-12-release-checks-after-m6-05-fixes.md` (steps A.3 and D, the Results and
  Follow-ups), `docs/dev/validation/README.md`

## Goal

The milestone's release checks on the last code commit of M6, and a short offline check that the three fixes do on
the M6-12 data what they promise. No live session: the fixes change board checks, report wording and a fact-check
gate, which tier A's records cover.

## Steps

1. **Tier-A re-check** (offline, on the `~/irr-m6-12/tier-a/` copies, with the skill re-extracted at the new
   commit):
   - `board.py check` and `verdict` on the five projected copies (keyless R2, keyless R3, keyed R3, both R8 runs).
     Each gives its projected verdict directly (M6-25).
   - Keyless R5: `match.py` and `board.py` again. M6 gets `FACTCHECK_AI`, and the verdict is AI_GENERATED (M6-27).
   - `report.py` on tier B's R2 (a copy). The earliest-copy line names the dated crop copies (M6-26).
2. **Release checks**: step D of the M6-12 runbook at the new commit, logs in `~/irr-m6-12/release/`, one after
   another on an idle machine (the Linux full suite, then Windows on Python 3.11 and 3.14).
3. Record the results in the M6-12 runbook's "Release checks" table and in this spec. Any finding becomes a
   backlog item or a fix task before M6-99.

## Acceptance criteria

1. The five copies and keyless R5 give the expected verdicts; nothing else in tier A changes.
2. The three release checks pass on one commit of `main` (a timing test that fails under load passes alone, as the
   template says).

## Decisions

(Recorded during the task.)
