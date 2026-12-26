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
    "figures",
    "holds_figures",
    "office_for",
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


# What may stand between two digits of one figure: `.` `,` `'`, the typographic apostrophe, a
# space, a no-break space, a thin space and the narrow no-break space many sites write for it.
_SEPARATORS = ".,' \u2019\u00a0\u2009\u202f"
_FIGURE_RE = re.compile(rf"[0-9]+(?:[{re.escape(_SEPARATORS)}][0-9]+)*")
# What `http.redact_url` records for a secret value, normalised as `url_words` gives it.
REDACTED_VALUE = "redacted"
_YEAR_RE = re.compile(r"(?:19|20)[0-9]{2}")


def _ascii_digit(char: str) -> str:
    value = unicodedata.decimal(char, None)
    return char if value is None else str(value)


def figures(text: str) -> frozenset[str]:
    """The figures of `text` as bare digits: its runs of decimal digits of any script, single
    separators between two digits removed (`3.7` and `3,7` are `37`; `389,200` and `389 200` are
    `389200`). A figure of exactly four digits from 1900 to 2099 is read as a year and left out,
    also when it was written `2,026`.

    Two texts with a common figure hold the same digits, not the same number: `1,234` and `12,34`
    are equal here, by design, as are a value and its negative, or 3 % and "3 regions". Two numbers
    with one separator between them ("in 2026 389,200 people") read as one. A number in words
    ("two million") is no figure. The board does not call this: `holds_figures` reads figures the
    same way, but where they stand in a longer text.
    """
    return frozenset(run for _, _, run in _figure_places(text) if not _YEAR_RE.fullmatch(run))


def _figure_places(text: str) -> list[tuple[int, int, str]]:
    """The (start, end, bare digits) of every figure of `text`, years too."""
    plain = "".join(map(_ascii_digit, text))
    return [
        (m.start(), m.end(), re.sub(r"[^0-9]", "", m.group())) for m in _FIGURE_RE.finditer(plain)
    ]


def _marked(text: str, place: tuple[int, int, str]) -> bool:
    after = text[place[1] : place[1] + 2]
    beside = text[max(place[0] - 1, 0) : place[0]] + after.removeprefix(" ")[:1]
    return any(unicodedata.category(char) == "No" for char in beside)


def _whole_figures(text: str, words: str) -> list[tuple[list[tuple[int, int, str]], bool]]:
    """For each place where `words` stand in `text` (`textnorm.quote_places`): the figures of the
    text that lie wholly inside it, years too, and whether it cuts one. A number with a fraction
    or a raised digit at its edge (`3\u00bd`, `3 \u00bd`) is another number, so its digits count as
    cut."""
    marked, places = quote_places(text, words)
    if not places:
        return []
    numbers = _figure_places(marked)  # in order, none over another
    found = []
    for start, end in places:
        first = bisect_right(numbers, start, key=itemgetter(1))
        touched = numbers[first : bisect_left(numbers, end, key=itemgetter(0))]
        inside = [n for n in touched if n[0] >= start and n[1] <= end and not _marked(marked, n)]
        found.append((inside, len(inside) < len(touched)))
    return found


def _bare(figure: str) -> str:
    return figure.lstrip("0")


def _requested(figure: str, parts: Sequence[Sequence[str]]) -> bool:
    """Whether one of `parts`, each the runs of digits of an address part, spells `figure`: as one
    run or as runs next to each other (`1,200.00` spells `1200`), leading zeros aside."""
    wanted = _bare(figure)
    for runs in parts:
        for first in range(len(runs)):
            joined = ""
            for run in runs[first:]:
                joined = _bare(joined + run)
                if joined == wanted:
                    return True
                if len(joined) > len(wanted):
                    break
    return False


def holds_figures(
    page: str, quote: str, checked: str, span: str, urls: Iterable[str]
) -> bool:  # fmt: skip
    """Whether `quote`, words of the text `page`, holds every figure of a claim's `span`, words of
    the `checked` text, and one of them at least is no year (decided by the maintainer on
    2026-12-26):

    - a year counts as a figure the quote must hold (`1,950` reads as one), never as the only one;
    - a figure is read where it stands in the page and in the checked text, so words that cut a
      number (`1,200` of `1,200,000`) do not hold it, and a line break, a tab or two spaces between
      digits never join them;
    - a figure that `urls`, the addresses the page was fetched through, already hold in their
      search words or parameters is the requester's, and does not count, however it is spelled
      there; a plain year in an address (`2026`, not `1,950`) picks the period and does not count
      as one; with a value that was
      left out of the record as a secret nobody can tell, so none does.

    False for a span without a figure but years. True says that the page shows the same digits,
    not that they mean the same (`figures`)."""
    needed = [
        (
            {run for _, _, run in whole},
            {run for start, end, run in whole if end - start != 4 or not _YEAR_RE.fullmatch(run)},
        )
        for whole, cut in _whole_figures(checked, span)
        if not cut and any(not _YEAR_RE.fullmatch(run) for _, _, run in whole)
    ]
    if not needed:
        return False
    parts = [part for url in urls for part in url_words(url)]
    if any(REDACTED_VALUE in part for part in parts):
        return False
    digits = [re.findall("[0-9]+", "".join(map(_ascii_digit, part))) for part in parts]
    held = [{run for _, _, run in whole} for whole, _ in _whole_figures(page, quote)]
    return any(
        want <= have and not any(_requested(figure, digits) for figure in numbers)
        for want, numbers in needed
        for have in held
    )
