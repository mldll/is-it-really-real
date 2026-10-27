# M2-04: JPEG fingerprint (segments, quantisation tables, estimated quality, hints)

- Status: ready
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

## Outcome

## Follow-ups
