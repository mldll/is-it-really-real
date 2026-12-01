"""Declarations and predicate for `irr.firstseen/1` (ADR-0015 section 3, ADR-0016 sections
2-5; M3-04, M3-06).

A firstseen record dates the candidates of a match record, so `computed` items cite it with
family `firstseen`. It counts in the `irr.match/1` group: one candidate cited through its match
record and its firstseen record is one measurement (B-065). Origin resolver: a candidate at
`/result/candidates/<i>`, or the earliest copy at `/result/earliest`, has the origin of its row
(`gates.match.row_origin`: its page's domain with a non-null `page_origin_basis`, else the
picture's own host; ADR-0023 sections 2.1 and 2.3); any other pointer resolves to None, so an
item citing it there is refused.

Predicate (ADR-0016 section 3, ADR-0023 section 3, EVIDENCE-RULES section 7), on a record whose
`rules_sha256` is that of the installed statement rules (`data/ai-statements.json`,
`data/attribution-rules.json`; another value gives no tags, and a skill update under a run is
then `GATES_CHANGED`):

- no tag from a candidate, or an earliest copy, whose match row is `near_threshold` (B-106,
  ADR-0023 section 4.3 as amended on 2026-11-12: another OpenCV build can decide its class
  otherwise); such a candidate still withholds the tags below that other candidates withhold;
- at `/result/candidates/<i>`: `NEAR_DUP` for a near-duplicate class; `EARLIER_COPY` for such a
  candidate whose `archived_at` is before the target time claim's `start` minus 24 hours (only
  a time claim with a value: any other target gets none, B-043); `LOCAL_EDIT` for an `edited`
  candidate with an `archived_at`, no `page_image_index` and no `named_by` (a page picture, or a
  picture a review page's ClaimReview names, is often a stamped social card or a fact-checker's
  stamped copy, B-139, B-224) and not `overlay` (a border overlay is a publisher's mark, ADR-0030
  section 1; `match.py` classes it `near_duplicate`, so it is a copy here) when no
  near-duplicate candidate of the record was archived at the same time or earlier (a
  same-second tie has no order, B-138 c) and none is `unavailable` (a failed lookup is not "no
  capture"; ADR-0018, B-102);
- at `/result/earliest`: `ORIGIN_AI` when the earliest copy has AI statements and no
  whole-subject candidate is `unavailable` (its date is unknown, so it may be the earliest copy:
  an archive outage never eases an AI verdict, ADR-0030 section 10), else
  `ORIGIN_TRACED` when it has attributions, a fetched page with `page_origin_basis` `engine`
  or `listed` (never from a page-less copy, one whose page may not stand for it, or one that
  only shares the page's registrable domain, whatever the picture's own metadata credits;
  ADR-0023, B-096, B-112; ADR-0025 section 6, B-163), it is not `mirrored` (B-137), the record's
  subject is not a video (no candidate carries a `keyframe`, or a `sampled_from`, ADR-0030
  section 4: a still's credit does not name who published the video, B-127), no `edited`
  candidate or overlay row (`overlay: true`, ADR-0030 section 11) was archived at the same
  time as the earliest copy or earlier (B-138 b), and no `edited` candidate, overlay row or
  whole-subject candidate is `unavailable` (its date could withhold the tag or name another
  earliest copy, B-138 a). A tie
  between different copies leaves no earliest copy (ADR-0018, B-101); URLs are compared for ties
  as `firstseen_model.tie_url` spells them (B-107). Such a tie among which one copy carries an
  AI statement shows `NEAR_LIMIT_HOLD` at `/result/earliest` (ADR-0025 amendment A3, B-192), as
  does a whole-subject candidate with an AI statement whose lookup failed (amendment A5, B-195),
  and an earliest copy with an AI statement while a whole-subject candidate's lookup failed (the
  `ORIGIN_AI` withheld by ADR-0030 section 10). Where a failed lookup withholds, or may
  withhold, `ORIGIN_TRACED`, the record shows `TRACED_HOLD` on the capture side (ADR-0030
  section 13, `_traced_held`): at `/result/earliest` when only B-138 a's failed-lookup clause
  withholds the earliest copy's `ORIGIN_TRACED`, and at `/result/earliest` and the candidate's
  own row when a credited whole-subject candidate's lookup failed.

Whether the record covers the whole run (B-099) and whether it shows a copy older than a time
claim (B-100) are board rules over the run, not predicates (`board_timeline`, I9).

Any other pointer gives none. A record that does not validate is a predicate error (ADR-0012).
A tag says what the archive and the copies' own statements show, not who made the picture.
"""

