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
"""Pixel forensics of the subject: error level analysis, noise residual, JPEG double
compression and copy-move (tasks M4-01 to M4-03; ADR-0021 sections 1-5).

Every picture of the subject (the image, or each keyframe of a video) is measured by fixed
methods on its stored pixels (before EXIF orientation):

- `ela` (JPEG files only, at most 40 Mpx): the difference to one re-save at quality 90, per
  16 px block, as a robust z-score against the picture's blocks; regions of z >= 6.
- `noise` (every picture; above 40 Mpx on an area-reduced copy): the noise level of a median
  filter residual on low-gradient pixels, per 32 px block, as a robust z-score of its
  logarithm; regions of |z| >= 6, `high` (noisier than the rest) or `low` (smoother).
- `jpeg_dq` (JPEG files with an 8-bit luminance table, at most 40 Mpx): how periodic the
  histograms of the luminance DCT coefficients are (`periodic`: compressed at least twice with
  different tables). It gives no regions: the local reading of its spec, JPEG ghosts, is
  switched off (ADR-0021 as amended on 2026-11-09: on real photos it marked areas of most
  untouched pictures and found a pasted area in about half of the cases it is meant for).
- `copy_move` (every picture; longer side above 2048 px on an area-reduced copy): SIFT
  keypoints matched against the picture itself (g2NN, ratio 0.5), clustered by RANSAC
  similarity transforms (at least 8 inliers, at most 5 transforms) and verified by
  correlation (>= 0.8): pairs of areas that match each other (moved, possibly scaled or
  turned), each with its source and target box, transform, inliers and correlation.

A video's keyframes are measured in up to `--jobs` worker processes (default: the available
CPUs, at most 4), and method results that earlier records of the same run already hold for the
same picture, code (`tools.forensics_code`), libraries and parameters are reused instead of
measured again (`--no-reuse` turns this off). Neither changes the result: each worker runs
OpenCV on one thread, and a reused result is the one a new measurement would give.

Each method reports a status and whole-picture statistics; `ela` and `noise` also at most 10
ranked regions (in stored pixels) and a map PNG under `forensics/maps/<sha8>/`; `copy_move` two
region rows per pair (source and target) and a mask PNG there. The record is `detector`
evidence of origin `subject` (families `ela`, `noise`, `jpeg-dq`, `copy-move`) that can only
support `H:manipulated`, and never yields a gate tag.

Meaning: a region is a place where the picture differs from the rest of itself by that
method's measure: a place to look at, not evidence of manipulation on its own. ELA lights up
edges, text and saturated areas, and is flat on pictures re-saved many times; noise levels
change with exposure, focus and denoising. `periodic` means compressed at least twice, which
nearly every shared photo is; it points at no area, and `periodic` false does not mean the
file was saved once (a second save at a lower quality, or a resize, often leaves
little periodicity). A copy-move pair says two areas match, not which one is the original or
that either was copied: repeated objects and textures (windows, tiles, crowds, text) and
symmetric scenes give pairs that are not edits, and areas without texture (sky, walls) are
copied without being seen. No region does not mean the picture is unedited.
Thresholds were measured on real photos (M4-06).

Example:
    uv run scripts/forensics.py --run irr-runs/20260101T000000Z-1a2b3c4d
"""

