"""Every fixed sentence of the report (task M6-02; ADR-0027 section 3), in one place.

`report.py` writes no sentence of its own beyond these templates, the board's and the verdict's
words and the cited files' fields; the agent's text (mode `agent`) and note (mode `noted`) are
marked as the agent's. Here: the verdict sentence per verdict and confidence and what each
verdict does not mean, the hint for each form of `missing:` note the board writes, the search
notices of ADR-0019 section 9 and B-148, the match-row sentences of B-180, the credits, the
limits paragraph, and the wording check of the agent's words against the verdict terms of
`data/report-verdict-terms.json`, and the open run's header lines and its wording check against
the agent's verdict and the rules' (ADR-0035 sections 2 and 5, M8-03). The last part holds the
sentences of the report on a claims-mode run (ADR-0036, M9-08); its wording check is
`report_claims_wording.py`.

A sentence here says what the rules found from the cited evidence, never that the media or its
context is genuine or false. The wording check compares words with the verdict; it does not
judge the text. Standard library and pydantic only.
"""

import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, get_args

from irr_common.board_model import Direction, NotCheckedReason
from irr_common.board_rules import (
    ClaimStatus,
    ClaimsVerdict,
    Confidence,
    IntegrityStatus,
    UndecidedReason,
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
    "BLOCK_BREAK",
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
    "DENIED_NAME",
    "DIFFERS",
    "EARLIEST_NONE",
    "EMPHASIS",
    "EMPHASIS_UNDERSCORE",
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
    "NO_TEXT_SEARCH",
    "OFFICE_NEEDED_LINE",
    "OFFICE_RECORD_LINE",
    "ONE_OFFICE_LINE",
    "OPEN_AGENT_LINE",
    "OPEN_HINTS",
    "OPEN_METEO_CREDIT",
    "OPEN_METEO_URL",
    "PRIVATE_QUERY",
    "PUBLISHER_SHORT",
    "REFUSED_LABELS",
    "SHARED_SHORT",
    "SKIP_LINE",
    "SKIP_REASONS",
    "SKIP_WHY_LINE",
    "STAR_ITEM",
    "TAG_NEVER_A_GATE",
    "TAG_SENTENCES",
    "TERMS_PATH",
    "TEXT_SEARCHES_LINE",
    "TEXT_SEARCHES_UNSEEN",
    "UNCOUNTED_SHORT",
    "UNDECIDED_LINES",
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
    "StatedLevels",
    "VerdictTerms",
    "WordingFinding",
    "claims_hint",
    "claims_verdict_sentence",
    "confidence_violations",
    "contains_phrase",
    "denied",
    "label_conflict",
    "load_verdict_terms",
    "missing_hint",
    "mode_line",
    "network_lines",
    "office_record_line",
    "open_hint",
    "phrase_spans",
    "rules_line_violations",
    "seen_text",
    "skip_notice",
    "stated_rule",
    "uncounted_origin_line",
    "uncounted_tag_line",
    "unverified_sentence",
    "verdict_details",
    "verdict_sentence",
    "without_label",
    "wording_findings",
    "wording_findings_of",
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


EMPHASIS = re.compile(r"[*`~\\]")  # what Markdown hides between letters
# `_` that is emphasis, not part of a name: not between two letters or digits (`__X__`, `_X_`).
EMPHASIS_UNDERSCORE = re.compile(r"(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])")
STAR_ITEM = re.compile(r"(?m)^([ >]*)\*(?= )")  # a list marker, not emphasis
_NAMES: tuple[str, ...] = (*VERDICTS, "SUPPORTED", "CONTRADICTED")
# "not SUPPORTED", "cannot be called OUT_OF_CONTEXT": what stands before a name that is denied.
# A bracket counts only right after the denial: "does not hold (CONTRADICTED)" states the name.
DENIED_NAME = re.compile(
    r"(?i)(?:\b(?:not|never|cannot|no\s+longer|neither|nor|hardly)|n['\u2019]t)"
    r"(?:(?:\s+(?!and\b|but\b|only\b|verdict\b)[\w'\u2019]+){0,5}[\s\"'\u201c\u2018\u00ab]*"
    r"|\s*[(\[][\s\"'\u201c\u2018\u00ab]*)$"
)
BLOCK_BREAK = re.compile(r"\n(?=[ >]*(?:\n|[-+|#]|[0-9]+[.)] ))")  # a new block of the draft
_HEADING_LINE = re.compile(r"(?m)^[\n >]*#.*\n")
_DENIED_CHARS = 200  # how far before a name its denial is looked for


def denied(before: str) -> bool:
    """Whether `before`, the text up to a name, denies it (`DENIED_NAME`) in the name's own block:
    a heading or paragraph above it ("What I could not check") denies nothing below it."""
    block = _HEADING_LINE.sub("", BLOCK_BREAK.split(before[-_DENIED_CHARS:])[-1])
    return DENIED_NAME.search(block) is not None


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
    r"(?i)(?<![a-z0-9])verdict\s*(?:is\s+|[:=\u2013\u2014]\s*|-\s+)?"
    r"(authentic|ai[\s_-]?generated|manipulated|out[\s_-]+of[\s_-]+context|unverified)"
    r"(?![a-z0-9])"
)


