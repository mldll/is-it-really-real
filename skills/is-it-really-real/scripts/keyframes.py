# /// script
# requires-python = "==3.14.*"
# dependencies = ["numpy>=2.3.2", "pillow>=12.0", "pydantic>=2.12.2", "tldextract==5.4.0"]
# ///
"""Reduce a video subject file to a few still frames at scene changes (M2-05).

Pass 1 asks ffmpeg for the timestamps of frame 0 and of every frame whose scene score is above
`--scene` (no frame is written). Pass 2 extracts each candidate as a PNG, one ffmpeg call per
frame, into a temporary directory inside the run. Frames within `--dedupe` pHash bits of an
earlier kept frame are dropped; at most `--max-frames` are kept, spread evenly by time. Fill
frames close the gaps (ADR-0023 section 4.6): while two consecutive planned frames, or the last
one and the end of the video, lie more than 5 s apart, a frame in the middle of the widest gap
is added, up to `--max-frames` planned, so a pan across several scenes without a hard cut is
sampled along its length. Change frames follow a pan (ADR-0023 section 4.6 as amended on
2026-11-13): small grey frames (4 per second, at most 2,000) give the view's shift from frame to
frame, and a `change` frame is planned when the summed shift since the last planned frame
reaches 0.7 of the frame. A `change` or `fill` frame stays at the nearest small frame unless the
sharpest within 0.5 s is sharper by more than 5 %; then it moves to the nearest small frame
within 5 % of the sharpest (M7-08). The small frames
are the video's own luma, scaled by a named method (`motion_filter`), so ffmpeg builds give the
same ones. The kept PNGs and the `irr.keyframes/1` envelope go to `intake/keyframes/<sha8>/`.

ffprobe and ffmpeg only ever read the subject file itself: the container is sniffed from its
first bytes (MP4, QuickTime, WebM), the demuxer is forced to match it and the only protocol
allowed is `file`, so a playlist or concat file cannot make them open URLs or other files.

Meaning: keyframes are samples. A scene missing from them was not checked; it was not found to
be absent. `creation_time` is a container field anyone can set: it is not evidence of when the
video was made. Hashes of the frames are reproducible with the same ffmpeg build only. For a YUV
video, the planned times were the same on the builds measured in M7-08 (ffmpeg 6.1 and 9.0), with
two exceptions: a video stored as RGB, whose small frames each build converts by its own
coefficients, can get other `change` and `fill` times; and any frame but the first, at the
`--dedupe` distance from an earlier one, can be dropped on one build only, since deduplication
reads the extracted PNGs.

Example:
    uv run scripts/keyframes.py --run irr-runs/20260101T000000Z-1a2b3c4d --file input/clip.mp4
"""

import argparse
import contextlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal

