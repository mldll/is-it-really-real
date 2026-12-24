# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "numpy>=1.26",
#     "opencv-python-headless==4.14.0.94",
#     "pillow>=10.3",
#     "pydantic>=2.7",
#     "tldextract==5.4.0",
# ]
# ///
"""Compare the subject with fetched candidate images (task M3-03; ADR-0016 section 1).

Every image item of the given `irr.fetch/1` outputs (default: every one recorded in the run,
sorted by path; ADR-0023 section 3.1) is compared with the subject (a still image, or each
keyframe of a video) in three fixed steps: geometry (same size, scaled, or a
similarity transform found with ORB and RANSAC), a block comparison of the aligned overlap, and
the first class of ADR-0016's table that applies: `identical`, `recompressed`, `resized`,
`crop`, `edited`, `near_duplicate`, `different` (`undecodable` for a body that is not a
decodable image). An `edited` candidate gets a mask of the differing region. A pair that would
be `edited` whose one differing region touches the border of the compared overlap and covers
at most 5 % of it (a logo, a caption bar, a watermark) is `near_duplicate` with `overlay: true`
and the region's box (`overlay_box`); a row near a limit is never re-classed (ADR-0030 section
1, M6-18). For a video subject, a candidate that matches no keyframe, or whose best keyframe
row is `edited` or hash-only (ADR-0032 Q9), is compared with frames decoded every 0.25 s within
2 s of the keyframe nearest to it by perceptual hash (at most 17 with the keyframe, into
`match/frames/`; `FrameSampler`), and the best that ranks before the keyframe row's class (for
a hash-only row, a copy class before `edited`) gives the row (`keyframe` null, `sampled_from`,
`frame_time_s`, `sampled_frame`; ADR-0030 section 4, M6-19). The similarity transform is
RANSAC's refined by least squares on its inliers, and an `edited` row that is no overlay, whose
difference covers at most 1.5 % while the rest meets its copy limit, is near a limit (ADR-0030
section 5). A candidate turned by a quarter turn or mirrored is classed as its upright copy
would be, and its alignment records `quarter_turns` and `mirrored` (M3-12). A pair that gets no
pixel class from the plain comparison is compared again with a much larger candidate first
reduced by area averaging, and with the candidate's tones mapped onto the subject's by one gain
and offset (M3-18); these fallbacks can only give `recompressed`, `resized` or `crop`, and the
alignment records the map used (`tone_gain`, `tone_offset`).

A row with `page_image_index` is a page picture of a candidate that named only a page (ADR-0020):
a picture the page names; it says this page carries the file, not that it is the picture the
engine matched. `pages_without_picture` lists the page-only candidates that got no compared row,
with the reason (no picture named, none requested, all under the size floor, none fetched).
Rows with the same body are compared once per call.

A row whose picture came from a fetched page that may stand for it (basis `listed` or
`engine`) also carries what the page states about itself (M5-04, ADR-0026 section 6): its
ClaimReview objects (`page_claim_reviews`, the claim cut to 500 characters; whether they are
all of the page's, `page_claim_reviews_complete`), its lead pictures
(`page_lead_image_urls`), its final URL (`page_final_url`) and the URL requested for the
picture (`image_requested_url`); `tools` records the hashes of the fact-checker, rating
and generic-slug tables (the last since M6-27, ADR-0031 section 2). The board's
`FACTCHECK_MATCH` predicate decides from them; a row copies, it judges nothing.

Meaning: a class says how two pictures relate pixel by pixel. `edited` says they differ in one
region, not which one was changed; `different` does not prove the candidate is unrelated (a
heavily cropped copy, or one turned by another angle, can land there); no class says which
copy is older or who published it first (`firstseen.py`, M3-04). A pixel class does not say
the copies have the same tones or the same size; `tone_gain` and `tone_offset` say how the
candidate's tones were mapped before the comparison. An edited copy that is also much larger,
or whose tones also changed, is not recognised as an edit. Thresholds are provisional
(measured in M3-08).

Example:
    uv run scripts/match.py --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --fetch pages/fetch-1a2b3c4d.json
"""

