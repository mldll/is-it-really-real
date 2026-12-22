"""Every fixed sentence of the report (task M6-02; ADR-0027 section 3), in one place.

`report.py` writes no sentence of its own beyond these templates, the board's and the verdict's
words and the cited files' fields; the agent's text (mode `agent`) and note (mode `noted`) are
marked as the agent's. Here: the verdict sentence per verdict and confidence and what each
verdict does not mean, the hint for each form of `missing:` note the board writes, the search
notices of ADR-0019 section 9 and B-148, the match-row sentences of B-180, the credits, the
limits paragraph, and the wording check of the agent's words against the verdict terms of
`data/report-verdict-terms.json`, and the open run's header lines and its wording check against
the agent's verdict and the rules' (ADR-0035 sections 2 and 5, M8-03). The last part holds the
same for the report on a claims-mode run (ADR-0036, M9-08).

A sentence here says what the rules found from the cited evidence, never that the media or its
context is genuine or false. The wording check compares words with the verdict; it does not
judge the text. Standard library and pydantic only.
"""

import json
import math
import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, NamedTuple, get_args

from irr_common.board_model import Direction, NotCheckedReason
from irr_common.board_rules import (
    ClaimStatus,
    ClaimsVerdict,
    Confidence,
    IntegrityStatus,
    Verdict,
)
from irr_common.cli import BadInputError
from irr_common.gates.fetch import FALSE_CLASSES, TRUE_CLASS
from irr_common.hashing import sha256_bytes
from irr_common.networks_model import NetworkSource
from irr_common.textnorm import normalize_text
from irr_common.untrusted import strip_invisible

__all__ = [
    "AGENT_LINE",
    "APPENDIX_HEADING",
    "BROWSER_ONLY",
    "C2PA_CREDIT",
    "CAPTURE_TOO",
    "CLAIMS_LIMITS",
    "CLAIMS_MISSING_HINTS",
    "CLAIMS_NEW_LABEL_LINE",
    "CLAIMS_NOT_MEANING",
    "CLAIMS_REFUSED_LABELS",
    "CLAIMS_VERDICTS",
    "CLAIMS_WITHDRAWN_SENTENCE",
    "CLAIMS_WITHDRAWN_TAG",
    "CLAIM_OPEN_HINT",
    "CLAIM_OPEN_NOTE",
    "CLAIM_STATUSES",
    "DIFFERS",
    "EARLIEST_NONE",
    "EVIDENCE_IMAGE_NOT_MADE",
    "IPTC_CREDIT",
    "LIMITS",
    "MISSING_HINTS",
    "MODES",
    "NEAR_LIMIT",
    "NEAR_LIMIT_HOLD_LOOKUP",
    "NEW_LABEL_LINE",
    "NOTE_HEADING",
    "NOTE_LABEL",
    "NOT_CHECKED_REASONS",
    "NOT_MEANING",
    "NO_NOTE",
    "OPEN_AGENT_LINE",
    "OPEN_HINTS",
    "OPEN_METEO_CREDIT",
    "OPEN_METEO_URL",
    "REFUSED_LABELS",
    "SHARED_SHORT",
    "SKIP_LINE",
    "SKIP_REASONS",
    "SKIP_WHY_LINE",
    "TAG_NEVER_A_GATE",
    "TAG_SENTENCES",
    "TERMS_PATH",
    "UNCOUNTED_SHORT",
    "UNLISTED_SHORT",
    "UNMATCHED",
    "UNVERIFIED_SENTENCE",
    "VERDICTS",
    "VERDICT_SENTENCES",
    "WITHDRAWN_HEADING",
    "WITHDRAWN_SENTENCE",
    "WITHDRAWN_TAG",
    "ReportMode",
    "SkipReason",
    "VerdictTerms",
    "WordingFinding",
    "claims_hint",
    "claims_verdict_sentence",
    "claims_wording_findings",
    "claims_wording_violations",
    "contains_phrase",
    "load_verdict_terms",
    "missing_hint",
    "mode_line",
    "network_lines",
    "open_hint",
    "phrase_spans",
    "seen_text",
    "skip_notice",
    "uncounted_origin_line",
    "uncounted_tag_line",
    "unverified_sentence",
    "verdict_details",
    "verdict_sentence",
    "wording_findings",
    "wording_violations",
]

ReportMode = Literal["agent", "noted", "strict"]
MODES: tuple[ReportMode, ...] = ("agent", "noted", "strict")
VERDICTS: tuple[Verdict, ...] = (
    "AI_GENERATED",
    "MANIPULATED",
    "OUT_OF_CONTEXT",
    "AUTHENTIC",
    "UNVERIFIED",
)
CLAIM_STATUSES: tuple[ClaimStatus, ...] = ("SUPPORTED", "CONTRADICTED", "UNVERIFIED")
# Names an agent's new label may not take (M8-03): the integrity and claim-status names that are
# not verdicts, so a label never reads as one of the board's own words.
REFUSED_LABELS: tuple[str, ...] = tuple(
    sorted({*get_args(IntegrityStatus), *get_args(ClaimStatus)} - set(get_args(Verdict)))
)
# The verdicts of claims mode (ADR-0036 section 3), and the names an agent's new label may not
# take there: those of media mode and its integrity statuses.
CLAIMS_VERDICTS: tuple[ClaimsVerdict, ...] = ("SUPPORTED", "CONTRADICTED", "UNVERIFIED")
CLAIMS_REFUSED_LABELS: tuple[str, ...] = tuple(
    sorted({*get_args(IntegrityStatus), *get_args(Verdict)} - set(CLAIMS_VERDICTS))
)
TERMS_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "report-verdict-terms.json"
TERMS_SCHEMA = "irr.report-verdict-terms/1"

_MODE_LINES: dict[ReportMode, str] = {
    "agent": (
        "Report mode: agent (the board's header and appendix, with the agent's own text between "
        "them)."
    ),
    "noted": (
        "Report mode: noted (every sentence from the board, the verdict, a cited file or a fixed "
        "template, with the agent's note marked as such)."
    ),
    "strict": (
        "Report mode: strict (every sentence from the board, the verdict, a cited file or a "
        "fixed template)."
    ),
}


OPEN_MODE_LINE = (
    "Report mode: agent, judgement open (the agent's verdict beside the rules', the agent's own "
    "text, then the board's appendix)."
)


def mode_line(mode: ReportMode, judgement: Literal["strict", "open"] = "strict") -> str:
    """The report's first line: which mode wrote it (an open run's own line, M8-03)."""
    return OPEN_MODE_LINE if judgement == "open" else _MODE_LINES[mode]


AGENT_LINE = "The text below was written by the agent; the verdict above is the board's."
# The open run (ADR-0035 section 5, M8-03): the agent's verdict above, the rules' beside it.
OPEN_AGENT_LINE = (
    "The text below was written by the agent; the verdict above is the agent's, the rules' "
    "verdict is shown beside it."
)
DIFFERS = "The agent's verdict differs from the rules'."
NEW_LABEL_LINE = "New label; nearest verdict: {nearest}. Why none of the five fits: {why}"
APPENDIX_HEADING = "From the board and the cited files"
NOTE_HEADING = "Agent's note"
NOTE_LABEL = "The agent's reading; not part of the verdict"
NO_NOTE = "no agent's note was given"

# --- 1. The verdict ---------------------------------------------------------------------------

_HIGH = "from at least two independent origins (or a C2PA signature) with a likelihood ratio of "
_HIGH += "at least 100 (high confidence)"
_MEDIUM = "with a likelihood ratio of at least 10, from one origin or below the ratio of 100 that "
_MEDIUM += "high confidence needs (medium confidence)"

