"""The browser layer of `browsersearch.py` (ADR-0019 sections 3, 4 and 8; M3-15).

`BrowserSession` is everything the search flow asks of a browser; `launch` gives one backed by
Playwright. This is the only module that imports Playwright, and it imports it inside `launch`,
so the protocol and the errors can be used (by the flow and by tests' fake sessions) without
it. Every test except those marked `live` replaces `launch` with a fake (`tests/conftest.py`).

The browser keeps its own user agent and settings and the system's proxy settings; downloads
are off; the profile is the given folder (outside any run) or a temporary one that is deleted on
`close()`. The engines' own scripts run inside the browser; nothing it downloads is run by the
skill.
"""

import contextlib
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from irr_common.browser_find import BrowserChoice

NAVIGATION_TIMEOUT_S = 45.0


class BrowserStartError(Exception):
    """The browser could not be started (missing, or not the build Playwright expects)."""


class BrowserNetworkError(Exception):
    """A page could not be reached (DNS, connection, TLS): the outcome `unavailable`."""


@dataclass(frozen=True)
class Navigation:
    """A top-level page the browser opened: method, URL and the status it reported."""

    method: str
    url: str
    status: int | None


class BrowserSession(Protocol):
    """One browser window with one tab, as the search flow drives it."""

    def goto(self, url: str) -> int | None:
        """Open `url`; the HTTP status if the browser reports one. BrowserNetworkError when the
        page cannot be reached."""
        ...

    def set_file(self, path: Path) -> None:
        """Set `path` on the page's first `input[type=file]`."""
        ...

    def click_label(self, labels: Sequence[str]) -> bool:
        """Click the first visible button or link whose text equals one of `labels`; False when
        there is none."""
        ...

    def wait_loaded(self, timeout_s: float) -> bool:
        """True once the page reached the browser's `load` state, False after `timeout_s`."""
        ...

    def url(self) -> str: ...

    def content(self) -> str:
        """The rendered HTML of the page (`page.content()`)."""
        ...

    def screenshot(self, path: Path, max_height: int) -> None:
        """A full-page PNG at `path`, at most `max_height` pixels tall."""
        ...

    def navigations(self) -> list[Navigation]:
        """The top-level pages opened so far (the upload's POST included when the browser
        reports it), in order."""
        ...

    def close(self) -> None: ...


class _PlaywrightSession:
    """`BrowserSession` over a Playwright persistent context (one page)."""

    def __init__(self, playwright: Any, context: Any, temp_profile: Path | None) -> None:
        self._playwright = playwright
        self._context = context
        self._temp_profile = temp_profile
        self._page = context.pages[0] if context.pages else context.new_page()
        self._navigations: list[Navigation] = []
        self._page.on("response", self._on_response)

    def _on_response(self, response: Any) -> None:
        request = response.request
        if request.is_navigation_request() and request.frame == self._page.main_frame:
            self._navigations.append(Navigation(request.method, response.url, response.status))

    def goto(self, url: str) -> int | None:
        from playwright.sync_api import Error

        try:
            response = self._page.goto(
                url, timeout=NAVIGATION_TIMEOUT_S * 1000, wait_until="commit"
            )
        except Error as err:
            raise BrowserNetworkError(str(err).splitlines()[0]) from err
        return None if response is None else int(response.status)

    def set_file(self, path: Path) -> None:
        self._page.locator("input[type=file]").first.set_input_files(str(path))

    def click_label(self, labels: Sequence[str]) -> bool:
        for label in labels:
            for role in ("button", "link", "tab"):
                locator = self._page.get_by_role(role, name=label, exact=True)
                for i in range(locator.count()):
                    item = locator.nth(i)
                    if item.is_visible():
                        item.click()
                        return True
        return False

    def wait_loaded(self, timeout_s: float) -> bool:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        try:
            self._page.wait_for_load_state("load", timeout=timeout_s * 1000)
        except PlaywrightTimeout:
            return False
        return True

    def url(self) -> str:
        return str(self._page.url)

    def content(self) -> str:
        return str(self._page.content())

    def screenshot(self, path: Path, max_height: int) -> None:
        size = self._page.evaluate(
            "() => [document.documentElement.scrollWidth, document.documentElement.scrollHeight]"
        )
        width, height = int(size[0]), int(size[1])
        if height > max_height:
            clip = {"x": 0, "y": 0, "width": width, "height": max_height}
            self._page.screenshot(path=str(path), full_page=True, clip=clip)
        else:
            self._page.screenshot(path=str(path), full_page=True)

    def navigations(self) -> list[Navigation]:
        return list(self._navigations)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._context.close()
        with contextlib.suppress(Exception):
            self._playwright.stop()
        if self._temp_profile is not None:
            shutil.rmtree(self._temp_profile, ignore_errors=True)


def launch(choice: BrowserChoice, *, headless: bool, profile_dir: Path | None) -> BrowserSession:
    """Start `choice` with a persistent profile in `profile_dir` (None: a temporary profile,
    deleted on `close()`). BrowserStartError when it does not start."""
    from playwright.sync_api import Error, sync_playwright

    playwright = sync_playwright().start()
    temp: Path | None = None
    if profile_dir is None:
        temp = user_data = Path(tempfile.mkdtemp(prefix="irr-browser-"))
    else:
        user_data = profile_dir
    user_data.mkdir(parents=True, exist_ok=True)
    options: dict[str, Any] = {"headless": headless, "accept_downloads": False}
    if choice.channel != "chromium":
        options["channel"] = choice.channel
    try:
        context = playwright.chromium.launch_persistent_context(str(user_data), **options)
    except Error as err:
        with contextlib.suppress(Exception):
            playwright.stop()
        if temp is not None:
            shutil.rmtree(temp, ignore_errors=True)
        raise BrowserStartError(str(err).splitlines()[0]) from err
    return _PlaywrightSession(playwright, context, temp)
