# 0033. Benchmark, installation and the first release

- Status: accepted
- Approved: maintainer, 2026-11-30 (after PR #175, the whole record)
- Date: 2026-11-30
- Amended by: [ADR-0034](0034-releases-and-update-channels.md), 2026-12-11 (section 5, "Pinned installs": the update
  channel is a `stable` branch; section 6: the release steps and a version-only release PR before the tag)
- Task: M7-00; implemented by M7-01 (benchmark), M7-03 (installation), M7-02 (README), M7-06 and M7-04 (the
  maintainer's runs and the release)
- Decided by the maintainer on 2026-11-30 (in the M7-00 session): the scoring of a video whose reviews show no
  clean frame (section 2, B-258), the set size and the keyless attended runs (sections 1 and 4), the headline number (section 3), and how the
  repository's development skills are kept out of an install (section 5). The rest is proposed for review with
  this ADR.

## Context

M7 makes the skill public. Three things are missing:

- **A measure a reader can check.** `docs/VALIDATION.md` records 16 M6-05 runs on eight items. Those items shaped
  the M6 fixes (M6-13 to M6-27), so they no longer measure the skill fairly. `cases/README.md` promises a public
  benchmark, but no format, scorer or protocol exists.
- **An install path.** `README.md` says installation "will be published with the first release". The common
  route for Agent Skills is the `skills` CLI (`npx skills add <owner>/<repo>`, vercel-labs/skills; read on
  2026-11-30, `docs/DATA-SOURCES.md`). It discovers skills under `skills/` and also under `.claude/skills/`, where
  this repository keeps five development skills.
- **A release procedure.** The repository is private. Making it public needs a history audit (personal data,
  secrets, media without a licence), CI switched to public mode, and a tagged version. Cloud sessions cannot push
  tags.

Constraints: fact-check media and review pages belong to third parties, so they cannot be committed. The skill
needs a person's consent before an upload, so a run cannot be fully scripted. Project code makes no model calls
(ADR-0001).

## Decision

### 1. The benchmark set

- **Items by reference.** Each item is `cases/bench-<split>-<NNNN>/case.json`, with split `held` or `dev` (format
  in M7-01): the circulating media's URL and SHA-256, the post's text, language, region and date, the fact-check
  URLs, the rating as shown, and the expected verdict. No media, page or recording is committed.
  `cases/README.md`'s rules apply: published fact-checks only; no private individuals, minors or graphic content as
  subjects.
- **Two parts.** The **held-out set** is 12 new items: 4 out of context, 3 AI-generated, 2 edited, 2 videos and
  1 genuine. They come from fact-checks published in the 12 months before selection and none from M3-08, M5-07,
  M6-05 or the bunnies case of B-257. The **development set** is the eight M6-05 items. They shaped the M6 fixes,
  so they are reported separately and never mixed into the headline. B-257 (the bunnies video, studied in M6-12)
  is committed by reference as a ninth development item, run only if the maintainer has time. Decided by the
  maintainer on 2026-11-30: 12 new and 8 earlier items, all as keyless runs with the maintainer at the screen
  (option B for the size, over 24 or 40 new items; keyless and attended over unattended keyed runs).
- **Frozen before any run.** The held-out items are chosen by topic before anyone looks at how hard they are, and
  committed in one PR. A `cases/bench-set.json` lists the IDs with the SHA-256 of each `case.json`. The run
  records the commit of the skill and the hash of the set. An item is never edited after its run; a correction
  becomes a new item.
- **Item selection is mostly an agent's work.** A local Claude session with a browser tool proposes candidates
  from recent fact-checks. It checks the exclusions, drafts `case.json` and the prompt from the post, and fetches
  the circulating file into the git-ignored `validation-media/`. The maintainer approves each item and does
  anything that needs their accounts or judgement (M7-06 runbook).

### 2. Expected verdicts and outcomes

- **The expected verdict comes from the fact-check's rating**, never from the skill's own result:
  - out of context, miscaptioned, false context or old footage: `OUT_OF_CONTEXT`;
  - AI-generated: `AI_GENERATED`;
  - altered, edited or doctored: `MANIPULATED`;
  - genuine, with a known time and place: `AUTHENTIC`.

  An item whose review supports two verdicts (an AI picture shared as a new event) names one `expected` verdict
  and lists the other under `also_correct`.
- **Outcome per run** (`score_benchmark.py`; two more, `invalid` for a run whose verdict cannot be read and
  `not_run`, are never scored):
  - `pass`: the verdict is the expected one;
  - `pass_also`: it is listed in `also_correct`;
  - `miss`: `UNVERIFIED`;
  - `wrong`: any other decided verdict.

  `wrong` is the number that matters most. The target is none, and every `wrong` result is a finding for a fix task.
- **Known limits are declared before the run, never after.** `case.json` may name limits from a closed list in
  the scorer (`video-no-clean-frame`, `review-refuses-fetch`, `rendition-mismatch`, `colour-shifted-original`,
  ...). Misses are reported in total and grouped by declared limit. A video whose reviews show only annotated
  screenshots or collages expects the fact-check's verdict like any other item. Its `UNVERIFIED` is a miss
  under `video-no-clean-frame`, so the gap is measured, not hidden (B-258; decided by the maintainer on
  2026-11-30 over "expected `UNVERIFIED`" and "exclude such videos").

### 3. What is published

- **The headline is the first run on the frozen build** (decided by the maintainer on 2026-11-30). Fixes the run
  leads to are re-measured offline from the recorded runs, as M6-12 tier A did. They are published beside the
  headline as "after fixes on this set", marked as tuned on it.
- The benchmark page, `BENCHMARK.md` in `docs/` (added by M7-01), holds the method, the set (links to the
  fact-checks, no media), the per-item outcomes, the totals with 95 % Wilson intervals (12 items give wide
  intervals; the page says so), the misses by limit and the development set apart. It also states that cost and time are indicative only.
- **A baseline without the skill** (the same file and prompt to a fresh assistant without the skill) is
  recorded where the maintainer runs it, as in M6-05. It is reported as agreement with the fact-check, not
  scored with the same outcomes, since a plain answer carries no file-backed evidence.

### 4. How a run is made

- **One fresh agent session per item**, in a work folder outside the repository holding only the installed skill
  (`docs/VALIDATION.md`, "End-to-end runs with a live agent"), with `IRR_COMMAND_LOG`.
- **Keyless runs with the maintainer at the screen** (decided by the maintainer on 2026-11-30). No API key is set,
  so the run measures the path most users have: Bing and Google Lens in a browser window, `factcheck.py links`.
  The maintainer answers the one question with yes to all three parts: the upload, being at the screen for a
  Google check, and the agent's own browser tool when the session has one. The maintainer also solves any
  puzzle. Nothing in `SKILL.md` changes for the benchmark; the agent asks the question as it would for any
  person.
- **The scorer reads runs, not sessions.** `scripts/dev/score_benchmark.py` (development tooling, outside the
  skill folder) takes the set and a directory of runs. It checks that each run's `report/verdict.json` is
  current (`irr_common/report_inputs.py`, as `report.py` does). It writes `irr.benchmark/1` JSON and a Markdown
  table, deterministically, and never calls the network.

### 5. Installation

- **`npx skills add mldll/is-it-really-real --skill is-it-really-real`** is the documented command, with `-g` for
  a user-wide install and `-a <agent>` to pick agents. Manual copying of the folder stays documented for agents
  the CLI does not list.
- **The development skills are marked internal.** `.claude/skills/*/SKILL.md` carry `metadata: {internal: true}`,
  the flag the CLI documents. The README command always names the skill (decided by the maintainer on 2026-11-30).
  M7-03 checks the flag's effect against the CLI's source or documentation at a pinned version. If the flag
  does not hide them, the README command still installs only the product.
- **Pinned installs.** The README shows `mldll/is-it-really-real@v0.1.0` for a reproducible install and
  `npx skills update` for updates. It also says the CLI sends anonymous install telemetry for public repositories,
  disabled with `DISABLE_TELEMETRY=1` (CLI troubleshooting page, read 2026-11-30).
- **The folder works wherever it is installed.** Agents put skills in different folders (`.claude/skills/`,
  `.agents/skills/`, global folders), by symlink or copy. M7-03 adds a contract test: a copy of the folder outside
  the repository, at another path, runs `doctor.py` and every script's `--help` and imports nothing from outside it.

### 6. The release (M7-04, after M7-99)

On a clean tree after the milestone close, the maintainer:

1. audits the full history (secrets, personal data, media without a recorded licence; tools and patterns in the
   runbook) and rewrites it only if the audit finds something;
2. sets `CI_MODE` to `public` and makes the repository public;
3. tags `v0.1.0` and publishes GitHub release notes drafted by the runbook.

The release checks run in M7-06 on the frozen build. M7-02's README change lands before M7-06, so the close
reads checks that still hold. After M7-06 only `docs/` changes (the benchmark page with the results), with two
exceptions:
- an audit finding of M7-04 that must be fixed outside `docs/` before the tag; its PR re-runs the release checks;
- after the tag, M7-04 changes `README.md`'s status line and adds badges. That is the last change of M7, after
  the close, and touches no code.

## Consequences

- The public number is small and honest: 12 held-out items with wide intervals, plus a development set and a
  baseline. A later milestone can grow the set without changing the format.
- The maintainer's time goes to approving items and to the 20 attended runs (about 7-21 minutes each in M6-05).
  Finding and drafting items and every check of the outputs is an agent's work.
- Keyless runs measure the path most users have. The keyed path (Cloud Vision, TinEye, the Fact Check API) is
  covered only by the M6-05 and M6-12 keyed runs; the benchmark page says so.
- A fix after the frozen run changes code, so the release checks are re-run as in M6-28 before the close.

## Alternatives considered

- **24 or 40 held-out items** (options A and C): more credible numbers, 6 to 14 hours of the maintainer's time.
  Not chosen for v0.1.0.
- **Unattended keyed runs** (one non-interactive agent session per item, the answers to the one question in the
  first message): less of the maintainer's time, but they measure the keyed path, which few users have, and need a
  `SKILL.md` change for answers given up front. Not chosen.
- **Scoring a video without a clean review frame as expected `UNVERIFIED`**, or leaving such videos out: either
  hides a real limit. Not chosen.
- **The post-fix number as the headline**: measured on the items the fixes were made for. Not chosen.
- **Committing recordings of the benchmark runs** for offline replay in CI: the pages and media are third-party
  content. Runs stay on the maintainer's machine; synthetic cases (`cases/ooc-*`, `e2e-*`) keep the offline
  regression role.
- **Moving the development skills out of `.claude/skills/`**: Claude Code loads project skills only from there.
  Not workable.

### Amendment (2026-12-14, ADR-0035): the open judgement mode

Decided by the maintainer on 2026-12-14 ([ADR-0035](0035-open-judgement-mode.md), "Amendments to
earlier decisions"; implemented by M8-02 to M8-04).

- **Sections 2 and 3:** the outcomes per mode and the spread between agents (ADR-0035
  section 6).
- **Section 4:** unattended runs beside the keyless runs with the maintainer at the screen
  (ADR-0035 section 6).