import argparse
import importlib.metadata
import math
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import irr_common
import numpy as np
from irr_common import envelope
from irr_common.cli import (
    BadInputError,
    ExitCode,
    RefusedError,
    UnavailableError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope, InputRef, UntrustedText, read_envelope
from irr_common.factcheck_rules import (
    FALSE_CONTEXT,
    classify_rating,
    factcheckers_sha256,
    generic_slugs_sha256,
    ratings_sha256,
)
from irr_common.fetch_model import (
    INCOMPLETE_REVIEW_NOTES,
    UNREAD_CLAIM_NOTE,
    CandidateRef,
    ClaimReview,
    FetchItem,
    FetchResult,
)
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.intake_model import Keyframe, KeyframesResult
from irr_common.jsonio import atomic_write_bytes
from irr_common.match_model import (
    CLASS_ORDER,
    MAX_MATCH_CANDIDATES,
    PAGE_REVIEW_CLAIM_CHARS,
    Alignment,
    LocalDifference,
    MatchCandidate,
    MatchClass,
    MatchResult,
    PageClaimReview,
    PageReason,
    PageWithoutPicture,
    UnmatchedReason,
)
from irr_common.media import open_image, sniff_media_type
from irr_common.outputs import FETCH_SCHEMA, latest_records, recorded_output
from irr_common.perceptual import dhash, hamming, is_flat, phash
from irr_common.rundir import RunDir
from irr_common.tools import install_hint
from irr_common.video_frames import DEMUXERS, FRAME_TIMEOUT_S, decode_frame
from PIL import Image

SCHEMA = "irr.match/1"
TOOL = "match"
INTAKE_PATH = "intake/intake.json"
INTAKE_SCHEMA = "irr.intake/1"
KEYFRAMES_PATH = "intake/keyframes/{sha8}/keyframes.json"
KEYFRAMES_SCHEMA = "irr.keyframes/1"
DEFAULT_OUT = "match/match-{sha8}.json"
# ADR-0028 Q3 (b): by subject and candidate, so one subject's run never overwrites another's
# mask (masks written before are read by the path in their record).
MASK_PATH = "match/diffs/{subject_sha8}-{sha8}.png"
RESERVED_DIRS = ("match/diffs/", "match/frames/")  # masks and sampled frames; never --out
# ADR-0030 section 4 (M6-19), ADR-0032 Q9: a candidate that matches no keyframe of a video, or
# whose keyframe row is `edited` or hash-only, is compared with
# frames every 0.25 s within 2 s of the keyframe nearest to it by perceptual hash: 17 times with
# the keyframe's own, so at most 16 frames are decoded and compared per candidate (the keyframe
# was compared already). Frames are decoded once per call and time (`FrameSampler`): a call
# decodes at most 16 frames per keyframe that some candidate is nearest to, and stops with
# exit 3 after `FRAMES_BUDGET_S` of decoding in total.
FRAME_PATH = "match/frames/{subject_sha8}/f-{ms:08d}.png"
SAMPLE_STEP_S = 0.25
SAMPLE_STEPS = 8  # 8 x 0.25 s = 2 s on each side
SAMPLE_OFFSETS_S: tuple[float, ...] = tuple(
    k * SAMPLE_STEP_S for k in range(-SAMPLE_STEPS, SAMPLE_STEPS + 1) if k != 0
)
MAX_SAMPLED_FRAMES = 2 * SAMPLE_STEPS + 1  # ADR-0030 s4: at most 17, the keyframe's time included
FRAMES_BUDGET_S = 600.0  # all frame decodes of one call together (as keyframes.py's pass 2)
_clock = time.monotonic  # the decode budget clock (tests replace it)
OPENCV_HINT = (
    "install the skill's dependencies (uv runs scripts with their header: "
    "opencv-python-headless==4.14.0.94)"
)

# Hash thresholds of ADR-0016 section 1 (provisional; M3-08 numbers: docs/VALIDATION.md, B-134). The
# PSNR floors of the pixel classes are in `irr_common.align` (`PSNR_SAME_DB`, `PSNR_CROP_DB`).
PHASH_MAX = 8  # ADR-0016 s1: `near_duplicate`
DHASH_MAX = 10  # ADR-0016 s1: `near_duplicate`
NOT_CONFIRMED = "not confirmed as the same photo"  # what `different` means (ADR-0023 s4.1)
NEAR_NOTE = (
    "1.5 dB of a PSNR limit or 0.2 points of the 0.5 % region minimum, by the tone-mapped "
    "fallback, or as an edited row whose difference covers at most 1.5 % while the rest meets "
    "its copy limit (no gate tag)"
)


# --- Inputs ---------------------------------------------------------------------------------


def _load_align() -> Any:
    """`irr_common.align`, or UnavailableError (exit 3) when OpenCV is not installed."""
    try:
        import cv2  # noqa: F401
        from irr_common import align
    except ImportError as err:
        raise UnavailableError(f"OpenCV is not installed: {err}", hint=OPENCV_HINT) from err
    return align


def choose_subject(run: RunDir, file: str | None) -> InputRef:
    """The subject file named by `--file`, or the board's only subject file (exit 2 if several)."""
    from irr_common.board_model import media_subject
    from irr_common.board_store import load_board, subject_file

    if file is not None:
        return subject_file(run, file)
    files = media_subject(load_board(run), "match.py").files
    if len(files) != 1:
        raise BadInputError(
            f"the board has {len(files)} subject files; name one with --file",
            hint="see `board.py show` for the subject files",
        )
    return subject_file(run, files[0].path)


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


@dataclass(frozen=True)
class Picture:
    """One subject picture: the image itself, keyframe `keyframe` of a video, or a frame
    sampled near keyframe `sampled_from` at `frame_time_s` (ADR-0030 section 4; `frame` its PNG
    in the run)."""

    keyframe: int | None
    sha256: str
    image: Image.Image
    grey: Any  # luminance array (align.luminance)
    phash: str
    dhash: str
    flat: bool
    sampled_from: int | None = None
    frame_time_s: float | None = None
    frame: InputRef | None = None


def _picture(align: Any, path: Path, keyframe: int | None, sha: str) -> Picture:
    image = open_image(path).convert("RGB")
    grey = align.luminance(np.asarray(image))
    return Picture(keyframe, sha, image, grey, phash(image), dhash(image), is_flat(image))


@dataclass(frozen=True)
class Video:
    """A video subject: the file, its sniffed container, its duration and its keyframes."""

    path: Path
    media_type: str
    duration_s: float
    keyframes: tuple[Keyframe, ...]


def subject_pictures(
    run: RunDir, align: Any, ref: InputRef
) -> tuple[list[Picture], list[InputRef]]:
    """The pictures to compare with (the image, or every keyframe) and the inputs they add."""
    pictures, extra, _ = subject_media(run, align, ref)
    return pictures, extra


def subject_media(
    run: RunDir, align: Any, ref: InputRef
) -> tuple[list[Picture], list[InputRef], Video | None]:
    """As `subject_pictures`, with the video (None for a still) that frames are sampled from."""
    path = run.resolve_inside(ref.path)
    with path.open("rb") as handle:
        media_type = sniff_media_type(handle.read(64))
    if media_type is None or not media_type.startswith("video/"):
        return [_picture(align, path, None, ref.sha256)], [], None
    hint = "run intake.py first: it extracts the keyframes of a video subject"
    rel = KEYFRAMES_PATH.format(sha8=ref.sha256[:8])
    kf_path, kf_ref = recorded(run, rel, KEYFRAMES_SCHEMA, hint)
    doc = read_envelope(kf_path, KeyframesResult)
    if ref not in doc.inputs or not doc.result.frames:
        raise BadInputError(f"{rel} lists no keyframes of {ref.path}", hint=hint)
    pictures: list[Picture] = []
    for index, frame in enumerate(doc.result.frames):
        frame_path = run.resolve_inside(frame.path)
        if not frame_path.is_file() or sha256_file(frame_path) != frame.sha256:
            raise BadInputError(f"keyframe {frame.path} is missing or changed", hint=hint)
        pictures.append(_picture(align, frame_path, index, frame.sha256))
    video = None
    if media_type in DEMUXERS:
        video = Video(path, media_type, doc.result.video.duration_s, tuple(doc.result.frames))
    return pictures, [kf_ref], video


class FrameSampler:
    """Frames of a video subject near its keyframes (ADR-0030 section 4, M6-19).

    `pictures(index)` gives the frames at `SAMPLE_OFFSETS_S` around keyframe `index` (within
    the video, a frame that decodes, not one of the keyframes' own files), each decoded once per
    `match.py` call into `match/frames/<subject sha8>/` with ffmpeg (`irr_common.video_frames`:
    the subject file only, list-form arguments, a timeout per call). ffmpeg is looked for the
    first time a frame is needed: a missing one is exit 3. A sampled frame is a sample; one that
    matches says the copy shows the video near that time."""

    def __init__(
        self, run: RunDir, align: Any, video: Video, subject_sha: str, keyframes: Sequence[Picture]
    ) -> None:
        self.run, self.align, self.video, self.subject_sha = run, align, video, subject_sha
        self.keyframes = list(keyframes)
        self.known = {p.sha256 for p in keyframes}
        self.frames: dict[int, Picture | None] = {}
        self.ffmpeg: str | None = None
        self.deadline: float | None = None
        self.decoded = 0

    def nearest(self, image: Image.Image, flat: bool) -> int:
        """The keyframe nearest to `image` by perceptual hash: the smallest pHash distance, then
        dHash distance, then index. A flat picture has no pHash: for a flat `image` every
        keyframe is ranked by dHash alone; otherwise flat keyframes (a black first frame) come
        after every keyframe with a pHash, ranked by dHash among themselves."""
        p_hash, d_hash = (None if flat else phash(image)), dhash(image)

        def key(pic: Picture) -> tuple[bool, int, int, int]:
            no_phash = p_hash is None or pic.flat
            p_dist = 0 if no_phash else hamming(pic.phash, p_hash or "")
            return (pic.flat and p_hash is not None, p_dist, hamming(pic.dhash, d_hash),
                    pic.keyframe or 0)  # fmt: skip

        found = min(self.keyframes, key=key)
        return found.keyframe or 0

    def times(self, index: int) -> list[float]:
        """The times sampled around keyframe `index`, inside the video, in time order."""
        centre = self.video.keyframes[index].pts_s
        found = [round(centre + off, 3) for off in SAMPLE_OFFSETS_S]
        return [t for t in found if 0.0 <= t < self.video.duration_s]

    def pictures(self, index: int) -> list[Picture]:
        found: list[Picture] = []
        for time_s in self.times(index):
            picture = self._frame(time_s, index)
            if picture is not None:
                found.append(picture)
        return found

    def _tool(self) -> str:
        if self.ffmpeg is None:
            path = shutil.which("ffmpeg")
            if path is None:
                raise UnavailableError(
                    "ffmpeg not found: frames near a keyframe cannot be decoded",
                    hint=install_hint("ffmpeg"),
                )
            self.ffmpeg = path
            self.deadline = _clock() + FRAMES_BUDGET_S
        return self.ffmpeg

    def _frame(self, time_s: float, index: int) -> Picture | None:
        ms = round(time_s * 1000)
        if ms in self.frames:
            cached = self.frames[ms]
            return None if cached is None else replace(cached, sampled_from=index)
        ffmpeg = self._tool()
        remaining = (self.deadline or 0.0) - _clock()
        if remaining <= 0:
            raise UnavailableError(
                f"decoding frames near the keyframes took longer than {FRAMES_BUDGET_S:.0f}s",
                hint="compare fewer candidates per call (split the --fetch outputs)",
            )
        rel = FRAME_PATH.format(subject_sha8=self.subject_sha[:8], ms=ms)
        final = self.run.output_path(rel)
        final.parent.mkdir(parents=True, exist_ok=True)
        tmp = final.with_name(f".tmp-{final.name}")
        try:
            ok = decode_frame(ffmpeg, self.video.path, self.video.media_type, time_s, tmp,
                              min(FRAME_TIMEOUT_S, remaining))  # fmt: skip
            if ok:
                tmp.replace(final)
        finally:
            tmp.unlink(missing_ok=True)
        self.decoded += 1 if ok else 0
        picture: Picture | None = None
        if ok:
            sha = sha256_file(final)
            if sha not in self.known:  # a keyframe's own frame was compared already
                base = _picture(self.align, final, None, sha)
                frame = InputRef(path=self.run.relative(final), sha256=sha)
                picture = replace(base, frame_time_s=time_s, frame=frame)
        self.frames[ms] = picture
        return None if picture is None else replace(picture, sampled_from=index)


@dataclass(frozen=True)
class Source:
    """One candidate image: its fetch item, the fetch envelope, the page it was found on (the
    page item's final URL) and that page item."""

    item: FetchItem
    fetch: InputRef
    page_url: str | None
    page: FetchItem | None = None


def _page_items(result: FetchResult) -> dict[CandidateRef, FetchItem]:
    """The fetched page items, by candidate (first item wins).

    Only an item requested as the candidate's page (`requested_as: page`, B-151) counts: a
    server that answers the candidate's image URL with HTML gives a `page` item that is not the
    candidate's page, and items written before M4-11 name no page.
    """
    pages: dict[CandidateRef, FetchItem] = {}
    for item in result.items:
        if (
            item.kind == "page"
            and item.requested_as == "page"
            and item.outcome == "fetched"
            and item.candidate is not None
            and item.final_url is not None
        ):
            pages.setdefault(item.candidate, item)
    return pages


def _page_urls(result: FetchResult) -> dict[CandidateRef, str]:
    """Final URLs of the fetched page items, by candidate (`_page_items`)."""
    return {ref: item.final_url for ref, item in _page_items(result).items() if item.final_url}


def candidate_sources(
    run: RunDir, fetches: Sequence[str], missing: list[PageWithoutPicture] | None = None
) -> tuple[list[Source], list[InputRef]]:
    """The fetched image items of the `--fetch` outputs, in order, and their envelopes.

    Each must be a recorded `irr.fetch/1` output of this run (exit 2 otherwise). A candidate's
    page is the page item of the same candidate in the same envelope; an image without a
    candidate, or whose page was not fetched there, has no page.
    """
    hint = "pass an output that fetch.py wrote for this run (its path is in its summary)"
    sources: list[Source] = []
    refs: list[InputRef] = []
    for rel in fetches:
        path, ref = recorded(run, rel, FETCH_SCHEMA, hint)
        doc = read_envelope(path, FetchResult)
        if doc.run_id != run.run_id:
            raise BadInputError(f"{ref.path} is the output of another run", hint=hint)
        if ref not in refs:
            refs.append(ref)
        pages = _page_items(doc.result)
        if missing is not None and ref not in [m.fetch for m in missing]:
            missing.extend(pages_without_picture(doc.result, ref))
        for item in doc.result.items:
            if item.kind != "image" or item.outcome != "fetched" or item.body is None:
                continue
            page = pages.get(item.candidate) if item.candidate is not None else None
            sources.append(Source(item, ref, page.final_url if page else None, page))
    if len(sources) > MAX_MATCH_CANDIDATES:
        raise BadInputError(
            f"{len(sources)} candidate images; at most {MAX_MATCH_CANDIDATES} per call",
            hint="split the --fetch outputs over several calls",
        )
    return sources, refs


def _candidate_number(ref: CandidateRef) -> int:
    return int(ref.id[1:])


def pages_without_picture(result: FetchResult, ref: InputRef) -> list[PageWithoutPicture]:
    """The page-only candidates of one fetch output that have no compared row, with a reason
    (ADR-0020 section 2), in candidate-number order.

    A candidate is page-only there when the output holds its fetched page item and no item
    requested as its image URL (`found_on` set, `page_image_index` null). It has no compared
    row when no item of it is a fetched image with a body. The reason is the first that
    applies: `no_image_urls`, `not_requested`, `below_floor`, `not_fetched`.
    """
    pages = _page_urls(result)
    page_items = {
        item.candidate: item
        for item in result.items
        if item.candidate is not None and item.kind == "page" and item.requested_as == "page"
        and item.outcome == "fetched"
    }  # fmt: skip
    found: list[PageWithoutPicture] = []
    for candidate in sorted(pages, key=_candidate_number):
        own = [item for item in result.items if item.candidate == candidate]
        if any(
            i.found_on is not None and i.page_image_index is None and i.named_by is None
            for i in own
        ):
            continue  # the candidate names an image URL
        if any(i.kind == "image" and i.outcome == "fetched" and i.body is not None for i in own):
            continue
        pictures = [i for i in own if i.page_image_index is not None or i.named_by is not None]
        page = page_items.get(candidate)
        reason: PageReason
        if page is None or not page.image_urls:
            reason = "no_image_urls"
        elif not pictures:
            reason = "not_requested"
        elif any(i.outcome == "too_small" for i in pictures):
            reason = "below_floor"
        else:
            reason = "not_fetched"
        found.append(
            PageWithoutPicture(candidate=candidate, fetch=ref, page_url=pages[candidate],
                               reason=reason)
        )  # fmt: skip
    return found


# --- Classes ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Outcome:
    """The class one subject picture gives a candidate, with what led to it."""

    cls: MatchClass
    keyframe: int | None
    phash_distance: int | None
    dhash_distance: int
    flat: bool
    geometry: Any  # align.Geometry | None
    comparison: Any  # align.Comparison | None
    box: tuple[int, int, int, int] | None = None  # the overlap on the subject (x, y, w, h)
    reason: UnmatchedReason | None = None  # class `different` only (B-134)
    near_threshold: bool = False  # see align.near_threshold and match_model (B-106)
    overlay: bool = False  # a border overlay re-classed `near_duplicate` (ADR-0030 section 1)
    size: tuple[int, int] | None = None  # the subject picture's size (the mask's)
    sampled_from: int | None = None  # ADR-0030 section 4: a frame sampled near this keyframe ...
    frame_time_s: float | None = None  # ... at this time
    frame: InputRef | None = None  # ... decoded into the run

    @property
    def hash_close(self) -> bool:
        """Within the near-duplicate hash limits (a flat picture has no pHash: never)."""
        return (
            self.phash_distance is not None
            and self.phash_distance <= PHASH_MAX
            and self.dhash_distance <= DHASH_MAX
        )


def classify(align: Any, picture: Picture, sha: str, image: Image.Image, grey: Any) -> Outcome:
    """Steps 1-3 of ADR-0016 section 1 for one subject picture and one candidate image. The
    pixel rows of the class table are `align.pixel_class`; `identical` and the hash rows are
    decided here."""
    flat = picture.flat or is_flat(image)
    p_dist = None if flat else hamming(picture.phash, phash(image))
    d_dist = hamming(picture.dhash, dhash(image))
    if sha == picture.sha256:
        return Outcome("identical", picture.keyframe, p_dist, d_dist, flat, None, None,
                       size=picture.image.size, sampled_from=picture.sampled_from,
                       frame_time_s=picture.frame_time_s, frame=picture.frame)  # fmt: skip
    pair = align.align_pair(picture.grey, grey)
    geo, cmp = pair if pair is not None else (None, None)
    cls: MatchClass | None = None
    near = False
    overlay = False
    if geo is not None and cmp is not None:
        cls = align.pixel_class(geo, cmp)
        near = bool(align.near_threshold(geo, cmp))
        # ADR-0030 section 1: decided before any later near-limit test; a row near a limit by
        # the existing flags is never re-classed.
        if cls == "edited" and not near and align.is_overlay(geo, cmp):
            cls, overlay = "near_duplicate", True
        # ADR-0030 section 5: an `edited` row that is no overlay, with a small difference while
        # the rest meets its copy limit, is near a limit.
        if cls == "edited" and align.small_residual(geo, cmp):
            near = True
    reason: UnmatchedReason | None = None
    if cls is None:
        close = p_dist is not None and p_dist <= PHASH_MAX and d_dist <= DHASH_MAX
        cls = "near_duplicate" if close and not flat else "different"
        if cls == "different":
            reason = align.unmatched_reason(pair)
        elif cmp is None or not (cmp.tone_near or cmp.fallback == "tone"):
            near = False  # a hash class does not rest on the pixel comparison ...
        # ... unless the tone map refused or nearly reached the pair: another build can then
        # give it a pixel class (M4-14 audit), so the hash class keeps the flag.
    box = overlap_box(geo, picture.grey.shape, grey.shape) if geo is not None else None
    return Outcome(
        cls, picture.keyframe, p_dist, d_dist, flat, geo, cmp, box, reason, near, overlay,
        picture.image.size, picture.sampled_from, picture.frame_time_s, picture.frame,
    )  # fmt: skip


def overlap_box(
    geo: Any, subject_shape: tuple[int, ...], candidate_shape: tuple[int, ...]
) -> tuple[int, int, int, int] | None:
    """Where the candidate lies on the subject (x, y, w, h in subject pixels): the whole
    subject for `same_size` and `scaled`, else the candidate's corners mapped by the geometry's
    matrix (the candidate turned and mirrored back first) and clipped to the subject; None when
    nothing of it lies on the subject. It says which area two crops show (B-098), not that the
    pixels agree there."""
    s_h, s_w = int(subject_shape[0]), int(subject_shape[1])
    if geo.relation in ("same_size", "scaled"):
        return (0, 0, s_w, s_h)
    c_h, c_w = int(candidate_shape[0]), int(candidate_shape[1])
    if geo.quarter_turns % 2:
        c_w, c_h = c_h, c_w
    corners = np.array([[0, 0, 1], [c_w, 0, 1], [0, c_h, 1], [c_w, c_h, 1]], dtype=np.float64)
    mapped = corners @ np.asarray(geo.matrix, dtype=np.float64).T
    x0 = max(0, math.floor(float(np.min(mapped[:, 0]))))
    y0 = max(0, math.floor(float(np.min(mapped[:, 1]))))
    x1 = min(s_w, math.ceil(float(np.max(mapped[:, 0]))))
    y1 = min(s_h, math.ceil(float(np.max(mapped[:, 1]))))
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1 - x0, y1 - y0)


