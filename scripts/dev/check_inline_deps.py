"""Check that each skill script's PEP 723 header matches its imports and pyproject.toml.

Users run the skill scripts with `uv run`, which installs only what the script's PEP 723 header
lists; development and tests use `pyproject.toml`. This check keeps the two from drifting. It
checks that `pyproject.toml` `[project].requires-python` is exactly `==3.14.*` (the one Python
version the skill runs and is tested on, ADR-0037), and for every `*.py` directly in the skill's
`scripts/` directory that:

1. exactly one PEP 723 `script` block exists and is valid TOML;
2. `requires-python` is exactly `==3.14.*`;
3. every third-party top-level import of the script, and of the local modules (`irr_common`)
   it imports, transitively, maps to a dependency listed in the header;
4. every header dependency is listed in `pyproject.toml` `[project].dependencies`.

Output: one line per problem (`<script>: <problem>`, or `pyproject.toml: <problem>`) and exit 1,
or one summary line and exit 0.

Meaning: exit 0 says every imported distribution is declared by name; it does not compare
version ranges, and it cannot see imports done dynamically (`importlib`, `__import__`). It is
conservative: every import statement counts, including those inside functions, under
`if TYPE_CHECKING:` and in `try/except ImportError` blocks. Every module or package directly
in the scripts directory counts as local (checked before the stdlib list, as at runtime); a
namespace package (a directory without `__init__.py`) is not recognised and would be reported
as third-party.

Example:
    uv run python scripts/dev/check_inline_deps.py
"""

import argparse
import ast
import re
import sys
import tomllib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCRIPTS_DIR = REPO_ROOT / "skills" / "is-it-really-real" / "scripts"
DEFAULT_PYPROJECT = REPO_ROOT / "pyproject.toml"

# The same string in every header and in pyproject.toml (ADR-0037).
REQUIRED_PYTHON = "==3.14.*"

# Import names whose distribution name differs from `name.replace("_", "-")`, or that are
# listed to document the distribution chosen. The only place this mapping lives.
IMPORT_TO_DISTRIBUTION = {
    "PIL": "pillow",
    "cv2": "opencv-python-headless",
    "yaml": "pyyaml",
    "imagehash": "imagehash",
    "c2pa": "c2pa-python",
}