import hashlib
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from irr_common.board_gates import (
    GateContext,
    GateTag,
    register_families,
    register_gate,
    register_origin_hint,
    register_origin_resolver,
    thaw,
)
from irr_common.board_model import TimeValue
from irr_common.fetch_model import lends_credit
from irr_common.firstseen_model import (
    EARLIER_COPY_MARGIN,
    FirstseenResult,
    TimelineCandidate,
    flagged_copy,
    may_be_earliest,
    tie_url,
)
from irr_common.gates.match import row_origin
from irr_common.match_model import NEAR_DUP_CLASSES
from irr_common.origin import domain_origin

SCHEMA = "irr.firstseen/1"
GROUP = "irr.match/1"
# fetch.py records the sha256 of these files, concatenated in this order (`fetch.RULE_FILES`).
DATA_DIR = Path(__file__).resolve().parents[3] / "data"
RULE_FILES = ("ai-statements.json", "attribution-rules.json")
_POINTER = re.compile(r"^/result/(?:candidates/(?:0|[1-9][0-9]*)|earliest)$")
_CANDIDATE = re.compile(r"^/result/candidates/(0|[1-9][0-9]*)$")


@cache
def _rules_sha256(stamps: tuple[tuple[str, int, int], ...]) -> str:
    return hashlib.sha256(b"".join(Path(path).read_bytes() for path, _, _ in stamps)).hexdigest()


def installed_rules_sha256() -> str:
    """sha256 of the installed statement rule files, as `fetch.py` records it in
    `rules_sha256`. A missing file is a broken install (RuntimeError; a predicate error)."""
    try:
        stamps = tuple(
            (str(DATA_DIR / name), (DATA_DIR / name).stat().st_mtime_ns,
             (DATA_DIR / name).stat().st_size)
            for name in RULE_FILES
        )  # fmt: skip
        return _rules_sha256(stamps)
    except OSError as err:
        raise RuntimeError(f"broken skill install: {DATA_DIR}: {err}") from err


def page_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """The origin of the candidate (or earliest copy) at `pointer` (`row_origin`), or None."""
    if pointer is None or not _POINTER.fullmatch(pointer) or not isinstance(target, Mapping):
        return None
    return row_origin(target)


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _candidate_tags(
    result: FirstseenResult, candidate: TimelineCandidate, claim: object
) -> frozenset[GateTag]:
    tags: set[GateTag] = set()
    if candidate.near_threshold:  # B-106: no tag from a class another build can decide otherwise
        return frozenset()
    if candidate.cls in NEAR_DUP_CLASSES:
        tags.add(GateTag.NEAR_DUP)
        if (
            isinstance(claim, TimeValue)
            and candidate.archived_at is not None
            # Written as a difference: `start - 24 h` overflows for a claim in year 1.
            and claim.start - _utc(candidate.archived_at) > EARLIER_COPY_MARGIN
        ):
            tags.add(GateTag.EARLIER_COPY)
    elif (
        candidate.page_image_index is None  # B-139: a page picture gives no LOCAL_EDIT
        and candidate.named_by is None  # B-224: nor does a picture a review's markup names
        and not candidate.overlay  # ADR-0030 section 1: a border overlay is no edit
        and _shows_later_edit(result, candidate)
        and not any(_copy_like(c) and c.archive_status == "unavailable" for c in result.candidates)
    ):
        tags.add(GateTag.LOCAL_EDIT)
    return frozenset(tags)