_TIE_ID = r"(?<![A-Za-z0-9_])[Cc][1-9][0-9]*(?![A-Za-z0-9_])"
_TIE_RANGE = r"\s*(?:-|\u2013|\bto\b|\bthrough\b)\s*"
_TIE_JOIN = (
    rf"(?:{_TIE_RANGE}|\s*(?:,(?:\s*(?:and|or)\b)?|&|\+|/"
    r"|\b(?:and(?:\s+also)?|plus|or|nor|as\s+well\s+as)\b)\s*(?:claims?\s+)?)"
)
_TIE_KIND = r"(?:\s*\([^()\n]*\))?"
_TIE_LIST = re.compile(rf"(?:{_TIE_ID}{_TIE_KIND}{_TIE_JOIN})*{_TIE_ID}$")
_TIE_SPAN = re.compile(rf"({_TIE_ID}){_TIE_KIND}{_TIE_RANGE}(?=({_TIE_ID}))")
# What may stand between the last claim ID and a status that is said of it alone.
_TIE_DIRECT = re.compile(
    rf"\)?{_TIE_KIND}(?:\s+alone|\s*,\s*which|\s+the\s+status)?\s*(?:(?:is|was|remains|stays|has\s+been)\b(?:\s+\w+){{0,2}}|->|[:=(|>\u2192\u2013\u2014-])?"
    r"\s*"
)
_TIE_STATUS = re.compile(
    r"(?i)(?<![A-Za-z0-9_])(?:supported|contradicted|unverified)(?![A-Za-z0-9_])"
)
_TIE_UNLIKE = re.compile(rf"(?i)\bunlike\s+{_TIE_ID}(?!\s*,?\s*which\b)")
# "C1 (the flood of 2019)": words of a claim, left out before the distance is measured.
_TIE_ASIDE = re.compile(
    rf"(?i)({_TIE_ID})\s*\((?![^()\n]*(?:supported|contradicted|unverified))[^()\n]*\)"
)
_LIST_ITEM = re.compile(r"\n\s*(?:[-+]|[0-9]+[.)])\s")
_MAX_CLAIM = 1000  # a range past it is of claims no board has


def _tied_claims(text: str, at: int) -> frozenset[str]:
    """The claims (`C<n>`, any case, upper-cased) a status word at `at` is said of; empty when
    there is none. Read are the IDs of its sentence, at most `TIE_CHARS` characters before it and
    after the status named before it, if any stands there (`C1 is CONTRADICTED and C2 is ...`).

    An ID right before the word (`C2 is`, `C1 and C2:`) ties the word to its list alone, a range
    (`C1-C3`) to every claim in it; in any other form (`C1, like C2, is`, M10-05) the word is tied
    to every ID read, so a right sentence that names another claim in passing may be refused. A
    claim after "unlike" is said to differ and is not read."""
    window = _TIE_ASIDE.sub(r"\1", text[max(0, at - _DENIED_CHARS) : at])[-TIE_CHARS:]
    window = re.split(r"[.!?;\n]\s", window)[-1]
    window = _TIE_UNLIKE.sub(lambda m: " " * len(m[0]), window)
    ids = list(re.finditer(_TIE_ID, window))
    for status in reversed(list(_TIE_STATUS.finditer(window))):
        later = [m for m in ids if m.start() >= status.end()]
        if later:
            ids = later
            break
        ids = [m for m in ids if m.end() <= status.start()]
        window = window[: status.start()]
    if not ids:
        return frozenset()
    last = ids[-1]
    found = _TIE_LIST.search(window[: last.end()], ids[0].start())
    listed = last[0] if found is None else found[0]
    numbers = {int(m[0][1:]) for m in re.finditer(_TIE_ID, listed)}
    direct = _TIE_DIRECT.fullmatch(window[last.end() :]) is not None
    if not direct:
        items = list(_LIST_ITEM.finditer(window, 0, last.start()))
        start = items[-1].start() if items else 0
        numbers |= {int(m[0][1:]) for m in ids if m.start() >= start}
    for match in _TIE_SPAN.finditer(listed):
        numbers.update(range(int(match[1][1:]), min(int(match[2][1:]), _MAX_CLAIM) + 1))
    return frozenset(f"C{n}" for n in numbers)


def _status_allowed(
    name: str,
    text: str,
    at: int,
    allowed: frozenset[Verdict],
    statuses: dict[str, ClaimStatus],
    check_statuses: bool = True,
) -> bool:
    """A claim-status word at `at`: tied to a claim ID in its sentence, it must be that claim's
    status, and that of every claim it is tied to (`_tied_claims`); untied, `UNVERIFIED` must be
    an allowed verdict and `SUPPORTED`/`CONTRADICTED` the status of some claim.
    Without `check_statuses` (an open run) a status is never checked: tied, any status passes;
    untied, only `UNVERIFIED` is read as a verdict."""
    claims = _tied_claims(text, at)
    if claims:
        return not check_statuses or all(statuses.get(claim) == name for claim in claims)
    if name == "UNVERIFIED":
        return "UNVERIFIED" in allowed
    return name in statuses.values() or not check_statuses


