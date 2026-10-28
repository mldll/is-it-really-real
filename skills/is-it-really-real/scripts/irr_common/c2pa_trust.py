"""The C2PA trust anchors bundled with the skill (`data/c2pa/`, ADR-0013 sections 1 and 8).

The only reader of `data/c2pa/*.pem`. Standard library only, so the gate predicates (M2-07)
can compare an intake record's `trust_list_sha256` with the installed lists without importing
the C2PA SDK, and `board.py` never loads it. Tests reach the anchors through this module
(monkeypatching `load_trust_anchors`); no CLI flag or environment variable changes them, so an
agent cannot make the skill trust a CA of its own.

The lists are a snapshot (`data/c2pa/README.md`). Being on them says that the C2PA
conformance programme admitted a CA, not that a picture signed under it is truthful.
"""

import hashlib
from functools import cache
from pathlib import Path

TRUST_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "c2pa"
TRUST_LIST = TRUST_DIR / "C2PA-TRUST-LIST.pem"
TSA_TRUST_LIST = TRUST_DIR / "C2PA-TSA-TRUST-LIST.pem"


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
