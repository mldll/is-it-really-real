"""Turn labelled forensics runs into results tables (written for M4-06: the runbook is archived
at `git show 54f5813:docs/dev/validation/`, its results are in `docs/VALIDATION.md`, M4).

Usage (from the repository root):
    uv run python scripts/dev/forensics_rates.py tables INDEX [INDEX ...] [--out FILE.md]
    uv run python scripts/dev/forensics_rates.py sweep INDEX [INDEX ...] [--out FILE.md]
    uv run python scripts/dev/forensics_rates.py compare INDEX_A INDEX_B [--out FILE.md]
    uv run python scripts/dev/forensics_rates.py pairs RUN [--match match/match.json]
    uv run python scripts/dev/forensics_rates.py rematch RUN [--match match/match.json]
    uv run python scripts/dev/forensics_rates.py near RUN [--match PATH] [--out FILE.md]
    uv run python scripts/dev/forensics_rates.py ghosts GROUP=GHOSTS.json [...] [--out FILE.md]
    uv run python scripts/dev/forensics_rates.py keyframes RUN
    uv run python scripts/dev/forensics_rates.py c2pa FILE [FILE ...]

An INDEX is the `index.tsv` that `scripts/dev/forensics_batch.sh` writes into a runs
directory: one row per input file with its group (`original`, `reshared`, `edited`, `ai`,
`video`), its run and the step times. The commands read the runs' `irr.intake/1`,
`irr.forensics/1`, `irr.aigen/1` and `irr.detectors/1` records and print markdown:

- `tables`: per group and method, the share of files with at least one region (the
  false-positive rate on real photos); for edited files, whether an edit box (a sidecar
  `<input stem>.edit.txt`, one `x y w h` line per edited area in stored pixels) overlaps a
  top-3 region; `jpeg_dq` periodic rates; watermark matches and the smallest bit errors per
  rule; detector plugin scores; step times; C2PA and XMP source types.
- `sweep`: ELA and noise regions recomputed on the run's subject file for a grid of `z_min`
  values, and copy-move pairs filtered by inliers from the records, with the smallest grid
  value that leaves at most 10 % of real originals with a region.
- `compare`: the same input on two platforms: statuses, region boxes and ranks, rounded scores,
  `periodic`, copy-move pairs and watermark bit errors.
- `pairs`: `--pair SUBJECT CANDIDATE` arguments for `scripts/dev/match_variants.py` from a
  match record (B-134).
- `rematch`: the `match.py` call that compares the subject again with the fetch outputs a
  match record was made from, into `match/match-m4-06.json` (B-106).
- `near`: the match rows the board's evidence cites, with class, PSNR and `near_threshold`
  from a (re-run) match record (B-106).
- `ghosts`: the I-016 JPEG-ghost candidate (`scripts/dev/ghost_variants.py --json`) per group:
  files with a ghost, files with at least one region, and edit boxes under a top-3 region.
- `keyframes`: the keyframes of a video run (B-105).
- `c2pa`: per ingredient of a file's C2PA store as the SDK reads it (with intake's settings),
  whether `validation_results` is present and which codes `validation_status` holds (B-140).

A developer measurement aid: nothing in `skills/` imports it, it writes nothing into runs, and
its output is not evidence. Regions on real photos are false positives only in the sense of
the thresholds in use: a region is a place to look at (ADR-0021 section 4).
"""

import argparse
import csv
import json
import math
import statistics
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

GROUPS = ("original", "reshared", "edited", "ai", "video")
REAL_GROUPS = ("original", "reshared", "edited", "video")
METHODS = ("ela", "noise", "jpeg_dq", "copy_move")
REGION_METHODS = ("ela", "noise", "copy_move")
TOP = 3  # "the edit overlaps a top-3 region" (M4-06 measurement 1)
MAX_HIT_SHARE = 0.25  # a region over more of the picture "finds" any edit (M4-06 results)
FP_TARGET = 0.10  # "at most 10 % false positives on real originals"
ELA_GRID = (6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 14.0, 16.0, 20.0)
NOISE_GRID = (3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0, 10.0)
MIN_BLOCKS_GRID = (4, 8)
INLIER_GRID = (8, 12, 16, 24, 32, 48, 64)

Box = tuple[int, int, int, int]  # x, y, width, height
Json = dict[str, Any]


# --- Reading runs ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    """One input of an index: its group, path as given, run directory and step results."""

    group: str
    input: str
    run: Path
    times: dict[str, float | None]
    exits: dict[str, str]

    @property
    def name(self) -> str:
        return Path(self.input).name


Cells = list[Sequence[object]]


def _number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def read_index(path: Path) -> list[Row]:
    """The rows of one `index.tsv`; run directories resolve against the index's folder."""
    rows: list[Row] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for line in csv.DictReader(handle, delimiter="\t"):
            rows.append(
                Row(
                    group=line["group"],
                    input=line["input"],
                    run=path.parent / line["run"],
                    times={s: _number(line[f"{s}_s"]) for s in ("intake", "forensics", "aigen")},
                    exits={s: line[f"{s}_exit"] for s in ("intake", "forensics", "aigen")},
                )
            )
    return rows


def read_indexes(paths: Sequence[Path]) -> list[Row]:
    return [row for path in paths for row in read_index(path)]


