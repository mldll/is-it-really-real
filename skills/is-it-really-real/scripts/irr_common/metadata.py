"""EXIF, XMP, IPTC, PNG text and QuickTime metadata of a subject file, and its AI declarations.

`read_metadata` reads the file with exiftool, or with Pillow when exiftool is missing (fewer
fields: EXIF, the first XMP packet and PNG text chunks), and returns a bounded, normalised
`MetadataResult`: capture fields, every tag as untrusted data, and the AI declarations found by
the closed rule list in `data/ai-metadata.json` (ADR-0013 section 3), from which `META_AI`
(M2-07) is computed.

Metadata is written by whoever last saved the file. A capture time, a camera model or an AI
declaration says what the file claims; none of it proves how, when or where the picture was
made, and missing metadata proves nothing either. `Software` and `CreatorTool` are reported,
never interpreted.
"""

import json
import math
import re
import subprocess
import warnings
import xml.etree.ElementTree as ET  # packets are size- and DTD-checked before parsing
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated, TypeGuard

from PIL import ExifTags, Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from irr_common.cli import BadInputError, RefusedError, UnavailableError
from irr_common.envelope import parse_json_bytes
from irr_common.hashing import sha256_file
from irr_common.intake_model import (
    MAX_SOURCE_TYPES,
    MAX_TAGS,
    MAX_VALUE_CHARS,
    AiDeclaration,
    AiRule,
    CaptureFields,
    MetadataNote,
    MetadataResult,
)

# Importing `media` also sets Pillow's own pixel guard (`Image.MAX_IMAGE_PIXELS`) to its limit.
from irr_common.media import DECODE_FORMATS, MAX_IMAGE_PIXELS
from irr_common.tools import OutputLimitError, ToolOutputError, install_hint, run_tool
from irr_common.untrusted import (
    EXIF_DATETIME_RE,
    OFFSET_RE,
    TAG_KEY_RE,
    bounded_text,
    matches,
    normalise_source_type,
)

# Older versions have known flaws when reading untrusted files: CVE-2021-22204 (DjVu
# annotations run as Perl, fixed in 12.24) and CVE-2022-23935 (a file name ending in "|" is
# opened as a pipe, fixed in 12.38).
EXIFTOOL_MIN_VERSION = "12.38"
EXIFTOOL_TIMEOUT_S = 60.0
# A version probe waits only on a slow or hung start: 10 s timed out on a loaded Windows machine
# (Perl start, antivirus scan) while the probe itself takes well under a second.
EXIFTOOL_VERSION_TIMEOUT_S = 30.0
EXIFTOOL_MAX_OUTPUT_BYTES = 32 * 1024 * 1024
MAX_XMP_BYTES = 1024 * 1024
# exiftool reads these arguments, then the file name, from stdin (`-@ -`): Windows recodes
# command-line arguments to the ANSI code page, which loses non-ASCII file names, and exiftool
# recommends a UTF-8 argument file instead (`-charset filename=utf8` must come before `-@`).
EXIFTOOL_COMMAND = ("-charset", "filename=utf8", "-@", "-")
EXIFTOOL_ARGS = ("-j", "-G1", "-a", "-n", "--")

NOTE_XMP_TOO_LARGE: MetadataNote = "XMP packet larger than 1 MiB not parsed"
NOTE_XMP_NOT_TEXT: MetadataNote = "XMP packet is not UTF-8 or UTF-16 text; not parsed"
NOTE_XMP_DTD: MetadataNote = "XMP packet with a DTD or entity declaration not parsed"
NOTE_XMP_MALFORMED: MetadataNote = "XMP packet is not well-formed XML; not parsed"
NOTE_EXIFTOOL_ERROR: MetadataNote = (
    "exiftool reported an error reading the file; tags may be incomplete"
)
NOTE_EXIFTOOL_WARNING: MetadataNote = "exiftool reported a warning reading the file"

RULES_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "ai-metadata.json"

