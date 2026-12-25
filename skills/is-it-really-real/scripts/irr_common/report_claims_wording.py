"""The wording check of the report on a claims-mode run (task M9-08; ADR-0036): which verdict names
and listed phrases of the agent's words state another verdict, or another status of a claim, than
the board's.

A claim's status has the names of the verdicts, so each name is read by what it is said of
(`claims_wording_violations`). The check lists the forms in which a name is one claim's status and
reads every other as said of the text and of each claim named before it. It is a closed list of
words and forms: a paraphrase passes, and a right sentence in an unusual form may be refused. It
does not judge the text. Beside the capital names, English is read, and a few verbs and
conjunctions of German, French and Polish. Four audits each found new unread shapes, so one found
later is accepted as a limit, unless a draft in the form the hint shows states a wrong status or
verdict (M9-08). Standard library and pydantic only.
"""

import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import NamedTuple

from irr_common.board_rules import ClaimStatus, ClaimsVerdict
from irr_common.report_text import (
    BLOCK_BREAK,
    CLAIMS_VERDICTS,
    EMPHASIS,
    EMPHASIS_UNDERSCORE,
    STAR_ITEM,
    StatedLevels,
    VerdictTerms,
    WordingFinding,
    confidence_violations,
    denied,
    phrase_spans,
    rules_line_violations,
    seen_text,
    stated_rule,
    without_label,
    wording_findings_of,
)
from irr_common.textnorm import normalize_text

__all__ = ["claims_wording_findings", "claims_wording_violations"]

# "Verdict: supported", "the verdict is contradicted" (any case).
_CLAIMS_VERDICT_LABEL = re.compile(
    r"(?i)(?<![a-z0-9])verdict\s*(?:\([^()\n]{0,40}\)\s*)?(?:is\s+|[:=\u2013\u2014-]\s*)?"
    r"(supported|contradicted|unverified)(?![a-z0-9])"
)
# A verdict's name in capitals, anywhere.
_STATUS_WORD = re.compile(r"(?<![A-Za-z0-9_])(?:SUPPORTED|CONTRADICTED|UNVERIFIED)(?![A-Za-z0-9_])")
# In any case, where a status stands alone: at the start of a line or sentence, after a colon, dash
# or bracket, or at the start of a table cell, with nothing said after it ("C1: supported",
# "| Supported |", "Supported. Two papers print it.").
_STATUS_ALONE = re.compile(
    r"(?:^[ >#+\n-]*(?:[0-9]+[.)] +)?|[:|=(\u2013\u2014]\s*| - |[.!?]\s+)"
    r"(?P<word>(?i:supported|contradicted|unverified))(?=\s*(?:$|[.,;|)(\n]))"
)


# Where one line of a draft ends for the reader: a blank line, or a list item, table row or
# heading. A soft line break inside a paragraph does not end it.
# "C1 is SUPPORTED. So is C2.": the second sentence is read with the first.
_SENTENCE_END = re.compile(
    r"[.!?;]\s+(?!(?:and\s+|but\s+)?(?:(?:so|as)\s+(?:is|are|was|were)\b"
    r"|(?:c[1-9][0-9]*|the\s+\w+)\s+(?:(?:is|are)\s+)?(?:too|also|as\s+well|likewise)\s*(?:$|[.,;!)])))",
    re.I,
)

