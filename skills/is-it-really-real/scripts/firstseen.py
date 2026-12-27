# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "httpcore>=1.0.8",
#     "httpx>=0.28",
#     "pydantic>=2.12.2",
#     "tldextract==5.4.0",
# ]
# ///
"""Date the copies `match.py` found and pick the earliest one (task M3-04; ADR-0016 section 2).

For every candidate of a recorded `irr.match/1` output except `different` and `undecodable`,
the Wayback Machine's CDX server is asked for the earliest status-200 capture of the candidate
image URL whose digest equals the SHA-1 of the fetched bytes (`archived_at`), and for the
earliest capture of its page (`page_first_archived_at`). When the CDX server fails after the
client's retries, the availability API is asked for the page only, and the candidate's image
is `unavailable` (not "no capture"). For a mod_pagespeed image name the original name is looked
up too (`wayback.pagespeed_original`, M6-14): the earliest capture of those bytes under either
name dates the candidate, and `archive_url_used` names the URL it came from. The page's
declared publication date and the credits and AI statements of its page and image fetch items
are carried along. The earliest copy is the
candidate with the smallest `archived_at` among copies that show the whole subject; when copies
that differ (page, image URL or statements) tie for it, there is none (ADR-0018, B-101), while
one copy listed twice keeps its lowest ID; URLs that differ only in `http`/`https` or a default
port are one copy (ADR-0023 section 3.6, B-107).

The summary's line "copies that can decide" (`deciding_copies`, M6-17) is the reverse search's
stop test (`SKILL.md` step 3, ADR-0019 section 9 as amended by ADR-0030 section 9). The stages
after Bing and Google Lens use `--stop-test` (`stop_test`, B-242), which writes and records
nothing, so the run's one recorded timeline is made after the last `match.py` and is the one to
cite. Each recorded timeline keeps its own path (named after its match record's bytes), so a
recorded stage timeline would stay a latest record and its conflict-side tags would count
(EVIDENCE-RULES 8.1 step 1): recording more never hides a conflict, and may leave one that the
last timeline alone would not show. Every timeline of a run is kept (ADR-0032 Q7):
`RunDir.write_output` refuses (exit 4) to replace a recorded timeline, and without `--out` a
re-run on the same match record writes the first free path (`timeline/firstseen-<sha8>-2.json`,
`-3`, ...; `free_path`). A re-run that answers every lookup an older timeline on the same match
record failed lifts that timeline's outage holds; its other tags stay.

Meaning: `archived_at` is when an archive first stored those exact bytes, not when the picture
was taken or first published; the earliest copy is the earliest one in the archive, not
necessarily the original. An empty or undated result does not mean the picture is new.
Requests are spaced one second apart per host; these are documented APIs, so robots.txt (which
`fetch.py` obeys) does not apply.

Example:
    uv run scripts/firstseen.py --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --match match/match-1a2b3c4d.json
"""

import argparse
import base64
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, NamedTuple
from urllib.parse import urlsplit

import irr_common
from irr_common import envelope
from irr_common.board_model import TimeValue
from irr_common.board_store import load_board_snapshot
from irr_common.cli import BadInputError, ExitCode, add_run_arguments, print_summary, run_main
from irr_common.envelope import Envelope, InputRef, read_envelope
from irr_common.fetch_model import (
    FetchItem,
    FetchResult,
    PageDate,
    Statement,
    lends_credit,
    unique_excerpts,
)
from irr_common.firstseen_model import (
    EARLIER_COPY_MARGIN,
    MAX_TIMELINE_CANDIDATES,
    ArchiveStatus,
    Earliest,
    FirstseenResult,
    TimelineCandidate,
    may_be_earliest,
    tie_url,
)
from irr_common.hashing import sha256_file
from irr_common.http import HttpClient, Throttle
from irr_common.match_model import NEAR_DUP_CLASSES, MatchCandidate, MatchResult
from irr_common.outputs import FETCH_SCHEMA, read_ledger, recorded_output
from irr_common.rundir import RunDir
from irr_common.wayback import (
    AVAILABILITY_URL,
    CDX_URL,
    WaybackUnavailableError,
    closest_snapshot,
    earliest_capture,
    pagespeed_original,
)
from pydantic import BaseModel

