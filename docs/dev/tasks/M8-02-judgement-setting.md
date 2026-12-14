# M8-02: The `judgement` setting

- Status: ready
- Tags: none
- Depends on: M8-00 (ADR-0035, published with this spec)
- Read first: ADR-0035 section 1, ADR-0027 section 7, `docs/ARCHITECTURE.md` ("Cross-cutting concerns": Settings),
  `skills/is-it-really-real/scripts/irr_common/settings.py`, `irr_common/board_model.py` (`RecordedSetting`,
  `SETTING_SOURCE_RE`, `pre_settings_defaults`), `irr_common/board_store.py` (`run_setting`, `InitRecord`),
  `board.py` (`cmd_init`, `settings_lines`), `doctor.py` (`check_settings`), `tests/test_settings.py`

## Goal

A run records which judgement mode it uses, `strict` or `open` (ADR-0035 section 1), the same way it records its
report mode. The default is `open`. A conflict with the report setting is never resolved silently: `doctor.py`
shows it, and `board.py init` refuses it unless the run itself chose `open`, in which case the report becomes
`agent` and `init` says what it overrode. Runs written before this setting keep their behaviour (`strict`). This
task only records the value; the report (M8-03) and the procedure (M8-04) use it.

## Deliverables

- `irr_common/settings.py`: a second row of `SETTINGS`; the conflict rule; `SettingDef.before`.
- `irr_common/board_model.py`: the new source forms in `SETTING_SOURCE_RE`; a board or init record without a
  `judgement` entry loads with the "before" value.
- `board.py`: `init --judgement`, the conflict handling, the override line; `show` prints the setting (through
  `settings_lines`, unchanged in shape).
- `doctor.py`: `settings:judgement`, and a warning check `settings conflict` when the two settings conflict.
- `SKILL.md`: the settings table gets the row from `documentation_rows()` (the table's test keeps it in step);
  nothing else in `SKILL.md` (M8-04 writes the procedure).
- `docs/ARCHITECTURE.md` ("Settings"): the second setting, the conflict rule, the "before" value.
- Tests: `tests/test_settings.py`, `tests/test_board_cli_basic.py`,
  `tests/test_doctor.py`.

## Interface

**The setting** (`settings.SETTINGS`, after `report`):

```python
SettingDef(
    name="judgement",
    allowed=("strict", "open"),
    default="open",
    env="IRR_JUDGEMENT",
    before="strict",
    doc=(
        "Which verdict is the answer: `open` (the agent states its own verdict, with the rules' verdict "
        "shown beside it; needs `report` `agent`) or `strict` (the board's verdict, as in v0.1.0). "
        "Asked at the start when nothing sets it."
    ),
)
```

`SettingDef` gains `before: str | None = None`: the value recorded for a board written before the setting existed
(None: the default). `report` keeps `None`.

**Loading older boards.** `pre_settings_defaults()` records each setting's `before` value (else its default) with
source `default (board written before settings)`. A board, or a `board/init.json` record, that has settings but no
entry for a setting fills it the same way with source `default (board written before <name>)`
(`default (board written before judgement)`). Both `board.json` and `board/init.json` are filled by the same
function, so `report.py`'s comparison of the two (B-226) still holds for such runs.

**The conflict rule** (`settings.judgement_conflict(resolution, run_values) -> str | None`, and
`settings.apply_judgement(resolution, run_values) -> Resolution`), applied by `board.py init` after
`resolve_settings`:

| judgement | report | Result |
|---|---|---|
| `strict` | any | unchanged |
| `open` | `agent` | unchanged |
| `open` given by the run (`--judgement open`) | `noted` or `strict` from a source other than the run | report recorded as `agent`, source `run (judgement open)`; `init` prints `setting: report agent (judgement open overrides report <value> from <shown source>)` |
| `open` given by the run | `noted` or `strict` given by the run | exit 2: `--judgement open needs --report agent; --report <value> was given too` |
| `open` not given by the run | `noted` or `strict` | exit 2, nothing written: `judgement open (<shown source>) conflicts with report <value> (<shown source>): the open judgement needs report agent. Ask the person, then pass --judgement open (the report becomes agent) or --judgement strict` |

`SETTING_SOURCE_RE` accepts `run (judgement open)` and `default (board written before <name>)` for a setting name
of `SETTINGS`.

**`board.py init`:** `--judgement {strict,open}`, help in the form of `--report`'s (sources in order, recorded with
its source, "chooses which verdict is the answer, never a rule, gate or the board's verdict"). The module
docstring's `init` line names both settings.

**`doctor.py`:** `settings:judgement` (`judgement: open (default)`), as for `report`. When the settings a new run
would record conflict (the last row of the table), one more check `settings conflict`, not required, status
`WARN`, detail `judgement open (<source>) and report <value> (<source>) conflict: the agent asks which to use`.
It is not a failed check: `init` with `--judgement` settles it.

## Acceptance criteria

1. `resolve_settings` gives `judgement open (default)` with nothing set, and each source in order (run, variable,
   project file, user file) as for `report`; an invalid value in any source is exit 2 naming it.
2. `init` without any source records `judgement open (default)` and `report agent (default)`; `board.py show` and
   `board/init.json` hold both.
3. Each row of the conflict table: the recorded values and sources, the printed override line, and the two exits 2
   with nothing written (no run directory created).
4. A board written before settings loads with `report agent` and `judgement strict`, both with source
   `default (board written before settings)`; a board of v0.1.0 (settings with `report` only, a fixture written
   by today's code) loads with `judgement strict`, source `default (board written before judgement)`;
   `report.py` accepts such a run (its `board.json` and `board/init.json` compare equal).
5. `doctor.py` prints `settings:judgement` and, for a conflicting environment, the `settings conflict` warning;
   without a conflict, no such line; the exit code is unchanged by the warning.
6. `SKILL.md`'s settings table equals `documentation_rows()` (the existing test).
7. No module that `board_rules`, `board_gates`, `board_check` or `gates/` loads reads a setting (the existing test
   of ADR-0027 section 7 passes unchanged).

## Out of scope

- What the open mode does (M8-03 report, M8-04 procedure).
- Asking the person (an agent's step, M8-04).
- `[claims]` settings (milestone M9).

## Decisions

## Outcome

## Follow-ups