# The forms in which a verdict's name is read as a claim's status (`_tied_before`). Whatever
# has none of them is read as said of the text, and of every claim named before it as well.
_ID = (
    r"(?:(?:the\s+)?(?:claims?|status\s+of(?:\s+claim)?)\s+)?(?<![a-z0-9_])c[1-9][0-9]*(?![a-z0-9_])"
    r"|(?:the\s+(?:\w+\s+)?)?claim\s*\(\s*c[1-9][0-9]*\s*\)"
    r"|claims?\s+(?:no\.\s*)?#?[1-9][0-9]*(?![a-z0-9_])"
)
_KIND = r"(?:\s*\([^()|]*\))?"  # "C1 (number)", checked for another subject apart
_JOIN = (
    # One way only to take each space: a list that ends in nothing must fail at once.
    r"\s*(?:,(?:\s*(?:and|or|und)\b)?|&|\+|/|-|\u2013|\b(?:and|or|und|to|through)\b)\s*"
)
_ID_LIST = rf"(?:\bboth\s+)?(?:{_ID}){_KIND}(?:{_JOIN}(?:{_ID}){_KIND})*"
_FOUND = r"(?:\s+(?:found|rated|judged|deemed|considered|shown)(?:\s+to\s+be|\s+as)?)?"
_ONE_IS = rf"(?:is|was|has\s+been){_FOUND}|remains|stays|ist|est|jest"
_MANY_ARE = rf"(?:are|were|have\s+been){_FOUND}|remain|stay|sind|sont|s\u0105"
_ADVERB = (
    r"(?:also|still|therefore|thus|now|each|both|all|clearly|plainly|simply|indeed|entirely"
    r"|completely|fully|actually|really|definitely|certainly|obviously|well|probably|likely|mostly"
    r"|largely)"
)
_ADVERBS = rf"(?:\s+{_ADVERB})*"
# "is clearly false" is read as "is false".
_PADDED = re.compile(rf"\b(is|are|was|it's|cannot be|has been)\s+(?:{_ADVERB}\s+)+")
_TIED = re.compile(
    rf"(?i)(?P<ids>{_ID_LIST})"
    rf"(?:\s+(?:(?P<one>{_ONE_IS})|(?:{_MANY_ARE})){_ADVERBS}|\s*(?:->|[:=(\u2192\u2013\u2014-]))?\s*$"
)
# "The number (C1) is": the claim in the agent's words, its ID after them.
_TIED_WORDS = re.compile(
    rf"(?i)\(\s*(?P<ids>{_ID})\s*\)(?:\s+(?P<one>{_ONE_IS}){_ADVERBS}|\s*[:=\u2013\u2014-])\s*$"
)
_ANY_ID = re.compile(rf"(?i){_ID}")
_RANGE = re.compile(rf"(?i)({_ID}){_KIND}\s*(?:-|\u2013|\bto\b|\bthrough\b)\s*({_ID})")
_LABEL_CHARS = 200  # a line that names a claim and labels what follows
_MAX_CLAIM = 1000  # a range past it is of claims no board has

# A status in any case that no listed phrase holds: alone after a claim, a table cell of its own, or
# a word that announces the result ("- C1: false", "C1 remains supported", "the rules give true").
_ALONE = re.compile(
    rf"(?:(?:{_ID}){_KIND}\s*(?:[:=-]|(?:{_ONE_IS}|{_MANY_ARE}))?"
    r"|\b(?:overall|result|answer|conclusion|verdict|status|text|post|claims)\s*[:=-]"
    r"|\bthe\s+(?:whole\s+)?(?:text|post)\b"
    r"|\b(?:rules?|board)\s+(?:gives?|says?|finds?)\s*:?|\|)"
    r"\s*\b(?P<word>supported|true|correct|contradicted|false|wrong|incorrect|untrue|unverified)"
    r"(?=\s*(?:$|[.,;|)(!])|\s+of\s+course\b)"
)
# One of the three names with its reason after it ("- C2: supported since two papers print it",
# "Overall: supported by E1"), or before its claims ("Supported: C1, C2").
_REASON = r"(?=\s+(?:by|since|because|as)\b|\s*[:-])"
_ALONE_BY = re.compile(
    rf"(?:(?:{_ID}){_KIND}|\b(?:overall|result|answer|conclusion|verdict|status|text|post|claims))"
    r"\s*[:=-]\s*(?P<word>supported|contradicted|unverified)\b"
)
_ALONE_FIRST = re.compile(
    r"\W*(?P<word>supported|true|correct|contradicted|false|wrong|incorrect|untrue|unverified)"
    rf"(?=\s*(?:claims?\s*)?[:=(|-]+\s*(?:{_ID}))"
)
_ALONE_OPENS = re.compile(rf"\W*(?P<word>supported|contradicted|unverified){_REASON}")
_ALONE_UNDER = re.compile(
    rf"[.!?]\s+\W*(?:status\W+)?(?P<word>supported|contradicted|unverified){_REASON}"
)
_ALONE_LINE = re.compile(
    r"(?:^|[.!?]\s)\W*(?P<word>true|correct|false|wrong|incorrect|untrue)(?=\s*(?:$|[.!]))"
)
_ALONE_NAMES: dict[str, ClaimsVerdict] = {
    **dict.fromkeys(("supported", "true", "correct"), "SUPPORTED"),
    **dict.fromkeys(("contradicted", "false", "wrong", "incorrect", "untrue"), "CONTRADICTED"),
    "unverified": "UNVERIFIED",
}