# The board's own verdict denied in everyday words ("isn't out of context", "was never
# manipulated"), on normalised text; "not <verdict>" is listed under the verdict it states.
_OWN_WORDS: dict[str, str] = {
    "AUTHENTIC": "authentic",
    "AI_GENERATED": "ai[ -]generated",
    "MANIPULATED": "manipulated",
    "OUT_OF_CONTEXT": "out of context",
    "UNVERIFIED": "unverified",
}
_DENIES = (
    r"(?:\b(?:not|never|cannot|no longer|neither|nor|hardly)|n['\u2019]t) "
    r"(?:(?:yet|been|be|fully|really|actually|taken) )*"
)

# --- stated confidence, the rules' line and new labels (M10-05), both modes ---


@dataclass(frozen=True)
class StatedLevels:
    """The confidence (`low`, `medium`, `high`; none for an undecided verdict) the agent's words
    may state: `by_name` beside each verdict name (in an open run the agent's nearest, its new
    label and the rules' verdict), `rules` for the rules' own and `agent` for "my confidence" (None
    when the agent states no verdict). A level that is allowed is the one
    recorded, not one the evidence proves."""

    by_name: Mapping[str, frozenset[str]]
    rules: frozenset[str]
    agent: frozenset[str] | None = None

    def beside(self, name: str | None) -> frozenset[str]:
        """The levels allowed beside `name`; any recorded one beside no name or another name."""
        found = self.by_name.get(name) if name is not None else None
        return frozenset().union(self.rules, *self.by_name.values()) if found is None else found


_NAME_WORDS = (
    r"authentic|ai[\s_-]?generated|manipulated|out[\s_-]+of[\s_-]+context|unverified|supported"
    r"|contradicted"
)
_LEVEL = r"(?P<level>low|medium|high)"
_ANY_LEVEL = r"(?:low|medium|high)"
# "medium or high", "medium-to-high"; a hyphen after a line break is a list marker.
_OR_LEVEL = r"[\s-]{0,2}(?:\bor\b|\bto\b|/)[\s-]{0,2}"
_TO_LEVEL = rf"(?:{_OR_LEVEL}|[ ]?-[ ]?)"
_CONFIDENCE_IS = (
    r"(?<![a-z0-9])confidence(?:\s+level)?\s*(?:[:=|(\u2013\u2014-]\s*)*"
    r"(?:(?:is|was|remains|stays|of)\s+)?"
    r"(?:(?:only|thus|therefore|also|still|now|very|quite|rather|fairly|at\s+most)\s+)*"
)
# Both levels of a pair are read, each by a form of its own.
_CONFIDENCE_FORMS = (
    # "with high confidence", "a high level of confidence"
    rf"(?<![a-z0-9]){_LEVEL}(?:[\s-]+(?:level|degree)\s+of)?[\s-]{{1,3}}confidence(?![a-z])"
    r"(?!\s+(?:would|needs?|requires?|takes?)\b)",
    # "with high or medium confidence", the first
    rf"(?<![a-z0-9]){_LEVEL}(?=(?:{_TO_LEVEL}|\s+and\s+){_ANY_LEVEL}(?:[\s-]+(?:level|degree)\s+of)?"
    r"[\s-]{1,3}confidence(?![a-z]))",
    # "confidence: high", "the confidence is therefore high", "| Confidence | high |"
    rf"{_CONFIDENCE_IS}{_LEVEL}(?![\w-])",
    rf"{_CONFIDENCE_IS}{_LEVEL}(?={_TO_LEVEL}{_ANY_LEVEL}(?![\w-]))",
    rf"{_CONFIDENCE_IS}{_ANY_LEVEL}{_OR_LEVEL}{_LEVEL}(?![\w-])",
    rf"{_CONFIDENCE_IS}{_ANY_LEVEL}[ ]?-[ ]?{_LEVEL}(?=\s*(?:$|[).,;:|!\n\u2013\u2014]))",
)
_CONFIDENCE = tuple(re.compile(f"(?i){form}") for form in _CONFIDENCE_FORMS)
_LEVEL_ENDS = rf"(?=\s*(?:$|[).,;:|!\n\u2013\u2014]|-\s)|{_TO_LEVEL}{_ANY_LEVEL}\b)"
_MY_OWN = re.compile(r"(?i)\bmy\s+(?:own\s+)?$")
_SENTENCE = re.compile(rf"[.!?;]\s|{BLOCK_BREAK.pattern}")
_CLAUSE = re.compile(
    r"(?i)[,:\u2013\u2014]\s|\band\s+(?=with\b)|\b(?:but|while|whereas|though|although)\b"
)
_RULES = r"\b(?:rules['\u2019]?|board(?:['\u2019]s)?)"
_RULES_VERDICT = r"\bthe\s+(?:rules['\u2019]?|board['\u2019]s)\s+(?:own\s+)?verdict\b"
_RULES_SAY = (
    r"\b(?:rules|board)\s+(?:also\s+)?(?:gives?|gave|says?|said|finds?|found)\b"
    r"|\b(?:rules['\u2019]?|board['\u2019]s)\s+(?:own\s+)?verdict\b"
)
_RULES_GAP = (
    r"(?:\s{0,8}(?:[:=(|>\u2192'\u2018\u2013\u2014-]|\n\s*[0-9]+[.)](?=\s)|\b(?:is|on|of|for|about|was"
    r"|that|it|this|a|an|the|as|to|be|verdict|picture|photo|image|video|text|post|also|now|still"
    r"|here|clearly|therefore|thus|simply)\b)){0,8}\s{0,8}"
)
_NAMED_NEXT = rf"{_RULES_VERDICT}\s*,\s*"  # "the rules' verdict, X, rests on E1"
# What stands right before a verdict's name, or before a level, that is said of the rules.
_RULES_GIVE_IT = re.compile(
    rf"(?i)(?:(?:{_RULES_SAY}){_RULES_GAP}(?:(?:has|have|with)\s+(?:a\s+)?)?|{_NAMED_NEXT})$"
)
_IS_THE_RULES = re.compile(rf"(?i)\s*(?:\([^()\n]*\)\s*)?(?:is|was)\s+(?:also\s+)?{_RULES_VERDICT}")
_RULES_OWN = re.compile(
    rf"(?i){_RULES}\s+(?:own\s+)?$|{_RULES}\s*,?\s+(?:with|have|has)\s+(?:a\s+)?$"
)
_RULES_LEVEL = re.compile(rf"(?i){_RULES_VERDICT}\s*(?:[(:=]|is\b)\s*{_LEVEL}{_LEVEL_ENDS}")
_QUOTE_MARKS = str.maketrans(
    {**dict.fromkeys('"\u201c\u201d\u201e\u00ab\u00bb'), "[": "(", "]": ")"}
)