# Groups that describe the copy on disk (name, dates, permissions) or exiftool itself.
_SKIPPED_GROUPS = frozenset({"ExifTool", "System"})
_BINARY_PREFIX = "(Binary data "
# Integers beyond this many digits stay text: they are not measurements, and JSON readers that
# use doubles would change them (and Python refuses more than 4300 digits).
_MAX_INT_DIGITS = 15

_DATETIME_FIELD = "ExifIFD:DateTimeOriginal"
# A video's creation time in its QuickTime header: UTC by the QuickTime format (B-053, M3-11).
_QUICKTIME_CREATE_FIELD = "QuickTime:CreateDate"
_OFFSET_FIELD = "ExifIFD:OffsetTimeOriginal"
_TEXT_FIELDS = {
    "make": "IFD0:Make",
    "model": "IFD0:Model",
    "software": "IFD0:Software",
    "creator_tool": "XMP-xmp:CreatorTool",
}

RawScalar = int | float | bool | str | None
RawValue = RawScalar | list[RawScalar]

# Exceptions Pillow raises on malformed files (as in `irr_common.media`).
_PILLOW_ERRORS = (
    OSError,
    ValueError,
    SyntaxError,
    EOFError,
    IndexError,
    KeyError,
    TypeError,
    RuntimeError,
    Image.DecompressionBombError,
)

_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
# exiftool's family-1 group names for common XMP namespaces, so both extractors use one key.
_XMP_GROUPS = {
    "http://iptc.org/std/Iptc4xmpExt/2008-02-29/": "XMP-iptcExt",
    "http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/": "XMP-iptcCore",
    "http://ns.adobe.com/xap/1.0/": "XMP-xmp",
    "http://ns.adobe.com/xap/1.0/mm/": "XMP-xmpMM",
    "http://purl.org/dc/elements/1.1/": "XMP-dc",
    "http://ns.adobe.com/photoshop/1.0/": "XMP-photoshop",
    "http://ns.adobe.com/exif/1.0/": "XMP-exif",
    "http://ns.adobe.com/tiff/1.0/": "XMP-tiff",
}
_XMP_OTHER_GROUP = "XMP"


# --- Rule list ------------------------------------------------------------------------------


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class XmpSourceTypeRule(_Frozen):
    field: str
    uri_prefix: str
    ai_generated_terms: Annotated[list[str], Field(min_length=1)]


class PngParametersRule(_Frozen):
    field: str
    contains_all: Annotated[list[str], Field(min_length=1)]


class PngPromptWorkflowRule(_Frozen):
    fields: Annotated[list[str], Field(min_length=2, max_length=2)]
    max_bytes: Annotated[int, Field(gt=0)]


class _RuleSet(_Frozen):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    xmp_digital_source_type: XmpSourceTypeRule = Field(alias="xmp-digital-source-type")
    png_parameters: PngParametersRule = Field(alias="png-parameters")
    png_prompt_workflow: PngPromptWorkflowRule = Field(alias="png-prompt-workflow")


