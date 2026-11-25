# M6-12: [MAINTAINER] Release checks and a reduced re-validation after the M6-05 fixes

- Status: outline
- Tags: [MAINTAINER]
- Depends on: M6-11 and the fix tasks it creates
- Read first: `docs/dev/validation/M6-05-real-end-to-end-runs.md`; `docs/dev/tasks/M6-11-decisions-from-m6-05.md`

## Goal

After the M6-05 fixes are merged, confirm on one commit of `main` that the gaps are closed: the milestone's
release checks (Linux full suite, Windows on Python 3.11 and the newest Python) and a reduced re-validation on
the M6-05 items already on the maintainer's machine (`validation-media/M6-05/`, the `nokeys` and `keys` work
folders), without new items. Each item is expected to reach its expected verdict, or to have a recorded reason.

## Deliverables (sketch; M6-11's last step turns this into a `ready` runbook)

- Runbook `docs/dev/validation/M6-12-<slug>.md`: the release checks; the eight items re-run (with the Fact Check
  key; one keyless run where a fix concerns the keyless path); the Linux replay of R1; the expected verdict per
  item from M6-05 and the fix that should reach it.

Acceptance criteria and out of scope: written by M6-11's last step, when the fix tasks are known.