# The text itself as a subject; after "in", "of", "by", "from" or "on" it is none.
_THE_TEXT = (
    r"(?<!in )(?<!of )(?<!by )(?<!from )(?<!on )(?:"
    r"\b(?:the|this|that|its|whole|entire|overall|full)\s+(?:(?:whole|entire|overall|full)\s+)?"
    r"(?:text|post|article|message|story|thread|tweet|report|piece|verdict|whole|rest|others?|claims)"
    r"|\b(?:everything|all|every|overall|rest|others))\b(?!['\u2019]s)"
)
_TEXT_SUBJECT = re.compile(rf"(?i){_THE_TEXT}")
_ENDS_WITH_TEXT = re.compile(rf"(?i){_THE_TEXT}\s*$")
# What may stand right before the claim IDs, when something does.
_LEAD_END = re.compile(
    r"(?i)(?:(?P<part>[,:(\u2013\u2014-]|\b(?:and|but|or|while|whereas|und|aber))"
    r"|\b(?:that|because|since|although|though|so|only|if|therefore|thus|hence|yet|here|means?|says?|finds?|shows?|ist|sind))\s*$"
)
_ADVERBIAL = re.compile(
    r"(?i)\s*(?:in|at|on|by|for|from|with|after|according|here|thus|so|therefore|however|still|laut)\b"
)
# "both claims are", "they are", "all claims: ": said of the claims, no ID given.
_IS_OR_COLON = rf"(?:\b(?:{_ONE_IS}|{_MANY_ARE}){_ADVERBS}|[:=\u2013\u2014-])\s*$"
_OF_CLAIMS = re.compile(rf"(?i)\bclaims?\b(?P<rest>.*?){_IS_OR_COLON}", re.S)
_OF_ALL = re.compile(
    r"(?i)\b(?:both|all|they|these|those|each|neither|none)"
    r"(?:\s+(?:of\s+(?:them|these|those)|(?:the\s+)?(?:statements?|assertions?|parts|points|sentences)))?"
    rf"\s*{_IS_OR_COLON}"
)
_TEXT_NOUN = re.compile(r"(?i)\b(?:text|post|article|message|story|thread|tweet|verdict)\b")
_IN_THE = re.compile(r"(?i)\b(?:in|of|by|from|on)\s+(?:the|this|that)\s+\w+")
# The text named as the subject right before a name: no claim named earlier is meant.
_TEXT_IS = re.compile(
    r"(?i)(?:(?<!in )(?<!of )(?<!by )(?<!from )(?<!on )"
    r"\b(?:the|this|that|its|whole|entire|overall)\s+(?:(?:whole|entire|overall|full)\s+)?"
    r"(?:text|post|article|message|story|thread|tweet|whole)"
    r"(?:\s+as\s+a\s+whole|\s+itself|\s+overall)?"
    rf"(?:\s+(?:{_ONE_IS}){_ADVERBS}|\s*[:=\u2013\u2014-])?"
    r"|^\W*(?:overall|in\s+sum|in\s+short|the\s+text)(?:\s+(?:verdict|result))?\s*[:,=\u2013\u2014-]?)\s*$"
)
# The rules or the result as the subject: of the text, or of a claim the same sentence names.
_RULES_GIVE = re.compile(
    r"(?i)\b(?:rules|board|result|outcome|verdict)"
    rf"(?:\s+(?:gives?|says?|finds?|{_ONE_IS}){_ADVERBS}|\s*[:=\u2013\u2014-])?\s*$"
)
_FOR_IDS = re.compile(rf"(?i)\bfor\s+({_ID_LIST})")
_ONLY_STATUS = re.compile(rf"(?i)\W*(?:(?:the\s+)?status\b)?\s*(?:{_ONE_IS}|[:=\u2013\u2014-])?\s*")
# "Result: ", "Verdict: " as a label below a claim's heading or list item.
_RESULT_LABEL = re.compile(
    r"(?i)\W*(?:the\s+)?(?:result|verdict|outcome|rating)\s*[:=\u2013\u2014-]\s*"
)
_CELL_ENDS_WITH_ID = re.compile(rf"(?i)(?P<words>[^()]*\w)\s*\(\s*{_ID_LIST}\s*\)\s*")
_ROW_CLAIM = re.compile(
    rf"(?i)\s*(?P<ids>{_ID_LIST})\s*(?:$|[:.,\u2013\u2014-](?P<rest>.*)$)", re.S
)
_ALSO_TEXT = re.compile(
    rf"(?i)\b(?:so|as)\s+(?:is|are|was|were)\s+(?:also\s+)?{_THE_TEXT}"
    rf"|\b(?:and|like|plus|with|as\s+well\s+as)\s+{_THE_TEXT}\s*(?:,?\s*(?:too|also|likewise|as\s+well))?"
    r"\s*(?:$|[.,;)!])"
    rf"|{_THE_TEXT}\s+(?:is|are|was|were)\s+(?:too|also|likewise|as\s+well)\s*(?:$|[.,;)!])"
)
_ALSO_IDS = re.compile(
    rf"(?i)\b(?:so|as)\s+(?:is|are|was|were)\s+(?:also\s+)?({_ID_LIST})"
    rf"|({_ID_LIST})\s*,?\s+(?:(?:is|are)\s+)?(?:too|also|likewise|as\s+well)\s*(?=$|[.,;)!])"
)
_UNDECIDED = re.compile(
    rf"(?i){_ID_LIST}\s+(?:is|are|remains?)\s+(?:not\s+(?:yet\s+)?(?:decided|checked)|undecided|open)\b"
)

