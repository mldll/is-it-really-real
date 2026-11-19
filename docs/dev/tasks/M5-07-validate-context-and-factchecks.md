# M5-07: [MAINTAINER] Validate context checks and fact-check gates on real cases; release checks

- Status: done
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
- Results (2026-11-18 to 2026-11-19, recorded in the runbook): the keyless and API paths were
  run as written; Claude ran the cases the maintainer handed over and the Linux replay in local
  containers. The replay script was generated from each Windows run's `board.json` and its
  outputs' recorded `params` (the same claims, evidence and options in the same order, with
  `--offline`), so no command was retyped.
- Sun cases: no published fact-check among the F cases had a sun-decidable photo, and the
  maintainer's own photos were not used, so S1-S4 are public Wikimedia Commons photos whose EXIF
  gives the time and place, each run once at a false claimed time and once at the true one
  (deliverable 3 allowed published cases or the maintainer's photos; this is the substitute).
- Follow-ups go to the backlog at milestone close, not to new M5 tasks: none is a defect that
  blocks the close (no gate gave a wrong tag; they withhold a tag or an origin, cost guidance, or
  are a privacy cost (N-5)), and new code on `main` would void the release checks. The one
  open question that could have meant a wrong tag (a composite read as `edited` giving
  `LOCAL_EDIT`) is answered by the existing rule: a picture taken from a page's own list never
  gives `LOCAL_EDIT` (B-139).
- The maintainer then chose (2026-11-19) to fix the follow-ups inside M5: M5-08 (N-1, N-3, N-4,
  N-5, N-7, A-1 to A-3), M5-09 and M5-10 (N-2: the trimming tool, then the fixtures), B-197 for
  M6-01 (N-6), and M5-11 re-runs the release checks.
- Questions earlier specs left for this validation:
  - M5-03, review domains: Reuters on `reuters.com` and AP Fact Check on `apnews.com` are
    confirmed (`lookup` names both); the Explorer link form opens Fact Check Explorer with the
    query and `hl` kept.
  - M5-03, `--image-url` on real records: refused (the refusal message; the exit code was not
    printed) for the imported row and the subject
    path before any API record; accepted (exit 0, 2 reviews) for BOOM's index-reported `crop`
    row.
  - M5-03, real fixtures: API answers (5) and review pages (61 entries, 8 publishers) recorded under
    `irr-runs/recordings/` on the maintainer's machine; committing them is follow-up N-2.
  - M5-04, the negation cost: 0 of 8 real ratings made `ambiguous` by a negation word (none
    carried one).
  - M5-06, archive URL forms: checked against the archives' documentation; three documented
    forms give no origin (A-1 to A-3); links and forms in `docs/DATA-SOURCES.md`.
  - M5-06, questions to decide with real cases: no case met them (no reverse search ran); they
    stay for M6-05.
  - M5-00, I-018 (shadow direction) stays parked: no case used a shadow direction. I-019
    (weather rules that decide) stays parked, with evidence against: both weather cases are
    recycled photos of the same kind of event, whose weather fits the false claim. I-020
    unchanged.

## Outcome

Runbook prepared 2026-11-17 (#122); run 2026-11-18 to 2026-11-19, results in
`docs/dev/validation/M5-07-validate-context-and-factchecks.md`. `FACTCHECK_MATCH` held on 1 of 8
real reviews (BOOM), a match by construction (the subject was cut from the review's picture), and
gave no tag on a picture that is not the subject. C1's expectation (`FACTCHECK_MATCH` and
`OUT_OF_CONTEXT` from Full Fact's review alone) was not met: the live page now leads with another
photo. The others were stopped by the lead picture (3), an unclassified rating, a near-limit row
and two 403 pages. `CONTEXT_CONTRA` held on 3 of 3 false times, with no false mismatch on 4 true
times (dusk included), on public Commons photos with EXIF time and place. Weather was information
only. The Linux replay gave identical tables. Release checks passed on 6397ec3, after #123 fixed
an M5-02 test that failed on Python 3.11. 10 follow-ups were recorded.

## Follow-ups

- (M5-04, for the milestone close) A parity check of `irr_common/sun.py` against `astral` for
  1840-1950 (the photographic era before the 1950-2050 test range); a code test, not a runbook
  step.
- (placed: M5-08, M5-09, M5-10, B-197) N-1 to N-7 and A-1 to A-3 of the runbook's "Follow-ups": the ratings `Bulo` and
  `distorcido`; committing the recorded API answers and review pages as fixtures (`[MAINTAINER]`
  or a local session the maintainer runs, key-shaped-string scan, Matomo entry dropped); the
  `opengraph-image/?<token>=` join; the helper's predicate column and 71 h header; `fetch.py`
  fetching a tracker pixel; agent guidance on 403 pages, Explorer queries and `site:` links (by
  M6-01); one nesting limit for every interpreter; the archive.today `:` dates, `/newest/`,
  `/oldest/` and Archive-It `/org-<n>/` forms.
