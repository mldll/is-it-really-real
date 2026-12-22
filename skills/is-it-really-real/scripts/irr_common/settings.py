"""The skill's user settings: the table, the files, and how a value is chosen (ADR-0027 section 7).

A setting chooses presentation or procedure: the report mode (`report`) and which verdict is the
answer (`judgement`, ADR-0035 section 1). Its value comes from the
first source that sets it: the run's own choice (`board.py init --report`), the setting's
environment variable for the run's mode (`SettingDef.env_for`), the project file `irr.toml` in
the working directory, the user file
(`$XDG_CONFIG_HOME/is-it-really-real/config.toml`, else `~/.config/...`; on Windows
`%APPDATA%\\is-it-really-real\\config.toml`), else the default. `board.py init` records the
result in the board; later scripts read the run's values, never these sources again. A run reads
the table and the variables of its own mode only: `[media]` and `IRR_*` for a media run,
`[claims]` and `IRR_CLAIMS_*` for a claims run (ADR-0036 section 7, M9-08). The open
judgement needs report `agent`: `judgement_conflict` and `apply_judgement` settle the two
(never silently: a conflict the run did not settle is refused).

What a setting does not do: no setting changes a cap, gate, tag, threshold or verdict
(`docs/EVIDENCE-RULES.md` is the only source of rules), and the files hold no secrets (API keys
stay environment variables; a key named like one is refused).

Standard library only (and `irr_common.cli` for its errors), so any script can load it.
"""

import os
import re
import sys
import tomllib
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from irr_common.cli import BadInputError

APP_DIR = "is-it-really-real"
PROJECT_FILE = "irr.toml"
USER_FILE = "config.toml"
MAX_FILE_BYTES = 64 * 1024
TABLES = ("media", "claims")
DEFAULT_SOURCE = "default"
RUN_SOURCE = "run"
PRE_SETTINGS_SOURCE = "default (board written before settings)"
# The report's source when the run's own `--judgement open` overrode it (ADR-0035 section 1).
JUDGEMENT_OVERRIDE_SOURCE = "run (judgement open)"
_ENV_HINT = "IRR_GOOGLE_VISION_API_KEY"
SECRET_HINT = f"API keys stay environment variables (e.g. {_ENV_HINT}), never in a settings file"
# `*_key` (also `-key`, `apikey`), `*token*`, `*secret*`, `*password*`: names of secrets.
_SECRET_NAME_RE = re.compile(r"(?:^|[_-])key$|apikey|token|secret|password", re.IGNORECASE)
_VALUE_SHOWN_MAX = 40
# Tables and arrays below the document (`[media]` is 1, `report = "agent"` in it adds none). A
# real file uses 1-3; the limit is checked after parsing, so it is the same on every Python
# (whether tomllib parses thousands of dotted keys without RecursionError differs by version).
MAX_SETTINGS_DEPTH = 32

SourceKind = Literal["run", "env", "project", "user", "default"]


@dataclass(frozen=True)
class SettingDef:
    """One user setting: its name (the key in the file's tables), the allowed values, the
    default, its environment variable per mode (`env` for media runs, `claims_env` for claims
    runs) and the documentation line `SKILL.md` copies.

    `before` is the value a board written before the setting existed is read with (None: the
    default), so an older run keeps its behaviour."""

    name: str
    allowed: tuple[str, ...]
    default: str
    env: str
    claims_env: str
    doc: str
    before: str | None = None

    def env_for(self, mode: str) -> str:
        """The environment variable a run of `mode` (`media` or `claims`) reads."""
        return self.claims_env if mode == "claims" else self.env

    @property
    def before_value(self) -> str:
        """The value of a board written before this setting existed."""
        return self.default if self.before is None else self.before


