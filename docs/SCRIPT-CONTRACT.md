# Script contract

Every script in `skills/is-it-really-real/scripts/` follows these rules. The `reviewer` subagent
checks them; tests enforce the ones that can be tested.

## 1. One job

A script does one thing (`match.py` ranks candidates; it does not fetch them). Orchestrators
(`intake.py`) call other scripts' functions, not their CLIs.

## 2. PEP 723 header

```python
# /// script
# requires-python = "==3.14.*"
# dependencies = ["pydantic>=2.12.2", "pillow>=12.0"]
# ///
```

List every third-party import used by the script and by the `irr_common` modules it imports.
Every entry must also be present in `pyproject.toml` (checked by `scripts/dev/check_inline_deps.py`).

## 3. Arguments

- `--run DIR`: run directory (required for scripts that write outputs). Only the command that
  starts a run (`board.py init`) creates it; every other script requires an existing run
  directory (`RunDir.open`, exit 2 otherwise), because the run's board and inputs must exist.
- `--out PATH`: optional override of the output path, relative to the run directory; it must
  resolve inside the run and never under `input/` (`RunDir.output_path`, exit 4 otherwise).
- Inputs are explicit paths or IDs; no hidden discovery of "the latest file".
- Network-using scripts accept `--offline` (equivalent to `IRR_OFFLINE=1`).
- Scripts that upload subject media to third parties require `--allow-upload`; without it they
  exit with code 4.
