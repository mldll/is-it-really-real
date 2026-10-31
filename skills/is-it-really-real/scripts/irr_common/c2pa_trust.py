"""The C2PA trust anchors bundled with the skill (`data/c2pa/`, ADR-0013 sections 1 and 8).

The only reader of `data/c2pa/*.pem`, and the reader of the source-type sets in
`data/c2pa/source-types.json` (ADR-0013 section 2). Standard library only, so the gate
predicates (M2-07) can compare an intake record's `trust_list_sha256` with the installed lists
without importing the C2PA SDK, and `board.py` never loads it. Tests reach the anchors through
this module (monkeypatching `load_trust_anchors`); no CLI flag or environment variable changes
them, so an agent cannot make the skill trust a CA of its own.

The lists are a snapshot (`data/c2pa/README.md`). Being on them says that the C2PA
conformance programme admitted a CA, not that a picture signed under it is truthful.
"""

import hashlib
import json
from functools import cache
from pathlib import Path

TRUST_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "c2pa"
TRUST_LIST = TRUST_DIR / "C2PA-TRUST-LIST.pem"
TSA_TRUST_LIST = TRUST_DIR / "C2PA-TSA-TRUST-LIST.pem"
SOURCE_TYPES = TRUST_DIR / "source-types.json"
SOURCE_TYPE_SETS = ("ai_generated", "ai_involved", "capture", "capture_compatible")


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


@cache
def load_source_types() -> dict[str, frozenset[str]]:
    """The digital source type sets of ADR-0013 section 2 (`data/c2pa/source-types.json`).

    Keys `ai_generated`, `ai_involved`, `capture` and `capture_compatible` (the only types a
    store may hold for `C2PA_CAPTURE`, ADR-0017 section 1), each a set of full IPTC URIs. A missing
    or malformed file is a broken install (RuntimeError, exit 70). Membership says which
    words a signer used, not that the declaration is true.
    """
    try:
        doc = json.loads(SOURCE_TYPES.read_text(encoding="utf-8"))
        sets = doc["sets"]
        result = {name: frozenset(sets[name]) for name in SOURCE_TYPE_SETS}
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise RuntimeError(f"broken skill install: {SOURCE_TYPES}: {err}") from err
    if not all(isinstance(uri, str) for values in result.values() for uri in values):
        raise RuntimeError(f"broken skill install: {SOURCE_TYPES}: source types must be strings")
    return result