VERDICT_SENTENCES: dict[tuple[Verdict, Confidence], str] = {
    ("AI_GENERATED", "high"): (
        f"The media is AI-generated by the rules: the cited evidence meets the AI_GENERATED gate "
        f"{_HIGH}."
    ),
    ("AI_GENERATED", "medium"): (
        f"The media is AI-generated by the rules: the cited evidence meets the AI_GENERATED gate "
        f"{_MEDIUM}."
    ),
    ("MANIPULATED", "high"): (
        f"The media was edited by the rules: the cited evidence meets the MANIPULATED gate {_HIGH}."
    ),
    ("MANIPULATED", "medium"): (
        f"The media was edited by the rules: the cited evidence meets the MANIPULATED gate "
        f"{_MEDIUM}."
    ),
    ("OUT_OF_CONTEXT", "high"): (
        "The media is shown out of context by the rules: the cited evidence meets the rules for "
        f"a contradicted claim of its context {_HIGH}."
    ),
    ("OUT_OF_CONTEXT", "medium"): (
        "The media is shown out of context by the rules: the cited evidence meets the rules for "
        f"a contradicted claim of its context {_MEDIUM}."
    ),
    ("AUTHENTIC", "high"): (
        "The media is an authentic capture in its claimed context by the rules: the cited "
        "evidence meets the AUTHENTIC gate and supports every time, place and event claim "
        f"{_HIGH}."
    ),
    ("AUTHENTIC", "medium"): (
        "The media is an authentic capture in its claimed context by the rules: the cited "
        "evidence meets the AUTHENTIC gate and supports every time, place and event claim "
        f"{_MEDIUM}."
    ),
    ("UNVERIFIED", "none"): (
        "Not decided: the evidence found does not meet the rules for any verdict yet "
        "(UNVERIFIED). This is no finding that the media is real or fake."
    ),
}
UNVERIFIED_SENTENCE = VERDICT_SENTENCES[("UNVERIFIED", "none")]

# The `VerdictReport` docstring's wording (board_rules): what a verdict does not mean.
NOT_MEANING: dict[Verdict, str] = {
    "UNVERIFIED": (
        "UNVERIFIED does not mean that nothing was found: the evidence the run found and what "
        "it lacks are listed below."
    ),
    **dict.fromkeys(
        ("AI_GENERATED", "MANIPULATED", "OUT_OF_CONTEXT", "AUTHENTIC"),
        "This does not mean that the evidence proves the media or its context genuine or "
        "false: the verdict says the cited evidence meets the rules.",
    ),
}


# What each deciding gate tag rests on, one fixed sentence per tag (M6-02 review, decided by the
# maintainer): the verdict sentence says which rule held, these say on what. Never "real":
# only `CAPTURE_TOO` says the picture itself met the capture rules.
TAG_SENTENCES: dict[str, str] = {
    "C2PA_AI": "A signed C2PA manifest of the file declares AI generation (C2PA_AI).",
    "META_AI": (
        "The file's own metadata declares AI generation, and another outside source supports "
        "it (META_AI)."
    ),
    "ORIGIN_AI": (
        "The page of the earliest archived copy states AI generation, and another outside "
        "source supports it (ORIGIN_AI)."
    ),
    "WATERMARK_AI": (
        "The picture carries an open AI generator's watermark, and another outside source "
        "supports it (WATERMARK_AI)."
    ),
    "LOCAL_EDIT": (
        "An archived copy matches the subject except in one region, so one of them was edited "
        "there (LOCAL_EDIT)."
    ),
    "C2PA_AI_EDIT": "A signed C2PA manifest of the file declares an AI edit (C2PA_AI_EDIT).",
    "EARLIER_COPY": (
        "A copy of the picture was archived more than 24 hours before the claimed time "
        "(EARLIER_COPY)."
    ),
    "CONTEXT_CONTRA": (
        "The sun's position computed for the claimed time and place contradicts the light the "
        "picture shows (CONTEXT_CONTRA)."
    ),
    "FACTCHECK_MATCH": (
        "A listed fact-checker rated this context of the picture false (FACTCHECK_MATCH)."
    ),
    "FACTCHECK_AI": (
        "A listed fact-checker's review shows this picture and rates it AI-generated "
        "(FACTCHECK_AI)."
    ),
    "FACTCHECK_EDIT": (
        "A listed fact-checker's review shows this picture and rates it altered (FACTCHECK_EDIT)."
    ),
    "C2PA_CAPTURE": (
        "A signed C2PA manifest from a trusted signer declares a camera capture (C2PA_CAPTURE)."
    ),
    "ORIGIN_TRACED": "The earliest archived copy carries a credit (ORIGIN_TRACED).",
}
CAPTURE_TOO = (
    "The picture itself meets the rules for an authentic capture; its claimed context does not."
)


def verdict_details(verdict: Verdict, integrity: str, deciding_tags: list[str]) -> list[str]:
    """The fixed sentences of the deciding tags, in the verdict's order without repeats, and
    `CAPTURE_TOO` for an `OUT_OF_CONTEXT` verdict whose integrity status is
    `AUTHENTIC_CAPTURE`. Empty for `UNVERIFIED`."""
    shown = [TAG_SENTENCES[t] for t in dict.fromkeys(deciding_tags) if t in TAG_SENTENCES]
    if verdict == "OUT_OF_CONTEXT" and integrity == "AUTHENTIC_CAPTURE":
        shown.append(CAPTURE_TOO)
    return shown


def verdict_sentence(verdict: Verdict, confidence: Confidence) -> str:
    """The template sentence of a verdict and confidence; KeyError for a pair the rules never
    give (UNVERIFIED is always `none`, every other verdict `high` or `medium`). For an
    `UNVERIFIED` verdict the report uses `unverified_sentence`, which may state a direction."""
    return VERDICT_SENTENCES[(verdict, confidence)]


# G12 (M6-15, decided by the maintainer): an UNVERIFIED verdict whose `open:` note shows a claim
# or hypothesis at the threshold without its gate states the direction of that note.
_OPEN_CLAIM_NOTE = re.compile(r"^open: (C[1-9][0-9]*) \((time|place|event)\) is UNVERIFIED: ")
_OPEN_HYPOTHESIS_NOTE = re.compile(
    r"^open: (H:[a-z_]+) reaches the threshold \(.*?\)\) but [A-Z_]+ needs (.+)$"
)
_POINTS_TO: dict[str, str] = {
    "H:ai_generated": "points to AI generation",
    "H:manipulated": "points to an edit",
    "H:authentic": "points to an unedited capture",
}
_CITED_TAIL = re.compile(r"; (?:cited by .*|no evidence cites it)$")
MISSING_LINE_CHARS = 300


def _ratio_words(score: float, against: bool) -> str:
    """The likelihood ratio of a score as the sentence shows it: `300`, `1/1280`."""
    size = -score if against else score
    if size > 690:  # beyond what exp() gives as a float
        value = "more than 1e300"
    else:
        ratio = math.exp(size)
        value = str(round(ratio)) if ratio >= 100 else f"{ratio:.3g}"
    return f"1/{value}" if against else value


def _one_line(text: str) -> str:
    flat = " ".join(text.split())
    if len(flat) > MISSING_LINE_CHARS:
        flat = flat[: MISSING_LINE_CHARS - 1].rstrip() + "…"
    return flat if flat.endswith((".", "…")) else flat + "."


def _direction(note: str) -> tuple[str, str, str] | None:
    """(target, direction words, missing conditions) of an `open:` note whose claim or
    hypothesis is at the threshold without its gate, else None. Read mechanically from the
    note: a claim note whose `SUPPORTED needs` (or `CONTRADICTED needs`) names no score
    condition has the score; a hypothesis note always does."""
    found = _OPEN_HYPOTHESIS_NOTE.match(note)
    if found is not None:
        target = found.group(1)
        words = _POINTS_TO.get(target)
        return (target, words, found.group(2)) if words else None
    found = _OPEN_CLAIM_NOTE.match(note)
    if found is None:
        return None
    claim, kind = found.group(1), found.group(2)
    rest = note[found.end() :]
    for_it, sep, against = rest.partition("; CONTRADICTED needs ")
    for_it = for_it.removeprefix("SUPPORTED needs ")
    against = _CITED_TAIL.sub("", against)
    if not sep:
        return None
    if "score(" not in against:
        return claim, f"points against the claimed {kind}", against
    if "score(" not in for_it:
        return claim, f"points to the claimed {kind}", for_it
    return None


