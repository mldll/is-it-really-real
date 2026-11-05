# M3-16: [MAINTAINER] Browser-mode validation on the M3-08 cases

- Status: done (runbook `docs/dev/validation/M3-16-validate-browser-mode.md`, prepared and run
  2026-11-05)
- Tags: [MAINTAINER]
- Depends on: M3-17, M3-20 (page pictures), M3-08 (its inputs and results files)
- Read first: ADR-0019 (with the M3-17 amendment and the amended section 9), ADR-0020
  (sections 3 and 5 list what this run measures), `docs/dev/validation/README.md`, the M3-08
  runbook and results, M3-17 "Findings" and "Follow-ups"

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

   Challenges (ADR-0019 section 9 as amended after M3-17), per search:
   - whether a verification page appeared (Bing, Google), and whether solving it was a checkbox
     or a picture puzzle and how long it took;
   - the searches spaced as a person would use the skill (one case at a time, at least a few
     minutes apart, the first Lens search of the day noted), not back to back as in M3-17;
   - whether a consent dialog appeared (none did on the maintainer's network in M3-17), and if
     one did, a saved page of it for the parser tests.

   Default views (M3-17): how many candidates `match.py` classes `different` (similar pictures,
   not copies), per engine, against API mode where a key is present.

   API mode where a key is present (`revsearch.py api --engine vision`, and `tineye`): the
   same columns, so the amended order (APIs first) rests on what each provider finds.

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
   seconds, challenge (none, checkbox, puzzle; seconds to solve). A second table holds the
   page-picture numbers of deliverable 1.
2. The `windows` workflow run on `main` is green and linked in the runbook.

## Out of scope

Changing parsers or engines (a fix task, if the results call for one).

## Decisions

Made while writing the runbook (2026-11-05):

- **Two runs per case, visible and headless.** `browsersearch.py` saves its page at a fixed
  path per engine and subject (`search/browser/<engine>-<sha8>.html`), so a second search of
  the same engine in one run would replace the first one's page. The fetch, match and
  first-seen steps run on the visible run only, the setting a person with a display gets by
  default; the headless run records the searches.
- **API mode in a run of its own**, as in M3-08 step 3, so the browser-mode match record holds
  browser candidates only and stays well within 400 rows.
- **`factcheck.txt` is not fetched** in these runs. It serves only to recognise the named copy
  among the browser candidates and match rows, so the numbers show what browser mode finds by
  itself.
- **No claim and no verdict.** The spec asks for search and page-picture numbers. The helper
  instead lists the rows that could give `EARLIER_COPY` (`--before` the claimed start), as an
  indicator against M3-08's verdicts.
- **Times are measured outside the scripts** (a PowerShell `Timed` function, or `time` in
  bash), because envelopes record when a call ended, not its duration.
- **At least 5 minutes between any two browser searches**, which is how "a few minutes apart"
  is read.
- **The `K` = 8 rerun** is only for hand-picked pictures that `image_urls` lists beyond the first
  4. A picture not listed there is B-113's case, which a larger `K` does not change.
- **Helper `irr-runs/m3_16_tables.py`** (runbook appendix, standard library only), checked on a
  synthetic run built from the recorded fixture pages and on an M3-08 run. It compares URLs
  without scheme, `www.` or a trailing slash, and names a verification page from the network
  log only as a hint (a second `POST`, or a `google.com/sorry/` address). The maintainer records
  what the window showed. It counts the classes of candidate rows apart from page-picture rows,
  so the default views' `different` count is not inflated by other pictures on the pages. Its
  fallback match by file name can hit generic names (`hqdefault.jpg`) and is labelled as such.
- **`K` and B-113 are also measured on the M3-08 runs** (runbook step 1b; found by the
  reviewer). Default-view tiles mostly name the picture's own address, so browser mode alone
  would give few page-only candidates, and `K` would hardly be exercised. The M3-08 runs fetched
  the page of every hand-picked picture, so its index in `image_urls` can be read from them
  whatever browser mode returns.
- **Fewer searches than planned (maintainer, 2026-11-05, during the run).**
  - The headless runs stop after C3. Lens was `blocked` at once in 3 of 3, and Bing gave
    `parse_failed` in 2 of 3 (one tile variant), so more headless searches would not change the
    conclusion.
  - C5 is skipped. M3-08's engines found only the fact-check, and C5 has no Bing or Lens
    results file to compare with.
  - C4 and C6 run with a window only. The open question is whether browser mode finds what
    M3-08's manual search found, and C6's `OUT_OF_CONTEXT` rested on a Bing copy.
- **Step 5 (B-111 and the "(snippet)" facts of `docs/DATA-SOURCES.md`)** goes beyond the
  deliverables of this spec. It is there because M3-08's follow-ups and B-111 ("by: M3-16")
  point to this task's local browser session.

## Outcome

Runbook `docs/dev/validation/M3-16-validate-browser-mode.md` prepared 2026-11-05, with the
`windows` workflow run 26 (green, `main` at `3ce780a`) linked. It covers:
- per case, a visible and a headless browser run on Windows, timed and spaced;
- page-picture numbers, with `K` and B-113 also read from the M3-08 runs (step 1b);
- a Linux replay of every saved page, optional API mode, and `doctor.py`;
- B-111 and the "(snippet)" facts (step 5).

A standard-library helper in its appendix prints the result rows.

Run by the maintainer with a local Claude session on 2026-11-05: C1-C4 and C6 with a window, C1-C3
headless, C5 skipped ("Decisions"); results and summary in the runbook. In short:
- Bing with a window works without checks but returns mostly similar pictures.
- Lens with a window shows a picture puzzle every time.
- Headless Lens is `blocked`, and headless Bing often meets a tile variant the parser cannot read.
- Browser mode alone found the earlier copy that M3-08's manual search used in 1 of 5 cases.
- The Linux replay is identical, and five "(snippet)" facts are confirmed in `docs/DATA-SOURCES.md`.

## Follow-ups

Listed with their targets in the runbook's "Follow-ups" (harvested into the backlog at M3-99).
