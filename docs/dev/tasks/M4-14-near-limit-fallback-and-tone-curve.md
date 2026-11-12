# M4-14: `match.py` and board: fallback rows near a limit give no gate tags; the monotone tone curve

- Status: ready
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

## Outcome

## Follow-ups