# "not SUPPORTED", "cannot be SUPPORTED": what stands before a name that is denied.
_DENIED = re.compile(
    r"(?i)(?:\b(?:not|never|cannot|no\s+longer|neither|nor|hardly)|n['\u2019]t)\s+"
    r"(?:(?:yet|been|be|fully)\s+)*$"
)
_DENIED_WORDS: tuple[tuple[ClaimsVerdict, str], ...] = (
    ("SUPPORTED", "supported"),
    ("CONTRADICTED", "contradicted"),
)


class _Mention(NamedTuple):
    """A verdict's name or listed phrase in one block of a draft."""

    name: ClaimsVerdict
    start: int
    end: int


class _Reading(NamedTuple):
    """What one mention is said of: `ids` are claims, `text` the text, `every` all the claims."""

    ids: frozenset[str]
    text: bool
    every: bool = False


def _claim_ids(words: str) -> frozenset[str]:
    """The claim IDs named in `words`, those inside a range (`C1-C3`) included."""

    def number(named: str) -> int:
        return int(re.sub(r"[^0-9]", "", named))

    found = {number(m.group(0)) for m in _ANY_ID.finditer(words)}
    for match in _RANGE.finditer(words):
        first, last = number(match.group(1)), number(match.group(2))
        found.update(range(first, min(last, _MAX_CLAIM) + 1))
    return frozenset(f"C{n}" for n in found)


def _tied_before(before: str, *, first: bool) -> re.Match[str] | None:
    """The claim IDs a name right after `before` is the status of, or None: `C1 is NAME`, `C1
    (number): NAME`, `C1 and C2 are NAME`, `C1-C3: NAME`. `before` starts at the sentence, or
    after the mention before it (`first` False). What stands before the IDs may not be another
    subject of the same verb (`the text and C1 are`)."""
    words = _TIED_WORDS.search(before)
    if words is not None and re.search(r"\w\s*$", before[: words.start()]):
        return None if _ENDS_WITH_TEXT.search(before[: words.start()]) else words
    match = next(_tied_matches(before), None)
    if match is None or any(_TEXT_SUBJECT.search(p) for p in re.findall(r"\(.*?\)", match[0])):
        return None
    lead = before[: match.start("ids")]
    if not re.search(r"\w", lead):
        return match
    ends = _LEAD_END.search(lead)
    if ends is None:
        return None
    core = lead[: ends.start()]
    if match.group("one") and len(_claim_ids(match.group("ids"))) == 1:
        return None if _ENDS_WITH_TEXT.search(core) else match
    if _TEXT_SUBJECT.search(core):
        return None
    joined = ends.group("part") is not None and ends.group("part") != ":"
    return match if not joined or not first or _ADVERBIAL.match(core) else None


