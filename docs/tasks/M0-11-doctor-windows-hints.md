# M0-11: Platform-specific install hints in `doctor.py`

- Status: ready
- Tags: none
- Depends on: M0-10
- Read first: `docs/decisions/0006-windows-runtime-support.md`,
  `skills/is-it-really-real/scripts/doctor.py`, `tests/test_doctor.py`, `docs/SCRIPT-CONTRACT.md`

## Goal

A Windows user who runs `doctor.py` gets install commands that work on Windows. Today every hint
names apt or brew.

## Deliverables

1. `doctor.py`: `Environment` gains `platform: str = sys.platform`; hints are chosen from it.
2. `tests/test_doctor.py`: tests per platform through the injected `Environment`.
3. `docs/DEV-SETUP.md` section 3: Windows line for users of the skill (winget commands), next to
   the existing "Windows: use WSL2" note, which stays for development.

## Interface

Hint text by platform (`win32`; `darwin`; anything else = Linux):

| Check | win32 | darwin | Linux |
|---|---|---|---|
| `exiftool` | `winget install --id OliverBetz.ExifTool -e` | `brew install exiftool` | `sudo apt-get install libimage-exiftool-perl` (Debian/Ubuntu) |
| `ffmpeg` | `winget install --id Gyan.FFmpeg -e` (then open a new terminal so PATH updates) | `brew install ffmpeg` | `sudo apt-get install ffmpeg` (Debian/Ubuntu) |
| `uv` | `winget install --id astral-sh.uv -e` | `brew install uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| `python` | unchanged (`uv python install 3.12`) | unchanged | unchanged |

The `irr.doctor/1` schema is unchanged: `hint` stays a string. Hints are platform-specific by
meaning, so `result` may differ between platforms (ADR-0006); for a fixed platform it stays
deterministic.

## Acceptance criteria

1. With `platform="win32"` and exiftool, ffmpeg and uv missing, the three hints are the winget
   commands above and contain no `apt-get` or `brew`.
2. With `platform="darwin"`, the hints are the brew commands; with `platform="linux"`, the apt
   commands (and the uv install script).
3. The default `Environment()` uses `sys.platform` (test asserts the field default).
4. The JSON output still validates against the existing `DoctorResult` model; schema stays
   `irr.doctor/1`.
5. Determinism: two runs with the same injected environment give identical `result`.
6. `verify.sh` passes; the Windows CI job (M0-10) passes.

## Out of scope

Installing tools from doctor. Detecting winget's presence. Package managers other than the ones
listed (Chocolatey, Scoop, dnf, pacman): may be added later on demand.

## Decisions

## Outcome

## Follow-ups
