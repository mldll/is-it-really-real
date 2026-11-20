# M6-08: The skill's settings file and the report mode

- Status: ready
- Tags: none
- Depends on: M6-00
- Read first: `docs/decisions/0027-agent-procedure-report-and-evidence-image.md` sections 3 and 7;
  `docs/SCRIPT-CONTRACT.md` (sections 3, 6, 7, 11); `skills/is-it-really-real/scripts/board.py`
  (`init`), `irr_common/board_model.py`, `irr_common/board_store.py`, `scripts/doctor.py` (the
  `api keys` line), `irr_common/rundir.py`

## Goal

The person using the skill can choose how it behaves without editing the skill folder: for one
run (said in the conversation), per agent (an environment variable in that agent's settings), per
project or for themselves (a TOML file), with a default when nothing is set. The first setting
is the report mode (`agent`, `noted`, `strict`); the file is the skill's general settings file
for every later user setting. A run records its settings once, so its behaviour never changes
halfway, and `doctor.py` shows each value and where it came from.

## Deliverables

- `irr_common/settings.py` (standard library only: `tomllib`, `os`, `pathlib`): the setting table
  (name, allowed values, default, environment variable, documentation line), file lookup,
  resolution with sources, validation.
- `board.py init --report agent|noted|strict`: resolves every setting and records them in the
  board (`Board.settings`: per setting `value` and `source`, one of `run`, `env:<NAME>`,
  `project:<path>`, `user:<path>`, `default`; paths shown relative to the working directory or
  with `~`). Boards written before load with the defaults and source `default (board written
  before settings)`.
- `doctor.py`: a `settings` line per setting (`report: noted (IRR_REPORT)`), and the files it
  read.
- `SKILL.md` section "Settings" is written in M6-01; this task adds the table's documentation
  lines that M6-01 copies (one source, tested in M6-01).
- Tests `tests/test_settings.py`.
- Docs: `docs/ARCHITECTURE.md` (cross-cutting "Settings"; the code layout row), `docs/dev/DEV-SETUP.md`
  (tests never read the developer's own files: the loader takes its home and working directory
  from parameters, and a `conftest.py` fixture points them at a temporary directory).

## Interface

- **Files**: project `irr.toml` in the working directory (not searched upward); user
  `$XDG_CONFIG_HOME/is-it-really-real/config.toml`, else `~/.config/is-it-really-real/config.toml`
  (POSIX), `%APPDATA%\is-it-really-real\config.toml` (Windows). Content: tables per mode,
  `[media]` now (`[claims]` reserved for M8, accepted and ignored until then):

  ```toml
  [media]
  report = "agent"
  ```

- **Sources, first found wins, per setting**: `--report` on `board.py init` (the run; the agent
  passes it when the person asks in the conversation) > `IRR_REPORT` > project file > user file >
  default `agent`.
- **Errors**: a file that is not valid TOML, an unknown table or key, a value outside the allowed
  set (in a file or in `IRR_REPORT`): exit 2 naming the file (or variable), the key and the allowed
  values; a file over 64 KiB: exit 2. A file that cannot be read for permissions: exit 2. No
  fallback on an invalid value.
- **Never**: a setting that changes a cap, gate, tag, threshold or verdict (the table holds no
  such setting, and a test asserts no setting name appears in the board's rule modules); secrets in
  the file (API keys stay environment variables; a key named like `*_key`, `*token*`,
  `*secret*` is refused with a hint).

## Acceptance criteria

1. With nothing set the board records `report: agent (default)`.
2. Each source wins over every source below it (a parametrised test over the five levels), and the
   recorded `source` names it.
3. An invalid TOML file, an unknown key, an unknown table, a bad value in a file and a bad
   `IRR_REPORT` are each exit 2 with the file or variable, key and allowed values named, and
   `init` writes nothing.
4. The user file is found at the XDG path, the `~/.config` path and the Windows `%APPDATA%` path
   (the last by injecting the platform), and the project file only in the working directory.
5. A board written before this task loads with the defaults and the marked source; `board.py show`
   prints the settings.
6. Changing a file or `IRR_REPORT` after `init` does not change what a later script reads for that
   run (the board's recorded value is used; test with `report.py`'s mode lookup stubbed to read
   from the board).
7. `doctor.py` prints each setting with value and source, and the files read; it never fails
   because of a settings file (it reports the error as a failing check, exit 1, SCRIPT-CONTRACT
   section 6).
8. Tests never read the developer's real home or working directory (the fixture asserts it).
9. A key that looks like a secret is refused with a hint to use the environment.

## Out of scope

Settings other than `report` (each later setting is added by the task that needs it, with its
row in the table); per-agent detection (an agent is told apart only by its own environment);
Claude Code's slash-command argument (M6-01 documents it as a way to tell the agent the run's
choice).

## Decisions

## Outcome

## Follow-ups