def _tied_matches(before: str) -> Iterator[re.Match[str]]:
    """The longest list of claim IDs that ends `before`, if one does."""
    for found in _ANY_ID.finditer(before):
        start = found.start()
        both = re.search(r"(?i)\bboth\s+$", before[:start])
        match = _TIED.match(before, both.start() if both else start)
        if match is not None:
            yield match


def _row_claims(cell: str) -> bool:
    """Whether a table cell gives the claims its row is about: their IDs, alone, with the claim's
    words after them (`C1: 1,200 evacuated`), or in brackets after the words (`The number (C1)`)."""
    match = _ROW_CLAIM.match(cell)
    if match is not None:
        return _TEXT_SUBJECT.search(match.group("rest") or "") is None
    words = _CELL_ENDS_WITH_ID.fullmatch(cell)
    return words is not None and _ENDS_WITH_TEXT.search(words.group("words")) is None


def _opens_with_status(before: str, cells: Sequence[str]) -> bool:
    """Whether nothing but a label of the status stands before a name in its sentence."""
    label = _ONLY_STATUS.fullmatch(before) or _RESULT_LABEL.fullmatch(before)
    return not cells and label is not None


def _verb(said: str) -> str:
    """The verb a phrase starts with ("is supported"), or nothing."""
    match = re.match(rf"(?i)(?:{_ONE_IS}|{_MANY_ARE})\b", said)
    return "" if match is None else match.group(0)


def _read(
    block: str, at: int, mentions: Sequence[_Mention], under: frozenset[str] = frozenset()
) -> _Reading:
    """What the mention `at` of one block is said of. In a table row that gives its claims in a
    cell before (`_row_claims`), a name that opens its cell is their status; else a cell is read
    as a sentence. A form not known as a claim's is said of the text, and, unless the text is
    named right before it, also of each claim named earlier in the block, or in the heading, label
    or list item the block stands `under`: neither reading may be wrong."""
    here = mentions[at]
    said = block[here.start : here.end]
    cells: list[str] = []
    row: frozenset[str] = frozenset()
    low, high = 0, len(block)
    if block.lstrip().startswith("|"):
        low = block.rfind("|", 0, here.start) + 1
        end_of_cell = block.find("|", here.end)
        high = high if end_of_cell == -1 else end_of_cell
        cells = [c for c in block[:low].split("|") if c.strip()]
        opens = _ONLY_STATUS.fullmatch(block[low : here.start])
        if opens and not cells:  # "| SUPPORTED | C1, C3 |"
            row = _claim_ids(block[high:])
        elif opens and not any(_TEXT_SUBJECT.search(c) for c in cells if not _row_claims(c)):
            row = next((_claim_ids(c) for c in cells if _row_claims(c)), row)
    start = low
    for end in _SENTENCE_END.finditer(block, low, high):
        if end.end() <= here.start:
            low = end.end()
        elif end.start() >= here.end:
            high = end.start()
            break
    earlier = [m.end for m in mentions if m.end <= here.start]
    since = max(earlier, default=start)  # what an earlier status covers is not read again
    first = since <= low
    before = block[max(since, low) : here.start]
    later = [m for m in mentions if here.end <= m.start < high]
    after = block[here.end : high]
    if later:
        # What the next name is the status of is not said of this one.
        after = block[here.end : later[0].start]
        following = _tied_before(after + _verb(block[later[0].start : later[0].end]), first=False)
        if following is not None:
            after = after[: following.start("ids")]
        elif not _TEXT_IS.search(after):  # the next name is read with the claims before it
            after = " ".join(
                m[0] for m in (*_ALSO_IDS.finditer(after), *_ALSO_TEXT.finditer(after))
            )
    of_text = _TEXT_SUBJECT.search(said) or re.search(r"(?i)\bclaims?\b", said)
    subject = before + _verb(said)
    tied = None if of_text else _tied_before(subject, first=first)
    label = _ROW_CLAIM.match(block[start:low]) if since <= start and not cells else None
    ids: frozenset[str] = frozenset()
    if tied is not None:
        ids = _claim_ids(tied.group("ids"))
    elif row:
        ids = row
    elif first and _opens_with_status(before, cells) and (label or under):
        ids = _claim_ids(block[start:low]) or under  # "C1 (number). SUPPORTED by two papers"
    elif not re.search(r"\w", before) and re.match(
        rf"(?i)\s*(?:claims?\s*)?[:(]\s*(?:{_ID})", after
    ):
        ids = _claim_ids(after)  # "SUPPORTED: C1, C3"
    if ids:
        also_text = _ALSO_TEXT.search(after) is not None
        return _Reading(ids | _claim_ids(_UNDECIDED.sub("", after)), also_text)
    also = _claim_ids(" ".join(m[0] for p in (_ALSO_IDS, _FOR_IDS) for m in p.finditer(after)))
    if _TEXT_IS.search(subject):
        return _Reading(also, True)
    if _RULES_GIVE.search(subject):
        return _Reading(also | _claim_ids(before), True)
    of_claims = _OF_CLAIMS.search(subject)
    every = (
        (of_claims is not None and not _TEXT_NOUN.search(_IN_THE.sub("", of_claims.group("rest"))))
        or _OF_ALL.search(subject) is not None
        or any(re.search(r"(?i)\bclaims\b|\b(?:both|all)\b", c) for c in cells[:1])
        or re.search(r"(?i)\bclaims?\b", said) is not None
    )
    named = _claim_ids(block[0 if cells else since : here.start])
    return _Reading(also | (named or under), True, every)


