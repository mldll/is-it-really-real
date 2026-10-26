# M0-06: `doctor.py` environment check

- Status: done
- Tags: none
- Depends on: M0-03, M0-04
- Read first: `docs/SCRIPT-CONTRACT.md`, `docs/dev/DEV-SETUP.md`, `docs/DATA-SOURCES.md`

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

- A required check passes only with status `OK`. A tool that is found but times out, cannot
  start, or exits non-zero is `WARN` and still fails the exit code (it is not usable).
- `offline` is informational and always `OK`; its `detail` says whether `IRR_OFFLINE=1` is set.
- `net:<domain>` checks appear only with `--network`, sorted by host name. A 5xx after which
  `irr_common.http` raises still counts as reachable, because an HTTP status arrived. Probes use
  `max_retries=0` and a 10 s timeout so doctor stays quick.
- `irr_common.http` writes live responses to its cache even with `ttl_s=0`; to keep "no files",
  probes use a temporary cache directory that is deleted afterwards (nothing in the working
  directory or `.irr-cache/`).
- `workdir` uses `os.access` and existence checks only; it never creates `irr-runs/` or
  `.irr-cache/`.
- `result` adds `required_ok: bool` next to `checks` so agents need not recompute the exit rule.
- The default subprocess runner starts tools in their own session and kills the process group on
  timeout, so a wrapper script whose child hangs cannot keep the pipe open past the timeout.
- Exceptions to `docs/SCRIPT-CONTRACT.md`, as the spec requires: a missing required tool exits 1
  (not 3), because doctor's job is the check itself; the human summary has no `-> <path>` line
  because doctor writes no file.
- Probes read at most 1 MiB per response; tool output in `detail` is capped at 200 characters.

## Outcome

`skills/is-it-really-real/scripts/doctor.py` checks Python, uv, exiftool, ffmpeg/ffprobe, the
working directory and offline mode, and with `--network` probes four public service URLs through
`irr_common.http`. `--json` prints an `irr.doctor/1` envelope; no files are written. Everything
the script inspects is injectable (`Environment`); `tests/test_doctor.py` covers AC1-AC6. A real
run in the cloud environment reported `web.archive.org` unreachable (ConnectError) while the other
three probes answered.

## Follow-ups

- Probe answers refused by policy (body over the limit, refused redirect) are logged with
  `status=None` and shown as `WARN` "unreachable" even though the host answered; only the
  wording is affected.
- `web.archive.org` is unreachable from the `irr-dev` cloud environment: the proxy allows the
  connection, then web.archive.org resets it during the TLS handshake (it blocks the cloud
  provider's addresses). `archive.org` endpoints, including `archive.org/wayback/available`,
  work. M3-00 should design `firstseen.py` to prefer the `archive.org` endpoints and treat
  web.archive.org as possibly unavailable; live Wayback checks run on a local machine.
