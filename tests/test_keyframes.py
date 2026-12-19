"""Tests for keyframes.py (task M2-05), by acceptance criterion."""

import hashlib
import http.server
import itertools
import json
import math
import subprocess
import threading
from collections.abc import Callable, Iterator
from fractions import Fraction
from pathlib import Path
from typing import Any

import board
import keyframes
import numpy as np
import pytest
from irr_common import tools
from irr_common.cli import BadInputError, ExitCode, RefusedError, UnavailableError, run_main
from irr_common.envelope import InputRef
from irr_common.intake_model import KeyframesResult
from irr_common.media import open_image
from irr_common.outputs import latest_records
from irr_common.perceptual import image_hashes
from irr_common.rundir import RunDir
from numpy.typing import NDArray

from tests.conftest import need_tool, requires_tool
from tests.fixtures.make_fixtures import VIDEO_FPS, MediaFixtures, make_scene

needs_ffmpeg = requires_tool("ffmpeg", "ffprobe")
FRAME_S = 1 / VIDEO_FPS

Frame = NDArray[np.uint8]


def cli(
    main: Callable[[list[str] | None], int], argv: list[str], capsys: Any
) -> tuple[int, str, str]:
    """Run a script's main through run_main, as its entry point does; return code, out, err."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def make_run(
    tmp_path: Path, subject: Path, capsys: Any, name: str = "20260101T000000Z-0000000a"
) -> RunDir:
    """A run started by `board.py init` with `subject` as its only subject file."""
    target = tmp_path / name
    code, _, err = cli(
        board.main,
        ["init", "--run", str(target), "--subject", str(subject), "--context", "a clip"],
        capsys,
    )
    assert code == 0, err
    return RunDir.open(target)


def _ref(run: RunDir) -> InputRef:
    from irr_common.board_store import load_board

    return load_board(run).subject_files[0]


def encode(path: Path, frames: list[Frame], fps: int = VIDEO_FPS) -> Path:
    """Encode RGB frames as H.264 MP4 (as the fixture video is made)."""
    ffmpeg = need_tool("ffmpeg")
    height, width = frames[0].shape[:2]
    subprocess.run(  # noqa: S603 - fixed argument list
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-threads",
            "1",
            "-pix_fmt",
            "yuv420p",
            "-g",
            str(fps),
            "-bitexact",
            "-map_metadata",
            "-1",
            str(path),
        ],
        input=b"".join(frame.tobytes() for frame in frames),
        check=True,
        capture_output=True,
        timeout=120,
    )
    return path


def remux(source: Path, target: Path, *options: str) -> Path:
    """Copy the streams of `source` into `target` (container from its extension)."""
    ffmpeg = need_tool("ffmpeg")
    subprocess.run(  # noqa: S603 - fixed argument list
        [ffmpeg, "-v", "error", "-y", *options, "-i", str(source), "-c", "copy", str(target)],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return target


def fixture_video(media: MediaFixtures) -> Path:
    assert media.video is not None, "ffmpeg is on PATH, so the fixture video must exist"
    return media.video


def read_envelope(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def run_keyframes(
    run: RunDir, capsys: Any, *extra: str, file: str = "input/video.mp4"
) -> tuple[int, str, str]:
    return cli(keyframes.main, ["--run", str(run.path), "--file", file, *extra], capsys)


@pytest.fixture
def video_run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    return make_run(tmp_path, fixture_video(media), capsys)


# --- AC1: the 3-scene fixture gives frame 0 and two scene frames at the boundaries -----------


@needs_ffmpeg
def test_three_scene_fixture_yields_first_and_two_scene_frames(
    video_run: RunDir, capsys: Any
) -> None:
    code, out, err = run_keyframes(video_run, capsys)
    assert code == 0, err
    ref = _ref(video_run)
    out_path = video_run.path / f"intake/keyframes/{ref.sha256[:8]}/keyframes.json"
    assert out.splitlines()[-1] == f"-> {out_path.as_posix()}"
    result = KeyframesResult.model_validate(read_envelope(out_path)["result"])
    assert [f.reason for f in result.frames] == ["first", "scene", "scene"]
    for frame, boundary in zip(result.frames, (0.0, 1.0, 2.0), strict=True):
        assert abs(frame.pts_s - boundary) <= FRAME_S
    assert [f.index for f in result.frames] == [0, 1, 2]
    assert result.dropped_duplicates == 0
    assert result.capped is False
    for frame in result.frames:
        png = video_run.path / frame.path
        assert png.parent == out_path.parent
        assert png.name == f"kf-{frame.index:04d}.png"
        assert hashlib.sha256(png.read_bytes()).hexdigest() == frame.sha256
        hashes = image_hashes(open_image(png))
        assert (hashes.phash, hashes.dhash) == (frame.phash, frame.dhash)
    assert result.video.width == 320
    assert result.video.height == 240
    assert result.video.codec == "h264"
    assert result.video.fps == 25.0
    assert result.video.rotation == 0
    assert result.video.ffmpeg_version != "unknown"
    assert abs(result.video.duration_s - 3.0) < 0.1
    # Only the PNGs and the envelope remain: the temporary directory is gone.
    assert sorted(p.name for p in out_path.parent.iterdir()) == [
        "keyframes.json",
        "kf-0000.png",
        "kf-0001.png",
        "kf-0002.png",
    ]


@needs_ffmpeg
def test_frames_differ_from_each_other(video_run: RunDir, capsys: Any) -> None:
    result, _ = keyframes.extract_keyframes(video_run, _ref(video_run))
    assert len({f.phash for f in result.frames}) == 3
    assert len({f.sha256 for f in result.frames}) == 3


# --- AC2: a static video gets fill frames; duplicates are dropped and counted ----------------


@needs_ffmpeg
def test_static_video_gets_fill_frames_that_are_dropped_as_duplicates(
    tmp_path: Path, capsys: Any
) -> None:
    still = make_scene(42, (160, 120))
    video = encode(tmp_path / "static.mp4", [still] * (6 * VIDEO_FPS))
    run = make_run(tmp_path, video, capsys)
    calls = _count_extractions(run, "input/static.mp4", capsys)
    result = _result(run)
    assert calls == 2  # frame 0 and one fill frame in the middle of the 6 s gap (B-105)
    assert [f.reason for f in result.frames] == ["first"]
    assert result.dropped_duplicates == 1
    assert result.capped is False


@needs_ffmpeg
def test_black_frames_still_deduplicate(tmp_path: Path, capsys: Any) -> None:
    """B-054 (M3-03): `perceptual.phash` is unchanged, so the noise bits of flat frames still
    match and a black video keeps one frame; `is_flat` is used by match.py only."""
    black = np.zeros((120, 160, 3), dtype=np.uint8)
    video = encode(tmp_path / "black.mp4", [black] * (6 * VIDEO_FPS))
    run = make_run(tmp_path, video, capsys)
    code, _, err = run_keyframes(run, capsys, file="input/black.mp4")
    assert code == 0, err
    result = _result(run)
    assert [f.reason for f in result.frames] == ["first"]
    assert result.dropped_duplicates == 1


@needs_ffmpeg
def test_slow_fade_keeps_fill_frames(tmp_path: Path, capsys: Any) -> None:
    first = make_scene(1, (160, 120)).astype(np.float64)
    last = make_scene(2, (160, 120)).astype(np.float64)
    count = 6 * VIDEO_FPS
    frames = [
        np.clip((1 - i / (count - 1)) * first + i / (count - 1) * last, 0, 255).astype(np.uint8)
        for i in range(count)
    ]
    run = make_run(tmp_path, encode(tmp_path / "fade.mp4", frames), capsys)
    code, _, err = run_keyframes(run, capsys, file="input/fade.mp4")
    assert code == 0, err
    result = _result(run)
    reasons = [f.reason for f in result.frames]
    assert reasons[0] == "first"
    assert "fill" in reasons
    assert "scene" not in reasons
    assert len(result.frames) + result.dropped_duplicates == 2
    fill_times = [f.pts_s for f in result.frames if f.reason == "fill"]
    # M4-15: a fill frame moves to the sharpest sample within SHARP_WINDOW_S of its time (3.0).
    assert all(abs(t - 3.0) <= keyframes.SHARP_WINDOW_S for t in fill_times)


@needs_ffmpeg
def test_short_static_video_gets_no_fill_frames(tmp_path: Path, capsys: Any) -> None:
    video = encode(tmp_path / "short.mp4", [make_scene(3, (64, 48))] * (2 * VIDEO_FPS))
    run = make_run(tmp_path, video, capsys)
    code, _, err = run_keyframes(run, capsys, file="input/short.mp4")
    assert code == 0, err
    result = _result(run)
    assert [f.reason for f in result.frames] == ["first"]
    assert result.dropped_duplicates == 0


# --- M4-12 AC4: maximum-gap fill (B-105) ----------------------------------------------------

PAN_TILE = (96, 72)  # one area of the panned picture (width, height)
PAN_AREAS = 5
PAN_SECONDS = 30
PAN_FPS = 10


def pan_frames() -> tuple[list[Frame], list[float]]:
    """A wide seeded picture of five distinct areas side by side, panned across over 30 s at
    10 fps; the window is centred on area i at 3 + 6 i seconds. Returns the frames and those
    centre times."""
    w = PAN_TILE[0]
    wide = np.concatenate([make_scene(500 + 31 * i, PAN_TILE) for i in range(PAN_AREAS)], axis=1)
    centres = [3.0 + 6.0 * i for i in range(PAN_AREAS)]
    frames: list[Frame] = []
    for n in range(PAN_SECONDS * PAN_FPS):
        t = n / PAN_FPS
        x = round(min(max(w * (t - 3.0) / 6.0, 0.0), w * (PAN_AREAS - 1)))
        frames.append(np.ascontiguousarray(wide[:, x : x + w]))
    return frames, centres


@needs_ffmpeg
def test_a_pan_across_five_areas_is_sampled_in_every_area(tmp_path: Path, capsys: Any) -> None:
    """AC4: no hard cut, so few or no scene frames; the gap fill puts a keyframe within 3 s of
    every area's centre, at most `--max-frames` of them."""
    frames, centres = pan_frames()
    run = make_run(tmp_path, encode(tmp_path / "pan.mp4", frames, fps=PAN_FPS), capsys)
    code, _, err = run_keyframes(run, capsys, file="input/pan.mp4")
    assert code == 0, err
    result = _result(run)
    times = [f.pts_s for f in result.frames]
    assert len(times) <= keyframes.DEFAULT_MAX_FRAMES
    assert "fill" in [f.reason for f in result.frames]
    for centre in centres:
        assert min(abs(t - centre) for t in times) <= 3.0, (centre, times)
    doc = read_envelope(next(run.path.glob("intake/keyframes/*/keyframes.json")))
    assert doc["params"]["max_gap_s"] == 5.0