_OVERALL = re.compile(r"(?i)\b(?:overall|verdict|text|whole|conclusion|summary)\b")


def _headed_blocks(text: str) -> Iterator[tuple[str, frozenset[str]]]:
    """Each block of a draft with the claims it stands under: those of the nearest heading above
    it that names any (a lower heading keeps those of the higher one), of a line of its own that
    starts with a claim's ID, or of the list item it is nested in."""
    headings: list[tuple[int, frozenset[str]]] = []
    item: tuple[int, frozenset[str]] = (0, frozenset())
    for block in BLOCK_BREAK.split(text):
        line = block.lstrip(" >\n")
        if not line:
            continue
        indent = len(block.lstrip(">\n")) - len(line)
        level = len(line) - len(line.lstrip("#"))
        labelled = _ROW_CLAIM.match(line) and len(line) <= _LABEL_CHARS
        if level or (labelled and not _SENTENCE_END.search(line) and not _names_status(line)):
            level = level or 7  # a label is below every heading
            headings = [h for h in headings if h[0] < level]
            if _claim_ids(line) or _OVERALL.search(line):
                headings.append((level, _claim_ids(line)))
            item = (0, frozenset())
            yield block, frozenset()
            continue
        nested = item[1] if indent > item[0] else frozenset()
        yield block, nested or (headings[-1][1] if headings else frozenset())
        if not nested:
            item = (
                indent,
                _claim_ids(line) if re.match(r"[-+]|[0-9]+[.)] ", line) else frozenset(),
            )


def _names_status(line: str) -> bool:
    return (
        re.search(r"(?i)\b(?:supported|contradicted|unverified|true|false|wrong)\b", line)
        is not None
    )