SETTINGS: tuple[SettingDef, ...] = (
    SettingDef(
        name="report",
        allowed=("agent", "noted", "strict"),
        default="agent",
        env="IRR_REPORT",
        claims_env="IRR_CLAIMS_REPORT",
        doc=(
            "How `report.md` is written: `agent` (the agent's own text under the board's fixed "
            "header, with the template sections as an appendix), `noted` (the template report "
            "with a short agent's note), `strict` (the template report only: every sentence "
            "from a fixed template, the board, the verdict or a cited file)."
        ),
    ),
    SettingDef(
        name="judgement",
        allowed=("strict", "open"),
        default="open",
        env="IRR_JUDGEMENT",
        claims_env="IRR_CLAIMS_JUDGEMENT",
        before="strict",
        doc=(
            "Which verdict is the answer: `open` (the agent states its own verdict, with the "
            "rules' verdict shown beside it; needs `report` `agent`) or `strict` (the board's "
            "verdict, as in v0.1.0). Asked at the start when nothing sets it."
        ),
    ),
)
SETTINGS_BY_NAME: dict[str, SettingDef] = {s.name: s for s in SETTINGS}
# The `[claims]` rows of `SKILL.md`'s table: the same setting, read for a claims run.
CLAIMS_DOC = "The same as `{name}` (`[media]`), for a run that checks a text (claims mode)."


@dataclass(frozen=True)
class SettingsContext:
    """Where the sources are looked up: environment, home and working directory, platform.

    Injected so tests never read the developer's own files (`tests/conftest.py`)."""

    environ: Mapping[str, str]
    home: Path | None  # None when the process has no home directory
    cwd: Path
    platform: str


def default_context() -> SettingsContext:
    """The process's own environment, home, working directory and platform."""
    try:
        home: Path | None = Path.home()
    except RuntimeError:  # no HOME, no USERPROFILE and no password entry
        home = None
    return SettingsContext(environ=os.environ, home=home, cwd=Path.cwd(), platform=sys.platform)


@dataclass(frozen=True)
class Resolved:
    """A setting's value and the source it came from (`run`, `env:<NAME>`, `project:<path>`,
    `user:<path>`, `default`)."""

    value: str
    source: str


@dataclass(frozen=True)
class FileStatus:
    """A settings file that was looked for: its kind, its shown path, and whether it exists."""

    kind: Literal["project", "user"]
    shown: str
    found: bool


@dataclass(frozen=True)
class Resolution:
    """Every setting's value with its source, and the files looked for in order."""

    values: dict[str, Resolved]
    files: tuple[FileStatus, ...]


class SettingsError(BadInputError):
    """A settings source is invalid (exit 2); the message names the file or variable, the key
    and the allowed values. Nothing falls back to a default on such an error."""


def project_file(ctx: SettingsContext) -> Path:
    """`irr.toml` in the working directory; parent directories are not searched."""
    return ctx.cwd / PROJECT_FILE


def _user_base(ctx: SettingsContext) -> tuple[Path, str] | None:
    """The directory holding the user's `is-it-really-real/` folder, and how it is shown."""
    if ctx.platform == "win32":
        appdata = ctx.environ.get("APPDATA", "")
        if appdata:
            return Path(appdata), "%APPDATA%"
        return (ctx.home / "AppData" / "Roaming", "") if ctx.home is not None else None
    xdg = ctx.environ.get("XDG_CONFIG_HOME", "")
    if xdg and Path(xdg).is_absolute():
        return Path(xdg), "$XDG_CONFIG_HOME"
    return (ctx.home / ".config", "") if ctx.home is not None else None


def user_file(ctx: SettingsContext) -> Path | None:
    """The user file: `%APPDATA%` on Windows, else `$XDG_CONFIG_HOME` when it is an absolute
    path (XDG Base Directory), else `~/.config`; None without any of them (no home)."""
    base = _user_base(ctx)
    return None if base is None else base[0] / APP_DIR / USER_FILE


