"""Result model of `textmatch.py` (`irr.textmatch/1`, task M9-06; ADR-0036 section 4 rule 3).

Pydantic and `irr_common.envelope` only, so `board.py` can read a comparison without the
script. A record lists the visible texts a claims run compared (the fetched pages' `.txt` files
of the given fetch outputs, and the input text as `INPUT`), every near-identical pair and the
clusters those pairs join. It says which texts share most of their wording, not who copied whom,
not that the texts are true, and not that texts it does not pair are independent: a translated
or rewritten copy shares few shingles and is not found.
"""

import re
from fractions import Fraction
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from irr_common.envelope import RunRelativePath

SCHEMA = "irr.textmatch/1"
TEXTMATCH_DIR = "textmatch"
INPUT_ID = "INPUT"
INPUT_TEXT_FILE = "input/text.txt"
SHINGLE_WORDS = 5  # consecutive words per shingle
MIN_WORDS = 40  # a shorter text is recorded `too_short` and is in no pair
# A pair is near-identical when |A and B| / min(|A|, |B|) >= CONTAINMENT (shingle sets). A starting
# value, measured on the task's fixtures (the script's docstring records the measurement).
CONTAINMENT = Fraction(3, 5)
MAX_TEXTS = 500  # texts per call: the pairs grow with the square
TEXT_ID_RE = re.compile(r"^(?:T[1-9][0-9]*|INPUT)$")

Ratio = Annotated[float, Field(ge=0, le=1)]


class TextEntry(BaseModel):
    """One compared text. `id` is `T<n>` for a fetched page (`fetch` and `pointer` name its
    fetch item, `url` its final URL) or `INPUT` for the input text. `origin` is what the
    script read for it (the final URL's `domain:` key, or a listed network's `network:` key;
    the input's recorded origin, None for a pasted text): the board derives every page's origin
    again and does not read this field. `words` counts the text's words (`textnorm.text_words`);
    `too_short` marks a text under `MIN_WORDS` words, which is in no pair."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=TEXT_ID_RE.pattern)]
    file: RunRelativePath
    fetch: RunRelativePath | None = None
    pointer: Annotated[str, Field(pattern=r"^/result/items/(0|[1-9][0-9]*)$")] | None = None
    url: Annotated[str, Field(min_length=1)] | None = None  # as fetch.py recorded it
    origin: Annotated[str, Field(min_length=1, max_length=300)] | None
    words: Annotated[int, Field(ge=0)]
    too_short: bool

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        is_input = self.id == INPUT_ID
        if is_input != (self.file == INPUT_TEXT_FILE):
            raise ValueError(f"the input text is {INPUT_TEXT_FILE}, with id {INPUT_ID}")
        if is_input and (self.fetch, self.pointer, self.url) != (None, None, None):
            raise ValueError("the input text has no fetch item")
        if not is_input and (self.fetch is None or self.pointer is None or self.url is None):
            raise ValueError(f"page text {self.id} names its fetch item and final URL")
        if self.too_short != (self.words < MIN_WORDS):
            raise ValueError(f"too_short marks a text under {MIN_WORDS} words")
        return self


class TextPair(BaseModel):
    """A near-identical pair: `containment` = |A and B| / min(|A|, |B|) of the two texts' shingle
    sets (at least the threshold), `jaccard` = |A and B| / |A or B|, both rounded to 4 decimals.
    `a` comes before `b` in the record's text order."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    a: str
    b: str
    containment: Ratio
    jaccard: Ratio


