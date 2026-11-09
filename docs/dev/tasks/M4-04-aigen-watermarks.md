# M4-04: `aigen.py`: open generator watermarks (`WATERMARK_AI`)

- Status: done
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

- **Channel order (checked).** Diffusers 0.19.0-0.27.x called the encoder on the RGB array
  without the RGB-to-BGR flip; 0.28.0 and later flip it, as the current `watermark.py` does. So
  pictures from those releases carry the SDXL payload only with red and blue swapped. The
  decoder reads each picture in both orders (one vote pass each) and keeps, per rule, the order
  with fewer bit errors, `bgr` on a tie; `WatermarkCheck.order` records it. The predicate does
  not look at `order`.
- **Port details.** The decoder computes the Haar approximation band exactly as PyWavelets does
  (along rows, then columns, `sqrt(1/2)` weights), so the votes are bit-identical, not just close
  to `(a+b+c+d)/2`. The test-only encoder copies the reference's quirks: the U channel is written
  back through numpy's float-to-uint8 cast, and the inverse transform receives the horizontal and
  vertical detail bands swapped (`pywt.idwt2((ca1, (v1, h1, d1)))`).
- **Seeded pictures need texture.** A block votes with its largest approximation value. On
  smooth content, moving that value can make a neighbour the largest, so the scheme loses bits
  on smooth pictures (the port and, by construction, the reference). `seeded_picture` adds
  Gaussian texture (sigma 30 grey levels) to gradients and soft shapes. Fixture pictures are the
  smallest sizes whose port-encoded PNG decodes with 0 bit errors: SD v1 384x384 (seed 7; seeds
  1-6 lose 2-9 bits at 336-384 px), SDXL 256x256 (seed 1), FLUX 256x256 (seed 1). Less texture
  (8-20) loses SD v1 bits at every seed tried.
- **Size budget (maintainer, 2026-11-09).** The textured pictures that decode exactly do not
  compress, so the fixtures take 1,122,911 bytes (1.07 MiB). The maintainer raised the budget to
  1.25 MiB. `sdxl-diffusers-rgb.png` stays in the set.
