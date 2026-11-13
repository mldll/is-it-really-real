# M5-07: [MAINTAINER] Validate context checks and fact-check gates on real cases; release checks

- Status: ready
- Tags: [MAINTAINER]
- Depends on: M5-01, M5-02, M5-03, M5-04, M5-05, M5-06
- Read first: `docs/dev/validation/README.md` (local media rules, the "Release checks" template),
  `docs/decisions/0026-context-and-factcheck-gates.md`, `docs/VALIDATION.md` (M3 cases C1-C6)

## Goal

Run the M5 tools on real material and services before the milestone closes, and run the
milestone's release checks. Claude prepares the runbook `docs/dev/validation/M5-07-*.md` and stops;
the maintainer runs it (`docs/dev/WORKFLOW.md`, "Real-data validation").

## Deliverables

The runbook, with exact commands, expected observations and results tables for:

1. **Fact checks on M3-08 cases.** C1 (Full Fact, expected `FACTCHECK_MATCH` and
   `OUT_OF_CONTEXT` from the review alone), C3 (Snopes, "Mixture": expected no tag), and at least
   two cases from Ukrainian fact-checkers (StopFake, VoxCheck) with a recycled photo: the rating
   strings seen, whether `classify_rating` placed each correctly (new strings go to
   `data/factcheck-ratings.json` with a test in a follow-up), the publisher and review-domain
   checks.
2. **The Fact Check Tools API with a key** (if the maintainer creates one): text and image search
   on the same cases, result counts, the quota shown in the Google Cloud console, the
   `toolbox.google.com` Explorer link form (ADR-0026 section 7, M5-03).
3. **Sun checks.** At least three published fact-checks where the time of day settles a recycled
   photo (or the maintainer's own photos with known time and place): the rule results, the
   elevation extremes, and any false mismatch (expected none); one case at dusk to see the
   margins.
4. **Weather** on the same cases plus a flood and a snow case: what the grid cell shows against
   the event, as information (no tag expected).
5. **Open-Meteo with a subscription key**, only if the maintainer has one: the
   `customer-archive-api.open-meteo.com` host.
6. The milestone's **release checks** (template in `docs/dev/validation/README.md`).

## Acceptance criteria

1. The runbook follows the template, links only published fact-checks, and names no private
   individuals; private inputs stay in `validation-media/M5-07/`.
2. Every expectation above has a results row for the maintainer to fill in.

## Out of scope

Running anything: the maintainer runs the runbook.

## Decisions

## Outcome

## Follow-ups