def shown_path(path: Path, ctx: SettingsContext, kind: Literal["project", "user"]) -> str:
    """`path` as sources and messages show it, never as an absolute path when avoidable: the
    project file relative to the working directory; the user file under `~/`, else under
    `$XDG_CONFIG_HOME/` or `%APPDATA%/` (the variable's name, not its value); else as given."""
    bases: list[tuple[Path, str]] = []
    if kind == "project":
        bases.append((ctx.cwd, ""))
    else:
        if ctx.home is not None:
            bases.append((ctx.home, "~/"))
        user = _user_base(ctx)
        if user is not None and user[1]:
            bases.append((user[0], f"{user[1]}/"))
    for base, prefix in bases:
        try:
            return prefix + path.relative_to(base).as_posix()
        except ValueError:
            continue
    return path.as_posix()


def candidate_files(ctx: SettingsContext) -> tuple[tuple[Literal["project", "user"], Path], ...]:
    """The settings files in the order they are consulted (project before user)."""
    user = user_file(ctx)
    project: tuple[Literal["project", "user"], Path] = ("project", project_file(ctx))
    return (project,) if user is None else (project, ("user", user))


def _read_bytes(path: Path, limit: int) -> bytes:
    with path.open("rb") as handle:
        return handle.read(limit + 1)


def read_settings_file(path: Path, shown: str) -> tuple[dict[str, object], str] | None:
    """Read and parse one settings file: the document and its text; None when it does not exist.

    Raises SettingsError (exit 2) when it is not a regular file, cannot be read (permissions),
    is over 64 KiB, is not UTF-8, is not valid TOML or nests tables and arrays more than
    MAX_SETTINGS_DEPTH levels deep. The content is not validated here.
    """
    try:
        if not path.exists():
            if path.is_symlink():
                raise SettingsError(f"settings file {shown}: a link that leads nowhere")
            return None
        if not path.is_file():
            raise SettingsError(f"settings file {shown}: not a regular file")
        data = _read_bytes(path, MAX_FILE_BYTES)
    except OSError as err:
        raise SettingsError(
            f"settings file {shown}: cannot read: {err.strerror or err}",
            hint="make the file readable, or remove it",
        ) from err
    if len(data) > MAX_FILE_BYTES:
        raise SettingsError(f"settings file {shown}: larger than {MAX_FILE_BYTES // 1024} KiB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise SettingsError(f"settings file {shown}: not UTF-8 text") from err
    try:
        doc = tomllib.loads(text)
    except RecursionError as err:  # nested far deeper than the limit (interpreter-dependent)
        raise _too_deep(shown) from err
    except tomllib.TOMLDecodeError as err:
        raise SettingsError(
            f"settings file {shown}: not valid TOML: {err}",
            hint='write tables and keys as in `[media]` then `report = "agent"`',
        ) from err
    except ValueError as err:  # an integer over Python's digit limit (int_max_str_digits)
        raise SettingsError(f"settings file {shown}: a value is too large") from err
    if nesting_depth(doc) > MAX_SETTINGS_DEPTH:
        raise _too_deep(shown)
    return doc, text


def _too_deep(shown: str) -> SettingsError:
    """The refusal of a file nested deeper than MAX_SETTINGS_DEPTH, the same on both paths."""
    return SettingsError(
        f"settings file {shown}: nested too deeply (more than {MAX_SETTINGS_DEPTH} levels)"
    )


def nesting_depth(doc: Mapping[str, object]) -> int:
    """How many tables and arrays lie below the document at its deepest point.

    `{"media": {"report": "agent"}}` is 1. Iterative, so a parsed document of any depth is
    measured without exhausting the stack. Says nothing about whether the content is valid.
    """
    deepest = 0
    stack: list[tuple[object, int]] = [(value, 1) for value in doc.values()]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict):
            children: list[object] = list(node.values())
        elif isinstance(node, list):
            children = list(node)
        else:
            continue
        deepest = max(deepest, depth)
        stack.extend((child, depth + 1) for child in children)
    return deepest


