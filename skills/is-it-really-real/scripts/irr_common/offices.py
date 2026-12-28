"""The statistics offices of claims mode (`data/statistics-offices.json`,
`irr.statistics-offices/1`; ADR-0039 section 1, M11-01): which site is a listed office's own, and
whether a quote of a page holds the figures of a claim's words. The board derives `OFFICE_RECORD`
from both (`board_gates`, EVIDENCE-RULES 11.5).

Listed means that the source the file names gave this address for the office on the file's date.
It does not say that a page of the site is right, that it is the office's newest release, or that
a site missing from the list is no statistics office.
"""

import functools
import json
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from operator import itemgetter
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from irr_common.origin import extractor
from irr_common.textnorm import quote_places, url_words
from irr_common.urlforms import web_host

__all__ = [
    "OFFICES_PATH",
    "Office",
    "OfficeList",
    "OfficeSite",
    "holds_figures",
    "office_for",
    "readings",
    "same_figure",
]

OFFICES_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "statistics-offices.json"
_WWW = "www."
_HOST = r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$"
_PATH = r"^(?:/[A-Za-z0-9_-]+)+$"
_DATE = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"


def _is_registrable(host: str) -> bool:
    return extractor()(host).top_domain_under_public_suffix == host


class OfficeSite(BaseModel):
    """One address of an office. A `host` that is a registrable domain lists every host under it;
    any other host lists itself alone, with or without `www.`. `path`, on a host the office shares
    with others, narrows it to that path and what is below it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    host: Annotated[str, Field(pattern=_HOST, min_length=4, max_length=253)]
    path: Annotated[str, Field(pattern=_PATH, max_length=200)] | None = None

    @model_validator(mode="after")
    def _shape(self) -> OfficeSite:
        if not extractor()(self.host).top_domain_under_public_suffix:
            raise ValueError(f"{self.host} is under no registrable domain")
        if self.host.startswith(_WWW) and self.path is None:
            raise ValueError(f"{self.host}: `www.` is written only to keep a shared host exact")
        return self


class Office(BaseModel):
    """A listed office: its name, its state (ISO 3166-1 alpha-2, or `EU`) and its addresses."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1, max_length=200)]
    state: Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
    sites: Annotated[list[OfficeSite], Field(min_length=1)]


