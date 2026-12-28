"""Tests for `irr_common.pdf_text`: what of a PDF counts as visible text, its limits, and the child
process (tasks M11-02 and M11-10, ADR-0039 section 2). The files come from
`tests/fixtures/pdf_fixtures.py`.

`extract` is what the child runs; most tests call it here, in the test's own process, because each
file is well-formed. `read_pdf` (the child) is tested on the damaged ones.
"""

import math
import os
import sys
import time
from pathlib import Path

import pytest
from irr_common import pdf_text
from irr_common.pdf_text import extract, read_pdf
from irr_common.visible_text import clean_lines

from tests.fixtures.pdf_fixtures import LETTER, Page, Text, line, pdf

VISIBLE = "The bridge is open."
STATES = "/T0 << /ca 0 >> /T1 << /CA 0 >> /T2 << /ca 0 /CA 0 >>"


def words(data: bytes, pages: int = 300, chars: int = 1_000_000) -> str:
    """The text of `data` as `read_pdf` cleans it, without starting the child."""
    return clean_lines(extract(data, pages, chars).text)


def written(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "file.pdf"
    path.write_bytes(data)
    return path


# What is read


def test_the_words_of_every_page_come_in_order_with_line_breaks() -> None:
    data = pdf(
        [
            Page([line("Flood in the old town.", y=700), line("Größe: 1,200 Häuser.", y=680)]),
            Page([line("Повінь у старому місті.")]),  # noqa: RUF001
        ]
    )
    expected = "Flood in the old town.\nGröße: 1,200 Häuser.\nПовінь у старому місті."  # noqa: RUF001
    assert words(data) == expected


def test_a_hyphen_at_a_line_end_joins_the_word() -> None:
    data = pdf([Page([line("This is an exam-", y=700), line("ple of a report.", y=686)])])
    assert words(data) == "This is an example of a report."


def test_a_character_past_the_basic_plane_is_one_character() -> None:
    assert words(pdf([Page([line("Rain 😀 today")])])) == "Rain 😀 today"


@pytest.mark.parametrize("render", [0, 1, 2, 4, 5, 6])
def test_every_painting_render_mode_is_read(render: int) -> None:
    assert words(pdf([Page([line(VISIBLE, render=render)])])) == VISIBLE


def test_white_text_is_kept_a_stated_limit() -> None:
    """The background is not known, so the colour alone does not hide text."""
    assert words(pdf([Page([line(VISIBLE, before="1 1 1 rg")])])) == VISIBLE


def test_rotated_pages_and_offset_boxes_keep_their_text() -> None:
    offset = Page([line(VISIBLE, x=1100, y=1500)], media_box=(1000, 1000, 1612, 1792))
    turned = Page([line(VISIBLE, x=560, y=700)], extra="/Rotate 90")
    assert words(pdf([offset])) == VISIBLE
    assert words(pdf([turned])).startswith("The brid")  # the rest runs past the page's edge


# AC2: what a reader cannot see is dropped


HIDDEN = {
    "render mode 3": line("SECRET", y=600, render=3),
    "render mode 7": line("SECRET", y=600, render=7),
    "transparent fill": line("SECRET", y=600, before="/T0 gs"),
    "transparent stroke": line("SECRET", y=600, before="/T1 gs", render=1),
    "transparent fill and stroke": line("SECRET", y=600, before="/T2 gs", render=2),
    "half a point": line("SECRET", y=600, size=0.5),
    "scaled to nothing": line("SECRET", x=0, y=0, before="0.01 0 0 0.01 100 600 cm"),
    "squeezed flat": line("SECRET", x=0, y=0, before="1 0 0 0.01 100 600 cm"),
    "below the page": line("SECRET", y=-30),
    "beside the page": line("SECRET", x=700),
    "mostly past the edge": line("SECRET", y=-8),
    "transparent group": Text("", "q /T0 gs /X0 Do Q"),
    "nested transparent group": Text("", "q /T0 gs /X1 Do Q"),
    "scaled by its form": Text("", "/X2 Do"),
}
FORMS = [
    (line("SECRET", y=300), "/Group << /S /Transparency >>"),
    (Text("", "/X0 Do"), "/Group << /S /Transparency >>"),
    (line("SECRET", x=0, y=0), "/Matrix [0.01 0 0 0.01 100 300]"),
]


@pytest.mark.parametrize("hidden", HIDDEN.values(), ids=HIDDEN.keys())
def test_hidden_text_is_dropped(hidden: Text) -> None:
    data = pdf([Page([line(VISIBLE), hidden])], states=STATES, forms=FORMS)
    assert words(data) == VISIBLE
    alone = pdf([Page([hidden])], states=STATES, forms=FORMS)
    assert words(alone) == ""


@pytest.mark.parametrize("form", ["/X0 Do", "/X1 Do"])
def test_the_same_text_in_opaque_groups_is_read(form: str) -> None:
    data = pdf([Page([Text("", form)])], states=STATES, forms=FORMS)
    assert words(data) == "SECRET"


def test_stroke_or_fill_alone_shows_filled_and_stroked_text() -> None:
    both = [
        line("Fill hidden.", y=700, before="/T0 gs", render=2),
        line("Stroke hidden.", y=600, before="/T1 gs", render=2),
    ]
    assert words(pdf([Page(both)], states=STATES)) == "Fill hidden.\nStroke hidden."


@pytest.mark.parametrize("inherited", [False, True])
def test_text_outside_the_crop_box_is_dropped(inherited: bool) -> None:
    texts = [line("Inside.", x=250, y=300), line("Outside.", x=20, y=20)]
    crop = "/CropBox [200 200 400 400]"
    data = pdf([Page(texts, extra="" if inherited else crop, media_box=None)])
    if inherited:  # the page tree's own box; the offsets of the cross-reference table move
        assert words(data) == "Inside.\nOutside."
        data = data.replace(b"/MediaBox [0 0 612 792]", crop.encode() + b"/MediaBox [0 0 612 792]")
    assert words(data) == "Inside."


SHOWN = "BT /F1 12 Tf 72 700 Td {} Tj"


@pytest.mark.parametrize(
    ("before", "hidden", "after", "expected"),
    [
        ("Not ", "really ", "true", "Not true"),
        ("Not", "really", "true", "Not true"),
        ("12", "XXXXXX", "000 people", "12 000 people"),
    ],
)
def test_hidden_words_never_glue_the_visible_ones(
    before: str, hidden: str, after: str, expected: str
) -> None:
    """Above all, no figure arises that the page does not show."""
    texts = [Text(before, SHOWN), Text(hidden, "3 Tr {} Tj"), Text(after, "0 Tr {} Tj ET")]
    assert words(pdf([Page(texts)])) == expected


def test_a_line_that_leaves_the_page_and_comes_back_is_not_glued() -> None:
    out = Text("XXX", "1 0 0 1 72 -40 Tm {} Tj")
    back = Text("000 people", "1 0 0 1 86 700 Tm {} Tj ET")
    assert "12000" not in words(pdf([Page([Text("12", SHOWN), out, back])]))


@pytest.mark.parametrize("before", ["", "/T0 gs"])
def test_a_visible_line_over_an_identical_hidden_one_is_read(before: str) -> None:
    under = line(VISIBLE, before=before, render=0 if before else 3)
    assert words(pdf([Page([under, line(VISIBLE)])], states=STATES)) == VISIBLE


@pytest.mark.parametrize(
    ("scale", "size", "expected"),
    [(0.02, 0.7, "ABBA"), (0.001, 12, "ABBA"), (0.00001, 12, ""), (0.001, 0.5, "")],
)
def test_a_type_3_font_is_measured_by_its_glyphs(scale: float, size: float, expected: str) -> None:
    """Its glyphs have a scale of their own: a font size under 1 can be large on the page."""
    assert words(pdf([Page([line("ABBA", size=size)])], type3=scale)) == expected


def test_a_small_decimal_point_drawn_alone_in_a_type_3_font_is_read() -> None:
    """Judged by its own box (0.48 pt) it would go, and 3.5 would read as two numbers."""
    parts = [Text("3", "BT /F1 4.5 Tf 72 600 Td {} Tj"), Text(".", "{} Tj"), Text("5", "{} Tj ET")]
    assert words(pdf([Page(parts)], type3=0.001)) == "3.5"


def test_flat_text_in_a_type_3_font_is_dropped() -> None:
    flat = line("SECRET", x=0, y=0, before="1 0 0 0.001 72 600 cm")
    assert words(pdf([Page([flat])], type3=0.001)) == ""
    assert words(pdf([Page([flat, line(VISIBLE)])], type3=0.001)) == VISIBLE


# Letters that the file does not name (M11-10)


def every(words: str) -> dict[str, int]:
    """A code for every character of `words`: with it the font names none of them."""
    return {char: 40 + i for i, char in enumerate(sorted(set(words) - {" "}))} | {" ": 32}


def test_m11_10_ac1_a_font_that_names_no_glyph_gives_no_text() -> None:
    data = pdf([Page([line(VISIBLE)])], unnamed=every(VISIBLE))
    read = extract(data, 300, 1000)
    assert (clean_lines(read.text), read.unread_pages, read.cut) == ("", 1, False)


def test_m11_10_ac2_the_other_pages_are_read() -> None:
    pages = [Page([line("XQXQ")]), Page([line(VISIBLE)]), Page([line("QX")])]
    read = extract(pdf(pages, unnamed={"X": 48, "Q": 49}), 300, 1000)
    assert (clean_lines(read.text), read.unread_pages, read.pages) == (VISIBLE, 2, 3)


# The codes that PDFium or Python would read as something else are among them: 0 (for which PDFium
# reports no missing name), 2 (its mark for a hyphen at a line end), and those of white space.
CODES = [0, 1, 2, 9, 10, 11, 12, 13, 28, 31, 32, 44, 45, 48, 65, 127, 133, 160, 173, 255]


@pytest.mark.parametrize("code", CODES)
def test_m11_10_ac3_an_unnamed_glyph_is_never_stored_as_its_code(code: int) -> None:
    data = pdf([Page([line("Up7,2%")])], unnamed={",": code})
    read = extract(data, 300, 1000)
    assert (clean_lines(read.text), read.unread_pages) == ("Up7\ufffd2%", 0)


@pytest.mark.parametrize("code", [0, 9, 32, 160])
def test_m11_10_an_unnamed_glyph_that_draws_nothing_is_a_gap_or_nothing(code: int) -> None:
    """A font without names has a space too; one of code 0 was dropped before."""
    data = pdf([Page([line("The bridge is open.")])], unnamed={" ": code})
    expected = VISIBLE if code else VISIBLE.replace(" ", "")
    assert (words(data), extract(data, 300, 1000).unread_pages) == (expected, 0)


@pytest.mark.parametrize(("scale", "size"), [(0.02, 0.7), (0.0001, 90), (0.001, 1.5)])
@pytest.mark.parametrize(
    "turned", ["", "0 1 -1 0 400 0 cm", "1 0 0.3 1 0 0 cm", "-1 0 0 1 400 0 cm"]
)
def test_m11_10_an_empty_glyph_is_told_at_every_size(
    scale: float, size: float, turned: str
) -> None:
    text = line("AB BA,", x=100, y=100, size=size, before=turned)
    data = pdf([Page([text])], type3=scale, unnamed={" ": 32, ",": 9})
    assert words(data) == "AB BA\ufffd"


@pytest.mark.parametrize("degrees", [0.05, 0.2, 1, 5, 30, 44, 45, 46, 60, 89, 135, 180, 200])
def test_m11_10_the_unnamed_space_of_tilted_text_stays_a_space(degrees: float) -> None:
    """The box of an empty glyph is parallel to the page, so it is thick when the text is tilted."""
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    before = f"{cos:.6f} {sin:.6f} {-sin:.6f} {cos:.6f} 300 400 cm"
    text = line("It rose by 5 % in May, X", x=0, y=0, size=8, before=before)
    read = extract(pdf([Page([text])], unnamed={" ": 32, "X": 48, ",": 12}), 300, 1000)
    # around 45 degrees every glyph has the same box: one with the code of white space reads as such
    comma = "" if degrees in (44, 45, 46, 135) else "\ufffd"
    assert clean_lines(read.text).split() == f"It rose by 5 % in May{comma} \ufffd".split()


def test_m11_10_a_hyphen_at_a_line_end_still_joins_beside_unnamed_glyphs() -> None:
    texts = [line("This is an exam-", y=700), line("ple of a ~ report.", y=686)]
    assert words(pdf([Page(texts)], unnamed={"~": 2})) == "This is an example of a \ufffd report."


@pytest.mark.parametrize("code", [45, 173])
@pytest.mark.parametrize(("before", "expected"), [("exam~", "example"), ("7~", "7\ufffd\nple")])
def test_m11_10_an_unnamed_hyphen_code_at_a_line_end_a_stated_limit(
    code: int, before: str, expected: str
) -> None:
    """PDFium takes it for a hyphen after a letter, but never joins two numbers."""
    texts = [line(before, y=700), line("ple", y=686)]
    assert words(pdf([Page(texts)], unnamed={"~": code})) == expected


@pytest.mark.parametrize(("unnamed", "read"), [(20, True), (21, False)])
def test_m11_10_ac4_a_page_is_read_up_to_two_thirds(unnamed: int, read: bool) -> None:
    texts = [line("abcdefghij"), line("X" * unnamed, y=600)]
    found = extract(pdf([Page(texts)], unnamed={"X": 48}), 300, 1000)
    expected = "abcdefghij\n" + "\ufffd" * unnamed if read else ""
    assert (clean_lines(found.text), found.unread_pages) == (expected, int(not read))


@pytest.mark.parametrize(
    "uncounted",
    [
        line("XXXXXXXXXX", y=500, render=3),
        line("abcdefghij", y=500, render=3),
        line("XXXXXXXXXX", y=-40),
        line("abcdefghij", y=-40),
        line("a  b  c", y=500, render=3),
        Text("     ", "BT /F1 12 Tf 72 500 Td {} Tj ET"),
    ],
)
def test_m11_10_ac5_what_nobody_sees_counts_on_neither_side(uncounted: Text) -> None:
    """The first page is at the limit and the second one over it, with and without it."""
    at = Page([line("a b", y=700), line("X X X X", y=600), uncounted])
    over = Page([line("a b", y=700), line("X X X X X", y=600), uncounted])
    read = extract(pdf([at, over], unnamed={"X": 48}), 300, 1000)
    assert clean_lines(read.text) == "a b\n\ufffd \ufffd \ufffd \ufffd"
    assert read.unread_pages == 1


def test_m11_10_the_character_limit_counts_what_is_stored() -> None:
    pages = [Page([line("X" * 50)]), Page([line("Page 2.")]), Page([line("XX")])]
    data = pdf(pages, unnamed={"X": 48})
    whole = extract(data, 300, 7)
    assert (clean_lines(whole.text), whole.cut, whole.unread_pages) == ("Page 2.", False, 2)
    cut = extract(data, 300, 4)
    assert (clean_lines(cut.text), cut.cut, cut.unread_pages) == ("Page", True, 1)


def test_m11_10_the_share_is_that_of_the_whole_page_also_past_the_limit() -> None:
    texts = [line("abcdefghij"), line("X" * 21, y=600)]
    read = extract(pdf([Page(texts)], unnamed={"X": 48}), 300, 5)
    assert (clean_lines(read.text), read.cut, read.unread_pages) == ("", False, 1)


def test_m11_10_the_child_tells_the_pages_left_out(tmp_path: Path) -> None:
    pages = [Page([line("XX")]), Page([line("7X2 %")])]
    read = read_pdf(written(tmp_path, pdf(pages, unnamed={"X": 0})), max_chars=1000)
    assert read is not None
    assert (read.text, read.unread_pages, read.pages) == ("7\ufffd2 %", 1, 2)


# Limits


def test_only_the_first_pages_are_read() -> None:
    data = pdf([Page([line(f"Page {n}.")]) for n in range(1, 6)])
    read = extract(data, 3, 1000)
    assert read.pages == 5
    assert clean_lines(read.text) == "Page 1.\nPage 2.\nPage 3."
    assert not read.cut


@pytest.mark.parametrize(("limit", "text", "cut"), [(9, "Page 1.\nP", True), (15, None, False)])
def test_the_text_stops_at_the_character_limit(limit: int, text: str | None, cut: bool) -> None:
    whole = "Page 1.\nPage 2."
    read = extract(pdf([Page([line("Page 1.")]), Page([line("Page 2.")])]), 300, limit)
    assert (clean_lines(read.text), read.cut) == (text or whole, cut)


# The child process (AC4, AC6)


def test_read_pdf_gives_the_cleaned_text_and_title_the_same_each_time(tmp_path: Path) -> None:
    path = written(tmp_path, pdf([Page([line("Two  words\u200b here.")])], title="Größe 😀 Повінь"))
    first = read_pdf(path, max_chars=1000)
    assert first is not None
    assert (first.text, first.title) == ("Two words here.", "Größe 😀 Повінь")
    assert (first.pages, first.cut) == (1, False)
    assert read_pdf(path, max_chars=1000) == first


def test_a_page_past_the_limit_is_counted_by_the_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pdf_text, "MAX_PAGES", 1)
    read = read_pdf(written(tmp_path, pdf([Page([line("One.")])] * 2)), max_chars=1000)
    assert read is not None
    assert (read.text, read.pages) == ("One.", 2)


