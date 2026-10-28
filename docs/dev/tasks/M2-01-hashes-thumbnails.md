# M2-01: Perceptual hashes, safe image opening and thumbnails

- Status: done
- Tags: none
- Depends on: M2-00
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
- `irr_common/media.py` (new): `sniff_media_type`, `open_image`, `image_info`, `make_thumbnail`,
  `MAX_IMAGE_PIXELS`. Media types are sniffed here once, for `intake.py` and `keyframes.py`.
- `irr_common/intake_model.py` (new): the pydantic result models shared by intake and its gate
  predicates; this task adds `ImageInfo` (later tasks add their parts). Imports pydantic only,
  so `board.py` can load it through the predicates without Pillow.
- `tests/test_irr_common_hashing.py` (extend), `tests/test_irr_common_media.py`.
- `pyproject.toml`: `ImageHash; python_version >= "3.12"` in the **dev** group only (parity
  test; ImageHash needs scipy, whose current releases have no wheels for 3.11, and the lock must
  not hold a scipy without wheels for 3.14). The parity test skips on 3.11.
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

def sniff_media_type(head: bytes) -> str | None
    """From the first 64 bytes: image/jpeg, image/png, image/gif, image/webp, image/tiff,
    image/heif, image/avif (`ftyp` brands heic/heix/mif1/avif), video/mp4, video/quicktime
    (other `ftyp` brands, `moov`/`mdat`), video/webm (EBML header); None otherwise."""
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
`MAX_IMAGE_PIXELS` pixels raises RefusedError (exit 4). The check is explicit: after the lazy
`Image.open`, `width * height` (of frame 0) is compared with the limit before any decoding,
because Pillow's own `DecompressionBombError` fires only above twice its limit. Pillow's
`DecompressionBombError` and `DecompressionBombWarning` are also mapped to exit 4.

## Acceptance criteria

1. `phash`/`dhash` equal ImageHash's `str(imagehash.phash(img))` / `dhash` on every image
   fixture (camera, resized, cropped, recompressed, edited, unrelated, no-meta, AI PNG).
2. Resized and recompressed copies of `camera.jpg` are within pHash distance 6 of it, the
   unrelated image is more than 20 away (properties of the fixtures, not thresholds of any rule:
   M3-00 sets matching thresholds).
3. `hamming` is symmetric, 0 for equal hashes, and rejects mismatched lengths.
4. An image whose EXIF orientation is 6 yields `width`/`height` swapped and the same hashes as
   the same pixels saved upright.
5. An image just over the pixel limit (a PNG header claiming 14200x14200, 201.6 Mpx) is refused
   with exit 4 before decoding; a truncated JPEG raises exit 2.
6. An animated GIF reports `n_frames` > 1 and hashes frame 0.
7. Thumbnails are JPEG, longest side <= 512, RGB (an RGBA PNG is composited on white).
8. `sniff_media_type` recognises every type listed, including a PNG named `.jpg`, and returns
   None for text, an HLS playlist (`#EXTM3U`) and an ffconcat file.
9. Same input gives the same `ImageInfo` (determinism) and `intake_model` imports no module
   outside pydantic and the standard library (allowlist test).

## Out of scope

Matching thresholds and classification (M3). Video frames (M2-05). HEIC decoding (needs a
plugin; intake reports it without pixel features, M2-06). Check whether the pinned Pillow
decodes AVIF (recent releases can); if it does, AVIF gets pixel features like other images.

## Decisions

- Own pHash/dHash instead of the `ImageHash` package (M2-00): ImageHash pulls in scipy and
  PyWavelets, whose current releases need Python >= 3.12 and which would join every script's
  PEP 723 header. The parity test keeps the values comparable.
- **Perceptual hashes live in `irr_common/perceptual.py`, not `hashing.py`** (tests in
  `tests/test_irr_common_perceptual.py`). `hashing.py` is imported by `board.py`, `rundir.py`
  and `http.py` (so by `doctor.py`), and `check_inline_deps.py` counts every import, including
  imports inside functions: numpy and Pillow in `hashing.py` would have to join the headers of
  `board.py` and `doctor.py`, against this spec's intent that the board loads without Pillow.
  `hashing.py` keeps sha256 only.
- `ImageHashes` is a frozen dataclass (`phash`, `dhash`) returned by `image_hashes(image)`;
  `keyframes.py` (M2-05) can use it for one-call hashing.
- **Decoders are limited to the sniffed image types** (`DECODE_FORMATS`: JPEG, which also
  yields MPO, PNG, GIF, WebP, TIFF, AVIF when registered): `Image.open(..., formats=...)`. Pillow
  would otherwise read about 40 formats from untrusted files, including EPS through
  Ghostscript. A BMP, for example, is exit 2 ("unsupported image").
