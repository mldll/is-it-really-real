"""Tests for the Playwright session of `irr_common/browser.py` (task M3-15; ADR-0019 sections 3,
4 and 7), over a fake Playwright object: no browser starts.

The fake replaces `playwright.sync_api.sync_playwright` over the conftest guard for one test at
a time. It covers what only a real browser would show otherwise: the launch options, the
temporary profile's deletion (AC8), and that every Playwright error becomes a BrowserStartError
or a BrowserNetworkError, so a search always ends with its envelope.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import playwright.sync_api
import pytest
from irr_common import browser
from irr_common.browser import BrowserNetworkError, BrowserStartError, Navigation
from irr_common.browser_find import BrowserChoice
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

CHROME = BrowserChoice("chrome", "131.0", Path("/opt/google/chrome/chrome"))
CHROMIUM = BrowserChoice("chromium", "131.0", Path("/pw/chrome"))

# The real `launch`, saved before the conftest guard replaces the module attribute.
REAL_LAUNCH = browser.launch


@dataclass
class FakeRequest:
    method: str
    frame: Any
    navigation: bool = True

    def is_navigation_request(self) -> bool:
        return self.navigation


@dataclass
class FakeResponse:
    request: FakeRequest
    url: str
    status: int


class FakeLocator:
    def __init__(self, page: "FakePage", kind: str) -> None:
        self.page, self.kind = page, kind

    @property
    def first(self) -> "FakeLocator":
        return self

    def set_input_files(self, path: str, timeout: float) -> None:
        self.page.raise_for("set_input_files")
        self.page.files.append(path)

    def count(self) -> int:
        return 1 if self.kind in self.page.labels else 0

    def nth(self, i: int) -> "FakeLocator":
        return self

    def is_visible(self) -> bool:
        return True

    def click(self, timeout: float) -> None:
        self.page.raise_for("click")
        self.page.clicked.append(self.kind)


@dataclass
class FakePage:
    errors: dict[str, list[BaseException]] = field(default_factory=dict)
    labels: set[str] = field(default_factory=set)
    url: str = "https://search.example.com/upload"
    html: str = "<html></html>"
    size: tuple[int, int] = (1280, 900)
    files: list[str] = field(default_factory=list)
    selectors: list[str] = field(default_factory=list)
    clicked: list[str] = field(default_factory=list)
    shots: list[dict[str, Any]] = field(default_factory=list)
    handlers: dict[str, Callable[[Any], None]] = field(default_factory=dict)
    main_frame: object = field(default_factory=object)

    def raise_for(self, name: str) -> None:
        queue = self.errors.get(name)
        if queue:
            raise queue.pop(0)

    def on(self, event: str, handler: Callable[[Any], None]) -> None:
        self.handlers[event] = handler

    def goto(self, url: str, timeout: float, wait_until: str) -> FakeResponse:
        self.raise_for("goto")
        self.url = url
        response = FakeResponse(FakeRequest("GET", self.main_frame), url, 200)
        self.handlers["response"](response)
        return response

    def locator(self, selector: str) -> FakeLocator:
        self.selectors.append(selector)
        return FakeLocator(self, "file")

    def get_by_role(self, role: str, name: str, exact: bool) -> FakeLocator:
        return FakeLocator(self, f"{role}:{name}")

    def wait_for_load_state(self, state: str, timeout: float) -> None:
        self.raise_for(f"wait_{state}")

    def content(self) -> str:
        self.raise_for("content")
        return self.html

    def evaluate(self, script: str) -> list[int]:
        self.raise_for("evaluate")
        return list(self.size)

    def screenshot(self, **options: Any) -> None:
        self.raise_for("screenshot")
        self.shots.append(options)


@dataclass
class FakeContext:
    page: FakePage
    closed: bool = False

    @property
    def pages(self) -> list[FakePage]:
        return [self.page]

    def close(self) -> None:
        self.closed = True


@dataclass
class FakePlaywright:
    page: FakePage = field(default_factory=FakePage)
    start_error: BaseException | None = None
    launch_error: BaseException | None = None
    launches: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    profile_seen: list[bool] = field(default_factory=list)
    stopped: bool = False
    context: FakeContext | None = None

    # sync_playwright() -> object with start(); start() -> this object
    def __call__(self) -> "FakePlaywright":
        return self

    def start(self) -> "FakePlaywright":
        if self.start_error is not None:
            raise self.start_error
        return self

    @property
    def chromium(self) -> "FakePlaywright":
        return self

    def launch_persistent_context(self, user_data_dir: str, **options: Any) -> FakeContext:
        self.launches.append((user_data_dir, options))
        self.profile_seen.append(Path(user_data_dir).is_dir())
        if self.launch_error is not None:
            raise self.launch_error
        self.context = FakeContext(self.page)
        return self.context

    def stop(self) -> None:
        self.stopped = True


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakePlaywright:
    driver = FakePlaywright()
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", driver)
    return driver


def test_launch_options_and_a_kept_profile(fake: FakePlaywright, tmp_path: Path) -> None:
    profile = tmp_path / ".irr-cache" / "browser-profile" / "chrome"
    session = REAL_LAUNCH(CHROME, headless=False, profile_dir=profile)
    user_data, options = fake.launches[0]
    assert user_data == str(profile)
    assert options == {"headless": False, "accept_downloads": False, "channel": "chrome"}
    session.close()
    assert fake.context is not None
    assert fake.context.closed
    assert fake.stopped
    assert profile.is_dir()  # a persistent profile is kept


def test_chromium_gets_no_channel(fake: FakePlaywright) -> None:
    REAL_LAUNCH(CHROMIUM, headless=True, profile_dir=None).close()
    assert fake.launches[0][1] == {"headless": True, "accept_downloads": False}


def test_a_temporary_profile_is_deleted_on_close(fake: FakePlaywright) -> None:
    """AC8: a temporary profile (every search since M3-17) leaves no folder afterwards."""
    session = REAL_LAUNCH(CHROME, headless=True, profile_dir=None)
    temp = Path(fake.launches[0][0])
    assert fake.profile_seen == [True]
    assert temp.name.startswith("irr-browser-")
    session.close()
    assert not temp.exists()


def test_a_failed_launch_deletes_the_temporary_profile(fake: FakePlaywright) -> None:
    fake.launch_error = PlaywrightError("Executable doesn't exist at /pw/chrome\nmore")
    with pytest.raises(BrowserStartError, match="Executable doesn't exist"):
        REAL_LAUNCH(CHROMIUM, headless=True, profile_dir=None)
    assert not Path(fake.launches[0][0]).exists()
    assert fake.stopped


def test_a_driver_that_does_not_start_is_a_start_error(fake: FakePlaywright) -> None:
    fake.start_error = PlaywrightError("driver crashed")
    with pytest.raises(BrowserStartError, match="Playwright did not start"):
        REAL_LAUNCH(CHROME, headless=True, profile_dir=None)
    assert fake.launches == []


@pytest.fixture
def session(fake: FakePlaywright) -> Any:
    opened = REAL_LAUNCH(CHROME, headless=True, profile_dir=None)
    yield opened
    opened.close()


def test_navigations_are_main_frame_navigation_responses(
    fake: FakePlaywright, session: Any
) -> None:
    assert session.goto("https://search.example.com/upload") == 200
    handler = fake.page.handlers["response"]
    handler(FakeResponse(FakeRequest("POST", fake.page.main_frame), "https://s.example.com/u", 302))
    handler(FakeResponse(FakeRequest("GET", object()), "https://ads.example.net/frame", 200))
    handler(FakeResponse(FakeRequest("GET", fake.page.main_frame, False), "https://s/x.js", 200))
    assert session.navigations() == [
        Navigation("GET", "https://search.example.com/upload", 200),
        Navigation("POST", "https://s.example.com/u", 302),
    ]


@pytest.mark.parametrize(
    ("method", "call", "error"),
    [
        ("goto", lambda s: s.goto("https://x.example/"), "net::ERR_NAME_NOT_RESOLVED"),
        (
            "set_input_files",
            lambda s: s.set_file(Path("u.jpg"), "input[type=file]"),
            "Timeout 45000ms exceeded",
        ),
        ("click", lambda s: s.click_label(["Reject all"]), "Target page has been closed"),
        ("content", lambda s: s.content(), "Target page, context or browser has been closed"),
        ("evaluate", lambda s: s.screenshot(Path("p.png"), 20000), "Target closed"),
        ("screenshot", lambda s: s.screenshot(Path("p.png"), 20000), "Protocol error"),
        ("wait_load", lambda s: s.wait_loaded(1.0), "Target closed"),
    ],
)
def test_every_playwright_error_becomes_a_network_error(
    fake: FakePlaywright, session: Any, method: str, call: Callable[[Any], Any], error: str
) -> None:
    fake.page.labels.add("button:Reject all")
    fake.page.errors[method] = [PlaywrightError(error)]
    with pytest.raises(BrowserNetworkError):
        call(session)


def test_content_waits_out_a_page_that_is_navigating(fake: FakePlaywright, session: Any) -> None:
    navigating = "Unable to retrieve content because the page is navigating"
    fake.page.errors["content"] = [PlaywrightError(navigating), PlaywrightError(navigating)]
    fake.page.html = "<html>results</html>"
    assert session.content() == "<html>results</html>"


def test_the_browsers_error_page_is_a_network_error(fake: FakePlaywright, session: Any) -> None:
    fake.page.url = "chrome-error://chromewebdata/"
    with pytest.raises(BrowserNetworkError, match="error page"):
        session.content()
    with pytest.raises(BrowserNetworkError):
        session.wait_loaded(1.0)


def test_a_load_timeout_is_false_not_an_error(fake: FakePlaywright, session: Any) -> None:
    fake.page.errors["wait_load"] = [PlaywrightTimeout("Timeout 45000ms exceeded")]
    assert session.wait_loaded(1.0) is False
    assert session.wait_loaded(1.0) is True


def test_click_label_clicks_the_first_visible_match(fake: FakePlaywright, session: Any) -> None:
    fake.page.labels.add("link:Exact matches")
    assert session.click_label(["Exact matches"]) is True
    assert fake.page.clicked == ["link:Exact matches"]
    assert session.click_label(["Nothing here"]) is False


def test_set_file_sets_the_upload(fake: FakePlaywright, session: Any, tmp_path: Path) -> None:
    session.set_file(tmp_path / "u.jpg", "input[name=encoded_image]")
    assert fake.page.files == [str(tmp_path / "u.jpg")]
    assert fake.page.selectors == ["input[name=encoded_image]"]


@pytest.mark.parametrize(
    ("size", "clip"),
    [
        ((1280, 900), None),
        ((1280, 50_000), {"x": 0, "y": 0, "width": 1280, "height": 20_000}),
        ((9000, 900), {"x": 0, "y": 0, "width": 4000, "height": 900}),
    ],
)
def test_screenshots_are_full_page_and_capped(
    fake: FakePlaywright, session: Any, size: tuple[int, int], clip: dict[str, int] | None
) -> None:
    fake.page.size = size
    session.screenshot(Path("p.png"), 20_000)
    (options,) = fake.page.shots
    assert options["full_page"] is True
    assert options.get("clip") == clip
