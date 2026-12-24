"""Result models of `match.py` (`irr.match/1`, task M3-03; ADR-0016 section 1).

Pydantic and the pydantic-only `irr_common.envelope` and `fetch_model` only, so `board.py`
can load them (its origin resolver reads `irr.match/1` records). A match candidate says how a
fetched picture relates to the subject pixel by pixel; it says nothing about which copy is
older, who published it first, or which of the two was changed.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from irr_common.envelope import InputRef, UntrustedText
from irr_common.fetch_model import (
    CLAIM_REVIEWED_CHARS,
    MAX_CLAIM_REVIEWS,
    MAX_REVIEW_IMAGE_URLS,
    REVIEW_DATE_RE,
    CandidateRef,
    PageOriginBasis,
)

MAX_MATCH_CANDIDATES = 400  # rows compared per call (M3-03; 400 since ADR-0020 section 2)

MatchClass = Literal[
    "identical",
    "recompressed",
    "resized",
    "crop",
    "edited",
    "near_duplicate",
    "different",
    "undecodable",
]
# Classes in ranking order (ADR-0016 section 1: the first row that applies; for a video, the
# first class any keyframe reaches). `undecodable` is never compared.
CLASS_ORDER: tuple[MatchClass, ...] = (
    "identical",
    "recompressed",
    "resized",
    "crop",
    "edited",
    "near_duplicate",
    "different",
    "undecodable",
)
# Why a `different` row is not confirmed as the same photo (ADR-0023 section 4.1 as amended on
# 2026-11-11, B-134), in
# the order that decides when several apply: the first wins.
UnmatchedReason = Literal[
    "no_keyframe_near",
    "not_aligned",
    "safeguard_rejected",
    "pixels_differ",
]
UNMATCHED_ORDER: tuple[UnmatchedReason, ...] = (
    "no_keyframe_near",
    "not_aligned",
    "safeguard_rejected",
    "pixels_differ",
)
# EVIDENCE-RULES section 7: the classes that count as a near-duplicate of the subject.
NEAR_DUP_CLASSES: frozenset[str] = frozenset(
    {"identical", "near_duplicate", "resized", "recompressed", "crop"}
)


class Alignment(BaseModel):
    """How the candidate lies over the subject. `scale` maps candidate to subject pixels,
    `overlap` is the share of the larger picture the smaller covers, `covers_subject` whether
    the subject lies inside the candidate, `psnr_db` the luminance PSNR over the overlap (over
    its unflagged blocks for `edited`). `quarter_turns` (counter-clockwise) and `mirrored` give
    the candidate's orientation relative to the subject (M3-12), not which copy was turned or
    mirrored; the other fields describe it turned and mirrored back, so its class is that of an
    upright copy. `tone_gain` and `tone_offset` give how the candidate's luminance was mapped
    (`gain * value + offset`) before the comparison that gave `psnr_db` (M3-18): 1.0 and 0.0
    unless the tone-mapped fallback was used. They do not say which copy's tones were changed,
    and a pixel class does not say the copies have the same tones or size. Rounded: 4 decimals,
    angles and dB 2, `tone_gain` 3, `tone_offset` 1 (never -0.0)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    relation: Literal["same_size", "scaled", "similarity"]
    scale: float
    rotation_deg: float
    overlap: float
    covers_subject: bool
    psnr_db: float | None  # None when the overlap has no difference at all (infinite PSNR)
    inliers: int
    quarter_turns: Annotated[int, Field(ge=0, le=3)] = 0
    mirrored: bool = False
    tone_gain: float = 1.0
    tone_offset: float = 0.0
    # Where the candidate lies on the subject (x, y, w, h, subject pixels; M4-11, B-098): two
    # crops showing areas that do not intersect are not one picture's copies. None in records
    # written before M4-11.
    overlap_box: tuple[int, int, int, int] | None = None