- Importing `media.py` sets `PIL.Image.MAX_IMAGE_PIXELS` to `MAX_IMAGE_PIXELS` (200 Mpx), so
  Pillow's `DecompressionBombWarning` (mapped to exit 4) fires at the skill's limit, not at
  Pillow's default 89 Mpx, which would have refused images the explicit check allows. The
  explicit check runs before `n_frames`, because counting GIF frames loads frame 0.
- `sniff_media_type`: an `ftyp` with major brand `mif1` and `avif` among the compatible
  brands is `image/avif` (AVIF files written by some encoders); a file starting with a `wide`
  box is `video/quicktime` (old QuickTime files start `wide` + `mdat`); Matroska (EBML) is
  reported as `video/webm`, as the spec says, since both are read by ffmpeg the same way.
- An EXIF orientation outside 1-8 is reported as 1: Pillow does not apply it, and the field
  states the orientation that was applied (the raw value belongs to metadata, M2-02).
- Undecodable data maps to exit 2 for `OSError`, `ValueError`, `SyntaxError`, `EOFError`,
  `IndexError`, `KeyError`, `TypeError` and `RuntimeError` (what Pillow plugins raise on
  malformed input; the AVIF decoder raises `RuntimeError`, found by the reviewer's fuzzing);
  other exceptions stay exit 70 (bugs). `test_corrupted_files_are_bad_input_never_a_crash`
  flips every byte of a small file of each decoded type.
- **Pixel modes** (review): only modes that convert to `L` and `RGB` are accepted
  (`PIXEL_MODES`); CIELab (`LAB`, from TIFF) converts to RGB only and is passed on as RGB
  (`ImageInfo.mode` still says `LAB`); any other mode is exit 2.
- **Frame count capped at `MAX_FRAMES_COUNTED` = 1000** (review; constant in `intake_model`,
  enforced by `ImageInfo.n_frames`): Pillow's TIFF `n_frames`
  walks the page chain in quadratic time (40k pages in 4.6 MB took 9 s). TIFF pages are counted
  by seeking up to the cap (0.1 s for 5,000 pages); other formats use `n_frames` (linear or read
  from a header) and are capped too, so `n_frames == 1000` means "at least 1000".
- `sniff_media_type` reads the 64-bit form of the `ftyp` box size (size field 1).
- AVIF: the locked Pillow (13.0.0) decodes and encodes AVIF, so AVIF gets pixel features
  (`test_avif_gets_pixel_features_when_pillow_decodes_it`). The floor `pillow>=10.3` does not
  guarantee it: with an older Pillow the format is not registered and `open_image` raises exit
  2, which intake (M2-06) reports like HEIC.
- ImageHash is a dev dependency `imagehash>=4.3.2 ; python_full_version >= '3.12'`; the lock
  holds scipy 1.18.1 (wheels for 3.12 to 3.14). The parity tests also cover modes `RGBA`, `L`,
  `P`, `CMYK` and sizes 9x8, 37x23 and 640x480. Parity is exact on images without near-ties;
  on a flat image the DCT coefficients other than DC are rounding noise, so the two
  implementations may disagree there (both hashes are meaningless for such images).

## Outcome

`irr_common/perceptual.py` (pHash, dHash, `hamming`, `ImageHashes`), bit-identical to ImageHash
4.3.2 on every fixture; `irr_common/media.py` (`sniff_media_type`, guarded `open_image` and
`image_info`, `make_thumbnail`, limits on pixels and frames counted); `irr_common/intake_model.py`
(`ImageInfo`, pydantic only). Deviations from the spec: perceptual hashes in `perceptual.py`
instead of `hashing.py`, decoders limited to the sniffed types, pixel-mode allowlist and frame
cap (see Decisions). Tests: `tests/test_irr_common_perceptual.py`, `tests/test_irr_common_media.py`.

## Follow-ups

- `exif_transpose` copies the decoded frame, so a 200 Mpx RGB image peaks at about 1.2 GB;
  consider transposing in place if memory matters for keyframes or intake (any).
- libtiff prints C-level warnings ("Using code not yet in table") straight to stderr on
  malformed TIFFs, and Pillow emits `UserWarning`s for skipped corrupt tags; M2-06 should keep
  its summary on stdout and may filter these from stderr (M2-06).
- Determinism across machines rests on BLAS rounding in the 32x32 DCT; it matters only for
  near-ties (flat images). M2-08 can compare hashes of the same file on Linux and Windows.
