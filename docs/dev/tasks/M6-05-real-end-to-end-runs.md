# M6-05: [MAINTAINER] Real end-to-end runs on fresh items; collect failures

- Status: awaiting-maintainer
- Tags: [MAINTAINER]
- Depends on: M6-04
- Read first: `docs/dev/validation/README.md` (runbook template, "Release checks");
  `skills/is-it-really-real/SKILL.md`; `docs/VALIDATION.md` (M3-M5 results to compare);
  ADR-0028 ("Deferred to M6-05"); `docs/dev/IDEAS.md` I-001, I-017, I-018, I-019

## Goal

The maintainer runs the skill as a user would, through an agent that has only the skill folder,
on fresh items that the earlier validations did not use, and records where it fails: wrong or
missing steps, wrong verdicts, confusing reports, slow steps. The numbers the deferred rule
questions need are collected on the way. The runbook also carries M6's release checks.

## Deliverables (by the implementing session)

- Runbook `docs/dev/validation/M6-05-real-end-to-end-runs.md` from the template, with:
  - **Items**: 8 fresh items chosen by the maintainer from published fact-checks of the last 12
    months (no item of M3-08, M5-07; no private individuals, minors or graphic content): at least
    3 out of context, 2 AI-generated (one with a signed C2PA AI manifest if one is found), 1
    edited, 1 video, 1 genuine photo whose time and place are known (a signed capture if
    available), at least 3 languages, items from at least 3 regions.
  - **Setup**: `dogfood.py install` (or the published skill folder copied into the agent's skill
    directory), `doctor.py`, which API keys are set (Vision, TinEye, Fact Check Tools: each item
    run once without keys; with keys where the maintainer has them), Windows and the Linux replay.
  - **Per item**: the prompt given to the agent (the post's text or the fact-check's claimed
    context, never the fact-check's conclusion), the agent's answer, the verdict and confidence
    against the fact-check, the report checked by eye (true, readable, nothing untrusted rendered
    as Markdown), the evidence image, the time per step, and every point where the agent left the
    checklist, asked a second question, or needed the maintainer.
  - **Data for the deferred questions** (ADR-0028): per run the strengths the agent chose (B-019),
    C2PA files that read `Valid` only (B-087), unsigned generative-edit declarations (B-143),
    candidate counts per `match.py` call and any split (B-181), and each echo or archive form of
    B-210 to B-216 met; Bing tile-variant pages without addresses kept for B-146 (`search/browser/`
    of the run, copied out by the maintainer); `VERIFY_WAIT_S` against the time Lens checks took
    (B-147).
  - **Ideas to watch**: the same account counted twice under aliases (I-001); `forensics.py` on a
    video over a minute (I-017); a case a geolocation step or shadow direction could settle
    (I-018); weather contradicting a false claim (I-019).
  - **Results table** for the maintainer, and the "Release checks" section (full suite on Linux,
    the Windows suite on Python 3.11 and the newest Python).
- Nothing else: the session does not run any workflow or live service.

## Acceptance criteria

1. The runbook has exact commands for setup, each item and the release checks, the expected
   observations, and empty results tables (items, deferred data, ideas, release checks).
2. It names every backlog item ADR-0028 defers (B-019, B-087, B-143, B-181, B-210 to B-216), B-146
   and B-147, and every idea above, each with the observation to record.
3. Verify passes (docs only).
4. The runbook says that the PR recording the maintainer's results re-files each deferred item
   (B-019, B-087, B-143, B-146, B-181, B-210 to B-216) as an open backlog item with its data and a
   new target (a decision task, M6-99 or M7), so none is lost when M6 closes.

## Out of scope

Fixing what the runs find (follow-up tasks after the results, as M5-08 did for M5-07); the
benchmark (M7-01).

## Decisions

Conventional choices made while writing the runbook (not asked):

- **The agent sees only the skill.** The skill is not loaded with `dogfood.py install` in the
  repository. The runbook instead copies the published skill folder (`git archive` of
  `skills/is-it-really-real`) into two work folders outside the repository. A session in the
  repository would load `CLAUDE.md` and could read the docs and tests, so it would not be "an
  agent that has only the skill folder". The maintainer's user-level settings and skills still
  load; using another skill is recorded as a departure.
- **Two work folders, `nokeys` and `keys`, each with its own HTTP cache.** The keyed run of an
  item is then live, so its times count. The keyless cache stays the fixture set of the Linux
  replay.
- **One session and one `IRR_COMMAND_LOG` file per run.** The log gives the call order and exit
  codes, which are needed to find departures and refused calls. It holds no times; step times
  come from the outputs' `created_at`, which include the agent's own reading and thinking, so
  they are indicative only.
- **Neutral item IDs R1 to R8 and file names `items/<ID>.<ext>`.** The agent learns nothing from a
  file name. R1-R3 are out of context, R4-R5 AI-generated, R6 edited, R7 the video, R8 genuine.
- **Linux replay on a copy of each keyless run.** An agent session cannot be replayed, so the
  container does three things offline against the Windows cache:
  - it derives the verdict again from the copied board;
  - it recomputes `match.py`, `firstseen.py`, `forensics.py --no-reuse`, `aigen.py` and intake
    into new paths of the copy;
  - it compares them with `diff`.

  The video's intake runs with `--no-keyframes`, and `keyframes.py` writes to its own folder, so
  the keyframes that the evidence cites stay as they are.
- **No helper script.** The spec allows only the runbook. Per-run data comes from
  `board.py show`, the command log, and short PowerShell lines over the run's JSON. These lines
  were checked in Windows PowerShell 5.1 on a replayed `e2e-0001` run.

## Outcome

Runbook written: `docs/dev/validation/M6-05-real-end-to-end-runs.md`. It sets up two work folders
outside the repository (`nokeys`, `keys`) with the published skill folder, one Claude Code session
per run, and its command log. It covers: the prompt and the one question's answers; per-run data
commands for B-019, B-087, B-143, B-146, B-147, B-181 and B-210 to B-216; the ideas I-001 and
I-017 to I-019; a Linux replay on copies of the keyless runs; empty results tables; M6's release
checks; and the re-filing of the deferred items (criterion 4). No workflow or live service was
run. The task stays `awaiting-maintainer` until the maintainer's results are recorded.

## Follow-ups

- Found while verifying this task: `evidence.py --out REPORT/e.json` was accepted on Windows
  (`test_a_refused_out_is_exit_4_and_writes_nothing` failed on `main` since M6-03; CI runs only
  the static tier). Fixed in PR #141 (`fix/evidence-out-spelling-windows`); `report.py`'s same
  platform difference is B-227.
- B-226 (`by: M6-05`) is a code item that this runbook task does not cover; it needs a task
  (or a new target) before M6-99.
