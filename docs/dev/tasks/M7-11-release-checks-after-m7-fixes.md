# M7-11: [MAINTAINER] Release checks and the tier-A re-measure after M7-07 to M7-10

- Status: done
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

- **Copies under their run ID** (2026-12-09). The scripts refuse a directory not named like a run ID, so the renamed
  copies in `~/irr-m7-06/scored/` cannot be worked on in place. The runbook copies each one to
  `~/irr-m7-06/m711/irr-runs/<run ID>/` with `item.txt`, the scorer's other form of a run directory; `scored/`
  stays as the M7-06 reference.
- **The verdict goes to `report/verdict.json` of each copy**, since the scorer reads only that file and checks it is
  current; the M7-06 verdict to compare with stays in `scored/`. `skill-commit.txt` stays `a513128` (the agent's
  build); the re-measure's commit is recorded in the runbook and in `docs/BENCHMARK.md`.
- **No item is added for bench-held-0001 and bench-held-0003.** Their M7-06 items already cite the Lead Stories
  review's own picture (0001: E1 on C1; 0003: E1 and E2 on C1 and C3); re-citing them on the new match record gives
  `FACTCHECK_MATCH`. Deliverable 2's added item applies only where no old item covers the row
  (`docs/dev/validation/README.md`, "Re-checking fixes on recorded runs").
- **The comparison maps item IDs.** Re-cited items get new IDs, which the verdict's deciding gates and notes name;
  the runbook maps each new ID back to the withdrawn one before comparing `result`.
- **Dry run while writing the runbook** (2026-12-09, at `fe80859`, on scratch copies outside `~/irr-m7-06/`):
  bench-held-0001 and -0003 gave OUT_OF_CONTEXT (medium) through `FACTCHECK_MATCH`; bench-held-0006 gained
  `FACTCHECK_AI` beside `ORIGIN_AI` with the same verdict; bench-held-0004 gave `result equal`. The recorded
  results come from the runbook's own run.
- **Six runs recorded apart, no rule change** (the maintainer, 2026-12-09). The reviewer found, and a check on
  bench-held-0009 confirmed, that deliverable 2's re-cite does not work for the six runs it names (bench-held-0002,
  -0009, bench-dev-0003 to 0006). Their items carry a `FACTCHECK_*` tag from a record made with the old rating
  table, so `check` finds `GATES_CHANGED`. A withdrawn item that lost a tag keeps it and asks for a new run
  (ADR-0031 section 1). Options put to the maintainer:
  - record them apart;
  - drop the rating-table pin of the `FACTCHECK_*` gates;
  - allow a withdrawn item's tag loss when the only cause is a stale table hash.

  The maintainer chose the first. The six keep their M7-06 outcome with the stated reason and are `not_run` in the
  re-measured scores. A new match record of each shows whether its row still gives the tag (runbook, A.3b). The
  limit is stated in `docs/dev/validation/README.md`, "Re-checking fixes on recorded runs".

## Outcome

- Runbook written (2026-12-09): `docs/dev/validation/M7-11-release-checks-after-m7-fixes.md`, with the tier-A
  re-measure (A.1 to A.6), the release checks (B) and the `windows` workflow (C); the M7-06 runbook points to it.
- Deviation from deliverable 2: six of the eleven runs that cite match rows are recorded apart, not re-measured (the
  maintainer's decision above); `docs/dev/validation/README.md` states the limit.
- Results (2026-12-09, at `b106cfa`; runbook, "Results"): bench-held-0001 and -0003 now give OUT_OF_CONTEXT
  through `FACTCHECK_MATCH` (AC1); bench-held-0006 gains `FACTCHECK_AI`; the six runs recorded apart keep their tag
  on a new record; every other copy is unchanged (bench-held-0012: one explained note). Both videos give equal
  keyframes on both builds. `docs/BENCHMARK.md`, "After fixes on this set", holds the tables (AC2). The Linux
  suite, both Windows suites and the `windows` workflow passed on `b106cfa` (AC3).

## Follow-ups

- For the M7-99 decision round: whether the `FACTCHECK_*` gates need the rating-table hash pin (ADR-0026 section 6).
  `check` already compares an item's stored tags with the tags the installed table gives now. The pin's cost was
  met here: after a table change, a run whose items carry a fact-check tag cannot be re-measured or continued,
  even when the row's class is unchanged. Without the pin, such a run would show no change.
- For M7-99: M7-10's follow-up (copy the answer check into a runbook's answer step) had no answer step here, since
  M7-11 made no live run. The check is in `docs/dev/validation/README.md` ("End-to-end runs with a live agent");
  the next live runbook uses it.