class AiMetadataRules(_Frozen):
    """The closed rule list of ADR-0013 section 3: parameters only; the rules are code here."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    schema_: str = Field(alias="schema", pattern=r"^irr\.ai-metadata-rules/1$")
    version: Annotated[int, Field(ge=1)]
    source: dict[str, str]
    rules: _RuleSet


@cache
def load_ai_rules() -> AiMetadataRules:
    """The bundled rule list. A missing or malformed file is a broken install (exit 70)."""
    try:
        return AiMetadataRules.model_validate(parse_json_bytes(RULES_PATH.read_bytes(), "rules"))
    except (OSError, BadInputError, ValidationError) as err:
        raise RuntimeError(f"broken skill install: {RULES_PATH}: {err}") from err


def ai_rules_sha256() -> str:
    """sha256 of `data/ai-metadata.json`, recorded by intake and compared by the predicate."""
    return sha256_file(RULES_PATH)


# --- exiftool -------------------------------------------------------------------------------


def exiftool_version(exe: str) -> str:
    """The version `exe -ver` prints (for example "12.76"); UnavailableError (exit 3) if none."""
    hint = install_hint("exiftool")
    try:
        done = run_tool([exe, "-ver"], timeout_s=EXIFTOOL_VERSION_TIMEOUT_S, max_output_bytes=4096)
    except subprocess.TimeoutExpired as err:
        raise UnavailableError(
            f"exiftool -ver timed out after {EXIFTOOL_VERSION_TIMEOUT_S:g}s", hint=hint
        ) from err
    except (OSError, ToolOutputError) as err:
        raise UnavailableError(f"exiftool cannot run: {err}", hint=hint) from err
    version = done.stdout.decode("ascii", "replace").strip()
    if done.returncode != 0 or not re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}", version):
        raise UnavailableError(f"exiftool -ver gave no version (exit {done.returncode})", hint=hint)
    return version


def usable_exiftool_version(exe: str) -> str:
    """`exiftool_version`, refusing (UnavailableError, exit 3) a version older than
    EXIFTOOL_MIN_VERSION, which has known flaws reading untrusted files."""
    version = exiftool_version(exe)
    if Decimal(version) < Decimal(EXIFTOOL_MIN_VERSION):
        raise UnavailableError(
            f"exiftool {version} is older than {EXIFTOOL_MIN_VERSION} and has known flaws "
            "reading untrusted files (CVE-2021-22204, CVE-2022-23935)",
            hint=install_hint("exiftool"),
        )
    return version


def _exiftool_tags(exe: str, path: Path) -> tuple[dict[str, RawValue], int, list[MetadataNote]]:
    """Run exiftool on `path`; return its tags (system groups removed), dropped count, notes."""
    name = str(path.absolute())
    if "\n" in name or "\r" in name:
        raise BadInputError(f"file name contains a line break: {path.name!r}")
    argfile = "\n".join([*EXIFTOOL_ARGS, name]) + "\n"
    hint = install_hint("exiftool")
    try:
        done = run_tool(
            [exe, *EXIFTOOL_COMMAND],
            timeout_s=EXIFTOOL_TIMEOUT_S,
            max_output_bytes=EXIFTOOL_MAX_OUTPUT_BYTES,
            input_bytes=argfile.encode("utf-8", "surrogateescape"),
        )
    except subprocess.TimeoutExpired as err:
        raise UnavailableError(
            f"exiftool timed out after {EXIFTOOL_TIMEOUT_S:g}s on {path.name}", hint=hint
        ) from err
    except OutputLimitError as err:
        raise RefusedError(
            f"exiftool output for {path.name} exceeds {EXIFTOOL_MAX_OUTPUT_BYTES} bytes",
            hint="the limit guards against files stuffed with metadata",
        ) from err
    except (OSError, ToolOutputError) as err:
        raise UnavailableError(f"exiftool cannot run: {err}", hint=hint) from err
    first = done.stderr.decode("utf-8", "replace").strip().splitlines()[:1]
    failed = UnavailableError(
        f"exiftool failed (exit {done.returncode}): {first[0][:200] if first else 'no message'}",
        hint=hint,
    )
    # exiftool prints number-like text unquoted: huge integers, 1e999 and NaN stay text and
    # duplicate keys keep the first value, so no file can turn its metadata into exit 3.
    try:
        parsed = json.loads(
            done.stdout.decode("utf-8", "replace"),
            object_pairs_hook=_first_key_wins,
            parse_int=_int_or_text,
            parse_float=_float_or_text,
            parse_constant=str,
        )
    except (ValueError, RecursionError) as err:
        if done.returncode != 0:
            raise failed from err
        raise UnavailableError(f"exiftool output is not JSON: {err}", hint=hint) from err
    if not (isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict)):
        if done.returncode != 0:
            raise failed
        raise UnavailableError("exiftool output is not one JSON object per file", hint=hint)
    record: dict[str, object] = parsed[0]
    # exiftool exits 1 for a file it cannot fully read (empty, format error) but still prints
    # its object with `ExifTool:Error`: the file, not the tool, is at fault, so the tags it
    # found are kept with a note. A non-zero exit without that is a failing tool (exit 3).
    if done.returncode != 0 and "ExifTool:Error" not in record:
        raise failed
    notes: list[MetadataNote] = []
    if "ExifTool:Error" in record:
        notes.append(NOTE_EXIFTOOL_ERROR)
    if "ExifTool:Warning" in record:
        notes.append(NOTE_EXIFTOOL_WARNING)
    tags: dict[str, RawValue] = {}
    dropped = 0
    for key, value in record.items():
        if key == "SourceFile" or key.split(":", 1)[0] in _SKIPPED_GROUPS:
            continue
        if isinstance(value, str) and value.startswith(_BINARY_PREFIX):
            continue
        if not matches(TAG_KEY_RE, key) or not _is_raw_value(value):
            dropped += 1
            continue
        tags[key] = value
    return tags, dropped, notes


def _first_key_wins(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        result.setdefault(key, value)
    return result


def _int_or_text(text: str) -> int | str:
    return text if len(text.lstrip("-")) > _MAX_INT_DIGITS else int(text)


def _float_or_text(text: str) -> float | str:
    value = float(text)
    return value if math.isfinite(value) else text


def _is_scalar(value: object) -> bool:
    return value is None or isinstance(value, bool | int | float | str)


def _is_raw_value(value: object) -> TypeGuard[RawValue]:
    if isinstance(value, list):
        return all(_is_scalar(item) for item in value)
    return _is_scalar(value)


# --- Pillow ---------------------------------------------------------------------------------


def _pillow_tags(path: Path) -> tuple[dict[str, RawValue], int, list[MetadataNote]] | None:
    """EXIF, XMP and PNG text read with Pillow, or None when Pillow cannot open the file."""
    Image.init()
    formats = [name for name in DECODE_FORMATS if name in Image.OPEN]
    try:
        with warnings.catch_warnings():
            # Bomb warnings (the pixels are never decoded here) and "corrupt EXIF" warnings.
            warnings.simplefilter("ignore")
            with Image.open(path, formats=formats) as img:
                exif = _exif_without_decoding(img)
                ifds = {
                    "IFD0": (dict(exif), ExifTags.TAGS),
                    "ExifIFD": (dict(exif.get_ifd(ExifTags.IFD.Exif)), ExifTags.TAGS),
                    "GPS": (dict(exif.get_ifd(ExifTags.IFD.GPSInfo)), ExifTags.GPSTAGS),
                }
                xmp = img.info.get("xmp")
                png_text = _png_text(img) if img.format == "PNG" else {}
    except _PILLOW_ERRORS:
        return None
    tags: dict[str, RawValue] = {}
    dropped = 0
    notes: list[MetadataNote] = []
    for group, (entries, names) in ifds.items():
        for tag_id, value in sorted(entries.items()):
            name = names.get(tag_id)
            if name is None or tag_id in (ExifTags.IFD.Exif, ExifTags.IFD.GPSInfo):
                continue  # unknown tags (exiftool hides them too) and IFD pointers
            dropped += _put(tags, f"{group}:{name}", _exif_value(group, name, value))
    if isinstance(xmp, str):
        xmp = xmp.encode("utf-8", "surrogateescape")
    if isinstance(xmp, bytes):
        xmp_dropped, note = _parse_xmp(xmp, tags)
        dropped += xmp_dropped
        if note:
            notes.append(note)
    for keyword, text in sorted(png_text.items()):
        if keyword == "XML:com.adobe.xmp":
            continue  # the XMP packet, parsed above
        # As exiftool spells keywords (words capitalised, other characters dropped):
        # "parameters", "Parameters" and "parameters " all become PNG:Parameters.
        name = "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9_-]+", keyword))
        dropped += _put(tags, f"PNG:{name}", str(text))
    return tags, dropped, notes


def _exif_without_decoding(img: Image.Image) -> Image.Exif:
    """The EXIF block. For PNG only an eXIf chunk before the pixel data is read: Pillow's
    `getexif` decodes the whole image to look for one after it."""
    if img.format != "PNG":
        return img.getexif()
    exif = Image.Exif()
    raw = img.info.get("exif")
    if isinstance(raw, bytes):
        try:
            exif.load(raw)
        except _PILLOW_ERRORS:
            return Image.Exif()  # a malformed block costs the EXIF fields, not the rest
    return exif


def _png_text(img: Image.Image) -> dict[str, str]:
    """PNG text chunks. Chunks after the pixel data need a decode, done only within the pixel
    limit and kept only if it succeeds; otherwise the chunks before the pixel data are used.
    For an animated PNG, Pillow's text is empty after `load()`, so chunks after the pixel data
    are not returned (exiftool reads them)."""
    before = {str(key): value for key, value in img.info.items() if isinstance(value, str)}
    width, height = img.size
    if width * height > MAX_IMAGE_PIXELS:
        return before
    try:
        return {str(key): str(value) for key, value in getattr(img, "text", {}).items()}
    except _PILLOW_ERRORS:
        return before


_DROP = object()
_SKIP = object()


def _put(tags: dict[str, RawValue], key: str, value: object) -> int:
    """Store `value` under `key` unless refused (returns 1) or skipped; the first key wins."""
    if value is _SKIP:
        return 0
    if value is _DROP or not matches(TAG_KEY_RE, key) or not _is_raw_value(value):
        return 1
    tags.setdefault(key, value)
    return 0


def _number(value: object) -> float | int | None:
    """A finite number from a Pillow EXIF value (int, float, IFDRational), else None."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return number if math.isfinite(number) else None