def _name_pattern(label: str | None) -> str:
    """Any verdict or claim-status name, spelled out or not, in any case, or the new label."""
    own = "" if label is None else rf"(?-i:{re.escape(label)})|"
    return rf"(?<![A-Za-z0-9_])(?P<name>{own}{_NAME_WORDS})(?![A-Za-z0-9_])"


def _named(words: str, label: str | None) -> str:
    """The name `words` (a match of `_name_pattern`) spells, or the label as it is."""
    if words == label:
        return words
    joined = re.sub(r"[\s_-]+", "_", words).upper()
    return "AI_GENERATED" if joined == "AIGENERATED" else joined


def _bare(text: str) -> str:
    """`text` without quotation marks, square brackets read as round ones, and spaces and tabs in
    a row as one and blank lines in a row as one, as Markdown shows them."""
    text = re.sub(r"[ \t]{2,}", " ", text.translate(_QUOTE_MARKS))
    return re.sub(r"\n(?: ?\n){2,}", "\n\n", text)


def confidence_violations(text: str, stated: StatedLevels, label: str | None) -> list[str]:
    """Each confidence `text` (emphasis removed) states that is not the recorded one: a level
    right after a verdict name with nothing after it (`AUTHENTIC (high)`), or tied to the word
    "confidence" (`with high confidence`, `confidence: high`), read beside a name in its own clause
    (the nearest before it, else the first after it), else in its sentence likewise. After "the
    rules give" it is the rules' own, also where the agent's verdict has the same name. Levels of
    anything else ("a high wall") are not read; a level said of somebody else's confidence is, a
    stated cost."""
    text = _bare(text)
    names = _name_pattern(label)
    beside = re.compile(
        rf"(?i){names}(?:\s*(?:[(,:=|/\u2013\u2014-]\s*)+|[ ]+){_LEVEL}{_LEVEL_ENDS}"
    )
    other_is_rules = re.compile(
        rf"(?i){names}\s*(?:\([^()\n]*\)\s*)?(?:is|was)\s+(?:also\s+)?{_NAMED_NEXT}$"
    )
    second = re.compile(
        rf"(?i){names}(?:\s*[(,:=|\u2013\u2014-]\s*|[ ]+){_ANY_LEVEL}{_TO_LEVEL}"
        rf"{_LEVEL}{_LEVEL_ENDS}"
    )
    found: set[str] = set()

    def check(match: re.Match[str], allowed: frozenset[str]) -> None:
        level = match["level"].lower()
        if level not in allowed:
            found.add(f'"{" ".join(match[0].split())}" (confidence {level})')

    def allowed_at(name: str, at: int) -> frozenset[str]:
        """The levels of the verdict `name` that stands at `at`."""
        said = text[max(0, at - _DENIED_CHARS) : at]
        if other_is_rules.search(said):  # "Y is the rules' verdict, X is mine"
            return stated.beside(_named(name, label))
        if _RULES_GIVE_IT.search(said) or _IS_THE_RULES.match(text, at + len(name)):
            return stated.rules
        return stated.beside(_named(name, label))

    for match in (*beside.finditer(text), *second.finditer(text)):
        check(match, allowed_at(match["name"], match.start()))
    for match in _RULES_LEVEL.finditer(text):
        check(match, stated.rules)
    for match in (m for form in _CONFIDENCE for m in form.finditer(text)):
        said = text[max(0, match.start() - _DENIED_CHARS) : match.start()]
        if _RULES_OWN.search(said) or _RULES_GIVE_IT.search(said):
            check(match, stated.rules)
            continue
        if stated.agent is not None and _MY_OWN.search(said):
            check(match, stated.agent)
            continue
        start = max((m.end() for m in _SENTENCE.finditer(text, 0, match.start())), default=0)
        ends = _SENTENCE.search(text, match.end())
        end = ends.start() if ends else len(text)
        cuts = [m.end() for m in _CLAUSE.finditer(text, start, match.start())]
        cut = _CLAUSE.search(text, match.end(), end)
        clause = max(cuts, default=start), cut.start() if cut else end
        near = None
        for left, right in (clause, (start, end)):
            before = list(re.compile(f"(?i){names}").finditer(text, left, match.start()))
            after = re.compile(f"(?i){names}").search(text, match.end(), right)
            near = before[-1] if before else after
            if near is not None:
                break
        check(
            match, stated.beside(None) if near is None else allowed_at(near["name"], near.start())
        )
    return sorted(found)


