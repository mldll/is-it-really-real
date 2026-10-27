# M2-02: Metadata extraction (exiftool, Pillow fallback) and AI declarations

- Status: ready
- Tags: none
- Depends on: M2-09, M2-01
- Read first: `docs/decisions/0013-c2pa-and-metadata-gates.md` (section 3),
  `docs/SCRIPT-CONTRACT.md` (sections 4, 6, 9, 11), `docs/DATA-SOURCES.md` (exiftool),
  `scripts/doctor.py` (tool lookup and version probing), `tests/fixtures/make_fixtures.py`

## Goal

`irr_common/metadata.py` reads a subject file's EXIF, XMP, IPTC, PNG text and QuickTime
metadata with exiftool, or with Pillow when exiftool is missing, and returns a bounded,
normalised result: capture fields, all tags as untrusted data, and the AI declarations defined
by the closed rule list of ADR-0013 section 3. `META_AI` (M2-07) is computed from these
declarations.

## Deliverables

- `irr_common/metadata.py` (new): `read_metadata`, `exiftool_version`.
- `irr_common/tools.py` (new): `run_tool` (argument list, timeout, output limit, kills the
  process tree on timeout with the Windows branch `doctor.py` has today) and `install_hint`;
  the hint table and the timed subprocess code move here from `scripts/doctor.py`, which then
  imports them (its tests stay green). `keyframes.py` (M2-05) uses the same helpers.
- `irr_common/intake_model.py`: `MetadataResult`, `CaptureFields`, `AiDeclaration`.
- `irr_common/untrusted.py` (new): patterns and `bounded_text` for strings read from files.
- `skills/is-it-really-real/data/ai-metadata.json` (rule list, versioned) and its row in
  `data/README.md` (source: IPTC Digital Source Type vocabulary URL, verified date).
- `tests/test_irr_common_metadata.py`; fixtures: a JPEG with XMP `DigitalSourceType` set to
  `digitalCapture` (not AI), a PNG with ComfyUI-style `prompt` and `workflow` chunks, a JPEG
  with a non-ASCII file name; generated in the test from `make_fixtures` outputs.
- `docs/DATA-SOURCES.md` exiftool row: minimum version and invocation.

## Interface

```python
EXIFTOOL_MIN_VERSION = "12.38"   # verify: CVE-2021-22204 (DjVu, fixed 12.24) and
                                 # CVE-2022-23935 (file name ending in "|", fixed 12.38)
EXIFTOOL_TIMEOUT_S = 60
MAX_TAGS = 2000
MAX_VALUE_CHARS = 1000

def exiftool_version(exe: str) -> str            # `exiftool -ver`, timeout 10 s
def read_metadata(path: Path, *, exiftool: str | None) -> MetadataResult

class AiDeclaration(BaseModel):     # frozen
    rule: Literal["xmp-digital-source-type", "png-parameters", "png-prompt-workflow"]
    field: str                      # a TAG_KEY_RE key, e.g. "XMP-iptcExt:DigitalSourceType"
    value: UntrustedText            # truncated to MAX_VALUE_CHARS

class CaptureFields(BaseModel):     # every field optional
    datetime_original: str | None   # EXIF form only (EXIF_DATETIME_RE), else None
    offset_time_original: str | None  # OFFSET_RE only, else None
    make, model, software, creator_tool: UntrustedText | None
    gps_lat, gps_lon: float | None  # decimal degrees, WGS84 (exiftool -n)
    gps_alt_m: float | None

class MetadataResult(BaseModel):
    extractor: Literal["exiftool", "pillow", "none"]
    exiftool_version: str | None
    capture: CaptureFields
    xmp_digital_source_types: list[UntrustedText] # raw values, sorted, deduplicated, max 16
    ai_declarations: list[AiDeclaration]          # sorted by (rule, field)
    tags: dict[str, int | float | bool | None | UntrustedText]  # strings only as UntrustedText
    truncated: bool                               # tags or values were cut
    dropped: int                                  # values or keys refused by a pattern
```