def _shows_later_edit(result: FirstseenResult, candidate: TimelineCandidate) -> bool:
    """`candidate` is an edited variant archived strictly before every near-duplicate copy of
    the record that has an `archived_at` (a copy archived in the same second withholds it,
    B-138 c): the record says the subject is the later, edited picture."""
    if candidate.cls != "edited" or candidate.archived_at is None:
        return False
    edited_at = _utc(candidate.archived_at)
    return not any(
        _copy_like(c) and c.archived_at is not None and _utc(c.archived_at) <= edited_at
        for c in result.candidates
    )


def _whole(c: TimelineCandidate) -> bool:
    """A candidate that could be the earliest copy (`firstseen_model.may_be_earliest`)."""
    return may_be_earliest(c)


def _copy_like(c: TimelineCandidate) -> bool:
    """A near-duplicate-class candidate, or a flagged `different` or `edited` row (it withholds
    as a copy, M4-14, ADR-0032 Q8: `flagged_copy`)."""
    return c.cls in NEAR_DUP_CLASSES or flagged_copy(c)


def _edited_or_overlay(c: TimelineCandidate) -> bool:
    """An `edited` candidate, or a border overlay row (`overlay: true`, classed
    `near_duplicate`): ADR-0030 section 11 (1) keeps the overlay row withholding
    `ORIGIN_TRACED` as it did while classed `edited`. It does not make the row an edit
    anywhere else (it still never gives `LOCAL_EDIT`). It reads the flag whatever the class, so a
    hand-written whole-subject row with the flag withholds too (the safe side)."""
    return c.cls == "edited" or c.overlay is True


def _withholds_origin_traced(result: FirstseenResult, earliest_at: str) -> bool:
    """ADR-0023 sections 3.2, 3.3 and 3.9: a known order or a video withholds the tag
    (`_order_withholds`), or a failed lookup does (`_outage_withholds`, B-138 a)."""
    return _order_withholds(result, earliest_at) or _outage_withholds(result)


def _order_withholds(result: FirstseenResult, earliest_at: str) -> bool:
    """An `edited` candidate or an overlay row (ADR-0030 section 11) archived no later than the
    earliest copy (B-138 b), or a video subject (a candidate with a `keyframe`, B-127, or with a
    frame sampled near one, `sampled_from`: ADR-0030 section 4). No failed lookup is needed."""
    first = _utc(earliest_at)
    return _video(result) or any(
        _edited_or_overlay(c) and c.archived_at is not None and _utc(c.archived_at) <= first
        for c in result.candidates
    )


def _outage_withholds(result: FirstseenResult) -> bool:
    """B-138 a: an `edited` candidate, an overlay row or a whole-subject candidate whose lookup
    failed: its date could withhold `ORIGIN_TRACED` or name another earliest copy."""
    return any(
        (_edited_or_overlay(c) or _whole(c)) and c.archive_status == "unavailable"
        for c in result.candidates
    )


def _video(result: FirstseenResult) -> bool:
    """The record's subject is a video (a candidate matched a keyframe or a frame near one)."""
    return any(c.keyframe is not None or c.sampled_from is not None for c in result.candidates)


def _could_trace(result: FirstseenResult, c: TimelineCandidate) -> bool:
    """`c` would give `ORIGIN_TRACED` as the earliest copy apart from the conditions its date
    decides (ADR-0030 section 13, placement 2): a credit, a fetched page with basis `engine` or
    `listed`, no AI statement, not `mirrored`, not flagged, and no video subject."""
    return (
        bool(c.attributions)
        and c.page_url is not None
        and lends_credit(c.page_origin_basis)
        and c.mirrored is not True
        and not c.ai_statements
        and not c.near_threshold
        and not _video(result)
    )


def _failed_credited(result: FirstseenResult, c: TimelineCandidate) -> bool:
    """A whole-subject candidate whose lookup failed and that could give `ORIGIN_TRACED` as the
    earliest copy (`_could_trace`): its date is unknown, so it may be the first publication."""
    return _whole(c) and c.archive_status == "unavailable" and _could_trace(result, c)


