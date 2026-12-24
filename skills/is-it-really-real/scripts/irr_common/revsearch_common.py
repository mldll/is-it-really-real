"""Helpers shared by the reverse search scripts (`revsearch.py`, `browsersearch.py`; M3-15).

Choosing the subject file, writing its metadata-free upload copy (ADR-0014 decision 4),
normalising result URLs and turning an engine's hits into `irr.revsearch/1` candidates. Moved
from `revsearch.py` with unchanged behaviour, except that every title now loses its invisible
characters before it is cut (ADR-0019 section 5). No network and no browser: importing this
module loads neither `irr_common.http` nor Playwright.
"""

import unicodedata
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from irr_common.board_model import media_subject
from irr_common.board_store import load_board, subject_file
from irr_common.cli import BadInputError, IrrError
from irr_common.engines import Hit
from irr_common.envelope import InputRef, read_envelope
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.intake_model import KeyframesResult
from irr_common.jsonio import atomic_write_bytes
from irr_common.media import open_image, reencode_without_metadata, sniff_media_type
from irr_common.origin import normalize_origin
from irr_common.outputs import recorded_output
from irr_common.revsearch_model import MAX_URL_CHARS, Candidate
from irr_common.rundir import RunDir
from irr_common.untrusted import bounded_text, strip_invisible
from irr_common.urlforms import plain_host

UPLOAD_PATH = "search/upload/{sha8}.jpg"
KEYFRAMES_PATH = "intake/keyframes/{sha8}/keyframes.json"
KEYFRAMES_SCHEMA = "irr.keyframes/1"
TITLE_CHARS = 300  # characters kept of an engine-reported page title (untrusted)


# --- Subject ---------------------------------------------------------------------------------


def choose_subject(run: RunDir, file: str | None) -> InputRef:
    """The subject file named by `--file`, or the board's only subject file (exit 2 if several)."""
    if file is not None:
        return subject_file(run, file)
    files = media_subject(load_board(run), "this script").files
    if len(files) != 1:
        raise BadInputError(
            f"the board has {len(files)} subject files; name one with --file",
            hint="see `board.py show` for the subject files",
        )
    return subject_file(run, files[0].path)


def _media_type(run: RunDir, ref: InputRef) -> str | None:
    with run.resolve_inside(ref.path).open("rb") as handle:
        return sniff_media_type(handle.read(64))


def first_keyframe(run: RunDir, ref: InputRef) -> tuple[Path, InputRef]:
    """The first keyframe of a video subject and the recorded `keyframes.json` that lists it.

    Raises BadInputError (exit 2) when `intake.py` has not extracted keyframes for this file,
    the envelope is not a recorded output for it, or the frame file no longer matches.
    """
    rel = KEYFRAMES_PATH.format(sha8=ref.sha256[:8])
    path = run.resolve_inside(rel)
    hint = "run intake.py first: it extracts the keyframes of a video subject"
    if not path.is_file():
        raise BadInputError(f"no keyframes for the video {ref.path}: {rel} is missing", hint=hint)
    sha = sha256_file(path)
    if recorded_output(run, rel, sha, KEYFRAMES_SCHEMA) is None:
        raise BadInputError(f"{rel} is not a recorded keyframes output of this run", hint=hint)
    doc = read_envelope(path, KeyframesResult)
    if ref not in doc.inputs or not doc.result.frames:
        raise BadInputError(f"{rel} lists no keyframes of {ref.path}", hint=hint)
    frame = doc.result.frames[0]
    frame_path = run.resolve_inside(frame.path)
    if not frame_path.is_file() or sha256_file(frame_path) != frame.sha256:
        raise BadInputError(f"keyframe {frame.path} is missing or changed", hint=hint)
    return frame_path, InputRef(path=rel, sha256=sha)