def _result(path: Path) -> Json | None:
    """The `result` of the envelope at `path`, or None when it is missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    result = data.get("result") if isinstance(data, dict) else None
    return result if isinstance(result, dict) else None


def _one(run: Path, pattern: str) -> Json | None:
    """The result of the only envelope matching `pattern` in `run` (the first by name)."""
    found = sorted(run.glob(pattern))
    return _result(found[0]) if found else None


def forensics_record(run: Path) -> Json | None:
    return _one(run, "forensics/forensics-*.json")


def aigen_record(run: Path) -> Json | None:
    return _one(run, "aigen/aigen-*.json")


def detectors_record(run: Path) -> Json | None:
    return _one(run, "aigen/detectors-*.json")


def intake_file(run: Path) -> Json | None:
    record = _result(run / "intake" / "intake.json")
    files = record.get("files") if record else None
    return files[0] if isinstance(files, list) and files else None


def pictures(record: Json | None) -> list[Json]:
    found = record.get("pictures") if record else None
    return [p for p in found if isinstance(p, dict)] if isinstance(found, list) else []


def edit_boxes(row: Row) -> list[Box] | None:
    """The edit boxes of an edited input (`<stem>.edit.txt` next to it), None without one."""
    sidecar = Path(row.input).with_suffix(".edit.txt")
    if not sidecar.is_file():
        return None
    boxes: list[Box] = []
    for line in sidecar.read_text(encoding="utf-8").splitlines():
        parts = line.split("#", 1)[0].split()
        if len(parts) == 4:
            x, y, w, h = (int(v) for v in parts)
            boxes.append((x, y, w, h))
    return boxes


def overlaps(a: Box, b: Box) -> bool:
    """Whether two boxes share a positive area."""
    return min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0]) and min(a[1] + a[3], b[1] + b[3]) > max(
        a[1], b[1]
    )


def region_box(region: Json) -> Box:
    return (int(region["x"]), int(region["y"]), int(region["width"]), int(region["height"]))


def hits(region: Box, boxes: Sequence[Box], picture: tuple[int, int] | None) -> bool:
    """Whether `region` finds an edit: it overlaps an edit box and covers at most
    `MAX_HIT_SHARE` of the picture (`picture` = width, height; None when unknown, then any
    overlap counts). A region over most of the picture overlaps every edit without pointing at
    it (M4-06: a noise region over 75 % of a photo)."""
    if picture is not None and region[2] * region[3] > MAX_HIT_SHARE * picture[0] * picture[1]:
        return False
    return any(overlaps(region, b) for b in boxes)


def top_hits(
    regions: Iterable[Json],
    boxes: Sequence[Box],
    picture: tuple[int, int] | None = None,
    top: int = TOP,
) -> int | None:
    """The best rank (at most `top`) of a region that finds an edit box (`hits`), or None.
    Copy-move rows share their pair's rank, so the top 3 pairs count."""
    ranks = [
        int(r["rank"])
        for r in regions
        if int(r["rank"]) <= top and hits(region_box(r), boxes, picture)
    ]
    return min(ranks) if ranks else None


# --- Formatting ------------------------------------------------------------------------------


def table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> list[str]:
    def cell(value: object) -> str:
        return "-" if value is None else str(value).replace("|", "\\|")

    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return lines


def share(count: int, total: int) -> str:
    return "-" if total == 0 else f"{count}/{total} ({100 * count / total:.0f} %)"


def _median(values: Sequence[float]) -> str:
    return "-" if not values else f"{statistics.median(values):.2f}"


def _by_group(rows: Sequence[Row]) -> Iterator[tuple[str, list[Row]]]:
    for group in [*GROUPS, *sorted({r.group for r in rows} - set(GROUPS))]:
        members = [r for r in rows if r.group == group]
        if members:
            yield group, members


def _image_size(path: Path) -> tuple[int, int] | None:
    """Stored width and height of a picture file, or None when it cannot be read."""
    from PIL import Image

    try:
        with Image.open(path) as image:
            return image.size
    except (OSError, ValueError):
        return None


def picture_size(row: Row) -> tuple[int, int] | None:
    """Width and height of the row's (first) picture, from its forensics record or intake."""
    for p in pictures(forensics_record(row.run)):
        if isinstance(p.get("width"), int) and isinstance(p.get("height"), int):
            return (p["width"], p["height"])
    image = (intake_file(row.run) or {}).get("image") or {}
    if isinstance(image.get("width"), int) and isinstance(image.get("height"), int):
        return (image["width"], image["height"])
    return None


def _method_results(row: Row, method: str) -> list[Json]:
    return [
        p["methods"][method]
        for p in pictures(forensics_record(row.run))
        if isinstance(p.get("methods"), dict) and method in p["methods"]
    ]


# --- tables ----------------------------------------------------------------------------------


def method_rates(rows: Sequence[Row]) -> list[str]:
    """Measurement 1: files with at least one region per group and method (a video counts once,
    with a region on any keyframe), and copy-move files with a verified pair."""
    out: Cells = []
    for group, members in _by_group(rows):
        for method in REGION_METHODS:
            measured = flagged = verified = 0
            skipped: dict[str, int] = {}
            for row in members:
                results = _method_results(row, method)
                ok = [r for r in results if r.get("status") == "ok"]
                for r in results:
                    if r.get("status") != "ok":
                        key = f"{r.get('status')}: {r.get('reason')}"
                        skipped[key] = skipped.get(key, 0) + 1
                if not ok:
                    continue
                measured += 1
                flagged += any(r.get("regions") for r in ok)
                if method == "copy_move":
                    verified += any(
                        p.get("verified") for r in ok for p in (r.get("summary") or {}).get(
                            "pairs", [])
                    )  # fmt: skip
            extra = share(verified, measured) if method == "copy_move" else None
            notes = ", ".join(f"{k} ({v})" for k, v in sorted(skipped.items())) or None
            out.append((group, method, measured, share(flagged, measured), extra, notes))
    return table(
        ("Group", "Method", "Files measured", "With a region", "With a verified pair", "Not ok"),
        out,
    )


def noise_quantised(rows: Sequence[Row]) -> list[str]:
    """M4-01 follow-up: noise regions on pictures whose `log_mad` is 0 (sigma on one step)."""
    out: Cells = []
    for group, members in _by_group(rows):
        zero = with_regions = 0
        for row in members:
            for r in _method_results(row, "noise"):
                if r.get("status") == "ok" and (r.get("summary") or {}).get("log_mad") == 0:
                    zero += 1
                    with_regions += bool(r.get("regions"))
        out.append((group, zero, with_regions))
    return table(("Group", "Pictures with noise log_mad 0", "of them with a noise region"), out)