class OfficeList(BaseModel):
    """`data/statistics-offices.json`: the offices, sorted by state and name; no address twice."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_: Literal["irr.statistics-offices/1"] = Field(alias="schema")
    version: Annotated[int, Field(ge=1)]
    source: Annotated[str, Field(min_length=1, max_length=2000)]
    retrieved: Annotated[str, Field(pattern=_DATE)]
    offices: Annotated[list[Office], Field(min_length=1)]

    @model_validator(mode="after")
    def _sorted(self) -> OfficeList:
        keys = [(o.state, o.name) for o in self.offices]
        if keys != sorted(set(keys)):
            raise ValueError("the offices are not sorted by state and name, or one is there twice")
        sites = [(s.host.removeprefix(_WWW), s.path) for o in self.offices for s in o.sites]
        if len(sites) != len(set(sites)):
            raise ValueError("an address is listed twice")
        return self


@dataclass(frozen=True)
class _Entry:
    """A listed address as the lookup compares it."""

    host: str  # without `www.`
    under: bool  # a registrable domain: every host under it too
    path: str | None
    office: Office

    def holds(self, host: str, path: str) -> bool:
        if host.removeprefix(_WWW) != self.host and not (
            self.under and host.endswith(f".{self.host}")
        ):
            return False
        return self.path is None or path == self.path or path.startswith(f"{self.path}/")


@functools.cache
def _entries() -> tuple[_Entry, ...]:
    try:
        table = OfficeList.model_validate(json.loads(OFFICES_PATH.read_bytes()))
    except (OSError, ValueError, ValidationError) as err:
        raise RuntimeError(f"broken skill install: {OFFICES_PATH} cannot be read: {err}") from err
    return tuple(
        _Entry(site.host.removeprefix(_WWW), _is_registrable(site.host), site.path, office)
        for office in table.offices
        for site in office.sites
    )


# A `/`, `\` or `.` that a server may decode, percent-encoded once or more often (`%252f`).
_ENCODED_SEPARATOR = re.compile(r"%(?:25)*(?:2f|5c|2e)", re.IGNORECASE)


def _plain_path(path: str) -> bool:
    """Whether `path` names what it spells: no `.` or `..` segment (also before a `;` parameter)
    and no percent-encoded separator, either of which can lead out of the path it starts with."""
    if _ENCODED_SEPARATOR.search(path):
        return False
    return not any(s.partition(";")[0] in (".", "..") for s in path.split("/"))


def office_for(url: object) -> Office | None:
    """The listed statistics office whose own site `url` (an absolute http or https URL) is on, or
    None. The host is read as the origin reads it (`urlforms.web_host`), so a look-alike with a
    sharp s is another site; registrable domains come from the bundled Public Suffix List snapshot;
    no network access.

    A match says whose site it is. It does not say that the page is a statistical release, that it
    holds a figure, or that the figure is right; and None does not say that the site is no
    office's. An archived or proxied copy is on the archive's site, not on the office's.
    """
    if not isinstance(url, str) or "\\" in url:  # a browser reads `\` as `/`: another host or path
        return None
    host = web_host(url)
    if host is None:
        return None
    path = urlsplit(url).path  # parses: `web_host` read it
    if not _plain_path(path):
        return None
    return next((e.office for e in _entries() if e.holds(host, path)), None)


# The marks that join the digits of one figure, by kind (EVIDENCE-RULES 11.5): a kind of groups is
# one mark, however it is typed, and a comma, a point or a middle dot can also mark decimals.
_KINDS = {
    **dict.fromkeys(" \u00a0\u2009\u202f", " "),
    **dict.fromkeys("'\u2019", "'"),
    **{mark: mark for mark in ".,\u00b7"},
}
_DECIMAL_MARKS = ".,\u00b7"
_GROUP_MARKS = ".,' "
_SEPARATORS = "".join(_KINDS)
_FIGURE_RE = re.compile(rf"[0-9]+(?:[{re.escape(_SEPARATORS)}][0-9]+)*")
_DIGITS_RE = re.compile(r"[0-9]+")
# What `http.redact_url` records for a secret value, normalised as `url_words` gives it.
REDACTED_VALUE = "redacted"
_RUN_RE = re.compile(rf"([{_DECIMAL_MARKS}])?([0-9]+)")
# What `fetch.py` stores for a glyph that a PDF does not name, and a decoder for broken bytes.
_UNKNOWN = "\ufffd"
_PLAIN_YEAR_RE = re.compile(r"(?:19|20)[0-9]{2}")

type _Key = Decimal | tuple[str, ...]


def _ascii_digit(char: str) -> str:
    value = unicodedata.decimal(char, None)
    return char if value is None else str(value)


def _whole(runs: Sequence[str], kinds: Sequence[str]) -> str | None:
    """The digits of a whole number written as `runs` of digits joined by separators of `kinds`:
    one run, or groups of three after one to three digits with one kind of group mark. None for
    anything else, and for more than one digit after a leading zero."""
    if runs[0].startswith("0") and (kinds or runs[0] != "0"):
        return None
    if kinds and (
        len(runs[0]) > 3
        or any(len(run) != 3 for run in runs[1:])
        or len(set(kinds)) > 1
        or kinds[0] not in _GROUP_MARKS
    ):
        return None
    return "".join(runs)


def readings(figure: str) -> tuple[Decimal, ...]:
    """The numbers that a figure (digits of any script, joined by single separators) can stand for:
    a whole number, a decimal, both in this order, or none (EVIDENCE-RULES 11.5, M11-07).

    `7,2` is 7.2 and `389 200` is 389200, but `389,200` is both 389200 and 389.200, since a comma or
    a point before exactly three digits can mark either. A date (`3.5.2026`), a year run together
    with a number (`2026 389,200`) and `007` are no number. Nor is `,5`: some write 0.5
    so, but the comma can also belong to a list. Each reading keeps its decimals as they were
    written (`67.0`).

    It says how the figure can be read, not which reading its author meant.
    """
    text = "".join(map(_ascii_digit, figure))
    if text.startswith("."):
        text = f"0{text}"
    if not text[:1].isdigit():
        return ()
    runs = _DIGITS_RE.findall(text)
    kinds = [_KINDS[mark] for mark in _DIGITS_RE.sub("", text)]
    found = [_whole(runs, kinds)]
    if kinds and kinds[-1] in _DECIMAL_MARKS and kinds[-1] not in kinds[:-1]:
        before = _whole(runs[:-1], kinds[:-1])
        found.append(None if before is None else f"{before}.{runs[-1]}")
    return tuple(Decimal(number) for number in found if number is not None)


def _decimals(number: Decimal) -> int:
    return -int(number.as_tuple().exponent)  # digits only: never an infinity or a NaN


def _key(figure: str) -> tuple[_Key, int]:
    """What a figure is compared by, with its number of decimals: its number, the whole one when it
    can be either (so `7,200` is never 7.2), or, when it is no number, its digits and separators as
    they stand, a comma and a point being one kind (decided by the maintainer on 2026-12-28)."""
    if numbers := readings(figure):
        return numbers[0], _decimals(numbers[0])
    parts = (_KINDS.get(part, part).replace(",", ".") for part in re.split("([0-9]+)", figure))
    return tuple(part for part in parts if part), 0


def _shown(figures: Iterable[str]) -> dict[_Key, int]:
    """What a page's `figures` are compared by, each with the most decimals the page shows."""
    shown: dict[_Key, int] = {}
    for key, decimals in map(_key, figures):
        shown[key] = max(decimals, shown.get(key, 0))
    return shown