# How far a `different` comparison got (higher = closer to a match): a fallback reached a whole
# class that a safeguard refused, then aligned but the pixels differ, then not laid over at all.
_CLOSENESS: dict[str, int] = {"not_aligned": 0, "pixels_differ": 1, "safeguard_rejected": 2}


def _closeness(outcome: Outcome) -> int:
    """How far a `different` outcome got (`_CLOSENESS`; 0 without a reason)."""
    return _CLOSENESS.get(outcome.reason or "", 0)


def best(outcomes: Sequence[Outcome]) -> Outcome:
    """The outcome whose class comes first in ADR-0016's table (earliest keyframe on a tie).

    For a video whose every keyframe gives `different`, the keyframe whose comparison got
    closest (`_CLOSENESS`: refused by a safeguard, then aligned, then not laid over; the
    earliest keyframe on a tie) is reported with its reason, and the
    reason is `no_keyframe_near` when no keyframe could be laid over the candidate (every
    keyframe `not_aligned`) and none lies within the near-duplicate hash limits (ADR-0023
    section 4.1 as amended on 2026-11-11, B-134). A keyframe within the hash limits already
    makes the row `near_duplicate`, so a `different` row of a video otherwise names why its
    closest keyframe was not confirmed.
    """
    found = min(outcomes, key=lambda o: (CLASS_ORDER.index(o.cls), -_closeness(o), o.keyframe or 0))
    video = any(o.keyframe is not None for o in outcomes)
    if (
        found.cls == "different"
        and video
        and all(o.reason == "not_aligned" for o in outcomes)
        and not any(o.hash_close for o in outcomes)
    ):
        return replace(found, reason="no_keyframe_near")
    return found