def _traced_held(result: FirstseenResult, candidate: TimelineCandidate | None) -> bool:
    """ADR-0030 section 13 (B-250): whether this item shows `TRACED_HOLD`, the capture-side hold
    of an `ORIGIN_TRACED` that a failed archive lookup withholds or may withhold.

    - at a candidate (`candidate` given): the candidate is a failed credited whole-subject copy
      (`_failed_credited`, placement 2), so a lone such copy can be cited though no earliest copy
      exists;
    - at `/result/earliest` (`candidate` None): any such candidate exists (placement 2), or the
      earliest copy meets every `ORIGIN_TRACED` condition and only the failed-lookup clause of
      B-138 a withholds it (placement 1).

    The conflict check reads it, on cited items only, on the capture side with the pairs of
    `ORIGIN_TRACED` and against `NEAR_LIMIT_HOLD`, so an outage never removes the capture side of
    a conflict (I14e). It decides no verdict, satisfies no gate and adds no origin: it does not
    mean the picture is a person's capture, only that this run cannot rule a credited first
    publication out."""
    if candidate is not None:
        return _failed_credited(result, candidate)
    if any(_failed_credited(result, c) for c in result.candidates):
        return True
    earliest = result.earliest
    return (
        earliest is not None
        and not earliest.near_threshold
        and not earliest.ai_statements
        and bool(earliest.attributions)
        and earliest.page_url is not None
        and lends_credit(earliest.page_origin_basis)
        and earliest.mirrored is not True
        and not _order_withholds(result, earliest.archived_at)
        and _outage_withholds(result)
    )


def _expected_earliest(result: FirstseenResult) -> TimelineCandidate | None:
    """The earliest copy ADR-0016 section 2 defines, recomputed from the record's candidates:
    None when copies that differ tie for it (ADR-0018, B-101; `firstseen.earliest`)."""
    eligible = [c for c in result.candidates if c.archived_at is not None and _whole(c)]
    if not eligible:
        return None
    first = min(eligible, key=lambda c: (c.archived_at or "", int(c.id[1:])))
    tied = [c for c in eligible if c.archived_at == first.archived_at]
    if any(_copy_key(c) != _copy_key(first) for c in tied):
        return None
    return first


def _copy_key(c: TimelineCandidate) -> tuple[object, ...]:
    """What makes two tied candidates different copies (equal: one copy listed twice); URLs as
    `tie_url` spells them (B-107)."""
    return (tie_url(c.page_url), tie_url(c.image_url), c.attributions, c.ai_statements)


def _check_earliest(result: FirstseenResult) -> None:
    """Raise (a predicate error) unless `earliest` is the record's own earliest copy with its
    candidate's URLs and statements: the tags at `/result/earliest` read that field."""
    expected = _expected_earliest(result)
    earliest = result.earliest
    if expected is None or earliest is None:
        if (expected is None) != (earliest is None):
            raise ValueError("the earliest copy does not match the record's candidates")
        return
    if (
        earliest.candidate != expected.id
        or earliest.archived_at != expected.archived_at
        or earliest.page_url != expected.page_url
        or earliest.image_url != expected.image_url
        or earliest.attributions != expected.attributions
        or earliest.ai_statements != expected.ai_statements
        or earliest.page_origin_basis != expected.page_origin_basis
        or earliest.image_final_url != expected.image_final_url
        or earliest.keyframe != expected.keyframe
        or earliest.mirrored != expected.mirrored
        or earliest.page_image_index != expected.page_image_index
        or bool(earliest.near_threshold) != bool(expected.near_threshold)  # B-106 (M4-14 audit)
        or earliest.archive_url_used != expected.archive_url_used  # M6-14
        or earliest.sampled_from != expected.sampled_from  # M6-19
        or earliest.frame_time_s != expected.frame_time_s
    ):
        raise ValueError("the earliest copy does not match the record's candidates")


def _held(result: FirstseenResult, candidate: TimelineCandidate | None) -> bool:
    """Whether this item shows `NEAR_LIMIT_HOLD` (maintainer, 2026-11-13): the record has a
    flagged row and the item is where a withheld conflict tag would be, an `edited` candidate
    (`LOCAL_EDIT`) or the earliest copy of a record with an AI statement on any candidate
    (`ORIGIN_AI`). Deliberately broad: which rows another OpenCV build would class as copies, and
    which of them would then be the earliest or an earlier copy, cannot be told from one build
    (the evidence-auditor found cases two "what if" readings missed). The conflict check reads
    the hold like the withheld tag, and the AI-generated check does not let its origin
    corroborate, so a flagged row never makes a verdict easier to reach."""
    if not any(c.near_threshold for c in result.candidates):
        return False
    if candidate is not None:
        return candidate.cls == "edited"
    return any(c.ai_statements for c in result.candidates)


