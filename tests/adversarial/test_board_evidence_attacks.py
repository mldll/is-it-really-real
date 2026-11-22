"""Adversarial tests for M1-02 evidence intake (evidence-auditor).

Each test is an attack on `board_evidence.add_evidence`, `origin.normalize_origin` /
`check_origin`, `textnorm.quote_in_file` or the `Evidence` model that currently succeeds. The
docstring names the rule of docs/EVIDENCE-RULES.md it breaks. Attacks whose fix belongs to a
later task are strict `xfail` naming that owner; all others fail until intake is fixed.
"""

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from irr_common import board_evidence, textnorm
from irr_common.board_evidence import EvidenceSpec, OriginRuleError, add_evidence, normalize_family
from irr_common.board_model import Board, Claim, Subject
from irr_common.board_store import BOARD_FILE, load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.hashing import sha256_file
from irr_common.origin import normalize_origin
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_page
from tests.test_gates_intake import write_plain_intake

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64
QUOTE = "the photo was taken on 1 March 2026"
PAGE = f"Local news. Residents said {QUOTE} near the bridge.\n"


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A saved board with claim C1 (event) and a few citable files."""
    path = tmp_path / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    write_page(run, "pages/abc.txt", PAGE)
    (path / "out").mkdir()
    (path / "out" / "match.json").write_text(
        json.dumps(
            {"schema": "irr.test/1", "result": {"candidates": [{"class": "near_duplicate"}]}}
        ),
        encoding="utf-8",
    )
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
        claims=[Claim(id="C1", kind="event", text="A flood in X.")],
    )
    save_board(run, board, expected_revision=0)
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    return run


def spec(**overrides: Any) -> EvidenceSpec:
    fields: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "quote": QUOTE,
        "origin": "domain:example.com",
        "why": "The page says when the photo was taken.",
    }
    fields.update(overrides)
    return EvidenceSpec(**fields)


def accepted(run: RunDir, **overrides: Any) -> bool:
    """True if add_evidence accepts the item (the attack got evidence onto the board)."""
    try:
        add_evidence(load_board(run), run, spec(**overrides))
    except OriginRuleError:
        raise  # the page must be a fetched file: a setup error, not the refusal under test
    except BadInputError:
        return False
    return True


def same_source_or_refused(a: str, b: str) -> bool:
    """True if two spellings of one source get one key, or at least one spelling is refused."""
    try:
        return normalize_origin(a) == normalize_origin(b)
    except BadInputError:
        return True


def inject_evidence(run: RunDir, **overrides: Any) -> None:
    """Append one evidence item to board.json by editing the file, as an agent could."""
    item: dict[str, Any] = {
        "id": "E1",
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "file_sha256": sha256_file(run.path / "pages" / "abc.txt"),
        "cited_schema": None,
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


def loads(run: RunDir) -> bool:
    try:
        load_board(run)
    except BadInputError:
        return False
    return True


# --- Quotes (section 3 `quote`, section 4 normalisation, I6) -----------------------------------


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        # The file says the opposite: "inauthentic", not "authentic".
        ("Experts call this an inauthentic image of the flood.\n", "authentic image of the flood"),
        # The quote stops inside a word: "real" is the start of "really".
        ("Sources say the photo is really from a 2019 storm.\n", "sources say the photo is real"),
    ],
)
def test_quote_must_not_start_or_end_inside_a_word(run: RunDir, text: str, quote: str) -> None:
    """Section 3/4, I6: a `read` quote is verbatim text that occurs in the file.

    Matching is a raw substring test on normalised text, so a quote may begin or end in the
    middle of a word. "authentic image of the flood" is accepted against a page that says
    "inauthentic image": the quoted words are not in the file and the meaning is reversed.
    """
    write_page(run, "pages/w.txt", text, encoding="utf-8")
    assert not accepted(run, file="pages/w.txt", quote=quote)


def test_quote_in_hidden_markdown_comment_is_refused(run: RunDir) -> None:
    """Section 4 (quotes in visible text only, not in markup) and CLAUDE.md rule 6.

    `.html` is refused until visible-text extraction exists (M3-02), but `.md` is searched as
    raw text, and Markdown carries raw HTML: a quote that occurs only in an HTML comment (or a
    `display:none` element) of a retrieved page saved as `.md` is accepted as `read` evidence.
    """
    write_page(
        run,
        "pages/post.md",
        "# Flood report\n\nNo date is given here.\n\n"
        f'<!-- {QUOTE} -->\n<div style="display:none">{QUOTE}</div>\n',
        encoding="utf-8",
    )
    assert not accepted(run, file="pages/post.md")


# --- Cited files (section 3 `file`, `file_sha256`) ---------------------------------------------


def test_hard_link_to_a_file_outside_the_run_is_refused(run: RunDir, tmp_path: Path) -> None:
    """Section 3: the cited file must be a regular file inside the run directory.

    Symlinks are refused, but a hard link is a regular file whose data is shared with a path
    outside the run: whoever controls that path can rewrite the cited evidence. It is accepted.
    """
    outside = tmp_path / "outside.txt"
    outside.write_text(PAGE, encoding="utf-8")
    os.link(outside, run.path / "pages" / "linked.txt")
    assert not accepted(run, file="pages/linked.txt")


def test_recorded_hash_is_of_the_bytes_that_were_checked(
    run: RunDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Section 3: `file_sha256` records the file whose quote/pointer were verified.

    add_evidence reads the file several times (pointer, quote) and hashes it last. A file that
    changes in between (another process writing in the run) is stored with the hash of the new
    content, in which the quote need not occur; `check` then sees an unchanged file.
    """
    real = textnorm.quote_in_bytes
    path = run.path / "pages" / "abc.txt"

    def quote_then_rewrite(*args: Any, **kwargs: Any) -> bool:
        found = real(*args, **kwargs)
        path.write_text("Local news. Nothing about dates.\n", encoding="utf-8")  # concurrent write
        return found

    monkeypatch.setattr(board_evidence, "quote_in_bytes", quote_then_rewrite)
    try:
        _, result = add_evidence(load_board(run), run, spec())
    except BadInputError:
        return  # refusing a file that changed during the add is acceptable
    assert result.evidence.file_sha256 != sha256_file(path), (
        "the stored hash names content that does not contain the verified quote"
    )


