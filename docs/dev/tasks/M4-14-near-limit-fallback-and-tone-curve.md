# M4-14: `match.py` and board: fallback rows near a limit give no gate tags; the monotone tone curve

- Status: done
- Tags: none (decisions approved by the maintainer on 2026-11-12, M4-06 decisions A and B)
- Depends on: M4-06
- Read first: `docs/dev/validation/M4-06-validate-forensics-and-ai-signals.md` (tables 8 and 10,
  Follow-ups "B-106 not closed"), `docs/decisions/0023-provenance-rule-decisions-from-m3.md`
  (sections 4.1 and 4.3), `irr_common/align.py` (`compare`, `near_threshold`, `Variant`),
  `match.py`, `firstseen.py`, `irr_common/gates/` (match and firstseen predicates),
  `docs/EVIDENCE-RULES.md` (tags `NEAR_DUP`, `LOCAL_EDIT`, `EARLIER_COPY`, `ORIGIN_TRACED`)

## Goal

A copy whose class depends on the OpenCV build no longer decides a verdict on one platform and
not on the other, and copies of the same photo in another tone rendering are recognised. M4-06
found C1's BBC copy `crop` on Windows and `different` on Linux with `near_threshold` false on
both, because the flag is computed only on the comparison `compare` returns, not on the
tone-mapped comparison that decided (Windows: 29.69 dB, no region, 1.69 dB above the floor;
Linux: 30.38 dB, regions over 0.521 %, 0.02 points above the 0.5 % minimum, so `edited`, which
a fallback may not give). It also found that the monotone tone curve (B-134 (b)) recovers two
fact-check copies with no look-alike passing.

## Deliverables

- `irr_common/align.py`:
  - `Comparison` records the fallback that decided it (`fallback: None | "area" | "tone"`) and,
    for a returned plain comparison, whether a refused tone-mapped comparison came near a whole
    class (`fallback_near: bool`).
  - `near_threshold(geo, cmp)` is true also when (1) the class came through the tone fallback
    and its PSNR is within `NEAR_FALLBACK_DB` (2.0 dB) of the class floor, or a region is
    within `NEAR_REGION` of `MIN_REGION`; (2) the row has no pixel class but `fallback_near`
    holds: the refused toned comparison reached a whole class's PSNR with its flagged area
    within `NEAR_REGION` above `MIN_REGION`, or missed the floor by at most `NEAR_FALLBACK_DB`.
    Docstring says what the flag does and does not mean.
  - B-134 (b): the monotone tone curve becomes the rule (`TODAY.tone_curve = True`); the linear
    gain and offset stay shown. Variant (a) stays a measurement switch (I-015).
- `match.py`, `match_model.py`: `near_threshold` on every row (also `different`); summary and
  `--help` text.
- `firstseen.py`, its model: candidates carry `near_threshold` from the match record.
- Gate predicates: a candidate with `near_threshold: true` gives none of `NEAR_DUP`,
  `EARLIER_COPY`, `LOCAL_EDIT`, `ORIGIN_TRACED` (it is not the earliest copy); where a rule
  withholds a tag because of another candidate (B-138 conditions, an `edited` candidate
  archived earlier, a `NEAR_DUP` candidate archived at the same time), a flagged candidate
  still withholds it (safe direction).
- `docs/EVIDENCE-RULES.md` (the four tags), ADR-0023 amendment (sections 4.1, 4.3; approved
  2026-11-12), `docs/DATA-SOURCES.md` (build variance), `skills/is-it-really-real/SKILL.md` or
  its references if the report wording changes.
- Tests: the BBC pair's two outcomes reproduced with fixtures (a toned comparison with no region
  1.69 dB above the floor; one with regions just over 0.5 %), each flagged; gate tests for the
  four tags; the evidence-auditor's attacks as tests.
