# M6-03: `evidence.py` evidence image

- Status: ready
- Tags: none
- Depends on: M6-00, M6-07
- Read first: `docs/decisions/0027-agent-procedure-report-and-evidence-image.md` section 4;
  `docs/SCRIPT-CONTRACT.md`; `docs/ARCHITECTURE.md` (run directory, side files);
  `skills/is-it-really-real/scripts/board.py` (`verdict_inputs`, `cmd_verdict`),
  `irr_common/board_check.py`, `irr_common/board_rules.py` (`VerdictReport`),
  `irr_common/match_model.py`, `irr_common/firstseen_model.py`, `irr_common/forensics_model.py`
  (regions, maps, `copy_move` pairs), `irr_common/crop_model.py` (M6-07), `irr_common/media.py`

## Goal

A person sees in one picture what the verdict rests on: the subject next to its earliest copy,
an edit's difference mask, the copies on a timeline against the claimed time, the forensic
regions labelled as not decisive, and the crops the agent looked at. The image draws only what
the board cites, from the files, never from agent text.

## Deliverables

- `skills/is-it-really-real/scripts/evidence.py` (PEP 723; Pillow, pydantic, tldextract for the
  domain labels), model `irr_common/evidence_model.py` (`irr.evidence/1`, pydantic only), drawing
  in `irr_common/evidence_draw.py` (Pillow).
- `irr.evidence/1` registered as a board-output schema next to `irr.verdict/1` (never citable:
  `BOARD_OUTPUT_CITED`), with the test of that.
- Tests `tests/test_evidence_image.py` on boards built from the synthetic fixtures and the
  existing provenance and forensics test helpers.
- Docs: `docs/ARCHITECTURE.md` (inventory: `done`; `report/evidence.json`), `docs/EVIDENCE-RULES.md`
  section 4 (the list of board outputs gains `irr.evidence/1`: a one-line change, the PR waits for
  the maintainer).

## Interface

```
evidence.py --run RUN [--out PATH]
```

- `--out` names the JSON record (default `report/evidence.json`); the picture is written next to
  it with the same stem and `.jpg`. An `--out` outside `report/` is exit 4.

- Reads `report/verdict.json` and requires it current exactly as `report.py` does (ADR-0027
  section 3; the shared function lives in `irr_common/report_inputs.py`, written here and reused
  by M6-02): missing or stale is exit 1 "run board.py verdict first", nothing written.
- Panels, in this order, each only when the board cites its material:
  1. **Subject and earliest copy**: the subject's picture (a cited match row's keyframe for a
     video) and the picture of the copy that decides: the candidate a deciding `EARLIER_COPY`
     (or `ORIGIN_TRACED`, `ORIGIN_AI`) item cites, else the earliest `NEAR_DUP`-class candidate
     of the cited timeline (`result.earliest` covers whole-subject copies only and is None on a
     tie, so it is the fallback, not the rule), each scaled to fit 760x560, labelled with the archived date
     (UTC, `YYYY-MM-DD`), the domain, and the match class; without an earliest copy, the
     subject alone with "no earlier copy cited".
  2. **Edit mask**: for each cited `edited` row (at most 2), the copy with its difference mask
     (`match/diffs/<sha8>.png`) in red at 50 % and the regions outlined.
  3. **Timeline**: every `NEAR_DUP`-class candidate of the cited timelines as a dot on a date axis
     (labelled with domain and class), the time claims' intervals shaded, the B-100 copies marked
     "archived before C<n>"; at most 20 dots (the earliest 20; "+<n> more" otherwise).
  4. **Forensic regions**: for each cited `detector` item on `irr.forensics/1` (at most 4), the
     method's map next to the analysed picture with its top regions boxed; `copy_move` boxes grown
     on every side by the descriptor radius (`irr.forensics/1` records no keypoint sizes, so the
     margin is a constant `COPY_MOVE_BOX_MARGIN_PX` exported from `irr_common/forensics.py`, set
     from M4-03's measurement: 101x102 px boxes for a 120 px block, so about 9 px), both members
     of a pair joined by a line (B-168); the label
     "<method>: detector, not decisive".
  5. **Crops**: each crop cited by an `observed` item or a `computed` sun item (at most 6), with
     its box drawn on a small copy of its source, labelled "E<n>: looked here".
- Canvas 1600 px wide, white background, panels stacked with 16 px gaps; text in Pillow's bitmap
  font (`ImageFont.load_default_imagefont()`), ASCII only (other characters `?`; domains in their
  punycode form); every label from a file field, never from `why`, quotes or claim text. JPEG,
  quality 90, no metadata, written to the side file `report/evidence.jpg`; the record
  `report/evidence.json` lists each panel (`kind`, the evidence IDs, the files drawn with their
  sha256 and the box on the canvas) and has as `inputs` `verdict.json` and every drawn file.
- No panel: exit 1 "nothing the board cites can be drawn", nothing written.
- Stdout: one line per panel, then the hint "The image shows what the board cites; it is not
  evidence itself."

## Acceptance criteria

1. An `OUT_OF_CONTEXT` board (the offline case `ooc-0001` kept with `run_case.py --keep`) gives
   panels 1 and 3; panel 1 shows the subject and the earliest copy's picture (pixels sampled at
   the panel's recorded boxes match the scaled sources), the label holds the archived date and
   domain.
2. A board citing an `edited` row draws panel 2 with the mask's pixels red inside the recorded
   box.
3. A board citing `copy_move` and `ela` items draws panel 4 with "detector, not decisive" and the
   `copy_move` box grown by `COPY_MOVE_BOX_MARGIN_PX` on every side (B-168; geometric test on the
   recorded boxes); on the M4-03 fixture the grown box covers the copied 120 px block.
4. A board citing a crop draws panel 5 with the box at the crop's recorded place.
5. A stale or missing `verdict.json` is exit 1; a board with no drawable citation is exit 1;
   neither writes a file.
6. No agent text reaches the image: a board whose `why`, quotes and claim texts hold a marker
   string gives the same pixels as one without (pixel equality).
7. Two runs give an identical `result` and identical JPEG bytes on one platform; tests compare
   the record and decoded pixels with a tolerance, not bytes across platforms.
8. `irr.evidence/1` cannot be cited (`BOARD_OUTPUT_CITED`).
9. Script-contract tests pass.

## Out of scope

Any new evidence or judgement; video playback strips; maps of places (no geocoding, ADR-0026);
the report (M6-02).

## Decisions

## Outcome

## Follow-ups
