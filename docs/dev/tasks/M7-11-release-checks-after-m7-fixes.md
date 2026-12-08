# M7-11: [MAINTAINER] Release checks and the tier-A re-measure after M7-07 to M7-10

- Status: ready
- Tags: [MAINTAINER] (a local Claude session on the maintainer's machine prepares the runbook and does the offline
  re-measure; the maintainer runs the release checks on an idle machine and the `windows` workflow)
- Depends on: M7-07, M7-08, M7-09, M7-10 (merged)
- Read first: the M7-06 runbook (`docs/dev/validation/M7-06-benchmark-runs-install-check-release-checks.md`:
  "Release checks", "Results", "After the results"), `docs/dev/validation/README.md` ("Re-checking fixes on
  recorded runs", the release-check template), ADR-0033 section 3, `docs/BENCHMARK.md` ("After fixes on this set"),
  `skills/is-it-really-real/scripts/irr_common/gates/match.py` (the ratings-table hash of the fact-check gates)

## Goal

The milestone's release checks on the last code commit of M7. The "after fixes on this set" numbers of the
benchmark come from the recorded M7-06 runs, re-measured offline at that commit, and are marked as tuned on the set.

## Deliverables

1. **A runbook** `docs/dev/validation/M7-11-release-checks-after-m7-fixes.md` (template of
   `docs/dev/validation/README.md`), written when the task is taken. The results go there; the M7-06 runbook (done)
   gains only a pointer to it.
2. **Tier-A re-measure**, offline, on copies of `~/irr-m7-06/scored/`, with the skill at the new commit extracted
   into a new folder ("Re-checking fixes on recorded runs"):
   - **The ratings-table hash.** The fact-check gates (`FACTCHECK_MATCH`, `FACTCHECK_AI`, `FACTCHECK_EDIT`) count
     a match row only when the record's `tools.factcheck_ratings_sha256` equals the installed table's. M7-09
     changes the table, so every recorded match record has a stale hash.
   - For **every** run whose evidence cites a match row: run `match.py` again onto a new path, then withdraw the
     items that cite the old record and add them again on the new one (same target, direction, kind, strength and
     pointer kind). Without this, the six runs that passed through a fact-check tag (bench-held-0002,
     bench-held-0009, bench-dev-0003 to 0006) would show false regressions.
   - **bench-held-0001 and bench-held-0003:** add an item on the review's row (taken by its page and image URL),
     recorded as added. Expected: `FACTCHECK_MATCH` and `OUT_OF_CONTEXT`. Any other outcome is recorded with its
     cause.
   - Every copy: `check`, `verdict`, `report.py`. "Unchanged" means an equal verdict `result`.
   - Score both splits with `score_benchmark.py` from the new commit's worktree. The Markdown goes to
     `docs/BENCHMARK.md`, "After fixes on this set", beside the headline and never replacing it.
   - **Keyframes (M7-08):** bench-held-0010 and bench-held-0011 on Windows and in the Linux container; times as
     M7-08's Outcome states.
3. **Release checks:** the three checks of the template at the new commit, one after another on an idle machine;
   then Run workflow `windows` once on that commit.
4. Any finding becomes a backlog item or a fix task before M7-99.

M7-07 (the shell quoting of a claim value) and M7-10 (the agent's reply) change what an agent does, not a recorded
verdict. Tier A cannot measure them; their effect shows only in later live runs.

## Acceptance criteria

1. bench-held-0001 and bench-held-0003 give their projected verdicts, or the cause is recorded. No other copy
   changes its outcome without a stated reason.
2. `docs/BENCHMARK.md` shows the re-measured tables under "After fixes on this set", marked as tuned on this set,
   with the headline unchanged.
3. The three release checks and the `windows` workflow pass on one commit of `main` (a timing test that fails
   under load passes alone, as the template says).

## Out of scope

- New live runs of the benchmark (tier B).
- Fixing what the re-measure finds: a new task.

## Decisions

## Outcome

## Follow-ups
