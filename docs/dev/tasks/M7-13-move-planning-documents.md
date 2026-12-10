# M7-13: Move the planning documents as decided in M7-12

- Status: done
- Depends on: M7-12 (approved: its spec `done`)
- Read first: `docs/dev/tasks/M7-12-split-planning-documents.md`, `docs/decisions/0033-benchmark-and-release.md`
  (section 6), `docs/dev/WORKFLOW.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `scripts/dev/claim.sh`, `.claude/` (skills,
  hooks), `tests/test_repo_contracts.py`, `tests/test_claim.py`, `tests/test_readme.py`, `tests/test_skill_package.py`
- Runs in: a local session of the maintainer with both repositories. The private side (copies into the private
  planning repository, its own dry run) is specified there, as its task M7-13, and is done **before** this PR, so
  nothing is lost.

## Goal

The public repository holds the skill, its user and design documents, ADRs, and published task specs. The plan,
backlog, parked ideas, validation runbooks and planning skills are gone from the tree (kept in history). The
implementation workflow (claim, implement, finish) works from published specs alone.

Decided in M7-12 (recorded in the private planning repository; no public ADR, since the decision concerns
planning):

- **Where documents live.** Public: the skill, user and design documents, ADRs, research, cases, tests, dev
  scripts, `CLAUDE.md` and `.claude/` for implementation, and task specs from `Status: ready` until the milestone
  close deletes them. Private: the plan (milestones, task order, backlog), parked ideas, drafted specs,
  `[MAINTAINER]` tasks and runbooks, planning skills. Backlog and task IDs already in public text stay as
  historical labels.
- **Two kinds of session.** Implementation happens in sessions on this repository and needs nothing else.
  Planning (kickoffs, architecture options, triage, runbooks, closes) happens in sessions on the private
  repository; its public results arrive as pull requests here: a published spec, an ADR, the close's PR.
- **ADRs.** An ADR is public when it decides how the skill works or how this repository works for contributors
  (evidence rules, architecture, the checks a PR must pass). It is published once the maintainer has decided,
  with `Status: accepted`. Decisions about planning and internal process are recorded privately.
- **Roles after the release.**

  | Who | Access | What they do |
  |---|---|---|
  | Outside contributors | Read | Issues (bug, wrong verdict with public links only, proposal) and pull requests from forks for their own fixes; CI's fast tier runs on them; a contributor or the maintainer reviews and merges. Published tasks are not offered to them for now (a claim needs a push). |
  | Helpers | Triage | Label and close issues. |
  | Contributors (collaborators) | Write | Published tasks with their own sessions (`claim.sh role` prints `contributor`). Their PRs that touch a sensitive path or add a task spec stay open for the maintainer: a spec is added only by a publishing PR. |
  | The maintainer | Admin | Approves decisions, runs the validations, publishes tasks. |

- **The ruleset on `main`**, created by the maintainer in M7-04 once the repository is public: squash merges
  only; no force-push or deletion; the CI check required; Code Owners review required and no other approval;
  repository admins may bypass.
- **Release checks.** ADR 0033 section 6 allows only `docs/` changes after M7-06, with two exceptions. This move
  is a third: it changes tests and tooling, and in the skill only four comments and docstrings (no code, no skill
  document). M7-99 names the skill's comment-only diff, and the maintainer confirms that the M7-11 release checks
  still hold, instead of re-running them.

## Deliverables (one PR)

### 1. Removed from the tree

| Path | Note |
|---|---|
| `docs/dev/PLAN.md` | the plan and backlog |
| `docs/dev/IDEAS.md` | parked ideas |
| `docs/dev/validation/README.md` | method summary moves to `docs/VALIDATION.md` (5) |
| `docs/dev/tasks/M7-04-history-audit-public-release.md` | a `[MAINTAINER]` task, private from now on |
| `docs/dev/tasks/README.md`, sections "Milestone kickoff tasks" and "Milestone close tasks" | the template stays; its status list drops `outline` (an outline is never published) |
| `.claude/skills/close-milestone/` | the close is a planning task |

M7's other specs (M7-00 to M7-13) and runbooks (`docs/dev/validation/M7-*.md`) stay until M7-99 deletes them, as
at every close. `docs/dev/validation/` then holds only them.

### 2. Tooling

- `scripts/dev/claim.sh`:
  - `take <ID>` accepts an ID when `docs/dev/tasks/<ID>-*.md` on `origin/main` has `Status: ready`; exit 2
    otherwise ("not a published, ready task");
  - new `next`: prints the first ready, unclaimed spec (by ID order) whose "Depends on" tasks are done, or
    nothing. Done means a spec with `Status: done`, or a task of a milestone that `docs/VALIDATION.md` lists as
    closed (a `### Mx ... (closed <date>)` heading); a task with neither (never published) is not done;
  - `list`, `role` (still prints `maintainer` or `contributor`), `release` unchanged.
