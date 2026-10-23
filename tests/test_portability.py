"""Repository-level portability checks (task M0-09, ADR-0006).

Each test proves one static safeguard for Windows works as intended, without a Windows machine.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_verify_runs_mypy_for_windows() -> None:
    verify = (REPO_ROOT / "scripts" / "dev" / "verify.sh").read_text(encoding="utf-8")
    assert "mypy --platform win32" in verify


def test_ruff_flags_text_io_without_encoding(tmp_path: Path) -> None:
    # PLW1514 is a ruff preview rule; pyproject.toml selects it and enables it alone
    # (explicit-preview-rules). No --select here: the test must fail if the config drops it.
    sample = tmp_path / "sample.py"
    sample.write_text(
        'from pathlib import Path\n\nTEXT = Path("x.txt").read_text()\n', encoding="utf-8"
    )
    proc = subprocess.run(  # noqa: S603 - fixed argument list
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--output-format",
            "json",
            "--config",
            str(REPO_ROOT / "pyproject.toml"),
            str(sample),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert [item["code"] for item in json.loads(proc.stdout)] == ["PLW1514"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_gitattributes_keep_lf_and_binary_fixtures() -> None:
    git = shutil.which("git")
    assert git is not None
    proc = subprocess.run(  # noqa: S603 - argument list from shutil.which
        [
            git,
            "check-attr",
            "text",
            "eol",
            "--",
            "scripts/dev/verify.sh",
            "tests/fixtures/http/example.body",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=True,
    )
    lines = set(proc.stdout.splitlines())
    assert "scripts/dev/verify.sh: eol: lf" in lines
    assert "tests/fixtures/http/example.body: text: unset" in lines