def unverified_sentence(notes: Sequence[str], scores: Mapping[str, float]) -> str:
    """The sentence of an `UNVERIFIED` verdict (G12, M6-15). When an `open:` note shows a claim
    or hypothesis at the threshold without its gate (the one with the largest |score|; the
    first in note order on a tie), the sentence states that direction, its likelihood ratio
    and the note's missing conditions on one line; otherwise `UNVERIFIED_SENTENCE`. A direction
    is what the cited evidence weighs toward, never a verdict: the rules for one are not met."""
    best: tuple[float, str, str, str] | None = None
    for note in notes:
        found = _direction(note)
        if found is None:
            continue
        target, words, missing = found
        score = scores.get(target, 0.0)
        if best is None or abs(score) > best[0]:
            best = (abs(score), target, words, missing)
    if best is None:
        return UNVERIFIED_SENTENCE
    _, target, words, missing = best
    ratio = _ratio_words(scores.get(target, 0.0), words.startswith("points against"))
    return (
        f"Not decided: the evidence {words} (likelihood ratio {ratio}), but it does not meet "
        f"the rules for a verdict (UNVERIFIED). Missing: {_one_line(missing)}"
    )


# --- 4. What is missing -------------------------------------------------------------------------

# One row per form of `missing:` note that board_rules writes, in the order the board writes
# them; `tests/test_report.py` enumerates the forms in board_rules.py and fails on a form that
# matches no row or more than one.
MISSING_HINTS: tuple[tuple[str, str], ...] = (
    (
        r"^missing: every verdict needs the predicate errors fixed: ",
        "Fix what the PREDICATE_ERROR warnings of board.py check name (run the script that "
        "wrote the file again), then run board.py verdict again.",
    ),
    (
        r"^missing: every verdict needs the conflict resolved: ",
        "Check which cited file is wrong: no verdict is given while a capture-side tag and an AI "
        "or edit tag both show.",
    ),
    (
        r"^missing: (AI_GENERATED|MANIPULATED|AUTHENTIC) needs score\(H:[a-z_]+\) >= ",
        "Cite more evidence for this hypothesis from another origin or method, or accept that "
        "the evidence does not decide it.",
    ),
    (
        r"^missing: AI_GENERATED needs a supporting gate item ",
        "Cite, as computed evidence for H:ai_generated, a record that shows C2PA_AI or "
        "FACTCHECK_AI, or one that shows META_AI, ORIGIN_AI or WATERMARK_AI together with a "
        "second origin that says it is AI-generated (another AI tag, or a quote of a page "
        "that says so), at least one of them an outside source (a page, an account, a "
        "dataset).",
    ),
    (
        r"^missing: MANIPULATED needs a supporting gate item ",
        "Cite, as computed evidence for H:manipulated, an edited match or timeline row "
        "(LOCAL_EDIT), a signed AI edit (C2PA_AI_EDIT) or a fact-checker's altered rating of "
        "its own picture (FACTCHECK_EDIT).",
    ),
    (
        r"^missing: AUTHENTIC needs a supporting gate item ",
        "Cite, as computed evidence for H:authentic, a trusted signed capture (C2PA_CAPTURE) or "
        "a credited earliest copy (ORIGIN_TRACED).",
    ),
    (
        r"^missing: AUTHENTIC needs a C2PA_CAPTURE read with exiftool$",
        "Install exiftool, run intake.py again and cite the new record.",
    ),
    (
        r"^missing: AUTHENTIC needs score\(H:[a-z_]+\) < ",
        "Another hypothesis meets its threshold, so AUTHENTIC cannot hold; check which cited "
        "file is wrong.",
    ),
    (
        r"^missing: AUTHENTIC needs the evidence supporting H:[a-z_]+ below ",
        "The evidence supporting another hypothesis is too strong; evidence against it does "
        "not lift the doubt.",
    ),
    (
        r"^missing: OUT_OF_CONTEXT needs a contradicting gate item ",
        "Cite, against the claim, an earlier copy (EARLIER_COPY), a sun contradiction "
        "(CONTEXT_CONTRA) or a matching fact-check (FACTCHECK_MATCH) as computed or read "
        "evidence.",
    ),
    (
        r"^missing: OUT_OF_CONTEXT needs score\(C[1-9][0-9]*\) <= -",
        "Cite stronger evidence against the claim, or evidence from another origin.",
    ),
    (
        r"^missing: OUT_OF_CONTEXT needs a claim to contradict$",
        "Add the claims of the context (board.py claim add): without a claim nothing can be "
        "contradicted.",
    ),
    (
        r"^missing: AUTHENTIC needs no cited timeline showing a copy archived more than 24 ",
        "Cite the earlier copy against the time claim: the cited timeline shows the picture "
        "online before the claimed time.",
    ),
    (
        r"^missing: AUTHENTIC needs every archive lookup of a cited timeline answered ",
        "Run firstseen.py again when the archive can be reached, and cite the new record.",
    ),
    (
        r"^missing: AUTHENTIC needs a recorded timeline of every copy the run matched: ",
        "Run firstseen.py on the match record the note names (step 5): nothing dated that "
        "copy, so it may be older than the capture.",
    ),
    (
        r"^missing: AUTHENTIC needs no subject file with a signed AI edit: ",
        "A subject file declares a signed AI edit, so AUTHENTIC cannot hold; cite it for "
        "H:manipulated if it is to decide.",
    ),
    (
        r"^missing: AUTHENTIC needs claim C[1-9][0-9]* \((time|place|event)\) SUPPORTED: ",
        "Support the claim with gate items from two independent origins, or (a time or place "
        "claim) with a trusted signed capture.",
    ),
    (
        r"^missing: AUTHENTIC needs at least one time, place or event claim; ",
        "Turn the claimed context into time, place and event claims (board.py claim add): "
        "without them the context was not tested.",
    ),
    (
        r"^missing: no verdict's conditions are met$",
        "No verdict's conditions are met by the cited evidence.",
    ),
)
_MISSING_RES = tuple((re.compile(p), hint) for p, hint in MISSING_HINTS)
MISSING_FALLBACK = "See the note: the board names what this verdict lacks."
# Section 4 for a claim left UNVERIFIED under a verdict other than UNVERIFIED that no `open:`
# note names (a `source` or `other` claim: the board writes `open:` notes for time, place and
# event claims, ADR-0029).
CLAIM_OPEN_NOTE = (
    "claim {claim} ({kind}) is UNVERIFIED: the cited evidence neither supports nor contradicts "
    "it by the rules"
)
CLAIM_OPEN_HINT = (
    "Cite gate items for or against the claim: SUPPORTED needs two independent origins (or a "
    "signed capture for a time or place claim), CONTRADICTED an earlier copy, a sun "
    "contradiction or a matching fact-check, each with a likelihood ratio of at least 10."
)


# Section 4 for an `open:` note (ADR-0029): what would decide a question the verdict left open.
OPEN_HINTS: tuple[tuple[str, str], ...] = (
    (
        r"^open: C[1-9][0-9]* \((time|place|event)\) is UNVERIFIED: ",
        "An earlier copy archived before the claimed time, an independent source for the "
        "claimed time, place or event, or a trusted signed capture would settle it; cite it "
        "for or against the claim.",
    ),
    (
        r"^open: H:ai_generated reaches the threshold ",
        "The note names what AI_GENERATED lacks: an AI tag (C2PA_AI, or META_AI, ORIGIN_AI or "
        "WATERMARK_AI) on a supporting gate item, or a second origin that says it is "
        "AI-generated (another AI tag, or a quote of a page that says so), at least one of them "
        "an outside source.",
    ),
    (
        r"^open: H:manipulated reaches the threshold ",
        "An edited match or timeline row (LOCAL_EDIT) or a signed AI edit (C2PA_AI_EDIT) would "
        "decide it; a score alone, and detector regions, never do.",
    ),
    (
        r"^open: H:authentic reaches the threshold ",
        "The note names what AUTHENTIC lacks: a trusted signed capture (C2PA_CAPTURE) or a "
        "credited earliest copy (ORIGIN_TRACED), or no other hypothesis at the threshold.",
    ),
)
_OPEN_RES = tuple((re.compile(p), hint) for p, hint in OPEN_HINTS)


