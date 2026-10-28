# M2-06: `intake.py` orchestrator (`intake.json` + `intake.md`)

- Status: done
- Tags: none
- Depends on: M2-01, M2-02, M2-03, M2-04, M2-05, M2-10
- Read first: `docs/SCRIPT-CONTRACT.md` (all), `docs/ARCHITECTURE.md` ("Data flow", "Run
  directory"), `docs/decisions/0013-c2pa-and-metadata-gates.md` (section 5),
  `docs/decisions/0011-output-ledger.md`, `.claude/skills/new-script/SKILL.md`,
  `scripts/board.py` (`init`, subject files)

## Goal

One command measures every subject file of a run: identity (sha256, size, sniffed type),
pixel fingerprints and a thumbnail, metadata with AI declarations, the C2PA manifest summary,
the JPEG fingerprint and, for video, keyframes. `intake.json` is the output the M2 gate
predicates read; `intake.md` is what the agent reads first. Intake measures and ranks nothing;
it decides nothing.

## Deliverables

- `scripts/intake.py` (PEP 723 header: pydantic, numpy, pillow, c2pa-python, and anything the
  imported modules need), envelope `irr.intake/1`.
- `irr_common/intake_model.py`: `IntakeFile`, `IntakeResult`, `ToolVersions`.
- `tests/test_intake.py`.
- `docs/ARCHITECTURE.md` (inventory: `intake.py` done; data flow: `board.py init` comes before
  `intake.py`), `skills/is-it-really-real/SKILL.md` stays untouched (M6-01).

## Interface

```
intake.py --run DIR [--file input/NAME ...] [--no-keyframes] [--out intake/intake.json]
```

- The run must exist and hold `board.json`: `board.py init` creates the run and copies the
  subject; intake comes second (backlog B-022 resolved by this order, no change to `init`).
- Default files: every subject file recorded in `board.json`. `--file` restricts to some of
  them; a path that is not a subject file (path and current sha256) is exit 2.
- Media type is sniffed from the first bytes, never from the extension
  (`irr_common.media.sniff_media_type`, M2-01). Anything it does not recognise: exit 2.

```python
class ToolVersions(BaseModel):
    exiftool: str | None
    ffmpeg: str | None
    c2pa_sdk: str
    trust_list_sha256: str  # of the trust anchors read_c2pa used
    ai_rules_sha256: str  # of data/ai-metadata.json (ADR-0013 section 8)


class IntakeFile(BaseModel):
    path: str
    sha256: str
    bytes: int
    media_type: str  # e.g. "image/jpeg", "video/mp4"
    image: ImageInfo | None  # None for video and undecodable formats (HEIC/AVIF)
    thumbnail: str | None  # run-relative, intake/thumbs/<sha8>.jpg
    metadata: MetadataResult
    c2pa: C2paResult
    jpeg: JpegFingerprint | None  # JPEG only
    keyframes: str | None  # run-relative path of the keyframes envelope
    keyframe_count: int | None
    notes: list[str]  # e.g. "pixels not decoded: HEIF needs a plugin"


class IntakeResult(BaseModel):
    files: list[IntakeFile]  # in board subject order
    tools: ToolVersions
```

- Pointers to cite: `/result/files/<i>`. The summary and `intake.md` print them per file, with
  the families `irr.intake/1` declares (`c2pa`, `metadata`, `jpeg`; ADR-0011).
- `intake.md` (written next to the envelope, not an envelope, not citable as `computed`): per
  file a short table (type, size, dimensions, C2PA state and signer, source types, a line
  "edited using generative AI (signed)" when the store records a generative edit in either
  form of ADR-0013 section 2, capture
  time and GPS from signed and from unsigned metadata, AI declarations, JPEG quality and hints,
  keyframe count) and the pointer to cite. Every external string is shown inside a code span,
  on one line, after removing backticks and every character of Unicode category Cc, Cf, Zl or
  Zp (control, format, bidirectional and zero-width characters, line and paragraph
  separators), cut to 200 characters, and is labelled as data from the file, never as
  instructions.
- Envelope `inputs`: the subject files measured, plus each keyframes envelope; `params`:
  `no_keyframes`; warnings: Pillow fallback used, exiftool missing, HEIF not decoded, keyframes
  skipped.
- Missing exiftool: Pillow fallback and a warning (exit 0). Missing ffmpeg with a video
  subject: exit 3 unless `--no-keyframes`. c2pa-python is a Python dependency and always present.
- Written with `RunDir.write_output` (ledger). Exit codes per the contract; `--help` says what
  the result does not mean (metadata can be edited by anyone; a missing manifest says nothing
  about authenticity; an untrusted manifest is not evidence of its claims).

## Acceptance criteria

1. On a run created by `board.py init` with `camera.jpg`: `intake.json` validates as
   `IntakeResult`, holds one file whose sha256 matches the board, image info, thumbnail on
   disk, metadata from exiftool (or Pillow with a warning when exiftool is absent), `c2pa`
   with `present=False`, a JPEG fingerprint; `intake.md` exists; the envelope is in the ledger.
2. Two subjects (`camera.jpg`, the AI PNG): two records in board order; the PNG has AI
   declarations and `jpeg=None`.
3. A video subject: keyframes envelope written and referenced, `image=None`; with ffmpeg
   missing, exit 3, and with `--no-keyframes` exit 0 and a warning.
4. A capture-signed C2PA fixture (test CA passed in-process to `read_c2pa`) shows
   `validation_state="Trusted"` in its record and in `intake.md`.
5. `--file` with a non-subject path → exit 2; a run without `board.json` → exit 2; an
   unsupported type (a `.txt` subject) → exit 2; a file renamed `.jpg` that is a PNG is sniffed
   as PNG.
6. An external string containing backticks, a newline, a right-to-left override (U+202E), a
   zero-width space and "ignore previous instructions" shows up in `intake.md` inside one code
   span on one line without those characters, and in `intake.json` as `UntrustedText`.
7. Determinism: running intake twice in two runs over the same subject gives equal `result`s.
8. `--help` contains the "does not mean" statements; the summary is at most 25 lines and ends
   with `-> intake/intake.json`.
9. `tools.trust_list_sha256` and `tools.ai_rules_sha256` match the bundled files.

## Out of scope

Gate tags (M2-07). Reverse search or any network use (intake never uses the network). The
agent-facing procedure in `SKILL.md` (M6-01).

## Decisions

- **Order of the checks.** Everything that needs no measurement is refused before anything is
  written: the `--out` rules, no board, a file that is not a subject file, an unsupported
  sniffed type (exit 2), a JPEG over the size limit (exit 4), ffmpeg or ffprobe missing for a
  video (exit 3) and a broken or too old exiftool (exit 3, `metadata.usable_exiftool_version`,
  the minimum-version check `read_metadata` now shares). A refused intake leaves no `intake/`
  directory.
- **Reserved output paths** (reviewer): besides the `RunDir.output_path` rules, `--out` and its
  `.md` sibling may not be `board.json` or lie under `intake/thumbs/` or `intake/keyframes/`
  (case-insensitive, exit 4), so intake cannot overwrite the board it reads or the keyframes
  envelopes it lists as inputs. An `--out` whose suffix is `.md` in any case is exit 2.
- **Records are consistent by model** (reviewer): `IntakeFile` requires `jpeg` exactly for
  JPEG files, `keyframes` and `keyframe_count` together and only for video, no `image` for
  video; `IntakeResult` requires every file's `c2pa.trust_list_sha256` to equal
  `tools.trust_list_sha256`. The M2-07 predicate validates records with this model.
- **`--file`** keeps the board's subject order whatever order the flags are given in; each
  path goes through `board_store.subject_file` (path and current sha256).
- **An image that the sniffed type says Pillow decodes, but that fails to decode, is exit 2**
  (the contract's "unreadable or unsupported file"), not a record without pixels. HEIF, and
  AVIF on a Pillow without AVIF support, get a record with `image=None`, a fixed note and a
  warning (`media.decodes`).
- **One decode per image:** `media.inspect_image` returns `ImageInfo` and the oriented pixels
  together; `image_info` now calls it.
- **Video thumbnail** is made from the first keyframe (note "thumbnail made from the first
  keyframe"); none with `--no-keyframes`. Thumbnails stay out of the ledger (B-047).
- **`notes` is a closed `Literal` (`IntakeNote`),** like `MetadataNote`, so no file text can
  reach a note; `media_type` is a `Literal` of the sniffed types. Notes for HEIF/AVIF, skipped
  and capped keyframes, and every `MetadataResult.notes` entry, are repeated as envelope
  warnings with the file's path.
- **Generative edit** ("edited using generative AI (signed)") is shown for any manifest of the
  store (active or ingredient) whatever its validation state; the C2PA state row next to it
  says whether the signer is trusted. `intake.json` carries the signed actions, not a separate
  flag: the edit is derived from them (`intake.generative_edit`), as M3-00's `C2PA_AI_EDIT`
  will derive it on the provenance chain. The source-type sets come from
  `data/c2pa/source-types.json` through the new `c2pa_trust.load_source_types()` (M2-07 can
  reuse it). Composite form: a type in `ai_involved - ai_generated`; edit form: a type in
  `ai_generated` on an action other than `c2pa.created`.
- **`tools.c2pa_sdk`** comes from the new `c2pa_read.sdk_version()` (only `c2pa_read` may
  import the SDK); `tools.trust_list_sha256` from `c2pa_trust.trust_anchors_sha256()`, so a
  test that monkeypatches the anchors records their hash; `tools.exiftool` from one
  `exiftool -ver` call before measuring; `tools.ffmpeg` from the keyframes result (None when
  no keyframes were extracted).
- **Cleaning of external strings** (`clean_text`): line breaks and tabs (`\t \n \v \f \r`,
  `\x1c-\x1e`, U+0085, U+2028, U+2029) become a space before backticks and every character of
  Cc, Cf, Zl and Zp are removed, so words on two lines stay two words; the result is still on
  one line without those characters. Inside table cells `|` is escaped as `\|` (GFM ends a
  cell at a bare pipe even inside a code span). An empty result shows as "(empty)".
- **Subject file names are external text too** (`check_run_relative_path` allows backticks,
  pipes and format characters such as U+202E): `intake.md` shows them cleaned the same way,
  the summary and intake's own error messages cleaned and quoted; `intake.json` keeps the exact
  path.
- **Summary:** the fixed lines (where to read, how to cite, warnings) come first and each file
  takes two lines, so 8 files fit in 25 lines; beyond that `print_summary` cuts the last files,
  never the instructions.
- **`intake.md` path:** the envelope path with suffix `.md`; an `--out` ending in `.md` is exit 2.
- **Size of what intake reads** (M2-04 follow-up): the JPEG fingerprint reads the whole file,
  so a JPEG over 512 MiB is exit 4; images are bounded by the pixel limit of `media`, videos by
  the limits of `keyframes.py`, metadata by exiftool's output limit.
- **Thumbnails and keyframes are stored by sha8:** two measured subjects whose sha256 share the
  first 8 hex digits are refused (exit 2) instead of overwriting each other's files.
- Pillow `UserWarning`s (skipped corrupt tags) are silenced while a file is measured (M2-01
  follow-up); the decompression-bomb guard is unaffected.
- Tests were written together with the implementation rather than strictly before it; a
  mutation check (removing the Cf/Zl/Zp filter) fails 4 of them.

## Outcome

`scripts/intake.py` (`irr.intake/1`, `run_intake()`), models `ToolVersions`, `IntakeFile`,
`IntakeResult` (with `MediaType`, `IntakeNote`, consistency validators) in
`irr_common/intake_model.py`, helpers `media.inspect_image` and `media.decodes`,
`c2pa_read.sdk_version`, `c2pa_trust.load_source_types`, `metadata.usable_exiftool_version`.
Beyond the spec: reserved `--out` paths and the sha8 collision refusal. Tests: `tests/test_intake.py` (every acceptance criterion,
both metadata extractors for hostile text, refusals before writing, HEIF, generative edits in
both forms and in an ingredient) and two tests in `tests/test_irr_common_media.py`.
`docs/ARCHITECTURE.md`: inventory, data flow (`board.py init` before `intake.py`), run layout.

## Follow-ups

- A failure while measuring a later file (an undecodable image, exit 2) leaves the thumbnails
  and keyframes of the earlier files in `intake/` without an envelope that names them; they
  are not outputs and a rerun replaces them - by: any.
- (reviewer) `ToolVersions` records no Pillow or numpy version, though `ImageInfo` hashes are
  reproducible with the same Pillow build only; M3 matching may need it - by: M3-00.
- (reviewer) `clean_text` removes the categories the spec names (Cc, Cf, Zl, Zp); invisible
  characters of other categories (U+3164 Hangul filler, variation selectors, unassigned code
  points) pass. Consider widening it with the M3 page-text rules - by: M3-00.
- Error messages of `board_store.subject_file` echo the `--file` argument uncleaned; it is the
  caller's own argument, not file text - by: any.
- M2-05 follow-up on `--out` into another video's keyframes directory: intake always uses the
  default `intake/keyframes/<sha8>/` and refuses sha8 collisions, so intake cannot cause it;
  `keyframes.py --out` still can - by: any.