def edited_hits(rows: Sequence[Row]) -> list[str]:
    """Measurement 1, edited set: per file and method, the best rank (top 3) of a region over
    an edit box."""
    out: Cells = []
    for row in rows:
        if row.group != "edited":
            continue
        boxes = edit_boxes(row)
        info = intake_file(row.run) or {}
        orientation = (info.get("image") or {}).get("orientation")
        cells: list[object] = [row.name, "no .edit.txt" if boxes is None else len(boxes)]
        for method in REGION_METHODS:
            ok = [r for r in _method_results(row, method) if r.get("status") == "ok"]
            if boxes is None or not ok:
                cells.append(None)
                continue
            rank = top_hits(
                (reg for r in ok for reg in r.get("regions", [])), boxes, picture_size(row)
            )
            count = sum(len(r.get("regions", [])) for r in ok)
            cells.append(f"rank {rank} of {count}" if rank else f"no (of {count})")
        cells.append(
            None
            if orientation in (None, 1)
            else f"orientation {orientation}: boxes are stored pixels"
        )
        out.append(cells)
    return table(("File", "Edit boxes", "ela", "noise", "copy_move", "Note"), out)


def _routes(rows: Sequence[Row]) -> Iterator[tuple[str, list[Row]]]:
    """Each group, then its re-share routes by file name (`-msg`, `-social`) when present."""
    for group, members in _by_group(rows):
        yield group, members
        for route in ("msg", "social"):
            part = [r for r in members if f"-{route}" in Path(r.name).stem]
            if part and len(part) < len(members):
                yield f"{group} ({route})", part


def dq_rates(rows: Sequence[Row]) -> list[str]:
    """Measurement 2: `jpeg_dq` periodic per group and re-share route (JPEG files only)."""
    out: Cells = []
    for group, members in _routes(rows):
        ok = [
            r for row in members for r in _method_results(row, "jpeg_dq") if r.get("status") == "ok"
        ]
        periodic = sum(bool((r.get("summary") or {}).get("periodic")) for r in ok)
        values = [
            float(v) for r in ok if (v := (r.get("summary") or {}).get("periodicity")) is not None
        ]
        out.append((group, share(periodic, len(ok)), _median(values)))
    return table(("Group", "Periodic (of JPEGs measured)", "Median periodicity"), out)


def _checks(row: Row) -> list[Json]:
    return [
        w
        for p in pictures(aigen_record(row.run))
        for w in p.get("watermarks", [])
        if isinstance(w, dict)
    ]


def watermark_rates(rows: Sequence[Row]) -> list[str]:
    """Measurement 3: matches and the smallest bit errors per group and rule (all pictures,
    keyframes included); a match in a real group is a blocking finding."""
    out: Cells = []
    for group, members in _by_group(rows):
        rules = sorted({str(w["rule"]) for row in members for w in _checks(row)})
        for rule in rules:
            checks = [w for row in members for w in _checks(row) if w.get("rule") == rule]
            ok = [w for w in checks if w.get("status") == "ok"]
            matched = [row.name for row in members for w in _checks(row)
                       if w.get("rule") == rule and w.get("matched")]  # fmt: skip
            errors = [int(w["bit_errors"]) for w in ok]
            limit = checks[0].get("max_bit_errors") if checks else None
            real = group in REAL_GROUPS
            margin = min(errors) - int(limit) if real and errors and limit is not None else None
            flag = "BLOCKING: match on a real file" if matched and real else None
            out.append((group, rule, len(ok), len(checks) - len(ok), len(matched),
                        min(errors) if errors else None, limit, margin, flag))  # fmt: skip
    return table(
        ("Group", "Rule", "Checked", "Too small", "Matched", "Smallest bit errors", "Limit",
         "Margin", "Finding"),
        out,
    )  # fmt: skip


def watermark_files(rows: Sequence[Row]) -> list[str]:
    """Measurement 3, AI set: per file the rule with the fewest bit errors."""
    out: Cells = []
    for row in rows:
        if row.group != "ai":
            continue
        ok = [w for w in _checks(row) if w.get("status") == "ok"]
        if not ok:
            out.append((row.name, None, None, None, None))
            continue
        best = min(ok, key=lambda w: (int(w["bit_errors"]) / int(w["bits"]), str(w["rule"])))
        out.append((row.name, best["rule"], f"{best['bit_errors']}/{best['bits']}", best["order"],
                    "yes" if any(w.get("matched") for w in ok) else "no"))  # fmt: skip
    return table(("File", "Closest rule", "Bit errors", "Order", "Matched"), out)


def detector_scores(rows: Sequence[Row]) -> list[str]:
    """Optional detector plugin: per group the median score and the share at 0.5 or above."""
    out: Cells = []
    for group, members in _by_group(rows):
        found: dict[str, list[float]] = {}
        failed: dict[str, int] = {}
        for row in members:
            for p in pictures(detectors_record(row.run)):
                for d in p.get("detectors", []):
                    key = f"{d.get('name')} {d.get('plugin_version')}"
                    if d.get("status") == "ok" and d.get("score") is not None:
                        found.setdefault(key, []).append(float(d["score"]))
                    else:
                        failed[key] = failed.get(key, 0) + 1
        for key in sorted(set(found) | set(failed)):
            scores = found.get(key, [])
            high = sum(s >= 0.5 for s in scores)
            out.append((group, key, len(scores), failed.get(key, 0), _median(scores),
                        share(high, len(scores))))  # fmt: skip
    if not out:
        return ["No detector plugin records."]
    return table(("Group", "Detector", "Scored", "Failed", "Median score", "Score >= 0.5"), out)


