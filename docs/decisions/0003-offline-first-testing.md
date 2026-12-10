# 0003. Offline-first testing; real data validated by the maintainer

- Status: accepted
- Date: 2026-10-22

## Context

Development runs in cloud sessions whose network is restricted to an allowlist, and search
engines block or challenge automated traffic from data centres. External services also change
their responses over time, which makes live tests flaky.

## Decision

- All default tests are offline: synthetic media generated at test time, and recorded HTTP
  responses replayed by `irr_common.http`.
- Tests that need live services carry the `live` marker and run only on a local machine.
- Each milestone that touches real-world behaviour ends with a `[MAINTAINER]` validation task with a
  runbook (kept with the maintainer's planning since M7-13; method in `docs/VALIDATION.md`).

## Consequences

- CI and cloud sessions are fast and deterministic.
- Recorded fixtures can go stale; `[MAINTAINER]` validations and re-recording catch this.
- Logic bugs are caught by tests; real-world gaps are caught by the maintainer's validation runs.

## Alternatives considered

- **Live tests in CI:** flaky, rate-limited, and would require secrets in CI. Rejected.
- **Committing real viral media as fixtures:** licensing and privacy problems. Real cases are
  stored by reference (URL + hash) in `cases/`.