- `--help` explains what the result **means and does not mean** (for example: "a high ELA score
  is not evidence of manipulation on its own").

## 4. Output: JSON envelope

Written atomically (temporary file + rename), UTF-8, sorted keys, 2-space indent, always with
`RunDir.write_output(path, envelope)`. It applies the `--out` rules (`RunDir.output_path`:
inside the run, not under `input/` or `.irr/`), writes the file, appends one line to the output
ledger `<run>/.irr/outputs.jsonl` (`irr_common/outputs.py`, ADR-0011), and returns the output's
`InputRef` for the `inputs` of later outputs. The board accepts only recorded outputs as
`computed` evidence and gate sources (from M2-11), so a script that calls `write_envelope`
directly writes files the board ignores (`tests/test_repo_contracts.py` allows only its
definition, `write_output` and the board store for `board.json` to call it).

```json
{
  "schema": "irr.match/1",
  "tool": "match",
  "tool_version": "0.1.0",
  "created_at": "2026-01-01T00:00:00Z",
  "run_id": "20260101T000000Z-1a2b3c4d",
  "inputs": [{"path": "input/subject.jpg", "sha256": "..."}],
  "params": {"top": 20},
  "network": {"used": false, "requests": []},
  "warnings": [],
  "result": {}
}
```

- `schema` is `irr.<script>/<major>`. Bump the major version on breaking changes to `result`.
  Three scripts write a schema named after what it holds rather than after themselves:
  `browsersearch.py` writes `irr.revsearch/1` (the candidate list `fetch.py` reads),
  `aigen.py` also writes `irr.detectors/1` (detector plugin results, a separate envelope so no
  plugin score can be cited as `computed`, ADR-0021 section 7), and `context.py weather` writes
  `irr.weather/1` (its `sun` check writes `irr.context/1`, which alone can give a gate tag,
  ADR-0026).
- `result` is a pydantic model defined next to the script logic. Its JSON schema can be exported
  for tests.
- `network.requests` lists every request: method, URL, status, from_cache, bytes, sha256 of body
  (what counts as a request: section 8).
- External text inside `result` is wrapped as `{"text": "...", "untrusted": true}`.

## 5. Standard output and errors

- stdout: a human summary of at most 25 lines, ending with `-> <output path>`. A script that
  writes no file (`doctor.py`) omits that line; its envelope (`--json`) goes to stdout instead.
  `firstseen.py --stop-test` (B-242) is the other case: a summary only, no file and no ledger
  line, so its Wayback requests are logged by no envelope (only the cache keeps them); it is
  the search's stop test, never evidence.
- stderr: diagnostics and actionable error messages ("exiftool not found: install
  libimage-exiftool-perl (docs/dev/DEV-SETUP.md)").

## 6. Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Completed, but a check failed (e.g. `board.py check` found violations) |
| 2 | Invalid usage or input (bad arguments, unreadable or unsupported file) |
| 3 | Dependency or service unavailable (missing tool, network blocked, offline cache miss) |
| 4 | Refused by policy (upload not allowed, path outside run directory, size limits) |
| 70 | Internal error (unexpected exception; a bug). Traceback goes to stderr |

A script whose job is the check itself (`doctor.py`) reports a missing required tool as 1, not 3:
the check ran and failed.

## 7. Determinism

Same inputs + same parameters give the same `result`: sorted collections, fixed random seeds,
no wall-clock values in `result`. Tests assert this for every script.

One exception is stated where it applies: C2PA validation (`intake.py`) depends on the bundled
trust lists and on the reading date, the envelope's `created_at`, because a signing
certificate without a trusted time stamp is checked against that date. Two intake runs of one
file across a certificate's expiry can therefore differ; within a run they cannot (ADR-0017
section 6).

A second exception: a live `browsersearch.py` search depends on what the engine's page shows at
that moment. The same saved result page gives the same `result` (`--from-page`), and that is
what tests and replays use (ADR-0019 section 8).

## 8. Network

Only through `irr_common.http` (cache, timeouts, retries, offline replay, request log). No other
module opens sockets. Tests run offline with recorded responses. The envelope's `network` field
is the client's `log`: one entry per call that reached the network or was served from cache or
fixtures; a URL refused before any network contact, or an offline miss, is not a request.

One exception: `browsersearch.py` drives a local browser (Playwright, `irr_common/browser.py`)
whose traffic does not go through `irr_common.http`. Its envelope's `network` lists the
top-level pages the browser opened (method `GET`, URL, status, `bytes` the saved HTML's size for
the final page and 0 for the others) and the upload's `POST` when the browser reports it
(ADR-0019 sections 6 and 8). No other script drives a browser, and no other module imports
Playwright.

## 9. Safety

- Never execute or `eval` downloaded content. Downloaded files stay inside the run directory.
- Guard image size (`PIL.Image.MAX_IMAGE_PIXELS`), download size, and number of items.
- Subprocesses: argument lists, `shutil.which`, timeouts, never `shell=True`.
- No model or LLM API calls.
- Outputs only through `RunDir.write_output`, which refuses (exit 4, nothing written) an `--out`
  that names `board.json` at the run's top level or a path whose latest ledger line names
  another schema (ADR-0028 Q5): a script never replaces the board or another script's recorded
  output. A re-run onto an output of its own schema is allowed unless the script refuses it
  (`fetch.py`, ADR-0023 amendment 1) or it drops a subject file (`input/...`) that the
  replaced output listed among its inputs (`RunDir.check_rerun`, M6-06: a narrower run is
  written to another `--out`); nor does any write replace an intake or watermark record that
  cannot be read as recorded (M6-17: replacing a damaged record the board reads for the conflict
  check never removes its predicate error). Two more guards (ADR-0032): a recorded timeline
  (`irr.firstseen/1`) is never replaced (Q7: `refused: <path> holds a recorded timeline; every
  timeline of a run is kept (ADR-0032 Q7): write to a new path`; `firstseen.py` without `--out`
  writes the first free `timeline/firstseen-<sha8>[-<n>].json`), and an intake record
  (`irr.intake/1`) that holds an `exiftool` reading of a subject file is not replaced by one that
  reads the same file (by sha256) with `pillow` or `none` (Q2: `refused: <path> holds an exiftool
  reading of <file>; run intake.py with exiftool, or write the fallback reading to another
  path`), so the exiftool record stays a latest output the board reads. `report/verdict.json` (`board.py verdict`),
  `report/evidence.json` (`evidence.py`, M6-03) and `report/report.json` (`report.py`, M6-02)
  are recorded and covered like any output, and no output of another schema is written under
  `report/` (B-225: only the board's own schemas, `outputs.BOARD_SCHEMA_PREFIXES`); under
  `board/` only `board.py`'s records (`irr.board-init/1`, `irr.board-withdraw/1`; M6-15). Side
  files outside the ledger (page texts, masks, crops, `report.md`, `answer.md`, `evidence.jpg`)
  are not covered: replacing one changes its hash, which `board.py check` reports for any item
  citing it. `tests/test_output_guard.py` runs every script against the rule.
- `browsersearch.py` only: the engines' own scripts run inside the browser it drives. The
  browser is isolated from the run (downloads off, a temporary profile for each search that is
  deleted when the browser closes, never inside a run), and nothing it downloads is executed by
  the skill (ADR-0019 section 8, as amended in M3-17).

## 10. Tests

Each script has `tests/test_<script>.py` covering: happy path on fixtures; malformed input
(exit 2); missing dependency or service (exit 3); policy refusal where relevant (exit 4); offline
behaviour; determinism; and the envelope schema.

`browsersearch.py`: the browser layer (`irr_common/browser.py`) is replaced by a fake session in
every test except those marked `live`. An autouse fixture in `tests/conftest.py`
(`no_real_browser`) makes any real launch fail the test: it patches both
`irr_common.browser.launch` and Playwright's `sync_playwright`, so a name imported elsewhere
cannot escape it, and a test checks the guard. CI runs no browser (ADR-0019 section 8).

## 11. Portability

Scripts run on Linux, macOS and native Windows ([ADR 0006](decisions/0006-windows-runtime-support.md)).

- Paths: `pathlib` only; paths stored in outputs are relative and use `/` (`as_posix()`).
- Text files: always pass `encoding="utf-8"`; write `\n` newlines (`irr_common.jsonio`).
  Console output is UTF-8 because `run_main` reconfigures stdout and stderr.
- Subprocesses: argument lists from `shutil.which`; never rely on a shell, shebang or `.sh`.
- No POSIX-only API (`os.killpg`, `signal.SIGKILL`, `os.geteuid`, `fcntl`, ...) without a
  `sys.platform == "win32"` branch, and a test for each branch.
- Correctness must not depend on permission bits or on symlinks alone: on Windows, read-only
  files cannot be replaced or deleted (`atomic_write_bytes` refuses them on every platform), and
  directory junctions behave like symlinks (`RunDir.resolve_inside` refuses both).
- Checked by `mypy --platform win32` and ruff `PLW1514` in `verify.sh`, and by the Windows
  suite in each milestone's release checks (`docs/dev/WORKFLOW.md`, "Checks").