- `.claude/hooks/session-start.sh`: prints `claim.sh next` instead of the first `PLAN.md` line.
- `.claude/skills/next-task/SKILL.md`: selects with `claim.sh next` (or the given ID); no `[ARCH]`,
  `[MAINTAINER]` or `Mx-99` branches (none is published); both roles take published tasks.
- `.claude/skills/finish-task/SKILL.md`: no `PLAN.md` tick; the spec becomes `Status: done` with Outcome,
  Decisions and Follow-ups; lasting knowledge goes to durable docs in the same PR; a source issue is closed with
  "Fixes #n" in the PR body.
- `.claude/agents/reviewer.md`, `.claude/skills/verify/SKILL.md`: references updated.

### 3. Process documents

- `CLAUDE.md`: repository map without the moved files; "How work is organised" for published specs; one sentence
  that planning (the plan, kickoffs, closes, runbooks) happens in the maintainer's private planning repository,
  without naming it; `[ARCH]` and `[MAINTAINER]` described as planning work that is not done in this repository.
- `docs/dev/WORKFLOW.md`:
  - roles (maintainer, contributor with Write, helper with Triage, outside contributor; the table of "Goal");
  - the task lifecycle from published specs;
  - the document lifecycle table (durable, process, working = published specs);
  - "Milestone close" and "Real-data validation" reduced to what this repository sees (the close's PR, the
    VALIDATION summary);
  - the merge policy: an ADR is published with `Status: accepted` once the maintainer has decided (the ADR
    rule of "Goal"; `[ARCH]` work itself is planning); a contributor PR that changes a
    sensitive path or adds a task spec stays open for the maintainer;
  - "Working in parallel" without `PLAN.md`.
- `docs/decisions/README.md`: the template's status and the rule that an ADR is published once accepted.
- `docs/dev/DEV-SETUP.md`: section 2 (session start) as the hook now behaves; line 169 (the validation README).
- `docs/dev/tasks/README.md`: lines 4 and 44 (the plan and the kickoff), besides the removed sections.
- `CONTRIBUTING.md`: the roles table of "Goal" (who, access, what); issues and fork PRs; published specs in
  `docs/dev/tasks/`; no link to a moved file.
- `README.md`: the "process documents" line. `docs/ARCHITECTURE.md:334`: "see PLAN M9" becomes a plain
  statement without the plan.

### 4. References to moved files

- **Ideas:** every public mention of the ideas file becomes the general "parked as ideas" (no file name, no
  I-number): `docs/DATA-SOURCES.md` (3 lines), `docs/TESTING.md` (2), ADRs 0013, 0014, 0015 (written
  `Docs/dev/IDEAS.md`), 0021, 0023, 0026, the comments in `skills/is-it-really-real/scripts/irr_common/forensics.py`,
  `forensics_model.py`, `origin.py`, `scripts/dev/ghost_variants.py`, `scripts/dev/match_variants.py`,
  `tests/test_ghost_variants.py`, `tests/adversarial/test_board_evidence_attacks.py`.
- **Limitations:** `docs/LIMITATIONS.md` keeps all ten bullets; the three links into the ideas file move to
  public documents outside the skill:
  - review sites that refuse fetches: `docs/BENCHMARK.md` (failure kind `review-refuses-fetch`);
  - English-only rating denials: a new sentence in `docs/DATA-SOURCES.md`, fact-check section (no public
    document states it today);
  - no geolocation step: the existing sun-record section of `docs/EVIDENCE-RULES.md`, link only, no edit.

  `tests/test_readme.py`'s `LIMITATIONS` follows, and its keys (the pytest IDs) drop the I-numbers.
