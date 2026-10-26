"""Adversarial tests: a hand-edited board.json bypasses add-time rules (evidence-auditor).

EVIDENCE-RULES section 3 enforces caps, `quote`, `family` and origin normalisation at add time,
and section 7 says gate tags are computed by the board, never set by the agent. Section 9
(`check`) re-checks files, pointers, quotes and targets, but not these fields. load_board
accepts any value for them, so an agent that edits board.json directly (it is a plain file in
the run directory) gets them past every later stage. Each test writes such a board through the
same path a hand edit would take and expects load_board to refuse it or not trust the field.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_model import Board, Subject
from irr_common.board_store import BOARD_FILE, load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.hashing import sha256_file
from irr_common.rundir import RunDir

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64
QUOTE = "the photo was taken on 1 March"


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    path = tmp_path / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "pages").mkdir()
    (path / "pages" / "abc.txt").write_text(
        f"Local news: {QUOTE} by a resident.\n", encoding="utf-8"
    )
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flooded street in city X on 1 March 2026"),
        ),
    )
    save_board(run, board, expected_revision=0)
    return run


def inject_evidence(run: RunDir, **overrides: Any) -> None:
    """Append one evidence item to board.json by editing the file, as an agent could."""
    item: dict[str, Any] = {
        "id": "E1",
        "target": "H:authentic",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "file_sha256": sha256_file(run.path / "pages" / "abc.txt"),
        "quote": QUOTE,
        "origin": "domain:example.com",
        "why": "The page says when the photo was taken.",
        "gate_tags": [],
    }
    item.update(overrides)
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["evidence"].append(item)
    path.write_text(json.dumps(data), encoding="utf-8")


def loads_or_refuses(run: RunDir) -> Any:
    """Return the loaded board, or None if load_board refused it (the acceptable outcome)."""
    try:
        return load_board(run)
    except BadInputError:
        return None


@pytest.mark.xfail(
    strict=True,
    reason="owned by M1-03/M1-06: gate tags are computed by predicates (M1-03) and check "
    "recomputes them (GATES_CHANGED violation, M1-06); rewrite against check then",
)
def test_agent_set_gate_tags_are_not_trusted_on_load(run: RunDir) -> None:
    """Section 1/7 and I9: gate tags are computed by the board, never set by the agent.

    The cited file is plain text (no schema), so no predicate can produce any tag; still the
    hand-written `C2PA_CAPTURE` loads as a gate tag, ready to satisfy the AUTHENTIC_CAPTURE gate.
    """
    inject_evidence(run, gate_tags=["C2PA_CAPTURE", "ORIGIN_TRACED"])
    board = loads_or_refuses(run)
    assert board is None or board.evidence[0].gate_tags == []


@pytest.mark.parametrize(
    ("kind", "cap", "extra"),
    [
        ("observed", 3.0, {"quote": None}),
        ("inferred", 2.0, {"quote": None}),
        ("detector", 3.0, {"quote": None, "family": "ela"}),
        ("read", 10.0, {}),
        ("computed", 20.0, {"quote": None, "family": "match"}),
    ],
)
def test_strength_above_kind_cap_is_not_loaded(
    run: RunDir, kind: str, cap: float, extra: dict[str, Any]
) -> None:
    """Section 4 / I8: strengths above the kind's cap are clamped.

    A hand-edited `observed` item with strength 1e6 loads with strength 1e6: the cap applied at
    add time is gone, and I1 (observed-only never decides) then depends on the gates alone.
    """
    inject_evidence(run, kind=kind, strength=1e6, **extra)
    board = loads_or_refuses(run)
    assert board is None or board.evidence[0].strength <= cap


def test_read_item_without_quote_is_not_loaded(run: RunDir) -> None:
    """Section 3 / I6: `quote` is required for `read`; `check` re-checks only a quote that exists.

    A `read` item with `quote: null` loads, and nothing later can find the quote missing.
    """
    inject_evidence(run, quote=None)
    assert loads_or_refuses(run) is None


@pytest.mark.parametrize("kind", ["detector", "computed"])
def test_detector_or_computed_without_family_is_not_loaded(run: RunDir, kind: str) -> None:
    """Section 3: `family` is required for `detector` and `computed` (grouping in section 5 and
    the detector aggregate cap depend on it). An item without it loads."""
    inject_evidence(run, kind=kind, quote=None, family=None, strength=2.0)
    assert loads_or_refuses(run) is None


@pytest.mark.xfail(
    strict=True,
    reason="owned by M1-02: normalize_origin (tldextract) defines the canonical form; "
    "load or check must refuse an origin that is not normalised",
)
@pytest.mark.parametrize(
    "origin",
    [
        "Domain:Example.COM",  # not lowercase
        "domain:news.example.com",  # subdomain not collapsed to the registrable domain
        "domain:example.com ",  # trailing space: a second spelling of the same origin
        "totally-independent-source",  # none of the section 5 forms
    ],
)
def test_non_normalised_origin_is_not_loaded(run: RunDir, origin: str) -> None:
    """Section 5 / I3: origin keys are normalised, lowercase, in one of five forms.

    Any string of 1..200 characters loads, so one origin under several spellings forms several
    groups and inflates a score (the I3 attack), with no check that would notice.
    """
    inject_evidence(run, origin=origin)
    board = loads_or_refuses(run)
    assert board is None or board.evidence[0].origin == "domain:example.com"


def test_strength_requested_without_clamp_is_not_loaded(run: RunDir) -> None:
    """Section 3: `strength_requested` is kept only when the strength was clamped to the cap.

    A requested value below the stored strength (or a stored strength below the cap) cannot
    come from a clamp, yet it loads, and `check` would report a clamp that never happened.
    """
    inject_evidence(run, strength=4.0, strength_requested=2.0)
    assert loads_or_refuses(run) is None