def same_figure(claimed: str, shown: str) -> bool:
    """Whether the figure `shown` on a page shows the figure `claimed` by a text (decided by the
    maintainer on 2026-12-27; ADR-0039 section 1): both are the same number, and the page gives at
    least as many decimals, so `67.0` shows `67`, but `67`, perhaps rounded, does not show `67.0`.
    Two figures that are no number are the same when they are written alike.

    True says that both can stand for one number, not that they do: `1,234` is the same as `1.234`
    and as `1234`, so a factor of 1,000 can hide there (a stated limit). Nor does it say that they
    mean the same: a value and its negative, or 3 % and "3 regions", are equal here."""
    key, decimals = _key(claimed)
    return _shown([shown]).get(key, -1) >= decimals


def _is_year(figure: str) -> bool:
    """Whether `figure` can be read as a year: a whole number from 1900 to 2099, `2,026` too, but
    not `20.26`; a mark before it changes nothing (`.2026`)."""
    numbers = readings(figure.lstrip(_DECIMAL_MARKS))
    return any(not _decimals(number) and 1900 <= number <= 2099 for number in numbers)


def _gap(text: str, end: int) -> bool:
    """Whether `end` is the start of the text or stands after white space or an opening bracket."""
    before = text[max(end - 1, 0) : end]
    return not before or before.isspace() or unicodedata.category(before) == "Ps"


def _follows_digit(text: str, end: int) -> bool:
    """Whether `end` stands after a space that follows a digit."""
    before = text[max(end - 2, 0) : end]
    return before.endswith(" ") and before[0].isdigit()


def _opens(text: str, end: int) -> bool:
    """Whether a number can begin at `end`: after a gap (`_gap`), but not a space that follows a
    digit (a number torn apart), U+FFFD, which can be one (decided by the maintainer on 2026-12-28),
    or a point (leader points)."""
    behind = text[max(end - 2, 0) : end] in (". ", f"{_UNKNOWN} ")
    return _gap(text, end) and not _follows_digit(text, end) and not behind


def _lead(text: str, start: int) -> str:
    """The mark directly before the digits at `start` that belongs to them: "." for a decimal point
    (`.5` is 0.5), "," for one that nobody can read (`_whole_figures` leaves the figure out), "" for
    none.

    A point belongs to what stands before it after a letter or another point (`No.5`, `...5`). It is
    a decimal point where a number can begin (`_opens`), also with a dash, a currency or a
    mathematical sign there (`-.5`, `($.5)`), but not with a currency sign or a plus after white
    space: it can stand behind a word (`5.2 billion \u20ac.5`, `aged 65 and +.5`). There and after
    anything else the point can end a sentence before a note mark (`7.2 %.5`), so nobody can tell. A
    comma or a middle dot can be a decimal mark, a bullet or a slip after a gap, also with a sign
    there (`,5`, `-,5`), and ends what stands before it elsewhere (`10%,5%`), also after a currency
    sign behind a number (`10 \u20ac,5 \u20ac`)."""
    at = start - 1
    if start < 1 or text[at] not in _DECIMAL_MARKS:
        return ""
    before = text[max(at - 1, 0) : at]
    kind = unicodedata.category(before) if before else ""
    signed = kind in ("Pd", "Sc", "Sm")
    if text[at] != ".":
        amount = kind == "Sc" and _follows_digit(text, at - 1)
        return "," if _gap(text, at) or (signed and not amount and _gap(text, at - 1)) else ""
    if before == "." or kind.startswith(("L", "M")):  # a letter, or a sign on one
        return ""
    behind_words = kind == "Sc" or unicodedata.normalize("NFKC", before) == "+"
    if behind_words and text[max(at - 2, 0) : at - 1].isspace():
        return ","
    return "." if _opens(text, at) or (signed and _opens(text, at - 1)) else ","


