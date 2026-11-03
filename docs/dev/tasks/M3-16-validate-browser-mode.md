# M3-16: [MAINTAINER] Browser-mode validation on the M3-08 cases

- Status: outline (the runbook is written when M3-17 is done)
- Tags: [MAINTAINER]
- Depends on: M3-17, M3-08 (its inputs and results files)
- Read first: ADR-0019, `docs/dev/validation/README.md`, the M3-08 runbook and results

## Goal

Browser mode on real cases, on native Windows and on Linux, shows whether it finds what manual
search found, how often an engine shows a verification or consent page, and how long a search
takes, so `SKILL.md` (M6-01) can rely on it.

## Deliverables

Claude writes the runbook `docs/dev/validation/M3-16-validate-browser-mode.md` (template in
`docs/dev/validation/README.md`) and stops; the maintainer runs it. It covers:

1. **Windows, live.** For each M3-08 case (`validation-media/M3-08/C<n>/`):
   - in a new run, `browsersearch.py` for `bing` and `google-lens`, once with a visible window
     and once with `--headless`;
   - then `fetch.py`, `match.py` and `firstseen.py` on its envelopes, as in M3-08 step 2.4.
   
   Record the outcome, the number of candidates, the time per search, and whether the copy the
   fact-check names is among the candidates. Compare with the engines' manual results files of
   M3-08 (the same engines).
2. **Linux, replay.** Copy each Windows run into `irr-runs/linux/` (the writable mount) and, in
   the network-less container of `docs/dev/validation/README.md`, run `browsersearch.py
   --from-page` on each saved page. The candidates must be identical to the Windows envelopes'.
3. **`doctor.py`** on both platforms: the `browser` line.

## Acceptance criteria

1. The runbook lists exact commands for both platforms, what to check, and a results table with
   a `Platform` column: case, engine, visible or headless, outcome, candidates, named copy found,
   seconds.
2. The `windows` workflow run on `main` is green and linked in the runbook.

## Out of scope

Changing parsers or engines (a fix task, if the results call for one).

## Decisions

## Outcome

## Follow-ups
