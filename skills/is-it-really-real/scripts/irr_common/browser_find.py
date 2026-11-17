"""Find a Chromium-based browser for `browsersearch.py` without starting it (ADR-0019 section 3).

Standard library and `irr_common.tools` only, so `doctor.py` can report the browser without
depending on Playwright. The order is fixed: installed Google Chrome (`chrome`), installed
Microsoft Edge (`msedge`), then Playwright's own Chromium (`chromium`) in Playwright's browser
folder. Chrome and Edge are looked for at their standard install paths per platform and through
`shutil.which`; their version comes from the install folder's version directory (Windows) or
`<executable> --version` (Linux and macOS, with a timeout).

A result means an executable file is there; it does not mean it starts, nor that a Chromium
build is the one the pinned Playwright expects (then `browsersearch.py` exits 3 with
`INSTALL_HINT`).
"""

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from irr_common.tools import ToolOutputError, run_tool

# Pinned in browsersearch.py's PEP 723 header and in pyproject.toml (a test keeps them equal).
PLAYWRIGHT_VERSION = "1.64.0"
INSTALL_HINT = (
    f"install Google Chrome or Microsoft Edge, or Playwright's Chromium: "
    f"uvx playwright=={PLAYWRIGHT_VERSION} install chromium"
)
VERSION_TIMEOUT_S = 30.0  # waits only on a slow or hung start (as metadata.py, exiftool -ver)
_VERSION_RE = re.compile(r"\b([0-9]+(?:\.[0-9]+){1,3})\b")

Channel = Literal["chrome", "msedge", "chromium"]
CHANNELS: tuple[Channel, ...] = ("chrome", "msedge", "chromium")


@dataclass(frozen=True)
class BrowserChoice:
    """A browser that could be used: its Playwright channel, version (None when it could not be
    read) and executable."""

    channel: Channel
    version: str | None
    executable: Path


# System install locations outside the user's folders (tests point these at a temporary tree).
LINUX_PATHS: dict[str, list[Path]] = {
    "chrome": [Path("/opt/google/chrome/chrome")],
    "msedge": [Path("/opt/microsoft/msedge/msedge")],
}
MAC_APPLICATIONS = Path("/Applications")


def _windows_dirs(env: Mapping[str, str]) -> list[Path]:
    names = ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
    return [Path(env[name]) for name in names if env.get(name)]


def _candidates(channel: Channel, platform: str, env: Mapping[str, str]) -> list[Path]:
    """Standard install paths of Chrome or Edge on `platform`."""
    if platform == "win32":
        sub = {
            "chrome": Path("Google/Chrome/Application/chrome.exe"),
            "msedge": Path("Microsoft/Edge/Application/msedge.exe"),
        }[channel]
        return [base / sub for base in _windows_dirs(env)]
    if platform == "darwin":
        app = {
            "chrome": "Google Chrome.app/Contents/MacOS/Google Chrome",
            "msedge": "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        }[channel]
        home = env.get("HOME")
        roots = [MAC_APPLICATIONS, *([Path(home) / "Applications"] if home else [])]
        return [root / app for root in roots]
    return list(LINUX_PATHS[channel])


_WHICH_NAMES = {
    "chrome": ("google-chrome", "google-chrome-stable", "chrome"),
    "msedge": ("microsoft-edge", "microsoft-edge-stable", "msedge"),
}


def playwright_browsers_dir(platform: str, env: Mapping[str, str]) -> Path | None:
    """Playwright's browser folder: `PLAYWRIGHT_BROWSERS_PATH`, else its per-platform default."""
    if env.get("PLAYWRIGHT_BROWSERS_PATH") and env["PLAYWRIGHT_BROWSERS_PATH"] != "0":
        return Path(env["PLAYWRIGHT_BROWSERS_PATH"])
    if platform == "win32":
        return Path(env["LOCALAPPDATA"]) / "ms-playwright" if env.get("LOCALAPPDATA") else None
    home = env.get("HOME")
    if not home:
        return None
    if platform == "darwin":
        return Path(home) / "Library" / "Caches" / "ms-playwright"
    return Path(home) / ".cache" / "ms-playwright"


_CHROMIUM_EXES = (
    "chrome-linux64/chrome",
    "chrome-linux/chrome",
    "chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium",
    "chrome-mac/Chromium.app/Contents/MacOS/Chromium",
    "chrome-win64/chrome.exe",
    "chrome-win/chrome.exe",
)


def _revision(folder: Path) -> int:
    tail = folder.name.removeprefix("chromium-")
    return int(tail) if tail.isdigit() else -1


def playwright_chromium(platform: str, env: Mapping[str, str]) -> Path | None:
    """The executable of the newest `chromium-<revision>` build in Playwright's folder."""
    base = playwright_browsers_dir(platform, env)
    if base is None or not base.is_dir():
        return None
    builds = sorted((p for p in base.glob("chromium-*") if _revision(p) >= 0), key=_revision)
    for build in reversed(builds):
        for rel in _CHROMIUM_EXES:
            exe = build / rel
            if exe.is_file():
                return exe
    return None


def version_from_dir(executable: Path) -> str | None:
    """The version directory next to a Windows `chrome.exe` or `msedge.exe` (`131.0.6778.86`)."""
    try:
        names = [p.name for p in executable.parent.iterdir() if p.is_dir()]
    except OSError:
        return None
    versions = [n for n in names if re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", n)]
    return max(versions, key=lambda v: tuple(int(x) for x in v.split("."))) if versions else None


def version_from_cli(executable: Path) -> str | None:
    """The first version number printed by `<executable> --version`, or None."""
    try:
        result = run_tool(
            [str(executable), "--version"], timeout_s=VERSION_TIMEOUT_S, max_output_bytes=4096
        )
    except (OSError, subprocess.TimeoutExpired, ToolOutputError):
        return None
    if result.returncode != 0:
        return None
    match = _VERSION_RE.search(result.stdout.decode("utf-8", "replace"))
    return match.group(1) if match else None


def find_browsers(
    *,
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    read_version: Callable[[Path, str], str | None] | None = None,
) -> list[BrowserChoice]:
    """Every browser found, in the order chrome, msedge, chromium (at most one of each)."""
    platform = platform or sys.platform
    env = os.environ if env is None else env

    def version(exe: Path) -> str | None:
        if read_version is not None:
            return read_version(exe, platform)
        return version_from_dir(exe) if platform == "win32" else version_from_cli(exe)

    found: list[BrowserChoice] = []
    for channel in ("chrome", "msedge"):
        exe: Path | None = next(
            (p for p in _candidates(channel, platform, env) if p.is_file()), None
        )
        if exe is None:
            hit = next((w for name in _WHICH_NAMES[channel] if (w := which(name))), None)
            exe = Path(hit) if hit else None
        if exe is not None:
            found.append(BrowserChoice(channel, version(exe), exe))
    chromium = playwright_chromium(platform, env)
    if chromium is not None:
        found.append(BrowserChoice("chromium", version(chromium), chromium))
    return found