def _key_parts(text: str) -> list[str]:
    """A TOML key as written (`a."b".c`), split at dots and unquoted; a best-effort reading for
    naming a line, linear in the length of `text` (no regular expression backtracking)."""
    return [part.strip().strip("\"'").strip() for part in text.split(".")]


def _line_of_key(text_lines: list[str], key: str) -> str:
    """`, line N` for the first line assigning `key` (as the last part of its key), else ""."""
    for number, line in enumerate(text_lines, start=1):
        head, sep, _ = line.partition("=")
        if sep and not head.lstrip().startswith(("[", "#")) and _key_parts(head)[-1:] == [key]:
            return f", line {number}"
    return ""


def _line_of_table(text_lines: list[str], key: str) -> str:
    """`, line N` for the first line opening table `key` (`[key]`, `[key.x]`, `[[key.x]]`) or
    assigning a top-level key starting with `key`, else ""."""
    for number, line in enumerate(text_lines, start=1):
        stripped = line.strip()
        if stripped.startswith("["):
            name = stripped.strip("[").partition("]")[0]
        else:
            head, sep, _ = stripped.partition("=")
            if not sep or stripped.startswith("#"):
                continue
            name = head
        if _key_parts(name)[:1] == [key]:
            return f", line {number}"
    return ""


def _secret_keys(doc: dict[str, object]) -> list[str]:
    """Dotted paths of every key named like a secret, in tables and in arrays of tables.

    Iterative, so a deeply nested file cannot exhaust the stack."""
    found: list[str] = []
    stack: list[tuple[object, str]] = [(doc, "")]
    while stack:
        node, prefix = stack.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                dotted = f"{prefix}{key}"
                if _SECRET_NAME_RE.search(str(key)):
                    found.append(dotted)
                stack.append((value, f"{dotted}."))
        elif isinstance(node, list):
            stack.extend((item, prefix) for item in node)
    return sorted(found)


def shown_key(key: str) -> str:
    """A key from the file as messages show it: no control or format characters, bounded."""
    text = "".join(ch for ch in key if unicodedata.category(ch)[0] != "C")
    return text if len(text) <= _VALUE_SHOWN_MAX else text[: _VALUE_SHOWN_MAX - 3] + "..."


def _shown_value(value: object) -> str:
    try:
        text = repr(value)
    except ValueError:  # an integer over Python's digit limit
        return "(a number too long to show)"
    return text if len(text) <= _VALUE_SHOWN_MAX else text[: _VALUE_SHOWN_MAX - 3] + "..."


def validate_settings_doc(
    doc: dict[str, object], shown: str, text: str
) -> dict[str, dict[str, str]]:
    """Check a parsed settings file and return its values by table, then by setting name.

    Raises SettingsError (exit 2) for a key named like a secret (anywhere), a table other than
    `[media]` or `[claims]`, a key outside a table, an unknown key in either table, or a value
    outside the allowed set. Both tables are checked whatever the run's mode, so a typo is never
    silently ignored; a run uses the values of its own mode's table only. `text` is the file's
    text, used only to name the line.
    """
    lines = text.splitlines()
    secrets = _secret_keys(doc)
    if secrets:
        key = secrets[0]
        raise SettingsError(
            f"settings file {shown}{_line_of_key(lines, key.rsplit('.', 1)[-1])}: "
            f"key {shown_key(key)} looks like a secret",
            hint=SECRET_HINT,
        )
    tables = ", ".join(f"[{t}]" for t in TABLES)
    known = ", ".join(s.name for s in SETTINGS)
    values: dict[str, dict[str, str]] = {table: {} for table in TABLES}
    for key in sorted(doc):
        node = doc[key]
        where = f"settings file {shown}{_line_of_table(lines, key)}"
        if key not in TABLES:
            kind = "table" if isinstance(node, dict) else "key"
            raise SettingsError(
                f"{where}: unknown {kind} {shown_key(key)}; allowed tables: {tables}",
                hint='settings go in a table, for example `[media]` then `report = "agent"`',
            )
        if not isinstance(node, dict):
            raise SettingsError(f"{where}: {key} must be a table ([{key}]); allowed: {tables}")
        for name in sorted(node):
            value = node[name]
            at = f"settings file {shown}{_line_of_key(lines, name)}"
            setting = SETTINGS_BY_NAME.get(name)
            if setting is None:
                raise SettingsError(
                    f"{at}: unknown key {key}.{shown_key(name)}; allowed keys in [{key}]: {known}"
                )
            if not isinstance(value, str) or value not in setting.allowed:
                raise SettingsError(
                    f"{at}: {key}.{name} = {_shown_value(value)} is not allowed; "
                    f"allowed values: {', '.join(setting.allowed)}"
                )
            values[key][name] = value
    return values


