# M5-07: [MAINTAINER] Validate context checks and fact-check gates on real cases; release checks

- Status: awaiting-maintainer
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

1. **Fact checks on M3-08 cases and worldwide publishers.** C1 (Full Fact, expected
   `FACTCHECK_MATCH` and `OUT_OF_CONTEXT` from the review alone), C3 (Snopes, "Mixture": expected
   no tag), and recycled-photo reviews from at least six further verified publishers in at least
   four languages and three regions (for example AFP, Reuters, AP, PolitiFact, Africa Check,
   Maldita or Newtral, CORRECTIV, Aos Fatos or Chequeado, BOOM; a Ukrainian publisher may be one
   of them): the rating strings seen, whether `classify_rating` placed each correctly (new
   strings go to `data/factcheck-ratings.json` with a test in a follow-up), the publisher and
   review-domain checks (Reuters on `reuters.com`, AP on `apnews.com`), and real pages recorded
   as fixtures for the written ones of M5-03.
2. **The Fact Check Tools API with a key** (free to create; the runbook gives the steps, and
   records whether Google asks for a billing account): text and image search on the same cases,
   result counts, the quota shown in the Google Cloud console, real answers recorded as fixtures
   in place of M5-03's written ones (locally with the key in `IRR_FACTCHECK_API_KEY`, or in a cloud
   session with the network secret and `IRR_FACTCHECK_API_KEY=proxy`); and the `toolbox.google.com`
   Explorer link form (one click on a link `factcheck.py links` printed; a free website).
3. **Sun checks.** At least three published fact-checks where the time of day settles a recycled
   photo (or the maintainer's own photos with known time and place): the rule results, the
   elevation extremes, and any false mismatch (expected none); one case at dusk to see the
   margins.
4. **Weather** on the same cases plus a flood and a snow case: what the grid cell shows against
   the event, as information (no tag expected).
5. The milestone's **release checks** (template in `docs/dev/validation/README.md`).

## Acceptance criteria

1. The runbook follows the template, links only published fact-checks, and names no private
   individuals; private inputs stay in `validation-media/M5-07/`.
2. Every expectation above has a results row for the maintainer to fill in.

## Out of scope

Running anything: the maintainer runs the runbook.

## Decisions

- The runbook carries a tested helper, `scripts/dev/factcheck_tables.py` (as M4-06 carried
  `forensics_rates.py`), instead of helper code pasted into the runbook (M3-08): the maintainer
  reads one table per run, and the "first failing condition" column says why a review gave no
  `FACTCHECK_MATCH`. The tag itself always comes from the board; a test checks that the
  diagnostic agrees with the predicate on every row of the M5-04 pipeline.
- The keyless path is run first on every case (a review URL in an imported list), the API path
  second on a subset; the API path also exercises the `--image-url` policy on real records
  (M5-03 follow-up): an index's review-page row is accepted, an imported row and the subject path
  are refused (exit 4).
- The runbook also takes three M5 follow-ups that need a browser or real data: the Reuters and AP
  review-domain addresses (M5-03), the negation-word cost on real ratings (M5-04), and the archive
  URL forms against each archive's documentation (M5-06). The `astral` parity check for 1840-1950
  (M5-04) is a code test, not a maintainer step: it stays a follow-up for the milestone close.
- The API runs locally with the key in `IRR_FACTCHECK_API_KEY` (the spec's first option), not in
  a cloud session with `IRR_FACTCHECK_API_KEY=proxy`: the cases' review pages, the Explorer and the
  Linux replay are all on the maintainer's machine, and `factcheck_tables.py record` can then look
  for the key's value in every recorded answer (it refuses the API host when the variable is unset
  or `proxy`).
- The `--image-url` policy check runs before any API record exists in the run (reviewer
  finding): the policy accepts a URL that any index-reported near-duplicate row of the run carries,
  and the API path fetches the same review page, so a later check would pass for that reason.
- Recorded answers and pages are only copied (`factcheck_tables.py record`), never committed here:
  the follow-up task that adds tests reading them trims them (bylines replaced) and commits them,
  as M3-08 did.

## Outcome

Runbook `docs/dev/validation/M5-07-validate-context-and-factchecks.md` prepared (2026-11-17):
fact checks on C1, C3 and six or more further publishers (keyless path, then the API path with
the `--image-url` policy), the Fact Check Tools API setup, quota and recording, the Explorer link,
sun checks S1-S4 (one at dusk), weather W1 (flood) and W2 (snow), a Linux replay, the archive URL
forms of M5-06 and the release checks, each with a results table. Helper
`scripts/dev/factcheck_tables.py` with `tests/test_factcheck_tables.py`. Waiting for the
maintainer's run and results.

## Follow-ups

- (M5-04, for the milestone close) A parity check of `irr_common/sun.py` against `astral` for
  1840-1950 (the photographic era before the 1950-2050 test range); a code test, not a runbook
  step.
