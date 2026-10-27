# M2-01: Perceptual hashes, safe image opening and thumbnails

- Status: ready
- Tags: none
- Depends on: M2-10
- Read first: `docs/SCRIPT-CONTRACT.md` (sections 7, 9, 11), `docs/ARCHITECTURE.md` ("Code
  layout", import allowlist), `docs/DATA-SOURCES.md` (local libraries),
  `irr_common/hashing.py`, `tests/fixtures/make_fixtures.py`

## Goal

`irr_common` can open untrusted images safely and compute the pixel fingerprints that intake,
keyframes and matching (M3) share: pHash and dHash (64 bits each), their Hamming distance, and
a small thumbnail. No new script: `intake.py` (M2-06) and `keyframes.py` (M2-05) call these
functions.

## Deliverables

- `irr_common/hashing.py`: `phash`, `dhash`, `hamming`, `ImageHashes`.
- `irr_common/media.py` (new): `open_image`, `ImageInfo`, `make_thumbnail`, `MAX_IMAGE_PIXELS`.
- `irr_common/intake_model.py` (new): the pydantic result models shared by intake and its gate
  predicates; this task adds `ImageInfo` (later tasks add their parts). Imports pydantic only,
  so `board.py` can load it through the predicates without Pillow.
- `tests/test_irr_common_hashing.py` (extend), `tests/test_irr_common_media.py`.
- `pyproject.toml`: `ImageHash` in the **dev** group only (parity test).
- `tests/test_irr_common_imports.py` and `docs/ARCHITECTURE.md`: numpy and Pillow join the
  `irr_common` import allowlist, for `hashing.py` and `media.py` only.
- `docs/DATA-SOURCES.md`: the imagehash row becomes "own implementation, parity-tested against
  ImageHash" (already noted by M2-00).

## Interface

```python
# irr_common/media.py
MAX_IMAGE_PIXELS = 200_000_000          # larger images are refused (exit 4)

class ImageInfo(BaseModel):             # in intake_model.py, frozen
    width: int; height: int             # after EXIF orientation
    mode: str                           # Pillow mode of the decoded first frame
    format: str                         # Pillow format name, e.g. "JPEG"
    orientation: int                    # EXIF orientation 1-8 (1 when absent)
    n_frames: int                       # >1 for animated GIF/WebP/APNG; only frame 0 is used
    phash: str                          # 16 lowercase hex digits
    dhash: str                          # 16 lowercase hex digits

def open_image(path: Path) -> Image.Image
    """Decode frame 0 with the pixel guard, apply EXIF orientation (ImageOps.exif_transpose)."""
def image_info(path: Path) -> ImageInfo
def make_thumbnail(image: Image.Image, max_side: int = 512) -> bytes   # JPEG, quality 85, RGB

# irr_common/hashing.py
def phash(image: Image.Image) -> str
def dhash(image: Image.Image) -> str
def hamming(a: str, b: str) -> int      # ValueError for different lengths or non-hex
```

Algorithms (bit-compatible with ImageHash 4.3, so values are comparable with published tools):

- **pHash:** convert to `L`, resize to 32x32 with `LANCZOS`, 2-D DCT-II (unnormalised, as
  `scipy.fftpack.dct` along both axes; implemented with a numpy cosine matrix, no scipy),
  keep the top-left 8x8, bit = coefficient > median of those 64; hex of the row-major bits.
- **dHash:** convert to `L`, resize to 9x8 (width x height) with `LANCZOS`, bit = pixel > left
  neighbour (row-major), hex as above.

Errors: an unreadable or unsupported image raises BadInputError (exit 2); more than
`MAX_IMAGE_PIXELS` pixels (Pillow's `DecompressionBombError` included) raises RefusedError
(exit 4). The guard is set per call (`Image.MAX_IMAGE_PIXELS`), not left at Pillow's default.

## Acceptance criteria

1. `phash`/`dhash` equal ImageHash's `str(imagehash.phash(img))` / `dhash` on every image
   fixture (camera, resized, cropped, recompressed, edited, unrelated, no-meta, AI PNG).
2. Resized and recompressed copies of `camera.jpg` are within pHash distance 6 of it, the
   unrelated image is more than 20 away (properties of the fixtures, not thresholds of any rule:
   M3-00 sets matching thresholds).
3. `hamming` is symmetric, 0 for equal hashes, and rejects mismatched lengths.
4. An image whose EXIF orientation is 6 yields `width`/`height` swapped and the same hashes as
   the same pixels saved upright.
5. An image over the pixel limit is refused with exit 4 before full decoding (a PNG header
   claiming 20000x20000 is enough); a truncated JPEG raises exit 2.
6. An animated GIF reports `n_frames` > 1 and hashes frame 0.
7. Thumbnails are JPEG, longest side <= 512, RGB (an RGBA PNG is composited on white).
8. Same input gives the same `ImageInfo` (determinism) and `intake_model` imports no module
   outside pydantic and the standard library (allowlist test).

## Out of scope

Matching thresholds and classification (M3). Video frames (M2-05). HEIC/AVIF decoding (Pillow
cannot decode them without plugins; intake reports them without pixel features, M2-06).

## Decisions

- Own pHash/dHash instead of the `ImageHash` package (M2-00): ImageHash pulls in scipy and
  PyWavelets, whose current releases need Python >= 3.12 and which would join every script's
  PEP 723 header. The parity test keeps the values comparable.

## Outcome

## Follow-ups