def _exif_value(group: str, name: str, value: object) -> object:
    """A Pillow EXIF value in the form exiftool -n gives (GPS degrees as decimals)."""
    if group == "GPS" and name in ("GPSLatitude", "GPSLongitude"):
        if not isinstance(value, tuple) or len(value) != 3:
            return _DROP
        parts = [_number(part) for part in value]
        if any(part is None for part in parts):
            return _DROP
        degrees, minutes, seconds = (float(p) for p in parts if p is not None)
        return degrees + minutes / 60 + seconds / 3600
    if group == "GPS" and name == "GPSAltitudeRef" and isinstance(value, bytes):
        return value[0] if len(value) == 1 else _DROP
    if isinstance(value, bytes):
        return _SKIP  # binary (undefined) fields: exiftool shows a placeholder, dropped too
    if isinstance(value, str):
        return value
    if isinstance(value, tuple):
        items = [_number(item) for item in value]
        return _DROP if any(item is None for item in items) else items
    number = _number(value)
    return _DROP if number is None else number


def _parse_xmp(packet: bytes, tags: dict[str, RawValue]) -> tuple[int, MetadataNote | None]:
    """Simple XMP properties into `tags` (exiftool keys); returns (dropped, note or None).

    Packets above 1 MiB, not UTF-8 or UTF-16 (with a byte-order mark), or with a DTD or entity
    declaration, are not parsed. The check and the parser see the same decoded text (expat
    ignores the encoding a declaration names for text input), so no encoding can hide a
    declaration from the check. Structures are skipped (Pillow-path results have fewer fields
    than exiftool's).
    """
    if len(packet) > MAX_XMP_BYTES:
        return 0, NOTE_XMP_TOO_LARGE
    try:
        if packet.startswith((b"\xfe\xff", b"\xff\xfe")):
            text = packet.decode("utf-16")
        else:
            text = packet.decode("utf-8")
    except UnicodeDecodeError:
        return 0, NOTE_XMP_NOT_TEXT
    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        return 0, NOTE_XMP_DTD
    try:
        root = ET.fromstring(text.strip("\ufeff\x00 \t\r\n"))  # noqa: S314 - checked above
    except (ET.ParseError, ValueError, LookupError):
        return 0, NOTE_XMP_MALFORMED
    dropped = 0
    for rdf in root.iter(f"{_RDF}RDF"):
        for desc in rdf.findall(f"{_RDF}Description"):
            for attr, text in desc.attrib.items():
                if attr.startswith("{") and not attr.startswith(_RDF):
                    dropped += _put(tags, _xmp_key(attr), text)
            for prop in desc:
                value = _xmp_value(prop)
                if value is not _SKIP:
                    dropped += _put(tags, _xmp_key(prop.tag), value)
    return dropped, None