**Strings from the file (design rule 6).** Every string that comes from the file is either
validated against a strict pattern (and dropped, counted in `dropped`, when it does not match)
or stored as `UntrustedText` with a length limit; never as a plain unbounded `str`. Patterns
(in `irr_common/untrusted.py`, new, shared with M2-03): `TAG_KEY_RE =
^[A-Za-z0-9_-]{1,64}:[A-Za-z0-9_-]{1,128}$` (tag keys; XMP property names come from the file),
`EXIF_DATETIME_RE = ^[0-9]{4}:[0-9]{2}:[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$`, `OFFSET_RE =
^[+-][0-9]{2}:[0-9]{2}$`. `untrusted.py` also provides `bounded_text(value, max_chars) ->
UntrustedText` (truncates, sets a flag the caller turns into `truncated`).

- exiftool call: argument list
  `[exe, "-j", "-G1", "-a", "-n", "-charset", "filename=utf8", "--", <absolute path>]` (no
  `-struct`: structures arrive flattened, so every value is a JSON scalar)
  through `subprocess.run` (no shell), timeout `EXIFTOOL_TIMEOUT_S`, stdout limited to 32 MiB.
  Binary placeholders (`(Binary data ...)`) and the `SourceFile`/`ExifTool:*`/`System:*` groups
  are dropped from `tags` (system groups describe the copy in `input/`, not the media).
- `exiftool` older than `EXIFTOOL_MIN_VERSION` is refused: `UnavailableError` (exit 3) with the
  install hint from `irr_common.tools.install_hint`. A non-zero exit, timeout or unparsable
  output is exit 3 too.
- `exiftool=None` uses Pillow: EXIF (IFD0, Exif IFD, GPS IFD), the XMP packet (JPEG APP1,
  PNG `XML:com.adobe.xmp`, WebP `XMP `), PNG text chunks. XMP is parsed with
  `xml.etree.ElementTree` only when the packet is at most 1 MiB and contains no `<!DOCTYPE` or
  `<!ENTITY`; otherwise it is skipped with a note. Fields Pillow cannot read stay None. A file
  Pillow cannot open (video, HEIC) gives `extractor: "none"`.
- `ai_rules_sha256()` returns the sha256 of `data/ai-metadata.json`, which intake records
  (`tools.ai_rules_sha256`, M2-06) and the predicate compares (ADR-0013 section 8).
- Rules (`data/ai-metadata.json`, ADR-0013 section 3), applied to the result of either
  extractor: `xmp-digital-source-type` when a `DigitalSourceType` value (full IPTC URI or bare
  term, case-sensitive per IPTC) is in the AI-generated set; `png-parameters` when a PNG text
  `parameters` contains `Steps:` and `Sampler:`; `png-prompt-workflow` when PNG text `prompt`
  and `workflow` both parse (strict JSON, at most 1 MiB each) as objects. Nothing else is a
  declaration.

## Acceptance criteria

1. `camera.jpg` (both extractors): `datetime_original`, make, model and GPS equal
   `EXIF_VALUES`; no AI declaration.
2. The AI PNG fixture yields `xmp-digital-source-type` and `png-parameters` declarations with
   both extractors; the ComfyUI-style PNG yields `png-prompt-workflow`; the `digitalCapture`
   XMP JPEG and `no_meta.jpg` yield none.
3. A PNG `parameters` text without `Sampler:` is not a declaration; `prompt` text that is not a
   JSON object is not one.
4. Every string from the file is pattern-checked or an `UntrustedText` (a tag key with a space
   or a newline is dropped and counted; an offset `+01:00\nX` is dropped), values are cut at 1000 characters and
   `truncated` is set; more than 2000 tags are cut, sorted, with `truncated` set.
5. exiftool missing (`exiftool=None`): Pillow result, `extractor: "pillow"`; exiftool reporting
   version `12.30` (stub executable on PATH) is refused with exit 3 and the hint; a stub that
   sleeps past the timeout or prints non-JSON gives exit 3.
6. An XMP packet with `<!ENTITY` is not parsed (note, no declaration, no exception).
7. A non-ASCII file name (`café.jpg`) is read correctly by exiftool on Linux and Windows.
8. A video fixture yields QuickTime tags with exiftool and `extractor: "none"` without it.
9. Determinism: same file, same tool version → same result.

Tests that need exiftool use `requires_tool("exiftool")` (M2-09); Pillow-path tests run
everywhere.

## Out of scope

C2PA (M2-03). Interpreting `Software` or `CreatorTool` (reported, never a declaration). Writing
the metadata into an output envelope (M2-06).

## Decisions

## Outcome

## Follow-ups