SCHEMA = "irr.firstseen/1"
TOOL = "firstseen"
MATCH_SCHEMA = "irr.match/1"
DEFAULT_OUT = "timeline/firstseen-{sha8}.json"
UNDATED_CLASSES = frozenset({"different", "undecodable"})
# The page's own publication statements (ADR-0016 section 2); modified dates and the server's
# Last-Modified are not publication dates.
PUBLISHED_SOURCES = frozenset({"jsonld_date_published", "og_published_time", "time_element"})


# --- Inputs ---------------------------------------------------------------------------------


def recorded(run: RunDir, rel: str, schema: str, hint: str) -> tuple[Path, InputRef]:
    """A recorded output of `schema` at run-relative `rel` (exit 2 otherwise)."""
    path = run.resolve_inside(rel)
    canonical = run.relative(path)
    if not path.is_file():
        raise BadInputError(f"{canonical} is missing", hint=hint)
    sha = sha256_file(path)
    if recorded_output(run, canonical, sha, schema) is None:
        raise BadInputError(f"{canonical} is not a recorded {schema} output of this run", hint=hint)
    return path, InputRef(path=canonical, sha256=sha)


def load_match(run: RunDir, rel: str) -> tuple[Envelope[MatchResult], InputRef]:
    hint = "pass the output match.py wrote for this run (its path is in its summary)"
    path, ref = recorded(run, rel, MATCH_SCHEMA, hint)
    doc = read_envelope(path, MatchResult)
    if doc.run_id != run.run_id:
        raise BadInputError(f"{ref.path} is the output of another run", hint=hint)
    return doc, ref


def load_fetches(run: RunDir, match: Envelope[MatchResult]) -> dict[InputRef, FetchResult]:
    """The fetch envelopes the match record names, still as recorded (exit 2 otherwise)."""
    hint = "the match record's fetch outputs changed or are gone; run fetch.py and match.py again"
    names = [c.fetch for c in match.result.candidates]
    names += [  # fetch envelopes among the match inputs (match.py lists every --fetch)
        i for i in match.inputs if recorded_output(run, i.path, i.sha256, FETCH_SCHEMA) is not None
    ]
    fetches: dict[InputRef, FetchResult] = {}
    for ref in names:
        if ref in fetches:
            continue
        path, current = recorded(run, ref.path, FETCH_SCHEMA, hint)
        if current.sha256 != ref.sha256:
            raise BadInputError(f"{ref.path} changed since match.py read it", hint=hint)
        fetches[ref] = read_envelope(path, FetchResult).result
    return fetches


def rules_sha256(fetches: dict[InputRef, FetchResult], used: set[InputRef] | None = None) -> str:
    """The one statement-rules hash of the fetch outputs the candidates come from (`used`;
    all of `fetches` when no candidate does). Outputs that only list pages, which `match.py`
    reads by default since M4-13, give no candidate statements, so their hash is not compared."""
    chosen = [r for ref, r in fetches.items() if not used or ref in used]
    values = sorted({result.rules_sha256 for result in chosen})
    if len(values) != 1:
        raise BadInputError(
            f"the fetch outputs were made with {len(values)} different rule files "
            f"({', '.join(v[:12] for v in values) or 'none'})",
            hint="fetch every candidate with one skill version, then run match.py again",
        )
    return values[0]


@dataclass(frozen=True)
class Joined:
    """A match candidate with its image and page fetch items (same envelope, same candidate)."""

    candidate: MatchCandidate
    image: FetchItem
    page: FetchItem | None