GOOD = pdf([Page([line(VISIBLE)])] * 3)
UNREADABLE = {
    "truncated": GOOD[: len(GOOD) // 2],
    "random bytes": b"%PDF-" + bytes((i * 73 + 41) % 256 for i in range(4000)),
    "marker only": b"%PDF-1.7\n",
    "password": pdf([Page([line(VISIBLE)])], password="secret"),  # noqa: S106 - a test file's own
}


@pytest.mark.parametrize("data", UNREADABLE.values(), ids=UNREADABLE.keys())
def test_a_file_the_child_cannot_read_gives_none(tmp_path: Path, data: bytes) -> None:
    assert read_pdf(written(tmp_path, data), max_chars=1000) is None


@pytest.mark.parametrize(
    "code",
    [
        "import os; os.abort()",
        "print('not json')",
        """print('{"text": 5, "title": null, "pages": 1, "cut": false, "unread_pages": 0}')""",
        "import sys; sys.stdout.write('x' * 100_000)",
    ],
    ids=["crash", "malformed", "wrong type", "too much output"],
)
def test_a_child_that_misbehaves_gives_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    monkeypatch.setattr(pdf_text, "_CHILD", code)
    assert read_pdf(written(tmp_path, GOOD), max_chars=1000) is None


def stand_in(pid_file: Path) -> str:
    """The code of a child that writes its process ID and then hangs."""
    return (
        f"import os, pathlib, time; pathlib.Path({str(pid_file)!r}).write_text("
        "str(os.getpid()), encoding='ascii'); time.sleep(120)"
    )


def gone(pid: int) -> bool:
    """Whether no process `pid` runs any more (checked for up to 5 s)."""
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.1)
    return False