def _load_file(path: Path, shown: str) -> dict[str, dict[str, str]] | None:
    read = read_settings_file(path, shown)
    return None if read is None else validate_settings_doc(read[0], shown, read[1])


def _env_value(name: str, setting: SettingDef, environ: Mapping[str, str]) -> str | None:
    """The value of variable `name` for `setting`; None when it is unset or empty (an empty
    variable is unset)."""
    value = environ.get(name)
    if value is None or value == "":
        return None
    if value not in setting.allowed:
        raise SettingsError(
            f"environment variable {name}={_shown_value(value)} is not an allowed value "
            f"of {setting.name}; allowed values: {', '.join(setting.allowed)}",
            hint=f"set {name} to one of the allowed values, or unset it",
        )
    return value


def resolve_settings(
    mode: str, run_values: Mapping[str, str | None], ctx: SettingsContext
) -> Resolution:
    """Resolve every setting for a board of `mode`: first found of run, environment, project
    file, user file, default.

    Every source of the mode is read and validated, also below the one that wins, so a typo in
    any of them is an error (SettingsError, exit 2) and never silently ignored (the files whole;
    the other mode's variables are not read). `run_values` holds the run's
    own choices (None: not given). The result says where each value came from; it does not say
    the value suits the item being checked.
    """
    files: list[FileStatus] = []
    file_values: list[tuple[str, dict[str, str]]] = []
    for kind, path in candidate_files(ctx):
        shown = shown_path(path, ctx, kind)
        loaded = _load_file(path, shown)
        files.append(FileStatus(kind=kind, shown=shown, found=loaded is not None))
        if loaded is not None:
            file_values.append((f"{kind}:{shown}", loaded[mode]))
    values: dict[str, Resolved] = {}
    for setting in SETTINGS:
        variable = setting.env_for(mode)
        env = _env_value(variable, setting, ctx.environ)
        run = run_values.get(setting.name)
        if run is not None and run not in setting.allowed:
            raise SettingsError(
                f"--{setting.name} {_shown_value(run)} is not allowed; "
                f"allowed values: {', '.join(setting.allowed)}"
            )
        if run is not None:
            values[setting.name] = Resolved(run, RUN_SOURCE)
        elif env is not None:
            values[setting.name] = Resolved(env, f"env:{variable}")
        else:
            from_file = next(
                (
                    Resolved(found[setting.name], source)
                    for source, found in file_values
                    if setting.name in found
                ),
                None,
            )
            values[setting.name] = from_file or Resolved(setting.default, DEFAULT_SOURCE)
    return Resolution(values=values, files=tuple(files))


def before_source(name: str) -> str:
    """The source recorded for setting `name` on a board that has settings but was written
    before `name` existed: `default (board written before judgement)`."""
    return f"default (board written before {name})"