def times(rows: Sequence[Row]) -> list[str]:
    """Measurement 4 (whole calls): median and largest seconds per step and group."""
    out: Cells = []
    for group, members in _by_group(rows):
        mpx = []
        for row in members:
            size = _pixel_size(row.run)
            if size is not None:
                mpx.append(size[0] * size[1] / 1e6)
        cells: list[object] = [group, len(members), _median(mpx)]
        for step in ("intake", "forensics", "aigen"):
            values = [t for r in members if (t := r.times[step]) is not None]
            cells.append(f"{_median(values)} / {max(values):.2f}" if values else None)
        out.append(cells)
    return table(
        ("Group", "Files", "Median Mpx", "intake s (median / max)", "forensics s", "aigen s"), out
    )


def _pixel_size(run: Path) -> tuple[int, int] | None:
    """The subject's pixel size: the image's, or a video's frame size from its keyframes."""
    info = intake_file(run) or {}
    image = info.get("image") or {}
    if image.get("width") and image.get("height"):
        return int(image["width"]), int(image["height"])
    ref = info.get("keyframes")
    video = ((_result(run / ref) or {}) if isinstance(ref, str) else {}).get("video") or {}
    if video.get("width") and video.get("height"):
        return int(video["width"]), int(video["height"])
    return None


TIMING_MPX = 12.0


def timing_picks(rows: Sequence[Row]) -> list[str]:
    """Measurement 4: per group the file closest to 12 Mpx, and every video's frame size and
    keyframe count, so the per-method timing runs need no look into a run."""
    out: Cells = []
    for group, members in _by_group(rows):
        sized = [(r, s) for r in members if (s := _pixel_size(r.run)) is not None]
        if group == "video":
            for row, (w, h) in sized:
                frames = len(pictures(forensics_record(row.run)))
                out.append((group, row.name, f"{w}x{h}", f"{frames} keyframe(s)", row.run.name))
        elif sized:
            row, (w, h) = min(sized, key=lambda rs: abs(rs[1][0] * rs[1][1] / 1e6 - TIMING_MPX))
            out.append((group, row.name, f"{w}x{h}", f"{w * h / 1e6:.1f} Mpx", row.run.name))
    return table(("Group", "File", "Size", "Pictures", "Run"), out)


def failures(rows: Sequence[Row]) -> list[str]:
    bad = [
        (r.group, r.name, step, code)
        for r in rows
        for step, code in r.exits.items()
        if code not in ("0", "-")
    ]
    return table(("Group", "File", "Step", "Exit"), bad) if bad else ["Every step exited 0."]


def _short(uri: object) -> str:
    """The last path segment of a source-type URI; intake records XMP values as `{text,
    untrusted}`, whose text is the URI."""
    if isinstance(uri, dict) and "text" in uri:
        uri = uri["text"]
    return str(uri).rstrip("/").rsplit("/", 1)[-1]


def provenance(rows: Sequence[Row]) -> list[str]:
    """Measurements 5 and 6: files with a C2PA store or XMP source types, and AI declarations."""
    out: Cells = []
    for row in rows:
        info = intake_file(row.run) or {}
        c2pa = info.get("c2pa") or {}
        meta = info.get("metadata") or {}
        xmp = [_short(v) for v in meta.get("xmp_digital_source_types") or []]
        declared = sorted({str(d.get("rule")) for d in meta.get("ai_declarations") or []})
        if not (c2pa.get("present") or xmp or declared):
            continue
        out.append((
            row.group, row.name,
            c2pa.get("validation_state") if c2pa.get("present") else "no store",
            ", ".join(_short(t) for t in c2pa.get("source_types") or []) or None,
            len(c2pa.get("ingredients") or []) if c2pa.get("present") else None,
            ", ".join(xmp) or None, ", ".join(declared) or None,
        ))  # fmt: skip
    if not out:
        return ["No file has a C2PA store, XMP source types or AI declarations."]
    return table(
        ("Group", "File", "C2PA state", "C2PA source types", "Ingredient manifests",
         "XMP source types", "AI declarations"),
        out,
    )  # fmt: skip


def tables(rows: Sequence[Row]) -> list[str]:
    sections = [
        ("1. Files with at least one region (provisional thresholds)", method_rates(rows)),
        ("1. Noise regions on pictures with log_mad 0 (M4-01 follow-up)", noise_quantised(rows)),
        ("1. Edited files: an edit box under a top-3 region", edited_hits(rows)),
        ("2. jpeg_dq periodic", dq_rates(rows)),
        ("3. Watermarks per group and rule", watermark_rates(rows)),
        ("3. Watermarks, AI files", watermark_files(rows)),
        ("Detector plugin", detector_scores(rows)),
        ("4. Step times (whole calls, seconds)", times(rows)),
        ("4. Files for the per-method timing", timing_picks(rows)),
        ("Exit codes", failures(rows)),
        ("5, 6. C2PA, XMP source types, AI declarations", provenance(rows)),
    ]
    lines = [f"# M4-06 tables ({len(rows)} files)", ""]
    for title, body in sections:
        lines += [f"## {title}", "", *body, ""]
    return lines


# --- sweep -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Grids:
    """Per picture the ELA and noise z grids (None when the method did not apply)."""

    ela: Any
    noise: Any
    reduced: tuple[int, int]  # width, height of the picture noise was measured on
    full: tuple[int, int]  # width, height of the stored picture


