"""Tests for scripts/dev/check_network.sh: hosts of allowed-hosts.txt the environment refuses.

A fake probe script stands in for the HTTPS request, so no network is used.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "dev" / "check_network.sh"
HOSTS = REPO_ROOT / "scripts" / "dev" / "allowed-hosts.txt"
BASH = shutil.which("bash") or "bash"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="development tooling runs on Linux/WSL2 (docs/dev/DEV-SETUP.md)"
)


def _probe(tmp_path: Path, refused: set[str]) -> Path:
    """A probe that fails (exit 1) for the hosts in `refused` and logs every host it was given."""
    probe = tmp_path / "probe.sh"
    log = tmp_path / "probed.txt"
    cases = " ".join(sorted(refused)) or "-"
    probe.write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$1" >> "{log}"\n'
        f'for h in {cases}; do [[ "$1" == "$h" ]] && exit 1; done\n'
        "exit 0\n",
        encoding="utf-8",
    )
    probe.chmod(0o755)
    return probe


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed script path, test-controlled arguments
        [BASH, str(SCRIPT), *args], capture_output=True, text=True, timeout=60, check=False
    )


def _hosts(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "hosts.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_all_reachable_prints_nothing_and_exits_0(tmp_path: Path) -> None:
    hosts = _hosts(tmp_path, "a.example\nb.example\n")
    result = _run("--hosts", str(hosts), "--probe", str(_probe(tmp_path, set())))
    assert result.returncode == 0
    assert result.stdout == ""


def test_refused_hosts_are_named_in_one_note(tmp_path: Path) -> None:
    hosts = _hosts(tmp_path, "a.example\nb.example\nc.example\n")
    result = _run(
        "--hosts", str(hosts), "--probe", str(_probe(tmp_path, {"a.example", "c.example"}))
    )
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("NOTE: this environment refuses a.example c.example:")
    assert "docs/dev/DEV-SETUP.md" in lines[0]


def test_comments_blank_lines_and_no_probe_lines_are_skipped(tmp_path: Path) -> None:
    hosts = _hosts(
        tmp_path,
        "# a comment\n\na.example  # why it is needed\n"
        "skip.example  # no-probe: resets\n*.wild  # no-probe\n",
    )
    probe = _probe(tmp_path, {"skip.example", "*.wild"})
    result = _run("--hosts", str(hosts), "--probe", str(probe))
    assert result.returncode == 0
    assert (tmp_path / "probed.txt").read_text(encoding="utf-8").split() == ["a.example"]


def test_unknown_argument_is_a_usage_error() -> None:
    assert _run("--nope").returncode == 2


def test_repository_list_matches_dev_setup() -> None:
    """Every host of allowed-hosts.txt is in DEV-SETUP.md's list, and nothing else is."""
    listed = []
    for line in HOSTS.read_text(encoding="utf-8").splitlines():
        host = line.split("#", 1)[0].strip()
        if host:
            listed.append(host)
    setup = (REPO_ROOT / "docs" / "dev" / "DEV-SETUP.md").read_text(encoding="utf-8")
    block = setup.split("under Allowed domains:", 1)[1].split("```", 2)[1]
    assert block.split() == listed
    assert "cv.iptc.org" in listed
    assert "iptc.org" in listed