def write_upload(run: RunDir, ref: InputRef) -> tuple[InputRef, bytes, list[InputRef]]:
    """Write the metadata-free copy of the subject (for a video, of its first keyframe) to
    `search/upload/<sha8>.jpg`: re-encoded without EXIF, XMP, IPTC or C2PA (ADR-0014 decision 4).
    Returns its reference, its bytes and the inputs it adds (the keyframes record)."""
    extra: list[InputRef] = []
    media_type = _media_type(run, ref)
    if media_type is not None and media_type.startswith("video/"):
        source, kf_ref = first_keyframe(run, ref)
        extra.append(kf_ref)
    else:
        source = run.resolve_inside(ref.path)
    data = reencode_without_metadata(open_image(source))
    upload_path = run.output_path(UPLOAD_PATH.format(sha8=ref.sha256[:8]))
    upload_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(upload_path, data)
    return InputRef(path=run.relative(upload_path), sha256=sha256_bytes(data)), data, extra


# --- URLs ----------------------------------------------------------------------------------


# Characters a URL copied from a browser never holds: controls (DEL included), format characters
# (right-to-left overrides, zero-width spaces), separators, private-use and unassigned code points.
_HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cn", "Zl", "Zp", "Zs"})


def normalise_url(raw: str) -> str | None:
    """`raw` with scheme and host lowercased and the fragment removed; None if it is not an
    absolute http or https URL with a host, is longer than MAX_URL_CHARS, has a user part, or
    holds a hidden or space character (`_HIDDEN_CATEGORIES`): such a URL could show one address
    to a reader and lead to another."""
    if len(raw) > MAX_URL_CHARS or any(
        unicodedata.category(ch) in _HIDDEN_CATEGORIES for ch in raw
    ):
        return None
    try:
        parts = urlsplit(plain_host(raw))
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host:
        return None
    host = f"[{host.lower()}]" if ":" in host else host.lower()  # IPv6 literals keep brackets
    netloc = host if port is None else f"{host}:{port}"
    if "@" in parts.netloc:
        return None  # a user part is never part of a result URL
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))


def display_domain(url: str) -> str:
    """The registrable domain of `url` for people to read, or its host when there is none."""
    try:
        return normalize_origin(f"domain:{url}").removeprefix("domain:")
    except IrrError:
        return urlsplit(url).hostname or ""


# --- Candidates ----------------------------------------------------------------------------


def candidates_from_hits(
    hits: list[Hit], engine: str, limit: int
) -> tuple[list[Candidate], list[str]]:
    """Candidates from an engine's hits, in order: URLs normalised as for an import, hits
    without a usable URL skipped with a warning, a page-less image already listed skipped, at
    most `limit` kept. Titles lose invisible characters (`strip_invisible`) and are cut to
    TITLE_CHARS; they stay untrusted text (M3-15)."""
    candidates: list[Candidate] = []
    warnings: list[str] = []
    images: set[str] = set()
    for number, hit in enumerate(hits, start=1):
        page_url = normalise_url(hit.page_url) if hit.page_url else None
        image_url = normalise_url(hit.image_url) if hit.image_url else None
        if page_url is None and image_url is None:
            warnings.append(f"result {number}: no usable page or image URL; skipped")
            continue
        if page_url is None and image_url in images:
            continue  # an image already listed with its page (URLs equal once normalised)
        if image_url is not None:
            images.add(image_url)
        if len(candidates) == limit:
            warnings.append(f"only the first {limit} results were kept")
            break
        rank = len(candidates) + 1
        title = bounded_text(strip_invisible(hit.title), TITLE_CHARS).text if hit.title else None
        title = title if title else None
        candidates.append(
            Candidate(
                id=f"K{rank}",
                engine=engine,
                rank=rank,
                page_url=page_url,
                image_url=image_url,
                page_domain=display_domain(page_url or image_url or ""),
                title=title,
                crawl_date=hit.crawl_date,
                imported=False,
            )
        )
    return candidates, warnings
