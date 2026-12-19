# 0024. CI modes: the session's full verify is the gate while the repository is private

- Status: accepted
- Approved: maintainer, 2026-11-13 (decided in the maintainer's session, every item as written)
- Date: 2026-11-13
- Amends: [0010](0010-ci-system-tools-restored.md) decision 3 (cloud sessions require the tools);
  [0006](0006-windows-runtime-support.md) (who runs the Windows tests, and when)
- Amended: maintainer, 2026-12-18 and 2026-12-19 ([0037](0037-one-python-version.md): decision 8's release
  checks run Linux and native Windows on Python 3.14 alone, Windows with `pytest -n auto`)

## Context

The repository is private while it is developed, so GitHub Actions minutes come from the
owner's plan: 2,000 included minutes a month on GitHub Free, Linux-equivalent, each job rounded
up to the minute, Windows minutes counted double. In the first 13 days of 2026-11 the workflows
used about 1,800 of them (measured from the job timings of the repository's runs):

| Source | Included minutes | Share |
|---|---|---|
| `windows` workflow (2 jobs × about 25 min × 2) | about 926 | 51 % |
| `ci` on pull requests | about 486 | 27 % |
| `ci` on pushes to `main` (after each squash merge) | about 386 | 21 % |

The offline suite grew to about 4,500 tests, and a `ci` run took 10-13 minutes, almost all of
it `pytest` (606 s of an 11-minute run). 166 tests take 1 s or more each and together half of
the suite's time; the slowest are adversarial `match.py` attacks, forensics and the board
invariants. Every session already runs the same suite in `verify.sh` before a PR, in an
`irr-dev` cloud environment that installs exiftool and ffmpeg. Public repositories use standard
GitHub-hosted runners free of charge, and the project is meant to become public.

## Decision

1. **One switch, two modes.** The repository variable `CI_MODE` (Actions variables, set by the
   maintainer only) selects what runs automatically. A job skipped by its `if:` starts no
   runner and uses no minutes.

   | Check | `private` (or unset) | `public` |
   |---|---|---|
   | pull request | nothing | `verify.sh --fast` |
   | push to `main` (each merge) | `verify.sh --static` | `verify.sh --fast` |
   | Run workflow (`ci`, input `tier`) | any tier, by the maintainer | any tier, by the maintainer |
   | `windows` | Run workflow only, by the maintainer | same |

   Going public is one change: `CI_MODE=public`. Newer pushes to a pull request cancel its
   older run (`concurrency`); runs on `main` are never cancelled.
2. **Three tiers in `verify.sh`.** `--full` (default): format, lint, mypy for Linux and win32,
   the whole offline suite (`pytest -n auto`, pytest-xdist), inline dependencies. `--fast`: the
   same without tests marked `slow`. `--static`: format, lint, mypy and the repository contract
   tests (files read, no skill code run, no system tool needed), about 2 minutes in CI. CI and
   sessions run the same commands.
3. **`slow` marks tests of 1 s or more** on a 2-core machine (`--durations`, 2026-11-13), except
   `tests/test_board_invariants.py`: the board's invariants stay in the fast tier on purpose, as
   the core guarantee. `slow` does not mean less important: every full verify runs these tests.
4. **The gate before a merge is the session's full verify**, with tools required. Before
   merging, the session fetches `main`; `scripts/dev/reverify_tier.sh` names what to run again
   after merging it into the branch: `none` (main has not moved), `static` (one side changed
   only `docs/`), `full` (both the branch and the new commits on main change files outside
   `docs/`: two code changes meet for the first time). Right before the merge call the session
   checks that `origin/main` has not moved again. In public mode the PR's checks must also be
   green; in private mode a PR has none.
5. **After every merge** the static tier runs on `main` (decision 1): mypy catches most breakage
   between two PRs merged close together (renamed functions, changed signatures, broken
   imports). The session-start hook reports a failed check on `main`
   (`scripts/dev/main_check.sh`); the next session fixes it first, in a `fix/` PR.
6. **Tools are required in cloud sessions** (amends ADR-0010 decision 3). `IRR_REQUIRE_TOOLS=1`
   is an `irr-dev` environment variable (`docs/dev/DEV-SETUP.md`, section 1). If a person's
   environment lacks it, `verify.sh` sets it for its own run and says so, and the session-start
   hook prints a `NOTE` naming the fix (`scripts/dev/check_env.sh`). Local machines still skip
   tests whose tool is missing.
7. **Only the maintainer starts workflows.** Agents never start, re-run, enable or disable a
   workflow and never change Actions variables. A `PreToolUse` hook
   (`.claude/hooks/guard-workflow-runs.sh`) blocks the `gh` commands, REST calls and GitHub MCP
   tools that would, and `.claude/settings.json` denies the `gh` subcommands.
8. **Release checks once per milestone, in the `[MAINTAINER]` task.** Its runbook asks the
   maintainer to run, on one recorded commit of `main`, the full suite on Linux (local WSL2 or
   container, or Run workflow `ci` with `tier=full`) and on native Windows with Python 3.11 and
   3.14 (locally, or Run workflow `windows`). The milestone close (`Mx-99`) re-runs neither: it
   reads the recorded results and closes when they are green and no file outside `docs/`
   changed on `main` since that commit; otherwise it lists the commits and asks the maintainer.
   A milestone without a `[MAINTAINER]` task gets the release checks from the maintainer before
   its close.

## Consequences

- Private mode spends about 2 minutes per merge plus what the maintainer starts by hand:
  roughly 200-300 minutes a month at the 2026-11 pace instead of about 4,000.
- The per-PR check runs in the session, not on a runner the reviewer can see; the PR body
  carries the final `verify.sh` lines. A session that skipped verify is not caught until the
  static check on `main`, a later session's verify, or the release checks.
- A behaviour clash between two PRs merged within the same minute, or one that mypy does not
  see when one side changed only docs, surfaces at the next full verify or at the release
  checks; `reverify_tier.sh` closes the common case (code meets code) before the merge.
- Windows-only defects surface once per milestone, as before.
- A full verify takes 10-12 minutes, longer than one foreground command may run in a Claude
  Code session; `/verify` runs it in the background and waits.
- A contributor's environment without the variable is announced at every session start and
  still runs verify with tools required.

## Alternatives considered

- **Make the repository public now.** Removes the limit, but publishes the project before it is
  ready; it is the planned end state (`CI_MODE=public`).
- **Pay for minutes (a budget above $0 or GitHub Pro).** Linux overage costs about $0.006 a
  minute; kept as the fallback if private mode is not enough.
- **A self-hosted runner on the maintainer's machine.** Free minutes, but anyone who can push
  can run code on that machine, and CI stops when it is off.
- **Run only the tests affected by a change** (pytest-testmon or an import graph). More
  machinery than a project of this size needs.
- **A nightly full run on `main`.** About 10 minutes a day; not needed while the re-verify rule
  and the static check cover cross-PR breakage.