def _figure_places(text: str) -> list[tuple[int, int, str]]:
    """The (start, end, figure) of every figure of `text`, years too, its digits in ASCII and a mark
    before them as `_lead` reads it. Two numbers with one separator between them ("in 2026 389,200
    people") are one figure. A number in words ("two million") is none."""
    plain = "".join(map(_ascii_digit, text))
    found = []
    for match in _FIGURE_RE.finditer(plain):
        lead = _lead(plain, match.start())
        found.append((match.start() - len(lead), match.end(), lead + match.group()))
    return found


def _marked(text: str, place: tuple[int, int, str]) -> bool:
    """Whether the digits at `place` may be a part of another number: a fraction or a raised digit
    stands beside them, directly or after them behind one space, or U+FFFD does, a character that
    nobody can name, directly or behind one separator on either side. It can be a digit, so the
    `200` of `\ufffd 200` may be the end of 1 200 (decided by the maintainer on 2026-12-28)."""
    before = text[max(place[0] - 2, 0) : place[0]]
    after = text[place[1] : place[1] + 2]
    if any(unicodedata.category(c) == "No" for c in before[-1:] + after.removeprefix(" ")[:1]):
        return True
    near = before if before.endswith(tuple(_SEPARATORS)) else before[-1:]
    near += after if after.startswith(tuple(_SEPARATORS)) else after[:1]
    return _UNKNOWN in near


def _whole_figures(text: str, words: str) -> list[tuple[list[tuple[int, int, str]], bool]]:
    """For each place where `words` stand in `text` (`textnorm.quote_places`): the figures of the
    text that lie wholly inside it, years too, and whether it cuts one. A number with a fraction
    or a raised digit at its edge (`3\u00bd`, `3 \u00bd`) is another number, and beside U+FFFD
    nobody can tell which one it is (`7\ufffd2`, M11-10), so its digits count as cut, and so do
    those behind a mark that nobody can read (`,5`; `_lead`)."""
    marked, places = quote_places(text, words)
    if not places:
        return []
    numbers = _figure_places(marked)  # in order, none over another
    found = []
    for start, end in places:
        first = bisect_right(numbers, start, key=itemgetter(1))
        touched = numbers[first : bisect_left(numbers, end, key=itemgetter(0))]
        inside = [n for n in touched if n[0] >= start and n[1] <= end and not _marked(marked, n)]
        inside = [n for n in inside if not n[2].startswith(",")]
        found.append((inside, len(inside) < len(touched)))
    return found


def _bare(figure: str) -> str:
    return figure.lstrip("0")


def _digits(figure: str) -> str:
    return "".join(_DIGITS_RE.findall(figure))


def _runs(part: str) -> list[tuple[str, str]]:
    """The runs of digits of an address part, each with the decimal mark directly before it."""
    return _RUN_RE.findall("".join(map(_ascii_digit, part)))


