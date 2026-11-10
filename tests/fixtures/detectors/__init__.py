"""Detector plugin fixtures (task M4-05): two tiny plugins and the manifests that run them.

The manifests name `sys.executable` as the program, so the plugins run on Linux, macOS and
Windows alike without relying on a shebang (M4-05 acceptance criterion 8). `manifest` writes one
into a test's directory, since the interpreter's path differs on every machine.
"""

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FIXED_SCORE = HERE / "fixed_score.py"
BAD_OUTPUT = HERE / "bad_output.py"


def manifest_data(name: str, args: list[str], **fields: Any) -> dict[str, Any]:
    """A valid `irr.detector-plugin/1` manifest running `sys.executable` with `args`, then any
    `fields` replaced (a value of None removes the field)."""
    data: dict[str, Any] = {
        "schema": "irr.detector-plugin/1",
        "name": name,
        "version": "1.0.0",
        "argv": [sys.executable, *args],
        "timeout_s": 30,
        "network": False,
    }
    data.update(fields)
    return {key: value for key, value in data.items() if value is not None}


def manifest(directory: Path, name: str, args: list[str], **fields: Any) -> Path:
    """Write `manifest_data(name, args, **fields)` to `<directory>/<name>.json`."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    path.write_text(json.dumps(manifest_data(name, args, **fields), indent=2), encoding="utf-8")
    return path


def fixed_score(directory: Path, name: str = "example-detector", *extra: str) -> Path:
    """A manifest running `fixed_score.py [extra] {image}`."""
    return manifest(directory, name, [str(FIXED_SCORE), *extra, "{image}"])


def bad_output(directory: Path, mode: str, name: str = "bad", **fields: Any) -> Path:
    """A manifest running `bad_output.py MODE {image}`."""
    return manifest(directory, name, [str(BAD_OUTPUT), mode, "{image}"], **fields)