def claims_wording_violations(
    text: str,
    verdict: ClaimsVerdict,
    statuses: Mapping[str, ClaimStatus],
    terms: VerdictTerms,
    *,
    also: ClaimsVerdict | None = None,
    label: str | None = None,
    stated: StatedLevels | None = None,
) -> list[str]:
    """The words of `text` that name another claims-mode verdict or claim status than the board's
    (M9-08), on the text as a reader sees it, as `wording_violations` reads it. The verdicts are
    also the claims' statuses here, so a name or phrase is read by what it is said of (`_read`):

    - said of claims in one of a few plain forms (`C1 is SUPPORTED`, `C1 (number) and C2 are
      false`, the claim's table row, `SUPPORTED: C1`), it must be the status of each, and of
      every claim named after it in the sentence (`and so is C2`);
    - otherwise (`Given C1, the text is SUPPORTED`), and always after the word "verdict", it must
      be the verdict; said of the claims without an ID (`both claims are`, `they are`), also the
      status of every claim; and with a claim named before it in any other form (`C1, the number,
      is`), also that claim's status, unless the text is named right before it. Read is the
      paragraph or table row since the last status named, else the heading, label or list item
      the block stands under.

    The names are matched as whole tokens in capitals; in any case, `true` and `false` included,
    where a status stands alone (`_STATUS_ALONE`, `_ALONE`); the phrases of
    `data/report-verdict-terms.json` (`claims_verdicts`) on normalised text. Stated costs: refused
    too are a negation of another verdict, a claim's status without its ID ("one claim is
    CONTRADICTED"), one with words between that differs from the verdict ("C1, the number, is
    SUPPORTED"), another claim's ID after it ("C1 is SUPPORTED, but not C2"), the verdict after a
    claim of another status when the text is not named, and somebody's judgement told in the
    agent's words ("the fact-check says the claim is false"). In a strict run a denial of the
    board's own verdict or status ("C1 is not SUPPORTED") is refused as well. In an open run
    `also` is the second allowed verdict (the rules' beside the agent's nearest), `label` the
    agent's new label, a status said of a claim is not checked, and the rules may be given no
    verdict but their own (`rules_line_violations`). With `stated`, a confidence other than the
    recorded one is refused in both (`confidence_violations`). "true of" is no status, except in
    "true of course" (`_TRUE_OF`, M10-05). A media-mode verdict name is
    not checked: the text may name the result of the picture's own run (ADR-0036 section 1).

    Sorted and unique; empty when the text passes. A pass says the words match the verdict, not
    that the text is right."""
    allowed = frozenset({verdict} if also is None else {verdict, also})
    check_statuses = also is None and label is None

    def passes(block: str, at: int, mentions: Sequence[_Mention], under: frozenset[str]) -> bool:
        name = mentions[at].name
        reading = _read(block, at, mentions, under)
        if reading.text and name not in allowed:
            return False
        said_of = statuses if reading.every else reading.ids
        return not check_statuses or all(statuses.get(claim) == name for claim in said_of)

    def shown(words: str) -> str:
        seen = STAR_ITEM.sub(r"\1-", seen_text(words))
        return EMPHASIS_UNDERSCORE.sub("", unicodedata.normalize("NFKC", EMPHASIS.sub("", seen)))

    whole, names = shown(text), shown(without_label(text, label))
    found: set[str] = set()
    if stated is not None:
        found.update(confidence_violations(whole, stated, label))
    if also is not None:
        found.update(rules_line_violations(whole, also, label, CLAIMS_VERDICTS))
    for match in _CLAIMS_VERDICT_LABEL.finditer(names):
        named = match.group(1).upper()
        if named not in allowed:
            found.add(f'"{match.group(0).strip()}" ({named})')
    for block, under in _headed_blocks(names):
        # Character by character, so that every place stays the block's (`İ` lowers to two).
        lowered = "".join(low if len(low := ch.lower()) == 1 else ch for ch in block)
        spans = {m.span() for m in _STATUS_WORD.finditer(block)}
        spans |= {m.span("word") for m in _STATUS_ALONE.finditer(block)}
        spelled = [_Mention(_verdict(block[a:b]), a, b) for a, b in sorted(spans)]
        mentions = sorted(
            {*spelled, *(m for _, m in _claims_phrases(lowered, terms))}, key=lambda m: m[1:]
        )
        for mention in spelled:
            if not passes(block, mentions.index(mention), mentions, under):
                found.add(mention.name)
            elif check_statuses and denied(block[: mention.start]):
                found.add(f'"not {mention.name}" ({mention.name})')
        normalised = _PADDED.sub(r"\1 ", normalize_text(block.replace("_", "")))
        phrases = _claims_phrases(normalised, terms)
        phrases += _alone(normalised, phrases, under)
        words = [
            _Mention(name, *m.span())
            for name, word in _DENIED_WORDS
            for m in re.finditer(rf"\b{word}\b", normalised)
        ]
        mentions = sorted({*words, *(m for _, m in phrases)}, key=lambda m: m[1:])
        for phrase, mention in phrases:
            if not passes(normalised, mentions.index(mention), mentions, under):
                found.add(f'"{phrase}" ({mention.name})')
        for mention in words if check_statuses else ():
            if _DENIED.search(normalised[: mention.start]) and passes(
                normalised, mentions.index(mention), mentions, under
            ):
                found.add(f'"not {mention.name.lower()}" ({mention.name})')
    return sorted(found)