def _round_db(value: float) -> float | None:
    return None if math.isinf(value) else round(value, 2)


def alignment(outcome: Outcome) -> Alignment | None:
    geo, cmp = outcome.geometry, outcome.comparison
    if geo is None or cmp is None:
        return None
    # `edited` and a border overlay were decided over the unflagged blocks (ADR-0030 section 1).
    psnr = cmp.psnr_unflagged_db if outcome.cls == "edited" or outcome.overlay else cmp.psnr_db
    return Alignment(
        relation=geo.relation,
        scale=round(geo.scale, 4),
        rotation_deg=round(geo.rotation_deg, 2) + 0.0,  # no negative zero
        overlap=round(geo.overlap, 4),
        covers_subject=geo.covers_subject,
        psnr_db=_round_db(psnr),
        inliers=geo.inliers,
        quarter_turns=geo.quarter_turns,
        mirrored=geo.mirrored,
        tone_gain=round(cmp.tone_gain, 3),
        tone_offset=round(cmp.tone_offset, 1) + 0.0,  # no negative zero
        overlap_box=outcome.box,
    )


def write_mask(
    run: RunDir,
    align: Any,
    outcome: Outcome,
    image_sha: str,
    size: tuple[int, int],
    subject_sha: str,
) -> LocalDifference:
    cmp = outcome.comparison
    data = align.mask_png(cmp, size)
    path = run.output_path(MASK_PATH.format(subject_sha8=subject_sha[:8], sha8=image_sha[:8]))
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, data)
    return LocalDifference(
        area=round(cmp.area, 4),
        bbox=cmp.bbox,
        blocks=cmp.blocks,
        mask=InputRef(path=run.relative(path), sha256=sha256_bytes(data)),
    )