class Threshold(BaseModel):
    """The comparison's parameters: shingle length in words, the minimum words of a compared
    text and the containment a near-identical pair reaches (a fraction's value, rounded)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    shingle_words: Annotated[int, Field(ge=1)]
    min_words: Annotated[int, Field(ge=1)]
    containment: Ratio


class TextmatchResult(BaseModel):
    """`texts` in the record's order (pages `T1`... in the path order of the given fetch
    outputs and then their items, then `INPUT`), `pairs` the near-identical ones only,
    `clusters` the connected components of those pairs (each in text order, sorted by its first
    member). A text in no cluster matched no other text; that says nothing about where it got
    its information."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    texts: list[TextEntry]
    pairs: list[TextPair]
    clusters: list[list[str]]
    threshold: Threshold

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        order = {t.id: i for i, t in enumerate(self.texts)}
        if len(order) != len(self.texts):
            raise ValueError("text ids repeat")
        if len({t.file for t in self.texts}) != len(self.texts):
            raise ValueError("a text file is listed twice")
        if INPUT_ID not in order:
            raise ValueError("the input text is missing")
        if len(self.texts) > MAX_TEXTS + 1:
            raise ValueError(f"at most {MAX_TEXTS} page texts")
        short = {t.id for t in self.texts if t.too_short}
        for pair in self.pairs:
            if pair.a not in order or pair.b not in order or order[pair.a] >= order[pair.b]:
                raise ValueError(f"pair {pair.a}-{pair.b} names unknown or unordered texts")
            if pair.a in short or pair.b in short:
                raise ValueError(f"pair {pair.a}-{pair.b} holds a text that is too short")
        paired = {t for p in self.pairs for t in (p.a, p.b)}
        seen: set[str] = set()
        for cluster in self.clusters:
            if len(cluster) < 2 or any(t not in order for t in cluster):
                raise ValueError("a cluster holds at least two known texts")
            if [order[t] for t in cluster] != sorted(order[t] for t in cluster):
                raise ValueError("a cluster lists its texts in text order")
            if seen & set(cluster):
                raise ValueError("a text is in two clusters")
            seen |= set(cluster)
        if seen != paired:
            raise ValueError("the clusters hold exactly the texts of the pairs")
        return self


# --- What the board reads from a run's comparisons (claims mode; EVIDENCE-RULES 11.5) --------


class PageRef(BaseModel):
    """A page's visible-text file, by run-relative path and sha256."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class TextCluster(BaseModel):
    """One cluster of a latest `irr.textmatch/1` output of the run (`file`, `sha256`, the
    cluster at `pointer`): the origins the board derives for its page texts (sorted; a text
    whose origin no longer derives is left out) and whether it holds the input text. The board
    merges these origins, and the input's, for supporting items."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: RunRelativePath
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    pointer: Annotated[str, Field(pattern=r"^/result/clusters/(0|[1-9][0-9]*)$")]
    origins: list[str]
    input: bool


class TextComparison(BaseModel):
    """The page texts one latest `irr.textmatch/1` output of the run compared (sorted)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: RunRelativePath
    pages: list[PageRef]


class ItemPage(BaseModel):
    """The page an evidence item counts: the fetched `.txt` it quotes, or the visible text of
    the fetch item its pointer is inside."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence: Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]
    page: PageRef


class TextlessItem(BaseModel):
    """An evidence item citing a fetch item that lists no visible text, with the page's final URL
    (its requested one when none is known): it counts a page no comparison can hold (M9-07)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence: Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]
    url: str


class TextmatchError(BaseModel):
    """A latest `irr.textmatch/1` output of the run that cannot be read as recorded, and why:
    what it merged is unknown, so `SUPPORTED` waits for a new run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: RunRelativePath
    reason: Annotated[str, Field(min_length=1, max_length=500)]


class TextFacts(BaseModel):
    """Everything the claims-mode verdict reads from the run's text comparisons
    (`board_textmatch.text_facts`, computed by `check`): the clusters to merge for supporting
    items, the narrower ones to merge for contradicting items (`contradicting`: the parts of a
    cluster that remain without the input text and without a listed site's pages, so sharing
    words with the input or with a listed site joins no two denials, 11.5), the pages each
    comparison holds, the page of each item that counts one, the items counting a page without a
    text (`textless`, M9-07), and the comparisons that cannot be read. Empty for a media run and
    for a claims run without comparisons."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    clusters: list[TextCluster] = Field(default_factory=list)
    contradicting: list[TextCluster] = Field(default_factory=list)
    comparisons: list[TextComparison] = Field(default_factory=list)
    item_pages: list[ItemPage] = Field(default_factory=list)
    textless: list[TextlessItem] = Field(default_factory=list)
    errors: list[TextmatchError] = Field(default_factory=list)
