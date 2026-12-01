"""Result models of `firstseen.py` (`irr.firstseen/1`, task M3-04; ADR-0016 sections 2-3).

Pydantic and the pydantic-only `irr_common` models only, so `board.py` can load them (its
origin resolver and the M3-06 predicates read `irr.firstseen/1` records). `archived_at` is when
the Wayback Machine first stored the exact bytes of a candidate image: a third-party record that
those bytes existed then. It is not when the picture was taken or first published, and a
candidate without it was not shown to be new.
"""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from irr_common.fetch_model import MAX_STATEMENTS, PageDate, PageOriginBasis, Statement
from irr_common.match_model import MatchClass

MAX_TIMELINE_CANDIDATES = 100  # candidates dated per call (task M3-04)
RFC3339_UTC = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
ArchiveStatus = Literal["found", "none", "digest_mismatch", "unavailable"]
# ADR-0016 section 2: the classes whose copies show the whole subject (`crop` only with
# `covers_subject`); only these can be the earliest copy.
EARLIEST_CLASSES: frozenset[str] = frozenset({"identical", "recompressed", "resized", "crop"})


def flagged_different(c: "TimelineCandidate") -> bool:
    """A `different` row flagged `near_threshold`: the tone map refused or nearly reached it, so
    another OpenCV build can class it as a copy (ADR-0023 section 4.3 as amended on 2026-11-12,
    decided by the maintainer on 2026-11-13). Such a row is dated and withholds as a copy would;
    it never gives a tag (it is flagged)."""
    return c.cls == "different" and bool(c.near_threshold)


def flagged_copy(c: "TimelineCandidate") -> bool:
    """A flagged row that counts as a copy wherever a copy withholds a tag ("Rows near a
    limit"): a flagged `different` row (`flagged_different`), or a flagged `edited` row
    (ADR-0032 Q8: another build can class it as the copy class its rest meets, ADR-0030 section
    5). It withholds another row's `LOCAL_EDIT` as an earlier or unavailable copy, and a cited
    timeline that dates it before a time claim withholds `AUTHENTIC` (B-100). It never gives a
    tag, and never makes a verdict easier to reach. The record does not say which limit flagged
    an `edited` row, so every flagged `edited` row counts (the safe side)."""
    return flagged_different(c) or (c.cls == "edited" and bool(c.near_threshold))


def may_be_earliest(c: "TimelineCandidate") -> bool:
    """A candidate that can be the earliest copy: one that shows the whole subject (ADR-0016
    section 2: `crop` only with `covers_subject`), or a flagged `different` row (taken as whole,
    the safe reading: as the earliest copy it is flagged and gives no tag)."""
    if flagged_different(c):
        return True
    return c.cls in EARLIEST_CLASSES and (c.cls != "crop" or c.covers_subject)


# ADR-0016 section 3 (walkthrough Q8): an archived copy is earlier than a time claim only when
# archived more than this before the claim's `start` (`EARLIER_COPY`, and the B-100 board rule).
EARLIER_COPY_MARGIN = timedelta(hours=24)
_DEFAULT_PORTS = {"http": 80, "https": 443}


def tie_url(url: str | None) -> str | None:
    """`url` as the tie rule compares it (ADR-0023 section 3.6, B-107): the scheme lower-cased,
    `http` read as `https`, a default port (`:80` after http, `:443` after https, written
    exactly so) dropped; every other character unchanged (no URL parser runs, so an empty
    query, a tab or a newline stays). `firstseen.py` and the `irr.firstseen/1` predicate both
    use it, so they agree on which candidates are one copy listed twice. Two URLs equal here may
    still serve different bytes; only the tie rule reads it."""
    if url is None:
        return None
    scheme, sep, rest = url.partition(":")
    if not sep:
        return url
    scheme = scheme.lower()
    if scheme not in _DEFAULT_PORTS or not rest.startswith("//"):
        return f"{scheme}:{rest}"
    end = next((i for i, ch in enumerate(rest[2:], start=2) if ch in "/?#"), len(rest))
    authority, tail = rest[2:end], rest[end:]
    default = f":{_DEFAULT_PORTS[scheme]}"
    host = authority.rsplit("@", 1)[-1]
    if authority.endswith(default) and (
        not host.startswith("[") or host[: -len(default)].endswith("]")
    ):
        authority = authority[: -len(default)]
    return f"https://{authority}{tail}"


def _real_utc(value: str) -> str:
    """A timestamp of `RFC3339_UTC` that is also a real calendar time (no 30 February)."""
    datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")  # ValueError: pydantic reports it
    return value


UtcTimestamp = Annotated[str, Field(pattern=RFC3339_UTC), AfterValidator(_real_utc)]