class LocalDifference(BaseModel):
    """One region where the two pictures differ (ADR-0016 section 1): its share of the overlap,
    bounding box in subject pixels (x, y, w, h), number of 16 px blocks and the mask PNG
    (white = flagged). It says the pictures differ there, not which one was changed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    area: float
    bbox: tuple[int, int, int, int]
    blocks: Annotated[int, Field(ge=1)]
    mask: InputRef


# A review's `claim_reviewed` as a row keeps it: all `fetch.py` stores (200 until M10-02), because
# the fact-check tags read it for claims of fakery (ADR-0038 section 3).
PAGE_REVIEW_CLAIM_CHARS = CLAIM_REVIEWED_CHARS


class PageClaimReview(BaseModel):
    """One ClaimReview of the page a row's picture came from, as `match.py` copies it from the
    page's fetch item (ADR-0026 section 6, M5-04): the review's own URL, its rating texts, the
    claim it rates (cut to 500 characters), its date and the pictures it names. Every text is
    the page's markup, untrusted. It records what the page states, not that the publisher is a
    fact-checker, that the rating is right, or that it is about this picture."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str | None
    rating_alternate_name: UntrustedText | None
    rating_name: UntrustedText | None
    claim_reviewed: UntrustedText | None
    date_published: Annotated[str, Field(pattern=REVIEW_DATE_RE)] | None
    image_urls: Annotated[list[str], Field(max_length=MAX_REVIEW_IMAGE_URLS)]

    @field_validator("claim_reviewed")
    @classmethod
    def _bounded(cls, value: UntrustedText | None) -> UntrustedText | None:
        if value is not None and len(value.text) > PAGE_REVIEW_CLAIM_CHARS:
            raise ValueError(f"claim_reviewed is longer than {PAGE_REVIEW_CLAIM_CHARS} characters")
        return value