def _xmp_key(qualified: str) -> str:
    namespace, _, local = qualified[1:].partition("}")
    group = _XMP_GROUPS.get(namespace, _XMP_OTHER_GROUP)
    return f"{group}:{local[:1].upper()}{local[1:]}"


def _xmp_value(prop: ET.Element) -> object:
    """Text of a simple property, its `rdf:resource`, or the items of a Bag, Seq or Alt."""
    if not isinstance(prop.tag, str) or not prop.tag.startswith("{"):
        return _SKIP
    children = list(prop)
    if not children:
        return prop.text if prop.text is not None else prop.get(f"{_RDF}resource", "")
    if len(children) == 1 and children[0].tag in {f"{_RDF}{c}" for c in ("Bag", "Seq", "Alt")}:
        return [li.text or "" for li in children[0].findall(f"{_RDF}li") if not list(li)]
    return _SKIP  # a structure


# --- Result ---------------------------------------------------------------------------------


def read_metadata(path: Path, *, exiftool: str | None) -> MetadataResult:
    """Read the metadata of the file at `path` with exiftool (`exiftool` is its path) or Pillow.

    exiftool older than EXIFTOOL_MIN_VERSION, a failing or hanging exiftool, or output that is
    not JSON raise UnavailableError (exit 3); output above 32 MiB raises RefusedError (exit 4);
    a missing file BadInputError (exit 2). With `exiftool=None`, Pillow reads what it can; a
    file it cannot open (video, HEIC) gives `extractor: "none"` and empty fields.
    Deterministic for a given file and tool version.
    """
    if not path.is_file():
        raise BadInputError(f"not a file: {path}")
    if exiftool is None:
        read = _pillow_tags(path)
        if read is None:
            return _build("none", None, {}, 0, [])
        tags, dropped, notes = read
        return _build("pillow", None, tags, dropped, notes)
    version = usable_exiftool_version(exiftool)
    tags, dropped, notes = _exiftool_tags(exiftool, path)
    return _build("exiftool", version, tags, dropped, notes)


