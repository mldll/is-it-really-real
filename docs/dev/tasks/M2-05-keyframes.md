# M2-05: `keyframes.py` for video

- Status: done
- Tags: none
- Depends on: M2-09, M2-10, M2-01, M2-02 (`irr_common/tools.py`)
- Read first: `docs/SCRIPT-CONTRACT.md` (all), `docs/ARCHITECTURE.md` ("Run directory"),
  `.claude/skills/new-script/SKILL.md`, `tests/fixtures/make_fixtures.py` (`_write_video`)

## Goal

A video subject is reduced to a small, deduplicated set of still frames at scene changes, so
the image methods (hashes now, reverse search and matching in M3, forensics in M4) can work on
it. `keyframes.py` is a script on its own and a function `intake.py` calls.

## Deliverables

- `scripts/keyframes.py` (PEP 723 header: pydantic, numpy, pillow), envelope `irr.keyframes/1`.
- `irr_common/intake_model.py`: `KeyframesResult`, `VideoInfo`, `Keyframe`.
- `tests/test_keyframes.py`.
- `docs/ARCHITECTURE.md`: inventory row and the run tree entry `intake/keyframes/<sha8>/`.

## Interface

```
keyframes.py --run DIR --file input/NAME [--scene 0.30] [--max-frames 40] [--dedupe 6]
             [--out intake/keyframes/<sha8>/keyframes.json]
```

```python
MAX_DURATION_S = 3 * 3600; MAX_FRAME_PIXELS = 50_000_000
FFPROBE_TIMEOUT_S = 60; FFMPEG_TIMEOUT_S = 600

class VideoInfo(BaseModel):
    duration_s: float; width: int; height: int; codec: str; fps: float | None
    rotation: int                    # degrees from the display matrix / rotate tag
    creation_time: UntrustedText | None   # container tag as written; not evidence of a date
    ffmpeg_version: str
class Keyframe(BaseModel):
    index: int; path: str            # run-relative PNG, e.g. intake/keyframes/<sha8>/kf-0003.png
    pts_s: float                     # rounded to 3 decimals
    sha256: str; phash: str; dhash: str
    reason: Literal["first", "scene", "fill"]
class KeyframesResult(BaseModel):
    video: VideoInfo; frames: list[Keyframe]; dropped_duplicates: int; capped: bool

def extract_keyframes(run: RunDir, file: InputRef, *, scene: float = 0.30,
                      max_frames: int = 40, dedupe: int = 6) -> tuple[KeyframesResult, Path]
    """Writes the PNG frames and the envelope (RunDir.write_output); returns result and path."""
```

- **Container first.** The file is sniffed (`irr_common.media.sniff_media_type`, M2-01); only
  `video/mp4`, `video/quicktime` and `video/webm` are accepted (exit 2 otherwise). ffprobe and
  ffmpeg are always called with `-protocol_whitelist file` and the demuxer forced from the
  sniffed type (`-f mov` for MP4/QuickTime, `-f matroska` for WebM), so a playlist or concat
  file (HLS, ffconcat) can never make them open URLs or other local files.
- ffprobe: `-v error -print_format json -show_format -show_streams`; the first video stream is
  used; duration and frame size are checked against the limits before decoding.
- **Pass 1, timestamps only:** ffmpeg selects frame 0 and frames whose scene score is above
  `scene` (`select='eq(n,0)+gt(scene,S)'`, `metadata=print:file=-`, output `-f null -`,
  `-nostdin`); no frame is written. At most `MAX_CANDIDATES = 400` timestamps are read (more:
  `capped=True`, the first 400 by time kept, a warning).
- **Pass 2, frames:** candidates are thinned to at most `3 * max_frames`, evenly by time (frame
  0 kept); each is extracted with its own call (input-side `-ss <t>`, accurate by default, so
  each call decodes from the nearest keyframe; a total time budget of `FFMPEG_TIMEOUT_S` for
  all calls,
  `-frames:v 1`, rotation applied, PNG) into a temporary directory inside the run, so at most
  `3 * max_frames` files of at most `MAX_FRAME_PIXELS` each are ever written. Kept frames are
  moved into place after deduplication; the temporary directory is removed on every exit
  path.
