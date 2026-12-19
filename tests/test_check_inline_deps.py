"""Tests for scripts/dev/check_inline_deps.py (task M0-07). One section per acceptance criterion."""

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import check_inline_deps
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER = REPO_ROOT / "scripts" / "dev" / "check_inline_deps.py"

PYPROJECT = """\
[project]
name = "demo"
requires-python = "==3.14.*"
dependencies = ["httpx>=0.27", "Pillow>=10.3", "pydantic>=2.7", "opencv_python_headless"]
"""


def header(deps: str = '["pydantic>=2.7"]', python: str = "==3.14.*") -> str:
    return f'# /// script\n# requires-python = "{python}"\n# dependencies = {deps}\n# ///\n'


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A consistent scripts directory plus pyproject.toml; tests break one thing each."""
    scripts = tmp_path / "scripts"
    write(scripts / "irr_common" / "__init__.py", '__version__ = "0.0.1"\n')
    write(scripts / "irr_common" / "net.py", "import json\n\nimport httpx\n")
    write(scripts / "irr_common" / "models.py", "from pydantic import BaseModel\n")
    write(scripts / "irr_common" / "outer.py", "from irr_common import net\n")
    write(
        scripts / "plain.py",
        header()
        + "import argparse\nfrom pathlib import Path\n\nfrom irr_common.models import BaseModel\n",
    )
    write(
        scripts / "imaging.py",
        header('["pillow>=10.3", "opencv-python-headless", "httpx"]')
        + "import cv2\nfrom PIL import Image\nfrom irr_common import net\n",
    )
    write(tmp_path / "pyproject.toml", PYPROJECT)
    return tmp_path


def run(tree: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[str]]:
    code = check_inline_deps.main(
        ["--scripts-dir", str(tree / "scripts"), "--pyproject", str(tree / "pyproject.toml")]
    )
    return code, capsys.readouterr().out.splitlines()


# AC1: a consistent temporary scripts directory passes.


def test_consistent_tree_passes(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines = run(tree, capsys)
    assert code == 0, lines
    assert len(lines) == 1
    assert "2 scripts" in lines[0]


def test_stdlib_and_irr_common_imports_need_no_dependency(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(
        tree / "scripts" / "stdlib_only.py",
        header("[]") + "import __future__\nimport os.path\nimport irr_common\n",
    )
    code, lines = run(tree, capsys)
    assert code == 0, lines


def test_imports_inside_functions_are_checked(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "lazy.py", header() + "def f() -> None:\n    import numpy\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == ["lazy.py: imports 'numpy' (distribution 'numpy'), missing from its header"]


# AC2: each problem produces exit 1 and a message naming the script and the problem.


def test_missing_header_fails(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tree / "scripts" / "bare.py", "import os\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == ["bare.py: no PEP 723 'script' block"]


def test_two_script_blocks_fail(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tree / "scripts" / "twice.py", header() + "\n" + header())
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == ["twice.py: more than one PEP 723 'script' block"]


def test_invalid_header_toml_fails(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tree / "scripts" / "broken.py", "# /// script\n# dependencies = [\n# ///\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert len(lines) == 1
    assert lines[0].startswith("broken.py: PEP 723 block is not valid TOML")


@pytest.mark.parametrize("python", [">=3.11", ">=3.14", "==3.14", "==3.15.*", ""])
def test_wrong_requires_python_fails(
    tree: Path, capsys: pytest.CaptureFixture[str], python: str
) -> None:
    write(tree / "scripts" / "old.py", header(python=python))
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == [f"old.py: requires-python is {python!r}, expected '==3.14.*'"]


def test_missing_requires_python_fails(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tree / "scripts" / "nopy.py", "# /// script\n# dependencies = []\n# ///\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == ["nopy.py: requires-python is missing, expected '==3.14.*'"]


@pytest.mark.parametrize("python", [">=3.11", ">=3.14", ""])
def test_pyproject_with_another_requires_python_fails(
    tree: Path, capsys: pytest.CaptureFixture[str], python: str
) -> None:
    """M9-03 (ADR-0037): pyproject.toml carries the same pin as the headers."""
    write(tree / "pyproject.toml", PYPROJECT.replace('"==3.14.*"', repr(python).replace("'", '"')))
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == [f"pyproject.toml: requires-python is {python!r}, expected '==3.14.*'"]


def test_pyproject_without_requires_python_fails(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "pyproject.toml", PYPROJECT.replace('requires-python = "==3.14.*"\n', ""))
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == ["pyproject.toml: requires-python is missing, expected '==3.14.*'"]


def test_the_repository_pins_one_python_version() -> None:
    """M9-03 AC1: every script header and pyproject.toml say `==3.14.*`, and the check passes."""
    assert check_inline_deps.REQUIRED_PYTHON == "==3.14.*"
    lines, count = check_inline_deps.check(
        check_inline_deps.DEFAULT_SCRIPTS_DIR, check_inline_deps.DEFAULT_PYPROJECT
    )
    assert lines == []
    assert count >= 16


def test_numpy_import_without_header_dependency_fails(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "arrays.py", header() + "import numpy as np\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == ["arrays.py: imports 'numpy' (distribution 'numpy'), missing from its header"]


def test_mapped_import_names_the_distribution(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "conf.py", header() + "import yaml\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == ["conf.py: imports 'yaml' (distribution 'pyyaml'), missing from its header"]


def test_irr_common_import_of_httpx_missing_from_header_fails(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "fetch.py", header() + "from irr_common import outer\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == [
        "fetch.py: imports 'httpx' via irr_common/net.py (distribution 'httpx'),"
        " missing from its header"
    ]


@pytest.mark.parametrize(
    "statement",
    ["import irr_common.net", "from irr_common.net import httpx", "from irr_common import net"],
)
def test_irr_common_import_forms_are_followed(
    tree: Path, capsys: pytest.CaptureFixture[str], statement: str
) -> None:
    write(tree / "scripts" / "fetch.py", header() + statement + "\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert len(lines) == 1
    assert lines[0].startswith("fetch.py: imports 'httpx' via irr_common/net.py")


def test_relative_import_inside_irr_common_is_followed(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "irr_common" / "rel.py", "from . import net\n")
    write(tree / "scripts" / "fetch.py", header() + "from irr_common import rel\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert "'httpx' via irr_common/net.py" in lines[0]


def test_header_dependency_absent_from_pyproject_fails(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "extra.py", header('["pydantic>=2.7", "Rich[jupyter]>=13"]'))
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == [
        "extra.py: header dependency 'Rich[jupyter]>=13' is not in pyproject.toml"
        " [project].dependencies"
    ]


def test_names_are_compared_after_pep503_normalisation(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(
        tree / "scripts" / "norm.py",
        header('["PYDANTIC", "Opencv.Python_Headless", "pillow"]')
        + "import pydantic\nimport cv2\nimport PIL\n",
    )
    code, lines = run(tree, capsys)
    assert code == 0, lines


def test_problems_from_several_scripts_are_all_reported_in_order(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "b.py", "import os\n")
    write(tree / "scripts" / "a.py", header(python=">=3.10"))
    code, lines = run(tree, capsys)
    assert code == 1
    assert lines == [
        "a.py: requires-python is '>=3.10', expected '==3.14.*'",
        "b.py: no PEP 723 'script' block",
    ]


def test_syntax_error_is_reported(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tree / "scripts" / "bad.py", header() + "def (:\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert len(lines) == 1
    assert lines[0].startswith("bad.py: cannot parse")


def test_unparsable_irr_common_module_is_named_by_path(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tree / "scripts" / "irr_common" / "net.py", "def (:\n")
    code, lines = run(tree, capsys)
    assert code == 1
    assert len(lines) == 1
    assert lines[0].startswith("imaging.py: cannot parse irr_common/net.py")


def test_missing_scripts_dir_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tmp_path / "pyproject.toml", PYPROJECT)
    code, lines = run(tmp_path, capsys)
    assert code == 1
    assert len(lines) == 1
    assert "not a directory" in lines[0]


def test_import_mapping_is_one_dict() -> None:
    assert check_inline_deps.IMPORT_TO_DISTRIBUTION == {
        "PIL": "pillow",
        "cv2": "opencv-python-headless",
        "yaml": "pyyaml",
        "imagehash": "imagehash",
        "c2pa": "c2pa-python",
    }
    assert check_inline_deps.distribution_for("some_pkg") == "some-pkg"


# AC3 and AC4: the real repository passes quickly (M0-07 asked for 2 s of wall time; CPU time
# since B-176, on the maintainer's request to make time limits independent of the machine).

MAX_CPU_S = 10.0


def test_real_repository_passes_quickly(capsys: pytest.CaptureFixture[str]) -> None:
    """CPU time of this process, not wall time. Measured on Windows: 0.2-0.3 s warm, 0.9 s cold,
    2.7 s inside a full `pytest -n auto` run (file reads charge kernel time, antivirus included,
    to the process), against 1-11.5 s of wall time. The limit stays well above the worst
    measured value and fails when the check's own Python work gets slower (a slower parse or
    lookup). It does not count child processes or time spent waiting (on a subprocess, a file,
    the network): the check starts none and makes no network call today."""
    start = time.process_time()
    code = check_inline_deps.main([])
    elapsed = time.process_time() - start
    out = capsys.readouterr().out
    assert code == 0, out
    assert elapsed < MAX_CPU_S, f"{elapsed:.2f} s of CPU time"


def test_cli_runs_on_real_repository() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, str(CHECKER)],
        capture_output=True,
        text=True,
        check=False,
        cwd=REPO_ROOT,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