def z_grids(path: Path, *, ela: bool) -> Grids:
    """The robust z grids `forensics.py` thresholds, recomputed on the stored pixels."""
    import numpy as np
    from irr_common import forensics as fx
    from irr_common.media import open_image_stored

    fx.configure()
    image = open_image_stored(path)
    rgb = np.ascontiguousarray(np.asarray(image.convert("RGB"), dtype=np.uint8))
    ela_z = None
    if ela and rgb.shape[0] * rgb.shape[1] <= fx.MAX_PIXELS:
        values = fx.ela_blocks(rgb, fx.jpeg_roundtrip(rgb))
        ela_z, _, _ = fx.robust_z(values, np.ones(values.shape, dtype=bool), fx.ELA_MAD_FLOOR)
    reduced, _ = fx.reduce_to(rgb, fx.MAX_PIXELS)
    sigmas, defined = fx.noise_sigmas(fx.luminance(reduced))
    noise_z = None
    if defined.any():
        logs = np.log(np.where(defined, sigmas, 1.0))
        noise_z, _, _ = fx.robust_z(logs, defined, fx.NOISE_MAD_FLOOR)
    return Grids(
        ela=ela_z,
        noise=noise_z,
        reduced=(int(reduced.shape[1]), int(reduced.shape[0])),
        full=(int(rgb.shape[1]), int(rgb.shape[0])),
    )


def full_size(box: Box, reduced: tuple[int, int], full: tuple[int, int]) -> Box:
    """A box of the reduced copy in full-size pixels, rounded outward and clipped to the
    picture, as `irr_common.forensics` maps noise regions back."""
    if reduced == full:
        return box
    fx_, fy_ = full[0] / reduced[0], full[1] / reduced[1]
    x0, y0 = math.floor(box[0] * fx_), math.floor(box[1] * fy_)
    x1 = min(full[0], math.ceil((box[0] + box[2]) * fx_))
    y1 = min(full[1], math.ceil((box[1] + box[3]) * fy_))
    return (x0, y0, x1 - x0, y1 - y0)


def regions_at(grids: Grids, method: str, z_min: float, min_blocks: int) -> list[Box]:
    """Region boxes in full-size stored pixels, ranked as `forensics.py` ranks them."""
    from irr_common import forensics as fx

    if method == "ela":
        if grids.ela is None:
            return []
        found = fx.ranked_regions(grids.ela, fx.ELA_BLOCK, 1, z_min, min_blocks)
        return [(r.x, r.y, r.width, r.height) for r in fx.top_regions(found, 10)]
    if grids.noise is None:
        return []
    found = fx.ranked_regions(grids.noise, fx.NOISE_BLOCK, 1, z_min, min_blocks)
    found += fx.ranked_regions(grids.noise, fx.NOISE_BLOCK, -1, z_min, min_blocks)
    return [
        full_size((r.x, r.y, r.width, r.height), grids.reduced, grids.full)
        for r in fx.top_regions(found, 10)
    ]


def _ok(row: Row, method: str) -> bool:
    """Whether the record measured `method` on the subject picture (status ok)."""
    return any(r.get("status") == "ok" for r in _method_results(row, method))


def _subject_file(row: Row) -> Path | None:
    record = forensics_record(row.run)
    first = pictures(record)[0] if pictures(record) else None
    if not first or first.get("keyframe") is not None:
        return None  # videos are left out of the sweep (keyframes)
    return row.run / str(first["path"])


def _consistency(row: Row, grids: Grids) -> str | None:
    """A note when the recomputed regions at the record's thresholds differ from the record."""
    from irr_common import forensics as fx

    record = forensics_record(row.run)
    methods = pictures(record)[0]["methods"] if pictures(record) else {}
    defaults = {
        "ela": (fx.ELA_Z_MIN, fx.ELA_MIN_BLOCKS),
        "noise": (fx.NOISE_Z_MIN, fx.NOISE_MIN_BLOCKS),
    }
    for method, (z_min, min_blocks) in defaults.items():
        result = methods.get(method) or {}
        if result.get("status") != "ok":
            continue
        recorded = [region_box(r) for r in result.get("regions", [])]
        if regions_at(grids, method, z_min, min_blocks) != recorded:
            return f"{row.name}: recomputed {method} regions differ from the record"
    return None


def sweep(rows: Sequence[Row]) -> list[str]:
    """Measurement 1, other thresholds: per grid value the share of originals and re-shared
    photos with a region, and the edited files with an edit box under a top-3 region."""
    groups = ("original", "reshared", "edited")
    grids: dict[str, list[tuple[Row, Grids]]] = {g: [] for g in groups}
    notes: list[str] = []
    for row in rows:
        path = _subject_file(row) if row.group in groups else None
        if path is None:
            continue
        g = z_grids(path, ela=_ok(row, "ela"))
        grids[row.group].append((row, g))
        if (note := _consistency(row, g)) is not None:
            notes.append(note)
    lines = ["# M4-06 threshold sweep", ""]
    for method, grid in (("ela", ELA_GRID), ("noise", NOISE_GRID)):
        lines += [f"## {method}", ""]
        body: Cells = []
        for min_blocks in MIN_BLOCKS_GRID:
            for z_min in grid:
                cells: list[object] = [z_min, min_blocks]
                for group in ("original", "reshared"):
                    found = [bool(regions_at(g, method, z_min, min_blocks))
                             for row, g in grids[group] if _ok(row, method)]  # fmt: skip
                    cells.append(share(sum(found), len(found)))
                n_hits = total = 0
                for row, g in grids["edited"]:
                    boxes = edit_boxes(row)
                    if not boxes or not _ok(row, method):
                        continue
                    total += 1
                    top = regions_at(g, method, z_min, min_blocks)[:TOP]
                    n_hits += any(hits(r, boxes, g.full) for r in top)
                cells.append(share(n_hits, total))
                body.append(cells)
        lines += table(("z_min", "min_blocks", "Originals with a region", "Re-shared with a region",
                        "Edited: edit under a top-3 region"), body)  # fmt: skip
        originals = [(r, g) for r, g in grids["original"] if _ok(r, method)]
        lines += ["", *_smallest(method, grid, originals), ""]
    lines += ["## copy_move (from the records, verified pairs only)", "", *_inlier_sweep(rows), ""]
    lines += ["## Consistency", "", *(notes or ["Recomputed regions equal the records."]), ""]
    return lines


