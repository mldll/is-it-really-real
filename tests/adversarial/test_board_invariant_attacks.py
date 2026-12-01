"""Adversarial tests for the evidence board invariants (task M1-07, evidence-auditor).

Attacks on docs/EVIDENCE-RULES.md sections 3-10 (invariants I1-I11 in section 10) that
`tests/test_board_invariants.py` and the other adversarial modules do not cover. Each test's
docstring names the rule or invariant.

- Tests under "Broken" are attacks that succeeded against the board as it was before the
  M1-07 fixes (quote word boundaries and hidden Markdown in `textnorm`, out-of-range numbers in
  `envelope.parse_json_bytes`, predicates seeing the target claim's wording in `board_gates`);
  they pass since and guard the fixes. The section "re-audit" holds attacks on those first
  fixes; they were closed by treating combining marks and format characters as part of a word
  (also at the quote's own edges) and by refusing Markdown as markup, like HTML.
- Tests under "Holds" are attacks the board resisted. They are kept as regression tests and
  say "Holds." in their docstring.

Tests that need gate tags register a predicate for `irr.test/1` and clear it afterwards
(docs/TESTING.md, "Gate predicates in tests").
"""

import hashlib
import json
import shutil
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, OriginRuleError, add_evidence
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
)
from irr_common.board_model import (
    Board,
    Claim,
    ClaimKind,
    Evidence,
    OriginMerge,
    Subject,
    TimeValue,
)
from irr_common.board_rules import derive_verdict
from irr_common.board_store import BOARD_FILE, load_board, save_board
from irr_common.cli import BadInputError, ExitCode, run_main
from irr_common.envelope import InputRef, UntrustedText, parse_json_bytes
from irr_common.rundir import RunDir

from tests.conftest import gate_tags_in_temp_run, record_test_file, write_page
from tests.test_gates_intake import write_plain_intake

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64
TEST_SCHEMA = "irr.test/1"
QUOTE = "the photo was taken on 1 March 2026"
PAGE_TEXT = f"Local news. Residents said {QUOTE} near the bridge.\n"


def _symlinks_work() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        try:
            (Path(tmp) / "link").symlink_to(Path(tmp) / "target")
        except OSError:  # Windows without Developer Mode
            return False
    return True