def firstseen_tags(ctx: GateContext) -> frozenset[GateTag]:
    """The provenance tags of one firstseen object (see the module docstring)."""
    if ctx.pointer is None or not _POINTER.fullmatch(ctx.pointer):
        return frozenset()
    result = FirstseenResult.model_validate(thaw(ctx.document["result"]))
    if result.rules_sha256 != installed_rules_sha256():
        return frozenset()
    found = _CANDIDATE.fullmatch(ctx.pointer)
    if found is not None:
        index = int(found.group(1))
        candidate = TimelineCandidate.model_validate(thaw(ctx.target_object))
        if index >= len(result.candidates) or result.candidates[index] != candidate:
            raise ValueError(f"candidate {index} does not match the record")
        tags = _candidate_tags(result, candidate, ctx.claim_value)
        if GateTag.LOCAL_EDIT not in tags and (
            _held(result, candidate) or _edit_order_unknown(result, candidate)
        ):
            tags |= {GateTag.NEAR_LIMIT_HOLD}
        if _traced_held(result, candidate):  # ADR-0030 section 13
            tags |= {GateTag.TRACED_HOLD}
        return tags
    _check_earliest(result)
    tags = _earliest_tags(result)
    if GateTag.ORIGIN_AI not in tags and (
        _held(result, None) or _tie_holds_ai(result) or _unavailable_holds_ai(result)
    ):
        tags |= {GateTag.NEAR_LIMIT_HOLD}
    if _traced_held(result, None):  # ADR-0030 section 13
        tags |= {GateTag.TRACED_HOLD}
    return tags


def _edit_order_unknown(result: FirstseenResult, candidate: TimelineCandidate) -> bool:
    """ADR-0028 Q6 (B-196): an `edited` row that would give `LOCAL_EDIT` were its order known:
    not a page picture (B-139) nor a picture a review's markup names (B-224), no
    near-duplicate copy dated strictly before it, and its order unknown because its own archive
    lookup failed, a copy was archived in the same second
    (B-138 c), or a copy's lookup failed (B-102). It shows `NEAR_LIMIT_HOLD`, read on the edit
    side of the conflict check, as an AI copy of unknown order does (amendments A3 and A5): an
    archive outage never turns `CONFLICT` into `AUTHENTIC`. An edited row whose lookup found no
    capture (`none`) has a known answer and holds nothing."""
    if (
        candidate.cls != "edited"
        or candidate.page_image_index is not None
        or candidate.named_by is not None
    ):
        return False
    if candidate.archive_status == "unavailable":
        return True
    if candidate.archived_at is None:
        return False
    edited_at = _utc(candidate.archived_at)
    dated = [c for c in result.candidates if _copy_like(c) and c.archived_at is not None]
    if any(_utc(c.archived_at or "") < edited_at for c in dated):
        return False  # a copy is known to be earlier: the edit is the later picture
    return any(_utc(c.archived_at or "") == edited_at for c in dated) or any(
        _copy_like(c) and c.archive_status == "unavailable" for c in result.candidates
    )


def _whole_unavailable(result: FirstseenResult) -> bool:
    """A candidate that could be the earliest copy (`_whole`) and whose archive lookup failed
    (`archive_status: unavailable`, no date): its date is unknown, so it may be the earliest
    copy. An answered lookup (`none`, `digest_mismatch`) is no outage."""
    return any(_whole(c) and c.archive_status == "unavailable" for c in result.candidates)