# --- Kind and family consistency (sections 3-4, detector caps) ---------------------------------


def test_ai_detector_family_cannot_be_filed_as_computed(run: RunDir) -> None:
    """Section 4: detector output is capped at 3 per item and ln(5) in total per direction.

    The kind is the agent's label. An `ai-detector:<name>` result filed as `computed` (cap 20)
    is accepted at strength 20, escaping both the detector cap and the detector aggregate cap
    (one item alone scores ln 20 > T for H:ai_generated).
    """
    assert not accepted(
        run,
        target="H:ai_generated",
        kind="computed",
        strength=20.0,
        family="ai-detector:somedetector",
        file="out/match.json",
        quote=None,
        origin="service:somedetector",
    )


def test_computed_evidence_must_cite_a_project_script_output(run: RunDir) -> None:
    """Section 4: `computed` is "a value measured by a project script from files in the run".

    A `computed` item (cap 20) citing a plain text file the agent wrote itself is accepted.
    Two such items with different `service:` origins make a claim SUPPORTED (section 8.2 needs
    no gate tag for that), with nothing measured by any script. Code can enforce this: require
    the cited file to be an `irr` envelope written by a project tool.
    """
    (run.path / "notes.txt").write_text("My measurement: the date is right.\n", encoding="utf-8")
    assert not accepted(
        run, kind="computed", strength=20.0, family="match", file="notes.txt", quote=None
    )


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("match", "match."),  # trailing punctuation
        ("match", "match-"),
        ("match", "match:2"),  # any family may carry a `:<name>` suffix, not only ai-detector
        ("exif", "exif:again"),
        ("jpeg-dq", "jpeg_dq"),  # separator variants
    ],
)
def test_family_has_one_spelling(a: str, b: str) -> None:
    """Section 5 grouping keys on family; decision 5 says one spelling per family.

    FAMILY_RE accepts trailing `.`/`-`/`_` and a `:<suffix>` on any family, so `match`,
    `match.` and `match:2` are three canonical families: three `computed` items from origin
    `subject` form three groups (3 x ln 20) where the rules allow one (I3).
    """
    try:
        second = normalize_family(b)
    except BadInputError:
        return
    assert normalize_family(a) == second


# --- Origins (section 5) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        # One site: IDNA 2003 maps the Unicode name to strasse.de, while the A-label browsers
        # produce for it (IDNA 2008 / UTS 46) is kept as is.
        ("domain:https://straße.de/artikel", "domain:https://xn--strae-oqa.de/artikel"),
        ("domain:faß.de", "domain:xn--fa-hia.de"),
    ],
)
def test_internationalised_domain_has_one_key(a: str, b: str) -> None:
    """Section 5: one source, one origin key (the origin module claims IDNA 2003 never splits).

    `straße.de` normalises to `domain:strasse.de` but its own A-label `xn--strae-oqa.de` (what
    a browser's address bar or a fetched URL shows) stays `domain:xn--strae-oqa.de`: one site,
    two origins, two groups.
    """
    assert same_source_or_refused(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("account:x/somehandle", "account:x.com/somehandle"),
        ("account:youtube/somechannel", "account:youtube.com/somechannel"),
        ("service:open-meteo", "service:open_meteo"),
        ("service:open-meteo", "service:open-meteo.com"),
    ],
)
def test_platform_and_service_names_have_one_spelling(a: str, b: str) -> None:
    """Section 5: `account:<platform>/<handle>` and `service:<name>` identify one source each.

    With free-form `[a-z0-9._-]` names, one account was three origins (`x`, `x.com`,
    `twitter`) and one API several (`open-meteo`, `open_meteo`, `open-meteo.com`), each forming
    its own group. Names are now words joined by single hyphens, so the domain and underscore
    spellings are refused.
    """
    assert same_source_or_refused(a, b)


