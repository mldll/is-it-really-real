"""Tests for irr_common.textnorm (task M1-02, acceptance criterion 3)."""

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from irr_common.cli import BadInputError, RefusedError
from irr_common.textnorm import (
    MAX_TEXT_BYTES,
    normalize_text,
    quote_in_bytes,
    quote_in_file,
    quote_letters,
)

PAGE = (
    "Local news, 2 March.\n\nResidents said \u201cthe  street was\tflooded\u201d on "
    "1\u20132 March \u2014 the photo\u2019s author is unknown.\n"
)


@pytest.fixture
def page(tmp_path: Path) -> Path:
    path = tmp_path / "page.txt"
    path.write_text(PAGE, encoding="utf-8")
    return path


# --- normalize_text ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  A\u00a0 b\n\tC  ", "a b c"),  # whitespace runs (incl. NBSP) collapse; ends trimmed
        ("\u201cquoted\u201d \u2018single\u2019", "\"quoted\" 'single'"),
        ("\u201e\u201f\u201a\u201b", "\"\"''"),
        ("\u00abguillemets\u00bb \u2039one\u203a", "\"guillemets\" 'one'"),
        ("a\u2013b\u2014c\u2012d\u2015e\u2212f\u2010g\u2011h", "a-b-c-d-e-f-g-h"),
        ("STRASSE Stra\u00dfe", "strasse strasse"),  # casefold
        ("\uff21\uff22\uff23 \ufb01", "abc fi"),  # NFKC: full-width letters, ligature
        ("e\u0301", "\u00e9"),  # NFKC composes
    ],
)
def test_normalize_text(raw: str, expected: str) -> None:
    assert normalize_text(raw) == expected


def test_normalize_text_does_nothing_else() -> None:
    # No stemming, no punctuation removal, no fuzzy matching.
    assert normalize_text("Floods, flooding!") == "floods, flooding!"


@given(st.text(max_size=60))
def test_normalize_text_is_idempotent(text: str) -> None:
    once = normalize_text(text)
    assert normalize_text(once) == once


# --- quote_in_file: text files -----------------------------------------------------------------


@pytest.mark.parametrize(
    "quote",
    [
        'Residents said "the street was flooded" on 1-2 March',  # straight quotes, hyphen
        "RESIDENTS SAID \u201cTHE STREET WAS FLOODED\u201d",  # case
        "said \u201cthe\nstreet   was flooded\u201d on 1\u20132 march",  # whitespace, en dash
        "the photo's author is unknown.",  # straight apostrophe vs curly
        "Local news, 2 March. Residents",  # across a paragraph break
    ],
)
def test_quote_matches_after_normalisation(page: Path, quote: str) -> None:
    assert quote_in_file(page, quote)


@pytest.mark.parametrize(
    "quote",
    [
        "Residents said the street was flooded",  # missing quote marks are not "nothing else"
        "Residents said \u201cthe street flooded\u201d",  # missing word
        "Residents siad \u201cthe street was flooded\u201d",  # typo
        "the photo author is unknown",  # missing apostrophe-s
        "Residents said \u201cthe street was flooded\u201d on 1 March",  # changed content
    ],
)
def test_quote_does_not_match_when_text_differs(page: Path, quote: str) -> None:
    assert not quote_in_file(page, quote)


@pytest.mark.parametrize("name", ["notes.md", "notes.MD", "notes.markdown"])
def test_markdown_is_markup_and_is_refused(tmp_path: Path, name: str) -> None:
    """Markdown source is not the text a reader sees (emphasis joins words, comments and link
    definitions are hidden): like HTML, it is cited through its extracted visible text."""
    path = tmp_path / name
    path.write_text("# Title\n\nThe **bridge** collapsed in 2019.\n", encoding="utf-8")
    with pytest.raises(BadInputError, match="Markdown") as exc:
        quote_in_file(path, "The **bridge** collapsed in 2019.")
    assert exc.value.hint is not None
    assert ".txt" in exc.value.hint


def test_utf8_bom_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "bom.txt"
    path.write_bytes("\ufeffBridge collapsed in 2019".encode())
    assert quote_in_file(path, "Bridge collapsed")


# --- quote_in_file: JSON -----------------------------------------------------------------------