def open_hint(note: str) -> str | None:
    """The fixed hint of an `open:` note, or None for a form the table does not know (the
    report then shows `MISSING_FALLBACK`). It says what to look for, not that it exists."""
    for pattern, hint in _OPEN_RES:
        if pattern.search(note):
            return hint
    return None


def missing_hint(note: str) -> str | None:
    """The fixed hint of what would settle a `missing:` note, or None for a form the table does
    not know (the report then shows `MISSING_FALLBACK`). A hint says what to look for, not
    that the evidence exists."""
    for pattern, hint in _MISSING_RES:
        if pattern.search(note):
            return hint
    return None


# --- 6. Evidence ---------------------------------------------------------------------------

NEAR_LIMIT = "a row decided near a limit decides nothing"
# ADR-0023 section 4.1 (B-180): why a `different` row was not confirmed as the same photo.
UNMATCHED: dict[str, str] = {
    "no_keyframe_near": "not confirmed: no keyframe of the video could be laid over the copy",
    "not_aligned": "not confirmed: no allowed transform lays the copy over the subject",
    "safeguard_rejected": "not confirmed: a safeguard refused the class a fallback reached",
    "pixels_differ": "not confirmed: aligned, but the pixels differ",
}
# Section 6 for withdrawn items (ADR-0030 section 8).
WITHDRAWN_HEADING = "Withdrawn"
WITHDRAWN_SENTENCE = (
    "The agent withdrew these items: they add no score, satisfy no gate and are no origin or "
    "corroboration; their tags still count in the conflict check, and a timeline they cite still "
    "withholds AUTHENTIC."
)
# The answer's earliest-copy line when no cited timeline has an earliest copy but a cited item
# shows a dated copy of another class (`report_render._earliest_cited`, M6-26).
EARLIEST_NONE = "none of an earliest class (a whole copy or a crop that covers the subject)"
# The answer's last line when no reverse search ran (`report_render.render_answer`).
SKIP_LINE = "{notice}"
# The tags of a withdrawn item (ADR-0030 section 8).
WITHDRAWN_TAG = (
    "the item is withdrawn; its tags decide no gate, but still count in the conflict check, a "
    "timeline it cites still withholds AUTHENTIC, and NEAR_LIMIT_HOLD or C2PA_AI_EDIT still "
    "withhold what they withhold"
)
# Tags that never satisfy a gate wherever they are (EVIDENCE-RULES sections 7-8).
TAG_NEVER_A_GATE: dict[str, str] = {
    "NEAR_DUP": "feeds the predicates of other tags; it decides no status by itself",
    "NEAR_LIMIT_HOLD": (
        "a row decided near a limit, a copy of unknown order or a failed archive lookup; it "
        "counts for the conflict check only"
    ),
    # ADR-0030 section 13: always from a failed archive lookup.
    "TRACED_HOLD": (
        "a credited copy whose archive lookup failed may be the first publication; it counts "
        "for the conflict check only. Run firstseen.py again when the archive can be reached, "
        "and cite the new record"
    ),
}
# The `NEAR_LIMIT_HOLD` reason of an item whose cited timeline has a failed archive lookup
# (`archive_status: unavailable`; ADR-0030 section 10, ADR-0025 amendment A5, ADR-0028 Q6).
NEAR_LIMIT_HOLD_LOOKUP = (
    "an archive lookup of this timeline failed, so a copy's order is unknown; it counts for the "
    "conflict check only. Run firstseen.py again when the archive can be reached, and cite the "
    "new record"
)

# --- 7. Searches ---------------------------------------------------------------------------

SkipReason = Literal["declined", "no-provider", "failed", "chosen"]
SKIP_REASONS: dict[SkipReason, str] = {
    "declined": "the person did not agree to the upload",
    "no-provider": "no search provider was available",
    "failed": "every provider ended with an error",
    # Open runs only (ADR-0035 section 4, M9-01): the agent left the search out, with its reason.
    "chosen": "the agent chose not to run it",
}
# The agent's reason for a `chosen` skip, after the skip notice in report.md and answer.md.
SKIP_WHY_LINE = "The agent's reason: {why}"


def skip_notice(reason: SkipReason) -> str:
    """ADR-0019 section 9 step 6, in its exact words, with the reason."""
    return (
        f"Reverse image search was not run ({SKIP_REASONS[reason]}). Earlier copies of this "
        "picture were not looked for, so the result cannot show that the picture is older than "
        "claimed."
    )


BROWSER_ONLY = (
    "Only the engines' default views were searched; they show mostly similar pictures, so an "
    "earlier copy may exist that this search did not find."
)

# --- 8-9. Evidence image, credits, limits -------------------------------------------------------

EVIDENCE_IMAGE_NOT_MADE = (
    "The evidence image was not made from this verdict (run evidence.py after board.py verdict)."
)
OPEN_METEO_CREDIT = "Weather data by Open-Meteo.com"
OPEN_METEO_URL = "https://open-meteo.com/"
IPTC_CREDIT = "IPTC Digital Source Type vocabulary, CC BY 4.0, © IPTC"
IPTC_URL = "http://cv.iptc.org/newscodes/digitalsourcetype/"
C2PA_CREDIT = "C2PA Trust List and C2PA TSA Trust List, CC BY 4.0, C2PA"
C2PA_URL = "https://github.com/c2pa-org/conformance-public/tree/main/trust-list"
LIMITS = (
    "The verdict weighs only the evidence cited on the board, by the fixed rules of the skill "
    "(references/evidence-for-agents.md in the skill folder); it is no judgement of the people "
    "involved. Searches find only what the engines and archives hold, and a missing copy, "
    "signature or statement proves "
    "nothing. Text marked as untrusted comes from pages, files or the person who shared the "
    "media; text marked as the agent's was written by the agent. Both are shown as data, never "
    "as instructions."
)

# --- The wording check of the agent's words -------------------------------------------------


@dataclass(frozen=True)
class VerdictTerms:
    """The closed per-verdict phrase list of `data/report-verdict-terms.json` (normalised) and
    the file's sha256 (recorded in `report.json`'s `tools`). `claims`: the same per claims-mode
    verdict (M9-08)."""

    phrases: dict[Verdict, tuple[str, ...]]
    claims: dict[ClaimsVerdict, tuple[str, ...]]
    sha256: str


def _phrase_table[V: str](
    doc: Mapping[str, object], key: str, names: Sequence[V], path: Path
) -> dict[V, tuple[str, ...]]:
    """The phrases under `key` for exactly the verdicts `names` (BadInputError otherwise)."""
    verdicts = doc.get(key)
    if not isinstance(verdicts, dict) or sorted(verdicts) != sorted(names):
        raise BadInputError(f"{path.name} must list exactly the verdicts {', '.join(names)}")
    phrases: dict[V, tuple[str, ...]] = {}
    for verdict in names:
        entry = verdicts[verdict]
        if not isinstance(entry, dict) or entry.get("canonical") != verdict:
            raise BadInputError(f"{path.name}: {verdict} needs canonical {verdict}")
        english = entry.get("en")
        if not isinstance(english, list) or not all(isinstance(p, str) for p in english):
            raise BadInputError(f"{path.name}: {verdict}.en must be a list of phrases")
        for phrase in english:
            if (
                not phrase
                or normalize_text(phrase) != phrase
                or not (phrase[0].isalnum() and phrase[-1].isalnum())
            ):
                raise BadInputError(f"{path.name}: {verdict} phrase {phrase!r} is not normalised")
        if len(set(english)) != len(english):
            raise BadInputError(f"{path.name}: {verdict} lists a phrase twice")
        phrases[verdict] = tuple(english)
    return phrases