- Look-alike check of (b): at least 50 look-alike pairs (neighbouring time-lapse frames, burst
  shots, similar skies, fog, flat walls; public domain or CC0, collected locally under
  `validation-media/M4-14/`) all stay `different`; a few small CC0 pairs become committed test
  fixtures with their licence recorded.

## Acceptance criteria

1. With the M4-06 numbers as fixtures, a fallback class within 2.0 dB of its floor and a
   `different` row whose refused toned comparison was within the region margin are both
   `near_threshold: true`.
2. A flagged candidate gives no `NEAR_DUP`, `EARLIER_COPY`, `LOCAL_EDIT` or `ORIGIN_TRACED`, and
   a flagged candidate still withholds every tag it withheld before.
3. With the tone curve as the rule, the M4-06 step 8 rows keep their classes except C1's Getty
   and C3's Earth Observatory copies (`crop`), measured on the maintainer's machine with
   `scripts/dev/match_variants.py` and recorded in this spec.
4. No look-alike pair of the local set (at least 50) and no committed look-alike fixture
   reaches a pixel class.
5. `verify.sh` green; `reviewer` and `evidence-auditor` report nothing blocking. The PR changes
   `docs/EVIDENCE-RULES.md`, so it stays open for the maintainer.

## Out of scope

Variant (a) (stays parked, I-015); changing class floors; a deterministic feature path.

## Decisions

- **Diagnosis first (as decided).** The BBC copy's flip was not ORB's admission but the toned
  comparison itself: 29.69 dB with no region on Windows, 30.38 dB with two regions over 0.521 %
  on Linux (`edited`-sized, which a fallback may not give). With the tone curve, the C3 Earth
  Observatory copy had ORB support over 6 grid cells on Windows and 3 on Linux (`orb_supports`
  false). So no margin read on one platform predicts the other: every row the tone map decided,
  refused or nearly reached is flagged (`Comparison.fallback`, `Comparison.tone_near`), instead of
  the `NEAR_FALLBACK_DB` band the spec proposed (2.0 dB, either condition). "Nearly reached" is
  `_toned_near`: PSNR at most 1.5 dB below the floor and flagged blocks at most 0.7 %, both. The
  spec's `fallback_near` is named `tone_near`. The area-reduced fallback keeps the plain
  margins (no measured flip).
- **Flagged rows withhold, never give.** The firstseen predicates keep reading a flagged
  candidate's class where it withholds (`LOCAL_EDIT` after an earlier copy, `ORIGIN_TRACED`
  after an `edited` one); the earliest copy is still chosen among all candidates, and a flagged
  earliest copy gives no `ORIGIN_TRACED` or `ORIGIN_AI` (`ORIGIN_AI` added to the spec's four
  tags: "no gate tag from flagged rows"). Merge links are unchanged (they only reduce counting).
  A hash-only `near_duplicate` is flagged only when the tone map refused or nearly reached the
  pair (evidence-auditor: otherwise the refused pair gave `NEAR_DUP` where the accepted one gave
  none, and a further copy a stronger tag than a closer one).
