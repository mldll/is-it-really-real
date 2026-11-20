# M6-05: [MAINTAINER] Real end-to-end runs on fresh items; collect failures

- Status: ready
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

## Outcome

## Follow-ups