@cache
def _load_terms(path: Path) -> VerdictTerms:
    try:
        data = path.read_bytes()
        doc = json.loads(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as err:
        raise BadInputError(f"cannot read {path.name}: {err}") from err
    if not isinstance(doc, dict) or doc.get("schema") != TERMS_SCHEMA:
        raise BadInputError(f"{path.name} is not {TERMS_SCHEMA}")
    return VerdictTerms(
        phrases=_phrase_table(doc, "verdicts", VERDICTS, path),
        claims=_phrase_table(doc, "claims_verdicts", CLAIMS_VERDICTS, path),
        sha256=sha256_bytes(data),
    )


def load_verdict_terms(path: Path = TERMS_PATH) -> VerdictTerms:
    """The verdict terms (BadInputError, exit 2, for a file that is missing or malformed)."""
    return _load_terms(path)


def phrase_spans(normalised: str, phrase: str) -> list[tuple[int, int]]:
    """Where `phrase` occurs in `normalised` as whole words: the characters next to each match
    (if any) are not letters or digits."""
    spans: list[tuple[int, int]] = []
    start = normalised.find(phrase)
    while start != -1:
        end = start + len(phrase)
        before = start == 0 or not normalised[start - 1].isalnum()
        after = end == len(normalised) or not normalised[end].isalnum()
        if before and after:
            spans.append((start, end))
        start = normalised.find(phrase, start + 1)
    return spans


def contains_phrase(normalised: str, phrase: str) -> bool:
    """Whether `phrase` occurs in `normalised` as whole words (`phrase_spans`)."""
    return bool(phrase_spans(normalised, phrase))


# Characters drawn as a blank (fillers): read as a space, so "is\u3164genuine" reads "is genuine".
_BLANK_FILLERS = frozenset("\u115f\u1160\u3164\uffa0\u2800")


def seen_text(text: str) -> str:
    """`text` as a reader sees it: control and format characters (Cc, Cf) and the other
    characters nobody sees (`untrusted.INVISIBLE_CHARS`, private-use and unassigned code
    points, the combining grapheme joiner U+034F) removed, blank fillers (U+3164 and the like)
    read as a space; line breaks kept as `\\n`, a tab as four spaces."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n")
    text = text.replace("\u2029", "\n").replace("\t", "    ")
    text = "".join(" " if ch in _BLANK_FILLERS else ch for ch in text).replace("\u034f", "")
    return strip_invisible(text, multiline=True)


_EMPHASIS = re.compile(r"[*`~\\]")  # what Markdown hides between letters
# `_` that is emphasis, not part of a name: not between two letters or digits (`__X__`, `_X_`).
_EMPHASIS_UNDERSCORE = re.compile(r"(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])")
_NAMES: tuple[str, ...] = (*VERDICTS, "SUPPORTED", "CONTRADICTED")
TIE_CHARS = 40  # how far before a status word its claim ID may stand
_LABEL_NAMES: dict[str, Verdict] = {
    "authentic": "AUTHENTIC",
    "ai generated": "AI_GENERATED",
    "aigenerated": "AI_GENERATED",
    "manipulated": "MANIPULATED",
    "out of context": "OUT_OF_CONTEXT",
    "unverified": "UNVERIFIED",
}
# "Verdict: Authentic", "the verdict is ai-generated", "verdict - out of context" (any case).
_VERDICT_LABEL = re.compile(
    r"(?i)(?<![a-z0-9])verdict\s*(?:is\s+|:\s*|=\s*|-\s+)?"
    r"(authentic|ai[\s_-]?generated|manipulated|out[\s_-]+of[\s_-]+context|unverified)"
    r"(?![a-z0-9])"
)


def _tied_claim(text: str, at: int) -> str | None:
    """The claim ID (`C<n>`, any case) closest before position `at` in the same sentence and
    at most `TIE_CHARS` characters before it, upper-cased; None when there is none."""
    window = text[max(0, at - TIE_CHARS) : at]
    window = re.split(r"[.!?;\n]\s", window)[-1]
    found = re.findall(r"(?<![A-Za-z0-9_])[Cc]([1-9][0-9]*)(?![A-Za-z0-9_])", window)
    return f"C{found[-1]}" if found else None


def _status_allowed(
    name: str,
    text: str,
    at: int,
    allowed: frozenset[Verdict],
    statuses: dict[str, ClaimStatus],
    check_statuses: bool = True,
) -> bool:
    """A claim-status word at `at`: tied to a claim ID in its sentence, it must be that claim's
    status; untied, `UNVERIFIED` must be an allowed verdict and `SUPPORTED`/`CONTRADICTED` the
    status of some claim. Without `check_statuses` (an open run) a status is never checked:
    tied, any status passes; untied, only `UNVERIFIED` is read as a verdict."""
    claim = _tied_claim(text, at)
    if claim is not None:
        return statuses.get(claim) == name or not check_statuses
    if name == "UNVERIFIED":
        return "UNVERIFIED" in allowed
    return name in statuses.values() or not check_statuses


def _without_label(text: str, label: str | None) -> str:
    """`text` with each whole-token occurrence of the agent's new label read as a space."""
    if label is None:
        return text
    return re.sub(rf"(?<![A-Za-z0-9_]){re.escape(label)}(?![A-Za-z0-9_])", " ", text)


def wording_violations(
    text: str,
    verdict: Verdict,
    statuses: dict[str, ClaimStatus],
    terms: VerdictTerms,
    *,
    also: Verdict | None = None,
    label: str | None = None,
) -> list[str]:
    """The words of `text` that name another verdict or claim status than the board's
    (ADR-0027 section 3), on the text as a reader sees it (`seen_text`, NFKC, Markdown emphasis
    marks removed):

    - a canonical verdict name other than the board's, case-sensitive as a whole token, and any
      verdict name after the word "verdict" in any case ("Verdict: Authentic");
    - `SUPPORTED`, `CONTRADICTED` or `UNVERIFIED` tied to a claim ID in the same sentence
      (`C1 is SUPPORTED`, at most `TIE_CHARS` characters before the word) that is not that
      claim's status; untied, `UNVERIFIED` other than the verdict, `SUPPORTED`/`CONTRADICTED`
      that no claim has (the phrases of `UNVERIFIED` follow the same rule);
    - a phrase of another verdict's list (whole phrase on `normalize_text`), unless the board's
      verdict lists it too or the match lies inside a longer phrase of the board's own verdict
      ("not out of context" under `AUTHENTIC`). Each negation is listed under the verdict it
      states, so a draft cannot deny the board's verdict; a negated phrase of another verdict
      is refused too (stated cost).

    In an open run (ADR-0035 section 5, M8-03) `also` is the second allowed verdict (`verdict`
    the agent's nearest, `also` the rules' verdict), `label` the agent's new label (never
    checked), and claim-status names are not checked (`_status_allowed`); an untied
    `UNVERIFIED` still reads as a verdict. Without them the check is the strict one above.

    Sorted and unique; empty when the text passes. A pass says the words match the verdict,
    not that the text is right: a closed word list, not a judgement of the text."""
    allowed = frozenset({verdict} if also is None else {verdict, also})
    check_statuses = also is None and label is None
    text = _without_label(text, label)
    visible = unicodedata.normalize("NFKC", _EMPHASIS.sub("", seen_text(text)))  # fullwidth too
    names = _EMPHASIS_UNDERSCORE.sub("", visible)
    found: set[str] = set()
    for name in _NAMES:
        for match in re.finditer(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])", names):
            if name in CLAIM_STATUSES:
                if not _status_allowed(
                    name, names, match.start(), allowed, statuses, check_statuses
                ):
                    found.add(name)
            elif name not in allowed:
                found.add(name)
    for match in _VERDICT_LABEL.finditer(names):
        named = _LABEL_NAMES[re.sub(r"[\s_-]+", " ", match.group(1).casefold())]
        if named not in allowed and not (
            named == "UNVERIFIED"
            and _status_allowed(named, names, match.start(), allowed, statuses, check_statuses)
        ):
            found.add(f'"{match.group(0).strip()}" ({named})')
    normalised = normalize_text(visible.replace("_", ""))
    own = {phrase for v in sorted(allowed) for phrase in terms.phrases[v]}
    own_spans = [span for phrase in sorted(own) for span in phrase_spans(normalised, phrase)]
    for other in VERDICTS:
        if other in allowed:
            continue
        for phrase in terms.phrases[other]:
            if phrase in own:
                continue
            for start, end in phrase_spans(normalised, phrase):
                if any(s <= start and end <= e for s, e in own_spans):
                    continue  # part of an allowed verdict's own phrase
                if other == "UNVERIFIED" and _status_allowed(
                    "UNVERIFIED", normalised, start, allowed, statuses, check_statuses
                ):
                    continue
                found.add(f'"{phrase}" ({other})')
    return sorted(found)


