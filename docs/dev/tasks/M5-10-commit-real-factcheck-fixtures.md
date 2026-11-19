# M5-10: [MAINTAINER] Commit the M5-07 recordings as real fact-check fixtures

- Status: ready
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

## Outcome

## Follow-ups