- **Reference recording (2026-11-09, the maintainer's approval).** `record.py` ran with
  `invisible-watermark` 0.2.0 (wheel sha256 `644311be...2d992f8b`, `maxDct.py` read before
  running: numpy, OpenCV and PyWavelets only), PyWavelets 1.8.0, OpenCV 4.14.0, numpy 2.5.4 and
  Pillow 13.0.0, in a separate virtual environment. The port's encoder gives the same pixels as
  the reference for all three pictures (`port_equals_reference`), and every PNG decodes with 0 bit
  errors (AC1, AC3).
- **AC2, JPEG quality 90 (recorded).** The reference JPEGs decode with 81/136 (SD v1), 30/48
  (SDXL) and 27/46 (FLUX) bit errors. That is chance level: JPEG at q90 removes the `dwtDct`
  payload, so no JPEG copy matches. `max_bit_errors` stays provisional (M4-06).
- **Float input (recorded, for M4-06).** Encoded from float32 arrays, as Diffusers and the FLUX
  reference code do, then rounded to 8 bits, the 256 px pictures decode with 7/48 (SDXL) and
  5/46 (FLUX) bit errors, above the limit 2. Real SDXL and FLUX outputs can therefore miss a
  match at the provisional limits; M4-06 measures them on real pictures before setting
  `max_bit_errors`.
- **AC4, smallest bit errors on unwatermarked pictures** (seeds 1-8 at 320x288 and 512x512,
  texture 2 and 30, both channel orders, plus every image fixture of the suite): flux 15, sd-v1
  55, sdxl-diffusers 13. All are far above the limits (2, 4, 2).
- **Too small** is per rule: a picture with fewer than `8 * L` blocks of `LL` gives
  `not_applicable` for that rule only (a 256 px picture: SDXL and FLUX checked, SD v1 not).
- **`irr_common/pictures.py`** holds the subject-picture helpers (`choose_subject`,
  `intake_record`, `subject_pictures`) with the same rules as `forensics.py`. They are copied,
  not moved, so as not to touch `forensics.py` in this task (follow-up).
- **Evidence-auditor (AC11).** Five forged-record attacks gave `WATERMARK_AI` (a keyframe label
  on another file; `matched` against the numbers; `ok` without decoded bits; a wider limit or
  an unknown rule; `decoded` far from the payload). They are fixed: the model ties `matched` to
  `bit_errors <= max_bit_errors` and requires decoded data for `ok`, and the predicate recomputes
  the distance from the installed table and accepts only keyframes in
  `intake/keyframes/<subject sha8>/` with their `keyframes.json` among the inputs. The tests are in
  `tests/adversarial/test_gates_aigen_m4_04_attacks.py`. Its question, whether an unmatched check
  may support `H:authentic`, became B-157 [ARCH]. The maintainer decided it on 2026-11-09: an item
  of family `watermark` (any kind) only supports `H:ai_generated` (`DETECTOR_TARGET`,
  EVIDENCE-RULES section 4 and I17; `board_gates.detector_targets`). A second auditor pass found
  that `observed` and `inferred` items citing the record without the family got past it, so the
  rule also covers any item citing `irr.aigen/1`. A side effect: an `observed` item naming the
  family `watermark` for a visible stock-agency watermark is refused for a claim; the agent
  records it without that family.
- **Float input (reviewer finding, for M4-06).** Diffusers (SDXL) and the FLUX reference code
  pass float32 arrays of 0-255 to the encoder. For float input OpenCV's `COLOR_BGR2YUV` uses a
  U offset of 0.5 instead of 128, and nothing is truncated, so a real output saved as 8-bit
  pixels decodes with some errors. A port simulation at 512 px gave 0, 0 and 4 bit errors (SDXL)
  and 2, 1 and 2 (FLUX). The uint8 path gave 0 in every case. `record.py` records the reference
  decoder's bits for a float32 encode of both rules (`"input": "float32"` entries). Real outputs
  can therefore exceed `max_bit_errors` 2; M4-06 measures this on real pictures.
- **Both channel orders for every rule.** The second reading is needed only for SDXL from
  Diffusers 0.19-0.27, but it is applied to all rules for simplicity. On random bits, a chance
  match at limit 2 of 48 bits is about 1176 / 2^48 per order, so doubling it is negligible. A
  per-rule `orders` field is left for M4-06 if real data says otherwise.
- **Channel-order source.** Diffusers `src/diffusers/pipelines/stable_diffusion_xl/watermark.py`:
  releases 0.19.0-0.27.x pass the pipeline's RGB array to `encode(..., "dwtDct")` as it is, and
  0.28.0 and later flip it to BGR first (read on 2026-11-09 from the release tags on GitHub).
- **Pixel reading.** The decoder decodes files with Pillow, while the reference reads them with
  `cv2.imread`. They can differ on 16-bit PNGs and between JPEG decoders, which is noted in
  `watermark.py`. The fixtures are 8-bit PNG and baseline JPEG.
- **The reference package is never imported by the project or the tests.** `record.py` loads
  `imwatermark/maxDct.py` by file path in a separate environment and writes `manifest.json`;
  the tests compare against the manifest only.

## Outcome

Implemented: `aigen.py`, the decoder `irr_common/watermark.py`,
`irr_common/aigen_model.py`, `irr_common/pictures.py`, the predicate `irr_common/gates/aigen.py`,
the rule table `data/ai-watermarks.json`, the test encoder port and `record.py`. AC4-AC10 are
tested on port-encoded pictures, and AC1-AC3 on the reference fixtures recorded with the package
itself. B-157 is done in this task: family `watermark` only supports `H:ai_generated`.

## Follow-ups

- M4-06: real SDXL and FLUX outputs (float32 encoding drifts 5-7 bits at 256 px) against the
  provisional `max_bit_errors`.
- `aigen.py` tests for a video subject (keyframes) and its exit-2 cases (missing or changed
  keyframes, several subject files without `--file`), as `test_forensics.py` has them.
- AC4 covers the JPEG and PNG fixtures of `MediaFixtures` and the seeded pictures. Extend it to
  the forensics fixtures and other formats.
- Move `forensics.py`'s subject-picture helpers to `irr_common/pictures.py` (one copy).