@pytest.fixture
def doc(tmp_path: Path) -> Path:
    path = tmp_path / "out.json"
    data = {
        "schema": "irr.test/1",
        "result": {
            "pages": [
                {"title": "Flood in city X", "text": "The photo was taken on 1 March 2026."},
                {"title": "Other", "text": "An unrelated story about a bridge."},
            ],
            "split": ["The photo was", "taken in 2019"],
            "a key that is long enough": 1,
        },
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_json_quote_inside_one_string_value(doc: Path) -> None:
    assert quote_in_file(doc, "the photo was TAKEN on 1 march 2026")


def test_json_quote_split_across_two_values_does_not_match(doc: Path) -> None:
    assert not quote_in_file(doc, "The photo was taken in 2019")


def test_json_keys_and_syntax_are_not_searched(doc: Path) -> None:
    assert not quote_in_file(doc, "a key that is long enough")
    assert not quote_in_file(doc, '"title": "Flood in city X"')


def test_json_quote_is_searched_below_the_pointer_only(doc: Path) -> None:
    assert quote_in_file(doc, "unrelated story", pointer="/result/pages/1")
    assert not quote_in_file(doc, "The photo was taken on 1 March", pointer="/result/pages/1")
    assert quote_in_file(doc, "The photo was taken on 1 March", pointer="/result/pages/0/text")


# --- quote_in_file: unsupported and malformed files --------------------------------------------


@pytest.mark.parametrize("name", ["page.html", "page.HTM", "photo.jpg", "data.csv", "noext"])
def test_unsupported_file_types_are_bad_input(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_text("The photo was taken on 1 March 2026.", encoding="utf-8")
    with pytest.raises(BadInputError):
        quote_in_file(path, "The photo was taken")


def test_html_error_points_to_extracted_text(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text("<p>The photo was taken</p>", encoding="utf-8")
    with pytest.raises(BadInputError) as exc:
        quote_in_file(path, "The photo was taken")
    assert exc.value.hint is not None
    assert ".txt" in exc.value.hint


def test_undecodable_text_is_bad_input(tmp_path: Path) -> None:
    path = tmp_path / "bad.txt"
    path.write_bytes(b"\xff\xfe\x00 not utf-8 \xc3\x28")
    with pytest.raises(BadInputError):
        quote_in_file(path, "not utf-8")


def test_invalid_json_is_bad_input(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"a": "x", "a": "y"}', encoding="utf-8")  # duplicate keys
    with pytest.raises(BadInputError):
        quote_in_file(path, "something long")


def test_pointer_on_text_file_is_bad_input(page: Path) -> None:
    with pytest.raises(BadInputError):
        quote_in_file(page, "Residents said", pointer="/0")


def test_unresolvable_pointer_is_bad_input(doc: Path) -> None:
    with pytest.raises(BadInputError):
        quote_in_file(doc, "The photo was taken", pointer="/result/pages/9")


def test_unreadable_file_is_bad_input(tmp_path: Path) -> None:
    path = tmp_path / "dir.txt"
    path.mkdir()
    with pytest.raises(BadInputError):
        quote_in_file(path, "something long")


def test_oversized_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "big.txt"
    with path.open("wb") as handle:
        handle.truncate(MAX_TEXT_BYTES + 1)
    with pytest.raises(RefusedError):
        quote_in_file(path, "something long")


# --- word boundaries, hidden markup, envelope scope (evidence-auditor findings) ---------------


@pytest.mark.parametrize(
    ("text", "quote", "found"),
    [
        ("an inauthentic image of the flood", "authentic image of the flood", False),
        ("the photo is really from 2019", "the photo is real", False),
        ("the photo is real, says the agency", "the photo is real", True),
        ("(the photo is real)", "the photo is real", True),
        ("first: the photo is real; then", "the photo is real;", True),
        ("authentic image of the flood", "authentic image of the flood", True),
        ("the photo is real and the photo is realistic", "the photo is real", True),
    ],
)
def test_quote_starts_and_ends_on_word_boundaries(
    tmp_path: Path, text: str, quote: str, found: bool
) -> None:
    path = tmp_path / "w.txt"
    path.write_text(text, encoding="utf-8")
    assert quote_in_file(path, quote) is found


def test_envelope_quotes_come_from_result_only(tmp_path: Path) -> None:
    path = tmp_path / "out.json"
    path.write_text(
        json.dumps(
            {
                "schema": "irr.test/1",
                "params": {"query": "planted text the agent passed in"},
                "warnings": ["another planted sentence"],
                "result": {"text": "The photo was taken on 1 March 2026."},
            }
        ),
        encoding="utf-8",
    )
    assert quote_in_file(path, "The photo was taken on 1 March")
    assert not quote_in_file(path, "planted text the agent passed in")
    assert not quote_in_file(path, "another planted sentence")
    assert quote_in_file(path, "The photo was taken", pointer="/result")
    with pytest.raises(BadInputError, match="/result"):
        quote_in_file(path, "planted text the agent passed in", pointer="/params")


def test_plain_json_is_searched_whole(tmp_path: Path) -> None:
    path = tmp_path / "plain.json"
    path.write_text(json.dumps({"params": "The photo was taken in 2019."}), encoding="utf-8")
    assert quote_in_file(path, "The photo was taken")


# --- ADR-0015 section 8 (M3-09, B-040): superscripts kept, letters and digits counted ----------


def test_superscripts_are_not_folded_into_digits() -> None:
    assert normalize_text("10²") == "10²"
    page = "It rose by 10² metres.".encode()
    assert not quote_in_bytes(page, "p.txt", "by 102 metres")
    assert quote_in_bytes(page, "p.txt", "by 10² metres")


FULL_WIDTH_102 = "".join(chr(0xFF10 + d) for d in (1, 0, 2))
FULL_WIDTH_LETTERS = "".join(chr(0xFF21 + i) for i in range(8))  # A to H, full width


def test_full_width_digits_still_match() -> None:
    assert normalize_text(FULL_WIDTH_102) == "102"
    assert quote_in_bytes(f"Road {FULL_WIDTH_102} is closed.".encode(), "p.txt", "Road 102 is")


@pytest.mark.parametrize("kept", ["½", "①", "₂", "¹"])
def test_other_no_characters_are_kept(kept: str) -> None:
    assert normalize_text(f"a{kept}b") == f"a{kept}b"


@pytest.mark.parametrize(
    ("quote", "letters"),
    [
        ("!!!!!!!!", 0),
        ("a b c d e f g", 7),
        ("​a​b​c​d​e​f​g​", 7),
        ("ab²cd³ef¹gh", 8),
        (FULL_WIDTH_LETTERS, 8),
        ("1 March 26", 8),
    ],
)
def test_the_quote_minimum_counts_letters_and_digits(quote: str, letters: int) -> None:
    assert quote_letters(quote) == letters