- Fill: if fewer than 3 frames were selected and the video is longer than 3 s, frames at 25, 50
  and 75 % of the duration are added (`reason: "fill"`).
- Dedupe: a frame within pHash distance `dedupe` of an already kept frame is dropped (counted).
  Cap: if more than `max_frames` remain, keep `max_frames` spread evenly by time (first frame
  always kept); `capped=True`.
- Envelope `inputs`: the video file; `params`: scene, max_frames, dedupe.
- Exit codes: 2 for a file that is not under `input/`, not a subject file, or not a video
  ffprobe can read; 3 for ffmpeg/ffprobe missing or failing; 4 for duration or frame size over
  the limits or an `--out` outside the rules.
- Summary: duration, frames kept, duplicates dropped, `-> <path>`. `--help` says keyframes are
  samples: a scene missing from them was not checked, and `creation_time` is a container field
  anyone can set.

## Acceptance criteria

1. The synthetic video (3 scenes) yields 3 frames (`first` + 2 `scene`) with `pts_s` within one
   frame of the scene boundaries; PNGs exist inside the run and hash as recorded.
2. A static video of 6 s yields frame 0 plus `fill` frames, duplicates dropped and counted.
3. `--max-frames 2` keeps 2 frames, the first among them, `capped=True`.
4. Missing ffprobe or ffmpeg → exit 3 with the install hint; a JPEG as `--file` → exit 2; a
   file outside `input/` → exit 2; a stubbed duration over the limit → exit 4.
5. The output envelope is `irr.keyframes/1`, recorded in the ledger, `inputs` = the video.
6. Determinism on one machine: two runs give identical results (frame hashes included).
7. No shell, argument lists only; a file name with spaces and non-ASCII characters works.
8. `--help` contains the "does not mean" sentences above.
9. An HLS playlist (`#EXTM3U` with an `http://127.0.0.1:<port>/` segment served by the test)
   and an ffconcat file naming another local file, both stored as subject files with a `.mp4`
   name: exit 2, and the test server receives no request.
10. A video whose pass 1 yields more than 400 scene changes (synthetic flicker) writes at most
    `3 * max_frames` PNGs in total and reports `capped=True`.

Tests that need ffmpeg use `requires_tool("ffmpeg", "ffprobe")` (M2-09).

## Out of scope

Audio. Video metadata beyond `VideoInfo` (exiftool reads it in intake). Frame-level forensics
(M4).

## Decisions