def join(candidate: MatchCandidate, result: FetchResult) -> Joined:
    image = next(
        (
            item
            for item in result.items
            if item.kind == "image"
            and item.body is not None
            and item.body.path == candidate.image.path
            and item.body.sha256 == candidate.image.sha256
        ),
        None,
    )
    if image is None:
        raise BadInputError(
            f"{candidate.id}: {candidate.fetch.path} does not list {candidate.image.path}",
            hint="the match record does not belong to these fetch outputs; run match.py again",
        )
    page = None
    if candidate.candidate is not None:
        page = next(
            (
                item
                for item in result.items
                if item.kind == "page"
                and item.requested_as == "page"  # requested as the candidate's page (B-151)
                and item.outcome == "fetched"
                and item.final_url is not None
                and item.candidate == candidate.candidate
            ),
            None,
        )
    return Joined(candidate, image, page)


def sha1_base32(run: RunDir, joined: Joined) -> str:
    """The CDX digest of the fetched image bytes (verified against the recorded sha256)."""
    ref = joined.candidate.image
    path = run.resolve_inside(ref.path)
    data = path.read_bytes() if path.is_file() else b""
    if hashlib.sha256(data).hexdigest() != ref.sha256:
        raise BadInputError(
            f"fetched image {ref.path} is missing or changed", hint="fetch it again with fetch.py"
        )
    return base64.b32encode(hashlib.sha1(data).digest()).decode("ascii")  # noqa: S324 - CDX


def declared_published(page: FetchItem | None) -> PageDate | None:
    """The page's earliest parsable publication date of its own (never Last-Modified)."""
    if page is None:
        return None
    dated = [d for d in page.dates if d.source in PUBLISHED_SOURCES and d.value is not None]
    return min(dated, key=lambda d: (d.value or "", d.source)) if dated else None


def _statements(*lists: Sequence[Statement]) -> list[Statement]:
    seen: list[Statement] = []
    for statements in lists:
        for statement in statements:
            if statement not in seen:
                seen.append(statement)
    return seen


def _credits(*lists: Sequence[Statement]) -> list[Statement]:
    """The credits of the lists in order, each excerpt text once (M6-16): a page and its
    picture stating the same credit give one statement, under the first rule listed. AI
    statements keep every rule (`_statements`): a gate reads their rule IDs."""
    return unique_excerpts([s for statements in lists for s in statements])


def row_statements(joined: Joined) -> tuple[list[Statement], list[Statement]]:
    """The timeline row's (`attributions`, `ai_statements`): the page's credits only with an
    engine pairing or a listed picture (B-096, B-163), then the image's; AI statements of both."""
    c, page = joined.candidate, joined.page
    attributions = _credits(
        page.attributions if page and lends_credit(c.page_origin_basis) else [],
        joined.image.attributions,
    )
    return attributions, _statements(page.ai_statements if page else [], joined.image.ai_statements)


# The row fields `copy_key` leaves out: the candidate's own ID and image URLs (the names the
# skip compares) and what dating sets (`date`).
_NOT_IN_COPY_KEY = frozenset(
    {"id", "image_url", "image_final_url", "page_url", "archived_at", "archive_status",
     "page_first_archived_at", "archive_url_used"}
)  # fmt: skip


class CopyKey(NamedTuple):
    """When two rows are the same copy under two image names (B-243, after three audits):
    `image` is the row's image URL as `tie_url` spells it; `rest` is **every other field** of
    its timeline row except the ID and what dating sets (`_NOT_IN_COPY_KEY`), as canonical JSON,
    with the page URL as `tie_url` spells it, the host of the picture's final URL (the row's
    origin without a page basis) and the CDX digest of the fetched bytes. Two rows whose `rest`
    is equal differ for every predicate only in their image URL, so one row's capture stands in
    for both; a field added to `TimelineCandidate` later is compared too."""

    image: str | None
    rest: str


