"""Detector plugins for `aigen.py` (task M4-05; ADR-0021 section 7): manifest loading, the copy
for the plugin, the bounded run and output parsing.

A plugin is a program the person installed and described in a manifest (`irr.detector-plugin/1`,
`references/detector-plugins.md`); nothing is bundled or downloaded. Every manifest is read and
checked, and every program found, before any plugin runs (exit 2 for a manifest, 3 for a
program). Each plugin then runs once per picture through `irr_common.tools.run_tool` (argument
list, no shell, the manifest's timeout, 64 KiB of stdout) on a metadata-free PNG copy under
`aigen/plugin-input/`, and must print one JSON object with a `score` in [0, 1]. Anything else
(an exit code, a timeout, output of another shape) is that plugin's `failed` result, never an
exit code of the script. On a timeout the process group is killed on POSIX; on Windows only the
direct child is (B-072).

A plugin's score is its own reading, uncalibrated by the skill. The manifest's `network: false`
is the person's declaration: the skill cannot see what a command does.
"""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from irr_common.aigen_model import (
    IMAGE_PLACEHOLDER,
    LABEL_MAX,
    MAX_DETECTORS,
    DetectorPlugin,
    DetectorResult,
    DetectorsPicture,
    DetectorsResult,
)
from irr_common.cli import BadInputError, UnavailableError
from irr_common.envelope import InputRef, UntrustedText, parse_json_bytes
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import atomic_write_bytes
from irr_common.media import open_image, png_without_metadata
from irr_common.pictures import Picture
from irr_common.rundir import RunDir
from irr_common.tools import IncompleteOutputError, OutputLimitError, run_tool
from irr_common.untrusted import strip_invisible

MANIFEST_MAX_BYTES = 64 * 1024
STDOUT_MAX_BYTES = 64 * 1024
COPY_DIR = "aigen/plugin-input/"
COPY_PATH = COPY_DIR + "{sha8}.png"
MANIFEST_COPY_PATH = COPY_DIR + "manifest-{sha8}.json"
OUTPUT_FIELDS = frozenset({"score", "label", "version"})
MANIFEST_HINT = "see references/detector-plugins.md for the manifest format"
NOT_ONE_OBJECT = "output is not one JSON object"


@dataclass(frozen=True)
class LoadedPlugin:
    """A checked manifest, its bytes and sha256, and its program as found on this machine."""

    plugin: DetectorPlugin
    data: bytes
    sha256: str
    program: str


@dataclass(frozen=True)
class Parsed:
    """What one plugin run gave: `ok` with a score (and the plugin's label and version), or
    `failed` with a reason."""

    status: str
    reason: str | None = None
    score: float | None = None
    label: UntrustedText | None = None
    version: UntrustedText | None = None


def _failed(reason: str) -> Parsed:
    return Parsed(status="failed", reason=reason)


def _validation_message(err: ValidationError) -> str:
    first = err.errors()[0]
    where = ".".join(str(part) for part in first["loc"]) or "manifest"
    return f"{where}: {first['msg']}"


def load_manifest(path: Path) -> tuple[DetectorPlugin, bytes]:
    """The manifest at `path` and its bytes; BadInputError (exit 2) when it is missing,
    unreadable, over 64 KiB, not strict JSON, declares `network: true` or is not a valid
    `irr.detector-plugin/1` manifest. A valid manifest is not a checked plugin: whether its
    command exists is `resolve_program`'s question, and what it does nobody here can check."""
    try:
        with path.open("rb") as handle:
            data = handle.read(MANIFEST_MAX_BYTES + 1)
    except OSError as err:
        raise BadInputError(
            f"cannot read detector manifest {path}: {err.strerror or err}", hint=MANIFEST_HINT
        ) from err
    if len(data) > MANIFEST_MAX_BYTES:
        raise BadInputError(f"detector manifest {path} is over 64 KiB", hint=MANIFEST_HINT)
    value = parse_json_bytes(data, f"detector manifest {path}")
    if isinstance(value, dict) and value.get("network") is True:
        raise BadInputError(
            f"detector manifest {path}: network: true is refused (local plugins only)",
            hint="online detection services are not supported; a plugin must run locally "
            "without the network",
        )
    try:
        plugin = DetectorPlugin.model_validate(value)
    except ValidationError as err:
        raise BadInputError(
            f"invalid detector manifest {path}: {_validation_message(err)}", hint=MANIFEST_HINT
        ) from err
    return plugin, data


def resolve_program(plugin: DetectorPlugin) -> str:
    """The plugin's program: `argv[0]` itself when it is an absolute path to a file, else what
    `shutil.which` finds. UnavailableError (exit 3) when there is none."""
    program = plugin.argv[0]
    found = program if Path(program).is_absolute() and Path(program).is_file() else None
    if not Path(program).is_absolute():
        found = shutil.which(program)
    if found is None:
        raise UnavailableError(
            f"detector {plugin.name}: command not found: {program}",
            hint="install the detector, or correct argv[0] in its manifest",
        )
    return found


def load_plugins(paths: list[Path]) -> list[LoadedPlugin]:
    """Every manifest checked (exit 2: more than `MAX_DETECTORS`, an invalid manifest, two with
    one name), then every program found (exit 3), in the order given; nothing runs."""
    if len(paths) > MAX_DETECTORS:
        raise BadInputError(f"at most {MAX_DETECTORS} --detector manifests, got {len(paths)}")
    manifests = [load_manifest(path) for path in paths]
    names = [plugin.name for plugin, _ in manifests]
    for name in sorted({n for n in names if names.count(n) > 1}):
        raise BadInputError(f"two detector manifests are named {name}", hint=MANIFEST_HINT)
    return [
        LoadedPlugin(plugin, data, sha256_bytes(data), resolve_program(plugin))
        for plugin, data in manifests
    ]


