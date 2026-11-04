"""Tests for `irr_common/browser_find.py` (task M3-15, ADR-0019 section 3).

Every lookup runs against a fake file tree and a stubbed `which`, never the real machine; the
one real subprocess is `version_from_cli` on the Python interpreter running the tests.
"""

import sys
from pathlib import Path

import pytest
from irr_common import browser_find
from irr_common.browser_find import BrowserChoice, find_browsers


@pytest.fixture(autouse=True)
def no_system_installs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The system install roots point into an empty temporary tree, not the real machine."""
    system = tmp_path / "system"
    monkeypatch.setattr(browser_find, "LINUX_PATHS", {
        "chrome": [system / "opt/google/chrome/chrome"],
        "msedge": [system / "opt/microsoft/msedge/msedge"],
    })  # fmt: skip
    monkeypatch.setattr(browser_find, "MAC_APPLICATIONS", system / "Applications")


def touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def no_which(name: str) -> str | None:
    return None


def fixed(exe: Path, platform: str) -> str:
    return f"v-{exe.name}"


def test_order_is_chrome_msedge_chromium_on_windows(tmp_path: Path) -> None:
    programs, local = tmp_path / "pf", tmp_path / "local"
    edge = touch(programs / "Microsoft/Edge/Application/msedge.exe")
    chrome = touch(local / "Google/Chrome/Application/chrome.exe")
    chromium = touch(local / "ms-playwright/chromium-1243/chrome-win64/chrome.exe")
    env = {"PROGRAMFILES": str(programs), "LOCALAPPDATA": str(local)}
    found = find_browsers(platform="win32", env=env, which=no_which, read_version=fixed)
    assert found == [
        BrowserChoice("chrome", "v-chrome.exe", chrome),
        BrowserChoice("msedge", "v-msedge.exe", edge),
        BrowserChoice("chromium", "v-chrome.exe", chromium),
    ]


def test_linux_uses_which_and_playwrights_folder(tmp_path: Path) -> None:
    exe = touch(tmp_path / "bin" / "microsoft-edge")
    old = touch(tmp_path / "pw/chromium-1100/chrome-linux/chrome")
    new = touch(tmp_path / "pw/chromium-1243/chrome-linux64/chrome")
    touch(tmp_path / "pw/chromium_headless_shell-1300/chrome-linux/headless_shell")
    env = {"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path / "pw")}

    def which(name: str) -> str | None:
        return str(exe) if name == "microsoft-edge" else None

    found = find_browsers(platform="linux", env=env, which=which, read_version=fixed)
    assert [(c.channel, c.executable) for c in found] == [("msedge", exe), ("chromium", new)]
    assert old != new


def test_macos_looks_in_the_applications_folders(tmp_path: Path) -> None:
    chrome = touch(tmp_path / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    chromium = touch(
        tmp_path / "Library/Caches/ms-playwright/chromium-1243/"
        "chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium"
    )
    found = find_browsers(platform="darwin", env={"HOME": str(tmp_path)}, which=no_which,
                          read_version=fixed)  # fmt: skip
    assert [(c.channel, c.executable) for c in found] == [("chrome", chrome),
                                                        ("chromium", chromium)]  # fmt: skip


def test_nothing_found(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "PLAYWRIGHT_BROWSERS_PATH": str(tmp_path / "none")}
    assert find_browsers(platform="linux", env=env, which=no_which, read_version=fixed) == []


def test_windows_version_comes_from_the_version_directory(tmp_path: Path) -> None:
    exe = touch(tmp_path / "Application" / "chrome.exe")
    for name in ("120.0.6099.109", "131.0.6778.86", "SetupMetrics", "9.0.1"):
        (tmp_path / "Application" / name).mkdir()
    assert browser_find.version_from_dir(exe) == "131.0.6778.86"


def test_cli_version_reads_the_first_version_number() -> None:
    version = browser_find.version_from_cli(Path(sys.executable))
    assert version == ".".join(str(n) for n in sys.version_info[:3])


def test_cli_version_of_a_missing_program_is_none(tmp_path: Path) -> None:
    assert browser_find.version_from_cli(tmp_path / "no-such-browser") is None


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [
        ("linux", {"HOME": "/h"}, Path("/h/.cache/ms-playwright")),
        ("darwin", {"HOME": "/h"}, Path("/h/Library/Caches/ms-playwright")),
        ("win32", {"LOCALAPPDATA": "C:/L"}, Path("C:/L/ms-playwright")),
        ("linux", {"HOME": "/h", "PLAYWRIGHT_BROWSERS_PATH": "/pw"}, Path("/pw")),
        ("linux", {}, None),
    ],
)
def test_playwrights_browser_folder(
    platform: str, env: dict[str, str], expected: Path | None
) -> None:
    assert browser_find.playwright_browsers_dir(platform, env) == expected


def test_the_install_hint_names_the_pinned_version() -> None:
    hint = f"uvx playwright=={browser_find.PLAYWRIGHT_VERSION} install chromium"
    assert hint in browser_find.INSTALL_HINT


def test_linux_finds_chrome_at_its_install_path(tmp_path: Path) -> None:
    chrome = touch(tmp_path / "system/opt/google/chrome/chrome")
    found = find_browsers(platform="linux", env={}, which=no_which, read_version=fixed)
    assert [(c.channel, c.executable) for c in found] == [("chrome", chrome)]