def _row_fields(joined: Joined) -> dict[str, Any]:
    """The timeline row of `joined` without what dating sets (`archived_at`, `archive_status`,
    `page_first_archived_at`, `archive_url_used`)."""
    c, page = joined.candidate, joined.page
    attributions, ai_statements = row_statements(joined)
    return {
        "id": c.id,
        "cls": c.cls,
        # Whole-frame classes cover the subject by definition; a crop only when aligned so.
        "covers_subject": c.cls in ("identical", "recompressed", "resized")
        or bool(c.alignment and c.alignment.covers_subject),
        "page_url": c.page_url,
        "image_url": c.image_url,
        "declared_published_at": declared_published(page),
        # B-096, B-163: the page's credits only with an engine pairing or a listed picture
        "attributions": attributions,
        "ai_statements": ai_statements,
        "page_origin_basis": c.page_origin_basis if page else None,
        "image_final_url": c.image_final_url,
        "keyframe": c.keyframe,
        "mirrored": c.alignment.mirrored if c.alignment is not None else False,
        "page_image_index": c.page_image_index,
        "near_threshold": c.near_threshold,
        "named_by": c.named_by,  # B-224: a picture only a ClaimReview names is a page picture
        "overlay": c.overlay,  # ADR-0030 section 1: a border overlay never gives LOCAL_EDIT
        # ADR-0030 section 4: a frame sampled near a keyframe (a video row, B-127)
        "sampled_from": c.sampled_from,
        "frame_time_s": c.frame_time_s,
    }


def copy_key(joined: Joined, digest: str) -> CopyKey:
    fields = _row_fields(joined)
    rest = {
        k: (v.model_dump(mode="json") if isinstance(v, BaseModel) else v)
        for k, v in fields.items()
        if k not in _NOT_IN_COPY_KEY
    }
    rest["attributions"] = [a.model_dump(mode="json") for a in fields["attributions"]]
    rest["ai_statements"] = [a.model_dump(mode="json") for a in fields["ai_statements"]]
    final = fields["image_final_url"]
    rest["page"] = tie_url(fields["page_url"])
    rest["image_final_host"] = (urlsplit(final).hostname or "") if final else None
    rest["digest"] = digest
    return CopyKey(
        image=tie_url(fields["image_url"]),
        rest=json.dumps(rest, sort_keys=True, ensure_ascii=False, default=str),
    )


# --- Wayback -------------------------------------------------------------------------------


@dataclass
class Archive:
    """The Wayback lookups of one call; `cdx_failed` is set once a CDX request fails."""

    client: HttpClient
    throttle: Throttle
    cdx_failed: bool = False
    # `copy_key` of each candidate dated in this call (M6-14 review; B-243: the whole copy key,
    # page, statements and bytes, not the image URL alone)
    candidate_copies: frozenset[CopyKey] = frozenset()

    def image(
        self, url: str, digest: str, key: CopyKey | None = None
    ) -> tuple[str | None, ArchiveStatus, str | None]:
        """(`archived_at`, status, the URL the capture was found under) for the image `url`.

        A mod_pagespeed name is looked up under its original name too (M6-14): the earliest
        capture of these bytes under either name wins, the given name on a same-second tie. A
        failed lookup of either name is `unavailable`: the other name's capture may be earlier.
        `digest_mismatch` when either name has captures of other bytes. The original name is
        not looked up only when another candidate of the call is the same copy under the original
        name: its `copy_key` equals this row's `key` with that name as its image URL, i.e. the two
        rows differ in nothing but the image URL (every other row field and the bytes equal), as
        when one page lists both names. That row's own lookup finds the same capture,
        and dating both rows by it would tie one copy with itself (their image URLs differ),
        leaving no earliest copy where the record had one before M6-14. A row at the original
        name that differs in anything else (another page, other statements, a page picture
        beside an engine row, other bytes) is another copy: the name is looked up, so both rows
        are dated by the capture and the tie and hold rules apply (B-243: skipping it lost an
        AI-labelled copy's date, or let another copy take it alone). Without `key` the name is
        always looked up."""
        names = [url]
        original = pagespeed_original(url)
        if (
            original is not None
            and original != url
            and not (
                key is not None and key._replace(image=tie_url(original)) in self.candidate_copies
            )
        ):
            names.append(original)
        try:
            found: list[tuple[str, int, str]] = []
            for order, name in enumerate(names):
                self.throttle.wait(CDX_URL)
                match = earliest_capture(self.client, name, digest=digest)
                if match is not None:
                    found.append((match.archived_at, order, name))
            if found:
                archived_at, _, used = min(found)
                return archived_at, "found", used
            for name in names:
                self.throttle.wait(CDX_URL)
                if earliest_capture(self.client, name, digest=None) is not None:
                    return None, "digest_mismatch", None
        except WaybackUnavailableError:
            self.cdx_failed = True
            return None, "unavailable", None
        return None, "none", None

    def page(self, url: str | None) -> str | None:
        if url is None:
            return None
        try:
            self.throttle.wait(CDX_URL)
            capture = earliest_capture(self.client, url, digest=None)
            return capture.archived_at if capture is not None else None
        except WaybackUnavailableError:
            self.cdx_failed = True
        try:  # the availability API: one closest capture, no digest (page only)
            self.throttle.wait(AVAILABILITY_URL)
            return closest_snapshot(self.client, url)
        except WaybackUnavailableError:
            return None