# "SUPPORTED for C1" is a claim's status, not the rules' verdict; "for C1 and the text" is both.
_OF_A_CLAIM = re.compile(
    r"(?i)\s+(?:only\s+)?(?:for|to|on)\s+(?:(?:(?:claims?|both)\s+)*C[0-9]+|the\s+\w+\s+claims?\b)"
    r"(?!\s*,?\s*and\s+(?:for\s+|to\s+)?the\s+(?:whole\s+)?(?:text|post))"
)


# "The board found a manipulated copy": small letters said of a thing on the same line, after a
# word that is not "give" or "verdict".
_FOUND = re.compile(r"(?i)\b(?:says?|said|finds?|found)\b")
_OF_A_THING = re.compile(
    r" +(?:claims?|cop(?:y|ies)|pictures?|photos?|images?|videos?|versions?|pages?)\b"
)


def rules_line_violations(
    text: str, rules: str, label: str | None, values: Sequence[str]
) -> list[str]:
    """The places where `text` (emphasis removed) gives the rules a verdict that is not theirs
    (`rules`): "the rules give X", "the rules' verdict is X", "the rules' verdict, X, rests on", "X
    is the board's verdict" (M10-05, for an open run, where the agent's own verdict is an allowed
    name). X is one of the run's `values`, in any case, spelled out or in quotes, or the new
    `label`; in a claims run also "true" and "false". A status given for a claim ("the rules give
    SUPPORTED for C1") is not read as the verdict. A closed list of forms: a paraphrase passes."""
    text = _bare(text)
    names = _name_pattern(label)
    found: set[str] = set()
    for pattern in (
        rf"(?:the\s+)?(?:{_RULES_SAY}){_RULES_GAP}{names}",
        rf"{_NAMED_NEXT}{names}(?=\s*(?:\([^()\n]*\)\s*)?(?:[,.;:!\n]|$))",
        rf"{names}\s*(?:\(\s*{_RULES_VERDICT}\s*\)|(?:is|was)\s+(?:also\s+)?{_RULES_VERDICT})",
    ):
        for match in re.finditer(f"(?i){pattern}", text):
            name = _named(match["name"], label)
            if name in CLAIM_STATUSES and _OF_A_CLAIM.match(text, match.end()):
                continue
            thing = match["name"].islower() and _OF_A_THING.match(text, match.end())
            if thing and _FOUND.search(match[0]):
                continue
            if name != rules and (name in values or name == label):
                found.add(f'"{" ".join(match[0].split())}" (rules {name})')
    if "SUPPORTED" in values:
        words = {"true": "SUPPORTED", "false": "CONTRADICTED"}
        said = rf"(?i)(?:{_RULES_SAY}){_RULES_GAP}(true|false)(?=\s*(?:$|[.,;:()!]))"
        for match in re.finditer(said, text):
            if words[match[1].lower()] != rules:
                found.add(f'"{" ".join(match[0].split())}" (rules {words[match[1].lower()]})')
    return sorted(found)


def stated_rule(violation: str) -> str | None:
    """The rule a `confidence_violations` or `rules_line_violations` entry breaks, in words; None
    for another entry."""
    match = re.search(r" \((confidence|rules) (\w+)\)$", violation)
    if match is None:
        return None
    if match[1] == "confidence":
        return (
            f"a stated confidence ({match[2]}) that is not the recorded one: the board's, or in "
            "an open run yours or the rules', each beside its own verdict"
        )
    return f"the rules or the board are said to give {match[2]}, which is not the rules' verdict"


def label_conflict(label: str, nearest: str, terms: VerdictTerms) -> str | None:
    """The part of a new label that names a verdict it may not (ADR-0038 section 6), or None. A
    label's words are its parts between separators (a digit is one too). Refused are a run of them
    that spells a verdict or claim-status name of either mode other than `nearest`
    (`AI_GENERATED_IMAGE`), a label that is such a name or an integrity name but for its separators
    (`SUPPORTED_`), and a single word of the wording lists (`NOT`). A label without a conflict names
    no other verdict; it may still be a bad description."""
    parts = [part for part in label.split("_") if part]
    names = {name.replace("_", ""): name for name in (*VERDICTS, *CLAIM_STATUSES)}
    if "".join(re.findall(r"[A-Z]+", label)) in {*names, "AUTHENTICCAPTURE", "CONFLICT", "UNKNOWN"}:
        return label
    if len(parts) == 1:
        phrases = [p for table in (terms.phrases, terms.claims) for v in table.values() for p in v]
        words = {
            word
            for phrase in phrases
            for word in re.findall(r"[a-z0-9]+", f"{phrase} {phrase.replace(chr(39), '')}")
        }
        return label if parts[0].rstrip("0123456789").lower() in words else None
    parts = re.findall(r"[A-Z]+", label)  # a digit hides no name: `MANIPULATED1_SCENE`
    for start in range(len(parts)):
        for end in range(len(parts), start, -1):
            name = names.get("".join(parts[start:end]))
            if name is not None and name != nearest:
                return "_".join(parts[start:end])
    return None