def _review(review: ClaimReview) -> PageClaimReview:
    claim = review.claim_reviewed
    rating = review.rating
    return PageClaimReview(
        url=review.url,
        rating_alternate_name=rating.alternate_name if rating else None,
        rating_name=rating.name if rating else None,
        claim_reviewed=(
            UntrustedText(text=claim.text[:PAGE_REVIEW_CLAIM_CHARS]) if claim is not None else None
        ),
        date_published=review.date_published,
        image_urls=list(review.image_urls),
    )


def _reviews_complete(page: FetchItem) -> bool:
    """Whether the item lists all of the page's reviews, each read as far as a tag needs it. A
    claim that could not be read matters only beside a false-context rating, whose class depends
    on it (ADR-0038 section 3, M10-02), so an AI or edit rating keeps its tag."""
    if INCOMPLETE_REVIEW_NOTES & set(page.notes):
        return False
    if UNREAD_CLAIM_NOTE not in page.notes:
        return True
    for review in map(_review, page.claim_reviews):
        rating = review.rating_alternate_name or review.rating_name
        if (
            review.claim_reviewed is None
            and rating
            and classify_rating(rating.text) == FALSE_CONTEXT
        ):
            return False
    return True


def page_review_fields(source: Source) -> dict[str, Any]:
    """The ClaimReview fields of a row (ADR-0026 section 6, M5-04): the page's reviews and lead
    pictures, its final URL and the URL requested for the picture, for a picture that came from
    a fetched page with basis `listed` or `engine` (the page may stand for the picture); empty
    otherwise, so a `same_domain` picture never carries a page's review. They copy what the
    page states; the `FACTCHECK_MATCH` predicate decides whether it counts."""
    page = source.page
    if page is None or source.page_url is None:
        return {}
    if source.item.page_origin_basis not in ("listed", "engine"):
        return {}
    return {
        "page_claim_reviews": [_review(r) for r in page.claim_reviews],
        "page_lead_image_urls": list(page.lead_image_urls),
        "page_final_url": source.page_url,
        "image_requested_url": source.item.requested_url,
        "page_claim_reviews_complete": _reviews_complete(page),
    }


