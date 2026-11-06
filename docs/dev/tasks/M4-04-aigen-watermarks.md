# M4-04: `aigen.py`: open generator watermarks (`WATERMARK_AI`)

- Status: ready
- Tags: none
- Depends on: M4-07, M4-01 (shared picture list and `open_image_stored`)
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md` (sections 1, 2, 6, 8),
  `docs/decisions/0013-c2pa-and-metadata-gates.md` (sections 7-8), `irr_common/gates/intake.py`
  (predicate model: record validation, subject input check, rules hash), `docs/TESTING.md`
  ("Gate predicates in tests"), `docs/DATA-SOURCES.md` (watermark sources, M4-00)

## Goal

`aigen.py` writes one `irr.aigen/1` record per subject that checks each picture for the open
`dwtDct` watermarks that public generators' reference code embeds (Stable Diffusion v1, SDXL
through Diffusers, FLUX), with the decoded bits and their distance to each known payload. A
match is the gate tag `WATERMARK_AI`, which counts like `META_AI` (M4-07). Detector plugin
results (M4-05) go to a separate `irr.detectors/1` envelope, so no plugin score can be cited
under this schema's `computed` family `watermark` (ADR-0021 sections 1-2).

## Deliverables

- `scripts/aigen.py` (PEP 723 header as `forensics.py`), `irr_common/aigen_model.py` (pydantic
  only; the predicate loads it), `irr_common/watermark.py` (numpy and OpenCV: the decoder only).
  The port of the encoder used by tests lives in `tests/` (`tests/watermark_encoder.py`), never
  in the skill folder.
- `skills/is-it-really-real/data/ai-watermarks.json` (`irr.ai-watermarks/1`): one rule per
  payload with `id`, `generator`, `method` (`dwtDct`), `payload` (bit string, MSB first),
  `max_bit_errors`, `source` (URL and the date it was read), and the licence of the source code;
  `data/README.md` row.
- `irr_common/gates/aigen.py`: `register_origin(SCHEMA, "subject")`, `register_families(SCHEMA,
  ("watermark",))`, no detector families, predicate.
- Reference fixtures `tests/fixtures/watermarks/` (synthetic seeded pictures of 256-512 px,
  each payload embedded by `invisible-watermark` 0.2.0, plus a JPEG quality-90 copy of each) and
  the recording script `tests/fixtures/watermarks/record.py`, run once in a separate virtual
  environment (`invisible-watermark==0.2.0` installed with `--no-deps`, plus `PyWavelets` and
  `opencv-python-headless`). The package's `__init__.py` imports `rivaGan.py`, which imports
  `torch` at module level, so the script loads `imwatermark/maxDct.py` by file path
  (`importlib.util.spec_from_file_location`) instead of importing the package. The README states
  the command, versions and date. Under 1 MiB in total.
- `docs/ARCHITECTURE.md` (inventory row, run directory `aigen/`, code layout),
  `docs/DATA-SOURCES.md` (the sources, already listed by M4-00; versions confirmed).
- Tests `tests/test_aigen.py`, `tests/test_irr_common_watermark.py`, `tests/test_gates_aigen.py`.

## Interface

```
aigen.py --run DIR [--file input/NAME] [--out PATH]
```

Inputs, intake and keyframe handling, `--out` rules and exit codes as `forensics.py` (M4-01);
output `aigen/aigen-<sha8>.json`.

Decoder (port of `imwatermark.maxDct.EmbedMaxDct.decode`, `scales = [0, 36, 36]`, block 4):
1. Stored pixels as BGR `uint8`; `cv2.cvtColor(..., COLOR_BGR2YUV)`; crop to multiples of 4.
2. For channel 1 only (the reference loop runs over channels 0 and 1 and skips scale 0):
   one-level Haar `LL = (a + b + c + d) / 2` over 2x2 pixel blocks (`pywt.dwt2(..., "haar")`'s
   approximation band), as float64.
3. 4x4 blocks of `LL` in row-major order; block `n` votes for bit `n % L` (`L` the payload
   length): the coefficient of largest magnitude among the 15 after the first,
   `1 if abs(v) % 36 > 18 else 0`.
4. Bit `k` is 1 when the mean of its votes times 255 is above 127.
5. `bit_errors` = Hamming distance to the payload; `matched` when `bit_errors <=
   max_bit_errors`.

A picture whose `LL` holds fewer than `8 * L` blocks for a rule gives that rule
`not_applicable` (`too small`).

Result (`AigenResult`):

```json
{
  "subject": {"path": "input/x.png", "sha256": "..."},
  "pictures": [
    {"path": "input/x.png", "sha256": "...", "keyframe": null, "width": 1024, "height": 1024,
     "watermarks": [
       {"rule": "sdxl-diffusers", "generator": "Stable Diffusion XL (Diffusers)", "status": "ok",
        "bits": 48, "decoded": "b3ec907bb19e", "bit_errors": 0, "max_bit_errors": 2, "matched": true}
     ]}
  ],
  "tools": {"numpy": "...", "opencv": "4.14.0", "pillow": "...",
            "watermark_rules_sha256": "..."}
}
```

`decoded` is hex of the bits, left-padded to whole nibbles. Watermarks are listed in rule-id
order.

Predicate (`irr.aigen/1`): at `/result/pictures/<i>/watermarks/<j>` only, after validating the
whole record with `AigenResult` (a malformed record is a predicate error): `WATERMARK_AI` when
`status` is `ok` and `matched` is true, the picture's subject (or the keyframe's subject) is a
subject input of the envelope, and `tools.watermark_rules_sha256` equals the installed table's;
nothing at any other pointer.

## Acceptance criteria

1. Each reference PNG decodes to its own payload with 0 bit errors and matches only its rule.
2. Each reference JPEG (quality 90): the bit errors are recorded in "Decisions"; the test
   asserts the recorded value, and whether it matches follows from the table (a provisional
   `max_bit_errors` that misses them is a finding for M4-06, not a reason to raise it here).
3. The port's encoder (test helper) and the reference encoder give the same decoded bits on
   the reference pictures (parity of the port, both directions).
4. Unwatermarked seeded pictures and every other image fixture of the suite: no match; the
   test records the smallest `bit_errors` seen per rule.
5. A picture of 64x64 px: every rule `not_applicable`.
6. Predicate: matched -> `WATERMARK_AI`; unmatched, `not_applicable`, other pointers, another
   rules hash -> none; a malformed record -> predicate error; the record not naming the subject
   -> none.
7. End to end (offline): a watermarked PNG subject, `computed` item family `watermark` for
   `H:ai_generated` alone -> `UNVERIFIED`; plus a `read` item from a fetched page of another
   domain -> `AI_GENERATED`; plus an `irr.test/1` item tagged `ORIGIN_TRACED` -> `CONFLICT`.
8. Changing `ai-watermarks.json` under a board gives `GATES_CHANGED` (no tags from a record
   with another hash).
9. Determinism; `board.py` imports no numpy, OpenCV or Pillow through `gates/aigen.py`.
10. `--help` and the summary: "no watermark found says nothing about whether the picture is
    real: recompression, resizing and most generators leave none".
11. `evidence-auditor` run (a new gate tag).

## Out of scope

Detector plugins (M4-05), learned watermarks (TrustMark, Stable Signature, SynthID; I-013),
re-reading intake metadata.

## Decisions

- To check during implementation: whether older Diffusers SDXL releases called the encoder on
  RGB arrays without the RGB-to-BGR flip the current `watermark.py` does (the payload would then
  be found only with red and blue swapped). If so, the decoder also reads the picture with the
  two channels swapped and the record says which order matched.

## Outcome

## Follow-ups