def date(archive: Archive, joined: Joined, digest: str) -> TimelineCandidate:
    """The timeline row of `joined`, whose fetched image bytes have the CDX `digest`."""
    c = joined.candidate
    archived_at, status, used = archive.image(c.image_url, digest, copy_key(joined, digest))
    return TimelineCandidate.model_validate(
        {
            **_row_fields(joined),
            "archived_at": archived_at,
            "archive_status": status,
            "page_first_archived_at": archive.page(c.page_url),
            "archive_url_used": used,
        }
    )


def _number(candidate_id: str) -> int:
    return int(candidate_id[1:])


def earliest(candidates: Sequence[TimelineCandidate]) -> Earliest | None:
    """ADR-0016 section 2: the smallest `archived_at` among copies that show the whole subject
    (`identical`, `recompressed`, `resized`, `crop` covering the subject). None when copies
    that differ tie for it (ADR-0018, B-101): which of them is first would follow the import
    order. One copy listed twice (same page, image URL and statements) keeps its lowest ID."""
    eligible = [c for c in candidates if c.archived_at is not None and may_be_earliest(c)]
    if not eligible:
        return None
    first = min(eligible, key=lambda c: (c.archived_at or "", _number(c.id)))
    if any(
        _copy_key(c) != _copy_key(first) for c in eligible if c.archived_at == first.archived_at
    ):
        return None
    return Earliest(
        candidate=first.id,
        archived_at=first.archived_at or "",
        page_url=first.page_url,
        image_url=first.image_url,
        attributions=first.attributions,
        ai_statements=first.ai_statements,
        page_origin_basis=first.page_origin_basis,
        image_final_url=first.image_final_url,
        keyframe=first.keyframe,
        mirrored=first.mirrored,
        page_image_index=first.page_image_index,
        near_threshold=first.near_threshold,
        archive_url_used=first.archive_url_used,
        sampled_from=first.sampled_from,
        frame_time_s=first.frame_time_s,
    )


def _copy_key(c: TimelineCandidate) -> tuple[object, ...]:
    """What makes two candidates archived at the same time different copies: page and image
    URL (scheme, `http` = `https` and default ports normalised, `tie_url`, B-107) and the
    statements."""
    return (tie_url(c.page_url), tie_url(c.image_url), c.attributions, c.ai_statements)


def tie(candidates: Sequence[TimelineCandidate]) -> bool:
    """Whether different copies tie for the earliest copy (`earliest` then gives None)."""
    eligible = [c for c in candidates if c.archived_at is not None and may_be_earliest(c)]
    if not eligible:
        return False
    return earliest(candidates) is None


