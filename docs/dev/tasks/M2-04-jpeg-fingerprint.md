# M2-04: JPEG fingerprint (segments, quantisation tables, estimated quality, hints)

- Status: in-progress
- Tags: none
- Depends on: M2-01
- Read first: `docs/SCRIPT-CONTRACT.md` (sections 7, 9), `tests/fixtures/make_fixtures.py`
  (qualities 92 and 60)

## Goal

`irr_common/jpegfp.py` describes how a JPEG was encoded: its segment layout, quantisation
tables, chroma subsampling, an estimated IJG quality, and a closed set of descriptive hints.
Intake reports it for every JPEG subject; forensics (M4) and matching (M3) use it. No hint is a
gate tag or evidence of manipulation on its own.

## Deliverables

- `irr_common/jpegfp.py` (new, standard library only: a byte-level segment parser, no Pillow).
- `irr_common/intake_model.py`: `JpegFingerprint`, `JpegSegment`, `QuantTable`.
- `tests/test_irr_common_jpegfp.py` (fixtures from `make_fixtures`, plus byte-built JPEGs for
  malformed cases).

## Interface

```python
MAX_SEGMENTS = 1000
IJG_LUMA: tuple[int, ...]; IJG_CHROMA: tuple[int, ...]   # Annex K tables, zigzag order

class JpegSegment(BaseModel):  marker: str; length: int; ident: str | None
    # ident for APPn: "JFIF", "Exif", "XMP", "ExtendedXMP", "ICC_PROFILE", "MPF",
    # "Photoshop 3.0", "Adobe", "JUMBF" (APP11), else None
class QuantTable(BaseModel):   id: int; precision: int; values: list[int]  # 64, zigzag order
                               ijg_quality: int | None; ijg_exact: bool
class JpegFingerprint(BaseModel):
    is_jpeg: bool
    segments: list[JpegSegment]          # up to the first SOS, in file order
    sof: str | None                      # "SOF0" baseline, "SOF2" progressive, ...
    width: int | None; height: int | None
    subsampling: str | None              # "4:4:4", "4:2:2", "4:2:0", "4:1:1" or "other"
    quant_tables: list[QuantTable]
    estimated_quality: int | None        # from the luminance table
    restart_interval: int | None
    trailing_bytes: int                  # bytes after EOI
    hints: list[JpegHint]                # sorted
    parse_error: str | None

JpegHint = Literal["IJG_STANDARD_TABLES", "NON_STANDARD_TABLES", "NO_EXIF", "PHOTOSHOP_IRB",
                   "ADOBE_APP14", "C2PA_JUMBF", "TRAILING_DATA", "MPF_MULTI_IMAGE"]

def jpeg_fingerprint(data: bytes) -> JpegFingerprint
```

- Quality estimate: for q in 1..100 scale the Annex K table the IJG way
  (`s = 5000 // q if q < 50 else 200 - 2 * q`, integer division as in libjpeg;
  `max(1, min(255, (t * s + 50) // 100))`); choose the q with the smallest sum of absolute
  differences (ties: higher q). `ijg_exact` when the sum is 0.
- Hints: `IJG_STANDARD_TABLES` when every table is an exact IJG table (typical of libjpeg-based
  software saves); `NON_STANDARD_TABLES` otherwise (camera firmware or another encoder); the
  others from the segments and trailer. The docstring states what each hint does **not** mean
  (a standard table is not evidence of editing; many phones use them).
- Not a JPEG: `is_jpeg=False`, all else empty. Malformed (truncated segment, bad length,
  over `MAX_SEGMENTS`): what was parsed so far plus `parse_error`; never an exception.

## Acceptance criteria

1. `camera.jpg` (Pillow quality 92) has exact IJG tables, `estimated_quality == 92`, hint
   `IJG_STANDARD_TABLES` and an `APP1` segment with ident `Exif`; `recompressed.jpg` has
   `estimated_quality == 60`.
2. `no_meta.jpg` has hint `NO_EXIF`; a JPEG with bytes appended after EOI has `TRAILING_DATA`
   and the right `trailing_bytes`.
3. A table that is no scaled Annex K table gives `NON_STANDARD_TABLES`, `ijg_exact=False` and the
   nearest quality.
4. Subsampling is reported correctly for 4:4:4 and 4:2:0 saves (Pillow `subsampling=0/2`).
5. A truncated file, a segment length running past the end, and 1001 APP segments each give a
   `parse_error` and no exception; a PNG gives `is_jpeg=False`.
6. A JUMBF APP11 segment gives `C2PA_JUMBF`.
7. Determinism and no third-party imports (allowlist test).

## Out of scope

Double-compression analysis (M4-02). Camera-model table databases (no world-knowledge tables).

## Decisions

1. `parse_error` is a closed `JpegParseError` literal of fixed messages (spec: `str`), as for
   `MetadataNote`: no file text reaches the result.
2. `quant_tables` holds the tables in effect at the first SOS: one per `id`, the last definition
   wins, sorted by `id`. `segments` still lists every DQT, so a redefinition stays visible.
3. Each table is compared with its own reference: luminance (K.1) for the table of the SOF's first
   component (table 0 without SOF), chrominance (K.2) for the others. `estimated_quality` is the
   luminance table's. `ijg_quality` is always set for a parsed table (the nearest quality);
   16-bit tables are compared with the same 255-clamped scaling.
4. `C2PA_JUMBF` needs an APP11 JUMBF superbox whose `jumd` type starts with `c2pa` (the C2PA
   manifest-store UUID); another JUMBF box keeps `ident` `JUMBF` without the hint. The spec
   tied the hint to any JUMBF segment; the narrower test matches the hint's name.
5. `NO_EXIF` (an absence) is set only when the headers were read up to the first SOS, so a file
   truncated before its APP1 does not claim it has no EXIF.
6. `trailing_bytes` counts everything after the first image's EOI, the further images of an MPF
   file included (`TRAILING_DATA` then accompanies `MPF_MULTI_IMAGE`). A scan without EOI is the
   parse error "no EOI marker after the first SOS" (the truncated-file case).
7. `segments` excludes SOI and includes the first SOS; `length` is the 2-byte length field.
   Standalone markers (TEM, RST0-7) and fill bytes before SOS are skipped, a second SOI is a
   parse error. Over `MAX_SEGMENTS` the list holds the first 1000 and stops.
8. Subsampling divides the luma factors by the (equal) chroma factors, so a file with every
   component at 2x2 is 4:4:4; unequal chroma factors are `other`; one component gives None.
9. The "does not mean" text of each hint lives in `jpegfp.HINT_MEANINGS` (tested to cover every
   hint) so `intake.md` (M2-06) can quote it; the model docstrings point there.
10. Entropy-coded data is skipped with one regular expression (a marker is `0xFF` followed by
    anything but `0x00`, RST0-7 or `0xFF`), so the scan for EOI runs in C, not byte by byte.

## Outcome

## Follow-ups