@dataclass(frozen=True)
class WordingFinding:
    """One refused word or phrase of the agent's text (G20, M6-15): as `wording_violations`
    names it, the first line of the draft that shows it on its own (None when it shows only
    across a line break), and the rule it breaks."""

    phrase: str
    line: int | None
    rule: str

    def text(self) -> str:
        where = f"line {self.line}" if self.line is not None else "across lines"
        return f"{where}: {self.phrase}: {self.rule}"


def _rule_of(violation: str) -> str:
    """The rule a `wording_violations` entry breaks, in words."""
    if violation in CLAIM_STATUSES:
        return (
            f"{violation} names a claim status the claim does not have (tied to a claim ID in "
            "its sentence), or, without a claim ID, no claim's status or not the verdict"
        )
    if violation in VERDICTS:
        return "a verdict name other than the board's verdict"
    quoted, _, named = violation.rpartition(" (")
    named = named.rstrip(")")
    if quoted.strip('"').casefold().startswith("verdict"):
        return f"the word verdict followed by another verdict ({named})"
    return (
        f"a phrase listed for {named} in data/report-verdict-terms.json (a negation of it is "
        "refused too)"
    )


def _findings(
    raw: str,
    prepare: Callable[[str], str],
    check: Callable[[str], list[str]],
    rule_of: Callable[[str], str],
) -> list[WordingFinding]:
    """The violations `check` finds in `prepare(raw)` (the text as the report shows it), each with
    the first line of `raw` that shows it when that line is checked alone (`prepare` applied
    to it) and the rule it breaks (`rule_of`)."""
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    per_line = [set(check(prepare(line))) for line in lines]
    findings: list[WordingFinding] = []
    for violation in check(prepare(raw)):
        line = next((n for n, seen in enumerate(per_line, start=1) if violation in seen), None)
        findings.append(WordingFinding(violation, line, rule_of(violation)))
    return sorted(findings, key=lambda f: (f.line is None, f.line or 0, f.phrase))


def wording_findings(
    raw: str,
    prepare: Callable[[str], str],
    verdict: Verdict,
    statuses: dict[str, ClaimStatus],
    terms: VerdictTerms,
    *,
    also: Verdict | None = None,
    label: str | None = None,
) -> list[WordingFinding]:
    """The `wording_violations` of `prepare(raw)` (the text as the report shows it), each with
    the first line of `raw` that shows it when that line is checked alone (`prepare` applied
    to it) and the rule it breaks. Empty when the text passes. The line helps the agent find
    the words; the check itself is `wording_violations` on the whole text."""

    def check(text: str) -> list[str]:
        return wording_violations(text, verdict, statuses, terms, also=also, label=label)

    return _findings(raw, prepare, check, _rule_of)


# --- Claims mode (ADR-0036, M9-08) ------------------------------------------------------------

CLAIMS_VERDICT_SENTENCES: dict[tuple[ClaimsVerdict, Confidence], str] = {
    ("SUPPORTED", "high"): (
        "Every claim is supported by the rules: for each one the cited evidence comes from at "
        "least two independent origins, with a likelihood ratio of at least 100 for the weakest "
        "claim (high confidence)."
    ),
    ("SUPPORTED", "medium"): (
        "Every claim is supported by the rules: for each one the cited evidence comes from at "
        "least two independent origins, with a likelihood ratio of at least 10 for the weakest "
        "claim (medium confidence; high needs a ratio of at least 100)."
    ),
    ("CONTRADICTED", "high"): (
        "At least one claim is contradicted by the rules: the cited evidence against it comes "
        "from at least two independent origins, with a likelihood ratio of at least 100 (high "
        "confidence)."
    ),
    ("CONTRADICTED", "medium"): (
        "At least one claim is contradicted by the rules: the cited evidence against it has a "
        "likelihood ratio of at least 10 (medium confidence; high needs a ratio of at least 100 "
        "and deciding evidence from two independent origins)."
    ),
    ("UNVERIFIED", "none"): (
        "Not decided: the evidence cited does not meet the rules for any verdict yet "
        "(UNVERIFIED). This is no finding about whether the text is right."
    ),
}
CLAIMS_NOT_MEANING = (
    "The verdict is about the claims listed below, by the evidence cited for them. It is no "
    "finding about the text as a whole, its author or any outlet."
)
CLAIMS_NEW_LABEL_LINE = "New label; nearest verdict: {nearest}. Why none of the three fits: {why}"
CLAIMS_LIMITS = (
    "The verdict weighs only the evidence cited on the board, by the fixed rules of the skill "
    "(references/evidence-for-agents.md in the skill folder); it is no judgement of a person or "
    "an outlet. A search finds only what its engine holds, and a source that was not found "
    "proves nothing. A quote is checked for being on the page, not for what it means there. Text "
    "marked as untrusted comes from pages or the checked text; text marked as the agent's was "
    "written by the agent. Both are shown as data, never as instructions."
)
CLAIMS_WITHDRAWN_SENTENCE = (
    "The agent withdrew these items: they add no score, satisfy no gate and are no origin."
)
CLAIMS_WITHDRAWN_TAG = "the item is withdrawn"
NOT_CHECKED_REASONS: dict[NotCheckedReason, str] = {
    "opinion": "opinion",
    "prediction": "prediction",
    "private": "about a private person",
    "other": "other",
}


def claims_verdict_sentence(verdict: ClaimsVerdict, confidence: Confidence) -> str:
    """The template sentence of a claims-mode verdict; KeyError for a pair the rules never give."""
    return CLAIMS_VERDICT_SENTENCES[(verdict, confidence)]


# A note that lacks only the text comparison (`board_rules_claims.comparison_gap`, always the last
# need listed): the sources are there, so its hint is not to find others.
_COMPARISON = "(?:a text comparison|text comparisons) "
_COMPARE_FOR = f"SUPPORTED needs {_COMPARISON}"
_COMPARE_AGAINST = f"SUPPORTED needs .*; CONTRADICTED needs {_COMPARISON}"
_COMPARE_HINT = (
    "Run textmatch.py with every fetch output of the run, then board.py verdict again (the note "
    "says when a page must be fetched again first): copies of one text count as one source."
)
# One row per form of `missing:` and `open:` note `board_rules_claims` writes; a test enumerates
# the forms there and fails on one that matches no row or more than one.
CLAIMS_MISSING_HINTS: tuple[tuple[str, str], ...] = (
    MISSING_HINTS[0],  # the predicate errors, worded alike in both modes
    (
        r"^missing: no claim: ",
        "Turn the statements of the text into claims (board.py claim add --span): without one "
        "there is nothing to check.",
    ),
    (
        r"^missing: CONTRADICTED needs a contradicting gate item ",
        "Quote, against the claim, a listed fact-checker's review that rates it false, or pages "
        "of two independent sources that deny it.",
    ),
    (
        r"^missing: CONTRADICTED needs score\(C[1-9][0-9]*\) <= -",
        "Cite stronger evidence against the claim, or evidence from another origin.",
    ),
    (
        rf"^missing: CONTRADICTED needs {_COMPARISON}",
        _COMPARE_HINT,
    ),
    (
        rf"^missing: SUPPORTED needs claim C[1-9][0-9]* \([a-z]+\) SUPPORTED: {_COMPARISON}",
        _COMPARE_HINT,
    ),
    (
        r"^missing: SUPPORTED needs claim C[1-9][0-9]* \([a-z]+\) SUPPORTED: "
        rf"(?!{_COMPARISON})",
        "Quote pages of two independent sources that state the claim (fetch.py, then textmatch.py "
        "over every fetch output); copies of one report, the text's own source and sites on a "
        "network list do not count.",
    ),
    (
        r"^missing: no verdict's conditions are met$",
        "No verdict's conditions are met by the cited evidence.",
    ),
    (
        rf"^open: C[1-9][0-9]* \([a-z]+\) is UNVERIFIED: (?:{_COMPARE_FOR}|{_COMPARE_AGAINST})",
        _COMPARE_HINT,
    ),
    (
        r"^open: C[1-9][0-9]* \([a-z]+\) is UNVERIFIED: "
        rf"(?!{_COMPARE_FOR}|{_COMPARE_AGAINST})",
        "Two independent sources that state the claim, or that deny it, or a listed "
        "fact-checker's review of it would settle it.",
    ),
)
_CLAIMS_HINT_RES = tuple((re.compile(p), hint) for p, hint in CLAIMS_MISSING_HINTS)