def make_client(run: RunDir, offline: bool) -> HttpClient:
    """The HTTP client for one call: cache next to the run (`.irr-cache/`)."""
    return HttpClient(run.path.parent / ".irr-cache", offline=offline or None)


def _timeline(
    run: RunDir,
    doc: Envelope[MatchResult],
    match_ref: InputRef,
    fetches: dict[InputRef, FetchResult],
    client: HttpClient,
    throttle: Throttle | None,
) -> Envelope[FirstseenResult]:
    """Date the candidates of the match record `doc` and build the timeline envelope (nothing
    is written)."""
    rules = rules_sha256(fetches, {c.fetch for c in doc.result.candidates})
    # A flagged `different` row is dated too: it withholds as a copy (M4-14).
    dated = [
        c
        for c in doc.result.candidates
        if c.cls not in UNDATED_CLASSES or (c.cls == "different" and c.near_threshold)
    ]
    if len(dated) > MAX_TIMELINE_CANDIDATES:
        raise BadInputError(
            f"{len(dated)} candidates to date; at most {MAX_TIMELINE_CANDIDATES} per call",
            hint="run match.py on fewer fetch outputs",
        )
    joined = [join(c, fetches[c.fetch]) for c in dated]
    digests = [sha1_base32(run, j) for j in joined]
    archive = Archive(
        client,
        throttle or Throttle(enabled=not client.offline),
        candidate_copies=frozenset(
            copy_key(j, digest) for j, digest in zip(joined, digests, strict=True)
        ),
    )
    timeline = [date(archive, j, digest) for j, digest in zip(joined, digests, strict=True)]
    timeline.sort(key=lambda c: (c.archived_at or "~", _number(c.id)))
    mode: Literal["cdx", "availability_only", "offline"] = "cdx"
    if client.offline:
        mode = "offline"
    elif archive.cdx_failed:
        mode = "availability_only"
    result = FirstseenResult(
        candidates=timeline, earliest=earliest(timeline), rules_sha256=rules, wayback=mode
    )
    return Envelope[FirstseenResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[match_ref, *fetches],
        params={"match": match_ref.path, "offline": client.offline},
        network=client.log,
        result=result,
    )


def free_path(run: RunDir, match_sha256: str) -> Path:
    """The default output path (ADR-0032 Q7): the first of `timeline/firstseen-<sha8>.json`,
    `timeline/firstseen-<sha8>-2.json`, `-3`, ... that neither the output ledger names (any
    line, compared case-insensitively) nor exists in the run. Every timeline of a run is kept,
    so a re-run on the same match record lands on a new path and the earlier one stays a
    latest output the board reads."""
    recorded = {r.path.casefold() for r in read_ledger(run)}
    sha8 = match_sha256[:8]
    number = 1
    while True:
        name = DEFAULT_OUT.format(sha8=sha8)
        if number > 1:
            name = name.removesuffix(".json") + f"-{number}.json"
        path = run.output_path(name)
        if name.casefold() not in recorded and not path.exists():
            return path
        number += 1


def run_firstseen(
    run: RunDir,
    *,
    match: str,
    out: str | None,
    client: HttpClient,
    throttle: Throttle | None = None,
) -> tuple[Envelope[FirstseenResult], Path]:
    """Date the match record's candidates and write the timeline (a recorded output)."""
    doc, match_ref = load_match(run, match)
    out_path = run.output_path(out) if out is not None else free_path(run, match_ref.sha256)
    fetches = load_fetches(run, doc)
    # Before any request: a recorded timeline is never replaced (ADR-0032 Q7).
    run.check_rerun_inputs(out_path, SCHEMA, [match_ref, *fetches])
    out_doc = _timeline(run, doc, match_ref, fetches, client, throttle)
    run.write_output(out_path, out_doc)
    return out_doc, out_path


