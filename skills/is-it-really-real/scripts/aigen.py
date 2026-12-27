# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "numpy>=2.3.2",
#     "opencv-python-headless==4.14.0.94",
#     "pillow>=12.0",
#     "pydantic>=2.12.2",
#     "tldextract==5.4.0",
# ]
# ///
"""Open generator watermarks in the subject's pixels (task M4-04; ADR-0021 sections 1, 2, 6).

Every picture of the subject (the image, or each keyframe of a video) is checked, on its
stored pixels, for the open `dwtDct` watermark that public generators' reference code embeds
with a fixed payload (`data/ai-watermarks.json`: Stable Diffusion v1, SDXL through Hugging Face
Diffusers, FLUX). The decoder is a port of `invisible-watermark` 0.2.0
(`irr_common/watermark.py`); each picture is read in the stored channel order and with red and
blue swapped (Diffusers 0.19-0.27 embedded SDXL's payload that way), and the order with fewer
bit errors is kept. Each check records the decoded bits, their Hamming distance to the payload
and whether that is within the rule's `max_bit_errors`; a picture with fewer than 8 blocks per
bit gives `not_applicable`. Writes `aigen/aigen-<sha8>.json` (`irr.aigen/1`).

A matched check, cited as a `computed` item of family `watermark` at
`/result/pictures/<i>/watermarks/<j>`, gives the gate tag `WATERMARK_AI`, which counts exactly
like `META_AI`: origin `subject`, so it decides `AI_GENERATED` only with an outside
corroboration, and it conflicts with a signed capture or a traced origin.

Meaning: a match says the picture carries a payload that a generator's reference code embeds;
anyone can embed the same payload in any picture with the open encoder. No watermark found says
nothing about whether the picture is real: recompression, resizing and most generators leave
none. Limits were measured on real files and, for SDXL and FLUX, on generator outputs (M4-06).

Detector plugins (task M4-05; ADR-0021 section 7), off by default: each `--detector MANIFEST`
names a detector the person installed (`references/detector-plugins.md`; nothing is bundled or
downloaded, and a manifest with `network: true` is refused). Every manifest is checked and every
program found before anything runs; each plugin then runs once per picture on a metadata-free
PNG copy under `aigen/plugin-input/`, and its score is written to
`aigen/detectors-<sha8>.json` (`irr.detectors/1`, whatever `--out` says). A plugin that fails
(exit code, timeout, output of another shape) gets `status: "failed"`; the script still exits
0. A score is capped `detector` evidence (family `ai-detector:<name>`, cap 3, aggregate ln 5)
for `H:ai_generated` only, never a gate; a low score says nothing about whether the picture is
real.

Example:
    uv run scripts/aigen.py --run irr-runs/20260101T000000Z-1a2b3c4d
    uv run scripts/aigen.py --run irr-runs/20260101T000000Z-1a2b3c4d \
        --detector ~/detectors/example-detector.json
"""

import argparse
import importlib.metadata
from pathlib import Path
from typing import Any, Literal

