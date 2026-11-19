# M5-10: [MAINTAINER] Commit the M5-07 recordings as real fact-check fixtures

- Status: done
- Tags: [MAINTAINER]. It runs in a local Claude session that the maintainer starts on the
  machine that holds the recordings. Committing recorded answers of a keyed service is maintainer
  work (`docs/dev/WORKFLOW.md`, "API keys"), and the inputs are git-ignored files on that
  machine. The Steps below are the runbook: the maintainer's local session carries out steps 1
  and 3-7, and the maintainer does step 2 in their own terminal.
- Depends on: M5-08, M5-09
- Read first: `docs/dev/tasks/M5-09-fixture-privacy-tool.md`;
  `tests/fixtures/http/factcheck/README.md`; `docs/dev/validation/M5-07-validate-context-and-factchecks.md`
  ("Fixtures (step 9)")

## Goal

Replace M5-03's written fact-check fixtures with the real ones recorded in M5-07, trimmed by the
M5-09 tool, so the tests read what real publishers and the real API send. Nothing personal or
secret may reach the repository.

## Inputs (local, git-ignored)

- `irr-runs/recordings/factcheck-api/`: 5 API answers of 2026-11-18.
- `irr-runs/recordings/review-pages/`: the pages of Maldita, CORRECTIV, Aos Fatos and BOOM. The
  Quint's page holds its own client keys and is not used. Picture entries are not used: no
  media is committed.

## Steps

1. **Trim** each input with `trim_factcheck_fixture.py page|api` into a scratch directory outside
   the repository. Read every report line (kind, count, location; never a value).
2. **Key scan.** The maintainer runs `scan-key` over the scratch directory **in their own
   terminal**, with the key set there by `Read-Host -AsSecureString` and removed afterwards, as in
   M5-07 step 5. The maintainer pastes the yes/no result into the session. The key is never set in
   the Claude session's environment.
3. **Read by eye.** Read every trimmed file once in full, with attention to the free text the
   allowlist keeps (titles, `claimReviewed`, the API's claim `text` and review `title`). Replace
   any private person's name there by `Person <n>`, then run the trimmer's `check` again and ask
   the maintainer to repeat the step 2 `scan-key` before copying.
4. **Copy** the passing files into `tests/fixtures/http/factcheck/` and `pages/`:
   - the real Maldita, CORRECTIV and Aos Fatos pages replace the `written-*` ones;
   - BOOM's page is new;
   - the API answers replace the written `<key>.*` pairs where a test can use them.

   A markup shape that only a written page covered keeps its written page, and the README says
   why.
5. **Move the tests** to the real files and state what each real page gives:
   - BOOM: `FACTCHECK_MATCH` with a synthetic picture placed as its named `.webp`;
   - CORRECTIV: no markup, no tag;
   - Aos Fatos: no tag, "the picture is not the review's own" (its review names a picture the
     page does not show; B-198);
   - Maldita: as the synthetic picture decides, with `Bulo` now `false_context` (M5-08).
6. **README and docs.** In `tests/fixtures/http/factcheck/README.md`, give each real file's
   source review URL, its recording date (2026-11-18) and what it replaces. In
   `docs/DATA-SOURCES.md`, the Fact Check Tools API row now says its fixtures are recorded.
7. **PR body:** every committed fixture with its size and the count of replacements by kind. No
   value is quoted, and no local path or user detail appears.

## Acceptance criteria

1. The four real pages and the usable API answers are committed, trimmed, and pass M5-09's
   privacy test. The maintainer's key scan reported "no".
2. The written files they replace are removed, or kept with a stated reason. Every test that read
   them passes on the real ones, with the outcomes of step 5.
3. `verify.sh` (full) passes, and the `reviewer` checks the diff against M5-09's privacy list
   and reads the free-text fields for names.

## Out of scope

Re-recording, calling the API, or committing picture bytes.

## Decisions

- **Run on 2026-11-19, in the maintainer's local session.** The maintainer's `scan-key` over
  the 18 trimmed files reported `key found: no (18 files scanned)`. No file was edited by hand,
  so no second scan was needed.
- **Reading by eye** found no private person's name. People and claimants were already
  placeholders, and the API claim texts name a company, a city's event, a group and a
  hurricane. Aos Fatos' sidebar thumbnails have file names that name public Brazilian
  politicians; the maintainer chose to keep them (public figures, not private persons).
- **The tool, changed here** (found while reading by eye):
  - Yoast's bare `publisher` references (`{"@id": "...#organization"}`, no name or type) became
    `Person <n>`. That was safe, but the markup was wrong. They are now dropped; an `author`
    reference still becomes `Person <n>`.
  - `claim` is a known key in report paths (an API report printed `?`).
- **The written files stay.** Each covers a shape no recorded file has: Maldita's `@graph` and
  relative `image`; CORRECTIV's `appearance` objects; Aos Fatos' relative address and malformed
  block; the AFP, VoxUkraine and Reuters pages; and the written answers' paging, refusals,
  empty answer and odd entry. The README says why. The recorded answers sit in `recorded/`,
  apart from the generated written ones (the currency test compares that folder).
- **How the pages are reached in tests:** as M5-07 reached them. BOOM comes through the recorded
  text search (Malabar), then the image search on the matched `.webp` (`--image-url` is
  accepted only for a matched copy). Maldita, CORRECTIV and Aos Fatos come through
  `revsearch.py import` of the page URL.

## Outcome

- Four real review pages are in `tests/fixtures/http/factcheck/pages/` (BOOM, Maldita,
  CORRECTIV, Aos Fatos), and five real API answers in `recorded/`. All were trimmed by the M5-09
  tool and pass the privacy test.
- `tests/test_factcheck_real_pages.py` runs each page through the scripts, with the step 5
  outcomes:
  - BOOM gives `FACTCHECK_MATCH`;
  - Maldita gives `FACTCHECK_MATCH` (on the lead picture, with "Bulo");
  - CORRECTIV has no markup and no tag;
  - Aos Fatos has no tag ("the picture is not the review's own").

  Every recorded answer replays.
- The real pages also joined `PAGE_URLS` and `PAGE_RATINGS`, so the existing rating and
  publisher tests cover them.
- Deviation: no written file is removed (Decisions).

## Follow-ups

- (review) The trimmer leaves `"image": {}` where Yoast's `#primaryimage` reference was
  (CORRECTIV). It is harmless; empty `ImageObject` references could be dropped like bare
  publisher references.
- (review) Two Aos Fatos editor-upload file names are long opaque IDs. They are public file
  names on the publisher's CDN and are not near `key`. A future key-shape rule may want to look
  at such names.
