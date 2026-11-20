# M6-06: Board rules and output guards of ADR-0028

- Status: ready (starts once the maintainer has answered ADR-0028 Q1-Q13)
- Tags: none (changes `docs/EVIDENCE-RULES.md` and `docs/SCRIPT-CONTRACT.md`: the PR waits for
  the maintainer)
- Depends on: M6-00 (approved: ADR-0028 `accepted`)
- Read first: `docs/decisions/0028-rule-decisions-carried-into-m6.md`; `docs/EVIDENCE-RULES.md`
  sections 1, 3, 4, 5, 7, 8.1, 9 and 10; `docs/SCRIPT-CONTRACT.md` section 9;
  `skills/is-it-really-real/scripts/irr_common/board_evidence.py`, `board_check.py`,
  `gates/intake.py`, `gates/firstseen.py`, `gates/context.py`, `rundir.py`, `textnorm.py`,
  `scripts/fetch.py` (page-picture queue); the strict xfails named in ADR-0028

## Goal

The board and the run directory implement the maintainer's answers to ADR-0028: the gaps where a
verdict can be higher than the rules intend are closed, and every script shares one guard against
replacing the board or another schema's output. The text below follows the recommendations; where
the maintainer chose otherwise, the answer recorded in ADR-0028 wins and this spec is updated
before implementation.

## Deliverables

- `irr_common/board_evidence.py`, `board_check.py`: Q1 (`OBSERVED_NOT_PICTURE`), Q4
  (`DETECTOR_MISMATCH` for `irr.detectors/1` and `irr.forensics/1`), Q7 (`READ_URL_UNRECORDED`),
  Q9 (`WIDE_CLAIM` warning), Q3 (`SEVERAL_SUBJECTS` warning and the held verdict), Q11 (both
  claim values in `CONTEXT_RULE`), Q12 (`weather` a bound family).
- `scripts/board.py init`: Q3 (one `--subject`).
- `irr_common/gates/intake.py`: Q2 (no `C2PA_CAPTURE` without exiftool; `NO_EXIFTOOL` warning
  from `check`).
- `irr_common/gates/firstseen.py`: Q6 (`NEAR_LIMIT_HOLD` for an `edited` row of unknown order).
- `irr_common/textnorm.py`: Q8 (parameter names read as values).
- `scripts/fetch.py`: Q13 (ClaimReview pictures in the page-picture queue).
- `irr_common/rundir.py`: Q5 (`write_output` refuses `board.json`, `.irr/`, and a path whose
  latest ledger line names another schema; exit 4), and the per-script refusals that it makes
  redundant kept or removed with a test either way.
- B-221: `scripts/dev/factchecker-review-domains.json` entries for Reuters and AP Fact Check name
  a review URL (one of M5-07's reviews of each publisher, from the M5-07 results in
  `docs/VALIDATION.md` or a fixture) and today's `checked` date.
- Docs: `docs/EVIDENCE-RULES.md` (sections 1, 4, 5, 8.1, 9, invariants), `docs/SCRIPT-CONTRACT.md`
  section 9, `docs/ARCHITECTURE.md` (the `RunDir` note; B-154's folder refusals stay per
  script), ADR-0028 status line.

## Interface

- New violations (exit 1 in `check`, refused at `evidence add` with exit 2):
  `OBSERVED_NOT_PICTURE` ("an observed item cites a picture: <file> is <type>"),
  `DETECTOR_MISMATCH` ("the result at <pointer> is <family>/<status>, not <family>/ok"),
  `READ_URL_UNRECORDED` ("the fetch item's <requested URL|hop n> was too long to record, so its
  echo cannot be checked").
- New warnings (exit 0): `NO_EXIFTOOL` (an intake record cited by any item whose
  `metadata.extractor` is not `exiftool`: "no C2PA_CAPTURE from a reading without exiftool;
  install exiftool and run intake.py again"), `SEVERAL_SUBJECTS` (a board written before Q3 with
  several subject files: the verdict is `UNVERIFIED` with the note `missing: one subject file
  per run; start a new run for each picture`), `WIDE_CLAIM` ("C<n> spans <days> days|a radius
  of <km> km; a verdict says little about it").
- `board.py init --subject` given twice: exit 2, "one picture or video per run".
- `RunDir.write_output`: `RefusedError` (exit 4) "refusing to replace <path>: it holds
  <schema>" / "refusing to write over board.json".

## Acceptance criteria

1. Q1: an `observed` item citing a JSON, text or HTML file in the run is refused at add time and
   is `OBSERVED_NOT_PICTURE` in `check` (a board edited by hand); one citing a subject copy, a
   keyframe PNG, a crop or a fetched image is accepted; `inferred` unchanged.
2. Q2: the strict xfail `test_conflict_escaped_by_citing_the_measurement_without_exiftool`
   passes as a normal test; a signed capture read with exiftool keeps `C2PA_CAPTURE`; `check`
   warns `NO_EXIFTOOL` for the Pillow-fallback record.
3. Q3: `init` with two `--subject` options is exit 2 and writes nothing; the strict xfail
   `test_conflict_escaped_in_a_two_file_subject` is rewritten to load a two-file board written by
   the earlier code (fixture) and gives `UNVERIFIED` with `SEVERAL_SUBJECTS`.
4. Q4: a `detector` item whose family differs from the cited plugin result's, or citing a
   `failed` result, is refused and is `DETECTOR_MISMATCH` in `check`; the same for an
   `irr.forensics/1` row of another method.
5. Q5: for every script that writes an output (a parametrised test over the scripts' `--out`),
   `--out board.json` and `--out <a recorded output of another schema>` are exit 4 and leave the
   file unchanged; a re-run onto its own schema's output still works where the script allowed it.
6. Q6: the strict xfail `test_a5_sibling_an_edited_row_of_unknown_order_holds_like_an_ai_copy`
   passes; an `edited` row dated before every copy still gives `LOCAL_EDIT`.
7. Q7: the strict xfail `test_a_url_too_long_to_record_hides_the_echo` passes in both its cases
   (requested URL, hop).
8. Q8: a quote that repeats 4 consecutive words of a query parameter name is refused as an echo;
   a page whose parameter names are ordinary (`id`, `utm_source`) is unaffected.
9. Q9: a time claim of 32 days and a place claim of radius 50,001 m warn `WIDE_CLAIM`; 31 days
   and 50,000 m do not; the verdict is unchanged.
10. Q11: a sun or weather item whose record names another value for its other claim is
    `CONTEXT_RULE` ("made for another value of C<n>").
11. Q12: a `detector` item of family `weather` citing anything but an `irr.weather/1` record is
    refused (`FAMILY_UNDECLARED`).
12. Q13: the Aos Fatos fixture's review picture is fetched as a page picture; the pinned test in
    `tests/test_factcheck_real_pages.py` is updated to the new behaviour; the per-call budget
    still holds.
13. `evidence-auditor` run on the change; every successful attack is a failing test or a stated
    gap recorded in EVIDENCE-RULES.
14. Every offline case in `cases/` still passes.

## Out of scope

The deferred items of ADR-0028 (M6-05); `SKILL.md` wording (M6-01); B-154 (folder refusals as a
`RunDir` rule).

## Decisions

## Outcome

## Follow-ups
