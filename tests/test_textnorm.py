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
    quote_echoes_url,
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


# --- quote_echoes_url: the search-echo rule (M5-06, ADR-0025 section 3) -----------------------

ECHO_WORDS = "this picture was made by an AI generator"
PLUS = ECHO_WORDS.replace(" ", "+")


def echoes(quote: str, *urls: str) -> bool:
    from irr_common.textnorm import quote_echoes_url

    return quote_echoes_url(quote, urls)


@pytest.mark.parametrize(
    ("url", "quote"),
    [
        # B-089, kept: a quote inside a URL part, whatever its length
        ("https://n.example/search?q=AI+generated+image", "AI generated image"),
        # B-089, kept: a quote containing a part of 8 or more letters
        ("https://n.example/x?q=floodgenerator2026", "Results for floodgenerator2026 here"),
        # a run of 4 words shared with a query value, the page's words around it
        (f"https://n.example/search?q={PLUS}", "was made by an AI generator in our archive"),
        (f"https://n.example/search?q={PLUS}", "nothing found: made by an AI, sorry"),
        # values split on ';' as well as '&'
        (f"https://n.example/search?lang=en;q={PLUS}", f"{ECHO_WORDS} in our archive"),
        # the fragment
        (f"https://n.example/page#{ECHO_WORDS}", "the picture was made by an AI tool"),
        # a ';' parameter of a path segment
        (f"https://n.example/search;q={PLUS}", ECHO_WORDS),
        (f"https://n.example/p;x=1;words={PLUS}/more", "was made by an AI"),
        # path segments after a search-like route segment, case-insensitive
        (
            "https://n.example/search/this%20picture%20was%20made%20by%20an%20AI%20generator",
            ECHO_WORDS,
        ),
        ("https://n.example/SEARCH/this-picture-was-made/page/2", "this picture was made by"),
        ("https://n.example/tag/made_by_an_ai_generator", "fully made by an AI generator"),
        ("https://n.example/de/suche/bild/von/einer/ki/gemacht", "das bild von einer ki"),
        ("https://n.example/buscar;q=1/imagen-hecha-por-una-ia", "la imagen hecha por una ia"),
        # '+', '%20', '_' and '-' separate words
        ("https://n.example/s?q=made%20by_an-AI+generator", "made by an AI generator"),
        # the B-089 tests compare words, so a short search term in a path is read too (review)
        ("https://n.example/search/AI+generated+image/", "Search results for: AI generated image"),
        ("https://n.example/search/AI+generated+image", "AI generated image"),
        ("https://n.example/search/aigeneratedphoto/", "Results for aigeneratedphoto in 2026"),
        ("https://n.example/tag/ai-generated-image", "AI generated image"),
    ],
)
def test_a_quote_echoing_a_listed_url_part_is_refused(url: str, quote: str) -> None:
    """AC2: the B-089 tests stay, and a shared run of 4 or more words with any listed part
    (ADR-0025 section 3) also marks the quote as the requester's words."""
    assert echoes(quote, url)


@pytest.mark.parametrize(
    ("url", "quote"),
    [
        # only 3 consecutive words shared with a part longer than the quote
        (f"https://n.example/search?q={PLUS}", "a picture was made in March by the agency"),
        # a headline slug outside a search route (the stated gap of ADR-0025 section 3)
        ("https://n.example/2024/10/this-picture-was-made-by-an-ai-generator", ECHO_WORDS),
        # a route word that is not a whole segment, or not in the closed list
        ("https://n.example/searching/this-picture-was-made-by-an-ai", ECHO_WORDS),
        ("https://n.example/news/this-picture-was-made-by-an-ai", ECHO_WORDS),
        # the segments before the route segment are not read
        ("https://n.example/this-picture-was-made-by/search/flood", "this picture was made by"),
        # a short value (`lang=en`) is no echo
        ("https://n.example/story?lang=en&page=2", "residents said it rained in en"),
    ],
)
def test_a_quote_not_echoing_a_listed_part_is_accepted(url: str, quote: str) -> None:
    assert not echoes(quote, url)