def _plugin_text(fields: dict[str, object], key: str) -> tuple[UntrustedText | None, str | None]:
    """An optional plugin string: (text, None), or (None, a failure reason)."""
    if key not in fields:
        return None, None
    value = fields[key]
    if not isinstance(value, str) or len(value) > LABEL_MAX:
        return None, f"{key} must be a string of at most {LABEL_MAX} characters"
    clean = strip_invisible(value)
    return (UntrustedText(text=clean) if clean else None), None


def parse_output(stdout: bytes) -> Parsed:
    """A plugin's stdout as one JSON object: `score` a finite number in [0, 1] (required),
    `label` and `version` strings of at most 40 characters (optional, kept as untrusted text
    without hidden characters), nothing else; whitespace around it is ignored. Any other output
    gives `failed` with a reason that quotes nothing the plugin printed."""
    try:
        value = parse_json_bytes(stdout.strip(), "plugin output")
    except BadInputError:
        return _failed(NOT_ONE_OBJECT)
    if not isinstance(value, dict):
        return _failed(NOT_ONE_OBJECT)
    if set(value) - OUTPUT_FIELDS:
        return _failed("output has an unknown field (only score, label and version)")
    score = value.get("score")
    if isinstance(score, bool) or not isinstance(score, int | float) or not 0 <= score <= 1:
        return _failed("score must be a finite number in [0, 1]")
    label, reason = _plugin_text(value, "label")
    if reason is not None:
        return _failed(reason)
    version, reason = _plugin_text(value, "version")
    if reason is not None:
        return _failed(reason)
    return Parsed(status="ok", score=float(score), label=label, version=version)


def run_plugin(loaded: LoadedPlugin, image: Path) -> Parsed:
    """Run one plugin on the PNG copy at `image` (bounded, no shell) and parse what it printed.
    Never raises for the plugin's behaviour: a timeout, too much output, a program that cannot
    start or a non-zero exit is a `failed` result."""
    plugin = loaded.plugin
    args = [loaded.program] + [
        str(image) if arg == IMAGE_PLACEHOLDER else arg for arg in plugin.argv[1:]
    ]
    try:
        done = run_tool(args, timeout_s=plugin.timeout_s, max_output_bytes=STDOUT_MAX_BYTES)
    except subprocess.TimeoutExpired:
        return _failed(f"timed out after {plugin.timeout_s} s")
    except OutputLimitError:
        return _failed(f"wrote more than {STDOUT_MAX_BYTES} bytes to stdout")
    except IncompleteOutputError:
        return _failed("exited but left its output pipes open")
    except OSError as err:
        return _failed(f"could not start: {err.strerror or type(err).__name__}")
    if done.returncode != 0:
        return _failed(f"exit code {done.returncode}")
    return parse_output(done.stdout)


def write_manifest_copies(run: RunDir, plugins: list[LoadedPlugin]) -> list[InputRef]:
    """Each manifest's bytes copied into the run (`aigen/plugin-input/manifest-<sha8>.json`), so
    the record's inputs name them by run-relative path and sha256 (a manifest usually lives
    outside the run, and its path is not recorded)."""
    refs = []
    for loaded in plugins:
        path = run.output_path(MANIFEST_COPY_PATH.format(sha8=loaded.sha256[:8]))
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path, loaded.data)
        refs.append(InputRef(path=run.relative(path), sha256=loaded.sha256))
    return refs


def write_picture_copy(run: RunDir, picture: Picture) -> tuple[Path, InputRef]:
    """The picture's metadata-free PNG copy (`aigen/plugin-input/<picture sha8>.png`, oriented
    as displayed, full size), written atomically; its path and reference."""
    data = png_without_metadata(open_image(run.resolve_inside(picture.ref.path)))
    path = run.output_path(COPY_PATH.format(sha8=picture.ref.sha256[:8]))
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, data)
    return path, InputRef(path=run.relative(path), sha256=sha256_bytes(data))


def _result(loaded: LoadedPlugin, parsed: Parsed, copy: InputRef) -> DetectorResult:
    plugin = loaded.plugin
    return DetectorResult(
        name=plugin.name,
        family=plugin.family,
        manifest_sha256=loaded.sha256,
        plugin_version=plugin.version,
        reported_version=parsed.version,
        model_sha256=plugin.model_sha256,
        network=False,
        status="ok" if parsed.status == "ok" else "failed",
        reason=parsed.reason,
        score=parsed.score,
        label=parsed.label,
        input=copy,
    )


def run_detectors(
    run: RunDir, subject: InputRef, pictures: list[Picture], plugins: list[LoadedPlugin]
) -> DetectorsResult:
    """Every plugin on every picture of the subject, in the order given."""
    measured = []
    for picture in pictures:
        path, copy = write_picture_copy(run, picture)
        results = [_result(loaded, run_plugin(loaded, path), copy) for loaded in plugins]
        measured.append(
            DetectorsPicture(
                path=picture.ref.path,
                sha256=picture.ref.sha256,
                keyframe=picture.keyframe,
                detectors=results,
            )
        )
    return DetectorsResult(subject=subject, pictures=measured)