@needs_ffmpeg
def test_a_pan_keeps_at_most_max_frames(tmp_path: Path, capsys: Any) -> None:
    frames, _ = pan_frames()
    run = make_run(tmp_path, encode(tmp_path / "pan.mp4", frames, fps=PAN_FPS), capsys)
    calls = _count_extractions(run, "input/pan.mp4", capsys, "--max-frames", "3")
    assert calls <= 3 * 3
    assert len(_result(run).frames) <= 3


@pytest.mark.slow
@needs_ffmpeg
def test_a_static_minute_keeps_at_most_three_frames(tmp_path: Path, capsys: Any) -> None:
    """AC4: the fill samples a static 60 s video every 3.75 s; deduplication drops the copies."""
    video = encode(tmp_path / "still.mp4", [make_scene(9, (64, 48))] * (60 * 5), fps=5)
    run = make_run(tmp_path, video, capsys)
    calls = _count_extractions(run, "input/still.mp4", capsys)
    result = _result(run)
    assert calls == 16
    assert len(result.frames) <= 3
    assert len(result.frames) + result.dropped_duplicates == 16


@pytest.mark.slow
@needs_ffmpeg
def test_hard_cuts_keep_their_scene_frames_with_the_fill(tmp_path: Path, capsys: Any) -> None:
    """AC4: three static scenes of 8 s each; the fill frames between the cuts repeat the scene
    frames and are dropped, the first and both scene frames stay."""
    scenes = [make_scene(70 + i, (96, 72)) for i in range(3)]
    frames = [scene for scene in scenes for _ in range(8 * 5)]
    run = make_run(tmp_path, encode(tmp_path / "cuts.mp4", frames, fps=5), capsys)
    code, _, err = run_keyframes(run, capsys, file="input/cuts.mp4")
    assert code == 0, err
    result = _result(run)
    assert [f.reason for f in result.frames] == ["first", "scene", "scene"]
    for frame, boundary in zip(result.frames, (0.0, 8.0, 16.0), strict=True):
        assert abs(frame.pts_s - boundary) <= 0.2
    assert result.dropped_duplicates == 3  # fill frames at 4, 12 and 20 s


def _result(run: RunDir) -> KeyframesResult:
    (path,) = run.path.glob("intake/keyframes/*/keyframes.json")
    return KeyframesResult.model_validate(read_envelope(path)["result"])


