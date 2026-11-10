# M4-05: Optional detector plugin interface (capped, off by default)

- Status: done
- Tags: none
- Depends on: M4-04
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md` (section 7),
  `irr_common/tools.py` (bounded subprocesses), `irr_common/media.py`
  (`reencode_without_metadata`), `docs/SCRIPT-CONTRACT.md` (sections 3, 6, 8, 9)

## Goal

A person who has installed an AI-image detector can let `aigen.py` run it on the subject's
pictures and record its score as `detector` evidence (`ai-detector:<name>`, cap 3, aggregate
ln 5, never a gate) in a separate envelope `irr.detectors/1` (ADR-0021 sections 1, 2 and 7). Nothing runs unless a manifest is named; no detector is bundled or
downloaded.

## Deliverables

- `aigen.py --detector MANIFEST` (repeatable; no `--allow-upload`: local plugins only, ADR-0021
  section 7 as approved on 2026-11-06): with at least one
  `--detector`, `aigen.py` writes `aigen/detectors-<sha8>.json` (`irr.detectors/1`) next to its
  `irr.aigen/1` record; without one it writes no such file. `--out` names the `irr.aigen/1`
  record only; the detectors record always goes to `aigen/detectors-<sha8>.json` (an existing
  one is replaced, as any re-run output). The stdout summary ends with `-> <aigen record>`, and
  the line before it names the detectors record. The schema name departs from
  SCRIPT-CONTRACT section 4's `irr.<script>/<major>`, as `browsersearch.py`'s
  `irr.revsearch/1` does; the contract's section 4 gains one sentence naming both
  exceptions.
- `irr_common/gates/detectors.py`: `register_origin("irr.detectors/1", "subject",
  group="irr.aigen/1")`, `register_families(SCHEMA, ())`, `register_detector_families(SCHEMA,
  ("ai-detector:*",))`, no predicate; added to `irr_common/gates/__init__.py`.
- `irr_common/aigen_model.py`: `DetectorPlugin` (the manifest), `DetectorResult`,
  `DetectorsResult` (`subject`, `pictures[*]` with `path`, `sha256`, `keyframe`, `detectors`).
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
- `timeout_s`: 1-600. `network`: required, must be `false` (`true` is refused, exit 2: online
  detection services are parked, `docs/dev/IDEAS.md` I-014). `model_sha256`: optional, recorded
  as given.
- The plugin guide (`references/detector-plugins.md`) states that a plugin runs locally and must
  not use the network; the skill cannot check what a command does.

Run, per picture: write a metadata-free PNG copy to `aigen/plugin-input/<picture sha8>.png`
(side file, named with its sha256 in the record), run the plugin with
`irr_common.tools.run_tool` (timeout, 64 KiB stdout limit; on timeout the process group is
killed on POSIX and only the direct child on Windows, B-072), and
parse stdout as one JSON object: `score` a finite number in [0, 1] (required), `label` a string
of at most 40 characters (optional, stored untrusted), `version` (optional, untrusted). A
non-zero exit, a timeout, extra output or another shape gives that plugin's result `status:
"failed"` with a short reason; the script still exits 0 and writes the record.

`DetectorResult`: `name`, `family`, `manifest_sha256`, `plugin_version` (manifest),
`reported_version` (untrusted), `model_sha256`, `network`, `status` (`ok`, `failed`),
`reason`, `score`, `label` (untrusted), `input` (path, sha256). Cited at
`/result/pictures/<i>/detectors/<j>` of the `irr.detectors/1` record as kind `detector`,
family `ai-detector:<name>`. Envelope `inputs`: the subject file, `intake/intake.json`, the
keyframes record for a video, and each manifest file (path and sha256).

Exit codes: 2 unreadable or invalid manifest, two manifests with one name; 3 the plugin's
command not found. A manifest with `network: true` is exit 2.

## Acceptance criteria

1. Without `--detector`, no plugin runs and no `irr.detectors/1` file is written (no process
   started: the test patches `run_tool` to fail).
2. `fixed_score.py` gives `status: "ok"`, its score and label (untrusted); the input copy has no
   EXIF, XMP or ICC data and its sha256 is recorded.
3. `bad_output.py` (text, a score of 1.5, NaN, two JSON objects, a timeout, exit 1): `failed`
   with a reason each; the record is still written, exit 0.
4. `network: true`: exit 2, nothing run; `aigen.py --allow-upload` is an unknown argument
   (exit 2).
5. Manifest errors (no `{image}`, two placeholders, bad name, `timeout_s` 0, unknown fields,
   over 64 KiB): exit 2.
6. Board: a `detector` item with family `ai-detector:example-detector` citing the result is
   accepted with origin `subject`; as `computed` refused, also with family `watermark` (the
   cap bypass the M4-00 review found: `irr.detectors/1` declares no `computed` family); a
   `detector` item citing the plugin's input copy under `aigen/plugin-input/` takes origin
   `subject`, not a typed one; three plugins' items supporting `H:ai_generated` never exceed
   ln 5 together and never give `AI_GENERATED` (I2); a plugin item supporting `H:authentic` or
   contradicting `H:ai_generated` is refused (`DETECTOR_TARGET`, M4-07).
7. No item citing an `irr.detectors/1` record carries a tag (the schema registers no
   predicate); `read`, `observed` and `inferred` items citing it are refused (detector-only
   schema, M4-07).
8. Windows: the plugin is run through `sys.executable` in tests on the `windows` workflow path
   (no shebang reliance).

## Out of scope

Bundling, downloading or recommending a detector; calling web detector APIs from the skill;
calibrating plugin scores (M4-06 measures one plugin if the maintainer picks one).

## Decisions

- **Manifest copies in the run.** A manifest usually lives outside the run, and `InputRef`
  paths are run-relative, so each manifest's bytes are copied to
  `aigen/plugin-input/manifest-<sha8>.json` and the record's `inputs` and `params.detectors`
  name the copies (as `revsearch.py` copies an imported result list). The manifest's own path is
  not recorded (it may hold a home directory name). Under `aigen/plugin-input/`, `--out` cannot
  overwrite them, and a `detector` item citing one takes origin `subject` and target
  `H:ai_generated`, like the picture copies.
- **The picture copy** is decoded as displayed (`open_image`, EXIF orientation applied), RGB at
  full size, transparency on white, as `reencode_without_metadata` does; a detector is trained
  on upright pictures. `png_without_metadata` uses PNG compression level 6, no metadata chunks.
- **Manifest `name`:** the spec's "lowercase letters, digits and `-`" is read as words joined
  by single hyphens (`^[a-z0-9]+(?:-[a-z0-9]+)*$`, as rule ids are): no leading, trailing or
  doubled `-`; the family `ai-detector:<name>` then always matches the board's `FAMILY_RE`.
- **Limits not in the spec:** at most 8 `--detector` manifests (exit 2; SCRIPT-CONTRACT
  section 9); `argv` 2-64 elements of 1-4096 characters without NUL, `{image}` not the program;
  manifest `version` 1-40 of `[A-Za-z0-9._+-]` starting with a letter or digit; `network` must
  be the JSON boolean (`0` is refused); `timeout_s` a whole number (strict).
- **Plugin output:** the object may hold only `score`, `label` and `version` (another key is
  "another shape", `failed`); `version` has the same 40-character bound as `label`; both are
  stored as untrusted text with hidden characters removed (empty afterwards: not stored). A
  failure reason never quotes what the plugin printed. A program that cannot start after it was
  found (`OSError`) is `failed` ("could not start"), not exit 3.
- **Order of checks:** all manifests (exit 2), then all programs (exit 3), before OpenCV, the
  subject and anything is written. `--out` may not name `aigen/detectors-<sha8>.json` (exit 4).
- **Writing order:** the `irr.aigen/1` record first (unchanged, `params` still only `file`),
  then the copies, the plugin runs and the `irr.detectors/1` record.
- **AC6, typed origin on the copy:** the board (M4-07) refuses a typed origin on a file under
  `aigen/plugin-input/` (`ORIGIN_MISMATCH`) rather than replacing it; without `--origin` the
  item takes `subject`. The test checks both.

## Outcome

`aigen.py --detector MANIFEST` (repeatable, at most 8) runs local plugins described in
`irr.detector-plugin/1` manifests on metadata-free PNG copies (`irr_common/media.py`
`png_without_metadata`) and writes `aigen/detectors-<sha8>.json` (`irr.detectors/1`); the runner is
`irr_common/detectors.py`, the models are in `irr_common/aigen_model.py`, the board declarations in
`irr_common/gates/detectors.py`, the plugin guide in `references/detector-plugins.md`. Deviation:
manifests are copied into the run (`aigen/plugin-input/manifest-<sha8>.json`) so the record's
inputs are run-relative; tests in `tests/test_detectors.py` and
`tests/adversarial/test_detectors_m4_05_attacks.py` (the evidence audit: holds).

## Follow-ups

Non-blocking findings of the review, not done here:

- The plugin inherits the whole environment, including service API keys (`IRR_*_API_KEY`); a
  minimal environment for plugins would lower what a plugin could leak. A plugin can also
  rewrite the shared PNG copy that the next plugin reads (its sha256 is taken before any plugin
  runs); one copy per plugin, or re-hashing after each run, would show it - by: any.
- `--out aigen/detectors-<another subject's sha8>.json` is not refused (only the current
  subject's name is) - by: any (with B-154, `--out` rules in `RunDir.output_path`).
- [ARCH] Evidence audit: `observed` and `inferred` items citing a file under
  `aigen/plugin-input/` (a picture copy or a manifest copy) are accepted for any target (origin
  `agent`, cap 3 or 2, never gates; the same items may already cite `input/`). Decide whether
  B-157's target rule for `irr.aigen/1` extends to that directory - by: M4-99 (backlog).
- Evidence audit: one plugin reading can count in two `subject` groups, through the record
  (`irr.aigen/1` group) and through `input/<subject>` cited with `ai-detector:<name>`
  (`irr.intake/1` group, EVIDENCE-RULES section 5 table): ln 5 at most, within the cap - by: any.
- Evidence audit: a `detector` item may name another plugin's family than the result at its
  pointer, or cite a `failed` result; same group and score, but the stored family can misname
  the plugin. A board check that the family matches the result's `family` and its `status` is
  `ok` would need a predicate-like reader for `irr.detectors/1` - by: M6-00.
- No overall deadline over all plugins and keyframes (64 keyframes x 8 plugins x 600 s at
  most); the guide states the per-picture timeout - by: M4-06 if real plugins prove slow.