def _unavailable_holds_ai(result: FirstseenResult) -> bool:
    """A failed archive lookup of a whole-subject candidate (`_whole_unavailable`) where an AI
    statement may name the earliest copy: that candidate carries one (ADR-0025 amendment A5,
    B-195), or the earliest copy does, whose `ORIGIN_AI` the outage withholds (ADR-0030 section
    10: the failed copy may be older, as B-138 a says for `ORIGIN_TRACED`; use case: an agency's
    credited first publication whose lookup failed, and a later repost calling the picture AI).
    The record shows `NEAR_LIMIT_HOLD` at `/result/earliest`, as for a tie: read on the AI side
    of the conflict check, no gate, and no origin for 8.1 step 2, so an outage never makes
    `AI_GENERATED` easier to reach (I14e). It does not mean the picture is AI-generated."""
    if any(
        _whole(c) and c.archive_status == "unavailable" and c.ai_statements
        for c in result.candidates
    ):
        return True
    earliest = result.earliest
    return earliest is not None and bool(earliest.ai_statements) and _whole_unavailable(result)


def _tie_holds_ai(result: FirstseenResult) -> bool:
    """ADR-0025 amendment A3 (B-192): copies that differ tie for the earliest copy (so there is
    none, ADR-0018) and one of them carries an AI statement. The tie withholds `ORIGIN_AI`, so
    the record shows `NEAR_LIMIT_HOLD` at `/result/earliest`, read on the AI side of the
    conflict check: a tie never makes a verdict easier to reach, and never gives one."""
    eligible = [c for c in result.candidates if c.archived_at is not None and _whole(c)]
    if not eligible:
        return False
    first = min(c.archived_at or "" for c in eligible)
    tied = [c for c in eligible if c.archived_at == first]
    differ = any(_copy_key(c) != _copy_key(tied[0]) for c in tied)
    return differ and any(c.ai_statements for c in tied)


def _earliest_tags(result: FirstseenResult) -> frozenset[GateTag]:
    """`ORIGIN_AI` or `ORIGIN_TRACED` at `/result/earliest` (see the module docstring)."""
    earliest = result.earliest
    if earliest is None or earliest.near_threshold:  # B-106, as for the candidates
        return frozenset()
    if earliest.ai_statements:
        if _whole_unavailable(result):  # ADR-0030 section 10: held instead (I14e)
            return frozenset()
        return frozenset({GateTag.ORIGIN_AI})
    if (
        earliest.attributions
        and earliest.page_url is not None
        and lends_credit(earliest.page_origin_basis)  # B-096, B-112, B-163
        and earliest.mirrored is not True  # B-137
        and not _withholds_origin_traced(result, earliest.archived_at)  # B-138 a, b; B-127
    ):
        return frozenset({GateTag.ORIGIN_TRACED})
    return frozenset()


def earliest_hint(document: Mapping[str, Any], pointer: str | None) -> str | None:
    """The hint for a refused citation of `/result/earliest` of a record with no earliest copy
    (ADR-0030 section 13, B-252): each candidate that shows `TRACED_HOLD` at its own row, a
    credited copy whose archive lookup failed and that may be the first publication, so the
    agent cites that row and its capture side counts. None for any other pointer or record, or
    when no row holds. It names rows to cite; it does not say the copy came first."""
    if pointer != "/result/earliest":
        return None
    result = FirstseenResult.model_validate(thaw(document["result"]))
    if result.earliest is not None or result.rules_sha256 != installed_rules_sha256():
        return None
    held = [
        f"{c.id} (/result/candidates/{i})"
        for i, c in enumerate(result.candidates)
        if _traced_held(result, c)
    ]
    if not held:
        return None
    rows = ", ".join(held)
    return (
        "the timeline has no earliest copy; "
        f"{'these rows show' if len(held) > 1 else 'this row shows'} TRACED_HOLD, a credited "
        f"copy whose archive lookup failed and that may be the first publication: cite {rows}"
    )


def statement_origin(row: Mapping[str, Any]) -> str | None:
    """ADR-0032 Q4: the origin of the page an `ORIGIN_AI` statement of a firstseen row was read
    from (`domain:` of the row's `page_url`, the page's final URL after redirects), whatever
    its `page_origin_basis`; None for a row without a page (its statements are the picture's
    own metadata, read from the picture's host: `row_origin`). Used by the AI corroboration of
    8.1 step 2 only; scoring, other gates and `check`'s origin comparison keep `row_origin`."""
    page = row.get("page_url")
    return domain_origin(page) if isinstance(page, str) else None