def _smallest(
    method: str, grid: Sequence[float], originals: Sequence[tuple[Row, Grids]]
) -> list[str]:
    out: list[str] = []
    for min_blocks in MIN_BLOCKS_GRID:
        usable = [g for _, g in originals]
        pick = next(
            (z for z in grid
             if usable and sum(bool(regions_at(g, method, z, min_blocks)) for g in usable)
             <= FP_TARGET * len(usable)),
            None,
        )  # fmt: skip
        text = "none in the grid" if pick is None else f"z_min {pick}"
        out.append(f"- min_blocks {min_blocks}: smallest z_min with at most 10 % of originals "
                   f"flagged: {text}")  # fmt: skip
    return out


def _verified_pairs(row: Row, min_inliers: int) -> list[Json]:
    return [
        p
        for r in _method_results(row, "copy_move")
        if r.get("status") == "ok"
        for p in (r.get("summary") or {}).get("pairs", [])
        if p.get("verified") and int(p["inliers"]) >= min_inliers
    ]


def _inlier_sweep(rows: Sequence[Row]) -> list[str]:
    body: Cells = []
    for min_inliers in INLIER_GRID:
        cells: list[object] = [min_inliers]
        for group in ("original", "reshared"):
            members = [r for r in rows if r.group == group and _method_results(r, "copy_move")]
            cells.append(share(sum(bool(_verified_pairs(r, min_inliers)) for r in members),
                               len(members)))  # fmt: skip
        n_hits = total = 0
        for row in rows:
            boxes = edit_boxes(row) if row.group == "edited" else None
            if not boxes:
                continue
            total += 1
            size = picture_size(row)
            pairs = _verified_pairs(row, min_inliers)[:TOP]
            n_hits += any(
                hits((int(e["x"]), int(e["y"]), int(e["width"]), int(e["height"])), boxes, size)
                for p in pairs for e in (p["source"], p["target"])
            )  # fmt: skip
        cells.append(share(n_hits, total))
        body.append(cells)
    return table(("Min inliers", "Originals with a pair", "Re-shared with a pair",
                  "Edited: edit under a top-3 pair"), body)  # fmt: skip


# --- compare ---------------------------------------------------------------------------------


def _key(row: Row) -> tuple[str, str]:
    return (row.group, row.name)


def _numbers(value: object) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, dict):
        return [n for k in sorted(value) for n in _numbers(value[k])]
    if isinstance(value, list):
        return [n for v in value for n in _numbers(v)]
    return []


def _shape(result: Json) -> object:
    """What must be equal across platforms: status, region boxes, ranks and directions,
    `periodic`, pair boxes and `verified`."""
    summary = result.get("summary") or {}
    regions = [(r["rank"], r["direction"], *region_box(r)) for r in result.get("regions", [])]
    pairs = (
        [(p["rank"], p["verified"]) for p in summary.get("pairs", [])]
        if isinstance(summary, dict)
        else []
    )
    periodic = summary.get("periodic") if isinstance(summary, dict) else None
    return (result.get("status"), regions, pairs, periodic)


def compare_picture(a: Json, b: Json) -> tuple[list[str], list[str]]:
    """(findings, number-only differences) between two records of one picture."""
    findings: list[str] = []
    numbers: list[str] = []
    for method in METHODS:
        ra, rb = (a.get("methods") or {}).get(method), (b.get("methods") or {}).get(method)
        if ra is None and rb is None:
            continue
        if ra is None or rb is None:
            findings.append(f"{method}: measured on one platform only")
            continue
        if _shape(ra) != _shape(rb):
            findings.append(f"{method}: status, regions or pairs differ")
            continue
        na = _numbers([ra.get("summary"), [r.get("score") for r in ra.get("regions", [])]])
        nb = _numbers([rb.get("summary"), [r.get("score") for r in rb.get("regions", [])]])
        if na != nb:
            worst = max(
                (abs(x - y) / max(abs(x), abs(y), 1e-12) for x, y in zip(na, nb, strict=False)),
                default=0.0,
            )
            numbers.append(f"{method}: rounded numbers differ (largest relative {worst:.2%})")
    if bool(a.get("watermarks")) != bool(b.get("watermarks")):
        findings.append("watermarks: checked on one platform only")
    wa = {w["rule"]: w for w in a.get("watermarks", [])}
    wb = {w["rule"]: w for w in b.get("watermarks", [])}
    for rule in sorted(set(wa) | set(wb)):
        ea, eb = wa.get(rule, {}), wb.get(rule, {})
        if (ea.get("matched"), ea.get("status")) != (eb.get("matched"), eb.get("status")):
            findings.append(f"watermark {rule}: status or match differs")
        elif ea.get("bit_errors") != eb.get("bit_errors"):
            numbers.append(
                f"watermark {rule}: bit errors {ea.get('bit_errors')} / {eb.get('bit_errors')}"
            )
    return findings, numbers


def _merged(row: Row) -> dict[str, Json]:
    """Per picture sha256: its forensic methods and watermark checks."""
    found: dict[str, Json] = {}
    for p in pictures(forensics_record(row.run)):
        found.setdefault(str(p["sha256"]), {})["methods"] = p.get("methods") or {}
    for p in pictures(aigen_record(row.run)):
        found.setdefault(str(p["sha256"]), {})["watermarks"] = p.get("watermarks") or []
    for picture in found.values():
        picture.setdefault("methods", {})
        picture.setdefault("watermarks", [])
    return found