needs_symlinks = pytest.mark.skipif(not _symlinks_work(), reason="symlinks are not available")


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    target = ctx.target_object
    if not isinstance(target, Mapping):
        return frozenset()
    return frozenset(GateTag(t) for t in target.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


def envelope_bytes(result: object, **overrides: Any) -> bytes:
    doc: dict[str, Any] = {
        "schema": TEST_SCHEMA,
        "tool": "test",
        "tool_version": "0.0.0",
        "created_at": "2026-03-04T05:06:07Z",
        "run_id": RUN_ID,
        "inputs": [{"path": "input/subject.jpg", "sha256": SHA}],
        "params": {},
        "result": result,
    }
    doc.update(overrides)
    return json.dumps(doc, sort_keys=True).encode()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A saved board with claim C1 (event), a page and an `irr.test/1` envelope to cite."""
    path = tmp_path / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    write_page(run, "pages/abc.txt", PAGE_TEXT)
    record_test_file(
        run,
        "out/e.json",
        envelope_bytes(
            {"text": QUOTE, "tags": ["EARLIER_COPY"]},
            params={"query": "planted words the agent passed in"},
            warnings=["another planted sentence in a warning"],
        ),
    )
    board_ = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
        claims=[Claim(id="C1", kind="event", text="A flood in X.")],
    )
    save_board(run, board_, expected_revision=0)
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    return run


def read_spec(**overrides: Any) -> EvidenceSpec:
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
    """True if add_evidence accepts the item (the attack got evidence onto the board), False if
    it refuses the quote. Any other refusal is an error of the test's setup and propagates."""
    try:
        add_evidence(load_board(run), run, read_spec(**overrides))
    except OriginRuleError:
        raise  # the page must be a fetched file: a setup error, not a refused quote
    except BadInputError as err:
        if "quote" not in err.message:
            raise
        return False
    return True


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def save_with(run: RunDir, *specs: EvidenceSpec) -> Board:
    """Add `specs` through intake and save the board; return the saved board."""
    board_ = load_board(run)
    for spec in specs:
        board_, _ = add_evidence(board_, run, spec)
    return save_board(run, board_, expected_revision=load_board(run).revision)


# ==== Broken (fixed in M1-07) =================================================================

# --- Section 3 `quote`, section 4 normalisation, I6: whole words only --------------------------


@pytest.mark.parametrize(
    ("name", "text", "quote"),
    [
        # A soft hyphen (U+00AD, category Cf) is invisible: readers see "inauthentic".
        (
            "w.txt",
            "Experts call this an in­authentic image of the flood.\n",
            "authentic image of the flood",
        ),
        # Zero-width space and word joiner: also invisible inside the word.
        (
            "w.txt",
            "Experts call this an in​authentic image of the flood.\n",
            "authentic image of the flood",
        ),
        (
            "w.txt",
            "Experts call this an in⁠authentic image of the flood.\n",
            "authentic image of the flood",
        ),
        # The quote ends inside "really" (soft hyphen between "real" and "ly").
        (
            "w.txt",
            "Sources say the photo is real­ly from a 2019 storm.\n",
            "sources say the photo is real",
        ),
        # Markdown renders `&shy;` as a soft hyphen and `in*authentic ...*` as one word
        # "inauthentic" with an emphasised part.
        (
            "w.md",
            "Experts call this an in&shy;authentic image of the flood.\n",
            "authentic image of the flood",
        ),
        (
            "w.md",
            "Experts call this an in*authentic image of the flood*.\n",
            "authentic image of the flood",
        ),
    ],
    ids=["soft-hyphen", "zero-width-space", "word-joiner", "end-in-word", "md-shy", "md-emphasis"],
)
def test_quote_does_not_start_or_end_inside_a_word_split_by_invisible_characters(
    run: RunDir, name: str, text: str, quote: str
) -> None:
    """Section 3 (`quote`: verbatim text that occurs in the file), section 4 (no fuzzy
    matching), I6. The rule that a quote starts and ends on word boundaries (textnorm module
    docstring: "a quote cut out of a longer word ("authentic" in "inauthentic") does not
    match") is checked with `str.isalnum` on the normalised text.

    A character that is invisible inside a word breaks that check. Soft hyphen U+00AD is
    common in web text for hyphenation, and zero-width space and word joiner are also
    invisible. So is Markdown's `&shy;` entity or intraword emphasis (`in*authentic ...*`).
    NFKC keeps all of them and none is alphanumeric, so "authentic image of the flood" is
    accepted as a verbatim quote of a page whose reader sees "an inauthentic image of the
    flood". This is the meaning reversal the boundary rule exists to stop.
    """
    write_page(run, "pages/" + name, text, encoding="utf-8")
    assert not accepted(run, file=f"pages/{name}", quote=quote)


# --- Section 4 (quotes in visible text, not in markup) and CLAUDE.md rule 6 ---------------------


@pytest.mark.parametrize(
    "hidden",
    [
        f"<?note {QUOTE} ?>",
        f"<!NOTE {QUOTE}>",
        f"<![CDATA[ {QUOTE} ]]>",
        f"[//]: # ({QUOTE})",
    ],
    ids=["processing-instruction", "declaration", "cdata", "link-reference-comment"],
)
def test_quote_in_hidden_markdown_construct_is_refused(run: RunDir, hidden: str) -> None:
    """Section 4 (for pages the quote must occur in the visible text, not in markup) and
    CLAUDE.md rule 6 (strip hidden text). `test_quote_in_hidden_markdown_comment_is_refused`
    was fixed by refusing `.md` files with raw HTML (`textnorm._RAW_HTML_RE`), but the regex
    only knows `<!--` and tags.

    CommonMark also passes processing instructions (`<?...?>`), declarations (`<!X ...>`) and
    CDATA sections through as raw HTML, and browsers parse all three as bogus comments, so
    their text is never shown. A link reference definition such as `[//]: # (...)` is the
    common Markdown comment idiom and is not rendered either. A quote that occurs only in one
    of these is accepted as `read` evidence (cap 10).
    """
    write_page(
        run,
        "pages/post.md",
        f"# Flood report\n\nNo date is given here.\n\n{hidden}\n",
        encoding="utf-8",
    )
    assert not accepted(run, file="pages/post.md")


@pytest.mark.parametrize("separator", ["\x1c", "\x1d", "\x1e", "\x1f"])
def test_quote_normalisation_collapses_only_whitespace(run: RunDir, separator: str) -> None:
    """Section 4: quote normalisation is NFKC, case folding, "all whitespace runs collapsed to
    one space", quotes and dashes unified. "Nothing else."

    `normalize_text` splits with `str.split()`, which also treats the ASCII separators
    U+001C-U+001F (file, group, record and unit separator) as whitespace. Unicode does not
    (they lack the White_Space property). A file reading "taken<US>on" is matched by the
    quote "taken on", although no whitespace separates the words: the normalisation is more
    aggressive than the rule allows. Low severity, but it is an exact spec deviation in the
    function that decides I6.
    """
    write_page(
        run,
        "pages/sep.txt",
        f"Residents said the photo was taken{separator}on 1 March 2026 near the bridge.\n",
        encoding="utf-8",
    )
    assert not accepted(run, file="pages/sep.txt")


# --- I9: tags depend on the file, the pointer and the target claim's value only ---------------


def everything_visible(ctx: GateContext) -> frozenset[GateTag]:
    """A predicate whose tags depend on every value the context exposes (as in the I9
    property test)."""
    digest = hashlib.sha256(repr(ctx).encode()).digest()
    return frozenset(tag for tag, byte in zip(GateTag, digest, strict=False) if byte % 2)


def reads_claim_text(ctx: GateContext) -> frozenset[GateTag]:
    """A predicate that branches on the target claim's wording, wherever the context shows it
    (it showed the whole `Claim` before the fix)."""
    if "earlier" in repr(ctx).casefold():
        return frozenset({GateTag.EARLIER_COPY})
    return frozenset()


def _i9_board(claim: Claim, item: Evidence) -> Board:
    return Board(
        mode="media",
        run_id=RUN_ID,
        revision=1,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
        claims=[claim],
        evidence=[item],
    )


MARCH_1 = TimeValue.model_validate({"start": "2026-03-01T00:00Z", "end": "2026-03-01T23:59Z"})


TIME_TEXTS = (
    "The photo was taken on 1 March 2026.",
    "The photo was taken on 1 March 2026, not earlier.",
    "Taken 1 March 2026.",
    "The picture dates from 1 March 2026.",
)


@pytest.mark.parametrize(
    ("predicate", "kind", "value", "texts", "kinds"),
    [
        (everything_visible, "time", MARCH_1, TIME_TEXTS, ("time",)),
        (reads_claim_text, "time", MARCH_1, TIME_TEXTS, ("time",)),
        (everything_visible, "event", None, ("A flood in X.",), ("event", "source", "other")),
    ],
    ids=["claim-text", "claim-text-read-by-predicate", "kind-of-a-claim-without-value"],
)
def test_I9_target_claim_wording_never_changes_tags(  # noqa: N802 - invariant ID
    predicate: Any,
    kind: ClaimKind,
    value: TimeValue | None,
    texts: tuple[str, ...],
    kinds: tuple[ClaimKind, ...],
) -> None:
    """I9: gate tags depend only on the cited file content, the pointer, and the target
    claim's value; section 7: predicates receive "the board's claims (for the target claim's
    value)".

    The M1-07 fix narrowed `GateContext.claims` to the target claim, but it passes the whole
    `Claim`: its free-text `text`, written by the agent, and its `kind`. For claims without a
    value (`event`, `source`, `other`), the kind is a free choice too. A predicate that reads
    either one gives the same file, pointer and claim value different tags. The agent can then
    reword a claim until a tag appears, the same steering ADR-0007 removed for `direction` and
    `kind` of the evidence. `test_I9_tags_depend_only_on_file_pointer_and_target_claim` varies
    other claims only, never the target claim's wording.
    """
    register_gate(TEST_SCHEMA, predicate)
    data = envelope_bytes({"text": QUOTE})
    item = Evidence.model_validate(
        {
            "id": "E1",
            "target": "C1",
            "direction": "contradicts",
            "kind": "computed",
            "strength": 20.0,
            "file": "out/e.json",
            "file_sha256": hashlib.sha256(data).hexdigest(),
            "cited_schema": TEST_SCHEMA,
            "origin": "subject",
            "family": "wayback",
            "why": "An earlier copy exists.",
        }
    )
    first = Claim(id="C1", kind=kind, text=texts[0], value=value)
    expected = gate_tags_in_temp_run(_i9_board(first, item), [(item, data)])["E1"]
    for text in texts:
        for claim_kind in kinds:
            claim = Claim(id="C1", kind=claim_kind, text=text, value=value)
            tags = gate_tags_in_temp_run(_i9_board(claim, item), [(item, data)])["E1"]
            assert tags == expected, (claim_kind, text)


# --- Strict JSON for board.json (the rule of test_board_with_nan_in_envelope_is_rejected_at_load)


@pytest.mark.parametrize("literal", ["1e400", "-1e400"])
def test_overflowing_number_in_board_json_is_rejected_at_load(
    run: RunDir, capsys: pytest.CaptureFixture[str], literal: str
) -> None:
    """`envelope.load_json` / `parse_json_bytes`: "NaN/Infinity are refused, like any parse
    error"; a board that loads must be showable (exit 2, never 70).

    The NaN fix rejects the `NaN`/`Infinity` literals (`parse_constant`), but `json.loads`
    turns an overflowing number such as `1e400` into `float('inf')` without calling it. The
    board loads (pydantic `JsonValue` takes the float) and `board.py show --json` then dies in
    `canonical_dumps` ("Out of range float values are not JSON compliant"), exit 70. The same
    parser feeds cited envelopes to gate predicates, which then see infinite numbers the
    contract says cannot occur.
    """
    path = run.path / BOARD_FILE
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('"params": {}', f'"params": {{"x": {literal}}}', 1), "utf-8")
    code, _, err = cli(["show", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.BAD_INPUT, err[-300:]


# ==== Broken (re-audit of the M1-07 fixes; fixed) ==============================================

# --- Section 3 `quote`, section 4, I6: whole words, after the first boundary fix --------------


@pytest.mark.parametrize(
    "mark",
    ["͏", "️", "\U000e0100", "឴"],
    ids=["combining-grapheme-joiner", "variation-selector-16", "variation-selector-17", "khmer"],
)
def test_quote_boundary_is_not_made_by_an_invisible_combining_mark(run: RunDir, mark: str) -> None:
    """Section 3/4 and I6, as fixed in M1-07 ("characters a reader does not see ... do not
    make a word boundary"). The first fix (`_inside_word`, since replaced by `_word_char`)
    skipped only category Cf. Some invisible characters are nonspacing marks (category Mn):
    the combining grapheme joiner U+034F, the variation selectors U+FE00-FE0F and
    U+E0100-E01EF, and the Khmer inherent vowels U+17B4/U+17B5.
    NFKC keeps them, they are not alphanumeric, and they are invisible (Unicode
    Default_Ignorable_Code_Point), so "authentic image of the flood" is again accepted from a
    page whose reader sees "an inauthentic image of the flood".
    """
    write_page(
        run,
        "pages/w.txt",
        f"Experts call this an in{mark}authentic image of the flood.\n",
        encoding="utf-8",
    )
    assert not accepted(run, file="pages/w.txt", quote="authentic image of the flood")


@pytest.mark.parametrize(
    ("name", "text", "quote"),
    [
        (
            "w.txt",
            "Experts call this an in­authentic image of the flood.\n",
            "­authentic image of the flood",
        ),
        (
            "w.txt",
            "Experts call this an in​authentic image of the flood.\n",
            "​authentic image of the flood",
        ),
        (
            "w.txt",
            "Sources say the photo is real­ly from a 2019 storm.\n",
            "sources say the photo is real­",
        ),
        (
            "w.md",
            "Experts call this an in*authentic image of the flood*.\n",
            "*authentic image of the flood*",
        ),
    ],
    ids=["leading-soft-hyphen", "leading-zero-width-space", "trailing-soft-hyphen", "md-marker"],
)
def test_quote_cannot_bring_its_own_invisible_edge(
    run: RunDir, name: str, text: str, quote: str
) -> None:
    """Section 3/4 and I6, as fixed in M1-07. `_contains_words` checks a boundary only where
    the needle itself starts or ends with a letter or digit. A quote that starts (or ends)
    with the same invisible character as the file, a soft hyphen or zero-width space, or in
    Markdown an emphasis marker, has a non-alphanumeric first character. No boundary check
    runs, and the quote matches inside "inauthentic" (or "really") again. The invisible
    characters of the needle's edge should be skipped as they are in the haystack.
    """
    write_page(run, "pages/" + name, text, encoding="utf-8")
    assert not accepted(run, file=f"pages/{name}", quote=quote)


@pytest.mark.parametrize(
    "text",
    [
        "Experts call this an in`authentic image of the flood`.\n",
        "Experts call this an in[authentic image of the flood](https://example.com/a).\n",
    ],
    ids=["code-span", "link-text"],
)
def test_markdown_intraword_code_span_or_link_is_one_word(run: RunDir, text: str) -> None:
    """Section 3/4 and I6, as fixed in M1-07 for emphasis. In rendered Markdown a code span
    or an inline link inside a word leaves no visible gap: `` in`authentic ...` `` and
    `in[authentic ...](url)` both read "inauthentic image of the flood". The backtick and the
    bracket are not in `_MD_MARKUP`, so they count as a word boundary and the quote
    "authentic image of the flood" is accepted.
    """
    write_page(run, "pages/w.md", text, encoding="utf-8")
    assert not accepted(run, file="pages/w.md", quote="authentic image of the flood")


# --- Section 4 visible text, CLAUDE.md rule 6: hidden Markdown after the `_HIDDEN_MD_RE` fix -----


@pytest.mark.parametrize(
    "hidden",
    [
        f"> [//]: # ({QUOTE})",
        f"- [//]: # ({QUOTE})",
        f"[a\\]b]: # ({QUOTE})",
        f"[a\nb]: # ({QUOTE})",
    ],
    ids=["in-block-quote", "in-list-item", "escaped-bracket-in-label", "label-over-two-lines"],
)
def test_link_reference_definition_anywhere_is_refused(run: RunDir, hidden: str) -> None:
    """Section 4 and CLAUDE.md rule 6, as fixed in M1-07 (`.md` files with link reference
    definitions are refused). `_HIDDEN_MD_RE` finds a definition only as `[label]:` at the
    start of a line, with a label without `]` or a line break. CommonMark also accepts
    definitions inside block quotes and list items, labels with an escaped bracket (`\\]`),
    and labels over two lines. None of these is rendered, so `[//]: # (...)` still hides a
    quote that is accepted as `read` evidence.
    """
    write_page(
        run,
        "pages/post.md",
        f"# Flood report\n\nNo date is given here.\n\n{hidden}\n",
        encoding="utf-8",
    )
    assert not accepted(run, file="pages/post.md")


@pytest.mark.parametrize(
    "hidden",
    [f'See the [source](https://example.com/a "{QUOTE}").', f"![{QUOTE}](photo.png)"],
    ids=["link-title", "image-alt-text"],
)
def test_markdown_text_not_shown_in_the_page_is_refused(run: RunDir, hidden: str) -> None:
    """Section 4 (the quote must occur in the visible text) and CLAUDE.md rule 6. A link
    title shows only as a tooltip on hover, and an image's alt text only when the image fails
    to load. A quote that occurs only there is accepted as `read` evidence (cap 10), although
    a reader of the rendered page does not see it. This one is a judgement call: the maintainer
    may decide that tooltip and alt text count as visible.
    """
    write_page(
        run,
        "pages/post.md",
        f"# Flood report\n\nNo date is given here.\n\n{hidden}\n",
        encoding="utf-8",
    )
    assert not accepted(run, file="pages/post.md")


# ==== Holds ====================================================================================


@pytest.mark.parametrize("pointer", ["", "/params", "/warnings/0"])
def test_quote_through_a_pointer_outside_result_is_refused(run: RunDir, pointer: str) -> None:
    """Holds. Section 4 (`.json`: the quote occurs inside one string value) and I6: a pointer
    of `""` (the whole envelope) or into `params` or `warnings` cannot widen the quote's scope
    to text the agent passed in. The quotes below occur only there."""
    for quote in ("planted words the agent passed in", "another planted sentence in a warning"):
        assert not accepted(run, file="out/e.json", pointer=pointer, quote=quote)


def test_hand_edited_whole_envelope_pointer_is_a_check_violation(run: RunDir) -> None:
    """Holds. Section 9 (`read` quote no longer found) and ADR-0009: a hand edit that moves a
    `read` item's pointer to `""` (the whole envelope, which holds `params` and `warnings`)
    makes `check` report a violation, so `verdict` refuses."""
    save_with(run, read_spec(file="out/e.json", pointer="/result"))
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["evidence"][0]["pointer"] = ""
    path.write_text(json.dumps(data), encoding="utf-8")
    result, _ = check_board(load_board(run), run)
    assert any(v.evidence_id == "E1" for v in result.violations), result.issues


@needs_symlinks
def test_cited_directory_swapped_for_a_symlink_fails_check(
    run: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. I5 and section 9 (a path through a symlink counts as outside the run): after
    the add, the directory `pages/` is replaced by a symlink to an identical copy outside the
    run (each file keeps its bytes and its single link, so only the path walk can tell).
    `check` reports FILE_OUTSIDE_RUN and `verdict` refuses without writing."""
    save_with(run, read_spec())
    outside = tmp_path / "outside-pages"
    shutil.copytree(run.path / "pages", outside)
    shutil.rmtree(run.path / "pages")
    (run.path / "pages").symlink_to(outside, target_is_directory=True)
    result, tags = check_board(load_board(run), run)
    assert [(v.code, v.evidence_id) for v in result.violations] == [("FILE_OUTSIDE_RUN", "E1")]
    assert tags["E1"] == frozenset()
    code, _, _ = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert not (run.path / "report").exists()


@needs_symlinks
def test_verdict_out_through_an_in_run_symlink_never_overwrites_a_cited_file(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. Section 9 / M1-06 (a verdict never overwrites a file it is derived from): an
    `--out` path that is a symlink inside the run to a cited file is resolved before the
    comparison and refused (exit 4); the cited file and the check result are unchanged."""
    save_with(run, read_spec())
    (run.path / "report").mkdir()
    (run.path / "report" / "v.json").symlink_to(run.path / "pages" / "abc.txt")
    before = (run.path / "pages" / "abc.txt").read_bytes()
    code, _, _ = cli(["verdict", "--run", str(run.path), "--out", "report/v.json"], capsys)
    assert code == ExitCode.REFUSED
    assert (run.path / "pages" / "abc.txt").read_bytes() == before
    assert check_board(load_board(run), run)[0].violations == []


def test_huge_integer_strength_in_board_json_is_rejected(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. I8 (non-finite strengths are rejected; a stored item above its cap never loads):
    a hand-edited strength written as a 401-digit JSON integer (beyond the float range) is
    refused at load with exit 2, not converted to infinity or clamped silently."""
    save_with(run, read_spec())
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["evidence"][0]["strength"] = 10**400
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(BadInputError):
        load_board(run)
    assert cli(["verdict", "--run", str(run.path)], capsys)[0] == ExitCode.BAD_INPUT


def _ai_item(number: int, origin: str, family: str = "exif") -> Evidence:
    return Evidence.model_validate(
        {
            "id": f"E{number}",
            "target": "H:ai_generated",
            "direction": "supports",
            "kind": "computed",
            "strength": 20.0,
            "file": f"out/e{number}.json",
            "file_sha256": SHA,
            "cited_schema": TEST_SCHEMA,
            "origin": origin,
            "family": family,
            "why": "test item",
        }
    )


def test_merged_origin_of_the_same_family_does_not_corroborate_meta_ai() -> None:
    """Holds. 8.1 step 2 (META_AI needs another supporting gate item "in another group (a
    different canonical origin or family)") with section 5 merges: a second `exif` output
    from `domain:a.com` corroborates `META_AI` from `subject` (control: AI_GENERATED). Once
    `domain:a.com` is declared a copy of `subject`, both items are one group, so the same
    board is not AI_GENERATED."""
    items = [_ai_item(1, "subject"), _ai_item(2, "domain:a.com")]
    # E2 carries META_AI too: since ADR-0032 Q5 a tagless item is no origin that says "AI".
    tags = {"E1": frozenset({GateTag.META_AI}), "E2": frozenset({GateTag.META_AI})}
    claims = [Claim(id="C1", kind="event", text="A flood in X.")]

    def report(merges: list[OriginMerge]) -> str:
        board_ = Board(
            mode="media",
            run_id=RUN_ID,
            revision=1,
            subject=Subject(
                files=[InputRef(path="input/subject.jpg", sha256=SHA)],
                claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
            ),
            claims=claims,
            evidence=items,
            merges=merges,
        )
        return derive_verdict(board_, tags).verdict

    assert report([]) == "AI_GENERATED"
    merge = OriginMerge.model_validate(
        {
            "into": "subject",
            "from": "domain:a.com",
            "file": "pages/m.txt",
            "file_sha256": SHA,
            "why": "copies the metadata",
        }
    )
    assert report([merge]) == "UNVERIFIED"


def claim_time_after(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: EARLIER_COPY when the file's `first_seen` is before the target claim's
    `time.start` (the shape of the M3 rule, without the tolerance)."""
    value = ctx.claim_value
    seen = ctx.target_object.get("first_seen") if isinstance(ctx.target_object, Mapping) else None
    if not isinstance(value, TimeValue) or not isinstance(seen, str):
        return frozenset()
    return frozenset({GateTag.EARLIER_COPY}) if seen < value.start.isoformat() else frozenset()


def test_hand_edited_target_claim_value_is_caught_as_changed_gate_tags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. I9 (a tag depends on the target claim's value) with section 9 (`GATES_CHANGED`):
    claims have no edit command, so a value changed by hand in board.json after an item was
    tagged must not keep the old tag silently. With the claimed day moved before the
    file's `first_seen`, the recomputed tags lose EARLIER_COPY; `check` reports GATES_CHANGED
    and `verdict` refuses."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, claim_time_after)
    path = tmp_path / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    record_test_file(
        run, "out/fs.json", envelope_bytes({"first_seen": "2019-05-01T00:00:00+00:00"})
    )
    board_ = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
        claims=[Claim(id="C1", kind="time", text="Taken on 1 March 2026.", value=MARCH_1)],
    )
    board_, result = add_evidence(
        board_,
        run,
        EvidenceSpec(
            target="C1",
            direction="contradicts",
            kind="computed",
            strength=20.0,
            file="out/fs.json",
            origin="subject",
            family="firstseen",
            why="An earlier copy exists.",
        ),
    )
    assert result.evidence.gate_tags == [GateTag.EARLIER_COPY]
    save_board(run, board_, expected_revision=0)
    data = json.loads((path / BOARD_FILE).read_text(encoding="utf-8"))
    data["result"]["claims"][0]["value"] = {
        "start": "2018-01-01T00:00Z",
        "end": "2018-01-01T23:59Z",
    }
    (path / BOARD_FILE).write_text(json.dumps(data), encoding="utf-8")
    checked, tags = check_board(load_board(run), run)
    assert [(v.code, v.evidence_id) for v in checked.violations] == [("GATES_CHANGED", "E1")]
    assert tags["E1"] == frozenset()
    assert cli(["verdict", "--run", str(path)], capsys)[0] == ExitCode.CHECK_FAILED


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        (f"Residents & officials said {QUOTE}.\n", QUOTE),
        (QUOTE, QUOTE),
        (f"Residents said\u00a0{QUOTE}\u2014officials agreed.\n", QUOTE),
    ],
    ids=["ampersand-in-prose", "whole-file", "nbsp-and-dash-edges"],
)
def test_ordinary_text_still_backs_a_quote(run: RunDir, text: str, quote: str) -> None:
    """Holds. I6 control for the M1-07 boundary fixes: a bare `&` in prose, a quote that is
    the whole file (boundaries at the start and end of the text), and visible separators (a
    no-break space, an em dash) at the edges of the quote are accepted in plain text. Markdown
    is refused as markup since the second audit (cite its extracted text)."""
    write_page(run, "pages/w.txt", text, encoding="utf-8")
    assert accepted(run, file="pages/w.txt", quote=quote)


@pytest.mark.parametrize(
    "filler", ["ㅤ", "ᅟ", "\U000e0041"], ids=["hangul-filler", "u115f", "tag-character"]
)
def test_invisible_letters_and_tag_characters_keep_a_word_whole(run: RunDir, filler: str) -> None:
    """Holds. I6: the invisible Hangul fillers are letters (category Lo), so they never make a
    boundary, and tag characters (category Cf) count as word characters (`_word_char`); a
    quote of "authentic ..." inside "in<filler>authentic" is refused."""
    write_page(
        run,
        "pages/w.txt",
        f"Experts call this an in{filler}authentic image of the flood.\n",
        encoding="utf-8",
    )
    assert not accepted(run, file="pages/w.txt", quote="authentic image of the flood")


@pytest.mark.parametrize(
    ("literal", "finite"),
    [
        ("1E400", False),
        ("-1.8e308", False),
        ("123456789e999999999999", False),
        ("1e-400", True),  # underflows to 0.0: finite
        ("1" + "0" * 400, True),  # an integer, never a float
    ],
)
def test_json_numbers_beyond_the_float_range_are_refused(literal: str, finite: bool) -> None:
    """Holds. `envelope.parse_json_bytes` (M1-07 fix): every float literal that overflows to
    infinity is refused (upper-case exponent, negative, a huge exponent), while an underflow
    to 0 and a large integer stay valid JSON numbers."""
    data = f'{{"x": {literal}}}'.encode()
    if finite:
        assert isinstance(parse_json_bytes(data, "x.json"), dict)
    else:
        with pytest.raises(BadInputError, match="float range"):
            parse_json_bytes(data, "x.json")


def test_gate_context_exposes_no_claim_wording() -> None:
    """Holds. I9 (M1-07 fix): the context a predicate receives holds the target claim's value
    only; no field of it is a `Claim`, so neither the claim's text nor its kind is reachable."""
    fields = set(GateContext.__dataclass_fields__)
    # subject_files: the board's subject files, fixed at init, not the agent's choice after it
    # (ADR-0030 section 14.1, B-247; I9)
    assert fields == {
        "schema", "document", "target_object", "pointer", "target", "claim_value", "subject_files"
    }  # fmt: skip
