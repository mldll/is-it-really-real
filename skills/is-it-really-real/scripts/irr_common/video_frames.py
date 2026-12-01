"""Decoding single frames of a video subject with ffmpeg (M2-05 guards; M6-19, ADR-0030 s4).

`keyframes.py` extracts the keyframes; `match.py` decodes frames near a keyframe when a
candidate matches no keyframe, or its keyframe row is `edited` or hash-only (ADR-0030 section 4,
ADR-0032 Q9). Both read only the subject file itself:
the container is sniffed from its first bytes (`DEMUXERS`), the demuxer is forced to match it
and the only protocol allowed is `file` (`INPUT_GUARD`), so a playlist or concat file cannot
make ffmpeg open URLs or other files. Arguments are passed as a list (no shell), every call has
a timeout and a bound on its output, and the decoder refuses frames over a pixel limit.

A frame decoded here is a sample: it shows the video at that time, nothing about the frames
around it. Frame bytes are reproducible with the same ffmpeg build only.
"""

import subprocess
from pathlib import Path

from irr_common.cli import RefusedError, UnavailableError
from irr_common.tools import ToolOutputError, install_hint, run_tool

# Demuxer forced per sniffed container; options passed before `-i`. `enable_drefs` (off by
# default) would let a QuickTime file reference other files: it stays off explicitly.
DEMUXERS: dict[str, tuple[str, ...]] = {
    "video/mp4": ("-enable_drefs", "0", "-f", "mov"),
    "video/quicktime": ("-enable_drefs", "0", "-f", "mov"),
    "video/webm": ("-f", "matroska"),
}
INPUT_GUARD = ("-protocol_whitelist", "file")
MAX_FRAME_PIXELS = 50_000_000  # as keyframes.py: the decoder refuses larger frames
MAX_PIXELS_MESSAGE = b"exceeds specified max pixel count"
FRAME_TIMEOUT_S = 60  # one decode of one frame
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def file_url(path: Path) -> str:
    """`path` as a `file:` URL: a name that starts with `-` or holds a colon is not read as an
    option or another protocol."""
    return "file:" + str(path.absolute())


def frame_args(ffmpeg: str, path: Path, media_type: str, time_s: float, target: Path) -> list[str]:
    """The ffmpeg arguments that write the first frame of the first video stream (`0:V:0`: not
    cover art, as `keyframes.py` chooses the stream) at or after
    `time_s` (input-side seek: accurate) as an RGB PNG to `target`, rotation applied."""
    return [
        ffmpeg, "-nostdin", "-hide_banner", "-v", "error",
        "-ss", f"{max(0.0, time_s):.6f}",
        *INPUT_GUARD, *DEMUXERS[media_type],
        "-max_pixels", str(MAX_FRAME_PIXELS),
        "-i", file_url(path),
        "-map", "0:V:0", "-an", "-sn", "-dn", "-frames:v", "1",
        "-pix_fmt", "rgb24", "-map_metadata", "-1",
        "-fflags", "+bitexact", "-flags:v", "+bitexact",
        "-c:v", "png", "-f", "image2", "-update", "1", "-y",
        file_url(target),
    ]  # fmt: skip


def png_size(png: Path) -> tuple[int, int] | None:
    """Width and height from a PNG header, None when the file is not a PNG."""
    with png.open("rb") as handle:
        head = handle.read(24)
    if len(head) < 24 or not head.startswith(_PNG_SIGNATURE) or head[12:16] != b"IHDR":
        return None
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def decode_frame(
    ffmpeg: str,
    path: Path,
    media_type: str,
    time_s: float,
    target: Path,
    timeout_s: float = FRAME_TIMEOUT_S,
) -> bool:
    """Write the frame at or after `time_s` of the video `path` as a PNG to `target`.

    False when ffmpeg decodes no frame there (past the end). A tool that hangs, floods, fails
    or writes something that is not a PNG is UnavailableError (exit 3); a frame over
    `MAX_FRAME_PIXELS` is RefusedError (exit 4, the file is removed). `media_type` must be a key
    of `DEMUXERS` (the caller sniffed the file)."""
    hint = install_hint("ffmpeg")
    args = frame_args(ffmpeg, path, media_type, time_s, target)
    try:
        done = run_tool(args, timeout_s=timeout_s, max_output_bytes=64 * 1024)
    except subprocess.TimeoutExpired as err:
        raise UnavailableError(
            f"ffmpeg frame decoding timed out after {timeout_s:.0f}s", hint=hint
        ) from err
    except (OSError, ToolOutputError) as err:
        raise UnavailableError(f"ffmpeg frame decoding cannot run: {err}", hint=hint) from err
    if MAX_PIXELS_MESSAGE in done.stderr:
        target.unlink(missing_ok=True)
        raise RefusedError(
            f"video frames over the limit of {MAX_FRAME_PIXELS} pixels appear in the stream",
            hint="the size limit bounds the PNG files written into the run",
        )
    if done.returncode != 0:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        first = message[0][:200] if message else "no message"
        raise UnavailableError(f"ffmpeg frame decoding failed (exit {done.returncode}): {first}",
                               hint=hint)  # fmt: skip
    if not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        return False
    size = png_size(target)
    if size is None:
        target.unlink(missing_ok=True)
        raise UnavailableError(f"ffmpeg wrote a file that is not a PNG: {target.name}", hint=hint)
    if size[0] * size[1] > MAX_FRAME_PIXELS:
        target.unlink(missing_ok=True)
        raise RefusedError(
            f"a video frame is {size[0]}x{size[1]} pixels (limit {MAX_FRAME_PIXELS})",
            hint="the size limit bounds the PNG files written into the run",
        )
    return True