- **Validation README:** `docs/TESTING.md`, `docs/VALIDATION.md`, ADRs 0003, 0023, 0032, 0033,
  `tests/test_m7_10_answer.py` and `.gitignore:30` point to the new method section of `docs/VALIDATION.md`.
- **Plan and workflow:** `docs/VALIDATION.md` ("Entries are added when a milestone closes"), the docstring of
  `skills/is-it-really-real/scripts/irr_common/__init__.py` ("tasks in docs/dev/PLAN.md"), `CONTRIBUTING.md`,
  `README.md`.
- **An older dangling path:** `scripts/dev/factcheck_tables.py:2` names a deleted runbook without `git show`;
  it gets the archive form.
- **In the skill**, only the four comments and docstrings above change: no code and no skill document (the release-checks
  exception of "Goal").
- **Unchanged:** archive references of the form `git show <commit>:docs/dev/...` (they resolve from history), and
  backlog or task IDs in text.

### 5. `docs/VALIDATION.md`, a "Method" section

A short public summary of how real-data validation is run, from the moved README: platforms (Windows and Linux,
ADR 0006), private inputs never leave the maintainer's machine, the Linux replay, end-to-end runs with a live
agent, re-checks of fixes on recorded runs, release checks once per milestone. No commands, no runbook template.

### 6. Contributing files

- `.github/CODEOWNERS`: the maintainer for `CLAUDE.md`, `.claude/`, `.github/`, `docs/dev/WORKFLOW.md`,
  `docs/EVIDENCE-RULES.md`, `docs/decisions/`, `skills/is-it-really-real/data/`.
- `.github/ISSUE_TEMPLATE/`: bug, wrong verdict (public links only: no private media, no private individuals),
  proposal; `config.yml` without blank issues.
- `.github/pull_request_template.md`: what changed, tests, the spec or issue, Follow-ups.

### 7. Tests

- `tests/test_repo_contracts.py`:
  - the plan and backlog tests are replaced by spec tests: each `docs/dev/tasks/M*-*.md` has a known status
    (`ready`, `in-progress`, `blocked`, `awaiting-maintainer`, `done`) and a unique ID;
  - the closed-milestone test reads closed milestones from `docs/VALIDATION.md`'s "closed" headings;
  - new: no tracked file names a moved file (`docs/dev/PLAN.md`, `docs/dev/IDEAS.md`,
    `docs/dev/validation/README.md`, `.claude/skills/close-milestone`), matched case-insensitively, except in a
    `git show <commit>:` reference, in the working directories (`docs/dev/tasks/`, `docs/dev/validation/`, as
    `WORKING_DIRS` already does) and in the test file itself.
- `tests/test_claim.py`: the seed repository holds specs instead of a plan; `take` accepts a ready spec and refuses
  a missing, outline or done one (exit 2); `next` skips claimed specs, specs with an unfinished dependency, and
  dependencies that were never published, and accepts a dependency of a closed milestone; the race and claimed
  cases unchanged.
- `tests/test_readme.py`: `CONTRIBUTING.md` names the three roles of "Goal" besides the maintainer, with their permission
  (Read, Write, Triage).
- `tests/test_skill_package.py`: `DEV_SKILLS` without `close-milestone` (four development skills).
- `tests/test_ci_modes.py`: the sample path `docs/dev/PLAN.md` becomes another `docs/` file.
- `tests/test_check_network.py`: references updated.

## Acceptance criteria

1. The files of 1 are gone from the tree, and no tracked file names a moved path outside the exceptions of 7 (the
   contract test).
2. `claim.sh take` claims a ready published spec and refuses a missing, outline or done one; `claim.sh next`
   selects as 2 says (tests of 7).
3. The session-start hook and `/next-task` select through `claim.sh next`, and `/finish-task` names no
   `PLAN.md` (contract test: no tracked file names it).