import argparse
import hashlib
import importlib.metadata
import multiprocessing
import os
import platform
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import irr_common
import numpy as np
from irr_common import envelope
from irr_common.cli import (
    BadInputError,
    ExitCode,
    IrrError,
    RefusedError,
    UnavailableError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope, InputRef, parse_any_envelope, read_envelope
from irr_common.forensics_model import (
    MAX_REGIONS,
    METHOD_ORDER,
    CopyMovePair,
    CopyMoveSummary,
    DctFrequency,
    Direction,
    ForensicPicture,
    ForensicsResult,
    JpegDqSummary,
    MethodName,
    MethodResult,
    PairBox,
    ParamValue,
    Region,
)
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.intake_model import IntakeFile, IntakeResult, KeyframesResult
from irr_common.jpegfp import ZIGZAG
from irr_common.jsonio import atomic_write_bytes
from irr_common.media import open_image_stored, open_jpeg_luma
from irr_common.outputs import (
    _read_envelope_bytes,
    latest_records,
    recorded_output,
    traces_to_subject,
)
from irr_common.rundir import RunDir
from PIL import features

SCHEMA = "irr.forensics/1"
TOOL = "forensics"
INTAKE_PATH = "intake/intake.json"
INTAKE_SCHEMA = "irr.intake/1"
KEYFRAMES_SCHEMA = "irr.keyframes/1"
DEFAULT_OUT = "forensics/forensics-{sha8}.json"
MAP_PATH = "forensics/maps/{sha8}/{picture}-{method}.png"
RESERVED_DIR = "forensics/maps/"  # maps only; --out may not point there
OPENCV_HINT = (
    "install the skill's dependencies (uv runs scripts with their header: "
    "opencv-python-headless==4.14.0.94)"
)
INTAKE_HINT = "run intake.py first: forensics.py reads its record of the subject"
REASON_MAX = 300
DEFAULT_JOBS_CAP = 4  # worker processes by default: the available CPUs, at most 4 (memory)
MAX_JOBS = 32
# The files whose code computes a result: their hash (`tools.forensics_code`) is part of what a
# result is reused under, so a changed method is measured again even at the same version.
# Left out on purpose: shared modules that only describe or route data (`intake_model`,
# `envelope`, `outputs`, `rundir`, `hashing`), whose changes cannot change a measurement.
CODE_FILES = ("forensics.py", "irr_common/forensics.py", "irr_common/forensics_model.py",
              "irr_common/media.py", "irr_common/jpegfp.py")  # fmt: skip
NOTE = "regions are places to look at, not evidence of manipulation on their own"
PAIR_NOTE = (
    "a copy_move pair says two areas match, not which is the original or that either was "
    "copied: repeated objects and textures (windows, tiles, crowds, text) match too"
)
PERIODIC_NOTE = (
    "jpeg_dq periodic means compressed at least twice, which nearly every shared photo is; "
    "not periodic does not mean saved once"
)


# --- Inputs ---------------------------------------------------------------------------------


def _load_forensics() -> Any:
    """`irr_common.forensics`, or UnavailableError (exit 3) when OpenCV is not installed."""
    try:
        import cv2  # noqa: F401
        from irr_common import forensics
    except ImportError as err:
        raise UnavailableError(f"OpenCV is not installed: {err}", hint=OPENCV_HINT) from err
    forensics.configure()
    return forensics


def choose_subject(run: RunDir, file: str | None) -> InputRef:
    """The subject file named by `--file`, or the board's only subject file (exit 2 if several)."""
    from irr_common.board_model import media_subject
    from irr_common.board_store import load_board, subject_file

    if file is not None:
        return subject_file(run, file)
    files = media_subject(load_board(run), "forensics.py").files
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


def intake_record(run: RunDir, ref: InputRef) -> tuple[IntakeFile, InputRef]:
    """Intake's record of the subject file `ref` and the intake envelope's reference.

    The envelope must be a recorded `irr.intake/1` output of this run that lists `ref` (path
    and sha256) among its files; exit 2 otherwise.
    """
    path, intake_ref = recorded(run, INTAKE_PATH, INTAKE_SCHEMA, INTAKE_HINT)
    doc = read_envelope(path, IntakeResult)
    if doc.run_id != run.run_id:
        raise BadInputError(f"{INTAKE_PATH} is the output of another run", hint=INTAKE_HINT)
    for record in doc.result.files:
        if record.path == ref.path and record.sha256 == ref.sha256:
            return record, intake_ref
    raise BadInputError(f"{INTAKE_PATH} does not list {ref.path} with its sha256", hint=INTAKE_HINT)


@dataclass(frozen=True)
class Source:
    """One picture to measure: the subject image or keyframe `keyframe` of a video."""

    ref: InputRef
    keyframe: int | None
    is_jpeg: bool
    luma_table: tuple[int, ...] | None = None  # intake's 8-bit table 0, natural order


def luminance_table(record: IntakeFile) -> tuple[int, ...] | None:
    """Intake's 8-bit quantisation table 0 (the luminance table) in natural order, or None.

    Intake stores the 64 entries in zigzag order as the DQT segment does (`QuantTable.values`);
    `ZIGZAG[k]` is the natural index of zigzag index k.
    """
    if record.jpeg is None or not record.jpeg.is_jpeg:
        return None
    table = next((t for t in record.jpeg.quant_tables if t.id == 0), None)
    if table is None or table.precision != 0:
        return None
    natural = [0] * 64
    for k, value in enumerate(table.values):
        natural[ZIGZAG[k]] = value
    return tuple(natural)


def picture_sources(
    run: RunDir, ref: InputRef, record: IntakeFile
) -> tuple[list[Source], list[InputRef]]:
    """The pictures of the subject and the inputs they add (a video's keyframes record).

    A video needs the keyframes intake recorded for it: a recorded `irr.keyframes/1` output that
    traces to the subject, whose frames are unchanged (exit 2 otherwise).
    """
    if not record.media_type.startswith("video/"):
        is_jpeg = record.jpeg is not None and record.jpeg.is_jpeg
        return [Source(ref, None, is_jpeg, luminance_table(record))], []
    hint = "run intake.py without --no-keyframes: it extracts the keyframes of a video subject"
    if record.keyframes is None:
        raise BadInputError(f"{INTAKE_PATH} lists no keyframes of {ref.path}", hint=hint)
    kf_path, kf_ref = recorded(run, record.keyframes, KEYFRAMES_SCHEMA, hint)
    if not traces_to_subject(run, kf_ref.path, kf_ref.sha256, [ref]):
        raise BadInputError(f"{kf_ref.path} does not trace to {ref.path}", hint=hint)
    doc = read_envelope(kf_path, KeyframesResult)
    if not doc.result.frames:
        raise BadInputError(f"{kf_ref.path} lists no keyframes of {ref.path}", hint=hint)
    sources: list[Source] = []
    for index, frame in enumerate(doc.result.frames):
        frame_path = run.resolve_inside(frame.path)
        if not frame_path.is_file() or sha256_file(frame_path) != frame.sha256:
            raise BadInputError(f"keyframe {frame.path} is missing or changed", hint=hint)
        sources.append(Source(InputRef(path=frame.path, sha256=frame.sha256), index, False))
    return sources, [kf_ref]


# --- Methods ---------------------------------------------------------------------------------


def sig4(value: float) -> float:
    """`value` rounded to 4 significant digits (never -0.0)."""
    return float(f"{value:.4g}") + 0.0


def params(fx: Any, method: MethodName) -> dict[str, ParamValue]:
    if method == "ela":
        return {
            "quality": fx.ELA_QUALITY,
            "subsampling": "4:2:0",
            "block": fx.ELA_BLOCK,
            "z_min": fx.ELA_Z_MIN,
            "min_blocks": fx.ELA_MIN_BLOCKS,
            "mad_floor": fx.ELA_MAD_FLOOR,
            "max_pixels": fx.MAX_PIXELS,
        }
    if method == "copy_move":
        return {
            "features": fx.CM_FEATURES,
            "neighbours": fx.CM_NEIGHBOURS,
            "ratio": fx.CM_RATIO,
            "min_distance": fx.CM_MIN_DISTANCE,
            "reprojection_px": fx.CM_REPROJ_PX,
            "iterations": fx.CM_ITERATIONS,
            "confidence": fx.CM_CONFIDENCE,
            "min_inliers": fx.CM_MIN_INLIERS,
            "scale_min": fx.CM_SCALE_MIN,
            "scale_max": fx.CM_SCALE_MAX,
            "min_translation": fx.CM_MIN_TRANSLATION,
            "max_transforms": fx.CM_MAX_TRANSFORMS,
            "correlation_min": fx.CM_CORRELATION_MIN,
            "max_side": fx.CM_MAX_SIDE,
            "rng_seed": fx.CM_RNG_SEED,
        }
    if method == "jpeg_dq":
        return {
            "positions": fx.DQ_POSITIONS,
            "max_value": fx.DQ_MAX_VALUE,
            "min_nonzero": fx.DQ_MIN_NONZERO,
            "periodic_min": fx.DQ_PERIODIC,
            "max_pixels": fx.MAX_PIXELS,
        }
    return {
        "block": fx.NOISE_BLOCK,
        "z_min": fx.NOISE_Z_MIN,
        "min_blocks": fx.NOISE_MIN_BLOCKS,
        "median_kernel": fx.NOISE_MEDIAN_KERNEL,
        "blur_sigma": fx.NOISE_BLUR_SIGMA,
        "min_pixels": fx.NOISE_MIN_PIXELS,
        "sigma_floor": fx.NOISE_SIGMA_FLOOR,
        "mad_floor": fx.NOISE_MAD_FLOOR,
        "clip_low": fx.NOISE_CLIP_LOW,
        "clip_high": fx.NOISE_CLIP_HIGH,
        "max_pixels": fx.MAX_PIXELS,
    }


def _not_measured(status: str, reason: str, used: dict[str, ParamValue]) -> MethodResult:
    return MethodResult.model_validate(
        {"status": status, "reason": " ".join(reason.split())[:REASON_MAX] or status,
         "params": used, "summary": None,
         "regions": [], "map": None}
    )  # fmt: skip


def measure(
    run: RunDir,
    fx: Any,
    method: MethodName,
    source: Source,
    rgb: Any,
    map_rel: str,
) -> MethodResult:
    """One method on one picture; writes its map PNG at `map_rel` when the status is ok."""
    used = params(fx, method)
    height, width = rgb.shape[:2]
    if method in ("ela", "jpeg_dq"):
        if not source.is_jpeg:
            return _not_measured("not_applicable", "not a JPEG", used)
        if method == "jpeg_dq" and source.luma_table is None:
            return _not_measured("not_applicable", "no luminance table", used)
        if height * width > fx.MAX_PIXELS:
            return _not_measured("not_applicable", "over 40 Mpx", used)
    try:
        if method == "copy_move":
            reading = fx.copy_move_pairs(fx.luminance(rgb))
            return MethodResult(
                status="ok", reason=None, params=used, summary=copy_move_summary(reading),
                regions=copy_move_regions(reading, width, height),
                map=write_map(run, map_rel, reading.mask_png),
            )  # fmt: skip
        if method == "ela":
            result = fx.ela(rgb, MAX_REGIONS)
        elif method == "noise":
            result = fx.noise(rgb, MAX_REGIONS, fx.MAX_PIXELS)
        else:
            try:
                plane = open_jpeg_luma(run.resolve_inside(source.ref.path))
            except BadInputError as err:  # the picture decoded; its luminance plane did not
                return _not_measured("failed", err.message, used)
            if plane is None or plane.table_id != 0:
                return _not_measured("not_applicable", "no luminance table", used)
            if plane.tables.get(0) != source.luma_table:
                return _not_measured(
                    "failed", "the file's luminance table differs from intake's record", used
                )
            luma = np.ascontiguousarray(np.asarray(plane.luma, dtype=np.uint8))
            reading = fx.jpeg_dq(luma, source.luma_table)
            return MethodResult(  # no regions, no map (ADR-0021 as amended)
                status="ok", reason=None, params=used, summary=jpeg_dq_summary(reading),
                regions=[], map=None,
            )  # fmt: skip
    except fx.TooSmallError:
        return _not_measured("not_applicable", "smaller than one block", used)
    except (MemoryError, fx.cv2.error) as err:
        return _not_measured("failed", f"{type(err).__name__}: {err}", used)
    map_ref = write_map(run, map_rel, result.map_png)
    regions = [
        Region(
            rank=n, x=r.x, y=r.y, width=r.width, height=r.height, score=sig4(r.score),
            area_fraction=sig4(fraction), direction=r.direction,
        )
        for n, (r, fraction) in enumerate(zip(result.regions, result.fractions, strict=True), 1)
    ]  # fmt: skip
    return MethodResult(
        status="ok",
        reason=None,
        params=used,
        summary={key: sig4(value) for key, value in sorted(result.summary.items())},
        regions=regions,
        map=map_ref,
    )


def write_map(run: RunDir, map_rel: str, png: bytes) -> InputRef:
    """Writes a method's map or mask PNG at run-relative `map_rel` (not a recorded output)."""
    path = run.output_path(map_rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, png)
    return InputRef(path=run.relative(path), sha256=sha256_bytes(png))


def _pair_box(box: Any) -> PairBox:
    return PairBox(x=box.x, y=box.y, width=box.width, height=box.height)


def copy_move_summary(reading: Any) -> CopyMoveSummary:
    """The rounded `CopyMoveSummary` of an `irr_common.forensics.CopyMoveReading`."""
    return CopyMoveSummary(
        pairs=[
            CopyMovePair(
                rank=n, source=_pair_box(p.source), target=_pair_box(p.target),
                inliers=p.inliers, scale=sig4(p.scale), rotation_deg=sig4(p.rotation_deg),
                translation=(sig4(p.translation[0]), sig4(p.translation[1])),
                correlation=sig4(p.correlation), verified=p.verified,
            )
            for n, p in enumerate(reading.pairs, 1)
        ],
        keypoints=reading.keypoints,
        matches=reading.matches,
        scale=sig4(reading.scale),
    )  # fmt: skip


def copy_move_regions(reading: Any, width: int, height: int) -> list[Region]:
    """Two region rows per pair (source, then target) with the pair's rank; score = inliers,
    area fraction = the box's share of the picture's pixels."""
    rows: list[Region] = []
    for n, pair in enumerate(reading.pairs, 1):
        ends: tuple[tuple[Direction, Any], ...] = (("source", pair.source), ("target", pair.target))
        for direction, box in ends:
            rows.append(
                Region(
                    rank=n, x=box.x, y=box.y, width=box.width, height=box.height,
                    score=float(pair.inliers),
                    area_fraction=sig4(box.width * box.height / (width * height)),
                    direction=direction,
                )
            )  # fmt: skip
    return rows


def jpeg_dq_summary(reading: Any) -> JpegDqSummary:
    """The rounded `JpegDqSummary` of an `irr_common.forensics.Periodicity`."""
    periodicity = reading.periodicity
    return JpegDqSummary(
        frequencies=[
            DctFrequency(
                zigzag=f.zigzag, step=f.step, period=f.period,
                score=None if f.score is None else sig4(f.score),
            )
            for f in reading.frequencies
        ],
        periodicity=None if periodicity is None else sig4(periodicity),
        periodic=reading.periodic,
        blocks=reading.blocks,
    )  # fmt: skip


def analyse(
    run: RunDir, fx: Any, subject: InputRef, source: Source, methods: Sequence[MethodName]
) -> ForensicPicture:
    """Every method in `methods` on one picture (decoded as stored, as RGB). Without memory for
    the RGB pixels every method is `failed`; the other pictures still run."""
    image = open_image_stored(run.resolve_inside(source.ref.path))
    results: dict[MethodName, MethodResult] = {}
    try:
        rgb = np.ascontiguousarray(np.asarray(image.convert("RGB"), dtype=np.uint8))
    except MemoryError as err:
        results = {
            m: _not_measured("failed", f"MemoryError: {err}", params(fx, m)) for m in methods
        }
    else:
        for method in methods:
            map_rel = MAP_PATH.format(
                sha8=subject.sha256[:8], picture=source.ref.sha256[:8], method=method
            )
            results[method] = measure(run, fx, method, source, rgb, map_rel)
    return ForensicPicture(
        path=source.ref.path,
        sha256=source.ref.sha256,
        keyframe=source.keyframe,
        width=image.width,
        height=image.height,
        coordinates="stored",
        methods=results,
    )


# --- Reuse and worker processes -------------------------------------------------------------

PictureKey = tuple[str, str]  # picture path, sha256


@dataclass(frozen=True)
class Prior:
    """What earlier records of this run measured on one picture: its stored size and the
    reusable method results."""

    width: int
    height: int
    methods: dict[MethodName, MethodResult]


def _map_unchanged(run: RunDir, ref: InputRef | None) -> bool:
    if ref is None:
        return True
    try:
        path = run.resolve_inside(ref.path)
    except IrrError:
        return False
    return path.is_file() and sha256_file(path) == ref.sha256


def reusable(
    run: RunDir, fx: Any, subject: InputRef, now: dict[str, str]
) -> dict[PictureKey, Prior]:
    """Method results of earlier `irr.forensics/1` records of this run that a new measurement
    would repeat exactly, by picture (path and sha256).

    A record counts only when it is the latest ledger record of its path and still has the
    recorded bytes, belongs to this run and subject, was written by the same skill version with
    the same `tools` (library builds and `forensics_code`, the hash of the code that computes a
    result), and validates. Of its results, those with status `ok` or `not_applicable` whose
    `params` equal the current ones are reused, an `ok` one only while its map is unchanged;
    `failed` results are always measured again. Records are read in path order and the first
    match wins (equal inputs give equal results, so the order only matters for which file is
    read). Records are read like a traced envelope (no link, one hard link, at most
    `MAX_TEXT_BYTES`). Reuse trusts the ledger exactly as far as the board does (ADR-0011): a
    forged ledger line with a record copying `tools` would lend its results to the new record,
    as it would lend them to the board directly. Reuse saves time; it never changes a result."""
    found: dict[PictureKey, Prior] = {}
    current = {m: params(fx, m) for m in METHOD_ORDER}
    for rel, record in sorted(latest_records(run).items()):
        if record.schema_ != SCHEMA:
            continue
        data = _read_envelope_bytes(run, rel)
        if data is None or sha256_bytes(data) != record.sha256:
            continue
        try:
            doc = Envelope[ForensicsResult].model_validate(parse_any_envelope(data, rel))
        except IrrError, ValueError:
            continue
        result = doc.result
        if (doc.run_id, doc.tool_version, result.subject, result.tools) != (
            run.run_id, irr_common.__version__, subject, now
        ):  # fmt: skip
            continue
        for picture in result.pictures:
            prior = found.setdefault(
                (picture.path, picture.sha256), Prior(picture.width, picture.height, {})
            )
            for name, method in picture.methods.items():
                if name in prior.methods or method.status == "failed":
                    continue
                if method.params == current[name] and _map_unchanged(run, method.map):
                    prior.methods[name] = method
    return found


def available_cpus() -> int:
    """CPUs this process may use (the affinity mask where the platform has one)."""
    counter = getattr(os, "process_cpu_count", None)  # Python 3.13+
    if counter is not None:
        return int(counter() or 1)
    affinity = getattr(os, "sched_getaffinity", None)  # not on Windows or macOS
    if affinity is not None:
        return len(affinity(0))
    return os.cpu_count() or 1


def default_jobs() -> int:
    return max(1, min(DEFAULT_JOBS_CAP, available_cpus()))


def _worker_init() -> None:
    _load_forensics()  # one OpenCV thread in every worker


def _analyse_job(
    run_path: str, subject: InputRef, source: Source, methods: tuple[MethodName, ...]
) -> ForensicPicture | tuple[int, str, str | None]:
    """`analyse` in a worker process; a script error comes back as (exit code, message, hint),
    which an exception raised in a worker does not keep (its class and `code` are lost)."""
    try:
        return analyse(RunDir.open(Path(run_path)), _load_forensics(), subject, source, methods)
    except IrrError as err:
        return (int(err.code), err.message, err.hint)


def _in_workers(
    run: RunDir, subject: InputRef, jobs: list[tuple[Source, tuple[MethodName, ...]]], workers: int
) -> list[ForensicPicture]:
    """The jobs in `workers` spawned processes (the same start method on every platform; each
    worker runs OpenCV on one thread), results in job order. A script error in a worker is
    raised with its exit code and hint once every job has run (so maps of later pictures may
    have been written, which the one-process path would not have reached; the record is the
    same: none)."""
    context = multiprocessing.get_context("spawn")
    try:
        with ProcessPoolExecutor(workers, mp_context=context, initializer=_worker_init) as pool:
            done = list(pool.map(_analyse_job, [str(run.path)] * len(jobs),
                                 [subject] * len(jobs), *zip(*jobs, strict=True)))  # fmt: skip
    except BrokenProcessPool as err:
        raise UnavailableError(
            f"a forensics worker process stopped: {err}",
            hint="a worker may have run out of memory; run again with --jobs 1",
        ) from err
    pictures: list[ForensicPicture] = []
    for item in done:
        if isinstance(item, tuple):
            code, message, hint = item
            raise IrrError(message, hint, code=ExitCode(code))
        pictures.append(item)
    return pictures


def _merged(
    methods: Sequence[MethodName], fresh: ForensicPicture | None, known: Prior | None
) -> tuple[tuple[int, int], dict[MethodName, MethodResult], int]:
    """One picture's size and results in `methods` order, measured ones first, and how many
    were reused."""
    sizes = [(p.width, p.height) for p in (fresh, known) if p is not None]
    results: dict[MethodName, MethodResult] = {}
    reused = 0
    for m in methods:
        if fresh is not None and m in fresh.methods:
            results[m] = fresh.methods[m]
        elif known is not None and m in known.methods:
            results[m] = known.methods[m]
            reused += 1
        else:  # a bug: analyse_all measures every method it does not know
            raise RuntimeError(f"no result for {m}")
    return sizes[0], results, reused


def analyse_all(
    run: RunDir,
    fx: Any,
    subject: InputRef,
    sources: list[Source],
    methods: Sequence[MethodName],
    prior: dict[PictureKey, Prior],
    workers: int,
) -> tuple[list[ForensicPicture], int]:
    """Every picture with every method in `methods`, in source order, and the number of method
    results reused from `prior`. Missing results are measured in this process, or in up to
    `workers` worker processes when at least two pictures need measuring; the result is the
    same either way."""
    jobs: list[tuple[Source, tuple[MethodName, ...]]] = []
    queued: set[PictureKey] = set()
    for source in sources:
        key = (source.ref.path, source.ref.sha256)
        known = prior.get(key)
        missing = tuple(m for m in methods if known is None or m not in known.methods)
        if missing and key not in queued:  # the same picture twice is measured once
            queued.add(key)
            jobs.append((source, missing))
    if workers > 1 and len(jobs) > 1:
        measured = _in_workers(run, subject, jobs, min(workers, len(jobs)))
    else:
        measured = [analyse(run, fx, subject, source, missing) for source, missing in jobs]
    by_key = {(p.path, p.sha256): p for p in measured}
    pictures: list[ForensicPicture] = []
    reused = 0
    for source in sources:
        key = (source.ref.path, source.ref.sha256)
        size, results, count = _merged(methods, by_key.get(key), prior.get(key))
        reused += count
        pictures.append(
            ForensicPicture(
                path=source.ref.path, sha256=source.ref.sha256, keyframe=source.keyframe,
                width=size[0], height=size[1], coordinates="stored", methods=results,
            )
        )  # fmt: skip
    return pictures, reused


def code_hash() -> str:
    """The first 16 hex digits of the sha256 over `CODE_FILES` (newlines normalised to LF, so
    a Windows checkout with CRLF gives the same hash). It names the code that computed a
    record; it says nothing about the record's content."""
    digest = hashlib.sha256()
    scripts = Path(__file__).resolve().parent
    for name in CODE_FILES:
        data = (scripts / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + data + b"\0")
    return digest.hexdigest()[:16]


def tools(fx: Any) -> dict[str, str]:
    turbo = features.version("libjpeg_turbo")
    libjpeg = f"libjpeg-turbo {turbo}" if turbo else f"libjpeg {features.version('jpg')}"
    return {
        "forensics_code": code_hash(),
        "platform": f"{sys.platform} {platform.machine()}",
        "python": platform.python_version(),
        "numpy": np.__version__,
        "opencv": str(fx.cv2.__version__),
        "pillow": importlib.metadata.version("pillow"),
        "libjpeg": libjpeg,
    }


def out_path(run: RunDir, out: str | None, ref: InputRef) -> Path:
    path = run.output_path(out or DEFAULT_OUT.format(sha8=ref.sha256[:8]))
    if run.relative(path).casefold().startswith(RESERVED_DIR):
        raise RefusedError(f"--out may not point into {RESERVED_DIR}: {out}")
    return path


def selected(methods: Sequence[str] | None) -> list[MethodName]:
    """The methods asked for in `METHOD_ORDER` (all when none is named); exit 2 for others."""
    if not methods:
        return list(METHOD_ORDER)
    unknown = sorted(set(methods) - set(METHOD_ORDER))
    if unknown:
        raise BadInputError(
            f"unknown method {', '.join(unknown)}", hint=f"methods: {', '.join(METHOD_ORDER)}"
        )
    return [m for m in METHOD_ORDER if m in methods]


def run_forensics(
    run: RunDir,
    *,
    file: str | None,
    methods: Sequence[str] | None,
    out: str | None,
    jobs: int | None = None,
    reuse: bool = True,
) -> tuple[Envelope[ForensicsResult], Path, int]:
    """Measures the subject and writes the record; also returns how many method results were
    reused from earlier records of the run (`reusable`). `jobs` (default `default_jobs()`) and
    `reuse` change the time taken, never the result."""
    chosen = selected(methods)
    workers = default_jobs() if jobs is None else jobs
    if not 1 <= workers <= MAX_JOBS:
        raise BadInputError(f"--jobs must be 1 to {MAX_JOBS}, got {workers}")
    fx = _load_forensics()
    ref = choose_subject(run, file)
    path = out_path(run, out, ref)
    record, intake_ref = intake_record(run, ref)
    sources, extra = picture_sources(run, ref, record)
    now = tools(fx)
    prior = reusable(run, fx, ref, now) if reuse else {}
    pictures, reused = analyse_all(run, fx, ref, sources, chosen, prior, workers)
    result = ForensicsResult(subject=ref, pictures=pictures, tools=now)
    doc = Envelope[ForensicsResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[ref, intake_ref, *extra],
        params={"file": ref.path, "methods": list(chosen)},
        result=result,
    )
    run.write_output(path, doc)
    return doc, path, reused


# --- CLI -------------------------------------------------------------------------------------

MAX_PICTURE_LINES = 10


def _method_text(name: str, result: MethodResult) -> str:
    if result.status != "ok":
        return f"{name} {result.status} ({result.reason})"
    if isinstance(result.summary, JpegDqSummary):
        reading = "compressed at least twice" if result.summary.periodic else "not periodic"
        return f"{name} ok, {reading}"
    if isinstance(result.summary, CopyMoveSummary):
        if not result.summary.pairs:
            return f"{name} ok, no pair"
        pair = result.summary.pairs[0]
        check = "verified" if pair.verified else "not verified"
        a, b = pair.source, pair.target
        return (
            f"{name} ok, {len(result.summary.pairs)} pair(s), top {check} {pair.inliers} "
            f"inliers {a.x},{a.y} {a.width}x{a.height} ~ {b.x},{b.y} {b.width}x{b.height}"
        )
    if not result.regions:
        return f"{name} ok, no region"
    top = result.regions[0]
    return (
        f"{name} ok, {len(result.regions)} region(s), top {top.direction} z {top.score} "
        f"at {top.x},{top.y} {top.width}x{top.height}"
    )


def summary_lines(doc: Envelope[ForensicsResult], reused: int = 0) -> list[str]:
    result = doc.result
    lines = [f"subject: {result.subject.path}, {len(result.pictures)} picture(s)"]
    if reused:
        total = sum(len(p.methods) for p in result.pictures)
        lines.append(
            f"reused {reused} of {total} method results from earlier records of this run "
            "(same code, libraries and parameters; --no-reuse measures again)"
        )
    for picture in result.pictures[:MAX_PICTURE_LINES]:
        label = "image" if picture.keyframe is None else f"keyframe {picture.keyframe}"
        parts = [_method_text(name, m) for name, m in picture.methods.items()]
        lines.append(f"{label}: " + "; ".join(parts))
    if len(result.pictures) > MAX_PICTURE_LINES:
        lines.append(
            f"... {len(result.pictures) - MAX_PICTURE_LINES} more pictures in the envelope"
        )
    if any(
        isinstance(m.summary, JpegDqSummary) for p in result.pictures for m in p.methods.values()
    ):
        lines.append(f"note: {PERIODIC_NOTE}")
    if any(
        isinstance(m.summary, CopyMoveSummary) and m.summary.pairs
        for p in result.pictures
        for m in p.methods.values()
    ):
        lines.append(f"note: {PAIR_NOTE}")
    lines.append(f"note: {NOTE}; coordinates are stored pixels (before EXIF orientation)")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="forensics.py",
        description=(
            "Measure the subject (an image, or each keyframe of a video) with fixed pixel "
            "forensic methods on its stored pixels (before EXIF orientation): ela (JPEG files "
            "only, at most 40 Mpx: difference to one re-save at quality 90 per 16 px block, "
            "robust z-score against the picture, regions of z >= 6) and noise (every picture, "
            "area-reduced above 40 Mpx: noise level of a median filter residual on low-gradient "
            "pixels per 32 px block, robust z-score of its logarithm, regions of |z| >= 6, high "
            "or low) and jpeg_dq (JPEG files with an 8-bit luminance table, at most 40 Mpx: "
            "periodicity of the luminance DCT coefficient histograms; no regions, because its "
            "local reading, JPEG ghosts, is switched off: on real photos it marked areas of "
            "most untouched pictures) and copy_move (every picture, area-reduced when the "
            "longer side exceeds 2048 px: SIFT keypoints matched within the picture, g2NN "
            "ratio 0.5, RANSAC similarity transforms with at least 8 inliers, at most 5, "
            "verified by correlation >= 0.8: pairs of areas that match each other, moved and "
            "possibly scaled or turned, each with a source and target box). Each method gives "
            "a status and whole-picture statistics; ela and noise also at most 10 ranked "
            "regions and a map PNG under forensics/maps/, copy_move two regions per pair and a "
            "mask PNG there. Writes "
            "forensics/forensics-<sha8>.json (irr.forensics/1): detector evidence of origin "
            "subject (families ela, noise, jpeg-dq, copy-move) that can only support "
            "H:manipulated; never a gate."
        ),
        epilog=(
            f"Meaning: {NOTE}. A region is a place where the picture differs from the rest of "
            "itself by that method's measure. ELA lights up edges, text and saturated areas, "
            "and is flat on pictures re-saved many times; noise levels change with exposure, "
            "focus and denoising. jpeg_dq periodic means compressed at least twice, which nearly "
            "every shared photo is, and points at no area; not periodic does not mean saved "
            "once (a second save at a lower quality, or a resize, often leaves little "
            "periodicity). A copy_move pair says two areas match, not which one is the original "
            "or that either was copied ('source' and 'target' only name the two ends of the "
            "transform): repeated objects and textures (windows, tiles, crowds, text) and "
            "symmetric scenes give pairs that are not edits, and areas without texture (sky, "
            "walls) are copied without being seen. "
            "A region does not say the area was edited, and no region does not say the "
            "picture is unedited. Thresholds were measured on real photos (M4-06). Exit "
            "codes: 2 a missing or unrecorded intake record, a subject it does not list, "
            "missing or changed keyframes, an unknown method, --jobs out of range; 3 OpenCV "
            "not installed, or a worker process stopped (out of memory: use --jobs 1); 4 an "
            "--out path outside the rules or under forensics/maps/. A video's keyframes are "
            "measured in parallel worker processes (--jobs), and results that earlier records "
            "of this run already hold for the same code, libraries and parameters are reused "
            "(--no-reuse measures again); neither changes the result."
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument("--file", metavar="input/NAME", help="subject file (default: the only one)")
    parser.add_argument(
        "--method",
        action="append",
        choices=METHOD_ORDER,
        help="a method to run (repeatable; default: every method)",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=None,
        metavar="N",
        help=(
            f"worker processes for a video's keyframes (1 to {MAX_JOBS}; default: the "
            f"available CPUs, at most {DEFAULT_JOBS_CAP}); the result does not depend on it"
        ),
    )
    parser.add_argument(
        "--no-reuse",
        action="store_true",
        help=(
            "measure every picture again instead of reusing results of earlier records of "
            "this run made with the same code, libraries and parameters"
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    doc, path, reused = run_forensics(
        run, file=args.file, methods=args.method, out=args.out, jobs=args.jobs,
        reuse=not args.no_reuse,
    )  # fmt: skip
    print_summary(summary_lines(doc, reused), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