def stop_test(
    run: RunDir, *, match: str, client: HttpClient, throttle: Throttle | None = None
) -> Envelope[FirstseenResult]:
    """`--stop-test` (B-242): date the match record's candidates as `run_firstseen` does and
    return the timeline without writing or recording anything. The search stages after Bing
    and after Google Lens use it for the stop test, so the board reads only the run's one
    recorded timeline (step 5), which covers every fetch output: a stage's timeline over fewer
    copies would otherwise stay a latest record and its conflict-side tags would count
    (EVIDENCE-RULES 8.1 step 1). It is not evidence and cannot be cited."""
    doc, match_ref = load_match(run, match)
    fetches = load_fetches(run, doc)
    return _timeline(run, doc, match_ref, fetches, client, throttle)


# --- The search's stop test (M6-17, ADR-0030 section 9) -------------------------------------


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def deciding_copies(
    result: FirstseenResult, time_claims: Sequence[TimeValue]
) -> list[TimelineCandidate]:
    """The candidates that let the reverse search stop (SKILL.md step 3, ADR-0019 section 9 as
    amended by ADR-0030 section 9): a near-duplicate class (`identical`, `recompressed`,
    `resized`, `crop`, `near_duplicate`), not `near_threshold`, whose `archived_at` is more
    than 24 hours (`EARLIER_COPY_MARGIN`) before the start of one of `time_claims`: exactly the
    rows that give `EARLIER_COPY` against such a claim. In record order.

    It is the search procedure's test only: it says the search may stop, not that the copy is
    evidence or what it shows. An `edited` copy, a copy near a limit, a copy the archive never
    stored or stored later, and a copy dated only by its own page (a page's declared date is no
    gate input, ADR-0016, so it cannot contradict a time claim) never stop it. With no time claim
    value nothing stops it (an empty list): no copy gives `EARLIER_COPY` then, and a later stage
    can still change which copy is the earliest. The board alone decides what a copy counts
    for."""
    found: list[TimelineCandidate] = []
    for c in result.candidates:
        if c.cls not in NEAR_DUP_CLASSES or c.near_threshold or c.archived_at is None:
            continue
        archived = _utc(c.archived_at)
        # Written as a difference, as the gate does: `start - 24 h` overflows in year 1.
        if any(claim.start - archived > EARLIER_COPY_MARGIN for claim in time_claims):
            found.append(c)
    return found


def board_time_claims(run: RunDir) -> list[TimeValue]:
    """The values of the board's time claims (exit 2 without a board)."""
    board = load_board_snapshot(run)[0].result
    return [c.value for c in board.claims if isinstance(c.value, TimeValue)]


