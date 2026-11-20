# M6-08: The skill's settings file and the report mode

- Status: done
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

- **Every source is validated, also below the winner.** A bad user file is exit 2 even when the
  run passes `--report` or `IRR_REPORT` is set: a typo is never silently ignored (spec: "no
  fallback on an invalid value"). Tested.
- **An empty variable is unset** (`IRR_REPORT=`), as `doctor.py` treats empty API key variables;
  values are otherwise exact (case-sensitive, no trimming).
- **Lines.** ADR-0027 section 7 says errors name the file and line: a TOML syntax error carries
  `tomllib`'s line and column; for an unknown table or key, a bad value or a secret-like key, the
  first line that assigns that key (or opens that table) is named, best effort, since `tomllib`
  gives no positions for keys.
- **Secret-like names**: `(^|[_-])key$`, `apikey`, `token`, `secret`, `password`, case-insensitive,
  anywhere in the file (also under `[claims]` and in nested tables); the value is never echoed.
- **`XDG_CONFIG_HOME`** is used only when it is an absolute path (XDG Base Directory spec); on
  Windows without `APPDATA`, `~/AppData/Roaming` is used. A UTF-8 byte order mark is accepted
  (Notepad).
- **Shown paths**: the project file relative to the working directory (always `irr.toml`), the
  user file under `~/` (posix separators), else under `$XDG_CONFIG_HOME/` or `%APPDATA%/` (the
  variable's name, not its value), so the board holds no absolute local path (SCRIPT-CONTRACT
  section 11); a source still too long to record is exit 2. Without a home directory
  (`Path.home()` fails) only the project file is read.
- **Robustness** (review): a file nested too deeply (`tomllib`'s `RecursionError`) is exit 2,
  the secret-key walk is iterative and covers arrays of tables, and key names from a file are
  stripped of control and format characters and bounded in messages.
- **Evidence audit** (`tests/adversarial/test_m6_08_settings_attacks.py`): no setting changed a
  check, rank or verdict. Fixed: an integer over Python's digit limit is exit 2 (also when
  shown), the line of an error is found by a linear scan instead of a backtracking pattern, an
  unknown setting name in `board.json` is cleaned and bounded in the error, a `default` source
  must carry the default value, a project source is exactly `project:irr.toml`, and a settings
  file that is a link leading nowhere is exit 2 instead of "not found".
- **Board model**: `Board.settings: dict[str, RecordedSetting]` with a default factory giving the
  marked defaults, so a board from before (and a setting added later) loads; the validator
  refuses unknown names, values outside the allowed set, a source of another form, and an
  `env:` source naming another variable. A later save of an old board writes the marked defaults.
- **Read accessor**: `board_store.run_setting(run, name)`; `report.py` (M6-02) reads its mode
  with it. Criterion 6 is tested through a stand-in for that lookup.
- **`doctor.py`**: one check `settings:<name>` per setting (detail `report: noted (IRR_REPORT)`,
  unique ids as `net:<host>`), required; an invalid source is the one check `settings` with
  status `WARN` and exit 1 (the existing convention for
  a required tool that fails to run); a `settings files` line lists each file looked for with
  `read` or `not found`. `Environment` gained `home`, and its `cwd` default comes from
  `settings.default_context()` (the process's working directory outside tests).
- **No rule reads a setting**: the test walks the rule modules (`board_rules`, `board_gates`,
  `board_check`, `board_evidence`, `board_citations`, `board_timeline`, `factcheck_rules`,
  `origin`, `gates/*`) and refuses an import of the settings module, an attribute `settings` or
  `run_setting`, and a setting's variable name as a string. The bare setting name is not checked:
  `"report"` also names the board's output directory (`board_citations.REPORT_DIR`).
- **Documentation lines**: `SettingDef.doc`, rendered by `settings.documentation_rows()` as
  `SKILL.md` table rows (setting and table, values, default, variable, what it does); M6-01
  copies and tests them.
- **Test isolation**: the autouse fixture `isolated_settings` (conftest) patches
  `settings.default_context` to an empty sandbox, clears `IRR_REPORT`, points `XDG_CONFIG_HOME`
  and `APPDATA` into the sandbox (for subprocess tests) and wraps `read_settings_file` with an
  assertion that the path is under pytest's base temporary directory. Subprocess tests run with
  `cwd=` a temporary directory, and a test checks every `sys.executable` subprocess call of the
  test suite for it (review: the demo test read the checkout's `irr.toml`).

## Outcome

`irr_common/settings.py` (stdlib only) holds the setting table (`report`: `agent`, `noted`,
`strict`; `IRR_REPORT`), the file lookup, validation and resolution with sources;
`board.py init --report` records `Board.settings` (value and source), `board.py show` prints
it, later scripts read it through `board_store.run_setting`, and `doctor.py` shows
`settings:report` and the files looked for. Docs: `docs/ARCHITECTURE.md` (Settings, code layout,
inventory), `docs/dev/DEV-SETUP.md` (test isolation). Deviations: the rule-module guard checks the
variable name, not the bare setting name (`"report"` also names `report/`); doctor ids are
`settings:<name>`.

## Follow-ups

- The rule-module guard is static (imports, attribute names, variable names): a dynamic
  `getattr(board, "settings")` would pass it. The behavioural test (`rank` and `verdict` equal
  under every report mode) covers the board's own commands; extend it when a setting is added.