def compare_candidate(
    run: RunDir,
    align: Any,
    number: int,
    source: Source,
    pictures: Sequence[Picture],
    reuse: dict[str, Outcome | None] | None = None,
    *,
    subject_sha: str,
    sampler: FrameSampler | None = None,
) -> MatchCandidate:
    """Compare one fetched image with every subject picture; keep the best class.

    With `reuse`, the best outcome of each body (by sha256) is computed once per call and
    reused for later rows with the same body (None: an undecodable body); this changes no
    output (ADR-0020 section 2)."""
    body = source.item.body
    if body is None:  # pragma: no cover - candidate_sources keeps items with a body
        raise BadInputError(f"fetch item {source.item.requested_url} has no body")
    path = run.resolve_inside(body.path)
    if not path.is_file() or sha256_file(path) != body.sha256:
        raise BadInputError(
            f"fetched image {body.path} is missing or changed since {source.fetch.path} listed it",
            hint="fetch it again with fetch.py",
        )
    common: dict[str, Any] = {
        "id": f"M{number}",
        "image": InputRef(path=body.path, sha256=body.sha256),
        "fetch": source.fetch,
        "candidate": source.item.candidate,
        "page_url": source.page_url,
        "image_url": source.item.final_url or source.item.requested_url,
        "page_image_index": source.item.page_image_index,
        "named_by": source.item.named_by,  # ADR-0028 Q13
        "claim_review_index": source.item.claim_review_index,
        # B-096, B-112: why the page may stand for the picture, and the picture's own host
        "page_origin_basis": source.item.page_origin_basis if source.page_url else None,
        "image_final_url": source.item.final_url,
        **page_review_fields(source),
    }
    if reuse is not None and body.sha256 in reuse:
        cached = reuse[body.sha256]
    else:
        cached = _best_outcome(align, path, body.sha256, pictures, sampler)
        if reuse is not None:
            reuse[body.sha256] = cached
    if cached is None:  # not an image, or over the pixel limit
        return MatchCandidate(
            **common,
            cls="undecodable",
            keyframe=None,
            phash_distance=None,
            dhash_distance=None,
            alignment=None,
            local_difference=None,
            flat=False,
        )  # unmatched_reason null, near_threshold false: never compared
    outcome = cached
    local = None
    if outcome.cls == "edited":
        size = outcome.size
        if size is None:  # an Outcome made without one (tests): the subject picture's
            size = next(p for p in pictures if p.keyframe == outcome.keyframe).image.size
        local = write_mask(run, align, outcome, body.sha256, size, subject_sha)
    return MatchCandidate(
        **common,
        cls=outcome.cls,
        keyframe=outcome.keyframe,
        phash_distance=outcome.phash_distance,
        dhash_distance=outcome.dhash_distance,
        alignment=alignment(outcome),
        local_difference=local,
        flat=outcome.flat,
        unmatched_reason=outcome.reason,
        near_threshold=outcome.near_threshold,
        overlay=outcome.overlay,
        overlay_box=outcome.comparison.bbox if outcome.overlay else None,
        sampled_from=outcome.sampled_from,
        frame_time_s=outcome.frame_time_s,
        sampled_frame=outcome.frame,
    )


def _best_outcome(
    align: Any,
    path: Path,
    sha: str,
    pictures: Sequence[Picture],
    sampler: FrameSampler | None = None,
) -> Outcome | None:
    """The best outcome of one body over every subject picture; None when it does not decode.

    For a video (`sampler`), a body whose best keyframe outcome is `different`, `edited` or
    hash-only (`_samples_after`) is compared with the frames sampled around the keyframe
    nearest to it (ADR-0030 section 4; ADR-0032 Q9 for `edited` and hash-only); the best of them
    whose class ranks before the keyframes' (`CLASS_ORDER`; for a hash-only row, before
    `edited`: only a confirmed copy class replaces a copy) is kept (the earliest time on a tie),
    with the frame that gave it, else the keyframes' outcome. Motion between keyframes
    is not an edit, while a real local edit stays `edited` on every frame. A flagged outcome
    (the keyframes' or a sampled `different` one: another build can class it as a copy) never
    gives way to an unflagged `edited` one: a chosen `edited` frame then keeps the flag, so it
    gives no `LOCAL_EDIT` another build would not give ("Rows near a limit", B-106)."""
    try:
        image = open_image(path).convert("RGB")
    except BadInputError, RefusedError:  # not an image, or over the pixel limit
        return None
    grey = align.luminance(np.asarray(image))
    found = best([classify(align, p, sha, image, grey) for p in pictures])
    if sampler is None or not _samples_after(found):
        return found
    index = sampler.nearest(image, is_flat(image))
    sampled = [classify(align, p, sha, image, grey) for p in sampler.pictures(index)]
    # A hash-only row is a copy: only a confirmed copy class replaces it, never `edited`
    # (motion between frames is not an edit; ADR-0032 Q9 eases nothing else).
    rank = CLASS_ORDER.index("edited" if found.cls == "near_duplicate" else found.cls)
    better = [o for o in sampled if o.cls != "different" and CLASS_ORDER.index(o.cls) < rank]
    if not better:
        return found
    chosen = min(better, key=_sampled_rank)
    flagged = found.near_threshold or any(o.near_threshold for o in sampled if o.cls == "different")
    if chosen.cls == "edited" and flagged and not chosen.near_threshold:
        chosen = replace(chosen, near_threshold=True)
    return chosen


def _samples_after(found: Outcome) -> bool:
    """Whether the keyframes' best outcome is compared with the sampled frames (ADR-0030 section
    4; ADR-0032 Q9): a `different` outcome (no keyframe matches), an `edited` one (a frame
    between keyframes may differ from the nearest keyframe only where something moved), or a
    hash-only `near_duplicate` (no pixel comparison confirmed it; an overlay row was compared
    and is kept)."""
    if found.cls in ("different", "edited"):
        return True
    return found.cls == "near_duplicate" and not found.overlay


def _deciding_psnr(outcome: Outcome) -> float:
    """The PSNR a pixel class was decided on (over the unflagged blocks for `edited` and an
    overlay), 0 without a comparison."""
    cmp = outcome.comparison
    if cmp is None:
        return math.inf if outcome.cls == "identical" else 0.0
    return float(cmp.psnr_unflagged_db if outcome.cls == "edited" or outcome.overlay
                 else cmp.psnr_db)  # fmt: skip


def _sampled_rank(outcome: Outcome) -> tuple[int, bool, float, int, int, float]:
    """The best sampled frame (ADR-0030 section 4): the first class of ADR-0016's table, then a
    row not near a limit, then the highest deciding PSNR, the smallest hash distances, the
    earliest time."""
    return (
        CLASS_ORDER.index(outcome.cls),
        outcome.near_threshold,
        -_deciding_psnr(outcome),
        outcome.phash_distance if outcome.phash_distance is not None else 64,
        outcome.dhash_distance,
        outcome.frame_time_s or 0.0,
    )