def hold_rows(result: FirstseenResult, pointer: str) -> list[Mapping[str, Any]]:
    """The rows a `NEAR_LIMIT_HOLD` at `pointer` can stand for (ADR-0032 Q3): the candidate at
    `/result/candidates/<i>`; at `/result/earliest` the earliest copy, or, when there is none
    (a tie, or a whole-subject candidate whose lookup failed), every whole-subject candidate
    carrying an AI statement that ties for the earliest date or whose lookup failed (each may
    be the withheld `ORIGIN_AI`'s copy). Rows as JSON objects (`by_alias`)."""
    found = _CANDIDATE.fullmatch(pointer)
    if found is not None:
        index = int(found.group(1))
        rows = result.candidates[index : index + 1]
        return [c.model_dump(mode="json", by_alias=True) for c in rows]
    if result.earliest is not None:
        return [result.earliest.model_dump(mode="json", by_alias=True)]
    dated = [c.archived_at for c in result.candidates if c.archived_at and _whole(c)]
    first = min(dated) if dated else None
    return [
        c.model_dump(mode="json", by_alias=True)
        for c in result.candidates
        if _whole(c)
        and c.ai_statements
        and (c.archive_status == "unavailable" or (first is not None and c.archived_at == first))
    ]


def hold_origins(result: FirstseenResult, pointer: str) -> frozenset[str]:
    """ADR-0032 Q3: every origin a `NEAR_LIMIT_HOLD` at `pointer` removes from the AI
    corroboration (8.1 step 2): the `row_origin` of each row it can stand for (`hold_rows`)
    and, for a row read from a page, the page's origin (`statement_origin`, Q4). A row URL
    without a registrable domain gives no origin (no item can cite such a row: its origin
    does not resolve). It names sources that may stand for a withheld AI label, not that
    any of them labelled the picture AI-made."""
    origins: set[str | None] = set()
    for row in hold_rows(result, pointer):
        origins.add(row_origin(row))
        origins.add(statement_origin(row))
    return frozenset(o for o in origins if o is not None)


def outage_only(result: FirstseenResult, pointer: str, tag: GateTag) -> bool:
    """ADR-0032 Q7 (b'): whether the hold `tag` (`NEAR_LIMIT_HOLD` or `TRACED_HOLD`) shown at
    `pointer` comes from an archive outage only (a lookup that answered `unavailable`), not
    from a row near a limit, a tie or copies archived in the same second: `TRACED_HOLD` always
    (ADR-0030 section 13); at `/result/earliest` a `NEAR_LIMIT_HOLD` of `_unavailable_holds_ai`
    alone; at a candidate one of `_edit_order_unknown` whose unknown order is a failed lookup.
    Such a hold is lifted when a later timeline on the same match record answers every failed
    lookup of this one (`board_timeline`). True does not mean the hold is lifted, nor that the
    archive holds no earlier copy: only an answered lookup says that."""
    if tag == GateTag.TRACED_HOLD:
        return True
    if tag != GateTag.NEAR_LIMIT_HOLD:
        return False
    found = _CANDIDATE.fullmatch(pointer)
    if found is None:
        return not _held(result, None) and not _tie_holds_ai(result)
    candidate = result.candidates[int(found.group(1))]
    if _held(result, candidate) or candidate.cls != "edited":
        return False
    if candidate.archive_status == "unavailable":
        return True
    if candidate.archived_at is None:  # pragma: no cover - no hold without an order question
        return False
    edited_at = _utc(candidate.archived_at)
    same_second = any(
        _copy_like(c) and c.archived_at is not None and _utc(c.archived_at) == edited_at
        for c in result.candidates
    )
    return not same_second


register_gate(SCHEMA, firstseen_tags)
register_origin_hint(SCHEMA, earliest_hint)
register_families(SCHEMA, ("firstseen",))
register_origin_resolver(SCHEMA, page_origin, group=GROUP)