def without_label(text: str, label: str | None) -> str:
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
    stated: StatedLevels | None = None,
) -> list[str]:
    """The words of `text` that name another verdict or claim status than the board's
    (ADR-0027 section 3), on the text as a reader sees it (`seen_text`, NFKC, Markdown emphasis
    marks removed):

    - a canonical verdict name other than the board's, case-sensitive as a whole token, and any
      verdict name after the word "verdict" in any case ("Verdict: Authentic");
    - `SUPPORTED`, `CONTRADICTED` or `UNVERIFIED` tied to a claim ID in the same sentence
      (`C1 is SUPPORTED`, at most `TIE_CHARS` characters before the word) that is not the
      status of every claim it is tied to (`_tied_claims`); untied, `UNVERIFIED` other than the
      verdict, `SUPPORTED`/`CONTRADICTED` that no claim has (the phrases of `UNVERIFIED` follow
      the same rule);
    - a phrase of another verdict's list (whole phrase on `normalize_text`), unless the board's
      verdict lists it too or the match lies inside a longer phrase of the board's own verdict
      ("not out of context" under `AUTHENTIC`). Each negation is listed under the verdict it
      states, so a draft cannot deny the board's verdict; a negated phrase of another verdict
      is refused too (stated cost);
    - in a strict run, a denial of the board's own verdict name (`not OUT_OF_CONTEXT`,
      `DENIED_NAME`: up to five words between) or of its words ("isn't out of context"), M10-05;
    - with `stated`, a confidence other than the recorded one (`confidence_violations`).

    In an open run (ADR-0035 section 5, M8-03) `also` is the second allowed verdict (`verdict`
    the agent's nearest, `also` the rules' verdict), `label` the agent's new label (never
    checked), and claim-status names are not checked (`_status_allowed`); an untied
    `UNVERIFIED` still reads as a verdict, and the rules may be given no verdict but their own
    (`rules_line_violations`). Without them the check is the strict one above.

    Sorted and unique; empty when the text passes. A pass says the words match the verdict,
    not that the text is right: a closed word list, not a judgement of the text."""
    allowed = frozenset({verdict} if also is None else {verdict, also})
    check_statuses = also is None and label is None
    found: set[str] = set()

    def shown(words: str) -> str:
        """As a reader sees it, `* ` read as the list marker `- ` is; fullwidth letters too."""
        marked = STAR_ITEM.sub(r"\1-", seen_text(words))
        return unicodedata.normalize("NFKC", EMPHASIS.sub("", marked))

    whole = EMPHASIS_UNDERSCORE.sub("", shown(text))
    if stated is not None:
        found.update(confidence_violations(whole, stated, label))
    if also is not None:
        found.update(rules_line_violations(whole, also, label, VERDICTS))
    visible = shown(without_label(text, label))
    names = EMPHASIS_UNDERSCORE.sub("", visible)
    for name in _NAMES:
        for match in re.finditer(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])", names):
            if name in CLAIM_STATUSES:
                if not _status_allowed(
                    name, names, match.start(), allowed, statuses, check_statuses
                ):
                    found.add(name)
                    continue
            elif name not in allowed:
                found.add(name)
                continue
            if check_statuses and name == verdict and denied(names[: match.start()]):
                found.add(f'"not {name}" ({name})')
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
    if check_statuses:
        blocks = "\n".join(
            normalize_text(line)
            for block in BLOCK_BREAK.split(visible.replace("_", ""))
            for line in (*_HEADING_LINE.findall(block), _HEADING_LINE.sub("", block))
        )
        for match in re.finditer(rf"{_DENIES}(?:{_OWN_WORDS[verdict]})\b", blocks):
            listed = (p for v in VERDICTS if v != verdict for p in terms.phrases[v])
            if not any(phrase in match[0] for phrase in listed):  # else refused as that phrase
                found.add(f'"{match[0]}" ({verdict})')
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
    stated = stated_rule(violation)
    if stated is not None:
        return stated
    if violation in CLAIM_STATUSES:
        return (
            f"{violation} names a claim status the claim does not have (tied to a claim ID in "
            "its sentence; every claim it is said of), or, without a claim ID, no claim's status "
            "or not the verdict"
        )
    if violation in VERDICTS:
        return "a verdict name other than the board's verdict"
    quoted, _, named = violation.rpartition(" (")
    named = named.rstrip(")")
    if quoted.strip('"').casefold().startswith("verdict"):
        return f"the word verdict followed by another verdict ({named})"
    if re.match(rf'"{_DENIES}', quoted) and re.search(
        rf"{_OWN_WORDS.get(named, named)}|{named}", quoted
    ):
        return f"a denial of the board's own {named}"
    return (
        f"a phrase listed for {named} in data/report-verdict-terms.json (a negation of it is "
        "refused too)"
    )


