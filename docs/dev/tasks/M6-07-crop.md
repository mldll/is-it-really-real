# M6-07: `crop.py` (crops and zooms of pictures in the run)

- Status: done
- Tags: none
- Depends on: M6-00
- Read first: `docs/decisions/0027-agent-procedure-report-and-evidence-image.md` section 5;
  `docs/SCRIPT-CONTRACT.md`; `skills/is-it-really-real/scripts/irr_common/media.py` (guarded
  decoding, orientation, metadata-free copies), `irr_common/rundir.py`, `scripts/context.py`
  (`read_crop`: what `--crop` accepts today), `.claude/skills/new-script/`

## Goal

The agent can cut the area it looked at out of a picture of the run, so that `observed` items,
`context.py sun --crop` and the evidence image show exactly that area, and a person can see where
the agent looked.

## Deliverables

- `skills/is-it-really-real/scripts/crop.py` (PEP 723; Pillow, pydantic), scaffolded with
  `/new-script`; model `irr_common/crop_model.py` (`irr.crop/1`, pydantic only).
- Tests `tests/test_crop.py` on the synthetic fixtures (`tests/fixtures/make_fixtures.py`).
- Docs: `docs/ARCHITECTURE.md` (inventory row, `crops/` in the run directory, the side-file
  list), `docs/TESTING.md` if a fixture is added.

## Interface

```
crop.py --run RUN --from FILE --box X,Y,W,H [--zoom N] [--out PATH]
```

- `--from`: a picture inside the run (`input/`, `intake/keyframes/`, `pages/images/`, an earlier
  crop); decoded with `media.py`'s guards (pixel limit), oriented as a person sees it (EXIF
  orientation applied). Outside the run, a link, or not a decodable picture: exit 2 (outside: 4).
- `--box`: integers in the oriented picture's pixels; `W`, `H` >= 8; the box must lie inside
  the picture (else exit 2 naming the picture's size).
- `--zoom N`: integer 2-8, nearest-neighbour; the zoomed side may not exceed 4096 px (exit 2).
- Writes the side file `crops/<sha8 of the source>-<x>-<y>-<w>-<h>[-z<N>].png` (RGB, no
  metadata, PNG with fixed compression so the bytes are reproducible with one Pillow version) and
  the output `crops/crop-<sha8 of that name>.json` (default `--out`), `irr.crop/1`:
  `source` (`path`, `sha256`, `width`, `height` oriented), `box`, `zoom`, `crop` (`path`,
  `sha256`, `width`, `height`). `inputs`: the source with its sha256.
- Stdout: the source, the box, the crop's path and size, and "A crop shows where you looked, not
  what is there; cite it in an observed item or with context.py sun --crop."
- `--out` into `crops/*.png` is refused (its own side files).

## Acceptance criteria

1. A box of the camera fixture gives a PNG whose pixels equal the oriented source's box (array
   comparison), with no EXIF, XMP or text chunks; the record names both sha256 values.
2. `--zoom 4` gives a picture 4 times the box with each source pixel repeated 4x4.
3. A rotated-orientation fixture (EXIF orientation 6) is cropped in display coordinates.
4. A box outside the picture, a side under 8 px, a zoom outside 2-8 or over 4096 px, an
   undecodable file and a path outside the run each give the documented exit code and write
   nothing.
5. The same call twice gives byte-identical `result` and PNG; the envelope differs only in
   `created_at`.
6. `context.py sun --crop` accepts the crop (existing behaviour, one test).
7. Script-contract tests (`--help`, envelope, summary under 25 lines, exit codes) pass.

## Out of scope

Any judgement about the crop's content; drawing on the crop (the evidence image does that,
M6-03); crops of fetched pages' screenshots (`search/browser/*.png`: refused, they are side files
of another script and hold page text, B-115).

## Decisions

- **Source folders are an allowlist.** `--from` must lie under `input/`, `intake/keyframes/`,
  `pages/images/` or `crops/` (case-insensitive), the folders the interface names; anything
  else in the run (forensic maps, masks, thumbnails, `.irr/`, `board.json`) is exit 2.
  `search/browser/` gets its own message (B-115).
- **"A link" means a symlink or junction** on the path as given, inside the run: exit 2 (a link
  leading outside the run is exit 4 through `RunDir.resolve_inside`). The record names the
  resolved run-relative path. A `..` segment in `--from` is exit 2 as well, since a link
  before it would be followed (review finding).
- **`crops/` itself may not be a link** (exit 4), and the PNG's path goes through
  `RunDir.output_path`, so a crop never lands under `input/` or `.irr/` (review finding).
- **`--out` on the source** is compared case-insensitively and with `samefile`, so a case
  variant on a case-insensitive file system is refused too.
- **`--zoom`** takes plain decimal digits only, like `--box` (`+3` refused).
- **Record name:** `<sha8>` in `crops/crop-<sha8>.json` is the sha256 of the PNG's file name
  (UTF-8), so one source, box and zoom always give one record path.
- **`zoom` is `null` without `--zoom`**, matching the file name's optional `-z<N>`.
  `CropResult` also refuses a box outside the source and a crop whose size is not the box's
  times the zoom.
- **PNG bytes** come from `media.png_without_metadata` (compress level 6, only IHDR, IDAT and
  IEND chunks; transparent pixels composited on white), the copy detector plugins already read.
- **Nothing is written on a refusal:** the `write_output` checks (ledger, `check_replace`,
  `check_rerun`) run before the PNG is written, and `--out` may also not name the source
  picture (a JSON written over a keyframe or fetched picture would replace it).
- **The orientation fixture is made in the test** (a lossless PNG with EXIF orientation 6), so
  `make_fixtures.py` and `docs/TESTING.md` are unchanged.
- **Box syntax:** four plain decimal integers of at most 9 digits each (`+1`, `1_0`, `-1` and
  decimals refused), so Python's lenient `int()` forms do not pass.

## Outcome

- `scripts/crop.py` and `irr_common/crop_model.py` (`irr.crop/1`, pydantic only) cut a box of a
  picture of the run in display pixels, zoom it nearest-neighbour and write a metadata-free PNG
  and its record under `crops/`, as the Interface states; the meaning and the refusals are in
  the module docstring and `--help`.
- Tests: `tests/test_crop.py` (every acceptance criterion and each refusal), `crop.py` added to
  `tests/test_output_guard.py`, `crop_model.py` to the pydantic-only list.
- Deviations: none from the Interface; the stricter refusals (source folders as an allowlist,
  `..`, a linked `crops/`, `--out` on the source) are listed under Decisions.

## Follow-ups

- B-154 (`RunDir.output_path` refusing every script's side-file folders): other scripts can
  still `--out` into `crops/*.png`; name `crops/` when B-154 is taken up.
