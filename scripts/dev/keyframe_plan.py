"""Print a video's keyframe plan and motion samples, to compare ffmpeg builds (M7-08).

Usage:
    uv run python scripts/dev/keyframe_plan.py plan VIDEO [--out PLAN.json] [--vf TEMPLATE]
    uv run python scripts/dev/keyframe_plan.py compare A.json B.json

`plan` runs `keyframes.py`'s pass 1 (scene times) and pass 1b (motion samples) on VIDEO, outside
any run, and writes one JSON document: the ffmpeg version, the scene times, every motion sample
(`time_s`, `dx`, `dy`, `sharpness`), the change times, the fill times before they move to the
sharpest sample, and the planned candidates (`time_s`, `reason`). No frame is extracted, so
deduplication (which reads the extracted frames) is not part of the plan. `--vf` replaces the
motion pass's filter chain, with `{fps}` and `{side}` filled in, to try another scaler.

`compare` prints where two plans differ: the planned times only one of them has, the samples
whose shift differs, and the largest relative difference in sharpness.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/is-it-really-real/scripts"))

import keyframes as kf


def plan(video: Path, vf: str | None, max_frames: int) -> dict[str, Any]:
    """The plan of `video` (see the module docstring); `keyframes` is left as it was."""
    motion_filter, sharpest_near = kf.motion_filter, kf.sharpest_near
    try:
        return _plan(video, vf, max_frames)
    finally:
        kf.motion_filter, kf.sharpest_near = motion_filter, sharpest_near


def _plan(video: Path, vf: str | None, max_frames: int) -> dict[str, Any]:
    if vf is not None:
        template = vf
        kf.motion_filter = lambda fps: template.format(fps=f"{fps:.6f}", side=kf.MOTION_SIDE)
    media_type = kf.sniff_video(video)
    ffprobe, ffmpeg = kf.find_tool("ffprobe"), kf.find_tool("ffmpeg")
    probe = kf.parse_probe(kf.ffprobe_json(ffprobe, video, media_type), kf.ffmpeg_version(ffmpeg))
    times, _ = kf.scene_times(ffmpeg, video, media_type, probe, kf.DEFAULT_SCENE)
    samples = kf.motion_samples(ffmpeg, video, media_type, probe)
    duration = probe.info.duration_s
    changes = kf.change_times(samples, times)
    planned, _ = kf.plan_candidates(times, duration, max_frames, samples)
    kf.sharpest_near = lambda time_s, samples, duration_s: time_s
    unmoved, _ = kf.plan_candidates(times, duration, max_frames, samples)
    return {
        "ffmpeg": probe.info.ffmpeg_version,
        "motion_filter": kf.motion_filter(kf.motion_fps(duration)),
        "duration_s": duration,
        "scene": times,
        "change": changes,
        "fill_unmoved": [c.time_s for c in unmoved if c.reason == "fill"],
        "planned": [[c.time_s, c.reason] for c in planned],
        "samples": [[s.time_s, s.dx, s.dy, round(s.sharpness, 3)] for s in samples],
    }


def compare(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    lines = [f"A: ffmpeg {a['ffmpeg']}  B: ffmpeg {b['ffmpeg']}"]
    for key in ("scene", "change", "fill_unmoved"):
        only_a = sorted(set(a[key]) - set(b[key]))
        only_b = sorted(set(b[key]) - set(a[key]))
        lines.append(f"{key}: A {len(a[key])}, B {len(b[key])}; only A {only_a}; only B {only_b}")
    pa = {tuple(p) for p in a["planned"]}
    pb = {tuple(p) for p in b["planned"]}
    lines.append(f"planned: A {len(pa)}, B {len(pb)}")
    lines.append(f"  only A {sorted(pa - pb)}")
    lines.append(f"  only B {sorted(pb - pa)}")
    sa, sb = a["samples"], b["samples"]
    lines.append(f"samples: A {len(sa)}, B {len(sb)}")
    shift = [(x[0], x[1:3], y[1:3]) for x, y in zip(sa, sb, strict=False) if x[1:3] != y[1:3]]
    lines.append(f"samples with another shift: {len(shift)}")
    lines += [f"  {t:9.3f}s A {da} B {db}" for t, da, db in shift[:40]]
    rel = [abs(x[3] - y[3]) / max(x[3], y[3], 1e-9) for x, y in zip(sa, sb, strict=False)]
    if rel:
        lines.append(f"sharpness: largest relative difference {max(rel):.4f}")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("video", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--vf")
    p.add_argument("--max-frames", type=int, default=kf.DEFAULT_MAX_FRAMES)
    c = sub.add_parser("compare")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    args = parser.parse_args()
    if args.command == "plan":
        doc = plan(args.video, args.vf, args.max_frames)
        text = json.dumps(doc, indent=1, sort_keys=True)
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8")
        else:
            print(text)
        print(f"ffmpeg {doc['ffmpeg']}: {len(doc['planned'])} planned", file=sys.stderr)
        return 0
    a = json.loads(args.a.read_text(encoding="utf-8"))
    b = json.loads(args.b.read_text(encoding="utf-8"))
    print("\n".join(compare(a, b)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