class _Cuts:
    """Counts what normalisation cut or refused while building one result."""

    def __init__(self, dropped: int) -> None:
        self.truncated = False
        self.dropped = dropped

    def text(self, value: str) -> object:
        bounded = bounded_text(value, MAX_VALUE_CHARS)
        self.truncated |= bounded.cut
        return bounded.text


def _as_text(value: RawValue) -> str:
    """A tag value as text; list items are joined with ", " (JSON spelling for null and bools)."""
    if isinstance(value, list):
        return ", ".join(item if isinstance(item, str) else json.dumps(item) for item in value)
    return str(value)


def _strings(value: RawValue | None) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _build(
    extractor: str,
    version: str | None,
    raw: Mapping[str, RawValue],
    dropped: int,
    notes: list[MetadataNote],
) -> MetadataResult:
    cuts = _Cuts(dropped)
    rules = load_ai_rules().rules
    field = rules.xmp_digital_source_type.field
    source_types = sorted({normalise_source_type(v) for v in _strings(raw.get(field))})
    if len(source_types) > MAX_SOURCE_TYPES:
        cuts.truncated = True
    tags: dict[str, object] = {}
    for key in sorted(raw)[:MAX_TAGS]:
        value = raw[key]
        tags[key] = cuts.text(_as_text(value)) if isinstance(value, str | list) else value
    if len(raw) > MAX_TAGS:
        cuts.truncated = True
    return MetadataResult.model_validate(
        {
            "extractor": extractor,
            "exiftool_version": version,
            "capture": _capture(raw, cuts),
            "xmp_digital_source_types": [
                cuts.text(value) for value in source_types[:MAX_SOURCE_TYPES]
            ],
            "ai_declarations": _declarations(raw, cuts),
            "tags": tags,
            "truncated": cuts.truncated,
            "dropped": cuts.dropped,
            "notes": notes,
        }
    )


