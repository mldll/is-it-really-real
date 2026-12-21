"""Shingles of page text and the near-identical test (task M9-06; EVIDENCE-RULES 11.5).

`textmatch.py` compares texts with these; the claims board uses them again for one rule only:
two pages that each hold the input text are copies of each other for contradicting items only
when their words outside the input still match (`match_outside`, decided by the maintainer on
2026-12-21). A match says two texts share most of their wording, not who copied whom.
"""

import hashlib
from collections.abc import Sequence
from fractions import Fraction

from irr_common.textmatch_model import CONTAINMENT, MIN_WORDS, SHINGLE_WORDS
from irr_common.textnorm import text_words

__all__ = [
    "MIN_SHINGLES",
    "holds",
    "match_outside",
    "near_identical",
    "shingles",
    "text_shingles",
]

# The shingles of a text of MIN_WORDS words: what is left of a text outside the input text must
# have at least this many for it to match anything.
MIN_SHINGLES = MIN_WORDS - SHINGLE_WORDS + 1


def shingles(words: Sequence[str], size: int = SHINGLE_WORDS) -> frozenset[int]:
    """The set of `size` consecutive words of `words` (empty for fewer words), each kept as
    the first 8 bytes of its BLAKE2b digest (deterministic across processes, unlike `hash`), so
    500 long texts fit in memory; two distinct shingles share a key with negligible chance."""
    return frozenset(
        int.from_bytes(
            hashlib.blake2b(
                "\x1f".join(words[i : i + size]).encode("utf-8"), digest_size=8
            ).digest()
        )
        for i in range(len(words) - size + 1)
    )


def text_shingles(text: str) -> frozenset[int]:
    """The shingles of `text`'s words (`textnorm.text_words`), as `textmatch.py` takes them."""
    return shingles(text_words(text))


def near_identical(a: frozenset[int], b: frozenset[int]) -> bool:
    """Whether two shingle sets reach the containment threshold, compared exactly."""
    smaller = min(len(a), len(b))
    return smaller > 0 and Fraction(len(a & b), smaller) >= CONTAINMENT


def match_outside(a: frozenset[int], b: frozenset[int], input_text: frozenset[int]) -> bool:
    """Whether `a` and `b` are near-identical once every shingle of the input text is removed
    from both, each keeping at least `MIN_SHINGLES` (a text of 40 words or more outside the
    input). False means their shared wording is mostly the input's (a quote, a repost), which
    says nothing about who wrote a denial; it does not mean the two pages are unrelated."""
    rest_a, rest_b = a - input_text, b - input_text
    if len(rest_a) < MIN_SHINGLES or len(rest_b) < MIN_SHINGLES:
        return False
    return near_identical(rest_a, rest_b)


def holds(page: frozenset[int], input_text: frozenset[int]) -> bool:
    """Whether `page` holds the input text: at least the near-identical share (0.6) of the
    input's own shingles are in it, whatever the input's length (a post under 40 words too; an
    input under 5 words has no shingles and is held by no page). It says the page carries the
    input's wording, not that it endorses or repeats it as its own."""
    return bool(input_text) and Fraction(len(page & input_text), len(input_text)) >= CONTAINMENT