def compare(a_rows: Sequence[Row], b_rows: Sequence[Row]) -> list[str]:
    """Measurement 7: each input present in both indexes, picture by picture (by sha256; a
    video's keyframes differ by ffmpeg build, so their pictures pair by position instead)."""
    b_by_key = {_key(r): r for r in b_rows}
    out: Cells = []
    for row in a_rows:
        other = b_by_key.get(_key(row))
        if other is None:
            out.append((row.group, row.name, "missing on the second platform", None))
            continue
        pa, pb = _merged(row), _merged(other)
        if row.group == "video" or set(pa) != set(pb):
            pairs = list(zip(pa.values(), pb.values(), strict=False))
            note = "keyframes paired by position" if set(pa) != set(pb) else None
            if len(pa) != len(pb):
                out.append((row.group, row.name, f"{len(pa)} / {len(pb)} pictures", note))
                continue
        else:
            pairs = [(pa[k], pb[k]) for k in sorted(pa)]
            note = None
        findings: list[str] = []
        numbers: list[str] = []
        for x, y in pairs:
            f, n = compare_picture(x, y)
            findings += f
            numbers += n
        verdict = "; ".join(sorted(set(findings))) or "equal"
        detail = "; ".join(x for x in [note, *sorted(set(numbers))] if x) or None
        out.append((row.group, row.name, verdict, detail))
    header = ("Group", "File", "Statuses, regions, matches", "Numbers only")
    return ["# M4-06 platform comparison", "", *table(header, out), ""]


# --- pairs, near, keyframes, c2pa -------------------------------------------------------------


def _keyframe_paths(run: Path) -> dict[int, str]:
    info = intake_file(run) or {}
    ref = info.get("keyframes")
    if not isinstance(ref, str):
        return {}
    record = _result(run / ref) or {}
    return {int(f["index"]): str(f["path"]) for f in record.get("frames", [])}


def subject_picture(run: Path, candidate: Json, frames: dict[int, str]) -> Path:
    """The subject picture a match row compared: the keyframe that gave its class, else the
    subject file."""
    index = candidate.get("keyframe")
    if isinstance(index, int) and index in frames:
        return run / frames[index]
    info = intake_file(run) or {}
    return run / str(info.get("path"))


def pairs(run: Path, match: str) -> list[str]:
    record = _result(run / match) or {}
    frames = _keyframe_paths(run)
    lines = []
    for c in record.get("candidates", []):
        if c.get("class") == "undecodable":
            continue
        image = (c.get("image") or {}).get("path")
        if not image:
            continue
        subject = subject_picture(run, c, frames)
        lines.append(f"# {c['id']} {c.get('class')} {c.get('image_url', '')[:90]}")
        lines.append(f'--pair "{subject.as_posix()}" "{(run / image).as_posix()}"')
    return lines or ["No comparable candidates."]


CITED_SCHEMAS = ("irr.match/1", "irr.firstseen/1")


def _envelope(path: Path) -> Json:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def cited_candidates(run: Path) -> list[tuple[str, str, str]]:
    """(evidence id, match candidate id, class in the cited record) for every evidence item
    citing a row (`/result/candidates/<i>`) of a match or first-seen record; rows of other
    records (a reverse-search import has candidates too) are left out."""
    board = _result(run / "board.json") or {}
    found = []
    for item in board.get("evidence", []):
        parts = str(item.get("pointer") or "").split("/")
        if len(parts) != 4 or parts[1:3] != ["result", "candidates"] or not parts[3].isdigit():
            continue
        cited = _envelope(run / str(item["file"]))
        if cited.get("schema") not in CITED_SCHEMAS:
            continue
        rows = (cited.get("result") or {}).get("candidates", [])
        index = int(parts[3])
        if index < len(rows):
            row = rows[index]
            found.append((str(item.get("id")), str(row["id"]), str(row.get("class"))))
    return found


def near(run: Path, match: str) -> list[str]:
    """B-106: the cited rows with class, PSNR and `near_threshold` from `match`."""
    record = _result(run / match) or {}
    by_id = {str(c["id"]): c for c in record.get("candidates", [])}
    out: Cells = []
    for evidence, cid, cited_class in sorted(set(cited_candidates(run))):
        c = by_id.get(cid)
        if c is None:
            out.append((evidence, cid, cited_class, "not in this match record", None, None, None))
            continue
        psnr = (c.get("alignment") or {}).get("psnr_db")
        out.append((evidence, cid, cited_class, c.get("class"), psnr, c.get("near_threshold"),
                    (c.get("image_url") or "")[:80]))  # fmt: skip
    flagged = sum(row[5] is True for row in out)
    header = ("Evidence", "Candidate", "Cited class", "Class now", "PSNR dB", "near_threshold",
              "Image URL")  # fmt: skip
    title = f"# {run.name}: {len(out)} cited row(s), {flagged} near_threshold"
    return [title, "", *table(header, out), ""]


def ghosts(groups: Sequence[tuple[str, Path]]) -> list[str]:
    """Measurement 2a: per group the files with a ghost and with a region; for an edited
    group, the files whose edit box (sidecar next to the photo) lies under a top-3 region."""
    out: Cells = []
    for group, path in groups:
        results = json.loads(path.read_text(encoding="utf-8"))
        files = sorted(results)
        with_ghost = sum(results[f].get("ghost") is not None for f in files)
        with_region = sum(bool(results[f].get("regions")) for f in files)
        n_hits = total = 0
        for name in files:
            sidecar = Path(name).with_suffix(".edit.txt")
            if not sidecar.is_file():
                continue
            boxes = edit_boxes(Row(group, name, Path(), {}, {})) or []
            total += 1
            size = _image_size(Path(name))
            top = [tuple(int(v) for v in r[:4]) for r in results[name].get("regions", [])[:TOP]]
            n_hits += any(hits((t[0], t[1], t[2], t[3]), boxes, size) for t in top)
        regions = sum(len(results[f].get("regions", [])) for f in files)
        out.append((group, len(files), share(with_ghost, len(files)),
                    f"{share(with_region, len(files))}, {regions} region(s)",
                    share(n_hits, total) if total else None))  # fmt: skip
    header = ("Group", "Files", "With a ghost", "With a region", "Edit under a top-3 region")
    return ["# M4-06 JPEG ghosts (I-016 candidate)", "", *table(header, out), ""]


