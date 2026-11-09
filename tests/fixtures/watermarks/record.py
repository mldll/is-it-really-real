"""Record the watermark reference fixtures (task M4-04): run once, in a separate environment.

Embeds each payload of `data/ai-watermarks.json` into a seeded picture with the reference
encoder of `invisible-watermark` 0.2.0, writes the PNG and a JPEG quality-90 copy, and records
what the reference decoder reads from them, and from the same pictures encoded by this
project's port (`tests/watermark_encoder.py`), in `manifest.json`. The package's `__init__.py`
imports `rivaGan.py`, which imports `torch`, so `imwatermark/maxDct.py` is loaded by file path.

    uv venv refenv
    uv pip install --python refenv/bin/python PyWavelets==1.8.0 \\
        opencv-python-headless==4.14.0.94 numpy==2.5.4 pillow==13.0.0
    pip download invisible-watermark==0.2.0 --no-deps -d dl   # then unzip the wheel
    refenv/bin/python tests/fixtures/watermarks/record.py --maxdct <unzipped>/imwatermark/maxDct.py
"""

import argparse
import importlib.util
import io
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import PIL
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from tests.watermark_encoder import PAYLOADS, encode, seeded_picture  # noqa: E402

# (rule, seed, width, height): the smallest sizes (256-384 px, at least 8 blocks per bit) whose
# port-encoded PNG decodes with 0 bit errors; seeds 1-6 lose a few SD v1 bits at 384 px.
# The port decodes each with 0 bit errors (tests/test_irr_common_watermark.py, PORT_PICTURES).
PICTURES = (("sd-v1", 7, 384, 384), ("sdxl-diffusers", 1, 256, 256), ("flux", 1, 256, 256))


def load_maxdct(path: Path) -> Any:
    """`EmbedMaxDct` of the reference package, loaded by file path (no `torch` import)."""
    spec = importlib.util.spec_from_file_location("maxDct", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.EmbedMaxDct


def reference_bits(embed_cls: Any, bgr: np.ndarray, length: int) -> str:
    bits = embed_cls(watermarks=[], wmLen=length).decode(bgr)
    return "".join("1" if b else "0" for b in bits)


def png_bytes(rgb: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def stored_bgr(path: Path) -> np.ndarray:
    return cv2.cvtColor(np.asarray(Image.open(path).convert("RGB")), cv2.COLOR_RGB2BGR)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--maxdct", type=Path, required=True)
    args = parser.parse_args()
    embed_cls = load_maxdct(args.maxdct)
    entries: list[dict[str, Any]] = []
    for rule, seed, width, height in PICTURES:
        bits = PAYLOADS[rule]
        rgb = seeded_picture(seed, width, height)
        bgr = np.asarray(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), dtype=np.uint8)
        reference = embed_cls(watermarks=bits, wmLen=len(bits)).encode(bgr.copy())
        ported = encode(bgr.copy(), bits)
        png = HERE / f"{rule}.png"
        png.write_bytes(png_bytes(np.ascontiguousarray(reference[:, :, ::-1])))
        entries.append(
            {
                "file": png.name,
                "rule": rule,
                "order": "bgr",
                "reference_bits": reference_bits(embed_cls, stored_bgr(png), len(bits)),
            }
        )
        if rule == "sdxl-diffusers":
            # Diffusers 0.19.0-0.27.x passed RGB arrays to the encoder without the flip.
            rgb_order = embed_cls(watermarks=bits, wmLen=len(bits)).encode(rgb.copy())
            swapped = HERE / f"{rule}-rgb.png"
            swapped.write_bytes(png_bytes(np.ascontiguousarray(rgb_order)))
            entries.append(
                {
                    "file": swapped.name,
                    "rule": rule,
                    "order": "rgb",
                    "reference_bits": reference_bits(
                        embed_cls, cv2.cvtColor(stored_bgr(swapped), cv2.COLOR_BGR2RGB), len(bits)
                    ),
                }
            )
        jpeg = HERE / f"{rule}-q90.jpg"
        Image.fromarray(np.ascontiguousarray(reference[:, :, ::-1]), "RGB").save(
            jpeg, "JPEG", quality=90
        )
        entries.append(
            {
                "file": jpeg.name,
                "rule": rule,
                "order": "bgr",
                "reference_bits": reference_bits(embed_cls, stored_bgr(jpeg), len(bits)),
            }
        )
        if rule in ("sdxl-diffusers", "flux"):
            # Diffusers and the FLUX reference code pass float32 arrays (0-255) to the encoder:
            # OpenCV then converts with a U offset of 0.5, not 128, and nothing is truncated.
            floated = embed_cls(watermarks=bits, wmLen=len(bits)).encode(bgr.astype(np.float32))
            as_saved = np.clip(np.rint(floated), 0, 255).astype(np.uint8)
            entries.append({
                "file": None, "rule": rule, "input": "float32", "seed": seed,
                "size": [width, height], "order": "bgr",
                "reference_bits": reference_bits(embed_cls, as_saved, len(bits)),
            })  # fmt: skip
        entries.append({
            "file": None, "rule": rule, "seed": seed, "size": [width, height], "order": "bgr",
            "port_equals_reference": bool(np.array_equal(ported, reference)),
            "reference_bits_of_port": reference_bits(embed_cls, ported, len(bits)),
        })  # fmt: skip
    versions = {
        "invisible-watermark": "0.2.0",
        "PyWavelets": __import__("pywt").__version__,
        "opencv": cv2.__version__,
        "numpy": np.__version__,
        "pillow": PIL.__version__,
    }
    manifest = {"versions": versions, "pictures": entries}
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
