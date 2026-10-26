# M0-05: Synthetic media fixtures

- Status: done
- Tags: none
- Depends on: M0-03
- Read first: `docs/TESTING.md` (synthetic media fixtures)

## Goal

Tests in every later milestone get a deterministic set of synthetic images (and a short video)
with known relationships: original, resized, cropped, recompressed, locally edited, unrelated,
AI-tagged, and metadata-free. No binary media is committed.

## Deliverables

- `tests/fixtures/make_fixtures.py`: library + CLI (`uv run python tests/fixtures/make_fixtures.py OUT_DIR`)
- `tests/conftest.py`: session-scoped fixture `media(tmp_path_factory) -> MediaFixtures`
- `tests/test_fixtures.py`
- Runtime dependencies `pillow>=10.3`, `numpy>=1.26` (`uv add pillow numpy`)

## Interface

```python
@dataclass(frozen=True)
class EditInfo:
    box: tuple[int, int, int, int]          # x0, y0, x1, y1 of the pasted patch in camera.jpg coordinates

@dataclass(frozen=True)
class MediaFixtures:
    camera: Path            # 1024x768 JPEG q92, EXIF: DateTimeOriginal, Make, Model, GPS
    resized: Path           # camera at 50%
    crop: Path              # central 60% of camera
    recompressed: Path      # camera re-encoded at quality 60
    edited: Path            # camera with a 128x128 patch copied from another region
    edit_info: EditInfo
    different: Path         # unrelated scene (different seed)
    ai_tagged: Path         # PNG with XMP DigitalSourceType trainedAlgorithmicMedia and a
                            # "parameters" text chunk as written by common generators
    no_meta: Path           # JPEG without EXIF/XMP
    video: Path | None      # 3 scenes x 1 s, 320x240 MP4; None when ffmpeg is missing
    exif: dict[str, str]    # the EXIF values written into camera.jpg

def make_all(out_dir: Path, seed: int = 1234) -> MediaFixtures
```

Scenes are procedurally generated with numpy (seeded): gradients, textures and shapes with
enough structure for feature matching (ORB/SIFT need corners). EXIF is written with Pillow
(`Image.Exif`, GPS IFD). Fixed EXIF values: `DateTimeOriginal` `2024:05:17 14:32:10`,
`Make` `IRR-Test`, `Model` `Synthetic Cam`, GPS latitude 46.2, longitude 6.15.

## Acceptance criteria

1. `make_all` twice with the same seed (same environment) yields identical decoded pixel arrays
   for every image; a different seed yields a different `camera`.
2. Pillow reads back the EXIF values listed above from `camera.jpg`; `no_meta.jpg` has no EXIF
   and no XMP.
3. `edited` differs from `camera` substantially inside `edit_info.box` (mean absolute difference
   > 20) and negligibly outside it (< 3, allowing for JPEG noise).
4. `resized` is 512x384; `crop` is 614x461 (or as documented) and its pixels match the central
   region of `camera` within JPEG tolerance.
5. `ai_tagged` contains an XMP packet with `Iptc4xmpExt:DigitalSourceType` ending in
   `trainedAlgorithmicMedia` and a `parameters` text chunk.
6. When ffmpeg is available, `video` has 3 visually distinct scenes and a duration of 3 s ± 0.2;
   tests needing it are skipped (not failed) when ffmpeg is missing.
7. Fixture generation for the whole session takes under 5 seconds.

## Out of scope

Real photographs; C2PA-signed fixtures (handled in M2-00/M2-03, which may require a test signing
certificate).

## Decisions

- `crop` is 614x461 at `crop_box` (205, 153, 819, 614): 60% of each side rounded, centred with
  floor division. `MediaFixtures` gains `crop_box`, and `EditInfo` gains `source` (the region the
  patch was copied from); both are additive to the spec interface.
- Derived copies (resized, crop, recompressed, no_meta) are made from the decoded `camera.jpg`, as
  a re-upload would be, and carry no EXIF; `edited.jpg` keeps the camera EXIF (an edit that
  preserves metadata). `no_meta` is the camera content re-saved without EXIF/XMP.
- The edit box is centred and aligned to the 8-px JPEG grid so re-encoding noise stays inside it;
  the source patch is the grid cell whose content differs most from the target (deterministic).
- `MediaFixtures.exif` also records GPS refs (`N`, `E`); GPS is written as degrees/minutes/seconds
  rationals (46 deg 12' N, 6 deg 9' E).
- The `parameters` text chunk mimics common diffusion front-ends (prompt, negative prompt, Steps,
  Sampler, CFG scale, Seed, Size, Model).
- Video: libx264, yuv420p, 25 fps, `-threads 1 -bitexact`, no container metadata; frames within a
  scene drift slightly in brightness. Scenes use seeds derived from the main seed.
  The video is not asserted to be byte- or pixel-identical across runs (AC1 covers images only).
  If ffmpeg fails or exceeds 60 s, `video` is `None` and the image fixtures still work.
- AC7 is tested by timing one `make_all` (the session fixture runs it once).

## Outcome

Built `tests/fixtures/make_fixtures.py` (`make_all`, `MediaFixtures`, `EditInfo`, CLI), a
session-scoped `media` fixture in `tests/conftest.py`, and `tests/test_fixtures.py` (14 tests,
one or more per acceptance criterion; one full generation takes about 0.8 s). `pillow` and
`numpy` are runtime dependencies. The interface adds `MediaFixtures.crop_box` and
`EditInfo.source`; other choices are listed under Decisions.

## Follow-ups

- Skill scripts that first import `pillow`/`numpy` must also list them in their PEP 723 header
  (checked by M0-07 once it exists).