def _requested(
    figure: str, parts: Sequence[Sequence[tuple[str, str]]], *, zeros: bool = False
) -> bool:
    """Whether one of `parts`, each the `_runs` of an address part, spells `figure`: as one run
    or as runs next to each other (`1,200.00` spells `1200`), leading zeros aside. A figure that
    can only be a decimal (`6.26`, not `6.260`) is also spelled without the zeros at its end
    (`67` spells `67.0`), with `zeros` also with any number of them behind a mark (`6.700`
    spells `6.70`, `6700` does not). A plain year without a mark spells no decimal (`20.26`): it
    picks a period (decided by the maintainer on 2026-12-28)."""
    digits = _digits(figure)
    numbers = readings(figure)
    decimals = _decimals(numbers[0]) if len(numbers) == 1 else 0
    kept = _bare(digits[:-decimals] + digits[-decimals:].rstrip("0")) if decimals else _bare(digits)
    spellings = {_bare(digits), kept}
    longest = max(map(len, spellings))
    for runs in parts:
        for first, (mark, start) in enumerate(runs):
            if not _bare(start):  # zeros: they spell a zero, and lead no other number
                if "" in spellings:
                    return True
                continue
            marked = bool(mark or (first and not _bare(runs[first - 1][1])))  # `.50`, `0-50`
            period = decimals and not marked and _PLAIN_YEAR_RE.fullmatch(start)
            joined = ""
            for _, run in runs[first:]:
                marked = marked or bool(joined)
                joined = _bare(joined + run)
                if joined in spellings and not (period and joined == start):
                    return True
                further = zeros and decimals and marked and joined.startswith(kept)
                if further and not joined.removeprefix(kept).strip("0"):
                    return True
                if len(joined) > longest:
                    break
    return False


def _equal_digits(figures: Iterable[str], theirs: Iterable[str]) -> bool:
    """Whether a page's figures `theirs` hold the `figures` of a span digit for digit, as M11-01
    compared them: a middle dot joined no digits, and a decimal such as `20.26` was a year."""
    ours = {_digits(figure) for figure in figures if "\u00b7" not in figure}
    if any("\u00b7" in figure for figure in figures) or all(map(_PLAIN_YEAR_RE.fullmatch, ours)):
        return False
    return ours <= {_digits(figure) for figure in theirs if "\u00b7" not in figure}


def holds_figures(
    page: str, quote: str, checked: str, span: str, urls: Iterable[str]
) -> bool:  # fmt: skip
    """Whether `quote`, words of the text `page`, holds every figure of a claim's `span`, words of
    the `checked` text, and one of them at least is no year (decided by the maintainer on
    2026-12-26):

    - figures are compared as numbers (`same_figure`; decided by the maintainer on 2026-12-27);
    - a year counts as a figure the quote must hold (`1,950` reads as one), never as the only one;
    - a figure is read where it stands in the page and in the checked text, so words that cut a
      number (`1,200` of `1,200,000`) do not hold it, and a line break, a tab or two spaces between
      digits never join them;
    - a figure that `urls`, the addresses the page was fetched through, already hold in their
      search words or parameters is the requester's, and does not count, however it is spelled
      there, and so is one that the page shows for the span's (`6.70` for `6.7`), also with further
      zeros (`6.700`) unless the quote holds the span's figures digit for digit; a plain year in an
      address (`2026`, not `1,950`) picks the period and does not count as one; with a value that
      was left out of the record as a secret nobody can tell, so none does.

    False for a span without a figure but years, and for one that holds U+FFFD: that can be a figure
    the page lacks (decided by the maintainer on 2026-12-28, M11-10). True says that the page shows
    the same numbers, as far as their separators tell, not that they mean the same
    (`same_figure`)."""
    if _UNKNOWN in span:
        return False
    # Words that stand in many places mostly hold the same figures there: each set counts once.
    spans = {
        frozenset(figure for _, _, figure in whole)
        for whole, cut in _whole_figures(checked, span)
        if not cut
    }
    needed = [figures for figures in spans if not all(map(_is_year, figures))]
    if not needed:
        return False
    parts = [part for url in urls for part in url_words(url)]
    if any(REDACTED_VALUE in part for part in parts):
        return False
    runs = list(map(_runs, parts))
    requested = functools.cache(lambda figure, zeros: _requested(figure, runs, zeros=zeros))
    quotes = [
        (figures, _shown(figures))
        for figures in {
            frozenset(f for _, _, f in whole) for whole, _ in _whole_figures(page, quote)
        }
    ]
    for figures in needed:
        ours = {figure for figure in figures if not _PLAIN_YEAR_RE.fullmatch(figure)}
        if any(requested(figure, False) for figure in ours):
            continue
        keys = {_key(figure)[0] for figure in ours}
        for theirs, shown in quotes:
            if not all(shown.get(key, -1) >= decimals for key, decimals in map(_key, figures)):
                continue
            zeros = not _equal_digits(figures, theirs)
            if not any(requested(figure, zeros) for figure in theirs if _key(figure)[0] in keys):
                return True
    return False