def claims_hint(note: str) -> str | None:
    """The fixed hint of what would settle a claims-mode `missing:` or `open:` note, or None for a
    form the table does not know. It says what to look for, not that it exists."""
    return next((hint for pattern, hint in _CLAIMS_HINT_RES if pattern.search(note)), None)


def network_lines(
    source: NetworkSource, project_lists: frozenset[str], *, shared: bool = False
) -> list[str]:
    """Who places the item's site in the network, one sentence per kind of list (ADR-0036 section
    4 rule 1): a published list by its name, an entry of the project's own list
    (`project_lists`, the names of those) by the publishers of the reports it cites. The words
    are the lists' and the publishers'; the skill adds none about the site. `shared`: the item's
    own site is not the listed one (a merge joins their pages), and the line says so first."""
    published = [name for name in source.lists if name not in project_lists]
    publishers = list(dict.fromkeys(c.publisher for c in source.cited))
    joined = (
        f" its page counts as one source with a page of {source.domain} (near-identical texts or a "
        "recorded merge, directly or through other pages);"
        if shared
        else ""
    )
    head = f"{source.evidence}:{joined} {source.domain} is"
    tail = f"as part of {source.network_name}."
    return [
        *([f"{head} listed by {' and '.join(published)} {tail}"] if published else []),
        *([f"{head} named by {' and '.join(publishers)} {tail}"] if publishers else []),
    ]


def network_origin_line(eid: str, name: str, lists: Sequence[str], withdrawn: bool) -> str:
    """Who lists the network an item's origin names, when no listed domain is known for the item
    (`report_claims_model.NetworkOriginRow`)."""
    who = f"{eid} (withdrawn)" if withdrawn else eid
    listed = f", a network listed by {' and '.join(lists)}" if lists else ""
    return f"{who}: the board gives its origin as {name}{listed}."


def uncounted_origin_line(
    eid: str,
    reason: Literal["network", "input_origin"],
    origin: str | None,
    *,
    attributed: bool,
    shared: bool = False,
) -> str:
    """Why an item taken out by its origin (11.5) counts for nothing, in plain words. For a listed
    network it names no site: the report's section on network lists says who lists it
    (`attributed`). `shared`: the item's own site is not the listed one, or not the input's; only
    a merge joins its page to one, and the line says that instead."""
    if reason == "network":
        where = "see the sources on network lists above" if attributed else f"origin {origin}"
        if shared:
            return (
                f"{eid} was not counted: its page counts as one source with a page of a site on a "
                f"network list, by near-identical texts or a recorded merge ({where}). Its own "
                "site is not the listed one. The item adds no weight and decides nothing, for or "
                "against a claim."
            )
        if not attributed:
            return (
                f"{eid} was not counted: its origin on the board is a network ({where}). Such an "
                "item adds no weight and decides nothing, for or against a claim."
            )
        return (
            f"{eid} was not counted: its site is on a network list ({where}). Such an item adds "
            "no weight and decides nothing, for or against a claim."
        )
    if shared:
        return (
            f"{eid} was not counted: its page counts as one source with the checked text or "
            "its site (near-identical texts or a recorded merge, directly or through other pages), "
            "so it cannot support the text's own claims. It adds no weight."
        )
    return (
        f"{eid} was not counted: it comes from the checked text's own source ({origin}), which "
        "cannot support its own claims. It adds no weight."
    )


def uncounted_tag_line(
    eid: str,
    reason: Literal["media_tag", "false_support", "rating", "weak_kind", "no_claim",
                    "weak_strength"],
    *,
    tag: str,
    target: str,
    direction: Direction,
    kind: str,
    strength: float,
    rating: str | None,
    weighs: bool,
) -> str:  # fmt: skip
    """Why a tag of an item decides nothing (8.0, 11.5), in plain words with the item's ID.
    `weighs`: the item still adds to its claim's score."""
    does = "support" if direction == "supports" else "contradict"
    if reason == "media_tag":
        return (
            f"{eid} was not counted for its tag {tag}: that tag is about a picture and decides "
            f"nothing for {target}, a claim of a text."
        )
    if reason == "false_support":
        return (
            f"{eid} was not counted: the fact-check it cites gives a false rating ({rating}), so "
            f"it does not support {target}. It adds no weight."
        )
    if reason == "rating":
        if rating in FALSE_CLASSES:
            gives = f"gives a false rating ({rating})"
        elif rating == TRUE_CLASS:
            gives = "gives a true rating"
        else:
            gives = "gives a rating that is not known"
        return (
            f"{eid} does not count as a rating: the fact-check it cites {gives}, which does not "
            f"{does} {target}. It cannot decide the claim"
            + ("; its weight stays in the score." if weighs else ".")
        )
    if reason == "weak_kind":
        return (
            f"{eid} was not counted for its tag {tag}: it is {kind} evidence, and only a quoted "
            "page or a computed record can decide a claim."
        )
    if reason == "no_claim":
        return f"{eid} was not counted: {target} is not a claim on the board."
    return (
        f"{eid} was not counted for its tag {tag}: its strength {strength:g} is below 1.5, the "
        "least that can decide a claim."
    )


# The same reasons in a few words, for the tag column of the evidence table.
UNCOUNTED_SHORT: dict[str, str] = {
    "network": "its site is on a network list",
    "input_origin": "the checked text's own source",
    "media_tag": "a tag about a picture",
    "false_support": "a false rating does not support a claim",
    "rating": "the rating does not go this way",
    "weak_kind": "this kind of evidence decides no claim",
    "no_claim": "not a claim on the board",
    "weak_strength": "strength below 1.5",
}

UNLISTED_SHORT = "its origin on the board is a network"
SHARED_SHORT: dict[str, str] = {
    "network": "its page counts as one source with a listed site's",
    "input_origin": "its page counts as one source with the checked text or its site",
}

# "Verdict: supported", "the verdict is contradicted" (any case).
_CLAIMS_VERDICT_LABEL = re.compile(
    r"(?i)(?<![a-z0-9])verdict\s*(?:\([^()\n]{0,40}\)\s*)?(?:is\s+|[:=\u2013\u2014-]\s*)?"
    r"(supported|contradicted|unverified)(?![a-z0-9])"
)
# A verdict's name: in capitals anywhere; in any case where a status stands alone, after a colon
# or dash or at the start of a table cell, with nothing said after it ("C1: supported",
# "| Supported |").
_STATUS_WORD = re.compile(
    r"(?<![A-Za-z0-9_])(?:SUPPORTED|CONTRADICTED|UNVERIFIED)(?![A-Za-z0-9_])"
    r"|(?:(?<=[:|=\u2013\u2014])|(?<=[:|=\u2013\u2014] )|(?<= - ))"
    r"(?i:supported|contradicted|unverified)(?=\s*(?:$|[.,;|)(\n]))"
)


