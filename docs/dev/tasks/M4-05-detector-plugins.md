# M4-05: Optional detector plugin interface (capped, off by default)

- Status: ready
- Tags: none
- Depends on: M4-04
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md` (section 7),
  `irr_common/tools.py` (bounded subprocesses), `irr_common/media.py`
  (`reencode_without_metadata`), `docs/SCRIPT-CONTRACT.md` (sections 3, 6, 9), ADR-0014 decision 4
  (upload policy)

## Goal

A person who has installed an AI-image detector can let `aigen.py` run it on the subject's
pictures and record its score as `detector` evidence (`ai-detector:<name>`, cap 3, aggregate
ln 5, never a gate). Nothing runs unless a manifest is named; no detector is bundled or
downloaded.

## Deliverables

- `aigen.py --detector MANIFEST` (repeatable) and `--allow-upload`.
- `irr_common/aigen_model.py`: `DetectorPlugin` (the manifest), `DetectorResult`.
- `irr_common/detectors.py`: manifest loading, the copy for the plugin, the bounded run, output
  parsing.
- `irr_common/media.py`: `png_without_metadata(image)`, the lossless counterpart of
  `reencode_without_metadata` (full size, pixels copied into a new image, no metadata chunks).
- `tests/fixtures/detectors/`: two tiny Python plugins (`fixed_score.py`, `bad_output.py`) and
  manifests that run them with `sys.executable`.
- `skills/is-it-really-real/references/detector-plugins.md`: the manifest format and the
  plugin protocol, for people who write one (not for the agent to create).
- `docs/DATA-SOURCES.md`: "Models" row rewritten (nothing bundled; plugins are the person's
  own); `docs/ARCHITECTURE.md`: run directory `aigen/plugin-input/`.

## Interface

Manifest (`irr.detector-plugin/1`, JSON, at most 64 KiB):

```json
{
  "schema": "irr.detector-plugin/1",
  "name": "example-detector",
  "version": "1.0.0",
  "argv": ["/opt/detectors/venv/bin/python", "/opt/detectors/run.py", "{image}"],
  "timeout_s": 120,
  "network": false,
  "model_sha256": "..."
}
```

- `name`: lowercase letters, digits and `-`, at most 40; the family is `ai-detector:<name>`.
- `argv`: at least one element, exactly one `{image}` placeholder (a whole element); the first
  element is resolved with `shutil.which` unless it is an absolute path; no shell.
- `timeout_s`: 1-600. `network`: required boolean. `model_sha256`: optional, recorded as given.
- A manifest with `network: true` needs `--allow-upload` (exit 4 without it).

Run, per picture: write a metadata-free PNG copy to `aigen/plugin-input/<picture sha8>.png`
(side file, named with its sha256 in the record), run the plugin with
`irr_common.tools.run_tool` (timeout, 64 KiB stdout limit, process tree killed on timeout), and
parse stdout as one JSON object: `score` a finite number in [0, 1] (required), `label` a string
of at most 40 characters (optional, stored untrusted), `version` (optional, untrusted). A
non-zero exit, a timeout, extra output or another shape gives that plugin's result `status:
"failed"` with a short reason; the script still exits 0 and writes the record.

`DetectorResult`: `name`, `family`, `manifest_sha256`, `plugin_version` (manifest),
`reported_version` (untrusted), `model_sha256`, `network`, `status` (`ok`, `failed`),
`reason`, `score`, `label` (untrusted), `input` (path, sha256). Cited at
`/result/pictures/<i>/detectors/<j>` as kind `detector`, family `ai-detector:<name>`.

Exit codes: 2 unreadable or invalid manifest, two manifests with one name; 3 the plugin's
command not found; 4 `network: true` without `--allow-upload`.

## Acceptance criteria

1. Without `--detector`, no plugin runs and `detectors` is empty (no process started: the test
   patches `run_tool` to fail).
2. `fixed_score.py` gives `status: "ok"`, its score and label (untrusted); the input copy has no
   EXIF, XMP or ICC data and its sha256 is recorded.
3. `bad_output.py` (text, a score of 1.5, NaN, two JSON objects, a timeout, exit 1): `failed`
   with a reason each; the record is still written, exit 0.
4. `network: true` without `--allow-upload`: exit 4, nothing run; with it: runs.
5. Manifest errors (no `{image}`, two placeholders, bad name, `timeout_s` 0, unknown fields,
   over 64 KiB): exit 2.
6. Board: a `detector` item with family `ai-detector:example-detector` citing the result is
   accepted; as `computed` refused; two plugins' items plus a forensic item for
   `H:ai_generated` never exceed ln 5 together and never give `AI_GENERATED` (I2).
7. A plugin result never yields a tag (the predicate ignores `detectors`).
8. Windows: the plugin is run through `sys.executable` in tests on the `windows` workflow path
   (no shebang reliance).

## Out of scope

Bundling, downloading or recommending a detector; calling web detector APIs from the skill;
calibrating plugin scores (M4-06 measures one plugin if the maintainer picks one).

## Decisions

## Outcome

## Follow-ups