@pytest.mark.xfail(
    strict=True,
    reason="parked as docs/dev/IDEAS.md I-001 (ADR-0015 section 3): typed account: and service: "
    "aliases are not resolved by a table; fetched files take a derived domain: origin instead "
    "(test_a_fetched_alias_has_the_final_sites_key)",
)
@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("account:x/somehandle", "account:twitter/somehandle"),
        ("service:open-meteo", "service:openmeteo"),
    ],
)
def test_platform_and_service_aliases_have_one_key(a: str, b: str) -> None:
    """Section 5: an alias (`twitter` for `x`, `openmeteo` for `open-meteo`) is a valid name
    under the spelling rule, so one source still gets two keys and counts twice."""
    assert same_source_or_refused(a, b)


def test_a_fetched_alias_has_the_final_sites_key(run: RunDir) -> None:
    """B-013 (ADR-0015 section 3): a page reached through `twitter.com` and one fetched from
    `x.com` derive one key, `domain:x.com`, whatever the agent would type; typed aliases are
    refused for them."""
    old = record_fetched_text(
        run, "https://x.com/somehandle/status/1", PAGE, rel="pages/old.txt",
        requested_url="https://twitter.com/somehandle/status/1",
    )  # fmt: skip
    new = record_fetched_text(run, "https://x.com/somehandle/status/2", PAGE, rel="pages/new.txt")
    keys = set()
    for rel in (old, new):
        for typed in ("account:twitter/somehandle", "account:x/somehandle", "domain:twitter.com"):
            with pytest.raises(OriginRuleError):
                add_evidence(load_board(run), run, spec(file=rel, origin=typed))
        _, result = add_evidence(load_board(run), run, spec(file=rel, origin=None))
        keys.add(result.evidence.origin)
    assert keys == {"domain:x.com"}


# --- Hand-edited board.json: file-free add-time rules (decisions 2, 6) -------------------------


@pytest.mark.parametrize(
    ("overrides", "rule"),
    [
        ({"quote": "a"}, "read quote of at least 8 normalised characters"),
        ({"quote": "        "}, "read quote of at least 8 normalised characters"),
        ({"file": BOARD_FILE}, "board.json cannot be cited"),
        ({"file": "./pages/abc.txt"}, "the canonical path (no `.` segments) is stored"),
        ({"why": "   "}, "why has visible text"),
    ],
)
def test_file_free_add_time_rule_holds_at_load(
    run: RunDir, overrides: dict[str, Any], rule: str
) -> None:
    """Section 3 and the M1-02 carry-over: add-time rules that need no file live in the model,
    so a hand-edited board.json cannot skip them.

    These do not: a one-character (or blank) `read` quote loads, and `check` will later find
    "a" in almost any file, so I6 is satisfied by a quote that says nothing.
    """
    inject_evidence(run, **overrides)
    assert not loads(run), rule


# --- Owned by later tasks ----------------------------------------------------------------------


def test_family_on_read_items_does_not_split_one_origin(run: RunDir) -> None:
    """Section 5 grouping and I3: one origin, one target, one direction, one kind = one group.

    `family` is only defined for `detector`/`computed`, yet intake stores any family on a
    `read` item. If grouping keys on "family-or-kind" literally, three `read` items from
    `domain:example.com` with families `a`, `b`, `c` count 3 x ln 10 instead of ln 10. Fixed in
    M1-04: `board_rules.group_label` uses the kind for these items.
    """
    from irr_common.board_rules import score_targets

    board = load_board(run)
    for family in ("a", "b", "c"):
        board, _ = add_evidence(board, run, spec(strength=10.0, family=family))
    assert math.isclose(score_targets(board)["C1"].score, math.log(10.0))


@pytest.mark.parametrize(
    "attack",
    [
        pytest.param(
            "symlink_in_path",
            marks=pytest.mark.skipif(
                sys.platform == "win32", reason="symlinks need privileges on Windows"
            ),
        ),
        "pointer_on_txt",
        "hard_link",
        "computed_on_txt",
    ],
)
def test_check_reapplies_intake_file_rules(run: RunDir, attack: str) -> None:
    """Section 9: `check` reports cited files outside the run / pointers that do not resolve.

    Decision 2 refuses any symlink in a cited path at add time because the path must keep
    naming the same file. A hand-edited item citing `alias/abc.txt` (a symlink to `pages/`,
    re-pointable later), carrying a pointer on a `.txt` file, citing a file with a second hard
    link, or relabelled `computed` on a page (escaping the `read` cap) loads; `check` catches it.
    """
    from irr_common.board_check import check_board

    if attack == "symlink_in_path":
        (run.path / "alias").symlink_to(run.path / "pages", target_is_directory=True)
        inject_evidence(run, file="alias/abc.txt")
    elif attack == "pointer_on_txt":
        inject_evidence(run, pointer="")
    elif attack == "hard_link":
        os.link(run.path / "pages" / "abc.txt", run.path / "abc-link.txt")
        inject_evidence(run)
    else:
        inject_evidence(
            run, kind="computed", family="match", strength=20.0, cited_schema="irr.test/1"
        )
    board = load_board(run)
    result, _ = check_board(board, run)
    assert any(i.level == "violation" and i.evidence_id == "E1" for i in result.issues)
