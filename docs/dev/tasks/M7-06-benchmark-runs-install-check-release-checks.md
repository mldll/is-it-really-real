# M7-06: [MAINTAINER] Benchmark runs, multi-agent install check and release checks

- Status: awaiting-maintainer (the set is frozen by the freeze PR; next: runbook step 2, the release checks on the frozen commit)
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

Made while writing the runbook (`docs/dev/validation/M7-06-benchmark-runs-install-check-release-checks.md`):

- **Install source: a git worktree of the frozen commit** (`~/irr-m7-06/src`), not `mldll/is-it-really-real`.
  The repository stays private until M7-04, and a worktree pins the exact commit. The listing from GitHub
  (`--list`) is tried in step 10.1. If the CLI cannot read the private repository, that listing moves to M7-04.
- **CLI pinned to `skills@1.9.1`**, the version M7-03 read, with `DISABLE_TELEMETRY=1`.
- **Neutral file names fixed in the prompts:** `items/HNN.<ext>` for held-out item `bench-held-00NN` and
  `items/DNN.<ext>` for development items. The prompt template holds no address and no `@` (M7-01 follow-up).
- **Held-out IDs numbered by kind** (0001-0004 out of context, ..., 0012 genuine). The agent sees only `HNN`.
- **A candidate is replaced only when its file cannot be obtained**: only stamped copies exist, or a video falls
  outside 30 s to 3 min. One spare per kind. This keeps the "by topic before difficulty" rule.
- **Declared limits come only from what the drafting session saw** (the review's pictures, its own fetch of the
  review, the review's words). No reverse search is made to find them.
- **One run per item.** A run that broke off before a verdict may be started again once, and its directory is moved
  aside, because the scorer treats two runs of one item as `invalid`.
- **The `windows` workflow is run once on the frozen commit**, besides the local Windows suites. It is the only
  check of M7-03's workflow change (M7-03 Outcome).
- **Open questions for the maintainer at step 1.2:**
  - Q1: R8 has no fact-check. Decided by the maintainer on 2026-12-02: option (a), its Commons file page is entered
    as the source of `bench-dev-0008`, with `notes` saying that no fact-check exists.
  - Q2: whether to run B-257. It is always drafted as `bench-dev-0009`, because ADR-0033 section 1 commits it by
    reference; the spec's "optional" applies to its run.
- **The install is compared with a `git archive` extract of the frozen commit**, not with the worktree: the
  release-check suites leave `__pycache__` folders in the worktree. That diff is the proof that the runs use the
  frozen build. `skill-commit.txt` only records it.
- **Session memory is checked empty before each run.** All runs share one work folder, and Claude Code keeps one
  memory folder per work folder (reviewer finding).
- **Q2 decided by the maintainer on 2026-12-02:** B-257 runs, as `bench-dev-0009` (`D09`).
- **Q3 decided by the maintainer on 2026-12-02 (option a):** an item cited only through a private person's post
  is eligible when the stored address names no private person: a media-file address without a handle, or the
  review's unannotated copy. The post's address is not stored.
- **Q4 (reviews that refuse automated fetching):** these items are kept, with `review-refuses-fetch` declared.
  Mimikama refused the skill's downloads in M6-05 (R1). Africa Check passes its bot check only in a browser.
- **Replacements by the selection rule (a file that cannot be obtained, or a video outside 30 s to 3 min):**
  - The maintainer has no Facebook or X account, so posts found only by searching those platforms were replaced
    by the next candidates whose review links the post: O2, O3, the out-of-context spare, and V2.
  - V1 (5.5 s) was replaced by the video spare.
  - Each candidate passed over is listed in `validation-media/M7-06/candidates.md` and the items' `source.md`.
- **Item files:** each is the platform's or outlet's own file at its largest size. Examples: X's `name=orig`; the
  outlet's full-size JPEG rather than its 690 px AVIF; X's direct MP4 rather than a yt-dlp remux, where one
  exists. Facebook, Instagram and TikTok files are what the platform served to the maintainer.
  - Their file addresses expire, so `media.url` is the post's address when a page posted it (`bench-held-0004`).
  - When the poster is or may be a private person, `media.url` is the review's address, which links the post
    (Q3; `bench-held-0005`, `bench-held-0010`, `bench-dev-0009`).
  - Such an item's notes say that a fresh fetch may give other bytes.
- **Q5, O3's circulating post, answered by the maintainer on 2026-12-02:** the post was not found on the open web,
  and searching X and Facebook needs an account, so O3 was replaced by the out-of-context spare. The spare, in turn,
  was replaced as Q3/Q4 above describe.
- **An `@` inside a word of a post is written `[@]`** (`bench-held-0004`: «satr[@]pe»). The item check refuses an
  `@` followed by a letter, to keep account handles out. The change is stated in the item's notes; the rest of the
  text stays verbatim.
- **A caption label added after the rating is left out of the prompt** (`bench-held-0010`: «❌FAKE NEW❌»), since
  it would give the answer away; stated in the item's notes.
- **Q6, the genuine item's claimed time and place, decided by the maintainer on 2026-12-03 (option a).** The post of
  `bench-held-0012` claims the photo is manipulated but states no time or place. The prompt adds the time and place
  of the dpa press photo, which the post names as its source, as `bench-dev-0008` does with its Commons caption.
  The other option, the post text only, would leave `AUTHENTIC` almost out of reach.
- **The drafted items were reviewed by the maintainer on 2026-12-03:** the expected verdicts, `also_correct`, the
  declared limits and the prompts.
- **Long posts:** `post.text` and the prompt quote the opening, where the claim is, with the cut marked `[…]`
  (`bench-held-0012`).
- **Windows-only test failures fixed first** (`fix/windows-m7-tests`, PR #183): the full verify of this task on
  Windows found five failures from M7-01 to M7-03 code that would have failed step 2's Windows release check. Fixed
  before the freeze at the maintainer's request on 2026-12-02.
- **The scorer runs from the worktree of the frozen commit**, so a later `irr_common` change cannot alter the
  check of whether a verdict is current.

## Outcome

## Follow-ups