def test_the_search_routes_are_a_closed_list() -> None:
    from irr_common.textnorm import SEARCH_ROUTE_SEGMENTS

    expected = {"search", "s", "find", "q", "query", "results", "tag", "tags", "buscar",
                "busca", "recherche", "suche", "cerca", "ricerca", "szukaj", "zoeken", "poisk",
                "poshuk", "sok", "haku"}  # fmt: skip
    assert expected == SEARCH_ROUTE_SEGMENTS


def test_every_url_passed_is_read_an_intermediate_hop_too() -> None:
    """AC2/AC3: the requested URL, each hop and the final URL are all read."""
    hop = f"https://n.example/search?q={PLUS}"
    assert echoes(ECHO_WORDS, "https://sho.rt/Ab3", hop, "https://n.example/results/77")
    assert not echoes(ECHO_WORDS, "https://sho.rt/Ab3", "https://n.example/results/77")


def test_words_are_runs_of_letters_and_digits_after_normalisation() -> None:
    """AC2: a word is a maximal run of L* and Nd characters after normalisation; invisible
    characters inside a URL word do not split it (they are removed first)."""
    from irr_common.textnorm import text_words

    assert text_words("Made-by_an+AI%20 gen​erator, 2026!") == (
        "made", "by", "an", "ai", "20", "generator", "2026",
    )  # fmt: skip
    assert echoes(
        "photo made by an ai generator", "https://n.example/s?q=\uff2d\uff21\uff24\uff25+by+an+AI"
    )


# --- M5-08: a `;` inside a query value, in the raw requested URL ----------------------------


@pytest.mark.parametrize(
    "url",
    ["https://s.com/search?q=abcd;efgh", "https://s.com/search?q=ab;cd;ef;gh&page=2"],
)
def test_a_query_value_holding_semicolons_is_also_read_whole(url: str) -> None:
    """Since M5-08 `requested_url` is recorded as requested, so a `;` in a value is no longer
    `%3B` there. Split on `;`, each piece is short; the whole `&` value must still count, or a
    redirected fetch (whose final URL no longer holds the requested form) loses the echo."""
    value = url.split("q=", 1)[1].split("&", 1)[0]
    assert quote_echoes_url(f"the page says {value} here", [url])


# --- Q8 of ADR-0028 (B-200): query parameter names are read as the requester's words ---------


@pytest.mark.parametrize(
    "url",
    [
        "https://site.example/s?the+photo+shows+the+flood+in+X=1",
        "https://site.example/p?id=3&the_photo_shows_the_flood=",
        "https://site.example/p?a=1;the-photo-shows-the-flood=2",
    ],
)
def test_a_quote_repeating_four_words_of_a_parameter_name_is_an_echo(url: str) -> None:
    assert quote_echoes_url("The photo shows the flood in our town.", [url])
    assert quote_echoes_url("photo shows the flood", [url])


@pytest.mark.parametrize(
    "url",
    [
        "https://site.example/story?id=42&utm_source=feed&utm_medium=social",
        "https://site.example/story?ref=homepage&page=2",
    ],
)
def test_ordinary_parameter_names_leave_quotes_alone(url: str) -> None:
    """Names are read as values: a quote is refused only when it holds a name of 8 letters or
    more as words, shares 4 words with one, or lies inside one, so ordinary page text that
    happens to hold a short name (`source`, `page`) is not refused."""
    assert not quote_echoes_url("The source of the photo is a local news page.", [url])
    assert not quote_echoes_url("The photo was shared on the home page of the city.", [url])


def test_an_echo_split_over_two_parameter_names_is_refused() -> None:
    """M6-06 audit: names are read as values, so the request's words spread over two names
    are an echo as they are over two values."""
    url = "https://news.example.org/p?the+photo=1&shows+the+flood=2"
    assert quote_echoes_url("the photo shows the flood", [url])


def test_a_short_parameter_name_inside_a_quote_is_not_an_echo() -> None:
    """As for values, a part under 8 letters inside the quote is no echo."""
    url = "https://site.example/s?photo_id=1"
    assert not quote_echoes_url("The agency gave the photo id of the archive picture.", [url])