def test_a_child_that_hangs_is_stopped_and_leaves_no_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file = tmp_path / "pid"
    monkeypatch.setattr(pdf_text, "_CHILD", stand_in(pid_file))
    monkeypatch.setattr(pdf_text, "TIMEOUT_S", 3.0)
    start = time.monotonic()
    assert read_pdf(written(tmp_path, GOOD), max_chars=1000) is None
    assert time.monotonic() - start < 30
    if sys.platform != "win32":  # os.kill(pid, 0) would end the process there, not ask for it
        assert gone(int(pid_file.read_text(encoding="ascii")))


@pytest.mark.skipif(sys.platform == "win32", reason="no memory limit on Windows")
def test_a_child_over_the_memory_limit_gives_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hungry = "import sys; sys.path.append(sys.argv[1]); from irr_common import pdf_text; "
    hungry += "pdf_text._limit_memory(); bytearray(pdf_text.MAX_MEMORY)"
    monkeypatch.setattr(pdf_text, "_CHILD", hungry)
    assert read_pdf(written(tmp_path, GOOD), max_chars=1000) is None


def test_on_windows_the_child_runs_without_a_memory_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "resource", None)  # an import of it would raise
    monkeypatch.setattr(sys, "platform", "win32")
    pdf_text._limit_memory()


