# M5-11: [MAINTAINER] Re-run the release checks after M5-08 to M5-10

- Status: ready
- Tags: [MAINTAINER] (the Windows suite runs on the maintainer's machine)
- Depends on: M5-08, M5-09, M5-10
- Read first: `docs/dev/validation/M5-07-validate-context-and-factchecks.md` ("Release checks");
  `docs/dev/WORKFLOW.md` ("Checks", "Milestone close")

## Goal

M5-08 to M5-10 change code and tests after the release checks of M5-07 (6397ec3). The
milestone close accepts release checks only on a commit after which nothing outside `docs/`
changed. This task runs the three checks again on the `main` commit that holds them.

## Deliverables

- The three checks of the M5-07 runbook's "Release checks", on one commit of `main` after
  M5-10:
  - the Linux full suite (`IRR_REQUIRE_TOOLS=1 bash scripts/dev/verify.sh`, in WSL2 or the local
    container);
  - the Windows offline suite on Python 3.11 and on 3.14 (`IRR_REQUIRE_TOOLS=1 uv run --frozen
    --python <v> pytest -q`, in Git Bash; the two may run in parallel, each with its own
    `UV_PROJECT_ENVIRONMENT`).
- The M5-07 runbook's release-checks table updated with the new commit, results and notes. The
  6397ec3 rows are kept as the earlier run.
- A failure is fixed in a `fix/` PR naming the task that caused it, then every check runs again
  on the fixed commit (as M5-07 did with #123).

## Acceptance criteria

1. All three checks pass on one commit of `main` and are recorded in the runbook. M5-99 reads
   these rows; its step 1 stops if anything outside `docs/` changed on `main` after that commit.

## Out of scope

Any other validation step.

## Decisions

## Outcome

## Follow-ups