1. **Subject check in `board_store.subject_file`.** The CLI resolves `--file` with a new
   `board_store.subject_file(run, path)` (under `input/`, listed in `board.json`, current sha256
   equal to the recorded one; exit 2 otherwise), so `intake.py` (M2-06) can reuse it. Reading
   the board pulls in `board_model` and `origin`, so the PEP 723 header also lists
   `tldextract==5.4.0` (the spec's list plus "anything the imported modules need", as M2-06 says).
   `extract_keyframes` itself re-checks only that `file` still hashes to `file.sha256`.
2. **`extract_keyframes(..., out=None)`.** The function takes the envelope path as an optional
   keyword (the CLI's `--out`); PNGs go next to the envelope as `kf-NNNN.png` (`index` 0-based,
   time order). The temporary directory is `.kf-tmp-*` in that same directory.
3. **Exact candidate times.** `metadata=print` prints `pts_time` with 6 significant digits
   (0.1 s steps near 3 h), too coarse to seek to a frame. Times are `pts * time_base` (the
   stream time base from ffprobe), checked against the printed value; on disagreement the
   printed value is used. Pass 2 seeks 0.5 ms before the time, so seek rounding never skips
   the frame. `pts_s` of a `fill` frame is the requested time (within one frame).
4. **Pass 1 bounded inside ffmpeg.** `-frames:v 401` with `-fps_mode passthrough` stops
   decoding after 401 selected frames, so stdout stays under 1 MiB; 401 lines mean `capped`.
   `-fps_mode` needs ffmpeg 5.1 or newer (`docs/DATA-SOURCES.md`).
5. **Extra input hardening.** Besides `-protocol_whitelist file` and the forced demuxer, the
   input URL is `file:<absolute path>` (a name starting with `-` or holding a colon cannot be
   read as an option or protocol), and MP4/QuickTime is read with `-enable_drefs 0` (QuickTime
   data references to other files stay off; that is ffmpeg's default, now explicit). Frames are
   written as `rgb24` PNG with `+bitexact` and no metadata; `-autorotate 1` applies the rotation.
   Pass 1 prints only `lavfi.scene_score` (`metadata=print:key=...`), so frame metadata from
   the file cannot forge `frame:` lines. Times past the stated duration are kept: the
   duration is the file's own header claim, and ffmpeg decodes the whole stream (reviewer
   finding: clamping let a header-shortened file hide its later scenes).
10. **Frame size checked while decoding (reviewer finding).** ffprobe reads the size from the
    stream header, but a stream can change size later. Both passes pass
    `-max_pixels MAX_FRAME_PIXELS` to the decoder, which then refuses larger frames; ffmpeg's
    "exceeds specified max pixel count" message is mapped to exit 4. Each PNG's IHDR size is
    checked again before it is decoded. So no PNG over the limit is kept, and a failure leaves
    no new directories behind.
11. **Re-runs into the same directory** replace the frames: after the new envelope is written,
    `kf-NNNN.png` files with an index beyond the new count are removed.
6. **`capped`** is also true when candidates were thinned to `3 * max_frames` before
   extraction, since frames were left out. Fill frames share that budget, so the bound "at most
   `3 * max_frames` PNGs" holds for `--max-frames 1` too.
7. **Exit codes.** ffprobe exiting non-zero on the file is exit 2 ("not a video ffprobe can
   read"); a hanging, flooding or non-JSON ffprobe and any failing ffmpeg call are exit 3. A
   video without a known duration or time base, or without a video stream (cover pictures do
   not count), is exit 2. `--scene` outside (0, 1), `--max-frames` outside 1-400 and `--dedupe`
   outside 0-64 are exit 2. A pass-2 call that exits 0 without writing a frame (a fill time
   past the last frame, when the stream is shorter than its stated duration) is skipped with a
   warning; a call that exits non-zero is exit 3. ffmpeg releases older than 5.1 are exit 3
   with a clear message; git builds without a release number are accepted.
8. **`VideoInfo`.** `width`/`height` are as displayed (swapped for 90/270), like `ImageInfo`;
   `rotation` is degrees clockwise (ffprobe's display-matrix value negated, or the old `rotate`
   tag); `fps` is `avg_frame_rate` rounded to 3 decimals, None for `0/0`; `codec` and
   `ffmpeg_version` must match strict patterns (else `"unknown"`); `creation_time` is cut to
   100 characters.
9. **Fixture margin.** The fixture's second cut scores 0.312 against the 0.30 default.
   Re-encoding it with other x264 presets moved the score by at most 0.002, so AC1 uses the
   default threshold. If a future ffmpeg build moves it below 0.30, regenerate the fixture
   with more distinct scenes rather than lowering the default.

## Outcome

`scripts/keyframes.py` (`irr.keyframes/1`) and `extract_keyframes()`: ffprobe with a forced
demuxer and `-protocol_whitelist file`; pass 1 scene timestamps (bounded inside ffmpeg); pass 2
one PNG per candidate into a temporary directory, deduplicated by pHash and capped; fill frames
for videos with few scene changes. Models `VideoInfo`, `Keyframe`, `KeyframesResult` in
`irr_common/intake_model.py`; `board_store.subject_file` for the subject check. Beyond the spec:
`-max_pixels` and a PNG header check enforce the frame-size limit while decoding (exit 4),
ffmpeg 5.1 or newer is required, and `extract_keyframes` takes an optional `out`.

## Follow-ups

- `register_origin("irr.keyframes/1", "subject")` (ADR-0011 decision 6) is M2-07's
  deliverable (`irr_common/gates/keyframes.py`), not this task's.
- A failure after frames were moved into an output directory that already existed leaves those
  new PNGs next to the earlier envelope; `--out` into another video's keyframes directory
  overwrites its `kf-NNNN.png`. Consider refusing an `--out` directory that holds another
  video's envelope - by: M2-06 (intake decides the paths).
- `doctor.py` checks only that ffmpeg answers; it could also report a release older than 5.1
  (`keyframes.ffmpeg_version` refuses those with exit 3) - by: any.