def _count_extractions(run: RunDir, file: str, capsys: Any, *extra: str) -> int:
    calls: list[float] = []
    real = keyframes.extract_frame

    def spy(*args: Any, **kwargs: Any) -> bool:
        calls.append(args[4])
        return real(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(keyframes, "extract_frame", spy)
        code, _, err = run_keyframes(run, capsys, *extra, file=file)
    assert code == 0, err
    return len(calls)


# --- AC3: --max-frames 2 keeps 2 frames, the first among them --------------------------------


@needs_ffmpeg
def test_max_frames_keeps_the_first_and_spreads_by_time(video_run: RunDir, capsys: Any) -> None:
    code, out, err = run_keyframes(video_run, capsys, "--max-frames", "2")
    assert code == 0, err
    result = _result(video_run)
    assert [f.reason for f in result.frames] == ["first", "scene"]
    assert abs(result.frames[1].pts_s - 2.0) <= FRAME_S
    assert [f.index for f in result.frames] == [0, 1]
    assert result.capped is True
    assert "capped" in out
    doc = read_envelope(next(video_run.path.glob("intake/keyframes/*/keyframes.json")))
    assert any("capped" in warning for warning in doc["warnings"])
    assert sorted(
        p.name for p in (video_run.path / doc["result"]["frames"][0]["path"]).parent.glob("*.png")
    ) == [
        "kf-0000.png",
        "kf-0001.png",
    ]


# --- AC4: exit codes for missing tools, wrong files and limits -------------------------------


@needs_ffmpeg
@pytest.mark.parametrize("missing", ["ffprobe", "ffmpeg"])
def test_missing_tool_is_exit_3_with_install_hint(
    video_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    import shutil

    real = shutil.which
    monkeypatch.setattr(
        shutil, "which", lambda name, *a, **k: None if name == missing else real(name)
    )
    code, _, err = run_keyframes(video_run, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert f"{missing} not found" in err
    assert "install ffmpeg" in err
    assert not (video_run.path / "intake").exists()


def test_jpeg_file_is_exit_2(tmp_path: Path, media: MediaFixtures, capsys: Any) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    code, _, err = run_keyframes(run, capsys, file="input/camera.jpg")
    assert code == ExitCode.BAD_INPUT
    assert "image/jpeg" in err
    assert not (run.path / "intake").exists()


@needs_ffmpeg
@pytest.mark.parametrize("file", ["board.json", "intake/video.mp4", "../video.mp4", "/etc/hosts"])
def test_file_outside_input_is_exit_2(video_run: RunDir, capsys: Any, file: str) -> None:
    code, _, err = run_keyframes(video_run, capsys, file=file)
    assert code == ExitCode.BAD_INPUT, err


@needs_ffmpeg
def test_file_in_input_that_is_not_a_subject_file_is_exit_2(
    video_run: RunDir, media: MediaFixtures, capsys: Any
) -> None:
    (video_run.path / "input" / "other.mp4").write_bytes(fixture_video(media).read_bytes())
    code, _, err = run_keyframes(video_run, capsys, file="input/other.mp4")
    assert code == ExitCode.BAD_INPUT
    assert "not a subject file" in err


@needs_ffmpeg
def test_changed_subject_file_is_exit_2(video_run: RunDir, capsys: Any) -> None:
    copy = video_run.path / "input" / "video.mp4"
    copy.chmod(0o644)
    copy.write_bytes(copy.read_bytes() + b"\0")
    code, _, err = run_keyframes(video_run, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "changed" in err


@needs_ffmpeg
def test_file_ffprobe_cannot_read_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 200)
    run = make_run(tmp_path, broken, capsys)
    code, _, err = run_keyframes(run, capsys, file="input/broken.mp4")
    assert code == ExitCode.BAD_INPUT
    assert "ffprobe cannot read" in err


@needs_ffmpeg
def test_duration_over_the_limit_is_exit_4_and_writes_nothing(
    video_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = keyframes.ffprobe_json

    def long_video(*args: Any) -> dict[str, Any]:
        doc = real(*args)
        doc["format"]["duration"] = str(keyframes.MAX_DURATION_S + 1)
        for stream in doc["streams"]:
            stream["duration"] = str(keyframes.MAX_DURATION_S + 1)
        return doc

    monkeypatch.setattr(keyframes, "ffprobe_json", long_video)
    code, _, err = run_keyframes(video_run, capsys)
    assert code == ExitCode.REFUSED
    assert "too long" in err
    assert not (video_run.path / "intake").exists()


@needs_ffmpeg
def test_frame_size_over_the_limit_is_exit_4(
    video_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keyframes, "MAX_FRAME_PIXELS", 320 * 240 - 1)
    code, _, err = run_keyframes(video_run, capsys)
    assert code == ExitCode.REFUSED
    assert "too large" in err


@needs_ffmpeg
@pytest.mark.parametrize("out", ["input/kf.json", ".irr/kf.json", "../kf.json"])
def test_out_outside_the_rules_is_exit_4(video_run: RunDir, capsys: Any, out: str) -> None:
    code, _, err = run_keyframes(video_run, capsys, "--out", out)
    assert code == ExitCode.REFUSED, err
    assert not list(video_run.path.rglob("*.png"))


@needs_ffmpeg
@pytest.mark.parametrize(
    "args",
    [
        ["--scene", "0"],
        ["--scene", "1"],
        ["--scene", "nan"],
        ["--max-frames", "0"],
        ["--dedupe", "65"],
    ],
)
def test_invalid_parameters_are_exit_2(video_run: RunDir, capsys: Any, args: list[str]) -> None:
    code, _, _ = run_keyframes(video_run, capsys, *args)
    assert code == ExitCode.BAD_INPUT


@needs_ffmpeg
def test_failing_ffmpeg_is_exit_3_and_removes_the_temporary_directory(
    video_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = keyframes.extract_frame
    calls: list[int] = []

    def fail_second(*args: Any, **kwargs: Any) -> bool:
        calls.append(1)
        if len(calls) == 2:
            raise UnavailableError("ffmpeg frame extraction failed (exit 1): test")
        return real(*args, **kwargs)

    monkeypatch.setattr(keyframes, "extract_frame", fail_second)
    code, _, err = run_keyframes(video_run, capsys)
    assert code == ExitCode.UNAVAILABLE, err
    assert not list(video_run.path.rglob(".kf-tmp-*"))
    assert not list(video_run.path.rglob("*.png"))


@needs_ffmpeg
def test_pass_2_time_budget_is_exit_3(
    video_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticks = iter([0.0, keyframes.FFMPEG_TIMEOUT_S + 1.0])
    monkeypatch.setattr(keyframes, "_clock", lambda: next(ticks))
    code, _, err = run_keyframes(video_run, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert "in total" in err
    assert not list(video_run.path.rglob(".kf-tmp-*"))


# --- AC5: envelope irr.keyframes/1, recorded in the ledger, inputs = the video ---------------


@needs_ffmpeg
def test_envelope_is_recorded_with_the_video_as_input(video_run: RunDir, capsys: Any) -> None:
    ref = _ref(video_run)
    result, path = keyframes.extract_keyframes(video_run, ref, scene=0.25, max_frames=10, dedupe=4)
    doc = read_envelope(path)
    assert doc["schema"] == "irr.keyframes/1"
    assert doc["tool"] == "keyframes"
    assert doc["run_id"] == video_run.run_id
    assert doc["inputs"] == [ref.model_dump()]
    assert doc["params"] == {
        "change_shift": 0.7,  # M4-15
        "dedupe": 4,
        "max_frames": 10,
        "max_gap_s": 5.0,
        "motion_fps": 4.0,
        "scene": 0.25,
        "sharp_margin": 0.05,
        "sharp_window_s": 0.5,
    }
    assert doc["network"] == {"requests": [], "used": False}
    assert KeyframesResult.model_validate(doc["result"]) == result
    record = latest_records(video_run)[video_run.relative(path)]
    assert record.schema_ == "irr.keyframes/1"
    assert record.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


@needs_ffmpeg
def test_custom_out_puts_frames_next_to_the_envelope(video_run: RunDir, capsys: Any) -> None:
    code, _, err = run_keyframes(video_run, capsys, "--out", "frames/clip/kf.json")
    assert code == 0, err
    doc = read_envelope(video_run.path / "frames/clip/kf.json")
    assert [f["path"] for f in doc["result"]["frames"]] == [
        f"frames/clip/kf-000{i}.png" for i in range(3)
    ]


# --- AC6: determinism -------------------------------------------------------------------------


@pytest.mark.slow
@needs_ffmpeg
def test_two_runs_give_identical_results(tmp_path: Path, media: MediaFixtures, capsys: Any) -> None:
    results = []
    for name in ("20260101T000000Z-0000000a", "20260101T000000Z-0000000b"):
        run = make_run(tmp_path, fixture_video(media), capsys, name)
        result, path = keyframes.extract_keyframes(run, _ref(run))
        results.append(read_envelope(path)["result"])
        assert result.frames
    assert results[0] == results[1]


# --- AC7: argument lists only; names with spaces and non-ASCII characters ---------------------


@needs_ffmpeg
def test_name_with_spaces_and_non_ascii_characters_works(
    tmp_path: Path, media: MediaFixtures, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "clip vidéo 東京 -x.mp4"
    source = tmp_path / "src" / name
    source.parent.mkdir()
    source.write_bytes(fixture_video(media).read_bytes())
    run = make_run(tmp_path, source, capsys)
    seen: list[list[str]] = []
    real = tools.run_tool

    def spy(args: Any, **kwargs: Any) -> Any:
        assert isinstance(args, list)
        assert all(isinstance(a, str) for a in args)
        seen.append(args)
        return real(args, **kwargs)

    monkeypatch.setattr(keyframes, "run_tool", spy)
    code, _, err = run_keyframes(run, capsys, file=f"input/{name}")
    assert code == 0, err
    assert len(_result(run).frames) == 3
    reading = [args for args in seen if any(a.endswith(name) for a in args)]
    assert len(reading) >= 3  # ffprobe, pass 1, pass 2
    for args in reading:
        at = args.index("-protocol_whitelist")
        assert args[at + 1] == "file"
        assert args[args.index("-f") + 1] == "mov"
        assert args[args.index("-enable_drefs") + 1] == "0"
        assert args[args.index("-i") + 1] == "file:" + str((run.path / "input" / name).absolute())


# --- AC8: --help says what keyframes do not mean ----------------------------------------------


def test_help_says_what_the_result_does_not_mean(capsys: Any) -> None:
    code, out, _ = cli(keyframes.main, ["--help"], capsys)
    assert code == 0
    text = " ".join(out.split())
    assert "Keyframes are samples: a scene missing from them was not checked" in text
    assert "creation_time is a container field anyone can set" in text


# --- AC9: playlists and concat files never make the tools open URLs or other files ------------


@pytest.fixture
def http_requests() -> Iterator[tuple[int, list[str]]]:
    """A local HTTP server; yields its port and the paths it was asked for."""
    seen: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], seen
    finally:
        server.shutdown()
        server.server_close()


def _playlists(tmp_path: Path, port: int, media: MediaFixtures) -> dict[str, str]:
    other = fixture_video(media).absolute().as_posix()
    return {
        "playlist.mp4": (
            "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:1\n#EXTINF:1.0,\n"
            f"http://127.0.0.1:{port}/segment.ts\n#EXT-X-ENDLIST\n"
        ),
        "concat.mp4": f"ffconcat version 1.0\nfile '{other}'\n",
    }


@needs_ffmpeg
@pytest.mark.parametrize("name", ["playlist.mp4", "concat.mp4"])
def test_playlist_and_concat_files_are_exit_2_without_any_request(
    tmp_path: Path,
    media: MediaFixtures,
    capsys: Any,
    http_requests: tuple[int, list[str]],
    name: str,
) -> None:
    port, seen = http_requests
    source = tmp_path / name
    source.write_text(_playlists(tmp_path, port, media)[name], encoding="utf-8")
    run = make_run(tmp_path, source, capsys)
    code, _, err = run_keyframes(run, capsys, file=f"input/{name}")
    assert code == ExitCode.BAD_INPUT
    assert "unrecognised content" in err
    assert seen == []


@needs_ffmpeg
@pytest.mark.parametrize("media_type", sorted(keyframes.DEMUXERS))
@pytest.mark.parametrize("name", ["playlist.mp4", "concat.mp4"])
def test_forced_demuxer_refuses_playlists_even_past_the_sniffer(
    tmp_path: Path,
    media: MediaFixtures,
    http_requests: tuple[int, list[str]],
    media_type: str,
    name: str,
) -> None:
    port, seen = http_requests
    source = tmp_path / name
    source.write_text(_playlists(tmp_path, port, media)[name], encoding="utf-8")
    with pytest.raises(BadInputError):
        keyframes.ffprobe_json(need_tool("ffprobe"), source, media_type)
    assert seen == []


# --- AC10: more than 400 scene changes write at most 3 * max_frames PNGs -----------------------


@pytest.mark.slow
@needs_ffmpeg
def test_flicker_with_more_than_400_scene_changes_is_capped(tmp_path: Path, capsys: Any) -> None:
    dark = np.zeros((48, 64, 3), dtype=np.uint8)
    light = np.full((48, 64, 3), 255, dtype=np.uint8)
    # Each picture held for two frames: the scene score is high on every change, so every
    # second frame is a scene change (alternating every frame would score 0).
    frames = [dark if (i // 2) % 2 == 0 else light for i in range(2 * 430)]
    run = make_run(tmp_path, encode(tmp_path / "flicker.mp4", frames), capsys)
    written: list[float] = []
    real = keyframes.extract_frame

    def spy(*args: Any, **kwargs: Any) -> bool:
        written.append(args[4])
        return real(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(keyframes, "extract_frame", spy)
        code, _, err = run_keyframes(run, capsys, "--max-frames", "4", file="input/flicker.mp4")
    assert code == 0, err
    assert 0 < len(written) <= 3 * 4
    result = _result(run)
    assert result.capped is True
    assert len(result.frames) == 2  # dark and light; the rest are duplicates
    assert result.dropped_duplicates == len(written) - 2
    doc = read_envelope(next(run.path.glob("intake/keyframes/*/keyframes.json")))
    assert any("more than 400 scene changes" in w for w in doc["warnings"])
    assert len(list(run.path.rglob("*.png"))) == 2


# --- Containers and rotation ------------------------------------------------------------------


@needs_ffmpeg
def test_matroska_file_is_read_with_the_matroska_demuxer(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    mkv = remux(fixture_video(media), tmp_path / "clip.mkv")
    run = make_run(tmp_path, mkv, capsys)
    code, _, err = run_keyframes(run, capsys, file="input/clip.mkv")
    assert code == 0, err
    assert [f.reason for f in _result(run).frames] == ["first", "scene", "scene"]


@needs_ffmpeg
def test_rotated_video_reports_display_size_and_turns_frames(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    # -display_rotation is counter-clockwise: 90 there is 270 degrees clockwise.
    rotated = remux(fixture_video(media), tmp_path / "rotated.mp4", "-display_rotation", "90")
    run = make_run(tmp_path, rotated, capsys)
    code, _, err = run_keyframes(run, capsys, file="input/rotated.mp4")
    assert code == 0, err
    result = _result(run)
    assert result.video.rotation == 270
    assert (result.video.width, result.video.height) == (240, 320)
    assert open_image(run.path / result.frames[0].path).size == (240, 320)


# --- Pure functions ---------------------------------------------------------------------------


def test_spread_by_time_keeps_first_and_last_and_is_even() -> None:
    times = [0.0, 0.1, 0.2, 1.0, 5.0, 9.8, 10.0]
    assert keyframes.spread_by_time(times, 3) == [0, 4, 6]
    assert keyframes.spread_by_time(times, 1) == [0]
    assert keyframes.spread_by_time(times, 7) == list(range(7))
    assert keyframes.spread_by_time(times, 10) == list(range(7))
    clustered = [0.0, 0.01, 0.02, 0.03]
    assert keyframes.spread_by_time(clustered, 3) == [0, 1, 3]


def test_plan_candidates_thins_to_three_times_max_frames_and_fills_gaps() -> None:
    times = [i * 0.5 for i in range(50)]
    planned, thinned = keyframes.plan_candidates(times, 25.0, 4)
    assert len(planned) == 12  # already more than max_frames: no fill
    assert thinned
    assert planned[0] == keyframes.Candidate(0.0, "first")
    planned, thinned = keyframes.plan_candidates([0.0], 8.0, 40)
    assert [(c.time_s, c.reason) for c in planned] == [(0.0, "first"), (4.0, "fill")]
    assert not thinned
    planned, thinned = keyframes.plan_candidates([0.0], 8.0, 1)
    assert planned == [keyframes.Candidate(0.0, "first")]  # max_frames already planned
    assert not thinned
    assert keyframes.plan_candidates([0.0, 1.0, 2.0], 4.0, 40)[0] == [
        keyframes.Candidate(0.0, "first"),
        keyframes.Candidate(1.0, "scene"),
        keyframes.Candidate(2.0, "scene"),
    ]


def test_gap_fill_splits_the_widest_gap_until_none_exceeds_five_seconds() -> None:
    """B-105 (ADR-0023 section 4.6): the gap to the end counts, so a video with only frame 0
    planned is filled along its whole length; scene frames bound the gaps."""
    planned, _ = keyframes.plan_candidates([0.0], 30.0, 40)
    assert [c.time_s for c in planned] == [0.0, 3.75, 7.5, 11.25, 15.0, 18.75, 22.5, 26.25]
    assert [c.reason for c in planned] == ["first", *["fill"] * 7]
    planned, _ = keyframes.plan_candidates([0.0, 12.0], 14.0, 40)
    assert [(c.time_s, c.reason) for c in planned] == [
        (0.0, "first"), (3.0, "fill"), (6.0, "fill"), (9.0, "fill"), (12.0, "scene"),
    ]  # fmt: skip
    planned, _ = keyframes.plan_candidates([0.0], 5.0, 40)
    assert [c.time_s for c in planned] == [0.0]  # a gap of exactly 5 s is not filled
    assert len(keyframes.plan_candidates([0.0], 600.0, 40)[0]) == 40  # then the fill stops


def test_gap_fill_on_a_long_video_spreads_over_its_length() -> None:
    planned, _ = keyframes.plan_candidates([0.0], 600.0, 40)
    times = [c.time_s for c in planned]
    assert len(times) == 40
    assert times == sorted(times)
    edges = [*times, 600.0]
    assert max(b - a for a, b in itertools.pairwise(edges)) == 18.75


def test_the_maximum_gap_is_five_seconds() -> None:
    assert keyframes.MAX_GAP_S == 5.0


def test_parse_scene_output_uses_exact_pts_and_falls_back_to_pts_time() -> None:
    out = (
        b"frame:0    pts:0       pts_time:0\nlavfi.scene_score=0.000000\n"
        b"frame:1    pts:138240001 pts_time:10800\nlavfi.scene_score=0.5\n"
        b"frame:2    pts:NOPTS   pts_time:NOPTS\n"
        b"frame:3    pts:25600   pts_time:7\n"
    )
    times = keyframes.parse_scene_output(out, Fraction(1, 12800))
    # 138240001 / 12800 = 10800.000078: printed as 10800, the exact value is kept. pts 25600
    # (2 s) disagrees with the printed 7 s: the printed value is used.
    assert times == [0.0, 7.0, 138240001 / 12800]


def _probe_doc(**stream: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "index": 0,
        "codec_type": "video",
        "codec_name": "h264",
        "width": 1920,
        "height": 1080,
        "time_base": "1/90000",
        "avg_frame_rate": "30000/1001",
        "duration": "12.345678",
    }
    base.update(stream)
    return {"streams": [base], "format": {"duration": "12.4", "tags": {}}}


def test_parse_probe_reads_rotation_frame_rate_and_creation_time() -> None:
    doc = _probe_doc(side_data_list=[{"side_data_type": "Display Matrix", "rotation": -90}])
    doc["format"]["tags"]["creation_time"] = "2020-01-01T00:00:00.000000Z" + "x" * 500
    probe = keyframes.parse_probe(doc, "6.1")
    info = probe.info
    assert (info.width, info.height, info.rotation) == (1080, 1920, 90)
    assert info.fps == 29.97
    assert info.duration_s == 12.346
    assert info.creation_time is not None
    assert info.creation_time.untrusted is True
    assert len(info.creation_time.text) == 100
    assert probe.time_base == Fraction(1, 90000)
    tagged = keyframes.parse_probe(_probe_doc(tags={"rotate": "180"}), "6.1").info
    assert tagged.rotation == 180
    assert (tagged.width, tagged.height) == (1920, 1080)


def test_parse_probe_skips_cover_pictures_and_handles_missing_fields() -> None:
    doc = _probe_doc(index=1, avg_frame_rate="0/0", codec_name="Not A Codec!")
    cover = {"index": 0, "codec_type": "video", "disposition": {"attached_pic": 1}}
    doc["streams"].insert(0, cover)
    del doc["streams"][1]["duration"]
    probe = keyframes.parse_probe(doc, "6.1")
    assert probe.stream_index == 1
    assert probe.info.fps is None
    assert probe.info.codec == "unknown"
    assert probe.info.duration_s == 12.4


@pytest.mark.parametrize(
    "change",
    [
        {"codec_type": "audio"},
        {"width": 0},
        {"width": "1920"},
        {"time_base": "0/1"},
        {"duration": "nan"},
    ],
)
def test_parse_probe_refuses_streams_it_cannot_use(change: dict[str, Any]) -> None:
    doc = _probe_doc(**change)
    if "duration" in change:
        doc["format"]["duration"] = "-1"
    with pytest.raises(BadInputError):
        keyframes.parse_probe(doc, "6.1")


@needs_ffmpeg
def test_protocol_whitelist_alone_blocks_a_playlist_url(
    tmp_path: Path, media: MediaFixtures, http_requests: tuple[int, list[str]]
) -> None:
    # Without a forced demuxer ffprobe detects the HLS playlist; the whitelist still refuses
    # its http segment, so no request reaches the server.
    port, seen = http_requests
    source = tmp_path / "playlist.m3u8"
    source.write_text(_playlists(tmp_path, port, media)["playlist.mp4"], encoding="utf-8")
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [need_tool("ffprobe"), "-v", "error", *keyframes.INPUT_GUARD, "-i", "file:" + str(source)],
        capture_output=True,
        timeout=60,
        check=False,
    )
    # This message appears only when the guard was applied (ffmpeg's file protocol would also
    # refuse http by its default child whitelist, silently).
    assert b"not on whitelist 'file'" in done.stderr
    assert seen == []


@needs_ffmpeg
def test_frames_larger_than_the_header_says_are_exit_4(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ffmpeg = need_tool("ffmpeg")
    parts = []
    for name, size in (("small", (64, 48)), ("large", (128, 96))):
        mp4 = encode(tmp_path / f"{name}.mp4", [make_scene(5, size)] * VIDEO_FPS)
        raw = tmp_path / f"{name}.h264"
        subprocess.run(  # noqa: S603 - fixed argument list
            [ffmpeg, "-v", "error", "-y", "-i", str(mp4), "-c", "copy", "-f", "h264", str(raw)],
            check=True,
            capture_output=True,
            timeout=60,
        )
        parts.append(raw.read_bytes())
    joined = tmp_path / "joined.h264"
    joined.write_bytes(b"".join(parts))
    mixed = remux(joined, tmp_path / "mixed.mp4", "-f", "h264", "-r", str(VIDEO_FPS))
    run = make_run(tmp_path, mixed, capsys)
    monkeypatch.setattr(keyframes, "MAX_FRAME_PIXELS", 64 * 48)  # the header's size passes
    code, _, err = run_keyframes(run, capsys, file="input/mixed.mp4")
    assert code == ExitCode.REFUSED, err
    assert "over the limit" in err
    assert not (run.path / "intake").exists()


def test_png_header_over_the_limit_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    png = tmp_path / "frame.png"
    from PIL import Image

    Image.new("RGB", (40, 30)).save(png)
    keyframes.check_frame_size(png)
    monkeypatch.setattr(keyframes, "MAX_FRAME_PIXELS", 40 * 30 - 1)
    with pytest.raises(RefusedError):
        keyframes.check_frame_size(png)
    png.write_bytes(b"not a png at all, just text bytes")
    with pytest.raises(UnavailableError):
        keyframes.check_frame_size(png)


@needs_ffmpeg
def test_fill_time_past_the_last_frame_is_skipped_with_a_warning(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    video = encode(tmp_path / "static.mp4", [make_scene(42, (64, 48))] * (6 * VIDEO_FPS))
    run = make_run(tmp_path, video, capsys)
    real = keyframes.ffprobe_json

    def longer(*args: Any) -> dict[str, Any]:
        doc = real(*args)
        for stream in doc["streams"]:
            stream["duration"] = "20.0"  # fill times 5, 10 and 15 s; the video ends at 6 s
        return doc

    monkeypatch.setattr(keyframes, "ffprobe_json", longer)
    code, _, err = run_keyframes(run, capsys, file="input/static.mp4")
    assert code == 0, err
    result = _result(run)
    assert [f.reason for f in result.frames] == ["first"]
    assert result.dropped_duplicates == 1  # the fill frame at 5 s repeats frame 0
    doc = read_envelope(next(run.path.glob("intake/keyframes/*/keyframes.json")))
    assert [w for w in doc["warnings"] if w.startswith("no frame decoded")] == [
        "no frame decoded at 10.000s (fill)",
        "no frame decoded at 15.000s (fill)",
    ]


@needs_ffmpeg
def test_ffmpeg_exiting_non_zero_is_exit_3_and_leaves_nothing(
    video_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = tools.run_tool

    def failing_png(args: list[str], **kwargs: Any) -> tools.ToolResult:
        if "png" in args:
            return tools.ToolResult(returncode=1, stdout=b"", stderr=b"Conversion failed!\n")
        return real(args, **kwargs)

    monkeypatch.setattr(keyframes, "run_tool", failing_png)
    code, _, err = run_keyframes(video_run, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert "ffmpeg frame extraction failed (exit 1): Conversion failed!" in err
    assert not (video_run.path / "intake").exists()


@needs_ffmpeg
def test_old_ffmpeg_release_is_exit_3(monkeypatch: pytest.MonkeyPatch) -> None:
    for banner, expected in (
        (b"ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright", None),
        (b"ffmpeg version n5.1 Copyright", "n5.1"),
        (b"ffmpeg version N-112345-gabcdef Copyright", "N-112345-gabcdef"),
    ):
        monkeypatch.setattr(
            keyframes, "run_tool", lambda *a, banner=banner, **k: tools.ToolResult(0, banner, b"")
        )
        if expected is None:
            with pytest.raises(UnavailableError, match=r"older than 5\.1"):
                keyframes.ffmpeg_version("ffmpeg")
        else:
            assert keyframes.ffmpeg_version("ffmpeg") == expected


@pytest.mark.slow
@needs_ffmpeg
def test_rerun_into_the_same_directory_removes_stale_frames(video_run: RunDir, capsys: Any) -> None:
    assert run_keyframes(video_run, capsys)[0] == 0
    assert run_keyframes(video_run, capsys, "--max-frames", "2")[0] == 0
    (out,) = video_run.path.glob("intake/keyframes/*/keyframes.json")
    assert sorted(p.name for p in out.parent.glob("*.png")) == ["kf-0000.png", "kf-0001.png"]


@needs_ffmpeg
def test_scene_changes_past_a_short_stated_duration_are_kept(
    video_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The header's duration is the file's own claim; ffmpeg decodes the whole stream.
    real = keyframes.ffprobe_json

    def short(*args: Any) -> dict[str, Any]:
        doc = real(*args)
        doc["format"]["duration"] = "0.5"
        for stream in doc["streams"]:
            stream["duration"] = "0.5"
        return doc

    monkeypatch.setattr(keyframes, "ffprobe_json", short)
    code, _, err = run_keyframes(video_run, capsys)
    assert code == 0, err
    result = _result(video_run)
    assert result.video.duration_s == 0.5
    assert [f.reason for f in result.frames] == ["first", "scene", "scene"]


# --- M4-15: change frames across a pan, at the sharpest moment (ADR-0023 4.6 as amended) ---


def _texture(seed: int, size: tuple[int, int]) -> NDArray[np.float64]:
    return np.asarray(make_scene(seed, size), dtype=np.float64)


def test_phase_shift_recovers_a_translation() -> None:
    frame = _texture(5, (keyframes.MOTION_SIDE, keyframes.MOTION_SIDE)).mean(axis=2)
    moved = np.roll(frame, shift=(-3, 7), axis=(0, 1))  # content 7 px right, 3 px up
    dx, dy = keyframes.phase_shift(frame, moved)
    assert (abs(dx), abs(dy)) == (7.0, 3.0)


def test_a_blurred_frame_is_less_sharp() -> None:
    frame = _texture(6, (keyframes.MOTION_SIDE, keyframes.MOTION_SIDE)).mean(axis=2)
    blurred = (frame + np.roll(frame, 1, axis=1) + np.roll(frame, 2, axis=1)) / 3
    assert keyframes.sharpness(blurred) < keyframes.sharpness(frame)


def _samples(dxs: list[float], fps: float = 4.0) -> list[keyframes.Sample]:
    return [keyframes.Sample(i / fps, dx, 0.0, 1.0) for i, dx in enumerate(dxs)]


def test_a_change_frame_follows_a_drift_of_most_of_the_frame() -> None:
    step = 10.0  # px of the MOTION_SIDE square per sample
    samples = _samples([0.0] + [step] * 30)
    times = keyframes.change_times(samples, [0.0])
    per_change = math.floor(keyframes.CHANGE_SHIFT * keyframes.MOTION_SIDE / step) + 1
    assert times == [samples[k * per_change].time_s for k in range(1, len(times) + 1)]
    assert len(times) == 30 // per_change


def test_a_scene_cut_restarts_the_drift() -> None:
    samples = _samples([0.0] + [10.0] * 10)  # 100 px in all: one change without the cut
    assert keyframes.change_times(samples, [0.0]) != []
    assert keyframes.change_times(samples, [0.0, 1.0]) == []  # a cut at 1.0 s resets the sum


def test_a_still_shot_gets_no_change_frame() -> None:
    assert keyframes.change_times(_samples([0.0, 1.0, -1.0] * 20), [0.0]) == []


def test_the_sharpest_sample_near_a_time_is_chosen() -> None:
    samples = [keyframes.Sample(t / 4, 0.0, 0.0, s) for t, s in enumerate([5, 1, 9, 2, 8, 3])]
    assert keyframes.sharpest_near(0.5, samples, 10.0) == 0.5  # 9 within 0.25-1.0
    assert keyframes.sharpest_near(1.0, samples, 10.0) == 0.5
    assert keyframes.sharpest_near(5.0, samples, 10.0) == 5.0  # no sample near: unchanged


@needs_ffmpeg
def test_a_pan_across_scenes_gets_a_keyframe_in_each(tmp_path: Path, capsys: Any) -> None:
    """A camera pans without a cut over four tinted scenes, holding still on the first and
    the last (M3-08's pan video in small): each scene gets a keyframe."""
    width, height, scene_width = 160, 120, 320  # each scene twice the frame, so a frame moved
    tints = [(1.0, 0.35, 0.35), (0.35, 1.0, 0.35), (0.35, 0.35, 1.0), (1.0, 1.0, 0.3)]
    panorama = np.concatenate(  # by 0.5 s still shows one scene in its centre
        [_texture(10 + k, (scene_width, height)) * np.array(tint) for k, tint in enumerate(tints)],
        axis=1,
    )
    span = panorama.shape[1] - width
    hold = VIDEO_FPS  # one second still at each end
    moving = 8 * VIDEO_FPS  # eight seconds of pan
    offsets = [0] * hold + [round(span * i / (moving - 1)) for i in range(moving)] + [span] * hold
    frames = [np.clip(panorama[:, x : x + width], 0, 255).astype(np.uint8) for x in offsets]
    run = make_run(tmp_path, encode(tmp_path / "pan.mp4", frames), capsys)
    code, _, err = run_keyframes(run, capsys, file="input/pan.mp4")
    assert code == 0, err
    result = _result(run)
    assert "change" in {f.reason for f in result.frames}
    seen: set[int] = set()
    for frame in result.frames:  # a scene counts when it fills a quarter of a keyframe's width
        rgb = np.asarray(open_image(run.path / frame.path).convert("RGB"), dtype=np.float64)
        columns = rgb.mean(axis=0)  # mean colour of each column
        colours = columns / np.maximum(columns.max(axis=1, keepdims=True), 1e-9)
        nearest = [int(np.argmin([np.abs(c - np.array(t)).sum() for t in tints])) for c in colours]
        seen |= {k for k in range(len(tints)) if nearest.count(k) >= len(nearest) / 4}
    assert seen == {0, 1, 2, 3}


def test_planned_change_and_fill_frames_move_to_the_sharpest_sample() -> None:
    """`plan_candidates` with samples: change and fill frames move to the sharpness peak within
    SHARP_WINDOW_S, first and scene frames stay at their times, nothing lands past the end."""
    fps = 4.0
    duration = 12.0
    samples = []
    for i in range(int(duration * fps)):
        t = i / fps
        dx = 30.0 if 1.0 < t <= 4.0 else 0.0  # a pan from 1 s to 4 s, then still
        sharp = 9.0 if t in (2.75, 3.25, 9.0, 11.75) else 1.0
        samples.append(keyframes.Sample(t, dx, 0.0, sharp))
    planned, _ = keyframes.plan_candidates([0.0, 6.0], duration, 40, samples)
    by_reason: dict[str, list[float]] = {c.reason: [] for c in planned}
    for c in planned:
        by_reason[c.reason].append(c.time_s)
    assert by_reason["first"] == [0.0]
    assert by_reason["scene"] == [6.0]
    raw = keyframes.change_times(samples, [0.0, 6.0])
    assert raw
    for planned_t, raw_t in zip(sorted(by_reason["change"]), raw, strict=True):
        assert abs(planned_t - raw_t) <= keyframes.SHARP_WINDOW_S
        window = [s for s in samples if abs(s.time_s - raw_t) <= keyframes.SHARP_WINDOW_S]
        assert planned_t == max(window, key=lambda s: (s.sharpness, -abs(s.time_s - raw_t))).time_s
    assert all(t <= duration for t in by_reason.get("fill", []))
    assert 9.0 in by_reason.get("fill", [])  # the fill at 9.0 stays on its sharp sample


def test_the_shift_across_a_cut_is_not_drift() -> None:
    samples = _samples([0.0, 0.0, 0.0, 0.0, 120.0, 0.0])  # a cut at 1.0 s with a large shift
    assert keyframes.change_times(samples, [0.0, 1.0]) == []


# --- M7-08: the same samples and times on every ffmpeg build ------------------------------


def test_the_motion_pass_names_its_scaler_rounding_and_range() -> None:
    """AC2: the motion filter pins the `fps` rounding, the scaler and its flags, and scales in
    YUV with one range on both sides, so no build converts the luma's range (M7-08: ffmpeg 6.1
    and 9.0 expand TV-range luma to gray differently)."""
    assert keyframes.motion_filter(4.0) == (
        "fps=fps=4.000000:round=near,"
        "scale=128:128:flags=area+accurate_rnd+bitexact:in_range=pc:out_range=pc,"
        "format=yuv420p,extractplanes=y"
    )
    assert keyframes.motion_filter(1.25).startswith("fps=fps=1.250000:round=near,")


def _encode_yuv(path: Path, luma: list[NDArray[np.uint8]], *codec: str) -> Path:
    """Encode yuv420p frames with the given luma planes and neutral chroma."""
    ffmpeg = need_tool("ffmpeg")
    height, width = luma[0].shape
    chroma = np.full((height // 2, width // 2), 128, dtype=np.uint8).tobytes()
    subprocess.run(  # noqa: S603 - fixed argument list
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "yuv420p",
            "-s",
            f"{width}x{height}",
            "-r",
            str(VIDEO_FPS),
            "-i",
            "-",
            *codec,
            "-bitexact",
            "-map_metadata",
            "-1",
            str(path),
        ],
        input=b"".join(y.tobytes() + chroma + chroma for y in luma),
        check=True,
        capture_output=True,
        timeout=120,
    )
    return path


def _motion_frames(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[list[keyframes.Sample], NDArray[np.uint8]]:
    """The samples and the small frames the motion pass gives for `path`."""
    seen: list[NDArray[np.uint8]] = []
    real = keyframes.samples_from_frames

    def spy(frames: NDArray[np.uint8], fps: float) -> list[keyframes.Sample]:
        seen.append(frames.copy())
        return real(frames, fps)

    monkeypatch.setattr(keyframes, "samples_from_frames", spy)
    media_type = keyframes.sniff_video(path)
    ffprobe, ffmpeg = keyframes.find_tool("ffprobe"), keyframes.find_tool("ffmpeg")
    probe = keyframes.parse_probe(
        keyframes.ffprobe_json(ffprobe, path, media_type), keyframes.ffmpeg_version(ffmpeg)
    )
    samples = keyframes.motion_samples(ffmpeg, path, media_type, probe)
    return samples, seen[0]


@needs_ffmpeg
def test_the_motion_pass_keeps_the_luma_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The small frames carry the video's own luma: a TV-range value of 16 stays 16, not 0
    (a gray conversion would expand the range, by a formula that changed between ffmpeg
    builds). Blocks of 2x2 equal pixels make the area scaler's average exact."""
    rng = np.random.default_rng(708)
    luma = []
    for _ in range(2 * VIDEO_FPS):
        small = rng.integers(16, 236, size=(128, 128), dtype=np.uint8)
        luma.append(np.kron(small, np.ones((2, 2), dtype=np.uint8)))
    video = _encode_yuv(tmp_path / "luma.mp4", luma, "-c:v", "libx264", "-qp", "0")
    samples, frames = _motion_frames(video, monkeypatch)
    assert len(samples) == len(frames) == 8  # 2 s at MOTION_FPS
    assert frames.shape[1:] == (keyframes.MOTION_SIDE, keyframes.MOTION_SIDE)
    # The `fps` filter keeps the last frame of each output slot (frame 3 of slot 0 at 25 fps):
    # whichever it is, its luma arrives unchanged.
    assert any(np.array_equal(frames[0], y[::2, ::2]) for y in luma[: VIDEO_FPS // 2])
    assert int(np.min(frames)) >= 16
    assert int(np.max(frames)) <= 235


@needs_ffmpeg
def test_an_rgb_video_gets_motion_samples(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A video stored as RGB has no luma plane to extract: it is scaled into YUV first."""
    frames = [make_scene(70 + i, (160, 120)) for i in range(2 * VIDEO_FPS)]
    ffmpeg = need_tool("ffmpeg")
    path = tmp_path / "rgb.mp4"
    subprocess.run(  # noqa: S603 - fixed argument list
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "160x120",
            "-r",
            str(VIDEO_FPS),
            "-i",
            "-",
            "-c:v",
            "libx264rgb",
            "-pix_fmt",
            "rgb24",
            "-bitexact",
            "-map_metadata",
            "-1",
            str(path),
        ],
        input=b"".join(frame.tobytes() for frame in frames),
        check=True,
        capture_output=True,
        timeout=120,
    )
    samples, small = _motion_frames(path, monkeypatch)
    assert len(samples) == 8
    assert small.shape == (8, keyframes.MOTION_SIDE, keyframes.MOTION_SIDE)


def _sharp(values: list[float], fps: float = 4.0) -> list[keyframes.Sample]:
    return [keyframes.Sample(i / fps, 0.0, 0.0, v) for i, v in enumerate(values)]


def test_a_near_tie_in_sharpness_keeps_the_nearest_sample() -> None:
    """AC3: a sample sharper than the nearest by less than SHARP_MARGIN does not take its
    place (M7-06: 942.19 against 940.23 picked 34.25 s on one build and 34.75 s on the
    other)."""
    margin = keyframes.SHARP_MARGIN
    # 34.375 s lies between 34.25 and 34.5 (equally near: the earlier is the nearest).
    samples = [
        keyframes.Sample(34.0 + i / 4, 0.0, 0.0, v) for i, v in enumerate([935, 940, 910, 942])
    ]
    assert keyframes.sharpest_near(34.375, samples, 100.0) == 34.25
    nearer = [
        keyframes.Sample(s.time_s, 0, 0, 100.0 if s.time_s == 34.25 else 0.0) for s in samples
    ]
    just_under = [*nearer[:3], keyframes.Sample(34.75, 0, 0, 100.0 * (1 + margin) * 0.999)]
    assert keyframes.sharpest_near(34.375, just_under, 100.0) == 34.25


def test_a_clearly_sharper_sample_replaces_the_nearest() -> None:
    """AC3: a sample sharper than the nearest by more than SHARP_MARGIN takes its place; among
    samples within the margin of the sharpest, the nearest wins, then the earlier."""
    margin = keyframes.SHARP_MARGIN
    clear = _sharp([10.0, 10.0, 10.0 * (1 + margin) * 1.01, 1.0, 1.0])
    assert keyframes.sharpest_near(0.25, clear, 10.0) == 0.5
    assert keyframes.sharpest_near(0.25, _sharp([5.0, 1.0, 9.0, 1.0]), 10.0) == 0.5
    # 0.0 and 0.5 are both within the margin of the sharpest (0.5) and equally near 0.25.
    both = _sharp([9.0 / (1 + margin / 2), 1.0, 9.0, 1.0])
    assert keyframes.sharpest_near(0.25, both, 10.0) == 0.0
    assert keyframes.sharpest_near(0.5, [], 10.0) == 0.5  # no sample near: unchanged
    assert keyframes.sharpest_near(9.9, _sharp([1.0] * 39 + [1.0, 50.0]), 9.95) == 9.95


def test_the_sharpness_margin_is_five_percent() -> None:
    assert keyframes.SHARP_MARGIN == 0.05


def _rolled_frames(shifts: list[int], noise: float, seed: int) -> NDArray[np.uint8]:
    """Small grey frames of one texture, each moved right by the next shift (whole pixels),
    plus uniform noise of up to `noise` grey levels."""
    side = keyframes.MOTION_SIDE
    base = _texture(seed, (side, side)).mean(axis=2)
    rng = np.random.default_rng(seed)
    frames = []
    offset = 0
    for shift in [0, *shifts]:
        offset += shift
        frame = np.roll(base, offset, axis=1) + rng.uniform(-noise, noise, base.shape)
        frames.append(np.clip(np.round(frame), 0, 255).astype(np.uint8))
    return np.stack(frames)


def test_a_drift_a_hair_from_the_threshold_gives_the_same_times_under_noise() -> None:
    """Deliverable 5: a pan whose summed drift reaches 89 px (the limit is 0.7 * 128 = 89.6)
    and then 90 px gives one change frame, at the sample that crosses the limit; one grey
    level of noise on every pixel changes no shift and so no time."""
    limit = keyframes.CHANGE_SHIFT * keyframes.MOTION_SIDE
    shifts = [11] * 8 + [1, 1, 0, 0]  # 88, 89 (a hair under the limit), 90 (over it)
    assert sum(shifts[:9]) < limit < sum(shifts[:10])
    clean = keyframes.samples_from_frames(_rolled_frames(shifts, 0.0, 11), 4.0)
    noisy = keyframes.samples_from_frames(_rolled_frames(shifts, 1.0, 11), 4.0)
    assert [abs(s.dx) for s in clean] == [0.0, *map(float, shifts)]
    assert [(s.dx, s.dy) for s in noisy] == [(s.dx, s.dy) for s in clean]
    assert keyframes.change_times(clean, [0.0]) == keyframes.change_times(noisy, [0.0]) == [2.5]


def test_planned_times_hold_under_a_sharpness_perturbation_below_the_margin() -> None:
    """Deliverable 5: perturbing every sample's sharpness by up to a quarter of SHARP_MARGIN
    (two samples' ratio by up to about half of it, more than the 2.3 % one sample differed by
    between two builds before M7-08) leaves every planned time as it was, near-ties
    included."""
    margin = keyframes.SHARP_MARGIN
    rng = np.random.default_rng(8)
    duration = 40.0
    base = []
    for i in range(int(duration * 4)):
        t = i / 4
        dx = 12.0 if 10.0 <= t < 14.0 else 0.0  # one pan: change frames, then fills
        sharp = 900.0 + 3.0 * (i % 3)  # near-ties: 900, 903, 906 (within 0.7 %)
        if i % 17 == 0:
            sharp *= 1.5  # clear winners
        base.append(keyframes.Sample(t, dx, 0.0, sharp))
    planned, _ = keyframes.plan_candidates([0.0], duration, 40, base)
    assert {c.reason for c in planned} >= {"first", "change", "fill"}
    for _ in range(20):
        factors = rng.uniform(1 - margin / 4, 1 + margin / 4, len(base))
        moved = [
            keyframes.Sample(s.time_s, s.dx, s.dy, s.sharpness * float(f))
            for s, f in zip(base, factors, strict=True)
        ]
        assert keyframes.plan_candidates([0.0], duration, 40, moved)[0] == planned
