# M7-06: [MAINTAINER] Benchmark runs, multi-agent install check and release checks

- Status: ready
- Tags: [MAINTAINER]
- Depends on: M7-01, M7-02, M7-03, M7-05
- Read first: `docs/decisions/0033-benchmark-and-release.md`, `docs/BENCHMARK.md`, `cases/README.md` ("Benchmark
  items"), `docs/INSTALL.md`, `docs/dev/validation/README.md` (all sections; the M6-05 runbook,
  `git show c734c1e:docs/dev/validation/M6-05-real-end-to-end-runs.md`, is the model for the runs)

## Goal

The first public measure of the skill. The benchmark of ADR-0033 runs on a frozen build: 12 new items and the 8
M6-05 items, all keyless with the maintainer at the screen. The skill is also installed with the `skills` CLI into
Claude Code and at least two other agents, the milestone's release checks run on the same commit, and the results
go to `docs/BENCHMARK.md`.

**Division of work** (the maintainer's decision, 2026-11-30): a local Claude session with a browser tool does
every step it can. That covers finding and drafting items, fetching files, preparing work folders, scoring,
replaying, reading logs and outputs, and writing results. The maintainer does only what needs them:
- approving the items;
- the live agent sessions, answering the one question with yes to all three parts and solving any Google check;
- installing other agents;
- the release checks;
- anything that needs their accounts.

The runbook marks each step **AI** or **Maintainer**.

## Deliverables (the runbook `docs/dev/validation/M7-06-*.md`, written when the task is taken)

1. **Item selection (AI, approved by the maintainer).**
   - Quotas: 4 out of context, 3 AI-generated, 2 edited, 2 videos (30 s to 3 min), 1 genuine.
   - Sources: fact-checks published in the 12 months before selection, at least 3 languages and 3 regions, by
     topic before difficulty.
   - Exclusions: the items of M3-08, M5-07 and M6-05, and B-257; private individuals, minors and graphic content.
   - The session proposes candidates with their review links, then fetches the circulating copy (never a
     screenshot of the review) into `validation-media/M7-06/<id>/`. It drafts `case.json` with
     `expected`, `also_correct` and `known_limits` declared now, plus the prompt from the runbook template.
   - The 8 development items are drafted from `validation-media/M6-05/<ID>/case.md`; B-257 is optional.
   - `bench_case.py check` passes, the maintainer approves the list, and the session opens the freeze PR:
     `cases/bench-*` and `cases/bench-set.json`, merged before any run. The commit after it is the frozen build.
2. **Release checks (Maintainer)** on the frozen commit, from the template in `docs/dev/validation/README.md`.
3. **Work folder by install (AI prepares, Maintainer runs).** `npx skills add <repo>/skills/is-it-really-real -a
   claude-code --copy` into a work folder outside the repository, at the frozen commit. This replaces the M6-05
   `git archive` and is also the Claude Code install check. Then `doctor.py`, no API key set, and
   `IRR_COMMAND_LOG` per run.
4. **Runs (Maintainer).** One new session per item: the prompt from `case.json`, the one question answered yes to
   all three parts, and any Google check solved. The session ends after the answer. Development items run after
   the held-out ones. The start time and departures go in the run's notes.
5. **Scoring and checks (AI).**
   - `score_benchmark.py` on both splits.
   - Departures from the command logs (the M6-05 list).
   - The report text of each run checked against `references/` (untrusted text not rendered, the verdict sentence
     matching).
   - A Linux replay in the local container for every held-out run, comparing verdicts and deciding rows.
   - Every `wrong` traced to its cause.
   - Optional baseline without the skill, as M6-05 did.
6. **Multi-agent install check (Maintainer installs, AI checks).**
   - `npx skills add ... --list` shows only `is-it-really-real` (ADR-0033 section 5; records whether
     `metadata.internal` hid the development skills).
   - Install with `-a codex` and `-a gemini-cli`, or the agents the maintainer has, at least two besides Claude Code.
   - In each agent, one run of the synthetic camera fixture with the claim of `e2e-0003` (no upload needed):
     whether the agent found the skill, resolved the skill folder for `${CLAUDE_SKILL_DIR}`, ran `doctor.py` and
     `intake.py`, and reached a verdict and a report.
7. **Data for open items (AI, from the runs).**
   - The echo and archive forms of B-233 to B-239.
   - Colour-shifted originals (B-240) and video renditions (B-254).
   - The rating label of B-259 if B-257 runs.
   - Report drafts refused or passed by the wording check (B-262).
   - Overlay rows near 5 % (B-289).
   - Any run with a visible sky for the sun check (B-306).
   - A TikTok file's `aigc_label_type` (I-026).
   - A non-English rating that denies an AI or edit claim (I-027).
   - Each is recorded with "met" or "none met".
8. **Results (AI).**
   - `docs/BENCHMARK.md`: per item, totals with intervals, misses by limit, the development set apart, the install
     check and the baseline.
   - `docs/VALIDATION.md` at the close.
   - A fix task with a spec for every `wrong`, and for any miss the maintainer wants fixed before the release;
     other follow-ups go to the spec for the close. A fix task changes code, so the release checks run again on
     its merge (as M6-28).

## Acceptance criteria

1. The set is frozen in a merged PR before the first run. The runs name its commit and set hash.
2. All 12 held-out and 8 development items are run, or each one not run has a recorded reason.
3. `docs/BENCHMARK.md` holds the scorer's tables for both splits, generated by `score_benchmark.py --markdown`.
4. Release checks are green on the frozen commit, or a fix task exists.
5. The install check is recorded for Claude Code and at least two other agents.
6. Every data item of deliverable 7 is recorded as met (with what was seen) or none met.

## Out of scope

- Fixing what the runs find (fix tasks), changing a rule, or editing an item after its run.
- Keyed runs (ADR-0033 section 4).

## Decisions

## Outcome

## Follow-ups