import irr_common
import numpy as np
from irr_common import envelope
from irr_common.board_store import subject_file
from irr_common.cli import (
    BadInputError,
    ExitCode,
    RefusedError,
    UnavailableError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope, InputRef
from irr_common.hashing import sha256_file
from irr_common.intake_model import (
    CODEC_RE,
    FFMPEG_VERSION_RE,
    MAX_CREATION_TIME_CHARS,
    MAX_KEYFRAMES,
    Keyframe,
    KeyframesResult,
    VideoInfo,
)
from irr_common.media import open_image, sniff_media_type
from irr_common.perceptual import hamming, image_hashes
from irr_common.rundir import RunDir
from irr_common.tools import ToolOutputError, install_hint, run_tool
from irr_common.untrusted import bounded_text, matches
from irr_common.video_frames import DEMUXERS as DEMUXERS
from irr_common.video_frames import INPUT_GUARD as INPUT_GUARD
from numpy.typing import NDArray

SCHEMA = "irr.keyframes/1"
TOOL = "keyframes"

MAX_DURATION_S = 3 * 3600
MAX_FRAME_PIXELS = 50_000_000
FFPROBE_TIMEOUT_S = 60
FFMPEG_TIMEOUT_S = 600  # pass 1, and again all pass-2 calls together
VERSION_TIMEOUT_S = 30  # waits only on a slow or hung start (as metadata.py, exiftool -ver)
MAX_CANDIDATES = MAX_KEYFRAMES  # scene-change timestamps read from pass 1
FFPROBE_MAX_OUTPUT_BYTES = 4 * 1024 * 1024
FFMPEG_MAX_OUTPUT_BYTES = 1024 * 1024  # pass 1 prints about 60 bytes per selected frame

DEFAULT_SCENE = 0.30
DEFAULT_MAX_FRAMES = 40
DEFAULT_DEDUPE = 6
THIN_FACTOR = 3  # pass 2 extracts at most THIN_FACTOR * max_frames frames
MAX_GAP_S = 5.0  # ADR-0023 s4.6: fill frames until no gap between planned frames exceeds this
# Change frames (ADR-0023 section 4.6 as amended on 2026-11-13, M4-15): a pan has no scene cut,
# so the view's drift is followed on small grey frames sampled at MOTION_FPS (fewer for long
# videos, at most MOTION_MAX_FRAMES); a `change` frame is planned when the view has moved by
# CHANGE_SHIFT of the frame since the last planned frame (0.7 gave a frame in each of the five
# scenes of the M3-08 pan video, where fill frames alone covered four, M4-06).
MOTION_FPS = 4.0
MOTION_MAX_FRAMES = 2000
MOTION_SIDE = 128  # px, square: rotation and aspect ratio do not matter for the drift
CHANGE_SHIFT = 0.7
SHARP_WINDOW_S = 0.5  # a change or fill frame may move to a sharper sample within this
# ... but only when that sample is sharper than the nearest one by more than this fraction
# (M7-08, ADR-0023 section 4.6 as amended on 2026-12-09): near-ties ordered differently by two
# ffmpeg builds (0.1 % and 0.2 % apart in M7-06) keep the planned time. Before the motion
# filter was pinned, one sample's sharpness differed by up to 2.3 % between builds.
SHARP_MARGIN = 0.05
MOTION_MAX_OUTPUT_BYTES = MOTION_MAX_FRAMES * MOTION_SIDE * MOTION_SIDE + 1024
# Pass 2 seeks this far before a candidate's time, so rounding of the seek position can never
# skip the candidate frame (frames are much further apart than this).
SEEK_MARGIN_S = 0.0005
_clock = time.monotonic  # the pass-2 budget clock (tests replace it)
FRAME_NAME = "kf-{index:04d}.png"
DEFAULT_OUT = "intake/keyframes/{sha8}/keyframes.json"

# Demuxer forced per sniffed container and the protocol guard: shared with `match.py`'s frame
# sampling (`irr_common.video_frames`, M6-19).

FFMPEG_MIN_VERSION = (5, 1)
# libavutil's log text for a frame refused by `-max_pixels` (pinned by the mixed-resolution test).
# If a build words it differently, pass 1 skips such frames silently; `check_frame_size` still
# refuses any oversized PNG in pass 2.
MAX_PIXELS_MESSAGE = b"exceeds specified max pixel count"
_RELEASE_RE = re.compile(r"^n?([0-9]{1,3})\.([0-9]{1,3})")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_FRAME_FILE_RE = re.compile(r"^kf-[0-9]{4}\.png$")
_FRAME_LINE_RE = re.compile(r"^frame:\s*\d+\s+pts:\s*(\S+)\s+pts_time:\s*(\S+)")
_RATE_RE = re.compile(r"^([0-9]{1,12})/([0-9]{1,12})$")

Reason = Literal["first", "scene", "fill", "change"]


@dataclass(frozen=True)
class Probe:
    """What ffprobe reported about the first video stream, and how to address it."""

    info: VideoInfo
    stream_index: int
    time_base: Fraction


@dataclass(frozen=True)
class Candidate:
    """A time to extract a frame at, and why."""

    time_s: float
    reason: Reason


@dataclass(frozen=True)
class Extracted:
    candidate: Candidate
    path: Path
    phash: str
    dhash: str


# --- Tools ----------------------------------------------------------------------------------


def find_tool(name: str) -> str:
    """Path of ffmpeg or ffprobe on PATH; UnavailableError (exit 3) with the install hint."""
    path = shutil.which(name)
    if path is None:
        raise UnavailableError(f"{name} not found", hint=install_hint("ffmpeg"))
    return path


def _first_line(data: bytes) -> str:
    lines = data.decode("utf-8", "replace").strip().splitlines()
    return lines[0][:200] if lines else "no message"


def _run(args: list[str], *, timeout_s: float, max_output_bytes: int, what: str) -> bytes:
    """Run a tool; return stdout. A tool that hangs, floods or cannot start is exit 3."""
    hint = install_hint("ffmpeg")
    try:
        done = run_tool(args, timeout_s=timeout_s, max_output_bytes=max_output_bytes)
    except subprocess.TimeoutExpired as err:
        raise UnavailableError(f"{what} timed out after {timeout_s:.0f}s", hint=hint) from err
    except (OSError, ToolOutputError) as err:
        raise UnavailableError(f"{what} cannot run: {err}", hint=hint) from err
    if MAX_PIXELS_MESSAGE in done.stderr:
        # The decoder met a frame larger than the header said (the size changes mid-stream)
        # and refused it (`-max_pixels`); ffmpeg may still exit 0 having skipped it.
        raise RefusedError(
            f"video frames over the limit of {MAX_FRAME_PIXELS} pixels appear in the stream",
            hint="the size limit bounds the PNG files written into the run",
        )
    if done.returncode != 0:
        raise UnavailableError(
            f"{what} failed (exit {done.returncode}): {_first_line(done.stderr)}", hint=hint
        )
    return done.stdout


def ffmpeg_version(ffmpeg: str) -> str:
    """The version token of `ffmpeg -version` ("6.1.1-3ubuntu5"), or "unknown".

    A release older than FFMPEG_MIN_VERSION is UnavailableError (exit 3); a build whose token
    names no release (a git snapshot such as "N-112345-g...") is accepted.
    """
    out = _run(
        [ffmpeg, "-hide_banner", "-version"],
        timeout_s=VERSION_TIMEOUT_S,
        max_output_bytes=64 * 1024,
        what="ffmpeg -version",
    )
    words = out.decode("utf-8", "replace").split()
    if (
        len(words) >= 3
        and words[:2] == ["ffmpeg", "version"]
        and matches(FFMPEG_VERSION_RE, words[2])
    ):
        release = _RELEASE_RE.match(words[2])
        if release and (int(release.group(1)), int(release.group(2))) < FFMPEG_MIN_VERSION:
            raise UnavailableError(
                f"ffmpeg {words[2]} is older than "
                f"{'.'.join(map(str, FFMPEG_MIN_VERSION))} (needed for -fps_mode)",
                hint=install_hint("ffmpeg"),
            )
        return words[2]
    return "unknown"


def _url(path: Path) -> str:
    # The `file:` prefix keeps a name that starts with `-` or holds a colon from being read as
    # an option or another protocol.
    return "file:" + str(path.absolute())


# --- ffprobe --------------------------------------------------------------------------------


def ffprobe_json(ffprobe: str, path: Path, media_type: str) -> dict[str, Any]:
    """ffprobe's JSON for `path`, read with the demuxer forced for `media_type`.

    A file ffprobe cannot read as that container is BadInputError (exit 2); a hanging,
    flooding or failing tool, or output that is not JSON, is UnavailableError (exit 3).
    """
    args = [
        ffprobe,
        "-hide_banner",
        "-v",
        "error",
        *INPUT_GUARD,
        *DEMUXERS[media_type],
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-i",
        _url(path),
    ]
    hint = install_hint("ffmpeg")
    try:
        done = run_tool(
            args, timeout_s=FFPROBE_TIMEOUT_S, max_output_bytes=FFPROBE_MAX_OUTPUT_BYTES
        )
    except subprocess.TimeoutExpired as err:
        raise UnavailableError(f"ffprobe timed out after {FFPROBE_TIMEOUT_S}s", hint=hint) from err
    except (OSError, ToolOutputError) as err:
        raise UnavailableError(f"ffprobe cannot run: {err}", hint=hint) from err
    if done.returncode != 0:
        raise BadInputError(
            f"ffprobe cannot read {path.name} as {media_type}: {_first_line(done.stderr)}",
            hint="keyframes reads MP4, QuickTime and WebM files",
        )
    try:
        doc = json.loads(done.stdout.decode("utf-8", "replace"))
    except (ValueError, RecursionError) as err:
        raise UnavailableError(f"ffprobe output is not JSON: {err}", hint=hint) from err
    if not isinstance(doc, dict):
        raise UnavailableError("ffprobe output is not a JSON object", hint=hint)
    return doc


def _number(value: object) -> float | None:
    """A finite number from ffprobe's JSON (numbers or numeric strings), else None."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _integer(value: object) -> int | None:
    """An integer from ffprobe's JSON (not a bool, float or string), else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _rate(value: object) -> Fraction | None:
    """A positive `N/D` rational from ffprobe ("25/1", "1/12800"), else None ("0/0")."""
    match = _RATE_RE.fullmatch(value) if isinstance(value, str) else None
    if match is None or int(match.group(2)) == 0 or int(match.group(1)) == 0:
        return None
    return Fraction(int(match.group(1)), int(match.group(2)))


def _rotation(stream: dict[str, Any]) -> int:
    """Degrees clockwise the frames are turned for display (0 when none is stated).

    ffprobe reports the display matrix rotation counter-clockwise; the older `rotate` tag is
    clockwise.
    """
    for item in stream.get("side_data_list") or []:
        if isinstance(item, dict) and (degrees := _number(item.get("rotation"))) is not None:
            return -round(degrees) % 360
    tags = stream.get("tags")
    if isinstance(tags, dict) and (degrees := _number(tags.get("rotate"))) is not None:
        return round(degrees) % 360
    return 0


def _creation_time(doc: dict[str, Any], stream: dict[str, Any]) -> str | None:
    for holder in (doc.get("format"), stream):
        tags = holder.get("tags") if isinstance(holder, dict) else None
        if isinstance(tags, dict) and isinstance(tags.get("creation_time"), str):
            return str(tags["creation_time"])
    return None


def parse_probe(doc: dict[str, Any], ffmpeg_version: str) -> Probe:
    """The first video stream of ffprobe's JSON `doc` (cover pictures are not video).

    BadInputError (exit 2) when there is no video stream, or its size, time base or duration
    is missing or not positive. Does not check the limits (`check_limits`).
    """
    streams = doc.get("streams")
    stream = next(
        (
            item
            for item in (streams if isinstance(streams, list) else [])
            if isinstance(item, dict)
            and item.get("codec_type") == "video"
            and not (
                isinstance(item.get("disposition"), dict)
                and item["disposition"].get("attached_pic")
            )
        ),
        None,
    )
    if stream is None:
        raise BadInputError("no video stream in the file")
    index, width, height = (_integer(stream.get(key)) for key in ("index", "width", "height"))
    if index is None or width is None or height is None:
        raise BadInputError("ffprobe reports no frame size for the video stream")
    if width < 1 or height < 1 or index < 0:
        raise BadInputError(f"invalid video stream: index {index}, size {width}x{height}")
    time_base = _rate(stream.get("time_base"))
    if time_base is None:
        raise BadInputError("ffprobe reports no time base for the video stream")
    fmt = doc.get("format")
    duration = _number(stream.get("duration"))
    if duration is None or duration <= 0:
        duration = _number(fmt.get("duration")) if isinstance(fmt, dict) else None
    if duration is None or duration <= 0:
        raise BadInputError("the video's duration is unknown")
    rotation = _rotation(stream)
    if rotation in (90, 270):
        width, height = height, width
    codec = stream.get("codec_name")
    fps = _rate(stream.get("avg_frame_rate"))
    created = _creation_time(doc, stream)
    info = VideoInfo(
        duration_s=round(duration, 3) or 0.001,
        width=width,
        height=height,
        codec=codec if isinstance(codec, str) and matches(CODEC_RE, codec) else "unknown",
        fps=round(float(fps), 3) if fps is not None and float(fps) >= 0.001 else None,
        rotation=rotation,
        creation_time=(
            bounded_text(created, MAX_CREATION_TIME_CHARS).text if created is not None else None
        ),
        ffmpeg_version=ffmpeg_version,
    )
    return Probe(info=info, stream_index=index, time_base=time_base)


def check_limits(info: VideoInfo) -> None:
    """RefusedError (exit 4) for a video longer than MAX_DURATION_S or frames over the limit."""
    if info.duration_s > MAX_DURATION_S:
        raise RefusedError(
            f"video too long: {info.duration_s:.0f}s (limit {MAX_DURATION_S}s)",
            hint="cut the part to check into a shorter clip first",
        )
    pixels = info.width * info.height
    if pixels > MAX_FRAME_PIXELS:
        raise RefusedError(
            f"video frames too large: {info.width}x{info.height} = {pixels} pixels "
            f"(limit {MAX_FRAME_PIXELS})",
            hint="the size limit bounds the PNG files written into the run",
        )


# --- Pass 1: scene-change timestamps --------------------------------------------------------


def _input_args(media_type: str, path: Path) -> list[str]:
    # `-max_pixels` makes the decoder refuse frames larger than the limit, also when the frame
    # size changes after the header ffprobe read (`_run` turns that into exit 4). Rotation is
    # applied by ffmpeg's default autorotate: newer builds parse `-autorotate` as a flag without
    # a value, so the old `-autorotate 1` made them read `1` as an output file.
    return [
        *INPUT_GUARD,
        *DEMUXERS[media_type],
        "-max_pixels",
        str(MAX_FRAME_PIXELS),
        "-i",
        _url(path),
    ]


def _ffmpeg_base(ffmpeg: str) -> list[str]:
    return [ffmpeg, "-nostdin", "-hide_banner", "-v", "error"]


def parse_scene_output(out: bytes, time_base: Fraction) -> list[float]:
    """Times (s) of the frames `metadata=print` listed, sorted and unique.

    Times past the stated duration are kept: the duration comes from the file's header, and a
    stream that runs longer must not hide its later scenes (only `lavfi.scene_score` is
    printed, so the file's own frame metadata cannot add lines).

    The time is `pts * time_base`, exact, unless it disagrees with the printed `pts_time`
    (which ffmpeg rounds to 6 significant digits); then the printed value is used.
    """
    times: set[float] = set()
    for line in out.decode("utf-8", "replace").splitlines():
        match = _FRAME_LINE_RE.match(line)
        if match is None:
            continue
        printed = _number(match.group(2))
        try:
            exact: float | None = float(int(match.group(1)) * time_base)
        except ValueError:  # NOPTS
            exact = None
        if exact is not None and (
            printed is None or abs(exact - printed) <= max(1e-6, 1e-5 * abs(exact))
        ):
            times.add(max(0.0, exact))
        elif printed is not None:
            times.add(max(0.0, printed))
    return sorted(times)


def scene_times(
    ffmpeg: str, path: Path, media_type: str, probe: Probe, scene: float
) -> tuple[list[float], bool]:
    """Pass 1: times of frame 0 and of frames with a scene score above `scene`.

    No frame is written. At most MAX_CANDIDATES times are returned (the first by time); the
    flag is true when ffmpeg found more.
    """
    args = [
        *_ffmpeg_base(ffmpeg),
        *_input_args(media_type, path),
        "-map",
        f"0:{probe.stream_index}",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        f"select='eq(n,0)+gt(scene,{scene:.6f})',metadata=print:key=lavfi.scene_score:file=-",
        "-fps_mode",
        "passthrough",
        # One more than is kept tells whether there were more; ffmpeg stops decoding there.
        "-frames:v",
        str(MAX_CANDIDATES + 1),
        "-f",
        "null",
        "-",
    ]
    out = _run(
        args,
        timeout_s=FFMPEG_TIMEOUT_S,
        max_output_bytes=FFMPEG_MAX_OUTPUT_BYTES,
        what="ffmpeg scene detection",
    )
    times = parse_scene_output(out, probe.time_base)
    return times[:MAX_CANDIDATES], len(times) > MAX_CANDIDATES


# --- Pass 1b: the view's drift (M4-15) ---------------------------------------------------


@dataclass(frozen=True)
class Sample:
    """One small grey frame of the motion pass: its time, its shift from the previous sample
    (pixels of a MOTION_SIDE square) and its sharpness (variance of the Laplacian)."""

    time_s: float
    dx: float
    dy: float
    sharpness: float


def motion_fps(duration_s: float) -> float:
    """MOTION_FPS, lowered so a long video gives at most MOTION_MAX_FRAMES samples."""
    if duration_s <= 0:
        return MOTION_FPS
    return min(MOTION_FPS, MOTION_MAX_FRAMES / duration_s)


def phase_shift(a: NDArray[np.float64], b: NDArray[np.float64]) -> tuple[float, float]:
    """The translation (dx, dy) that best lays `b` over `a` (phase correlation with a Hann
    window, whole pixels, wrapped to +-half the side). A translation, not a measure of whether
    the frames show the same thing."""
    h, w = a.shape
    window = np.outer(np.hanning(h), np.hanning(w))
    fa = np.fft.fft2((a - a.mean()) * window)
    fb = np.fft.fft2((b - b.mean()) * window)
    cross = fa * np.conj(fb)
    cross /= np.maximum(np.abs(cross), 1e-12)
    row, col = np.unravel_index(int(np.argmax(np.fft.ifft2(cross).real)), (h, w))
    dy = int(row) - (h if int(row) > h // 2 else 0)
    dx = int(col) - (w if int(col) > w // 2 else 0)
    return float(dx), float(dy)


def sharpness(frame: NDArray[np.float64]) -> float:
    """Variance of the 4-neighbour Laplacian: low on a frame blurred by motion."""
    lap = (
        frame[1:-1, :-2] + frame[1:-1, 2:] + frame[:-2, 1:-1] + frame[2:, 1:-1]
        - 4.0 * frame[1:-1, 1:-1]
    )  # fmt: skip
    return float(lap.var())


def samples_from_frames(frames: NDArray[np.uint8], fps: float) -> list[Sample]:
    """Samples of consecutive small grey frames taken at `fps` from the start."""
    out: list[Sample] = []
    previous: NDArray[np.float64] | None = None
    for i, raw in enumerate(frames):
        frame = raw.astype(np.float64)
        dx, dy = (0.0, 0.0) if previous is None else phase_shift(previous, frame)
        out.append(Sample(round(i / fps, 6), dx, dy, sharpness(frame)))
        previous = frame
    return out


def motion_filter(fps: float) -> str:
    """The motion pass's filter chain for a sample rate of `fps` (M7-08).

    Every choice that ffmpeg would otherwise make for itself is named, so builds give the same
    small frames: the `fps` filter's rounding, the scaler (`area`, with exact rounding), and one
    range on both sides of the scaler, which keeps it in YUV. The luma plane is then taken as
    it is (`extractplanes=y`). A conversion to gray would expand TV-range luma to full range,
    and ffmpeg 6.1 and 9.0 do that by different formulas (M7-08: up to 8 grey levels on a
    bt709 video). Same frames on two builds hold for YUV videos; an RGB video is converted to
    YUV by the build's own coefficients, which can differ by one grey level.
    """
    side = MOTION_SIDE
    return (
        f"fps=fps={fps:.6f}:round=near,"
        f"scale={side}:{side}:flags=area+accurate_rnd+bitexact:in_range=pc:out_range=pc,"
        "format=yuv420p,extractplanes=y"
    )


def motion_samples(ffmpeg: str, path: Path, media_type: str, probe: Probe) -> list[Sample]:
    """Pass 1b: small grey frames at `motion_fps` (no file written), as samples."""
    fps = motion_fps(probe.info.duration_s)
    side = MOTION_SIDE
    args = [
        *_ffmpeg_base(ffmpeg),
        *_input_args(media_type, path),
        "-map",
        f"0:{probe.stream_index}",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        motion_filter(fps),
        "-frames:v",
        str(MOTION_MAX_FRAMES),
        "-f",
        "rawvideo",
        "-",
    ]
    raw = _run(
        args,
        timeout_s=FFMPEG_TIMEOUT_S,
        max_output_bytes=MOTION_MAX_OUTPUT_BYTES,
        what="ffmpeg motion pass",
    )
    count = len(raw) // (side * side)
    frames = np.frombuffer(raw[: count * side * side], dtype=np.uint8).reshape(count, side, side)
    return samples_from_frames(frames, fps)


def change_times(samples: list[Sample], planned: list[float]) -> list[float]:
    """Times where the view has drifted by CHANGE_SHIFT of the frame (in either direction)
    since the last planned or change time: the drift is summed from sample to sample and
    restarts at each planned time (`planned`: first and scene times) and at each change time.
    Says the camera moved on, not that the scene changed."""
    limit = CHANGE_SHIFT * MOTION_SIDE
    marks = sorted(planned)
    times: list[float] = []
    cx = cy = 0.0
    m = 0
    for sample in samples[1:]:
        cut = False
        while m < len(marks) and marks[m] <= sample.time_s:
            cx = cy = 0.0
            cut = cut or m > 0  # a later mark is a scene cut; the first is frame 0
            m += 1
        if cut:  # the shift across a cut compares two scenes: it is not a drift
            continue
        cx += sample.dx
        cy += sample.dy
        if abs(cx) > limit or abs(cy) > limit:
            times.append(sample.time_s)
            cx = cy = 0.0
    return times


def sharpest_near(time_s: float, samples: list[Sample], duration_s: float) -> float:
    """The time of the nearest sample within SHARP_WINDOW_S of `time_s` whose sharpness is
    within SHARP_MARGIN of the sharpest there (the earlier on a tie), or `time_s` when no
    sample lies there; never past `duration_s`.

    So the sample nearest to `time_s` stays unless another is sharper by more than the margin:
    a near-tie that ffmpeg builds could order either way keeps the planned time (M7-08). A
    sharper sample is a less blurred view, not a more relevant one.
    """
    near = [s for s in samples if abs(s.time_s - time_s) <= SHARP_WINDOW_S]
    if not near:
        return time_s
    sharpest = max(s.sharpness for s in near)
    contenders = [s for s in near if s.sharpness * (1 + SHARP_MARGIN) >= sharpest]
    best = min(contenders, key=lambda s: (abs(s.time_s - time_s), s.time_s))
    return min(best.time_s, duration_s) if duration_s > 0 else best.time_s


# --- Selection ------------------------------------------------------------------------------


def spread_by_time(times: list[float], k: int) -> list[int]:
    """Indices (sorted) of `k` of the sorted `times`, spread evenly from the first to the last.

    For each of `k` evenly spaced target times the nearest time not yet taken is chosen (the
    earlier one on a tie), so the first time is always kept. All indices when `k >= len(times)`.
    """
    n = len(times)
    if k >= n:
        return list(range(n))
    if k <= 0:
        return []
    first, last = times[0], times[-1]
    taken: set[int] = set()
    for i in range(k):
        target = first if k == 1 else first + (last - first) * i / (k - 1)
        best = min(
            (j for j in range(n) if j not in taken), key=lambda j: (abs(times[j] - target), j)
        )
        taken.add(best)
    return sorted(taken)


def plan_candidates(
    times: list[float],
    duration_s: float,
    max_frames: int,
    samples: list[Sample] | None = None,
) -> tuple[list[Candidate], bool]:
    """Candidates to extract (time order) and whether any were left out for the limit.

    Scene times are thinned to THIN_FACTOR * max_frames (frame 0 kept). Then maximum-gap fill
    (ADR-0023 section 4.6, B-105): while two consecutive planned times, or the last one and
    `duration_s`, lie more than MAX_GAP_S apart and fewer than `max_frames` candidates are
    planned, a fill frame is added in the middle of the widest such gap (the earliest on a tie;
    times rounded to 6 decimals). Fill frames say where the video was sampled, not that
    anything changed there; deduplication runs on the extracted frames afterwards. With
    `samples` (the motion pass, M4-15), `change` frames (`change_times`) are planned with
    the scene times, and change and fill frames then move to a sample within SHARP_WINDOW_S,
    the nearest unless another is sharper by more than SHARP_MARGIN (`sharpest_near`), so a gap
    can reach MAX_GAP_S + SHARP_WINDOW_S; first and scene frames stay at their times.
    """
    budget = THIN_FACTOR * max_frames
    candidates = [Candidate(t, "first" if i == 0 else "scene") for i, t in enumerate(times)]
    if samples:
        candidates += [Candidate(t, "change") for t in change_times(samples, times)]
        candidates.sort(key=lambda c: (c.time_s, c.reason != "first"))
    keep = spread_by_time([c.time_s for c in candidates], budget)
    planned = [candidates[i] for i in keep]
    thinned = len(keep) < len(candidates)
    planned += fill_gaps([c.time_s for c in planned], duration_s, max_frames)
    if samples:  # change and fill frames move to the sharpest moment near them
        planned = [
            Candidate(sharpest_near(c.time_s, samples, duration_s), c.reason)
            if c.reason in ("change", "fill")
            else c
            for c in planned
        ]
    planned.sort(key=lambda c: (c.time_s, c.reason != "first"))
    return planned, thinned


def fill_gaps(times: list[float], duration_s: float, max_frames: int) -> list[Candidate]:
    """Fill candidates for the sorted planned `times` (see `plan_candidates`): each in the middle
    of the widest gap above MAX_GAP_S, the gap from the last time to `duration_s` included,
    until no gap exceeds it or `max_frames` times are planned."""
    points = sorted(times)
    fills: list[Candidate] = []
    while points and len(points) < max_frames:
        edges = [*points, max(duration_s, points[-1])]
        gaps = [(edges[i + 1] - edges[i], -i) for i in range(len(edges) - 1)]
        width, neg = max(gaps)
        if width <= MAX_GAP_S:
            break
        i = -neg
        t = round(edges[i] + width / 2, 6)
        if t <= edges[i]:  # pragma: no cover - a gap above MAX_GAP_S has a distinct middle
            break
        points.insert(i + 1, t)
        fills.append(Candidate(t, "fill"))
    return fills


def dedupe_frames(frames: list[Extracted], distance: int) -> tuple[list[Extracted], int]:
    """Frames (time order) farther than `distance` pHash bits from every earlier kept frame,
    and how many were dropped."""
    kept: list[Extracted] = []
    for frame in frames:
        if all(hamming(frame.phash, other.phash) > distance for other in kept):
            kept.append(frame)
    return kept, len(frames) - len(kept)


# --- Pass 2: frames -------------------------------------------------------------------------


def extract_frame(
    ffmpeg: str,
    path: Path,
    media_type: str,
    probe: Probe,
    time_s: float,
    target: Path,
    timeout_s: float,
) -> bool:
    """Write the first frame at or after `time_s` as an RGB PNG to `target`; False if none.

    Input-side seeking is accurate: ffmpeg decodes from the keyframe before `time_s` and drops
    the frames before it. Rotation is applied (ffmpeg's default autorotate).
    """
    args = [
        *_ffmpeg_base(ffmpeg),
        "-ss",
        f"{max(0.0, time_s - SEEK_MARGIN_S):.6f}",
        *_input_args(media_type, path),
        "-map",
        f"0:{probe.stream_index}",
        "-an",
        "-sn",
        "-dn",
        "-frames:v",
        "1",
        "-pix_fmt",
        "rgb24",
        "-map_metadata",
        "-1",
        "-fflags",
        "+bitexact",
        "-flags:v",
        "+bitexact",
        "-c:v",
        "png",
        "-f",
        "image2",
        "-update",
        "1",
        "-y",
        _url(target),
    ]
    _run(args, timeout_s=timeout_s, max_output_bytes=64 * 1024, what="ffmpeg frame extraction")
    return target.is_file() and target.stat().st_size > 0


def check_frame_size(png: Path) -> None:
    """RefusedError (exit 4) if the PNG ffmpeg wrote is over MAX_FRAME_PIXELS (from its header).

    A second guard after `-max_pixels`, read before the frame is decoded.
    """
    with png.open("rb") as handle:
        head = handle.read(24)
    if len(head) < 24 or not head.startswith(_PNG_SIGNATURE) or head[12:16] != b"IHDR":
        raise UnavailableError(f"ffmpeg wrote a file that is not a PNG: {png.name}")
    width, height = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    if width * height > MAX_FRAME_PIXELS:
        raise RefusedError(
            f"a video frame is {width}x{height} = {width * height} pixels "
            f"(limit {MAX_FRAME_PIXELS})",
            hint="the size limit bounds the PNG files written into the run",
        )


def _remove_stale_frames(out_dir: Path, count: int) -> None:
    """Remove `kf-NNNN.png` with an index of `count` or more, left by an earlier run into the
    same directory (lower indices were just replaced)."""
    for path in out_dir.iterdir():
        if (
            _FRAME_FILE_RE.fullmatch(path.name)
            and int(path.name[3:7]) >= count
            and (path.is_file() or path.is_symlink())
        ):
            path.unlink()


def _extract_all(
    ffmpeg: str,
    path: Path,
    media_type: str,
    probe: Probe,
    candidates: list[Candidate],
    tmp: Path,
    warnings: list[str],
) -> list[Extracted]:
    deadline = _clock() + FFMPEG_TIMEOUT_S
    extracted: list[Extracted] = []
    for number, candidate in enumerate(candidates):
        remaining = deadline - _clock()
        if remaining <= 0:
            raise UnavailableError(
                f"ffmpeg frame extraction took longer than {FFMPEG_TIMEOUT_S}s in total",
                hint="try a smaller --max-frames",
            )
        target = tmp / f"c-{number:04d}.png"
        if not extract_frame(ffmpeg, path, media_type, probe, candidate.time_s, target, remaining):
            warnings.append(f"no frame decoded at {candidate.time_s:.3f}s ({candidate.reason})")
            continue
        check_frame_size(target)
        hashes = image_hashes(open_image(target))
        extracted.append(Extracted(candidate, target, hashes.phash, hashes.dhash))
    return extracted


# --- Orchestration --------------------------------------------------------------------------


def _check_params(scene: float, max_frames: int, dedupe: int) -> None:
    if not (math.isfinite(scene) and 0 < scene < 1):
        raise BadInputError(f"--scene must be between 0 and 1 (exclusive), got {scene}")
    if not 1 <= max_frames <= MAX_KEYFRAMES:
        raise BadInputError(f"--max-frames must be 1 to {MAX_KEYFRAMES}, got {max_frames}")
    if not 0 <= dedupe <= 64:
        raise BadInputError(f"--dedupe must be 0 to 64 (pHash bits), got {dedupe}")


def sniff_video(path: Path) -> str:
    """The sniffed container of `path` if keyframes reads it; BadInputError (exit 2) otherwise."""
    try:
        with path.open("rb") as handle:
            head = handle.read(64)
    except OSError as err:
        raise BadInputError(f"cannot read {path.name}: {err.strerror or err}") from err
    media_type = sniff_media_type(head)
    if media_type not in DEMUXERS:
        raise BadInputError(
            f"not a video keyframes reads: {path.name} ({media_type or 'unrecognised content'})",
            hint="keyframes reads MP4, QuickTime and WebM files, recognised by their first bytes",
        )
    return media_type


def extract_keyframes(
    run: RunDir,
    file: InputRef,
    *,
    scene: float = DEFAULT_SCENE,
    max_frames: int = DEFAULT_MAX_FRAMES,
    dedupe: int = DEFAULT_DEDUPE,
    out: str | None = None,
) -> tuple[KeyframesResult, Path]:
    """Writes the PNG frames and the envelope (RunDir.write_output); returns result and path.

    `file` is a subject file of the run (`board_store.subject_file`); its bytes must still hash
    to `file.sha256` (exit 2 otherwise). `out` is the envelope path inside the run (default
    `intake/keyframes/<sha8>/keyframes.json`); the PNGs go next to it as `kf-NNNN.png`.
    Refusals from the header (limits, `out` rules) happen before anything is written; a frame
    over the size limit met while decoding is refused (exit 4) too. On every failure the
    temporary directory, and an output directory this call created, are removed; on success
    `kf-NNNN.png` files of an earlier run into the same directory are replaced or removed.
    Exit codes as described in the CLI's `--help`.
    """
    _check_params(scene, max_frames, dedupe)
    out_path = run.output_path(out or DEFAULT_OUT.format(sha8=file.sha256[:8]))
    source = run.resolve_inside(file.path)
    if not source.is_file() or sha256_file(source) != file.sha256:
        raise BadInputError(f"{file.path} is missing or changed since it was recorded")
    media_type = sniff_video(source)
    ffprobe, ffmpeg = find_tool("ffprobe"), find_tool("ffmpeg")
    probe = parse_probe(ffprobe_json(ffprobe, source, media_type), ffmpeg_version(ffmpeg))
    check_limits(probe.info)
    times, capped = scene_times(ffmpeg, source, media_type, probe, scene)
    warnings: list[str] = []
    if capped:
        warnings.append(f"more than {MAX_CANDIDATES} scene changes; only the first were read")
    samples = motion_samples(ffmpeg, source, media_type, probe)
    candidates, thinned = plan_candidates(times, probe.info.duration_s, max_frames, samples)
    capped |= thinned

    out_dir = out_path.parent
    # Directories this call creates, deepest first, removed again if it fails.
    created = [d for d in (out_dir, *out_dir.parents) if d != run.path and not d.exists()]
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".kf-tmp-", dir=out_dir))
    try:
        extracted = _extract_all(ffmpeg, source, media_type, probe, candidates, tmp, warnings)
        kept, dropped = dedupe_frames(extracted, dedupe)
        if len(kept) > max_frames:
            kept = [kept[i] for i in spread_by_time([f.candidate.time_s for f in kept], max_frames)]
            capped = True
        frames: list[Keyframe] = []
        for index, frame in enumerate(kept):
            final = run.output_path(out_dir / FRAME_NAME.format(index=index))
            Path(frame.path).replace(final)
            frames.append(
                Keyframe(
                    index=index,
                    path=run.relative(final),
                    pts_s=round(frame.candidate.time_s, 3),
                    sha256=sha256_file(final),
                    phash=frame.phash,
                    dhash=frame.dhash,
                    reason=frame.candidate.reason,
                )
            )
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        for directory in created:  # leave no empty output directory behind a failure
            with contextlib.suppress(OSError):
                directory.rmdir()
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        with contextlib.suppress(OSError):
            tmp.rmdir()
    if capped:
        warnings.append(
            f"keyframes capped: kept {len(frames)} of the candidates (see --max-frames)"
        )
    result = KeyframesResult(
        video=probe.info, frames=frames, dropped_duplicates=dropped, capped=capped
    )
    doc = Envelope[KeyframesResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[file],
        params={
            "scene": scene,
            "max_frames": max_frames,
            "dedupe": dedupe,
            "max_gap_s": MAX_GAP_S,
            "change_shift": CHANGE_SHIFT,
            "motion_fps": MOTION_FPS,
            "sharp_window_s": SHARP_WINDOW_S,
            "sharp_margin": SHARP_MARGIN,
        },
        warnings=warnings,
        result=result,
    )
    run.write_output(out_path, doc)
    # Only after the new envelope is written, so a failure never leaves the old one pointing
    # at removed files.
    _remove_stale_frames(out_dir, len(frames))
    return result, out_path


# --- CLI ------------------------------------------------------------------------------------


def summary_lines(file: InputRef, result: KeyframesResult) -> list[str]:
    video = result.video
    fps = f", {video.fps:g} fps" if video.fps is not None else ""
    counts = dict.fromkeys(("first", "scene", "fill", "change"), 0)
    for frame in result.frames:
        counts[frame.reason] += 1
    lines = [
        f"video: {file.path} ({video.codec} {video.width}x{video.height}, "
        f"{video.duration_s:.3f} s{fps})",
        f"keyframes: {len(result.frames)} kept (first {counts['first']}, scene "
        f"{counts['scene']}, change {counts['change']}, fill {counts['fill']}), "
        f"{result.dropped_duplicates} duplicates dropped",
    ]
    if result.capped:
        lines.append("capped: some candidate frames were not kept (limits or --max-frames)")
    lines.append("note: keyframes are samples; a scene missing from them was not checked")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keyframes.py",
        description=(
            "Extract a few still frames of a video subject file at scene changes (frame 0, "
            "frames whose ffmpeg scene score is above --scene, change frames where the view "
            "has drifted by 0.7 of the frame along a pan, and fill frames in the middle of "
            "every gap longer than 5 s; change and fill frames move to the sharpest moment "
            "within 0.5 s, so a gap can reach 5.5 s), drop "
            "near-duplicates by perceptual hash and write them as PNGs with an irr.keyframes/1 "
            "envelope. Reads MP4, QuickTime and WebM files with ffprobe and ffmpeg, which may "
            "open only the file itself."
        ),
        epilog=(
            "Keyframes are samples: a scene missing from them was not checked, not found to be "
            "absent. creation_time is a container field anyone can set: it is not evidence of "
            "when the video was made. Exit codes: 2 bad arguments, a file that is not a subject "
            "video under input/; 3 ffmpeg or ffprobe missing or failing; 4 a video over the "
            "duration or frame-size limit, or an --out path outside the rules."
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument(
        "--file", required=True, metavar="input/NAME", help="subject video file in the run"
    )
    parser.add_argument(
        "--scene",
        type=float,
        default=DEFAULT_SCENE,
        help=f"scene score threshold, 0-1 (default: {DEFAULT_SCENE})",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=DEFAULT_MAX_FRAMES,
        help=f"most frames kept, spread evenly by time (default: {DEFAULT_MAX_FRAMES})",
    )
    parser.add_argument(
        "--dedupe",
        type=int,
        default=DEFAULT_DEDUPE,
        help=f"drop frames within this pHash distance of a kept frame (default: {DEFAULT_DEDUPE})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    _check_params(args.scene, args.max_frames, args.dedupe)
    file = subject_file(run, args.file)
    out = args.out or DEFAULT_OUT.format(sha8=file.sha256[:8])
    result, path = extract_keyframes(
        run, file, scene=args.scene, max_frames=args.max_frames, dedupe=args.dedupe, out=out
    )
    print_summary(summary_lines(file, result), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
