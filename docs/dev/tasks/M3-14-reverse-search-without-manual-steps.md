# M3-14: [ARCH] Reverse image search without manual steps

- Status: done
- Tags: [ARCH]
- Depends on: M3-05
- Read first: ADR-0014, ADR-0015, `docs/DATA-SOURCES.md` (reverse search rows),
  `docs/SCRIPT-CONTRACT.md`, `skills/is-it-really-real/SKILL.md`, `CLAUDE.md` rule 7 (uploads)

## Goal

Today reverse image search runs in manual mode by default. The person uploads the picture to
each engine and copies the result links into a file, which takes 10-20 minutes per subject.
That suits validation, not the finished skill. After this task, an ADR defines how the skill
searches without manual steps, and `ready` specs exist for the implementation tasks.

## Direction (maintainer, 2026-11-03)

- **Default: browser mode.** The skill opens each engine's search-by-image page in a local
  browser on the person's machine, uploads the metadata-free copy (ADR-0014 decision 4), and
  turns the result page into an `irr.revsearch/1` candidate list. This supersedes ADR-0014
  decision 2.
- **Additional: official APIs.** TinEye and Google Cloud Vision (M3-05) when the person has a
  key.
- **Fallback: the agent's browser tool** in the person's own browser, when browser mode cannot
  run.
- **Otherwise: skip with a notice.** The run continues without reverse search and the report
  says so.
- The Yandex Cloud Search API stays parked (`docs/dev/IDEAS.md` I-006).

## Deliverables

ADR-0019 (proposed) and `ready` specs for the implementation tasks it names. The ADR decides:

1. **Browser mode.**
   - Which engines, starting with those that accept an upload without an account.
   - The browser: an installed Chrome or Edge first, then Playwright's Chromium; headless or
     visible.
   - What is read from a result page: page URL, image URL, title (untrusted), rank.
   - A screenshot of each result page kept in the run.
   - Pacing: one search per engine per subject, with timeouts.
   - What happens on a verification page or a consent dialog. The script neither solves nor
     works around a verification page. The engine's outcome is recorded with its screenshot,
     and the run moves on to the next provider.
2. **Consent.** Browser mode uploads the picture to a third party, so it runs only with
   `--allow-upload`, like API mode (`CLAUDE.md` rule 7).
3. **Provider order.**
   - The order of the four providers above, and how `revsearch.py` picks them.
   - What `doctor.py` reports (browser found, keys present).
   - The notice when reverse search is skipped, and where it appears (the agent's answer, the
     report).
4. **Services.** Each engine's terms of use, robots.txt and limits are re-verified and recorded
   in `docs/DATA-SOURCES.md` with the date, as for every service the skill uses.
5. **Packaging and tests.**
   - Playwright is a dependency of one script only (PEP 723), so the other scripts stay light.
   - Runs on native Windows and Linux.
   - Offline tests on saved result pages; `live` tests for the real engines, run locally only.
   - CI runs no browser.
6. **Agent browser tool.** The procedure for `SKILL.md` (M6-01): when to use it, how to write
   the results file, and how the person's consent to the upload is asked.

## Acceptance criteria

1. ADR-0019 covers items 1-6 and states which parts of ADR-0014 it supersedes (decision 2) and
   which it amends (decision 1) and which stay (decisions 3-6).
2. `docs/DATA-SOURCES.md` has a dated row for every engine browser mode uses.
3. Every implementation task the ADR names has a `ready` spec with acceptance criteria and an
   offline test plan.

## Out of scope

Implementation; the Yandex Cloud Search API (I-006).

## Decisions

- **Implementation split.**
  - M3-15 builds `browsersearch.py` with both engines. It needs a local machine, to record the
    result pages its tests use; its spec says what a cloud session does with it.
  - M3-16 [MAINTAINER] validates browser mode on the M3-08 cases.
  - The provider order and the skip notice belong to `SKILL.md`, which M6-01 writes (backlog
    B-103).
- **Engines.** Bing and Google Lens (ADR-0019 section 2), both usable without an account.
  Yandex stays parked with I-006; TinEye is used through its API; Baidu is a new idea (I-009).
- **A script of its own.** Browser mode is `browsersearch.py`, not a `revsearch.py` subcommand,
  so that only this script depends on Playwright (ADR-0019 section 1).
- **Review (2026-11-03).** The first draft of ADR-0019 left 13 points open, now decided in it:
  - ADR-0014 decision 1 amended;
  - the robots.txt and terms facts stated;
  - the consent and verification handling;
  - `doctor.py` keys;
  - the report notice;
  - the fallback condition;
  - a Playwright-free browser finder;
  - offline mode and the test guard;
  - replay decided from HTML alone;
  - the results view and redirect links;
  - the upload copy always re-encoded;
  - offline tests of the browser path;
  - inputs and the candidate mapping;
  - the pinned install hint.

## Outcome

- ADR-0019 (accepted by the maintainer on 2026-11-03) decides all six items of the deliverables:
  - browser mode: script, engines, browser, flow, parsers, output, exit codes;
  - the upload consent through `--allow-upload`;
  - the order of providers and the skip notice;
  - the `DATA-SOURCES.md` rows (dated 2026-11-03);
  - packaging and tests, including the exceptions to the script contract;
  - the agent browser-tool procedure.
- ADR-0014 is marked: decision 2 superseded and decision 1 amended by ADR-0019 (accepted 2026-11-03).
- New tasks:
  - M3-15: the core, built anywhere;
  - M3-17: the parsers, on a local machine;
  - M3-16: the validation, an outline until M3-17 is done.

  M3-15 and M3-17 start after ADR-0019 is accepted. New backlog items: B-103 (M6-01) and B-104
  (M6-02).

## Follow-ups