def wording_findings_of(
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
    stated: StatedLevels | None = None,
) -> list[WordingFinding]:
    """The `wording_violations` of `prepare(raw)` (the text as the report shows it), each with
    the first line of `raw` that shows it when that line is checked alone (`prepare` applied
    to it) and the rule it breaks. Empty when the text passes. The line helps the agent find
    the words; the check itself is `wording_violations` on the whole text."""

    def check(text: str) -> list[str]:
        return wording_violations(
            text, verdict, statuses, terms, also=also, label=label, stated=stated
        )

    return wording_findings_of(raw, prepare, check, _rule_of)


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
# In place of the `SUPPORTED`, `medium` sentence where one office's record supports a claim alone
# (EVIDENCE-RULES 11.6, M11-01).
CLAIMS_OFFICE_SENTENCE = (
    "Every claim is supported by the rules, with a likelihood ratio of at least 10 for the weakest "
    "claim (medium confidence): by evidence from at least two independent origins or, where the "
    "list of claims says so, by the record of a statistics office that publishes the figure."
)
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
    "private": "a statement about a private person; its words are not repeated here",
    "other": "other",
}


def claims_verdict_sentence(
    verdict: ClaimsVerdict, confidence: Confidence, *, office_alone: bool = False
) -> str:
    """The template sentence of a claims-mode verdict; KeyError for a pair the rules never give.
    `office_alone`: a claim rests on one statistics office's record alone (M11-01), so the sentence
    does not say that each has two origins."""
    if office_alone and verdict == "SUPPORTED":
        return CLAIMS_OFFICE_SENTENCE
    return CLAIMS_VERDICT_SENTENCES[(verdict, confidence)]


# Added where a claim lacks its second origin and has one (M10-05): some figures have one source.
ONE_OFFICE_LINE = (
    "If only one office can have this figure, no second source exists, and UNVERIFIED is the "
    "right status under the rules."
)

# For a claim that only a statistics office's own record supports by the rules (11.6, M11-01): the
# first where nothing else counted supports it, the second where other evidence does, too little.
OFFICE_RECORD_LINE = (
    "{claim} rests on one source, the statistics office that publishes the figure ({items}): "
    "nobody else confirmed it in this run."
)
OFFICE_NEEDED_LINE = (
    "{claim} rests on a statistics office's own record of the figure ({items}): without "
    "it, the evidence of this run is not enough."
)


def office_record_line(claim: str, items: Sequence[str], *, sole: bool) -> str:
    """The line of a claim that only the office path supports (`ClaimsCounts.office_alone`)."""
    line = OFFICE_RECORD_LINE if sole else OFFICE_NEEDED_LINE
    return line.format(claim=claim, items=", ".join(items))


# Why a claim is `UNVERIFIED`, for the strict answer, by the first condition of 11.6 that fails and
# the side its evidence leans to (`board_rules_claims.Undecided`, M11-05). No line is a finding.
UNDECIDED_LINES: dict[tuple[UndecidedReason, Direction], str] = {
    ("unknown_tags", "supports"): (
        "{claim} is UNVERIFIED: the tools could not compute what a file of this run counts for, "
        "and the rules decide nothing until that is fixed."
    ),
    ("no_source", "supports"): (
        "{claim} is UNVERIFIED: the rules count no source for it or against it."
    ),
    ("no_source", "contradicts"): (
        "{claim} is UNVERIFIED: the rules count no source for it or against it."
    ),
    ("weight", "supports"): (
        "{claim} is UNVERIFIED: the evidence for it, less what speaks against it, has too little "
        "weight."
    ),
    ("weight", "contradicts"): (
        "{claim} is UNVERIFIED: the evidence against it, less what speaks for it, has too little "
        "weight."
    ),
    ("one_source", "supports"): (
        "{claim} is UNVERIFIED: only one independent source supports it, and the rules need two."
    ),
    ("one_source", "contradicts"): (
        "{claim} is UNVERIFIED: only one independent source contradicts it, and the rules need two."
    ),
    ("no_comparison", "supports"): (
        "{claim} is UNVERIFIED: the pages cited for it have no complete text comparison, which "
        "the rules need to tell copies from independent sources."
    ),
    ("no_comparison", "contradicts"): (
        "{claim} is UNVERIFIED: the pages cited against it have no complete text comparison, which "
        "the rules need to tell copies from independent sources."
    ),
    ("against", "supports"): (
        "{claim} is UNVERIFIED: the evidence for it would be enough, but a source speaks against "
        "it."
    ),
}


# --- the text searches of the run (M10-05) ---
PRIVATE_QUERY = "withheld: it holds words of a statement about a private person"
NO_TEXT_SEARCH = "No text search is recorded."
TEXT_SEARCHES_LINE = (
    "Listed are the latest records of search.py and of factcheck.py's searches by text; searches "
    "outside the scripts are not seen here. A links record holds addresses of search pages, not "
    "results. What a search did not find proves nothing."
)
TEXT_SEARCHES_UNSEEN = "Searches outside the scripts are not seen here."


