# M3-16: [MAINTAINER] Browser-mode validation on the M3-08 cases

- Status: outline (the runbook is written when M3-17 is done)
- Tags: [MAINTAINER]
- Depends on: M3-17, M3-20 (page pictures), M3-08 (its inputs and results files)
- Read first: ADR-0019, ADR-0020 (sections 3 and 5 list what this run measures),
  `docs/dev/validation/README.md`, the M3-08 runbook and results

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

   Page pictures (ADR-0020), per case and engine:
   - the page-only candidates, and how many of them got at least one row above `different`;
   - `pages_without_picture` by reason;
   - for each page whose picture M3-08 picked by hand, whether that picture is among the
     fetched page pictures and at which `page_image_index` (this sets `K`). Where it is not,
     whether it is in `srcset`, `data-src` or loaded by script (B-113);
   - unrelated page pictures classed above `different` (expected 0);
   - every `edited` row from a page picture, with what differs (a publisher's overlay on an
     `og:image`: ADR-0020 section 3, `LOCAL_EDIT` risk);
   - ties for the earliest copy between rows of one page, and between rows of one picture URL
     listed by two pages;
   - `fetch.py`, `match.py` and `firstseen.py` times per case, against ADR-0020 section 5's
     estimates and M3-08's times;
   - for the cases where `K` = 4 missed a hand-picked picture, one rerun with
     `--page-pictures 8` (its own `--out`; `match.py` on the browser-mode fetch outputs only, to
     stay within 400 rows).
2. **Linux, replay.** Copy each Windows run into `irr-runs/linux/` (the writable mount) and, in
   the network-less container of `docs/dev/validation/README.md`, run `browsersearch.py
   --from-page` on each saved page. The candidates must be identical to the Windows envelopes'.
3. **`doctor.py`** on both platforms: the `browser` line.

## Acceptance criteria

1. The runbook lists exact commands for both platforms, what to check, and a results table with
   a `Platform` column: case, engine, visible or headless, outcome, candidates, named copy found,
   seconds. A second table holds the page-picture numbers of deliverable 1.
2. The `windows` workflow run on `main` is green and linked in the runbook.

## Out of scope

Changing parsers or engines (a fix task, if the results call for one).

## Decisions

## Outcome

## Follow-ups