# Where one line of a draft ends for the reader: a blank line, or a list item, table row or
# heading. A soft line break inside a paragraph does not end it.
_BLOCK_BREAK = re.compile(r"\n(?=[ >]*(?:\n|[-+|#]|[0-9]+[.)] ))")
_STAR_ITEM = re.compile(r"(?m)^([ >]*)\*(?= )")  # a list marker, not emphasis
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
    rf"(?:\s+(?:(?P<one>{_ONE_IS})|(?:{_MANY_ARE})){_ADVERBS}|\s*[:=\u2013\u2014-])?\s*$"
)
# "The number (C1) is": the claim in the agent's words, its ID after them.
_TIED_WORDS = re.compile(
    rf"(?i)\(\s*(?P<ids>{_ID})\s*\)(?:\s+(?P<one>{_ONE_IS}){_ADVERBS}|\s*[:=\u2013\u2014-])\s*$"
)
_ANY_ID = re.compile(rf"(?i){_ID}")
_RANGE = re.compile(rf"(?i)({_ID}){_KIND}\s*(?:-|\u2013|\bto\b|\bthrough\b)\s*({_ID})")
LABEL_CHARS = 200  # a line that names a claim and labels what follows
_MAX_CLAIM = 1000  # a range past it is of claims no board has

# A status in any case that no listed phrase holds: alone after a claim, a table cell of its own, or
# a word that announces the result ("- C1: false", "C1 remains supported", "the rules give true").
_ALONE = re.compile(
    rf"(?:(?:{_ID}){_KIND}\s*(?:[:=-]|(?:{_ONE_IS}|{_MANY_ARE}))?"
    r"|\b(?:overall|result|answer|conclusion|verdict|status|text|post|claims)\s*[:=-]"
    r"|\bthe\s+(?:whole\s+)?(?:text|post)\b"
    r"|\b(?:rules?|board)\s+(?:gives?|says?|finds?)\s*:?|\|)"
    r"\s*\b(?P<word>supported|true|correct|contradicted|false|wrong|incorrect|untrue|unverified)"
    r"(?=\s*(?:$|[.,;|)(!]))"
)
# The same with its reason after it ("- C2: supported by two papers"), or before its claims
# ("Supported: C1, C2").
_ALONE_BY = re.compile(
    rf"(?:{_ID}){_KIND}\s*[:=-]\s*(?P<word>supported|contradicted|unverified)\b(?=\s+by\b)"
)
_ALONE_FIRST = re.compile(
    r"\W*(?P<word>supported|true|correct|contradicted|false|wrong|incorrect|untrue|unverified)"
    rf"(?=\s*(?:claims?\s*)?[:=(|-]+\s*(?:{_ID}))"
)
_ALONE_UNDER = re.compile(
    r"(?:^|[.!?]\s)\W*(?:status\W+)?(?P<word>supported|contradicted|unverified)(?=\s+by\b)"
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
    r"|\b(?:that|because|since|although|though|so|only|ist|sind))\s*$"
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
_DENIED_NAME = re.compile(
    r"(?i)(?:\b(?:not|never|cannot|no\s+longer|neither|nor|hardly)|n['\u2019]t)"
    r"(?:\s+(?!and\b|but\b|only\b|verdict\b)[\w'\u2019]+){0,5}\s*$"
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


def _row_claims(cell: str) -> re.Match[str] | None:
    """The claims a table row is about: its first cell is their IDs, alone or with the claim's
    words after them (`C1: 1,200 evacuated`)."""
    match = _ROW_CLAIM.match(cell)
    return None if match is None or _TEXT_SUBJECT.search(match.group("rest") or "") else match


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
    elif not cells and _ONLY_STATUS.fullmatch(before) and first and (label or under):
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
    for block in _BLOCK_BREAK.split(text):
        line = block.lstrip(" >\n")
        if not line:
            continue
        indent = len(block.lstrip(">\n")) - len(line)
        level = len(line) - len(line.lstrip("#"))
        labelled = _ROW_CLAIM.match(line) and len(line) <= LABEL_CHARS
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
) -> list[str]:
    """The words of `text` that name another claims-mode verdict or claim status than the board's
    (M9-08), on the text as a reader sees it, as `wording_violations` reads it. The verdicts are
    also the claims' statuses here, so a name or phrase is read by what it is said of (`_read`):

    - said of claims in one of a few plain forms (`C1 is SUPPORTED`, `C1 (number) and C2 are
      false`, the claim's table row, `SUPPORTED: C1`), it must be the status of each, and of
      every claim named after it in the sentence (`and so is C2`);
    - otherwise (`Given C1, the text is SUPPORTED`), and always after the word "verdict", it must
      be the verdict; said of the claims without an ID (`both claims are`, `they are`), also the
      status of every claim; and with a claim named before it in its sentence, row or heading in
      any other form (`the status of C1 is`), also that claim's status, unless the text is named
      right before it.

    The names are matched as whole tokens, in capitals or where a status stands alone
    (`_STATUS_WORD`), the phrases of
    `data/report-verdict-terms.json` (`claims_verdicts`) on normalised text. Stated costs: a
    negation of another verdict is refused too, and so are a claim's status without its ID
    ("one claim is CONTRADICTED"), one with words between ("C1, the number of people, is
    SUPPORTED", unless the verdict is the same) and another claim's ID after it ("C1 is
    SUPPORTED, but not C2"). In a strict run a
    denial of the board's own verdict or status ("C1 is not SUPPORTED") is refused as well. In an
    open run `also` is the second allowed verdict (the rules' beside the agent's nearest), `label`
    the agent's new label, and a status said of a claim is not checked. A media-mode verdict name
    is not checked: the text may name the result of the picture's own run (ADR-0036 section 1).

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

    text = _without_label(text, label)
    seen = _STAR_ITEM.sub(r"\1-", seen_text(text))
    names = _EMPHASIS_UNDERSCORE.sub("", unicodedata.normalize("NFKC", _EMPHASIS.sub("", seen)))
    found: set[str] = set()
    for match in _CLAIMS_VERDICT_LABEL.finditer(names):
        named = match.group(1).upper()
        if named not in allowed:
            found.add(f'"{match.group(0).strip()}" ({named})')
    for block, under in _headed_blocks(names):
        # Character by character, so that every place stays the block's (`İ` lowers to two).
        lowered = "".join(low if len(low := ch.lower()) == 1 else ch for ch in block)
        spelled = [_Mention(_verdict(m[0]), *m.span()) for m in _STATUS_WORD.finditer(block)]
        mentions = sorted(
            {*spelled, *(m for _, m in _claims_phrases(lowered, terms))}, key=lambda m: m[1:]
        )
        for mention in spelled:
            if not passes(block, mentions.index(mention), mentions, under):
                found.add(mention.name)
            elif check_statuses and _DENIED_NAME.search(block[: mention.start]):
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
    patterns = [_ALONE, _ALONE_BY]
    if under or _ROW_CLAIM.match(normalised.lstrip(" >-+")):  # after the label of a claim
        patterns.append(_ALONE_UNDER)
    alone = [m for pattern in patterns for m in pattern.finditer(normalised)]
    first = _ALONE_FIRST.match(normalised)
    for match in alone if first is None else [*alone, first]:
        start, end = match.span("word")
        if match[0].startswith("|") and not claims:
            continue
        if not any(m.start <= start and end <= m.end for _, m in phrases):
            found.append((match["word"], _Mention(_ALONE_NAMES[match["word"]], start, end)))
    return found


def _verdict(name: str) -> ClaimsVerdict:
    return next(v for v in CLAIMS_VERDICTS if v == name.upper())


def _claims_phrases(normalised: str, terms: VerdictTerms) -> list[tuple[str, _Mention]]:
    """Each listed phrase in `normalised` with the verdict it states and its place, less those
    that are part of another verdict's longer phrase, which is read itself."""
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
    ]


def _claims_rule_of(violation: str) -> str:
    """The rule a `claims_wording_violations` entry breaks, in words."""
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
) -> list[WordingFinding]:
    """The `claims_wording_violations` of `prepare(raw)`, each with its line and rule, as
    `wording_findings` gives them for a media run."""

    def check(text: str) -> list[str]:
        return claims_wording_violations(text, verdict, statuses, terms, also=also, label=label)

    return _findings(raw, prepare, check, _claims_rule_of)