class TimelineCandidate(BaseModel):
    """One dated match candidate.

    `archived_at` (RFC 3339 UTC) is the earliest status-200 Wayback capture of `image_url` whose
    digest equals the SHA-1 of the fetched bytes; `archive_status` says why it is missing:
    `none` (no capture of the URL), `digest_mismatch` (captures, none of these bytes) or
    `unavailable` (the archive could not be asked; not the same as no capture).
    `page_first_archived_at` and `declared_published_at` are shown, never gate inputs: a page can
    change and states its own date. `attributions` and `ai_statements` are those of the page's
    and the image's fetch items (untrusted excerpts); the page's credits only with a non-null
    `page_origin_basis` (ADR-0023 section 2.1, B-096).

    Copied from the match row (ADR-0023, M4-11; null in records written before, read as
    unknown): `page_origin_basis`, `image_final_url` (the picture's final URL, the row's origin
    without a page basis, B-112), `keyframe`, `mirrored` (from the row's alignment),
    `page_image_index` and `near_threshold` (B-106: such a row gives no gate tag; null in
    records written before M4-14, read as not flagged), and `named_by` (M6-06, B-224: a picture
    only a review page's ClaimReview markup names; a page picture for B-139, null in records
    written before), and `overlay` (M6-18, ADR-0030 section 1: a border overlay re-classed
    `near_duplicate`, which never gives `LOCAL_EDIT` but withholds `ORIGIN_TRACED` as an
    `edited` row does, ADR-0030 section 11; null in records written before, read as false),
    and `sampled_from` with `frame_time_s` (M6-19, ADR-0030 section 4: the row matched a frame
    of a video sampled near that keyframe, not a keyframe; a video row as one with a `keyframe`
    is; null in records written before and in every other row).

    `archive_url_used` (M6-14, G25): the URL whose capture gave `archived_at`, set only with
    `found`: `image_url`, or the original name of a mod_pagespeed name
    (`wayback.pagespeed_original`) when its capture of the same bytes is earlier. Null in
    records written before M6-14, read as `image_url`. It says where the archive stored those
    bytes, not that the original URL serves them today.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    id: Annotated[str, Field(pattern=r"^M[1-9][0-9]{0,3}$")]
    cls: MatchClass = Field(alias="class")
    covers_subject: bool  # whole-frame classes: True; crop: from the match alignment
    page_url: str | None
    image_url: str
    archived_at: UtcTimestamp | None
    archive_status: ArchiveStatus
    page_first_archived_at: UtcTimestamp | None
    declared_published_at: PageDate | None
    attributions: Annotated[list[Statement], Field(max_length=2 * MAX_STATEMENTS)]
    ai_statements: Annotated[list[Statement], Field(max_length=2 * MAX_STATEMENTS)]
    page_origin_basis: PageOriginBasis | None = None
    image_final_url: str | None = None
    keyframe: int | None = None
    mirrored: bool | None = None
    page_image_index: int | None = None
    near_threshold: bool | None = None
    named_by: Literal["claim_review"] | None = None
    archive_url_used: str | None = None
    overlay: bool | None = None
    sampled_from: Annotated[int, Field(strict=True, ge=0)] | None = None
    frame_time_s: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def _dated_only_when_found(self) -> "TimelineCandidate":
        # `archived_at` comes from a found capture and from nothing else (ADR-0016 section 2).
        if (self.archived_at is not None) != (self.archive_status == "found"):
            raise ValueError("archived_at is set exactly when archive_status is found")
        if self.archive_url_used is not None and self.archive_status != "found":
            raise ValueError("archive_url_used is set only when archive_status is found")
        _check_sampled(self.keyframe, self.sampled_from, self.frame_time_s)
        return self


class Earliest(BaseModel):
    """The earliest archived copy that shows the whole subject (ADR-0016 section 2), with what
    its page and image state about credit and AI generation, and the fields copied from its
    match row (as `TimelineCandidate`, `archive_url_used` included). Earliest in the archive, not
    necessarily the original."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate: Annotated[str, Field(pattern=r"^M[1-9][0-9]{0,3}$")]
    archived_at: UtcTimestamp
    page_url: str | None
    image_url: str
    attributions: Annotated[list[Statement], Field(max_length=2 * MAX_STATEMENTS)]
    ai_statements: Annotated[list[Statement], Field(max_length=2 * MAX_STATEMENTS)]
    page_origin_basis: PageOriginBasis | None = None
    image_final_url: str | None = None
    keyframe: int | None = None
    mirrored: bool | None = None
    page_image_index: int | None = None
    near_threshold: bool | None = None
    archive_url_used: str | None = None
    sampled_from: Annotated[int, Field(strict=True, ge=0)] | None = None
    frame_time_s: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def _sampled_fields(self) -> "Earliest":
        _check_sampled(self.keyframe, self.sampled_from, self.frame_time_s)
        return self


def _check_sampled(keyframe: int | None, sampled_from: int | None, time_s: float | None) -> None:
    """ADR-0030 section 4, as `MatchCandidate` ties them: `sampled_from` and `frame_time_s` are
    set together, and a sampled row has `keyframe` null."""
    if (sampled_from is None) != (time_s is None):
        raise ValueError("sampled_from and frame_time_s are set together")
    if sampled_from is not None and keyframe is not None:
        raise ValueError("a sampled frame row has keyframe null")


class FirstseenResult(BaseModel):
    """Every dated candidate, sorted by (`archived_at`, candidate number; undated last), the
    earliest whole-subject copy (None also when different copies tie for it, ADR-0018), the
    rule files the statements were found with, and how the
    archive was reached: `cdx`, `availability_only` (the CDX server failed for at least one
    candidate) or `offline` (recorded responses only). An empty or undated list does not mean
    the picture is new."""

    model_config = ConfigDict(extra="forbid")

    candidates: Annotated[list[TimelineCandidate], Field(max_length=MAX_TIMELINE_CANDIDATES)]
    earliest: Earliest | None
    rules_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    wayback: Literal["cdx", "availability_only", "offline"]