REMATCH_OUT = "match/match-m4-06.json"


def rematch(run: Path, match: str) -> list[str]:
    """The `match.py` command line over the fetch outputs and subject file of `match`'s
    envelope (`params`), writing `REMATCH_OUT`."""
    data = json.loads((run / match).read_text(encoding="utf-8"))
    params = data.get("params") or {}
    fetches = " ".join(f"--fetch {f}" for f in params.get("fetch") or [])
    subject = f" --file {params['file']}" if params.get("file") else ""
    return [
        f"uv run skills/is-it-really-real/scripts/match.py --run {run.as_posix()} {fetches}"
        f"{subject} --out {REMATCH_OUT}"
    ]


def keyframes(run: Path) -> list[str]:
    info = intake_file(run) or {}
    ref = info.get("keyframes")
    record = _result(run / ref) if isinstance(ref, str) else None
    if record is None:
        return [f"{run.name}: no keyframes record"]
    frames = record.get("frames", [])
    video = record.get("video") or {}
    return [
        f"{run.name}: {len(frames)} keyframe(s) over {video.get('duration_s')} s, "
        f"capped {record.get('capped')}, duplicates dropped {record.get('dropped_duplicates')}",
        *(f"- {f['index']}: {f['pts_s']} s {f['reason']}" for f in frames),
    ]


# Success codes of the C2PA specification end in these (a heuristic mark; every code is
# printed anyway).
SUCCESS_SUFFIXES = (".validated", ".trusted", ".match", ".insideValidity", ".accessible",
                    ".notRevoked", ".success")  # fmt: skip


def c2pa_statuses(path: Path) -> list[str]:
    """B-140: per ingredient of each manifest, whether `validation_results` is present and the
    codes in `validation_status` (success codes marked). Reads the store as intake does."""
    import c2pa
    from irr_common import c2pa_read, c2pa_trust
    from irr_common.media import sniff_media_type

    media_type = sniff_media_type(path.read_bytes()[:64])
    if media_type is None:
        return [f"{path.name}: unknown media type"]
    settings = c2pa_read.c2pa_settings(
        c2pa_trust.load_trust_anchors(), c2pa_trust.load_tsa_anchors()
    )
    try:
        with (
            c2pa.Context.from_dict(settings) as context,
            path.open("rb") as stream,
            c2pa.Reader(media_type, stream, None, context) as reader,
        ):
            store = json.loads(str(reader.json()))
    except c2pa.C2paError as err:
        return [f"{path.name}: no readable store ({type(err).__name__})"]
    lines = [f"{path.name}: {len(store.get('manifests', {}))} manifest(s)"]
    for label in sorted(store.get("manifests", {})):
        manifest = store["manifests"][label]
        for n, ingredient in enumerate(manifest.get("ingredients", [])):
            codes = [str(e.get("code")) for e in ingredient.get("validation_status") or []]
            successes = [c for c in codes if c.endswith(SUCCESS_SUFFIXES)]
            has_manifest = bool(ingredient.get("active_manifest") or ingredient.get("manifest"))
            has_results = "validation_results" in ingredient
            lines.append(
                f"- ingredient {n + 1} of {label[-12:]}: relationship "
                f"{ingredient.get('relationship')}, manifest {'yes' if has_manifest else 'no'}, "
                f"validation_results {'yes' if has_results else 'no'}, "
                f"validation_status {codes or 'none'}"
                + (f", SUCCESS CODES {successes}" if successes else "")
            )
    return lines


# --- CLI -------------------------------------------------------------------------------------


def _emit(lines: Sequence[str], out: Path | None) -> None:
    text = "\n".join(lines) + "\n"
    if out is None:
        sys.stdout.write(text)
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")  # UTF-8 also from PowerShell 5
        print(f"-> {out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="forensics_rates.py", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("tables", "sweep"):
        p = sub.add_parser(name)
        p.add_argument("index", nargs="+", type=Path)
        p.add_argument("--out", type=Path)
    p = sub.add_parser("compare")
    p.add_argument("first", type=Path)
    p.add_argument("second", type=Path)
    p.add_argument("--out", type=Path)
    commands = (("pairs", "match/match.json"), ("rematch", "match/match.json"),
                ("near", REMATCH_OUT))  # fmt: skip
    for name, default in commands:
        p = sub.add_parser(name)
        p.add_argument("run", type=Path)
        p.add_argument("--match", default=default)
        p.add_argument("--out", type=Path)
    p = sub.add_parser("ghosts")
    p.add_argument("groups", nargs="+", metavar="GROUP=GHOSTS.json")
    p.add_argument("--out", type=Path)
    p = sub.add_parser("keyframes")
    p.add_argument("run", type=Path)
    p = sub.add_parser("c2pa")
    p.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.command == "tables":
        _emit(tables(read_indexes(args.index)), args.out)
    elif args.command == "sweep":
        _emit(sweep(read_indexes(args.index)), args.out)
    elif args.command == "compare":
        _emit(compare(read_index(args.first), read_index(args.second)), args.out)
    elif args.command == "pairs":
        _emit(pairs(args.run, args.match), args.out)
    elif args.command == "rematch":
        _emit(rematch(args.run, args.match), args.out)
    elif args.command == "near":
        _emit(near(args.run, args.match), args.out)
    elif args.command == "ghosts":
        pairs_ = [tuple(g.split("=", 1)) for g in args.groups]
        if any(len(g) != 2 for g in pairs_):
            parser.error("ghosts: give GROUP=GHOSTS.json")
        _emit(ghosts([(g[0], Path(g[1])) for g in pairs_]), args.out)
    elif args.command == "keyframes":
        _emit(keyframes(args.run), None)
    else:
        _emit([line for f in args.files for line in c2pa_statuses(f)], None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