# A note that lacks only the text comparison (`board_rules_claims.comparison_gap`, always the last
# need listed): the sources are there, so its hint is not to find others.
_COMPARISON = "(?:a text comparison|text comparisons) "
_COMPARE_FOR = f"SUPPORTED needs {_COMPARISON}"
_COMPARE_AGAINST = f"SUPPORTED needs .*; CONTRADICTED needs {_COMPARISON}"
_OFFICE_SCORE = "SUPPORTED(?: needs|:) .* for a statistics office's own record "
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
        rf"(?!{_COMPARISON}|.* for a statistics office's own record )",
        "Quote pages of two independent sources that state the claim (fetch.py, then textmatch.py "
        "over every fetch output); copies of one report, the text's own source and sites on a "
        "network list do not count.",
    ),
    (
        r"^missing: no verdict's conditions are met$",
        "No verdict's conditions are met by the cited evidence.",
    ),
    (
        rf"^(?:missing|open): .*{_OFFICE_SCORE}",
        "If the office's page gives the claim's figure for the same period, unit, place and "
        "definition, cite it at the strength of a record (10); otherwise a second independent "
        "source is needed.",
    ),
    (
        rf"^open: C[1-9][0-9]* \([a-z]+\) is UNVERIFIED: (?:{_COMPARE_FOR}|{_COMPARE_AGAINST})",
        _COMPARE_HINT,
    ),
    (
        r"^open: C[1-9][0-9]* \([a-z]+\) is UNVERIFIED: "
        rf"(?!{_COMPARE_FOR}|{_COMPARE_AGAINST}|{_OFFICE_SCORE})",
        "Two independent sources that state the claim, or that deny it, or a listed "
        "fact-checker's review of it would settle it.",
    ),
)
_CLAIMS_HINT_RES = tuple((re.compile(p), hint) for p, hint in CLAIMS_MISSING_HINTS)


def claims_hint(note: str) -> str | None:
    """The fixed hint of what would settle a claims-mode `missing:` or `open:` note, or None for a
    form the table does not know. It says what to look for, not that it exists."""
    return next((hint for pattern, hint in _CLAIMS_HINT_RES if pattern.search(note)), None)


GROUP_SHOWN = 5  # origins of a group a line names before "and <n> more"


def network_lines(
    source: NetworkSource,
    project_lists: frozenset[str],
    *,
    shared: bool = False,
    publisher: str | None = None,
    through: Sequence[str] = (),
) -> list[str]:
    """Who places the item's site in the network, one sentence per kind of list (ADR-0036 section
    4 rule 1): a published list by its name, an entry of the project's own list
    (`project_lists`, the names of those) by the publishers of the reports it cites. The words
    are the lists' and the publishers'; the skill adds none about the site. `shared`: the item's
    own site is not the listed one (a merge joins their pages), and the line says so first, with
    the `publisher` whose domains are part of that (M10-01). `through`: the origins of the item's
    group when its own page is joined to the listed one through others only; the line then names
    the group and not the listed site, which the item's page need not resemble (M10-05)."""
    published = [name for name in source.lists if name not in project_lists]
    publishers = list(dict.fromkeys(c.publisher for c in source.cited))
    also = f"; {publisher}" if publisher is not None else ""
    if shared and through:
        shown = [origin.removeprefix("domain:") for origin in through[:GROUP_SHOWN]]
        more = f" and {len(through) - len(shown)} more" if len(through) > len(shown) else ""
        head = (
            f"{source.evidence}: its page counts as one source with a page of a listed site, "
            f"through other pages of its group ({', '.join(shown)}{more}{also}); that site is"
        )
    elif shared:
        head = (
            f"{source.evidence}: its page counts as one source with a page of {source.domain} "
            f"(near-identical texts or a recorded merge{also}); {source.domain} is"
        )
    else:
        head = f"{source.evidence}: {source.domain} is"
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
    publisher: str | None = None,
    publisher_alone: bool = False,
) -> str:
    """Why an item taken out by its origin (11.5) counts for nothing, in plain words. For a listed
    network it names no site: the report's section on network lists says who lists it
    (`attributed`). `shared`: the item's own site is not the listed one, or not the input's; only
    a merge joins its page to one, and the line says that instead. `publisher`: who publishes
    the sites that are part of the reason (M10-01), the whole one when `publisher_alone`."""
    if reason == "network":
        where = "see the sources on network lists above" if attributed else f"origin {origin}"
        if shared:
            also = f"; {publisher}" if publisher is not None else ""
            return (
                f"{eid} was not counted: its page counts as one source with a page of a site on a "
                f"network list, by near-identical texts or a recorded merge{also} ({where}). Its "
                "own site is not the listed one. The item adds no weight and decides nothing, for "
                "or against a claim."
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
    if publisher is not None and publisher_alone:
        return (
            f"{eid} was not counted: its site and the checked text's are one publisher's "
            f"({publisher}), so it cannot support the text's own claims. It adds no weight."
        )
    if shared:
        also = f"; {publisher}" if publisher is not None else ""
        return (
            f"{eid} was not counted: its page counts as one source with the checked text or its "
            "site (near-identical texts or a recorded merge, directly or through other pages"
            f"{also}), "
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

PUBLISHER_SHORT = "its publisher is the checked text's own"
UNLISTED_SHORT = "its origin on the board is a network"
SHARED_SHORT: dict[str, str] = {
    "network": "its page counts as one source with a listed site's",
    "input_origin": "its page counts as one source with the checked text or its site",
}
