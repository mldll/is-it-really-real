# M2-06: `intake.py` orchestrator (`intake.json` + `intake.md`)

- Status: ready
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

## Outcome

## Follow-ups
