"""The C2PA trust anchors bundled with the skill (`data/c2pa/`, ADR-0013 sections 1 and 8).

The only reader of `data/c2pa/*.pem`, and the reader of the source-type sets in
`data/c2pa/source-types.json` (ADR-0013 section 2, ADR-0022) and of their hash. Standard library
only, so the gate predicates (M2-07) can compare an intake record's `trust_list_sha256` and
`source_types_sha256` with the installed data without importing the C2PA SDK, and `board.py`
never loads it. Tests reach the anchors through this module (monkeypatching
`load_trust_anchors`); no CLI flag or environment variable changes them, so an agent cannot
make the skill trust a CA of its own.

The lists are a snapshot (`data/c2pa/README.md`). Being on them says that the C2PA
conformance programme admitted a CA, not that a picture signed under it is truthful.
"""

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

TRUST_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "c2pa"
TRUST_LIST = TRUST_DIR / "C2PA-TRUST-LIST.pem"
TSA_TRUST_LIST = TRUST_DIR / "C2PA-TSA-TRUST-LIST.pem"
SOURCE_TYPES = TRUST_DIR / "source-types.json"
SOURCE_TYPE_SETS = ("ai_generated", "ai_involved", "capture", "capture_compatible", "known_other")


@cache
def _read(path: Path) -> str:
    try:
        text = path.read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError) as err:
        raise RuntimeError(f"broken skill install: {path}: {err}") from err
    if "-----BEGIN CERTIFICATE-----" not in text:
        raise RuntimeError(f"broken skill install: {path} holds no certificate")
    return text


def load_trust_anchors() -> str:
    """PEM text of the bundled C2PA Trust List: the anchors for manifest signers."""
    return _read(TRUST_LIST)


def load_tsa_anchors() -> str:
    """PEM text of the bundled C2PA TSA Trust List: the anchors for time-stamp signers."""
    return _read(TSA_TRUST_LIST)


def anchors_sha256(trust_pem: str, tsa_pem: str) -> str:
    """One sha256 over both anchor lists (each hashed as UTF-8, then the two digests combined).

    Equal values mean the same anchors were used; intake records it and the predicate compares
    it with `trust_anchors_sha256()` (ADR-0013 section 8).
    """
    parts = [hashlib.sha256(pem.encode("utf-8")).hexdigest() for pem in (trust_pem, tsa_pem)]
    return hashlib.sha256(f"c2pa-trust {parts[0]}\nc2pa-tsa {parts[1]}\n".encode()).hexdigest()


def trust_anchors_sha256() -> str:
    """`anchors_sha256` of the anchors in use: the bundled lists, unless a test replaced them."""
    return anchors_sha256(load_trust_anchors(), load_tsa_anchors())


@dataclass(frozen=True)
class _SourceTypeTable:
    sha256: str
    sets: dict[str, frozenset[str]]
    notes: dict[str, str]


@cache
def _table(path: str, mtime_ns: int, size: int) -> _SourceTypeTable:
    """The parsed source-type table at `path`, read once per modification time and size (a
    rewrite that keeps both is not seen within one process; CLI processes are short-lived)."""
    file = Path(path)
    try:
        raw = file.read_bytes()
        doc = json.loads(raw.decode("utf-8"))
        sets = doc["sets"]
        result = {name: frozenset(sets[name]) for name in SOURCE_TYPE_SETS}
        notes = doc["notes"]
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise RuntimeError(f"broken skill install: {file}: {err}") from err
    if not all(isinstance(uri, str) for values in result.values() for uri in values):
        raise RuntimeError(f"broken skill install: {file}: source types must be strings")
    if not isinstance(notes, dict) or not all(
        isinstance(uri, str) and isinstance(text, str) and text for uri, text in notes.items()
    ):
        raise RuntimeError(f"broken skill install: {file}: notes must map types to text")
    other = result["known_other"]
    if set(notes) != other:
        raise RuntimeError(f"broken skill install: {file}: notes must cover known_other exactly")
    if other & (result["capture_compatible"] | result["ai_involved"] | result["ai_generated"]):
        raise RuntimeError(f"broken skill install: {file}: known_other overlaps another set")
    return _SourceTypeTable(hashlib.sha256(raw).hexdigest(), result, dict(sorted(notes.items())))


def _installed_table() -> _SourceTypeTable:
    try:
        stat = SOURCE_TYPES.stat()
    except OSError as err:
        raise RuntimeError(f"broken skill install: {SOURCE_TYPES}: {err}") from err
    return _table(str(SOURCE_TYPES), stat.st_mtime_ns, stat.st_size)


def load_source_types() -> dict[str, frozenset[str]]:
    """The digital source type sets of `data/c2pa/source-types.json` (ADR-0013 section 2,
    ADR-0017 section 1, ADR-0022), each a set of full IPTC URIs.

    `ai_generated`, `ai_involved` (also the generative edits `compositeSynthetic` and
    `compositeWithTrainedAlgorithmicMedia`), `capture`, `capture_compatible` (the only types a
    store may hold for `C2PA_CAPTURE`) and `known_other` (informational: terms that block
    capture and give no AI tag, named with their meaning in `intake.md`; disjoint from the
    other sets). A missing or malformed file is a broken install (RuntimeError, exit 70). The
    file is re-read when its modification time or size changes (a rewrite keeping both within
    one process is not seen); `source_type_snapshot()` gives the sets with their hash. Membership
    says which words a signer used, not that the declaration is true.
    """
    return dict(_installed_table().sets)


def load_source_type_notes() -> dict[str, str]:
    """The IPTC meaning of each `known_other` type (full URI to one line of text), sorted by URI.

    For people reading `intake.md`; no gate reads it. The text quotes the IPTC vocabulary as
    `source-types.json` names it and says what a signer declared, not what was done.
    """
    return dict(_installed_table().notes)


def source_type_snapshot() -> tuple[str, dict[str, frozenset[str]]]:
    """`source_types_sha256()` and `load_source_types()` from one read of the table.

    A reader that compares a recorded hash and then applies the sets takes both from here, so
    a table replaced between the two steps cannot pair one table's hash with another's sets.
    """
    table = _installed_table()
    return table.sha256, dict(table.sets)


def source_types_sha256() -> str:
    """sha256 of the installed `data/c2pa/source-types.json` bytes.

    Intake records it as `tools.source_types_sha256`; the intake predicate gives no tags from a
    record whose value differs (ADR-0022, ADR-0013 section 8). Equal values mean the same
    table, nothing about any file.
    """
    return _installed_table().sha256