def thresholds(align: Any) -> dict[str, float]:
    return {
        "area_scale_max": align.AREA_SCALE_MAX,
        "aspect_tolerance": align.ASPECT_TOLERANCE,
        "block_factor": align.BLOCK_FACTOR,
        "block_offset": align.BLOCK_OFFSET,
        "block_px": float(align.BLOCK_PX),
        "dhash_max": float(DHASH_MAX),
        "ecc_eps": align.ECC_EPS,
        "ecc_iterations": float(align.ECC_ITERATIONS),
        "ecc_levels": float(align.ECC_LEVELS),
        "ecc_side": float(align.ECC_SIDE),
        "fallback_psnr_db": align.FALLBACK_PSNR_DB,
        "flat_energy_ratio": 1e-6,
        "max_region": align.MAX_REGION,
        "max_rotation_deg": align.MAX_ROTATION_DEG,
        "near_edit_area": align.NEAR_EDIT_AREA,
        "near_psnr_db": align.NEAR_PSNR_DB,
        "near_region": align.NEAR_REGION,
        "min_inliers": float(align.MIN_INLIERS),
        "min_overlap": align.MIN_OVERLAP,
        "min_region": align.MIN_REGION,
        "orb_features": float(align.ORB_FEATURES),
        "overlay_max_area": align.OVERLAY_MAX_AREA,
        "phash_max": float(PHASH_MAX),
        "psnr_crop_db": align.PSNR_CROP_DB,
        "psnr_same_db": align.PSNR_SAME_DB,
        "ransac_reproj_px": align.RANSAC_REPROJ_PX,
        "reduced_side": float(align.REDUCED_SIDE),
        "refine_max_share": align.REFINE_MAX_SHARE,
        "refine_rounds": float(align.REFINE_ROUNDS),
        "sample_max_frames": float(MAX_SAMPLED_FRAMES),
        "sample_span_s": SAMPLE_STEPS * SAMPLE_STEP_S,
        "sample_step_s": SAMPLE_STEP_S,
        "support_cell_inliers": float(align.SUPPORT_CELL_INLIERS),
        "support_cells": float(align.SUPPORT_CELLS),
        "support_inner_band": align.SUPPORT_INNER_BAND,
        "support_inner_cells": float(align.SUPPORT_INNER_CELLS),
        "support_tolerance": align.SUPPORT_TOLERANCE,
        "tone_clip_high": align.TONE_CLIP_HIGH,
        "tone_clip_low": align.TONE_CLIP_LOW,
        "tone_fit_rounds": float(align.TONE_FIT_ROUNDS),
        "tone_gain_max": align.TONE_GAIN_MAX,
        "tone_gain_min": align.TONE_GAIN_MIN,
        "tone_trim": align.TONE_TRIM,
        "tone_trim_max": align.TONE_TRIM_MAX,
    }


def tools() -> dict[str, str]:
    import cv2

    return {
        # ADR-0026 section 6 (M5-04): the tables `FACTCHECK_MATCH` decides with; a record made
        # with other tables gives no tag.
        "factcheck_ratings_sha256": ratings_sha256(),
        # ADR-0031 section 2 (M6-27): the slug table of the same-article rule; a record made
        # with another one (or none) keeps the exact page comparison only.
        "factcheck_slugs_sha256": generic_slugs_sha256(),
        "factcheckers_sha256": factcheckers_sha256(),
        "numpy": np.__version__,
        "opencv": str(cv2.__version__),
        "pillow": importlib.metadata.version("pillow"),
    }


def out_path(run: RunDir, out: str | None, ref: InputRef) -> Path:
    path = run.output_path(out or DEFAULT_OUT.format(sha8=ref.sha256[:8]))
    for reserved in RESERVED_DIRS:
        if run.relative(path).casefold().startswith(reserved):
            raise RefusedError(f"--out may not point into {reserved}: {out}")
    return path


def every_fetch_output(run: RunDir) -> list[str]:
    """Every recorded `irr.fetch/1` output of the run (latest ledger line per path), sorted by
    path: the default of `--fetch` (ADR-0023 section 3.1, B-099). A timeline built from fewer
    outputs gives no counting `ORIGIN_TRACED`, `ORIGIN_AI` or `LOCAL_EDIT` on the board."""
    found = sorted(r.path for r in latest_records(run).values() if r.schema_ == FETCH_SCHEMA)
    if not found:
        raise BadInputError(
            "this run has no recorded irr.fetch/1 output", hint="run fetch.py first"
        )
    return found


def run_match(
    run: RunDir,
    *,
    fetches: Sequence[str] | None,
    file: str | None,
    out: str | None,
    reuse: bool = True,
) -> tuple[Envelope[MatchResult], Path]:
    align = _load_align()
    ref = choose_subject(run, file)
    path = out_path(run, out, ref)
    _, intake_ref = recorded(
        run, INTAKE_PATH, INTAKE_SCHEMA, "run intake.py first: match.py lists its record"
    )
    pictures, extra, video = subject_media(run, align, ref)
    sampler = FrameSampler(run, align, video, ref.sha256, pictures) if video else None
    if fetches is None:
        fetches = every_fetch_output(run)
    missing: list[PageWithoutPicture] = []
    sources, fetch_refs = candidate_sources(run, fetches, missing)
    cache: dict[str, Outcome | None] | None = {} if reuse else None
    candidates = [
        compare_candidate(
            run, align, n, source, pictures, cache, subject_sha=ref.sha256, sampler=sampler
        )
        for n, source in enumerate(sources, start=1)
    ]
    missing.sort(key=lambda m: (m.fetch.path, _candidate_number(m.candidate)))
    if len(missing) > MAX_MATCH_CANDIDATES:
        raise BadInputError(
            f"{len(missing)} pages without a picture; at most {MAX_MATCH_CANDIDATES} per call",
            hint="split the --fetch outputs over several calls",
        )
    result = MatchResult(
        subject=ref,
        candidates=candidates,
        thresholds=thresholds(align),
        tools=tools(),
        pages_without_picture=missing,
    )
    doc = Envelope[MatchResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[ref, intake_ref, *extra, *fetch_refs],
        params={"fetch": list(fetches), "file": ref.path},
        result=result,
    )
    run.write_output(path, doc)
    return doc, path


# --- CLI -------------------------------------------------------------------------------------


COPY_CLASSES: tuple[MatchClass, ...] = CLASS_ORDER[: CLASS_ORDER.index("different")]


def copies_line(result: MatchResult) -> str:
    """The summary's copy count (B-116): rows of a class above `different`, per class, and how
    many of them lie near a limit. Since M6-17 it is not the search's stop test (that is
    `firstseen.py`'s "copies that can decide", ADR-0030 section 9). A copy here is a pixel
    class, not a gate tag: a row near a limit gives no tag, and no class says which copy is
    older."""
    counts = {cls: sum(1 for c in result.candidates if c.cls == cls) for cls in COPY_CLASSES}
    total = sum(counts.values())
    if total == 0:
        return "copies: no copy found (no row above different)"
    shown = ", ".join(f"{cls} {n}" for cls, n in counts.items() if n)
    near = sum(1 for c in result.candidates if c.cls in COPY_CLASSES and c.near_threshold)
    return f"copies: {total} ({shown}" + (f"; {near} near a limit)" if near else ")")