import irr_common
import numpy as np
from irr_common import envelope
from irr_common.aigen_model import (
    DETECTOR_NOTE,
    DETECTORS_SCHEMA,
    NOTE,
    SCHEMA,
    AigenPicture,
    AigenResult,
    AigenTools,
    DetectorsResult,
    WatermarkCheck,
    WatermarkRule,
    load_rules,
    rules_sha256,
)
from irr_common.cli import (
    ExitCode,
    RefusedError,
    UnavailableError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.detectors import load_plugins, run_detectors, write_manifest_copies
from irr_common.envelope import Envelope, InputRef
from irr_common.media import open_image_stored
from irr_common.pictures import Picture, choose_subject, intake_record, subject_pictures
from irr_common.rundir import RunDir

TOOL = "aigen"
DEFAULT_OUT = "aigen/aigen-{sha8}.json"
DETECTORS_OUT = "aigen/detectors-{sha8}.json"  # always here; --out may not name it
RESERVED_DIR = "aigen/plugin-input/"  # copies for detector plugins (M4-05); --out may not go there
OPENCV_HINT = (
    "install OpenCV: `uv run` installs it from the script header; otherwise "
    "`pip install opencv-python-headless==4.14.0.94`"
)
INTAKE_HINT = "run intake.py first: aigen.py reads its record of the subject"
Order = Literal["bgr", "rgb"]
ORDERS: tuple[Order, ...] = ("bgr", "rgb")


def _load_watermark() -> Any:
    """`irr_common.watermark`, or UnavailableError (exit 3) when OpenCV is not installed."""
    try:
        import cv2  # noqa: F401
        from irr_common import watermark
    except ImportError as err:
        raise UnavailableError(f"OpenCV is not installed: {err}", hint=OPENCV_HINT) from err
    return watermark


def check(wm: Any, rule: WatermarkRule, by_order: dict[Order, Any]) -> WatermarkCheck:
    """One rule on one picture's votes in both channel orders: the order with fewer bit errors
    (`bgr` on a tie)."""
    length = len(rule.payload)
    common: dict[str, Any] = {
        "rule": rule.id,
        "generator": rule.generator,
        "bits": length,
        "max_bit_errors": rule.max_bit_errors,
    }
    decoded: dict[Order, list[int]] = {}
    for order in ORDERS:
        bits = by_order[order].bits(length)
        if bits is None:
            return WatermarkCheck(
                **common, status="not_applicable", reason="too small", decoded=None,
                bit_errors=None, order=None, matched=False,
            )  # fmt: skip
        decoded[order] = bits
    errors = {order: wm.bit_errors(bits, rule.payload) for order, bits in decoded.items()}
    best: Order = min(ORDERS, key=lambda o: (errors[o], ORDERS.index(o)))
    return WatermarkCheck(
        **common, status="ok", reason=None, decoded=wm.bits_hex(decoded[best]),
        bit_errors=errors[best], order=best, matched=errors[best] <= rule.max_bit_errors,
    )  # fmt: skip


def check_picture(
    run: RunDir, wm: Any, picture: Picture, rules: list[WatermarkRule]
) -> AigenPicture:
    image = open_image_stored(run.resolve_inside(picture.ref.path)).convert("RGB")
    rgb = np.asarray(image, dtype=np.uint8)
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    by_order: dict[Order, Any] = {"bgr": wm.votes(bgr), "rgb": wm.votes(np.ascontiguousarray(rgb))}
    return AigenPicture(
        path=picture.ref.path,
        sha256=picture.ref.sha256,
        keyframe=picture.keyframe,
        width=image.width,
        height=image.height,
        watermarks=[check(wm, rule, by_order) for rule in rules],
    )


def tools() -> AigenTools:
    import cv2

    return AigenTools(
        numpy=np.__version__,
        opencv=str(cv2.__version__),
        pillow=importlib.metadata.version("pillow"),
        watermark_rules_sha256=rules_sha256(),
    )


def out_path(run: RunDir, out: str | None, ref: InputRef) -> Path:
    path = run.output_path(out or DEFAULT_OUT.format(sha8=ref.sha256[:8]))
    rel = run.relative(path).casefold()
    if rel.startswith(RESERVED_DIR):
        raise RefusedError(f"--out may not point into {RESERVED_DIR}: {out}")
    if rel == DETECTORS_OUT.format(sha8=ref.sha256[:8]):
        raise RefusedError(f"--out may not name the detectors record: {out}")
    return path


class Written:
    """What one `aigen.py` call wrote: the `irr.aigen/1` record and, with detector plugins, the
    `irr.detectors/1` record."""

    def __init__(
        self,
        doc: Envelope[AigenResult],
        path: Path,
        detectors: tuple[Envelope[DetectorsResult], Path] | None,
    ) -> None:
        self.doc, self.path, self.detectors = doc, path, detectors


def run_aigen(
    run: RunDir, *, file: str | None, out: str | None, detectors: list[Path] | None = None
) -> Written:
    plugins = load_plugins(detectors or [])  # exit 2 or 3 before anything runs or is written
    wm = _load_watermark()
    ref = choose_subject(run, file)
    path = out_path(run, out, ref)
    record, intake_ref = intake_record(run, ref, INTAKE_HINT)
    pictures, extra = subject_pictures(run, ref, record)
    rules = load_rules().rules
    checked = [check_picture(run, wm, picture, rules) for picture in pictures]
    result = AigenResult(subject=ref, pictures=checked, tools=tools())
    doc = Envelope[AigenResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[ref, intake_ref, *extra],
        params={"file": ref.path},
        result=result,
    )
    run.write_output(path, doc)
    if not plugins:
        return Written(doc, path, None)
    manifests = write_manifest_copies(run, plugins)
    found = run_detectors(run, ref, pictures, plugins)
    detectors_doc = Envelope[DetectorsResult](
        schema_=DETECTORS_SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[ref, intake_ref, *extra, *manifests],
        params={"file": ref.path, "detectors": [m.path for m in manifests]},
        result=found,
    )
    detectors_path = run.output_path(DETECTORS_OUT.format(sha8=ref.sha256[:8]))
    run.write_output(detectors_path, detectors_doc)
    return Written(doc, path, (detectors_doc, detectors_path))


# --- CLI -------------------------------------------------------------------------------------

MAX_PICTURE_LINES = 10


def summary_lines(doc: Envelope[AigenResult]) -> list[str]:
    result = doc.result
    lines = [f"subject: {result.subject.path}"]
    matches = 0
    for picture in result.pictures[:MAX_PICTURE_LINES]:
        name = picture.path if picture.keyframe is None else f"keyframe {picture.keyframe}"
        parts = []
        for c in picture.watermarks:
            if c.status == "not_applicable":
                parts.append(f"{c.rule} not applicable (too small)")
            else:
                verdict = "MATCH" if c.matched else "no match"
                parts.append(f"{c.rule} {verdict} ({c.bit_errors}/{c.bits} bit errors)")
            matches += int(c.matched)
        lines.append(f"{name}: " + "; ".join(parts))
    if len(result.pictures) > MAX_PICTURE_LINES:
        lines.append(
            f"... {len(result.pictures) - MAX_PICTURE_LINES} more pictures in the envelope"
        )
    if matches:
        lines.append("a match: cite it as computed, family watermark, for H:ai_generated "
                     "(WATERMARK_AI needs an outside corroboration)")  # fmt: skip
    lines.append(f"note: {NOTE}")
    return lines


def _score(value: float) -> str:
    return f"{value:.3g}"


def detector_lines(doc: Envelope[DetectorsResult], path: Path) -> list[str]:
    """One line per plugin (its scores, or its first failure's reason, over all pictures), the
    note on what a score means, and the line naming the detectors record."""
    pictures = doc.result.pictures
    lines = []
    for j, first in enumerate(pictures[0].detectors):
        runs = [picture.detectors[j] for picture in pictures]
        scores = [r.score for r in runs if r.score is not None]
        failed = [r for r in runs if r.status == "failed"]
        over = f" on {{}}/{len(runs)} pictures" if len(runs) > 1 else ""
        parts = []
        if scores:
            low, high = min(scores), max(scores)
            span = _score(low) if low == high else f"{_score(low)}-{_score(high)}"
            parts.append(f"ok {span}" + over.format(len(scores)))
        if failed:
            parts.append(f"failed ({failed[0].reason})" + over.format(len(failed)))
        lines.append(f"detector {first.name} " + "; ".join(parts))
    lines.append(f"note: {DETECTOR_NOTE}")
    lines.append(f"detectors record: {path.as_posix()}")
    return lines


SUMMARY_BUDGET = 24  # lines before `-> <aigen record>` (SCRIPT-CONTRACT section 5)


def fit_summary(watermark: list[str], detectors: list[str]) -> list[str]:
    """The watermark lines and then the detector lines in `SUMMARY_BUDGET` lines: when they do
    not fit, the first watermark lines are kept with a `...` line, and every detector line
    (ending with the one naming the detectors record) is kept."""
    if len(watermark) + len(detectors) <= SUMMARY_BUDGET:
        return [*watermark, *detectors]
    keep = max(SUMMARY_BUDGET - len(detectors) - 1, 0)
    hidden = len(watermark) - keep
    return [*watermark[:keep], f"... ({hidden} more watermark lines)", *detectors]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aigen.py",
        description=(
            "Check the subject (an image, or each keyframe of a video) for the open dwtDct "
            "watermark that public generators' reference code embeds with a fixed payload "
            "(data/ai-watermarks.json: Stable Diffusion v1, SDXL through Diffusers, FLUX), on "
            "its stored pixels, in both channel orders. Each check records the decoded bits, "
            "their bit errors against the payload and whether they are within the rule's limit; "
            "a picture with fewer than 8 blocks per bit is not_applicable. Writes "
            "aigen/aigen-<sha8>.json (irr.aigen/1): a matched check, cited as computed evidence "
            "of family watermark, gives the gate tag WATERMARK_AI, which counts like META_AI."
        ),
        epilog=(
            "Meaning: a match says the picture carries a payload a generator's reference code "
            "embeds; anyone can embed the same payload in any picture with the open encoder, so "
            "it decides AI_GENERATED only with an outside corroboration. "
            f"{NOTE[0].upper()}{NOTE[1:]}. Limits were measured on real files and, for SDXL "
            "and FLUX, on generator outputs (M4-06). Exit codes: 2 a missing or "
            "unrecorded intake record, a subject it does not list, missing or changed "
            "keyframes, an invalid or unreadable --detector manifest (also network: true, "
            "two with one name, more than 8); 3 OpenCV not installed, a detector's command not "
            "found; 4 an --out path outside the rules, under aigen/plugin-input/ or naming "
            "the detectors record. "
            "Detector plugins are off by default: --detector MANIFEST runs a detector the "
            "person installed (references/detector-plugins.md) on a metadata-free PNG copy of "
            "each picture and writes its score to aigen/detectors-<sha8>.json "
            f"(irr.detectors/1). {DETECTOR_NOTE[0].upper()}{DETECTOR_NOTE[1:]}. A plugin that "
            "fails is recorded as failed; the script still exits 0."
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument("--file", metavar="input/NAME", help="subject file (default: the only one)")
    parser.add_argument(
        "--detector",
        metavar="MANIFEST",
        action="append",
        type=Path,
        default=[],
        help="an irr.detector-plugin/1 manifest of a local detector the person installed "
        "(repeatable, at most 8; never write one for the person)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    written = run_aigen(run, file=args.file, out=args.out, detectors=args.detector)
    lines = summary_lines(written.doc)
    if written.detectors is not None:
        lines = fit_summary(lines, detector_lines(*written.detectors))
    print_summary(lines, written.path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