def test_the_parser_is_loaded_in_the_child_only() -> None:
    """PDFium is native code: `fetch.py`'s own process never imports it."""
    import subprocess

    scripts = Path(pdf_text.__file__).resolve().parent.parent
    code = "import sys, fetch; print('pypdfium2' in sys.modules, 'pypdfium2_raw' in sys.modules)"
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-c", code], cwd=scripts, capture_output=True, text=True, check=True
    )
    assert done.stdout.split() == ["False", "False"]


def test_the_fixtures_give_the_same_bytes() -> None:
    page = Page([line(VISIBLE)], media_box=LETTER)
    assert pdf([page], title="A") == pdf([page], title="A")


def test_the_library_is_pinned_to_the_version_these_tests_ran_with() -> None:
    """One exact version in `pyproject.toml` and in the header of `fetch.py`, and it is installed:
    the call that reads a render mode is experimental in PDFium, so a new one needs these tests."""
    from importlib.metadata import version

    pin = f'"pypdfium2=={version("pypdfium2")}"'
    root = Path(__file__).resolve().parent.parent
    script = root / "skills/is-it-really-real/scripts/fetch.py"
    assert pin in (root / "pyproject.toml").read_text(encoding="utf-8")
    assert pin in script.read_text(encoding="utf-8").split("# ///", 2)[1]