4. `CONTRIBUTING.md` states what outside contributors, helpers and contributors can do, with which permission
   (test of 7).
5. The skill's diff is limited to the four comments and docstrings (`git diff --stat` in the PR body).
6. Full `verify.sh` passes.

The end-to-end dry run (a backlog item published, implemented in a cloud session, harvested by M7-99) and the
check that no public file names the private repository run on the private side, after this PR.

## Out of scope

- The private side's files (specified in the private planning repository).
- Repository settings: the ruleset, permissions and `CI_MODE` are the maintainer's, in M7-04.
- Rewording backlog or task IDs in public text.

## Decisions

- **M7-12 approved** by the maintainer on 2026-12-10; its spec is set to `done` in this PR.
- **The private side was done first.** The files were copied into the private planning repository at public
  `84cf00a`, each headed with that commit. The private side also holds the planning workflow, the planning skills,
  the private limitations, and a claim script for planning tasks.
- **Claims for planning tasks are not branches.** A planning claim is the plan line marked `- [~]` and pushed to
  the private `main`: work there is committed straight to `main`, and cloud sessions cannot delete branches.
  This deviates from M7-12's "the same mechanism with branches" and is recorded on the private side.
- **Bare idea numbers stay.** About 30 bare I-numbers (`I-016`, ...) remain as labels in ADRs,
  `docs/VALIDATION.md` and code comments, like backlog IDs. Only mentions of the ideas file became "parked as
  ideas".
- **The English-only denials sentence** went to `docs/DATA-SOURCES.md`, "Fact-check ratings". The skill's rating
  table states it too, but only inside its JSON.
- **The no-geolocation bullet** links to `docs/EVIDENCE-RULES.md` section 4 (the sun record: a shadow's azimuth has
  no rule), without editing that document.
- **`claim.sh next`** selects by milestone, then number. Every task ID named in "Depends on" (its wrapped lines
  included) must be done.
- **`test_claim.py`** is skipped on Windows like the rest of the development tooling. It was run once on Windows
  with the skip lifted: the nine tests other than `role` pass. `role` fails there only because the fake `gh`
  script does not run under Windows (that code is unchanged).
- **The ADR template** now starts at `Status: accepted` with a "Decided by the maintainer" line
  (`docs/decisions/README.md`).

## Outcome

- **Removed:** the plan, the ideas file, the validation README, the M7-04 spec and the `close-milestone` skill.
  They are in the private planning repository now, and this repository's history keeps them.
- **`scripts/dev/claim.sh`:** `take` accepts a published `ready` spec, and the new `next` selects one. The
  session-start hook, `/next-task` and `/finish-task` work from published specs.
- **Process documents** describe published tasks and private planning: `CLAUDE.md`, `docs/dev/WORKFLOW.md`,
  `CONTRIBUTING.md` (the roles table), the tasks README and the ADR README.
- **`docs/VALIDATION.md`** has a public "Method" section.
- **New `.github` files:** CODEOWNERS, issue templates and a PR template.
- **References:** every mention of a moved file is rewritten. A contract test keeps them out, and spec tests
  replace the plan tests.
- **In the skill**, only four comments and docstrings changed.

## Follow-ups

- **M7-99** is the first close under the new workflow. The maintainer confirms the M7-11 release checks despite
  this PR's comment-only skill diff. The close also removes `CLAUDE.md`'s `docs/dev/validation/` row with the M7
  runbooks - by: M7-99.
- **The dry run** is recorded on the private side: one backlog item published, implemented in a cloud session and
  harvested by M7-99, plus the check of a cloud session given both repositories - by: M7-99.
- **M7-04:** the ruleset and permissions, as the private M7-04 spec now says - by: M7-04.
- **A public LIMITATIONS change for the maintainer to approve.** The example in "Rating denials are read in
  English only", "falsely labelled as AI-generated", is English, so the denials catch it. A French example such
  as ADR-0030's "Faussement présenté comme généré par IA" would show the limit. This predates M7-13 and is
  unchanged here, because a public limitation changes only with the maintainer's approval - by: M7-99.
- **The dead-link test** (`_documentation_files`) does not cover the `.github/` templates - by: any.
