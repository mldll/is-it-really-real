# M6-06: Board rules and output guards of ADR-0028

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md` and `docs/SCRIPT-CONTRACT.md`: the PR waits for
  the maintainer)
- Depends on: M6-00 (ADR-0028 accepted by the maintainer on 2026-11-20)
- Read first: `docs/decisions/0028-rule-decisions-carried-into-m6.md`; `docs/EVIDENCE-RULES.md`
  sections 1, 3, 4, 5, 7, 8.1, 9 and 10; `docs/SCRIPT-CONTRACT.md` section 9;
  `skills/is-it-really-real/scripts/irr_common/board_evidence.py`, `board_check.py`,
  `gates/intake.py`, `gates/firstseen.py`, `gates/context.py`, `rundir.py`, `textnorm.py`,
  `scripts/fetch.py` (page-picture queue); the strict xfails named in ADR-0028

## Goal

The board and the run directory implement the maintainer's answers to ADR-0028: the gaps where a
verdict can be higher than the rules intend are closed, every script shares one guard against
replacing the board or another schema's output, a subject of several files is covered by every
rule (Q3 (b)), and a fact-check review counts through the picture its markup names, under every
guard of ADR-0026 section 6 (Q13 (a)). The text follows ADR-0028 "Decision".

## Deliverables

- `irr_common/board_evidence.py`, `board_check.py`: Q1 (`OBSERVED_NOT_PICTURE`), Q4
  (`DETECTOR_MISMATCH` for `irr.detectors/1` and `irr.forensics/1`), Q7 (`READ_URL_UNRECORDED`),
  Q9 (`WIDE_CLAIM` warning), Q11 (both claim values in `CONTEXT_RULE`), Q12 (`weather` a bound
  family).
- `irr_common/board_rules.py`, `board_check.py`, a reader of every latest `irr.intake/1` and
  `irr.aigen/1` output of the run (like `board_timeline.py`): Q2 (b) and Q3 (b): the conflict-side
  intake and watermark tags of every subject file, cited or not, in the conflict check; an uncited
  `C2PA_AI_EDIT` of any subject file withholds `AUTHENTIC`; unreadable records are predicate errors.
- `scripts/match.py`, `irr_common/match_model.py`: Q3 (b): masks named
  `match/diffs/<subject sha8>-<candidate sha8>.png`.
- `irr_common/gates/intake.py`, `board_rules.py`, `board_check.py`: Q2 (a `C2PA_CAPTURE` from a
  record without exiftool counts in the conflict check only and satisfies no gate, with the
  `missing:` note; `NO_EXIFTOOL` warning; the conflict check also reads every traced intake
  record of the subject, cited or not).
- `board.py evidence add`, `board_check.py`: no item of any kind may cite a file under `report/`
  (ADR-0028 Q1).
- `irr_common/gates/firstseen.py`: Q6 (`NEAR_LIMIT_HOLD` for an `edited` row of unknown order).
- `irr_common/textnorm.py`: Q8 (parameter names read as values).
- `scripts/fetch.py`, `irr_common/fetch_model.py`, `irr_common/gates/match.py`: Q13 (a):
  ClaimReview pictures in the page-picture queue with basis `listed`, `named_by: claim_review` and
  the index of the naming ClaimReview; `FACTCHECK_MATCH` on such a row reads that review's rating
  only; a written response for
  the Aos Fatos review picture (`REAL_AOSFATOS_REVIEW_IMAGE`, marked as written: the picture was
  never recorded); ADR-0026 section 6 amended.
- `irr_common/rundir.py`: Q5 (`write_output` refuses `board.json`, `.irr/`, and a path whose
  latest ledger line names another schema; exit 4), and the per-script refusals that it makes
  redundant kept or removed with a test either way.
- B-221: `scripts/dev/factchecker-review-domains.json` entries for Reuters and AP Fact Check name
  a review URL (one of M5-07's reviews of each publisher, from the M5-07 results in
  `docs/VALIDATION.md` or a fixture) and today's `checked` date.
- Docs: `docs/EVIDENCE-RULES.md` (sections 1, 4, 5, 7 (the `C2PA_CAPTURE` row for Q2, the
  `NEAR_LIMIT_HOLD` row for Q6), 8.0, 8.1 (every subject file in the conflict check), 8.3 (the `C2PA_AI_EDIT`
  hold), 9, invariants),
  `docs/SCRIPT-CONTRACT.md` section 9, ADR-0026 section 6 (Q13), `docs/ARCHITECTURE.md` (the `RunDir` note; B-154's folder refusals stay per
  script), ADR-0028 status line.

## Interface

- New violations (exit 1 in `check`, refused at `evidence add` with exit 2):
  `OBSERVED_NOT_PICTURE` ("an observed item cites a picture: <file> is <type>"),
  `DETECTOR_MISMATCH` ("the result at <pointer> is <family>/<status>, not <family>/ok"),
  `READ_URL_UNRECORDED` ("the fetch item's <requested URL|hop n> was too long to record, so its
  echo cannot be checked").
- New warnings (exit 0): `NO_EXIFTOOL` (an intake record cited by any item whose
  `metadata.extractor` is not `exiftool`: "no C2PA_CAPTURE from a reading without exiftool;
  install exiftool and run intake.py again"), `WIDE_CLAIM` ("C<n> spans <days> days|a radius
  of <km> km; a verdict says little about it").
- `RunDir.write_output`: `RefusedError` (exit 4) "refusing to replace <path>: it holds
  <schema>" / "refusing to write over board.json".

## Acceptance criteria

1. Q1: an `observed` item citing a JSON, text or HTML file or a video in the run is refused at add
   time and is `OBSERVED_NOT_PICTURE` in `check` (a board edited by hand); one citing a subject
   picture, a keyframe PNG, a crop or a fetched image is accepted; an item of any kind citing
   `report/evidence.jpg` is refused; `inferred` unchanged; the tests that relied on an `observed`
   item citing an envelope (`test_copied_renamed_or_edited_intake_gives_no_tags` and others the
   run finds) are updated to another kind or listed in "Decisions".
2. Q2: the strict xfail `test_conflict_escaped_by_citing_the_measurement_without_exiftool`
   passes as a normal test (its tag assertion still holds: the tag stays stored, it only counts
   for the conflict check); a fallback record that shows both `C2PA_CAPTURE` and `META_AI` still
   gives `CONFLICT`, never `META_AI` alone (a new test); a capture read with exiftool keeps
   `AUTHENTIC`; citing only the fallback record while an exiftool record of the subject shows
   `META_AI` gives `CONFLICT`; `check` warns `NO_EXIFTOOL`.
3. Q3 (b): the strict xfail `test_conflict_escaped_in_a_two_file_subject` passes as a normal test
   (a capture of one file, an AI declaration in the other's record: `CONFLICT`); a capture of one
   file and an uncited `WATERMARK_AI` of the other: `CONFLICT`; an uncited `C2PA_AI_EDIT` of the
   other: `UNVERIFIED` with the `missing:` note; two `match.py` runs for two subject files leave
   both masks; existing two-subject tests still pass; a one-file board is unchanged.
4. Q4: a `detector` item whose family differs from the cited plugin result's, or citing a
   `failed` result, is refused and is `DETECTOR_MISMATCH` in `check`; the same for an
   `irr.forensics/1` row of another method (method keys mapped to family names, `copy_move` →
   `copy-move`, `jpeg_dq` → `jpeg-dq`) and for a map PNG under `forensics/maps/` named by another
   method.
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
12. Q13 (a): the Aos Fatos fixture's review picture is fetched as a page picture (basis `listed`,
    `named_by: claim_review`); the pinned test in `tests/test_factcheck_real_pages.py` is updated;
    the per-call budget still holds. `FACTCHECK_MATCH` holds on a named-picture row that meets
    every guard, and each guard has its own failing test on a named-picture row: (1) a publisher
    not in `data/factcheckers.json`; (2) a rating of each excluding class (`altered`,
    `ai_generated`, `satire`, `mixed`, `true`, `ambiguous`) and an unclassified rating; (3) a row
    `different`, and a `NEAR_DUP` row with `near_threshold` true; (4) an item for a `source` or
    `other` claim (listed `not counted:`); (5) a page with two ClaimReviews where the named
    picture's review is rated `true` and the other `false_context` (no tag).
13. `evidence-auditor` run on the change; every successful attack is a failing test or a stated
    gap recorded in EVIDENCE-RULES.
14. Every offline case in `cases/` still passes.

## Out of scope

The deferred items of ADR-0028 (M6-05); `SKILL.md` wording (M6-01); B-154 (folder refusals as a
`RunDir` rule).

## Decisions

## Outcome

## Follow-ups
