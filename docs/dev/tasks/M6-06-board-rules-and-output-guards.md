# M6-06: Board rules and output guards of ADR-0028

- Status: done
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

- **Order of the new file rules.** `board_citations.check_citation` (Q1, Q4, Q12) runs after
  the origin rules at add time, so an item that also breaks an earlier rule keeps that rule's
  code; `check` reports every violation either way. The `report/` refusal runs right after the
  path is resolved.
- **Q1: what a picture is.** The first bytes name an image type (`irr_common/sniff.py`, the
  stdlib part of `media.py` moved out so `board.py` loads without Pillow): JPEG, PNG, GIF, WebP,
  TIFF, HEIF, AVIF. SVG and BMP are no pictures (as for intake). `report/` files are refused as
  `BOARD_OUTPUT_CITED` (the board's outputs; no new code).
- **Q1: tests that relied on `observed` items citing records** were moved to `inferred` (cap 2,
  origin `agent`; scores asserting `ln 3` now assert `ln 2`) or to a picture: about 60 tests in
  `tests/adversarial/` (m3_03, m3_04, m3_06, m3_09, m4_11, m4_13, m5_02, m5_03, m5_05, m5_08,
  gates_intake, gates_aigen_m4_04, board_gates, detectors_m4_05) and `tests/` (board_fetched_files,
  board_gates, board_detectors, board_invariants, board_cli_check_verdict, board_context_sun,
  board_timeline, board_traced_outputs, board_uncited_timelines); fake crops written as
  `b"\x89PNG "` got the full PNG signature; `scripts/dev/board_demo.py` writes its crop stand-in
  with a PNG signature (the walkthrough output is unchanged).
- **Q4: a detector item names one result.** A `detector` item citing an `irr.detectors/1` or
  `irr.forensics/1` record must point at one result or inside it; no pointer, `/result`,
  `/result/subject` are `DETECTOR_MISMATCH`. A copy of a record saved as `.txt` can take no
  pointer, so it can no longer be cited as `detector`. A map is named by method key
  (`<sha8>-<method>.png` as `forensics.py` writes it, or `<method>.png`); a failed or
  not-applicable method is refused like a failed plugin.
- **Q2/Q3: one reader.** `board_timeline.run_timeline_tags` reads the latest output of every
  `irr.firstseen/1`, `irr.intake/1` and `irr.aigen/1` path; `TimelineError.output_schema` names
  the schema in the predicate-error note. `C2PA_AI_EDIT` joins `UNCITED_CONFLICT_TAGS` but forms
  no pair. The `AUTHENTIC` hold for `C2PA_AI_EDIT` also covers a cited item showing it (of any
  kind, target or direction), not only an uncited record: on a one-file board a capture and a
  signed AI edit cannot both come from one record, so this changes nothing there and closes the
  weak-citation route. Test fixtures that wrote a stand-in intake record (`{"files": []}`) now
  write a valid one (`tests/test_gates_intake.write_plain_intake`): a stand-in is a predicate
  error under the rule.
- **Q2: `NO_EXIFTOOL` scope.** The warning names an item citing an intake record at
  `/result/files/<i>` read without exiftool, or citing an envelope holding any such record at
  another pointer; only items whose `C2PA_CAPTURE` is shown are in `no_exiftool`
  (`check --json`).
- **Q5: per-script refusals kept.** `intake.py`, `context.py`, `factcheck.py` and `board.py
  verdict` still refuse `board.json` (and `factcheck.py` another schema's output) before any
  network or pixel work; `RunDir.check_replace` is the guard every script shares
  (`tests/test_output_guard.py` covers each script, the CLI where it is offline, the run
  functions for `fetch.py` and `firstseen.py`). Tests that simulated an overwrite now use
  `tests/conftest.replace_test_output` (the state a run written before the guard can hold).
- **Q6: unknown order.** An `edited` row (not a page picture) without `LOCAL_EDIT` shows
  `NEAR_LIMIT_HOLD` when its own lookup failed, or no copy is dated before it while a copy has
  the same second or a failed lookup. Lookups that found no capture (`none`) hold nothing.
- **Q7: the final URL too.** A `read` quote is refused when the requested URL, a hop or the
  final URL is recorded as `(URL too long)` (`outputs.UNRECORDED_URL`); the message names the
  hop by its position in the sorted hops of the fetched file.
- **Q8: names read as values**, as the decision says, after the audit found a request split
  over two names (`?the+photo=1&shows+the+flood=2`) that a narrower reading let through; cost:
  a quote holding a long parameter name as words (`utm source`) is refused.
- **Q9:** the width is shown as `C<n> spans <days> days` or `C<n> spans a radius of <km> km`
  (`:g` formatting); a name-only place claim never warns.
- **Q11:** item rules receive the board's claims by ID (`ItemView.claims`); a record whose other
  claim is not on the board reads "made for another value of C<n>: no such claim on the board".
- **Q13: budget.** Named pictures are queued after the page's own pictures, at most `k - 1` of
  them, their request slots kept at the end of the page's `2k`; the own pictures stop at `k`
  minus the number of named ones, so a page keeps at most `k` pictures (ADR-0020) and `k = 1`
  keeps the own one. Strictly "after every own picture" never reached the named picture on the
  real Aos Fatos page (13 own pictures), the case the maintainer decided for. A named picture has
  `page_image_index` null (it is no position of `image_urls`); `fetch.py` applies the size floor
  to it, `match.py` counts it as a page picture, and the row carries `named_by` and
  `claim_review_index`. `firstseen.py` does not copy them, so B-139's page-picture exception to
  `LOCAL_EDIT` did not cover a named picture: approved by the maintainer as B-224 option (a),
  `firstseen.py` copies `named_by` and `LOCAL_EDIT` and the Q6 hold exclude it.
- **B-221:** the review URLs are those M5-07 opened (archived runbook
  `git show dfc0cee:docs/dev/validation/M5-07-validate-context-and-factchecks.md`, section 2.1
  results); `data/factcheckers.json` is unchanged (its domains do not depend on the URL).

## Outcome

The maintainer reviewed every deviation and open question on 2026-11-20 and approved the
recommendations (ADR-0028 "Implementation decisions"): B-224 (a) is implemented here, the
strict intake rule is task M6-09, the `report/` guard backlog B-225.

Implemented every question of ADR-0028 except Q10 (M6-01, M6-02) and B-221; the four strict
xfails of B-067, B-068, B-196 and B-199 pass as normal tests. Full `verify.sh` green.

- `reviewer`: changes required; fixed: named review pictures kept inside the `K` pictures of
  ADR-0020 (at most `K - 1`, after the own pictures), `fetch.py --help` and docstring say what
  a named picture does not mean, the `LOCAL_EDIT` gap of named pictures closed (B-224 (a),
  decided by the maintainer), the run-directory layout of masks, `evidence add --help` lists the new refusals, the
  `OBSERVED_NOT_PICTURE` hint no longer names `crop.py`, guard 5 tested on its own. Not done
  (follow-ups or PR notes): per-call limits untested for named pictures; `report/verdict.json`
  outside the output guard; the `C2PA_AI_EDIT` hold covers cited items too (beyond "uncited");
  boards citing records as `observed` fail `check` after the update.
- `evidence-auditor`: 6 attacks succeeded, in `tests/adversarial/test_board_m6_06_attacks.py`.
  Fixed: a subject file no latest intake output measures, alone or hidden by a narrower intake
  re-run onto the record of both (a predicate error, EVIDENCE-RULES 8.1); a narrower `aigen.py`
  run onto another file's record (`RunDir.check_rerun` refuses a replacement that drops a
  subject input); an echo split over two parameter names (names now read as values, as Q8 (a)
  says). Stated gap with a strict xfail: a byte copy of a forensic map outside
  `forensics/maps/` escapes the map rule (EVIDENCE-RULES section 5, step 4; detector cap still
  binds). Stated gaps without tests (EVIDENCE-RULES section 4, SCRIPT-CONTRACT section 9): a
  copy of `report/evidence.jpg` elsewhere, a text with an image signature, `report/verdict.json`
  writable by a script, the first-bytes read of a large picture.

## Follow-ups

- `RunDir.check_replace` does not protect `report/` outputs: backlog B-225 (by M6-02).
- Intake on every board, without the M6-06 condition: new task M6-09.
- A test that named pictures respect the per-call limits (200 requests, 200 MiB): the loop
  enforces them as for own pictures, untested for named ones. - by: any