# Reference regex from PEP 723 ("Reference Implementation").
PEP723_RE = re.compile(r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$")
# PEP 508 distribution name at the start of a requirement string.
REQUIREMENT_NAME_RE = re.compile(r"^\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")


class CheckError(Exception):
    """A problem that stops checking one script (the message names the problem)."""


@dataclass(frozen=True)
class ThirdPartyImport:
    """A third-party import found in a script or in a local module it imports."""

    name: str
    via: Path | None  # local module the import was found in; None for the script itself


def normalize(name: str) -> str:
    """PEP 503 normalised distribution name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def distribution_for(import_name: str) -> str:
    """Distribution expected to provide a top-level import name (not normalised)."""
    return IMPORT_TO_DISTRIBUTION.get(import_name, import_name.replace("_", "-"))


def requirement_name(requirement: str) -> str | None:
    """Distribution name of a PEP 508 requirement string, or None if it has none."""
    match = REQUIREMENT_NAME_RE.match(requirement)
    return match.group(1) if match else None


def read_script_block(source: str) -> dict[str, object]:
    """Parse the PEP 723 `script` block of a source file.

    Raises CheckError when the block is missing, repeated, or not valid TOML.
    """
    matches = [m for m in PEP723_RE.finditer(source) if m.group("type") == "script"]
    if not matches:
        raise CheckError("no PEP 723 'script' block")
    if len(matches) > 1:
        raise CheckError("more than one PEP 723 'script' block")
    content = "".join(
        line[2:] if line.startswith("# ") else line[1:]
        for line in matches[0].group("content").splitlines(keepends=True)
    )
    try:
        return tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise CheckError(f"PEP 723 block is not valid TOML ({exc})") from exc


def parse_module(path: Path, label: str) -> ast.Module:
    """Parse a Python file; raises CheckError naming `label` when it cannot be read or parsed."""
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        raise CheckError(f"cannot parse {label} ({exc})") from exc


class ImportGraph:
    """Resolves imports of files under the scripts directory into local files and names."""

    def __init__(self, scripts_dir: Path) -> None:
        self.scripts_dir = scripts_dir

    def module_file(self, dotted: str) -> Path | None:
        """File that defines a local module (`a.b` -> `a/b.py` or `a/b/__init__.py`)."""
        base = self.scripts_dir.joinpath(*dotted.split("."))
        for candidate in (base.with_suffix(".py"), base / "__init__.py"):
            if candidate.is_file():
                return candidate
        return None

    def is_local(self, top_level: str) -> bool:
        # Checked before the stdlib list: a local `json.py` shadows `json` at runtime too.
        return self.module_file(top_level) is not None

    def package_of(self, path: Path) -> list[str]:
        """Package parts that relative imports in `path` are resolved against."""
        # `a/b.py` and `a/__init__.py` both resolve relative imports against package `a`.
        return list(path.relative_to(self.scripts_dir).parts[:-1])

    def local_files(self, dotted: str, names: Sequence[str] = ()) -> Iterator[Path]:
        """Files Python executes when importing `dotted` (each package on the way) and,
        for `from dotted import name`, any `name` that is itself a submodule."""
        parts = dotted.split(".")
        for i in range(1, len(parts) + 1):
            found = self.module_file(".".join(parts[:i]))
            if found is not None:
                yield found
        for name in names:
            found = self.module_file(f"{dotted}.{name}")
            if found is not None:
                yield found

    def imports_of(self, path: Path, tree: ast.Module) -> tuple[list[str], list[Path]]:
        """Third-party top-level names and local files imported by one parsed file."""
        third_party: list[str] = []
        local: list[Path] = []

        def consider(dotted: str, names: Sequence[str] = ()) -> None:
            top = dotted.split(".")[0]
            if self.is_local(top):
                local.extend(self.local_files(dotted, names))
            elif top not in sys.stdlib_module_names:
                third_party.append(top)

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    consider(alias.name)
            elif isinstance(node, ast.ImportFrom):
                names = [alias.name for alias in node.names]
                if node.level == 0:
                    consider(node.module or "", names)
                    continue
                package = self.package_of(path)
                if node.level > len(package):
                    continue  # relative import outside a package: Python rejects it anyway
                base = package[: len(package) - (node.level - 1)]
                dotted = ".".join([*base, *([node.module] if node.module else [])])
                local.extend(self.local_files(dotted, names))
        return third_party, local

    def third_party_imports(self, script: Path, tree: ast.Module) -> list[ThirdPartyImport]:
        """Third-party imports of a script and of local modules it imports, transitively,
        in a stable order (script first, then local modules breadth-first)."""
        found: list[ThirdPartyImport] = []
        seen: set[Path] = {script}
        queue: list[tuple[Path, ast.Module, Path | None]] = [(script, tree, None)]
        while queue:
            path, module, via = queue.pop(0)
            names, local = self.imports_of(path, module)
            found.extend(ThirdPartyImport(name, via) for name in names)
            for child in local:
                if child not in seen:
                    seen.add(child)
                    label = child.relative_to(self.scripts_dir).as_posix()
                    queue.append((child, parse_module(child, label), child))
        return found


def check_script(script: Path, graph: ImportGraph, project_deps: set[str]) -> list[str]:
    """Problems found in one script, without the script-name prefix."""
    tree = parse_module(script, script.name)
    block = read_script_block(script.read_text(encoding="utf-8"))
    problems: list[str] = []

    python = python_problem(block.get("requires-python"))
    if python is not None:
        problems.append(python)

    raw_deps = block.get("dependencies", [])
    if not isinstance(raw_deps, list) or not all(isinstance(d, str) for d in raw_deps):
        return [*problems, "PEP 723 'dependencies' is not a list of strings"]
    header_deps: dict[str, str] = {}
    for requirement in raw_deps:
        name = requirement_name(requirement)
        if name is None:
            problems.append(f"header dependency {requirement!r} has no distribution name")
            continue
        header_deps[normalize(name)] = requirement

    reported: set[str] = set()
    for imported in graph.third_party_imports(script, tree):
        dist = distribution_for(imported.name)
        if normalize(dist) in header_deps or normalize(dist) in reported:
            continue
        reported.add(normalize(dist))
        via = ""
        if imported.via is not None:
            via = f" via {imported.via.relative_to(graph.scripts_dir).as_posix()}"
        problems.append(
            f"imports {imported.name!r}{via} (distribution {dist!r}), missing from its header"
        )

    for name, requirement in header_deps.items():
        if name not in project_deps:
            problems.append(
                f"header dependency {requirement!r} is not in pyproject.toml [project].dependencies"
            )
    return problems


def python_problem(python: object) -> str | None:
    """The problem with a `requires-python` value, or None when it is exactly REQUIRED_PYTHON."""
    if python is None:
        return f"requires-python is missing, expected {REQUIRED_PYTHON!r}"
    if python != REQUIRED_PYTHON:
        return f"requires-python is {python!r}, expected {REQUIRED_PYTHON!r}"
    return None


def load_project(pyproject: Path) -> tuple[set[str], str | None]:
    """Normalised names of `[project].dependencies`, and the problem with its `requires-python`
    (None when it is the required pin); raises CheckError when unreadable."""
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise CheckError(f"cannot read {pyproject} ({exc})") from exc
    project = data.get("project", {})
    if not isinstance(project, dict):
        project = {}
    deps = project.get("dependencies", [])
    if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
        raise CheckError(f"{pyproject}: [project].dependencies is not a list of strings")
    names = (requirement_name(d) for d in deps)
    return {normalize(n) for n in names if n is not None}, python_problem(
        project.get("requires-python")
    )


def check(scripts_dir: Path, pyproject: Path) -> tuple[list[str], int]:
    """All problem lines (`<script>: <problem>`) and the number of scripts checked."""
    if not scripts_dir.is_dir():
        return [f"{scripts_dir}: not a directory"], 0
    try:
        project_deps, project_python = load_project(pyproject)
    except CheckError as exc:
        return [str(exc)], 0
    graph = ImportGraph(scripts_dir)
    scripts = sorted(scripts_dir.glob("*.py"))
    lines: list[str] = [] if project_python is None else [f"{pyproject.name}: {project_python}"]
    for script in scripts:
        try:
            problems = check_script(script, graph, project_deps)
        except CheckError as exc:
            problems = [str(exc)]
        lines.extend(f"{script.name}: {problem}" for problem in problems)
    return lines, len(scripts)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check skill scripts' PEP 723 headers against their imports and pyproject.toml."
    )
    parser.add_argument("--scripts-dir", type=Path, default=DEFAULT_SCRIPTS_DIR)
    parser.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)
    args = parser.parse_args(argv)
    lines, count = check(args.scripts_dir, args.pyproject)
    if lines:
        print("\n".join(lines))
        return 1
    plural = "" if count == 1 else "s"
    print(f"inline deps: {count} script{plural} consistent with headers and pyproject.toml")
    return 0


if __name__ == "__main__":
    sys.exit(main())
