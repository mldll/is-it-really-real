# Detector plugins

For a person who has installed an AI-image detector on their own machine and wants `aigen.py` to
record its score. This guide describes the manifest and the plugin protocol. **It is not for the
agent:** an agent never writes, edits or downloads a manifest or a detector. It runs
`aigen.py --detector` only with a manifest the person named.

The skill bundles no detector and downloads none (ADR-0021 section 7). Plugins are off by
default: without `--detector`, no plugin runs and no plugin record is written.

## Contents

- [What a plugin result means](#what-a-plugin-result-means)
- [Running](#running)
- [Manifest (`irr.detector-plugin/1`)](#manifest-irrdetector-plugin1)
- [Plugin protocol](#plugin-protocol)
- [Citing a result](#citing-a-result)

## What a plugin result means

A plugin's score is that program's own reading of how likely the picture is AI-generated. The
skill does not calibrate it. On the board it is `detector` evidence of family
`ai-detector:<name>` (strength at most 3, all detector evidence together at most ln 5). It can
only support `H:ai_generated` and is never a gate, so a plugin alone can never decide
`AI_GENERATED`. A low score is not evidence that the picture is real: it cannot support
`H:authentic` or contradict `H:ai_generated`.

## Running

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/aigen.py --run <run> --detector ~/detectors/example-detector.json
```

`--detector` can be given up to 8 times. Each manifest is checked, and each program looked up,
before anything runs:

- exit 2: an invalid or unreadable manifest, or two manifests with the same `name`;
- exit 3: a program that cannot be found.

Each plugin then runs once for each picture (the image, or each keyframe of a video). The
results go to `aigen/detectors-<subject sha8>.json` (`irr.detectors/1`). A copy of each manifest
is kept in the run, under `aigen/plugin-input/manifest-<sha8>.json`. The manifest's own path is
not recorded.

## Manifest (`irr.detector-plugin/1`)

A JSON file of at most 64 KiB, in strict JSON (no duplicate keys, no `NaN`). Unknown fields are
refused.

```json
{
  "schema": "irr.detector-plugin/1",
  "name": "example-detector",
  "version": "1.0.0",
  "argv": ["/opt/detectors/venv/bin/python", "/opt/detectors/run.py", "{image}"],
  "timeout_s": 120,
  "network": false,
  "model_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
}
```

| Field | Rule |
|---|---|
| `schema` | `irr.detector-plugin/1` |
| `name` | lowercase letters, digits and single `-` between them, at most 40 characters; the evidence family is `ai-detector:<name>` |
| `version` | the plugin's version: 1-40 letters, digits, `.`, `_`, `+` or `-`, starting with a letter or digit |
| `argv` | the command as a list (run without a shell), 2-64 non-empty elements; exactly one element is exactly `{image}` (not part of a longer argument, not the first element); the first element is the program: an absolute path (recommended), or a name found on `PATH` (a relative path such as `./run.py` depends on the folder `aigen.py` is started from) |
| `timeout_s` | whole seconds, 1-600, per picture: a video runs each plugin on every keyframe, so a slow plugin on a long video takes that many times as long |
| `network` | required, and must be `false` |
| `model_sha256` | optional: the sha256 of the model weights, recorded as given (the skill does not check it) |

**Local plugins only.** A manifest with `"network": true` is refused (exit 2). Online detection
services are not supported. A plugin must run on the local machine and must not use the network.
The skill cannot see what a command does, so `network: false` is the person's declaration.

## Plugin protocol

- **Input.** `{image}` is replaced by the absolute path of a PNG copy of the picture:
  - RGB at full size, in the orientation in which the picture is displayed;
  - transparent pixels composited on white;
  - no metadata at all (no EXIF, XMP, ICC profile, text chunks or C2PA manifest);
  - stored at `aigen/plugin-input/<picture sha8>.png` inside the run.

  The plugin must not change it.
- **Output.** Exactly one JSON object on stdout, at most 64 KiB, with whitespace allowed around
  it:

  ```json
  {"score": 0.87, "label": "likely-ai", "version": "1.2.0"}
  ```

  | Key | Rule |
  |---|---|
  | `score` | required: a number from 0 to 1, where higher means more likely generated |
  | `label` | optional: a string of at most 40 characters |
  | `version` | optional: a string of at most 40 characters |

  No other key is allowed. `label` and `version` are recorded as untrusted text, with hidden
  characters removed. Diagnostics go to stderr, which is not recorded.
- **Exit code.** 0 on success.
- **Failures.** Any of the following makes that plugin's result `status: "failed"` with a short
  reason:
  - a non-zero exit;
  - running longer than `timeout_s` (the plugin is killed: on Linux and macOS its whole
    process group, on Windows only the process started);
  - more than 64 KiB on stdout;
  - output of any other shape.

  `aigen.py` still exits 0 and writes the record.
- **Portability.** On Windows, use the interpreter's full path as the program (for example
  `C:/detectors/venv/Scripts/python.exe`) followed by the script. A shebang line is not used.

## Citing a result

Cite one plugin's result on one picture:

- **file:** the `irr.detectors/1` record;
- **pointer:** `/result/pictures/<i>/detectors/<j>`;
- **kind:** `detector`;
- **family:** `ai-detector:<name>`;
- **target and direction:** `H:ai_generated`, `supports`.

The origin is `subject` and is derived, never typed. The board refuses:

- every other kind;
- every other family;
- every other target or direction.

A `failed` result is not evidence.