class MatchCandidate(BaseModel):
    """One fetched candidate image compared with the subject.

    `page_url` is the final URL of the same candidate's page fetch item (same `candidate` in the
    same `irr.fetch/1` envelope), None when its page was not fetched; it is never a URL typed in
    an import list. `keyframe` is the index of the keyframe that gave the class (video
    subjects). `phash_distance` is None when either picture is flat.

    `unmatched_reason` (class `different` only) says why the comparison did not confirm the
    pair: `no_keyframe_near` (video: no keyframe could be laid over the candidate),
    `not_aligned` (no allowed transform), `safeguard_rejected` (a fallback reached a class the
    spread rule or the tone fit refused) or `pixels_differ` (aligned, the pixels differ: a PSNR
    under the limits, or several separate regions); for a video, the other reasons are those of
    the keyframe that came closest (`keyframe`). A reason says why this comparison did not
    confirm the pair, not that the pictures are unrelated. `near_threshold` (pixel classes
    `recompressed` to `edited`, `different`, and a hash-only `near_duplicate` whose pixel
    comparison the tone map refused or nearly reached) says the class was decided within 1.5 dB
    of its PSNR limit or within 0.2 percentage points of the 0.5 % region minimum, or by the
    tone-mapped fallback (decided, refused or nearly reached), or that an `edited` row that is no
    overlay differs over at most 1.5 % of the overlap while the rest meets its copy class's limit
    (ADR-0030 section 5, M6-19), where another OpenCV build can
    decide the other way; it does not say the class is wrong. Such a row gives no gate tag
    (ADR-0023 section 4.3 as amended on 2026-11-12).

    `overlay` (ADR-0030 section 1, M6-18): the pair would be `edited`, but its one differing
    region touches the border of the compared overlap and covers at most 5 % of it (a logo, a
    caption bar, a watermark), so the row is `near_duplicate`; `overlay_box` is that region's
    box (x, y, w, h, subject pixels). A row near a limit is never re-classed (it stays
    `edited`). False, with no box, in records written before M6-18 (the schema stays
    `irr.match/1`: the fields are optional). It says the pictures agree outside one border
    region, not that the region is a publisher's mark.

    `sampled_from`, `frame_time_s`, `sampled_frame` (ADR-0030 section 4, M6-19): for a video
    subject, a candidate that matched no keyframe is compared with frames decoded every 0.25 s
    within 2 s of the keyframe nearest to it by perceptual hash; when one of them gives a class
    above `different`, the row is that frame's (`keyframe` null, `sampled_from` that keyframe's
    index, `frame_time_s` the time asked for, rounded to 3 decimals: the frame shown is the
    first at or after it, and `sampled_frame` the PNG under `match/frames/`). Same thresholds
    and flags as a keyframe. It says the copy shows the video near that time, not that the
    video was made from it or that no other frame shows it.

    `page_origin_basis` is copied from the image's fetch item (ADR-0023 section 2.1, B-096): why
    the row may carry its page's origin; with null, or without a fetched page, the row carries
    the origin of `image_final_url`, the picture's final URL (section 2.3, B-112). Both are null
    in records written before M4-11 (`image_final_url` then falls back to `image_url`).
    """

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    id: Annotated[str, Field(pattern=r"^M[1-9][0-9]{0,3}$")]
    image: InputRef
    fetch: InputRef
    candidate: CandidateRef | None
    page_url: str | None
    image_url: str
    cls: MatchClass = Field(alias="class")
    keyframe: int | None
    phash_distance: int | None
    dhash_distance: int | None
    alignment: Alignment | None
    local_difference: LocalDifference | None
    flat: bool
    page_image_index: int | None = None  # a page picture's position in its page's image_urls
    page_origin_basis: PageOriginBasis | None = None
    image_final_url: str | None = None
    # ADR-0028 Q13 (M6-06): a picture only the page's ClaimReview `claim_review_index` names
    # (copied from its fetch item); FACTCHECK_MATCH then reads that review's rating only.
    named_by: Literal["claim_review"] | None = None
    claim_review_index: int | None = None
    # ADR-0023 sections 4.1 and 4.3 (M4-12): why a `different` row is not confirmed as the same
    # photo (null for every other class), and whether a pixel class was decided near a limit.
    # The board reads neither; both are absent (null, false) in records written before M4-12.
    unmatched_reason: UnmatchedReason | None = None
    near_threshold: bool = False
    # ADR-0026 section 6 (M5-04): the page's ClaimReviews and lead pictures, its final URL and
    # the URL requested for the picture, written only for a row whose picture came from a
    # fetched page with basis `listed` or `engine` (null otherwise, and in older records). The
    # `FACTCHECK_MATCH` predicate reads them: it sees only the cited record.
    page_claim_reviews: (
        Annotated[list[PageClaimReview], Field(max_length=MAX_CLAIM_REVIEWS)] | None
    ) = None
    page_lead_image_urls: Annotated[list[str], Field(max_length=MAX_REVIEW_IMAGE_URLS)] | None = (
        None
    )
    page_final_url: str | None = None
    image_requested_url: str | None = None
    # False when the page holds reviews its fetch item does not list (more than 5, a malformed
    # JSON-LD block, a review that could not be read), or a false-context review whose stated claim
    # could not be read (M10-02): no rule can read all of them.
    page_claim_reviews_complete: bool | None = None
    # ADR-0030 section 1 (M6-18): a border overlay (see the class docstring).
    overlay: bool = False
    overlay_box: tuple[int, int, int, int] | None = None
    # ADR-0030 section 4 (M6-19): a frame sampled near keyframe `sampled_from` (see the class
    # docstring); all three null in records written before M6-19 and in every keyframe row.
    sampled_from: Annotated[int, Field(strict=True, ge=0)] | None = None
    frame_time_s: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    sampled_frame: InputRef | None = None

    @model_validator(mode="after")
    def _overlay_box_with_overlay(self) -> MatchCandidate:
        if (self.overlay_box is not None) != self.overlay:
            raise ValueError("overlay_box is set exactly when overlay is true")
        return self

    @model_validator(mode="after")
    def _sampled_frame_fields(self) -> MatchCandidate:
        sampled = (self.sampled_from, self.frame_time_s, self.sampled_frame)
        if any(v is None for v in sampled) != all(v is None for v in sampled):
            raise ValueError("sampled_from, frame_time_s and sampled_frame are set together")
        if self.sampled_from is not None and self.keyframe is not None:
            raise ValueError("a sampled frame row has keyframe null")
        return self


PageReason = Literal["no_image_urls", "not_requested", "below_floor", "not_fetched"]


class PageWithoutPicture(BaseModel):
    """A page-only candidate of one fetch output that has no compared row (ADR-0020 section 2),
    with the first reason that applies: the page names no picture (`no_image_urls`), none was
    requested (`not_requested`), its pictures were under the size floor (`below_floor`), or none
    was fetched as an image (`not_fetched`). It says the page was not compared, not that it
    does not show the picture."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate: CandidateRef
    fetch: InputRef
    page_url: str
    reason: PageReason


class MatchResult(BaseModel):
    """Every candidate of one `match.py` call, in input order, with the thresholds and library
    versions used. An empty list says no fetched image was given, not that no copy exists."""

    model_config = ConfigDict(extra="forbid")

    subject: InputRef
    candidates: Annotated[list[MatchCandidate], Field(max_length=MAX_MATCH_CANDIDATES)]
    thresholds: dict[str, float]
    tools: dict[str, str]
    # Sorted by fetch path, then by the candidate ID's number (ADR-0020 section 2).
    pages_without_picture: Annotated[
        list[PageWithoutPicture], Field(max_length=MAX_MATCH_CANDIDATES)
    ] = []