def deciding_line(result: FirstseenResult, time_claims: Sequence[TimeValue]) -> str:
    """The summary line the search's stop test reads (SKILL.md step 3)."""
    if not time_claims:
        return "copies that can decide: none (no time claim value: the search does not stop early)"
    found = deciding_copies(result, time_claims)
    if not found:
        return "copies that can decide: none (go on to the next search stage)"
    shown = ", ".join(f"{c.id} {c.cls}" for c in found[:5])
    more = f", {len(found) - 5} more" if len(found) > 5 else ""
    return f"copies that can decide: {len(found)} ({shown}{more}; the search may stop)"


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(
    doc: Envelope[FirstseenResult], time_claims: Sequence[TimeValue] | None = None
) -> list[str]:
    result = doc.result
    found = sum(1 for c in result.candidates if c.archived_at is not None)
    lines = [
        f"candidates dated: {len(result.candidates)} ({found} with an archived copy of the "
        f"same bytes; archive: {result.wayback})"
    ]
    for c in result.candidates[:10]:
        when = c.archived_at or c.archive_status
        if c.archive_url_used is not None and c.archive_url_used != c.image_url:
            when += " (archived under the original name)"
        lines.append(f"{c.id} {c.cls} {when}: {(c.page_url or c.image_url)[:120]}")
    if len(result.candidates) > 10:
        lines.append(f"... {len(result.candidates) - 10} more in the envelope")
    if result.earliest is not None:
        lines.append(f"earliest copy: {result.earliest.candidate} {result.earliest.archived_at}")
    elif tie(result.candidates):
        lines.append("earliest copy: none (tie: different copies archived at the same time)")
    else:
        lines.append("earliest copy: none archived (that does not mean the picture is new)")
    if time_claims is not None:
        lines.append(deciding_line(result, time_claims))
    lines.append("note: archived_at is when an archive stored the bytes (URLs are untrusted)")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="firstseen.py",
        description=(
            "Date the candidates of a match.py record with the Wayback Machine: archived_at is "
            "the earliest capture of the candidate image URL whose content digest equals the "
            "fetched bytes (the only time the gates use; a mod_pagespeed name is also looked up "
            "under its original name, and archive_url_used names the URL used); the earliest "
            "capture of its page, the page's declared publication date, and its credits and AI "
            "statements are shown. "
            "Picks the earliest archived copy that shows the whole subject; none when different "
            "copies (page, image URL or statements) tie for it. Writes "
            "timeline/firstseen-<sha8>.json, named after the match record's bytes, or for a re-run "
            "the first free timeline/firstseen-<sha8>-2.json, -3, ...: every timeline of a run is "
            "kept and counts in the board's conflict check, and an --out onto a recorded timeline "
            "is refused (exit 4). A re-run that answers lookups an earlier timeline on the same "
            "match record could not make (unavailable) lifts only that timeline's outage holds. "
            "The summary line 'copies "
            "that can decide' is the reverse search's stop test: a near-duplicate copy, not near "
            "a limit, archived more than 24 hours before a time claim of the board (a page's own "
            "date does not count; with no time claim value, nothing stops the search). After "
            "Bing and after Google Lens run it with --stop-test, which records nothing; the run "
            "has one recorded timeline, made after the last match.py, and that is the one cited."
        ),
        epilog=(
            "Meaning: archived_at is when an archive first stored those exact bytes, not when "
            "the picture was taken or first published; the earliest copy is the earliest in the "
            "archive, not necessarily the original. An empty result does not mean the picture is "
            "new: the archive may never have stored it, or could not be asked (unavailable). "
            "No earliest copy can also mean a tie (one image embedded on several pages ties by "
            "construction), not that nothing was archived. "
            "Requests are spaced one second apart per host; on CDX failures the availability API "
            "gives page captures only. Exit codes: 2 a --match file that is not a recorded "
            "irr.match/1 output of this run, changed fetch outputs, fetch outputs made with "
            "different rule files, over 100 candidates, no board in the run, --stop-test with "
            "--out; 4 an --out path outside the rules, or an --out onto a recorded timeline. "
            "'copies that can decide: none' does not mean no copy exists; a number does "
            "not mean the copy is evidence: the board decides what it counts for."
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument(
        "--match", required=True, metavar="PATH", help="a recorded irr.match/1 output of this run"
    )
    parser.add_argument(
        "--offline", action="store_true", help="use recorded or cached responses only"
    )
    parser.add_argument(
        "--stop-test",
        action="store_true",
        help="print the summary with the stop test only; writes and records nothing (no --out)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.stop_test and args.out is not None:
        raise BadInputError(
            "--stop-test writes nothing, so it takes no --out",
            hint="drop --out, or drop --stop-test to record the timeline",
        )
    run = RunDir.open(args.run)
    time_claims = board_time_claims(run)  # before any request: no board is exit 2
    with make_client(run, args.offline) as client:
        if args.stop_test:
            doc = stop_test(run, match=args.match, client=client)
            lines = summary_lines(doc, time_claims)
            print_summary([*lines, "timeline: not recorded (--stop-test); cite none"], None)
            return int(ExitCode.OK)
        doc, path = run_firstseen(run, match=args.match, out=args.out, client=client)
    print_summary(summary_lines(doc, time_claims), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