- **The tone curve is not switched on (deviation from decision B, for the maintainer).** With it
  as the rule, 9 adversarial tests of M3-18 failed: a dodge over more than half the frame, a
  faint paste under it and a bright object in a sky blown out in a brighter copy become whole
  classes (the linear map's gain bound and fit refuse them). It also flips the C3 Earth
  Observatory copy between platforms, and under the B-106 rule every row it decides is flagged,
  so it could support no verdict. Kept as a measurement switch; confirmed by the maintainer on
  2026-11-13 (PR #110). The look-alike collection (AC4) was therefore not needed.
- Measured on the maintainer's machine with the M4-06 files (Windows; Linux in the container):
  C1 Getty 28.90 / 28.51 dB and C3 Earth Observatory 33.77 dB / not matched with the curve; the
  BBC copy 32.94 / 34.46 dB with the curve, 29.69 dB / `different` with the linear map.

## Outcome

`irr_common/align.py` marks every tone-map decision or refusal (`fallback`, `tone_near`) and
`near_threshold` covers them; `match.py` writes the flag on every compared row (on a hash-only
`near_duplicate` only after a tone-map refusal or near miss); `firstseen.py` copies it to its candidates and earliest copy; the `irr.match/1`
and `irr.firstseen/1` predicates give no tag from a flagged row. Docs: `docs/EVIDENCE-RULES.md`
("Rows near a limit"), ADR-0023 amendment of 2026-11-12, `docs/DATA-SOURCES.md`,
`docs/ARCHITECTURE.md`, I-015. Deviation: the tone curve stays a measurement switch (above).
AC3 and AC4 are replaced by that measurement.

## Follow-ups

- (M4-99) For `docs/VALIDATION.md`: the B-106 diagnosis numbers above.
- (decided 2026-11-13, done in this task) Evidence-auditor, formerly strict xfails in
  `tests/adversarial/test_board_m4_14_attacks.py`: the BBC copy is `crop` on Windows and
  `different` on Linux, flagged on both; as `crop` it is the earliest copy or an earlier
  near-duplicate and withholds `ORIGIN_TRACED` and `LOCAL_EDIT` from other candidates, as
  `different` `firstseen.py` does not date it and it withholds nothing. Option: date a flagged
  `different` row and let it withhold as the class it nearly reached. The maintainer chose it:
  `firstseen_model.flagged_different` and `may_be_earliest`, used by `firstseen.py` (dating, the
  earliest copy), the firstseen predicates (`LOCAL_EDIT`, B-138 a) and B-100's timeline check
  (`board_check._timeline_copies`).
- (decided 2026-11-13, done in this task; formerly the strict xfail
  `test_a_flagged_different_row_does_not_lift_a_conflict_tag`)
  Evidence-auditor on the 2026-11-13 rule: a flagged row that withholds also withholds the
  conflict tags `ORIGIN_AI` (it becomes the earliest copy before an AI-labelled one) and
  `LOCAL_EDIT` (an earlier flagged copy before an `edited` one). Both form conflict pairs with
  `C2PA_CAPTURE` and `ORIGIN_TRACED` (8.1 step 1), so a flagged row can lift a conflict that
  withheld every verdict, and `AUTHENTIC` can follow. Applies to flagged `crop` rows since M4-14
  too. Option (recommended): when a flagged row is the reason `ORIGIN_AI` or `LOCAL_EDIT` is
  withheld, the board withholds every verdict, as a conflict pair would.
  Implemented as the gate tag `NEAR_LIMIT_HOLD` (`gates/firstseen._held`: the tag appears when
  the flags are read as false or the flagged rows are left out), added to every conflict pair
  of `board_rules` on the AI or edit side.
- (decided 2026-11-13, done in this task) Second audit of the hold: (1) the two "what if"
  readings missed cases (an AI label on the flagged row itself, two flagged rows); the hold is
  now deliberately broad: any flagged row in the record, at an `edited` candidate without
  `LOCAL_EDIT` or at the earliest copy without `ORIGIN_AI` when any candidate carries an AI
  statement. (2) a held `ORIGIN_AI` let its origin corroborate `META_AI`; `board_rules`'
  `carriers_anywhere` now counts the hold.
- (backlog, auditor) An agent can avoid `ORIGIN_AI`, `LOCAL_EDIT` and the hold by not citing
  `/result/earliest` or the edited candidate (tags exist at cited pointers only; older than
  M4-14). Closing it needs a board rule over every timeline of the run, as B-100 does.
- (backlog, reviewer) The envelope records that a row is flagged, not why (a margin or the tone
  map): writing `fallback` and `tone_near` out would help audits.
- (fixed in this task, audit) `_check_earliest` now compares `near_threshold`; a hash class keeps
  the flag of a tone-refused pair.
- (any, I-015) A tone curve that keeps the M3-18 safeguards, and a build-independent ORB support
  check, before (b) is taken up again.