def _alone(
    normalised: str, phrases: Sequence[tuple[str, _Mention]], under: frozenset[str]
) -> list[tuple[str, _Mention]]:
    """The statuses in any case that stand alone (`_ALONE`) and are in no listed phrase. A cell of
    a table counts only in a row about claims: elsewhere it may be a fact-check's rating."""
    row = normalised.startswith("|")
    claims = row and any(
        _row_claims(c) or re.search(r"\b(?:claims?|text|post|overall)\b", c)
        for c in normalised.split("|")[1:]
    )
    found = []
    patterns = [_ALONE, _ALONE_BY, _ALONE_LINE]
    if under or _ROW_CLAIM.match(normalised.lstrip(" >-+")):  # after the label of a claim
        patterns.append(_ALONE_UNDER)
    alone = [m for pattern in patterns for m in pattern.finditer(normalised)]
    first = (_ALONE_FIRST.match(normalised), _ALONE_OPENS.match(normalised))
    for match in (*alone, *(m for m in first if m is not None)):
        start, end = match.span("word")
        if match[0].startswith("|") and not claims:
            continue
        if not any(m.start <= start and end <= m.end for _, m in phrases):
            found.append((match["word"], _Mention(_ALONE_NAMES[match["word"]], start, end)))
    return found


# "This is true of all registered voters" says whom a statement covers, not that a claim holds.
_TRUE_OF = re.compile(r"\s+of\b(?!\s+course\b)")


def _verdict(name: str) -> ClaimsVerdict:
    return next(v for v in CLAIMS_VERDICTS if v == name.upper())


def _claims_phrases(normalised: str, terms: VerdictTerms) -> list[tuple[str, _Mention]]:
    """Each listed phrase in `normalised` with the verdict it states and its place, less those
    that are part of another verdict's longer phrase, which is read itself, and those whose "true"
    is followed by "of" (`_TRUE_OF`)."""
    spans = [
        (name, phrase, start, end)
        for name in CLAIMS_VERDICTS
        for phrase in terms.claims[name]
        for start, end in phrase_spans(normalised, phrase)
    ]
    return [
        (phrase, _Mention(name, start, end))
        for name, phrase, start, end in spans
        if not any(n != name and s <= start and end <= e for n, _, s, e in spans)
        and not (phrase.endswith("true") and _TRUE_OF.match(normalised, end))
    ]


def _claims_rule_of(violation: str) -> str:
    """The rule a `claims_wording_violations` entry breaks, in words."""
    stated = stated_rule(violation)
    if stated is not None:
        return stated
    if violation in CLAIMS_VERDICTS:
        return (
            f"{violation} is not the status of every claim it is said of (C<n> is {violation}), "
            "or, in any other form, not the verdict"
        )
    quoted, _, named = violation.rpartition(" (")
    named = named.rstrip(")")
    if quoted.startswith('"not '):
        return f"a denial of the board's own {named}"
    if quoted.strip('"').casefold().startswith("verdict"):
        return f"the word verdict followed by another verdict ({named})"
    if quoted.strip('"') in _ALONE_NAMES:
        return (
            f"a status that stands alone, read as {named}, that is not the claim's or the verdict"
        )
    return (
        f"a phrase listed for {named} in data/report-verdict-terms.json (a negation of it is "
        "refused too); write C<n> right before it when it is that claim's status"
    )


def claims_wording_findings(
    raw: str,
    prepare: Callable[[str], str],
    verdict: ClaimsVerdict,
    statuses: Mapping[str, ClaimStatus],
    terms: VerdictTerms,
    *,
    also: ClaimsVerdict | None = None,
    label: str | None = None,
    stated: StatedLevels | None = None,
) -> list[WordingFinding]:
    """The `claims_wording_violations` of `prepare(raw)`, each with its line and rule, as
    `wording_findings` gives them for a media run."""

    def check(text: str) -> list[str]:
        return claims_wording_violations(
            text, verdict, statuses, terms, also=also, label=label, stated=stated
        )

    return wording_findings_of(raw, prepare, check, _claims_rule_of)
