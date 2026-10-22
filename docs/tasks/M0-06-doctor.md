# M0-06: `doctor.py` environment check

- Status: ready
- Tags: none
- Depends on: M0-03, M0-04
- Read first: `docs/SCRIPT-CONTRACT.md`, `docs/DEV-SETUP.md`, `docs/DATA-SOURCES.md`

## Goal

A single command tells a person (or an agent) whether this machine can run the skill, which
optional features are available, and what to install, without uploading anything.

## Deliverables

- `skills/is-it-really-real/scripts/doctor.py` (first real script; use `/new-script`)
- `tests/test_doctor.py`
- Update the script inventory in `docs/ARCHITECTURE.md`

## Interface

```
uv run scripts/doctor.py [--network] [--json] [--offline]
```

- Without `--json`: human summary (one line per check: `OK`, `MISSING`, `WARN`, `SKIP`) and hints.
- With `--json`: prints an envelope (`schema` `irr.doctor/1`, `run_id` null) to stdout; no files.
- Exit 0 when all **required** checks pass, 1 otherwise. Optional checks never change the exit code.

Checks:

| ID | Check | Required |
|---|---|---|
| `python` | Python >= 3.11 | yes |
| `uv` | `uv` on PATH, version | yes |
| `exiftool` | `exiftool -ver` | yes |
| `ffmpeg` | `ffmpeg -version` and `ffprobe -version` | yes |
| `workdir` | current directory writable for `irr-runs/` and `.irr-cache/` | yes |
| `offline` | reports whether `IRR_OFFLINE=1` is set | no (info) |
| `net:<domain>` | with `--network`: HTTPS GET to each probe URL, reachable if any HTTP status is returned | no |

Probe URLs (no uploads, no keys): `https://web.archive.org/`, `https://archive-api.open-meteo.com/v1/archive`,
`https://factchecktools.googleapis.com/`, `https://huggingface.co/`. Probes go through
`irr_common.http` with `ttl_s=0` (never cached) and are skipped with `SKIP` when offline.

Result model: `checks: list[Check]` with `id`, `required`, `status`, `detail`, `hint`.

## Acceptance criteria

1. With all tools present (simulated via an injectable `which`/`run` function), exit code 0 and
   every required check `OK`.
2. With `exiftool` missing, exit code 1, status `MISSING`, and a hint naming the install command
   for Debian/Ubuntu and macOS.
3. `--json` output validates as an `Envelope` with schema `irr.doctor/1`, deterministic `result`
   ordering, and no files are written.
4. `--network` with a mock transport reports `OK` for reachable probes and `WARN` (not failure)
   for unreachable ones; with `--offline` all probes are `SKIP` and no request is made.
5. Subprocess calls use argument lists with timeouts; a hanging tool is reported as `WARN`/`MISSING`
   within the timeout instead of hanging.
6. `--help` explains that doctor never uploads media or sends personal data.

## Out of scope

Checks for c2pa-python, Chrome/Playwright and model downloads (added by the milestones that need
them).

## Decisions

## Outcome

## Follow-ups