def _conflict(resolution: Resolution) -> tuple[Resolved, Resolved] | None:
    """The judgement and the report when they conflict (`open` with `noted` or `strict`)."""
    judgement = resolution.values["judgement"]
    report = resolution.values["report"]
    if judgement.value == "open" and report.value != "agent":
        return judgement, report
    return None


def judgement_conflict(resolution: Resolution, run_values: Mapping[str, str | None]) -> str | None:
    """The refusal of a conflict the run did not settle (exit 2 for `board.py init`), else None.

    The open judgement needs report `agent` (ADR-0035 section 1). `--judgement open` with
    `--report noted` or `strict` is refused; `open` from any other source with such a report
    is refused too, naming both settings and their sources. `--judgement open` with a report
    from elsewhere is no conflict: `apply_judgement` records the report as `agent`. None says
    the run may be recorded; it says nothing about which judgement suits the item.
    """
    pair = _conflict(resolution)
    if pair is None:
        return None
    judgement, report = pair
    if run_values.get("judgement") == "open":
        if run_values.get("report") is None:
            return None
        return f"--judgement open needs --report agent; --report {report.value} was given too"
    return (
        f"judgement open ({shown_source(judgement.source)}) conflicts with report "
        f"{report.value} ({shown_source(report.source)}): the open judgement needs report "
        "agent. Ask the person, then pass --judgement open (the report becomes agent) or "
        "--judgement strict"
    )


def conflict_warning(resolution: Resolution) -> str | None:
    """`doctor.py`'s warning when a new run would record conflicting settings, else None: the
    agent asks the person which to use before `board.py init`."""
    pair = _conflict(resolution)
    if pair is None:
        return None
    judgement, report = pair
    return (
        f"judgement open ({shown_source(judgement.source)}) and report {report.value} "
        f"({shown_source(report.source)}) conflict: the agent asks which to use"
    )


def apply_judgement(resolution: Resolution, run_values: Mapping[str, str | None]) -> Resolution:
    """The resolution to record: with the run's own `--judgement open` and a report of `noted`
    or `strict` from another source, the report becomes `agent` with source
    `run (judgement open)`; otherwise unchanged. Call `judgement_conflict` first: a conflict it
    refuses is returned unchanged here."""
    pair = _conflict(resolution)
    if (
        pair is None
        or run_values.get("judgement") != "open"
        or run_values.get("report") is not None
    ):
        return resolution
    values = {**resolution.values, "report": Resolved("agent", JUDGEMENT_OVERRIDE_SOURCE)}
    return Resolution(values=values, files=resolution.files)


def override_line(before: Resolution, after: Resolution) -> str | None:
    """The line `board.py init` prints when `apply_judgement` changed the report, else None:
    `setting: report agent (judgement open overrides report noted from IRR_REPORT)`."""
    old = before.values["report"]
    if after.values["report"] == old:
        return None
    return (
        f"setting: report {after.values['report'].value} (judgement open overrides report "
        f"{old.value} from {shown_source(old.source)})"
    )


def shown_source(source: str) -> str:
    """A recorded source as `doctor.py` prints it: `IRR_REPORT`, a file path, `default`."""
    for prefix in ("env:", "project:", "user:"):
        if source.startswith(prefix):
            return source.removeprefix(prefix)
    return source


def documentation_rows() -> list[str]:
    """The Markdown table rows of the settings for `SKILL.md` (copied there by M6-01): setting
    and table, allowed values, default, environment variable, what it does; the `[media]` rows,
    then the `[claims]` rows. The header is not included."""
    rows: list[str] = []
    for table in TABLES:
        for s in SETTINGS:
            allowed = ", ".join(f"`{v}`" for v in s.allowed)
            doc = s.doc if table == "media" else CLAIMS_DOC.format(name=s.name)
            rows.append(
                f"| `{s.name}` (`[{table}]`) | {allowed} | `{s.default}` | "
                f"`{s.env_for(table)}` | {doc} |"
            )
    return rows