def _capture(raw: Mapping[str, RawValue], cuts: _Cuts) -> CaptureFields:
    fields: dict[str, object] = {}
    when = raw.get(_DATETIME_FIELD)
    if when is not None:
        if isinstance(when, str) and matches(EXIF_DATETIME_RE, when) and _is_date(when):
            fields["datetime_original"] = when
        else:
            cuts.dropped += 1
    offset = raw.get(_OFFSET_FIELD)
    if offset is not None:
        if matches(OFFSET_RE, offset):
            fields["offset_time_original"] = offset
        else:
            cuts.dropped += 1
    for name, key in _TEXT_FIELDS.items():
        value = raw.get(key)
        if value is not None:
            fields[name] = cuts.text(_as_text(value))
    created = raw.get(_QUICKTIME_CREATE_FIELD)
    if isinstance(created, str) and created.startswith("0000:"):
        pass  # the format's "not set" value, written by many cameras: no time, nothing refused
    elif created is not None:
        if isinstance(created, str) and matches(EXIF_DATETIME_RE, created) and _is_date(created):
            day, clock = created.split(" ")
            fields["quicktime_create_date"] = f"{day.replace(':', '-')}T{clock}Z"
        else:
            cuts.dropped += 1
    for name, (key, ref_key, refs) in {
        "gps_lat": ("GPS:GPSLatitude", "GPS:GPSLatitudeRef", ("N", "S", 90.0)),
        "gps_lon": ("GPS:GPSLongitude", "GPS:GPSLongitudeRef", ("E", "W", 180.0)),
    }.items():
        if key in raw:
            coordinate = _coordinate(raw[key], raw.get(ref_key), refs)
            if coordinate is None:
                cuts.dropped += 1
            else:
                fields[name] = coordinate
    if "GPS:GPSAltitude" in raw:
        altitude = _altitude(raw["GPS:GPSAltitude"], raw.get("GPS:GPSAltitudeRef"))
        if altitude is None:
            cuts.dropped += 1
        else:
            fields["gps_alt_m"] = altitude
    return CaptureFields.model_validate(fields)


def _is_date(value: str) -> bool:
    try:
        datetime.strptime(value, "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return False
    return True


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _coordinate(value: object, ref: object, refs: tuple[str, str, float]) -> float | None:
    """Signed decimal degrees from an unsigned value and its N/S or E/W reference."""
    positive, negative, limit = refs
    number = _finite(value)
    if number is None or ref not in (positive, negative) or abs(number) > limit:
        return None
    return round(-abs(number) if ref == negative else abs(number), 7)


def _altitude(value: object, ref: object) -> float | None:
    """Metres above sea level; reference 1 means below. A missing reference means above."""
    number = _finite(value)
    if number is None or ref not in (None, 0, 1):
        return None
    return round(-abs(number) if ref == 1 else abs(number), 3)


def _declarations(raw: Mapping[str, RawValue], cuts: _Cuts) -> list[AiDeclaration]:
    """Apply the closed rule list (ADR-0013 section 3) to the untruncated values."""
    rules = load_ai_rules().rules
    found: list[tuple[AiRule, str, str]] = []
    xmp = rules.xmp_digital_source_type
    for value in _strings(raw.get(xmp.field)):
        # `https`, a trailing slash or a bare term name the same type (ADR-0017 section 1).
        term = normalise_source_type(value).removeprefix(xmp.uri_prefix)
        if term in xmp.ai_generated_terms:
            found.append(("xmp-digital-source-type", xmp.field, value))
    params = rules.png_parameters
    text = raw.get(params.field)
    if isinstance(text, str) and all(marker in text for marker in params.contains_all):
        found.append(("png-parameters", params.field, text))
    pw = rules.png_prompt_workflow
    values = [raw.get(field) for field in pw.fields]
    if all(_is_json_object(value, pw.max_bytes) for value in values):
        found.extend(
            ("png-prompt-workflow", field, str(value))
            for field, value in zip(pw.fields, values, strict=True)
        )
    return [
        AiDeclaration.model_validate({"rule": rule, "field": field, "value": cuts.text(value)})
        for rule, field, value in sorted(set(found))
    ]


def _is_json_object(value: object, max_bytes: int) -> bool:
    if not isinstance(value, str):
        return False
    data = value.encode("utf-8", "replace")
    if len(data) > max_bytes:
        return False
    try:
        return isinstance(parse_json_bytes(data, "PNG text"), dict)
    except BadInputError:
        return False