def summary_lines(doc: Envelope[MatchResult]) -> list[str]:
    result = doc.result
    counts: dict[str, int] = {}
    for c in result.candidates:
        counts[c.cls] = counts.get(c.cls, 0) + 1
    shown = ", ".join(f"{cls} {counts[cls]}" for cls in CLASS_ORDER if cls in counts) or "none"
    lines = [f"subject: {result.subject.path}", f"candidates: {len(result.candidates)} ({shown})"]
    lines.append(copies_line(result))
    for c in result.candidates[:10]:
        where = c.page_url or c.image_url
        extra = f" mask {c.local_difference.mask.path}" if c.local_difference else ""
        index = f" #{c.page_image_index}" if c.page_image_index is not None else ""
        if c.named_by is not None:
            index = f" (named by ClaimReview {c.claim_review_index})"
        label: str = c.cls
        if c.cls == "different":
            label = f"different: {NOT_CONFIRMED} ({c.unmatched_reason})"
        mark = " (near a limit)" if c.near_threshold else ""
        if c.overlay:
            mark += " (overlay at the border)"
        if c.sampled_from is not None and c.frame_time_s is not None:
            mark += f" (frame at {c.frame_time_s:.3f} s, sampled near keyframe {c.sampled_from})"
        lines.append(f"{c.id} {label}{mark}{index}: {where[:120]}{extra}")
    if len(result.candidates) > 10:
        lines.append(f"... {len(result.candidates) - 10} more in the envelope")
    near = sum(1 for c in result.candidates if c.near_threshold)
    if near:
        lines.append(
            f"near a limit: {near} row(s) decided within {NEAR_NOTE}; another OpenCV build can "
            "decide them the other way"
        )
    if result.pages_without_picture:
        reasons = ("no_image_urls", "not_requested", "below_floor", "not_fetched")
        by = {r: sum(1 for m in result.pages_without_picture if m.reason == r) for r in reasons}
        lines.append(
            f"pages without a picture: {len(result.pages_without_picture)} ("
            + ", ".join(f"{r} {by[r]}" for r in reasons)
            + ")"
        )
    lines.append(
        "note: a class compares pixels; it does not say which copy is older (URLs are untrusted)"
    )
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="match.py",
        description=(
            "Compare the subject (an image, or each keyframe of a video) with every fetched "
            "image of the given irr.fetch/1 outputs (default: every one recorded in the run) "
            "and classify each pair by fixed rules "
            "(ADR-0016): identical (same file), recompressed (same size, same pixels within "
            "30 dB PSNR), resized (same aspect ratio), crop (a similarity transform, rotation "
            "up to 2 degrees, at least 20 % overlap), edited (aligned, one region of 0.5-50 % "
            "differs; a mask is written to match/diffs/), near_duplicate (not aligned, but the "
            "perceptual hashes are close; or, with overlay true and overlay_box, an edited pair "
            "whose one region touches the border and covers at most 5 %: a logo, a caption "
            "bar, a watermark), different (not confirmed as the same photo; "
            "unmatched_reason says why: no_keyframe_near, not_aligned, safeguard_rejected, "
            "pixels_differ), undecodable (the body is not a decodable "
            "image). A candidate turned by a quarter turn or mirrored is classed as its upright "
            "copy would be (alignment quarter_turns, mirrored). A pair without a pixel class "
            "is compared again with a much larger candidate reduced by area averaging, and "
            "with its tones mapped onto the subject's by one gain and offset (alignment "
            "tone_gain, tone_offset); these fallbacks give only recompressed, resized or crop. "
            "For a video, a candidate that matches no keyframe, or whose keyframe row is edited "
            "or near_duplicate by hashes only, is compared with frames decoded "
            "with ffmpeg every 0.25 s within 2 s of the keyframe nearest to it (at most 17, into "
            "match/frames/); a match gives the row keyframe null, sampled_from, frame_time_s and "
            "sampled_frame, when its class ranks before the keyframe row's (a hash-only row "
            "takes only a copy class): the copy shows the video near that time, not that the "
            "video was made from it or that no other frame shows it; a copy unlike every "
            "sampled frame was not found elsewhere in the video either way. Writes "
            "match/match-<sha8>.json."
        ),
        epilog=(
            "Meaning: a class says how two pictures relate pixel by pixel. edited says the two "
            "pictures differ in one region, not which one was changed. different: not confirmed "
            "as the same photo (reason); it does not prove the candidate is unrelated (a "
            "heavily cropped copy, or one turned by another angle, can land there). "
            "near_threshold true: the class was decided within 1.5 dB of its PSNR limit or 0.2 "
            "points of the 0.5 % region minimum, or by the tone-mapped fallback (decided, "
            "refused or nearly reached), or as an edited row (no overlay) whose difference covers "
            "at most 1.5 % while the rest meets its copy limit, where another OpenCV build can "
            "decide the other way; "
            "it does not say the class is wrong, and such a row gives no gate tag. "
            "quarter_turns and mirrored say how a copy lies over the subject, "
            "not which one was turned or mirrored. A pixel class (recompressed, resized, crop, "
            "edited) does not say the copies have the same tones or the same size; tone_gain "
            "and tone_offset say how the candidate's tones were mapped before the comparison. "
            "An edited copy that is also much larger, or whose tones also changed, is not "
            "recognised as an edit. No "
            "class says which copy is older or who published it first (firstseen.py). Flat "
            "pictures (one colour) are never near_duplicate. A page picture is a picture the page "
            "names; it says this page carries the file, not that it is the picture the engine "
            "matched (a row with page_image_index); pages_without_picture lists page-only "
            "candidates that were not compared, which says nothing about whether the page shows "
            "the picture. Exit codes: 2 a --fetch file that is "
            "not a recorded irr.fetch/1 output of this run, no recorded fetch output at all, a "
            "missing intake record or keyframes, a changed fetched file; 3 OpenCV not "
            "installed, or ffmpeg missing, failing or over its time budget when a video's frames "
            "are needed; 4 an --out path outside the rules or under match/diffs/ or "
            "match/frames/, or a decoded frame over the pixel limit."
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument(
        "--fetch",
        action="append",
        metavar="PATH",
        help=(
            "a recorded irr.fetch/1 output of this run (repeatable); default: every recorded "
            "one, sorted by path. A record made from fewer outputs is a partial timeline: the "
            "board does not count ORIGIN_TRACED, ORIGIN_AI or LOCAL_EDIT from it"
        ),
    )
    parser.add_argument("--file", metavar="input/NAME", help="subject file (default: the only one)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    doc, path = run_match(run, fetches=args.fetch, file=args.file, out=args.out)
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
