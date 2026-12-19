"""Tests for `browsersearch.py` (task M3-15, ADR-0019), by acceptance criterion.

No real browser: `irr_common.browser.launch` is replaced by `FakeSession`, which plays a
scripted sequence of marker pages (`tests/fixtures/fake_web.py`) and records every call; the
autouse guard of `tests/conftest.py` fails any test that would start a real one.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import board
import browsersearch
import fetch
import pytest
from irr_common import browser as browser_layer
from irr_common import metadata
from irr_common.board_store import load_board
from irr_common.browser import BrowserNetworkError, Navigation
from irr_common.browser import launch as real_launch
from irr_common.browser_find import PLAYWRIGHT_VERSION, BrowserChoice, find_browsers
from irr_common.cli import ExitCode, run_main
from irr_common.engines import bing_web, lens_web
from irr_common.gates.revsearch import reporter_origin
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.outputs import traces_to_subject
from irr_common.revsearch_model import BrowserSearch, RevsearchResult
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import REPO_ROOT, SCRIPTS_DIR, requires_tool
from tests.fixtures import fake_web
from tests.fixtures.fake_web import page
from tests.fixtures.make_fixtures import MediaFixtures

FAKE_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64
CHROME = BrowserChoice("chrome", "131.0.6778.86", Path("/opt/google/chrome/chrome"))
EDGE = BrowserChoice("msedge", "131.0.2903.70", Path("/opt/microsoft/msedge/msedge"))
CHROMIUM = BrowserChoice("chromium", "131.0.6778.33", Path("/pw/chromium-1243/chrome"))
HITS = [
    ("https://news-a.org/flood", "https://img.news-a.org/f.jpg", "Flood​ in town"),
    ("https://Blog-B.NET/post#top", None, "x" * 400),
    ("/images/search?q=1", "https://search.example.com/i.jpg", "own result"),  # own domain
    ("https://site-c.com/p", "https://site-c.com/c.jpg", "Third"),
]


@dataclass
class Screen:
    html: str
    url: str
    status: int | None = 200


@dataclass
class FakeSession:
    """Plays `screens`: `goto` shows the first, `set_file` and a matching `click_label` the
    next (staying on the last)."""

    screens: list[Screen]
    loaded: bool = True
    fail: str | None = None  # "goto" or "set_file": raise a network error there
    report_post: bool = True
    calls: list[tuple[str, Any]] = field(default_factory=list)
    uploaded: bytes | None = None
    index: int | None = None
    navs: list[Navigation] = field(default_factory=list)
    closed: bool = False

    def _show(self, index: int) -> None:
        self.index = min(index, len(self.screens) - 1)
        screen = self.screens[self.index]
        self.navs.append(Navigation("GET", screen.url, screen.status))

    def goto(self, url: str) -> int | None:
        self.calls.append(("goto", url))
        if self.fail == "goto":
            raise BrowserNetworkError("net::ERR_NAME_NOT_RESOLVED")
        self._show(0)
        return self.screens[0].status

    def set_file(self, path: Path, selector: str) -> None:
        self.calls.append(("set_file", (path, selector)))
        self.uploaded = path.read_bytes()
        if self.fail == "set_file":
            raise BrowserNetworkError("net::ERR_CONNECTION_RESET")
        if self.report_post:
            self.navs.append(Navigation("POST", "https://search.example.com/upload", 302))
        self._show((self.index or 0) + 1)

    def click_label(self, labels: Sequence[str]) -> bool:
        self.calls.append(("click_label", tuple(labels)))
        html = self.content()
        if any(f"<button>{label}</button>" in html for label in labels):
            self._show((self.index or 0) + 1)
            return True
        return False

    def wait_loaded(self, timeout_s: float) -> bool:
        self.calls.append(("wait_loaded", timeout_s))
        return self.loaded

    def url(self) -> str:
        return self.screens[self.index or 0].url

    def content(self) -> str:
        if self.index is None:
            raise BrowserNetworkError("no page")
        return self.screens[self.index].html

    def screenshot(self, path: Path, max_height: int) -> None:
        self.calls.append(("screenshot", max_height))
        if self.index is None:
            raise BrowserNetworkError("no page")
        path.write_bytes(b"\x89PNG fake")

    def navigations(self) -> list[Navigation]:
        return list(self.navs)

    def close(self) -> None:
        self.closed = True

    def count(self, name: str) -> int:
        return sum(1 for call, _ in self.calls if call == name)


UPLOAD = Screen(page(None), "https://search.example.com/upload")
NONE = Screen(page("no_results"), "https://search.example.com/r")
BLOCKED = Screen(page("blocked"), "https://search.example.com/verify")
CONSENT = Screen(page("consent", buttons=("Reject all",)), "https://consent.example.com/")


def results(
    hits: Sequence[tuple[str, str | None, str]] = HITS, buttons: tuple[str, ...] = ()
) -> Screen:
    return Screen(page("results", hits, buttons), "https://search.example.com/results?id=1")


@dataclass
class Harness:
    run: RunDir
    session: FakeSession | None = None
    launches: list[dict[str, Any]] = field(default_factory=list)
    browsers: list[BrowserChoice] = field(default_factory=lambda: [CHROME])
    sleeps: list[float] = field(default_factory=list)
    queue: list[FakeSession] = field(default_factory=list)  # one session per launch (M8-08)

    def launch(
        self, choice: BrowserChoice, *, headless: bool, profile_dir: Path | None
    ) -> FakeSession:
        self.launches.append({"choice": choice, "headless": headless, "profile_dir": profile_dir})
        if profile_dir is not None:
            profile_dir.mkdir(parents=True, exist_ok=True)
        if self.queue:
            self.session = self.queue.pop(0)
        if self.session is None:
            raise browser_layer.BrowserStartError("Executable doesn't exist")
        return self.session

    def play(self, *screens: Screen, **options: Any) -> FakeSession:
        self.session = FakeSession(list(screens), **options)
        return self.session

    def play_each(self, *searches: list[Screen]) -> list[FakeSession]:
        """One session per launch, in order (a search repeated in a new profile, M8-08)."""
        self.queue = [FakeSession(list(screens)) for screens in searches]
        return list(self.queue)


@pytest.fixture
def harness(
    tmp_path: Path, media: MediaFixtures, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> Harness:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, _, err = cli(board.main, ["init", "--run", str(target), "--subject",
                                    str(media.camera), "--context", "a flood"], capsys)  # fmt: skip
    assert code == 0, err
    h = Harness(RunDir.open(target))
    monkeypatch.setitem(browsersearch.ADAPTERS, "bing", fake_web)
    monkeypatch.setitem(browsersearch.ADAPTERS, "google-lens", fake_web)
    monkeypatch.setattr(browsersearch, "find_browsers", lambda: list(h.browsers))
    monkeypatch.setattr(browser_layer, "launch", h.launch)
    monkeypatch.setattr(browsersearch, "WAIT_S", 0.2)
    monkeypatch.setattr(browsersearch, "POLL_S", 0.01)
    monkeypatch.setattr(browsersearch, "SETTLE_S", 0.0)
    monkeypatch.setattr(browsersearch, "STABLE_S", 0.03)
    monkeypatch.setattr(browsersearch, "VERIFY_WAIT_S", 0.4)
    real_sleep = browsersearch.sleep

    def sleep(seconds: float) -> None:
        h.sleeps.append(seconds)
        if h.session is not None:
            h.session.calls.append(("sleep", seconds))  # so tests can check the order
        real_sleep(seconds)

    monkeypatch.setattr(browsersearch, "sleep", sleep)
    monkeypatch.setattr(browsersearch, "default_headless", lambda: False)
    monkeypatch.delenv("IRR_OFFLINE", raising=False)
    return h


def cli(main: Any, argv: list[str], capsys: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def search(h: Harness, capsys: Any, *extra: str, engine: str = "bing") -> tuple[int, str, str]:
    argv = ["--run", str(h.run.path), "--engine", engine, "--allow-upload", *extra]
    return cli(browsersearch.main, argv, capsys)


def output(h: Harness, engine: str = "bing") -> dict[str, Any]:
    found = sorted((h.run.path / "search").glob(f"browsersearch-{engine}-*.json"))
    assert len(found) == 1, found
    data: dict[str, Any] = json.loads(found[0].read_text("utf-8"))
    return data


def result(h: Harness, engine: str = "bing") -> RevsearchResult:
    return RevsearchResult.model_validate(output(h, engine)["result"])


# --- AC1: choosing the browser ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("found", "chosen"),
    [([CHROMIUM, EDGE, CHROME], CHROME), ([CHROMIUM, EDGE], EDGE), ([CHROMIUM], CHROMIUM)],
    ids=["chrome", "msedge", "chromium"],
)
def test_chrome_is_preferred_over_edge_over_chromium(
    harness: Harness, capsys: Any, found: list[BrowserChoice], chosen: BrowserChoice
) -> None:
    harness.browsers = found
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert harness.launches[0]["choice"] == chosen
    search_info = result(harness).browser
    assert search_info is not None
    assert (search_info.browser, search_info.browser_version) == (chosen.channel, chosen.version)


@pytest.mark.parametrize("problem", ["none", "start"])
def test_no_browser_or_one_that_does_not_start_is_exit_3_with_the_hint(
    harness: Harness, capsys: Any, problem: str
) -> None:
    if problem == "none":
        harness.browsers = []
    else:
        harness.session = None  # launch raises BrowserStartError
    code, _, err = search(harness, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert f"uvx playwright=={PLAYWRIGHT_VERSION} install chromium" in err
    assert not list((harness.run.path / "search").glob("browsersearch-*.json"))


# --- AC2: window -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("platform", "env", "headless"),
    [
        ("linux", {}, True),
        ("linux", {"DISPLAY": ":0"}, False),
        ("linux", {"WAYLAND_DISPLAY": "wayland-0"}, False),
        ("darwin", {}, False),
        ("win32", {}, False),
    ],
)
def test_headless_is_the_default_only_on_linux_without_a_display(
    platform: str, env: dict[str, str], headless: bool
) -> None:
    assert browsersearch.default_headless(platform, env) is headless


def test_headless_flag_forces_headless(harness: Harness, capsys: Any) -> None:
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys, "--headless")
    assert code == 0, err
    assert harness.launches[0]["headless"] is True
    assert output(harness)["params"]["headless"] is True


def test_the_default_window_follows_the_display(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browsersearch, "default_headless", lambda: True)
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert harness.launches[0]["headless"] is True


# --- AC3: outcomes ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("screens", "options", "flags", "outcome", "code"),
    [
        ([UPLOAD, results()], {}, [], "ok", 0),
        ([UPLOAD, NONE], {}, [], "no_results", 0),
        ([UPLOAD, BLOCKED], {}, ["--headless"], "blocked", 3),
        ([UPLOAD, BLOCKED], {}, [], "blocked", 3),
        ([UPLOAD, CONSENT, CONSENT], {}, [], "consent", 3),
        ([UPLOAD, results()], {"loaded": False}, [], "timeout", 3),
        ([UPLOAD, Screen(page(None), "https://search.example.com/r")], {}, [], "parse_failed", 3),
        ([UPLOAD, results()], {"fail": "goto"}, [], "unavailable", 3),
        ([UPLOAD, results()], {"fail": "set_file"}, [], "unavailable", 3),
    ],
    ids=["ok", "no_results", "blocked-headless", "blocked-visible", "consent", "timeout",
         "parse_failed", "unavailable-goto", "unavailable-upload"],
)  # fmt: skip
def test_outcomes_and_exit_codes_each_with_an_envelope(
    harness: Harness, capsys: Any, screens: list[Screen], options: dict[str, Any],
    flags: list[str], outcome: str, code: int,
) -> None:  # fmt: skip
    session = harness.play(*screens, **options)
    got, out, err = search(harness, capsys, *flags)
    assert got == code, err
    info = result(harness).browser
    assert info is not None
    assert info.outcome == outcome
    assert f"outcome: {outcome}" in out
    if code:
        assert f"outcome {outcome}" in err
    page_existed = options.get("fail") != "goto"
    assert (info.page is not None) is page_existed
    assert (info.screenshot is not None) is page_existed
    assert session.closed
    if outcome == "consent":
        assert session.count("click_label") == 1  # one click, then the dialog stayed
    if outcome == "blocked" and flags:
        assert harness.sleeps == [0.0]  # headless: only the settle pause, then ends at once
    if outcome == "blocked" and not flags:
        assert len(harness.sleeps) > 1  # visible: waited for the person


def test_html_over_10_mib_is_not_saved_and_is_parse_failed(harness: Harness, capsys: Any) -> None:
    big = Screen(page("results", HITS, filler="x" * (10 * 1024 * 1024)), "https://s.example.com/r")
    harness.play(UPLOAD, big)
    code, _, _ = search(harness, capsys)
    assert code == ExitCode.UNAVAILABLE
    info = result(harness).browser
    assert info is not None
    assert (info.outcome, info.page) == ("parse_failed", None)
    assert info.screenshot is not None
    assert not list((harness.run.path / "search" / "browser").glob("*.html"))
    assert result(harness).candidates == []


def test_a_results_page_the_parser_reads_nothing_from_is_parse_failed(
    harness: Harness, capsys: Any
) -> None:
    harness.play(UPLOAD, results(hits=[]))
    code, _, _ = search(harness, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert result(harness).browser.outcome == "parse_failed"  # type: ignore[union-attr]


# --- AC4: consent click ----------------------------------------------------------------------


def test_one_consent_click_then_results_is_ok(harness: Harness, capsys: Any) -> None:
    consent = Screen(page("consent", buttons=("Reject all",)), "https://consent.example.com/")
    session = harness.play(UPLOAD, consent, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert result(harness).browser.outcome == "ok"  # type: ignore[union-attr]
    clicks = [args for call, args in session.calls if call == "click_label"]
    assert clicks == [fake_web.CONSENT_LABELS]


# --- AC5: the default view (M3-17) ----------------------------------------------------------


def test_nothing_but_consent_is_ever_clicked(harness: Harness, capsys: Any) -> None:
    session = harness.play(UPLOAD, results(buttons=("Exact matches", "Pages with this image")))
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert session.count("click_label") == 0


def test_the_file_goes_to_the_engines_input_after_the_upload_page_loaded(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fake_web, "FILE_INPUT", "input[name=encoded_image]")
    monkeypatch.setattr(browsersearch, "SETTLE_S", 0.05)
    session = harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert session.calls[1:3] == [("wait_loaded", browsersearch.WAIT_S), ("sleep", 0.05)]
    assert [call for call, _ in session.calls][:4] == ["goto", "wait_loaded", "sleep", "set_file"]
    selectors = [args[1] for call, args in session.calls if call == "set_file"]
    assert selectors == ["input[name=encoded_image]"]


def test_an_upload_page_that_does_not_load_is_timeout_without_upload(
    harness: Harness, capsys: Any
) -> None:
    session = harness.play(UPLOAD, results(), loaded=False)
    code, _, _ = search(harness, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert result(harness).browser.outcome == "timeout"  # type: ignore[union-attr]
    assert session.count("set_file") == 0


@dataclass
class GrowingSession(FakeSession):
    """The results page shows one more hit on each read, as Lens draws its tiles in steps."""

    reads: int = 0

    def content(self) -> str:
        html = super().content()
        if self.index == len(self.screens) - 1:
            self.reads += 1
            return page("results", HITS[: min(self.reads, len(HITS))])
        return html


def test_results_are_read_once_they_stop_growing(harness: Harness, capsys: Any) -> None:
    harness.session = GrowingSession([UPLOAD, results()])
    code, _, err = search(harness, capsys)
    assert code == 0, err
    pages = [c.page_url for c in result(harness).candidates]
    assert pages == ["https://news-a.org/flood", "https://blog-b.net/post", "https://site-c.com/p"]


def test_results_reaching_the_limit_are_read_at_once(harness: Harness, capsys: Any) -> None:
    many = [(f"https://site-{i}.org/p", None, f"T{i}") for i in range(30)]
    harness.play(UPLOAD, results(hits=many))
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert harness.sleeps == [0.0]  # only the settle pause before the upload: no re-reading
    assert len(result(harness).candidates) == 25


@dataclass
class FlickeringSession(FakeSession):
    """The results page alternates between one and two hits on every read, so its count never
    holds."""

    reads: int = 0

    def content(self) -> str:
        html = super().content()
        if self.index == len(self.screens) - 1:
            self.reads += 1
            return page("results", HITS[: 1 + self.reads % 2])
        return html


def test_results_that_never_settle_are_read_at_the_deadline(harness: Harness, capsys: Any) -> None:
    session = FlickeringSession([UPLOAD, results()])
    harness.session = session
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert result(harness).browser.outcome == "ok"  # type: ignore[union-attr]
    assert session.reads > 5  # re-read until the 0.2 s deadline, then used the page as shown


@dataclass
class SolvedLaterSession(FakeSession):
    """The verification page stays for `wait_reads` reads, then the results page shows."""

    wait_reads: int = 0

    def content(self) -> str:
        html = super().content()
        if html == BLOCKED.html and self.wait_reads > 0:
            self.wait_reads -= 1
            if self.wait_reads == 0:
                self._show((self.index or 0) + 1)
        return html


def test_a_person_gets_longer_than_one_wait_to_solve_a_verification_page(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter(range(10_000))  # each reading of the clock is one second later
    monkeypatch.setattr(browsersearch, "clock", lambda: float(next(clock)))
    monkeypatch.setattr(browsersearch, "WAIT_S", 45.0)
    monkeypatch.setattr(browsersearch, "VERIFY_WAIT_S", 120.0)
    harness.session = SolvedLaterSession([UPLOAD, BLOCKED, results()], wait_reads=60)
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert result(harness).browser.outcome == "ok"  # type: ignore[union-attr]


@pytest.mark.slow
def test_a_verification_page_not_solved_in_time_is_blocked(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter(range(10_000))
    monkeypatch.setattr(browsersearch, "clock", lambda: float(next(clock)))
    monkeypatch.setattr(browsersearch, "WAIT_S", 45.0)
    monkeypatch.setattr(browsersearch, "VERIFY_WAIT_S", 120.0)
    harness.session = SolvedLaterSession([UPLOAD, BLOCKED, results()], wait_reads=200)
    code, _, _ = search(harness, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert result(harness).browser.outcome == "blocked"  # type: ignore[union-attr]


# --- AC6, AC7: saved files and network -------------------------------------------------------


def test_page_and_screenshot_are_saved_and_listed(harness: Harness, capsys: Any) -> None:
    session = harness.play(UPLOAD, results())
    code, out, err = search(harness, capsys)
    assert code == 0, err
    sha8 = result(harness).subject.sha256[:8]
    info = result(harness).browser
    assert info is not None
    assert info.page is not None
    assert info.screenshot is not None
    assert info.page.path == f"search/browser/bing-{sha8}.html"
    assert info.screenshot.path == f"search/browser/bing-{sha8}.png"
    saved = harness.run.path / info.page.path
    assert saved.read_text("utf-8") == session.screens[1].html
    assert sha256_file(saved) == info.page.sha256
    assert ("screenshot", 20_000) in session.calls
    assert info.page.path in out
    assert info.screenshot.path in out
    assert "results are leads; fetch.py, match.py and firstseen.py check them" in out


def test_the_saved_page_has_no_footer_and_no_session_tokens(harness: Harness, capsys: Any) -> None:
    """B-115: the page is saved without the footer (Google's location line) and known token
    attributes; the candidates are read from the saved page and are the same."""
    page_html = results().html
    dirty = page_html.replace(
        "</body>",
        '<footer><span>From your IP address</span></footer><p data-ved="0ahU">x</p></body>',
    )
    assert dirty != page_html
    harness.play(UPLOAD, Screen(dirty, "https://search.example.com/results?id=1"))
    code, _, err = search(harness, capsys)
    assert code == 0, err
    info = result(harness).browser
    assert info is not None
    assert info.page is not None
    saved = (harness.run.path / info.page.path).read_text("utf-8")
    assert "From your IP address" not in saved
    assert "data-ved" not in saved
    assert "<p>x</p>" in saved
    assert sha256_file(harness.run.path / info.page.path) == info.page.sha256
    expected = browsersearch.results_of(fake_web, "bing", "ok", page_html, 25)[1]
    assert result(harness).candidates == expected


def test_network_lists_each_page_and_the_upload(harness: Harness, capsys: Any) -> None:
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    doc = output(harness)
    upload = harness.run.path / doc["result"]["upload"]["path"]
    saved = harness.run.path / doc["result"]["browser"]["page"]["path"]
    rows = [(r["method"], r["url"], r["status"], r["from_cache"], r["bytes"])
            for r in doc["network"]["requests"]]  # fmt: skip
    assert rows == [
        ("GET", "https://search.example.com/upload", 200, False, 0),
        ("POST", "https://search.example.com/upload", 302, False, upload.stat().st_size),
        ("GET", "https://search.example.com/results?id=1", 200, False, saved.stat().st_size),
    ]
    assert doc["network"]["used"] is True


def test_no_post_entry_when_the_browser_does_not_report_it(harness: Harness, capsys: Any) -> None:
    harness.play(UPLOAD, results(), report_post=False)
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert [r["method"] for r in output(harness)["network"]["requests"]] == ["GET", "GET"]


def test_only_the_upload_post_counts_the_upload_bytes() -> None:
    """A solved verification page is a second POST (M3-17: Google's `/sorry/index`); it sent no
    copy of the picture."""
    navs = [
        Navigation("GET", "https://www.google.com/?olud&hl=en", 200),
        Navigation("POST", "https://lens.google.com/v3/upload", 303),
        Navigation("GET", "https://www.google.com/sorry/index?continue=x", 429),
        Navigation("POST", "https://www.google.com/sorry/index", 302),
        Navigation("GET", "https://www.google.com/search?vsrid=1", 200),
    ]
    log = browsersearch.network_log(navs, page_bytes=900, upload_bytes=4321)
    assert [(r.method, r.bytes) for r in log.requests] == [
        ("GET", 0), ("POST", 4321), ("GET", 0), ("POST", 0), ("GET", 900),
    ]  # fmt: skip


# --- AC8: profile ----------------------------------------------------------------------------


def test_every_search_uses_a_temporary_profile(harness: Harness, capsys: Any) -> None:
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert harness.launches[0]["profile_dir"] is None
    assert not (harness.run.path.parent / ".irr-cache" / "browser-profile").exists()
    assert "fresh_profile" not in output(harness)["params"]


def test_fresh_profile_is_no_longer_an_option(harness: Harness, capsys: Any) -> None:
    code, _, _ = search(harness, capsys, "--fresh-profile")
    assert code == ExitCode.BAD_INPUT


# --- AC9: candidates -------------------------------------------------------------------------


def test_candidates_from_the_adapters_hits(harness: Harness, capsys: Any) -> None:
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    candidates = result(harness).candidates
    assert [c.id for c in candidates] == ["K1", "K2", "K3"]
    assert [c.rank for c in candidates] == [1, 2, 3]
    assert {(c.engine, c.imported, c.crawl_date) for c in candidates} == {("bing", False, None)}
    assert [c.page_url for c in candidates] == [
        "https://news-a.org/flood",
        "https://blog-b.net/post",  # host lowercased, fragment removed
        "https://site-c.com/p",  # the engine's own result dropped
    ]
    first, second = candidates[0].title, candidates[1].title
    assert first is not None
    assert second is not None
    assert (first.text, first.untrusted) == ("Flood in town", True)
    assert len(second.text) == 300


def test_limit_keeps_the_first_n(harness: Harness, capsys: Any) -> None:
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys, "--limit", "2")
    assert code == 0, err
    assert [c.id for c in result(harness).candidates] == ["K1", "K2"]
    assert output(harness)["params"]["limit"] == 2


@pytest.mark.parametrize("limit", ["0", "26"])
def test_limit_out_of_range_is_exit_2(harness: Harness, capsys: Any, limit: str) -> None:
    code, _, _ = search(harness, capsys, "--limit", limit)
    assert code == ExitCode.BAD_INPUT
    assert harness.launches == []


# --- AC11: upload consent and copy -----------------------------------------------------------


def test_without_allow_upload_exit_4_and_no_launch(harness: Harness, capsys: Any) -> None:
    code, _, err = cli(browsersearch.main, ["--run", str(harness.run.path), "--engine", "bing"],
                       capsys)  # fmt: skip
    assert code == ExitCode.REFUSED
    assert "--allow-upload" in err
    assert harness.launches == []
    assert not (harness.run.path / "search").exists()


def test_the_upload_is_always_a_fresh_metadata_free_copy(
    harness: Harness, capsys: Any, media: MediaFixtures
) -> None:
    sha8 = sha256_file(media.camera)[:8]
    stale = harness.run.path / "search" / "upload" / f"{sha8}.jpg"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(media.camera.read_bytes())  # carries EXIF and GPS
    session = harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys)
    assert code == 0, err
    assert session.uploaded is not None
    assert session.uploaded != media.camera.read_bytes()
    upload = result(harness).upload
    assert upload is not None
    assert upload.path == f"search/upload/{sha8}.jpg"
    assert sha256_bytes(session.uploaded) == upload.sha256
    assert metadata.read_metadata(stale, exiftool=None).capture.gps_lat is None
    with Image.open(stale) as img:
        assert not img.getexif()
        assert "xmp" not in img.info


def test_a_video_without_keyframes_is_exit_2(tmp_path: Path, harness: Harness, capsys: Any) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(FAKE_MP4)
    target = tmp_path / "runs2" / "20260101T000000Z-0000000b"
    code, _, err = cli(board.main, ["init", "--run", str(target), "--subject", str(video),
                                    "--context", "a clip"], capsys)  # fmt: skip
    assert code == 0, err
    harness.play(UPLOAD, results())
    argv = ["--run", str(target), "--engine", "bing", "--allow-upload"]
    code, _, err = cli(browsersearch.main, argv, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "keyframes" in err
    assert harness.launches == []


@requires_tool("ffmpeg", "ffprobe")
def test_a_video_uploads_its_first_keyframe(
    tmp_path: Path, harness: Harness, capsys: Any, media: MediaFixtures
) -> None:
    import intake

    assert media.video is not None
    target = tmp_path / "runs2" / "20260101T000000Z-0000000b"
    code, _, err = cli(board.main, ["init", "--run", str(target), "--subject",
                                    str(media.video), "--context", "a clip"], capsys)  # fmt: skip
    assert code == 0, err
    run = RunDir.open(target)
    assert cli(intake.main, ["--run", str(run.path)], capsys)[0] == 0
    session = harness.play(UPLOAD, results())
    code, _, err = cli(browsersearch.main, ["--run", str(run.path), "--engine", "bing",
                                            "--allow-upload"], capsys)  # fmt: skip
    assert code == 0, err
    doc = json.loads(next((run.path / "search").glob("browsersearch-bing-*.json")).read_text())
    keyframes = [ref["path"] for ref in doc["inputs"] if ref["path"].endswith("keyframes.json")]
    assert len(keyframes) == 1
    assert session.uploaded is not None
    with Image.open(run.path / doc["result"]["upload"]["path"]) as copy:
        assert copy.format == "JPEG"


# --- AC12: offline ---------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["flag", "env"])
def test_browser_mode_offline_is_exit_3_with_the_from_page_hint(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    extra = ["--offline"] if how == "flag" else []
    if how == "env":
        monkeypatch.setenv("IRR_OFFLINE", "1")
    code, _, err = search(harness, capsys, *extra)
    assert code == ExitCode.UNAVAILABLE
    assert "--from-page" in err
    assert harness.launches == []


# --- AC13: --from-page -----------------------------------------------------------------------


def saved_page(h: Harness, html: str, name: str = "saved/page.html") -> str:
    path = h.run.path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, "utf-8")
    return name


def from_page(h: Harness, capsys: Any, rel: str, *extra: str) -> tuple[int, str, str]:
    argv = ["--run", str(h.run.path), "--engine", "google-lens", "--from-page", rel, *extra]
    return cli(browsersearch.main, argv, capsys)


def test_from_page_parses_a_saved_page_without_a_browser(harness: Harness, capsys: Any) -> None:
    rel = saved_page(harness, page("results", HITS))
    code, _, err = from_page(harness, capsys, rel)
    assert code == 0, err
    assert harness.launches == []
    doc = output(harness, "google-lens")
    info = doc["result"]["browser"]
    assert info == {
        "parser": "fake-web/1", "browser": None, "browser_version": None, "headless": None,
        "outcome": "ok", "page": {"path": rel, "sha256": sha256_file(harness.run.path / rel)},
        "screenshot": None, "searches": None,
    }  # fmt: skip
    assert doc["result"]["mode"] == "browser"
    assert doc["result"]["upload"] is None
    assert doc["params"]["from_page"] == rel
    assert doc["network"] == {"used": False, "requests": []}
    assert len(doc["result"]["candidates"]) == 3
    assert {"path": rel, "sha256": info["page"]["sha256"]} in doc["inputs"]


def test_from_page_twice_gives_the_same_result(harness: Harness, capsys: Any) -> None:
    rel = saved_page(harness, page("results", HITS))
    results_seen = []
    for out in ("search/a.json", "search/b.json"):
        code, _, err = from_page(harness, capsys, rel, "--out", out)
        assert code == 0, err
        results_seen.append(json.loads((harness.run.path / out).read_text("utf-8"))["result"])
    assert results_seen[0] == results_seen[1]


def test_from_page_outcome_follows_the_page(harness: Harness, capsys: Any) -> None:
    rel = saved_page(harness, page("blocked"))
    code, _, _ = from_page(harness, capsys, rel)
    assert code == ExitCode.UNAVAILABLE
    assert output(harness, "google-lens")["result"]["browser"]["outcome"] == "blocked"


def test_from_page_outside_the_run_is_exit_4(harness: Harness, capsys: Any, tmp_path: Path) -> None:
    outside = tmp_path / "page.html"
    outside.write_text(page("results", HITS), "utf-8")
    code, _, _ = from_page(harness, capsys, str(outside))
    assert code == ExitCode.REFUSED


def test_a_missing_from_page_file_is_exit_2(harness: Harness, capsys: Any) -> None:
    code, _, _ = from_page(harness, capsys, "saved/none.html")
    assert code == ExitCode.BAD_INPUT


@pytest.mark.parametrize("flag", ["--allow-upload", "--headless"])
def test_from_page_with_a_browser_flag_is_exit_2(harness: Harness, capsys: Any, flag: str) -> None:
    rel = saved_page(harness, page("results", HITS))
    code, _, _ = from_page(harness, capsys, rel, flag)
    assert code == ExitCode.BAD_INPUT


# --- AC14: paths -----------------------------------------------------------------------------


@pytest.mark.parametrize("out", ["search/browser/x.json", "search/upload/x.json"])
def test_out_into_a_side_file_directory_is_exit_4(harness: Harness, capsys: Any, out: str) -> None:
    harness.play(UPLOAD, results())
    code, _, _ = search(harness, capsys, "--out", out)
    assert code == ExitCode.REFUSED
    assert harness.launches == []


# --- AC15: downstream ------------------------------------------------------------------------


@pytest.mark.parametrize("engine", ["bing", "google-lens"])
def test_the_envelope_feeds_fetch_and_traces_to_the_subject(
    harness: Harness, capsys: Any, engine: str
) -> None:
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys, engine=engine)
    assert code == 0, err
    path = next((harness.run.path / "search").glob(f"browsersearch-{engine}-*.json"))
    rel = harness.run.relative(path)
    requests, ref = fetch.candidate_requests(harness.run, rel, 10)
    assert {r.url for r in requests} >= {"https://news-a.org/flood", "https://img.news-a.org/f.jpg"}
    subject = load_board(harness.run).subject_files
    assert traces_to_subject(harness.run, ref.path, ref.sha256, subject)
    doc = output(harness, engine)
    assert doc["result"]["mode"] == "browser"
    target = doc["result"]["candidates"][0]
    assert reporter_origin(doc, target, "/result/candidates/0") == f"service:{engine}"


# --- AC16: compatibility ---------------------------------------------------------------------


def test_a_record_without_mode_and_browser_still_validates() -> None:
    old: dict[str, Any] = {
        "subject": {"path": "input/a.jpg", "sha256": "0" * 64},
        "upload": None,
        "links": [],
        "candidates": [],
        "engine": "manual",
    }
    parsed = RevsearchResult.model_validate(old)
    assert (parsed.mode, parsed.browser) == (None, None)


# --- AC18: contract --------------------------------------------------------------------------


def test_help_says_what_results_do_not_mean(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        browsersearch.build_parser().parse_args(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert (
        "results are leads, not evidence, and may show a similar picture rather than a copy; "
        "`no_results` is not evidence that no copy exists; "
        "`blocked`, `consent`, `timeout`, `parse_failed` and `text_search` say nothing about "
        "the picture"
    ) in text
    assert "text_search" in text.split("Exit codes:", 1)[1].split("; 4 ", 1)[0]  # exit 3
    assert "--allow-upload" in text


def test_playwright_is_pinned_in_one_header_and_pyproject() -> None:
    pin = f'"playwright=={PLAYWRIGHT_VERSION}"'
    assert pin in (REPO_ROOT / "pyproject.toml").read_text("utf-8")
    for script in sorted(SCRIPTS_DIR.glob("*.py")):
        header = script.read_text("utf-8").split("# ///", 2)[1]
        assert (pin in header) is (script.name == "browsersearch.py"), script.name


# --- The guard (ADR-0019 section 8) ----------------------------------------------------------


def test_the_guard_stops_a_real_launch_from_main(
    tmp_path: Path, media: MediaFixtures, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the real `find_browsers` result (or any choice when this machine has none) and the
    real `launch` replaced only by the conftest guard, main never starts a browser."""
    target = tmp_path / "runs" / "20260101T000000Z-0000000c"
    assert cli(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                            "--context", "x"], capsys)[0] == 0  # fmt: skip
    monkeypatch.delenv("IRR_OFFLINE", raising=False)
    found = find_browsers() or [CHROMIUM]
    monkeypatch.setattr(browsersearch, "find_browsers", lambda: found)
    with pytest.raises(AssertionError, match="real browser"):
        browsersearch.main(["--run", str(target), "--engine", "bing", "--allow-upload",
                            "--headless"])  # fmt: skip


def test_the_guard_also_stops_playwright_itself() -> None:
    with pytest.raises(AssertionError, match="real browser"):
        real_launch(CHROMIUM, headless=True, profile_dir=None)


def test_no_module_but_the_browser_layer_imports_playwright() -> None:
    importers = [
        p.relative_to(SCRIPTS_DIR).as_posix()
        for p in sorted(SCRIPTS_DIR.rglob("*.py"))
        if "import playwright" in p.read_text("utf-8") or "from playwright" in p.read_text("utf-8")
    ]
    assert importers == ["irr_common/browser.py"]


def test_from_page_drops_an_engine_thumbnail_as_image_url(harness: Harness, capsys: Any) -> None:
    """M3-20 AC12 (ADR-0020 section 4): a hit whose picture is the engine's thumbnail keeps its
    page and gets no image URL, so fetch.py fetches the page's own pictures."""
    hits = [("https://news-a.org/flood", "https://tbn.example.com/th?id=1", "Flood")]
    rel = saved_page(harness, page("results", hits))
    code, _, err = from_page(harness, capsys, rel)
    assert code == 0, err
    (candidate,) = output(harness, "google-lens")["result"]["candidates"]
    assert (candidate["page_url"], candidate["image_url"]) == ("https://news-a.org/flood", None)


# --- B-260 (M7-01 AC8): results lost by cleaning the saved page ----------------------------

BROWSER_PAGES = sorted((REPO_ROOT / "tests" / "fixtures" / "browser").glob("*/*.html"))


def test_a_result_inside_a_removed_container_is_warned_with_the_count(
    harness: Harness, capsys: Any
) -> None:
    """A live page whose results sit partly inside `#fbar` and a `<footer>`: the cleaned, saved
    page loses them; the envelope and the summary say how many."""
    hidden = page(
        "results", [("https://lost-a.org/p", None, "A"), ("https://lost-b.org/p", None, "B")]
    )
    inner = hidden[hidden.index('<a class="hit"') : hidden.index("</body>")]
    first, second = inner.split("</a>", 1)
    live = results().html.replace(
        "</body>", f'<div id="fbar">{first}</a></div><footer>{second}</footer></body>'
    )
    harness.play(UPLOAD, Screen(live, "https://search.example.com/results?id=1"))
    code, out, err = search(harness, capsys)
    assert code == 0, err
    warnings = output(harness)["warnings"]
    assert warnings[0].startswith("RESULT_PAGE_CLEAN_LOST: 2 candidate(s)")
    assert "RESULT_PAGE_CLEAN_LOST: 2 candidate(s)" in out
    # the candidates are the saved page's, as before (the verdict path is unchanged)
    assert [c.page_url for c in result(harness).candidates] == [
        "https://news-a.org/flood",
        "https://blog-b.net/post",
        "https://site-c.com/p",
    ]
    assert browsersearch.clean_lost(fake_web, "bing", live, 25) == 2


def test_no_warning_when_cleaning_loses_nothing(harness: Harness, capsys: Any) -> None:
    harness.play(UPLOAD, results())
    code, out, err = search(harness, capsys)
    assert code == 0, err
    assert not any(w.startswith("RESULT_PAGE_CLEAN_LOST") for w in output(harness)["warnings"])
    assert "RESULT_PAGE_CLEAN_LOST" not in out


def test_tokens_alone_lose_no_candidate() -> None:
    """Cutting token attributes leaves every result in place: no warning."""
    live = results().html.replace('<a class="hit"', '<a data-ved="0ahU" ping="/x" class="hit"')
    assert browsersearch.clean_lost(fake_web, "bing", live, 25) == 0


@pytest.mark.parametrize("path", BROWSER_PAGES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_fixture_page_loses_no_candidate(path: Path) -> None:
    engine = path.parent.name
    adapter = {"bing": bing_web, "google-lens": lens_web}[engine]
    assert browsersearch.clean_lost(adapter, engine, path.read_text("utf-8"), 25) == 0


def test_fixture_pages_are_found() -> None:
    assert {p.parent.name for p in BROWSER_PAGES} == {"bing", "google-lens"}


def test_a_cleaning_that_loses_every_result_is_still_warned(harness: Harness, capsys: Any) -> None:
    """Every result inside `#fbar`: the saved page reads none (`parse_failed`), and the warning
    says that cleaning lost them, not only that the parser read nothing."""
    hits = page("results", HITS)
    inner = hits[hits.index('<a class="hit"') : hits.index("</body>")]
    live = page("results").replace("</body>", f'<div id="fbar">{inner}</div></body>')
    harness.play(UPLOAD, Screen(live, "https://search.example.com/results?id=1"))
    _, out, _ = search(harness, capsys)  # parse_failed has its own exit code (AC above)
    assert result(harness).browser.outcome == "parse_failed"  # type: ignore[union-attr]
    warnings = output(harness)["warnings"]
    assert warnings[0].startswith("RESULT_PAGE_CLEAN_LOST: 3 candidate(s)")
    assert "the page shows results but the parser read none" in warnings
    assert "RESULT_PAGE_CLEAN_LOST: 3 candidate(s)" in out


# --- M8-08: Bing's text-search answer --------------------------------------------------------

TEXT = Screen(page("text_search"), "https://search.example.com/images?q=label")


def rows(h: Harness) -> list[tuple[str, str, int]]:
    return [(r["method"], r["url"], r["bytes"]) for r in output(h)["network"]["requests"]]


def test_m8_08_a_text_search_answer_is_searched_again_in_a_new_profile(
    harness: Harness, capsys: Any
) -> None:
    """AC3: a text-search page, then results: `ok` with the second search's candidates, page
    and screenshot, `searches: 2`, one warning, two launches with a temporary profile each, and
    both searches' navigations with each upload at the copy's size."""
    first, second = harness.play_each([UPLOAD, TEXT], [UPLOAD, results()])
    code, out, err = search(harness, capsys)
    assert code == 0, err
    doc = output(harness)
    info = result(harness).browser
    assert info is not None
    assert (info.outcome, info.searches) == ("ok", 2)
    assert len(result(harness).candidates) == 3
    assert result(harness).candidates[0].page_url == "https://news-a.org/flood"
    assert info.page is not None
    assert info.screenshot is not None
    saved = (harness.run.path / info.page.path).read_text("utf-8")
    assert 'content="results"' in saved
    assert doc["warnings"] == [browsersearch.REPEAT_WARNING.format(n=1, m=3)]
    assert [launch["profile_dir"] for launch in harness.launches] == [None, None]
    assert first.closed
    assert second.closed
    assert first.uploaded == second.uploaded is not None
    upload = (harness.run.path / doc["result"]["upload"]["path"]).stat().st_size
    page_bytes = (harness.run.path / info.page.path).stat().st_size
    assert rows(harness) == [
        ("GET", "https://search.example.com/upload", 0),
        ("POST", "https://search.example.com/upload", upload),
        ("GET", "https://search.example.com/images?q=label", 0),
        ("GET", "https://search.example.com/upload", 0),
        ("POST", "https://search.example.com/upload", upload),
        ("GET", "https://search.example.com/results?id=1", page_bytes),
    ]
    assert "searches: 2" in out


def test_m8_08_three_text_search_answers_end_text_search_and_no_fourth_search(
    harness: Harness, capsys: Any
) -> None:
    """AC3: three text-search pages: `text_search`, `searches: 3`, exit 3, two warnings, three
    launches and three uploads; a fourth session is never started."""
    sessions = harness.play_each(*([UPLOAD, TEXT] for _ in range(4)))
    code, out, err = search(harness, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert "outcome text_search" in err
    info = result(harness).browser
    assert info is not None
    assert (info.outcome, info.searches) == ("text_search", 3)
    assert result(harness).candidates == []
    assert info.page is not None
    assert output(harness)["warnings"] == [
        browsersearch.REPEAT_WARNING.format(n=n, m=3) for n in (1, 2)
    ]
    assert len(harness.launches) == 3
    assert all(session.closed for session in sessions[:3])
    assert sessions[3].calls == []
    upload = (harness.run.path / output(harness)["result"]["upload"]["path"]).stat().st_size
    assert [b for m, _, b in rows(harness) if m == "POST"] == [upload] * 3
    assert "outcome: text_search" in out


@pytest.mark.parametrize(
    ("screens", "options", "flags", "outcome"),
    [
        ([UPLOAD, BLOCKED], {}, ["--headless"], "blocked"),
        ([UPLOAD, CONSENT, CONSENT], {}, [], "consent"),
        ([UPLOAD, results()], {"loaded": False}, [], "timeout"),
        ([UPLOAD, Screen(page(None), "https://search.example.com/r")], {}, [], "parse_failed"),
        ([UPLOAD, results()], {"fail": "goto"}, [], "unavailable"),
        ([UPLOAD, results()], {}, [], "ok"),
        ([UPLOAD, NONE], {}, [], "no_results"),
    ],
    ids=["blocked", "consent", "timeout", "parse_failed", "unavailable", "ok", "no_results"],
)  # fmt: skip
def test_m8_08_no_other_outcome_searches_again(
    harness: Harness, capsys: Any, screens: list[Screen], options: dict[str, Any],
    flags: list[str], outcome: str,
) -> None:  # fmt: skip
    """AC3: any other outcome ends the call after one search (`searches: 1`, one launch)."""
    harness.play_each(screens, [UPLOAD, results()])
    harness.queue[0] = FakeSession(list(screens), **options)
    search(harness, capsys, *flags)
    info = result(harness).browser
    assert info is not None
    assert (info.outcome, info.searches) == (outcome, 1)
    assert len(harness.launches) == 1
    assert output(harness)["warnings"] == []


def test_m8_08_a_text_search_answer_ends_the_wait_at_once(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC4: no poll after the upload: the only pauses are each search's settle pause."""
    monkeypatch.setattr(browsersearch, "SETTLE_S", 0.05)
    harness.play_each(*([UPLOAD, TEXT] for _ in range(3)))
    search(harness, capsys)
    assert harness.sleeps == [0.05, 0.05, 0.05]


def test_m8_08_a_browser_that_does_not_start_again_keeps_the_text_search(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repeat whose browser does not start ends the call with what it had."""
    harness.play_each([UPLOAD, TEXT])

    def launch_once(choice: BrowserChoice, *, headless: bool, profile_dir: Path | None) -> Any:
        if harness.launches:
            raise browser_layer.BrowserStartError("Executable doesn't exist")
        return harness.launch(choice, headless=headless, profile_dir=profile_dir)

    monkeypatch.setattr(browser_layer, "launch", launch_once)
    code, _, _ = search(harness, capsys)
    assert code == ExitCode.UNAVAILABLE
    info = result(harness).browser
    assert info is not None
    assert (info.outcome, info.searches) == ("text_search", 1)
    (warning,) = output(harness)["warnings"]  # no "searched again": no second search ran
    assert warning.startswith("search 2: chrome did not start again")


def test_m8_08_an_unsaved_last_page_leaves_no_earlier_page(harness: Harness, capsys: Any) -> None:
    """The kept page is the last search's: when that one is not saved (over 10 MiB), the
    earlier search's page does not stay behind."""
    big = Screen(page("results", HITS, filler="x" * (10 * 1024 * 1024)), "https://s.example.com/r")
    harness.play_each([UPLOAD, TEXT], [UPLOAD, big])
    search(harness, capsys)
    info = result(harness).browser
    assert info is not None
    assert (info.outcome, info.page, info.searches) == ("parse_failed", None, 2)
    assert not list((harness.run.path / "search" / "browser").glob("*.html"))


def test_m8_08_a_lens_search_searches_once(harness: Harness, capsys: Any) -> None:
    """AC5."""
    harness.play(UPLOAD, results())
    code, _, err = search(harness, capsys, engine="google-lens")
    assert code == 0, err
    assert result(harness, "google-lens").browser.searches == 1  # type: ignore[union-attr]


def test_m8_08_a_record_without_searches_still_validates() -> None:
    """AC6: a browser record written before M8-08."""
    old = {"parser": "bing-web/1", "browser": "chrome", "browser_version": "156",
           "headless": False, "outcome": "parse_failed", "page": None,
           "screenshot": None}  # fmt: skip
    assert BrowserSearch.model_validate(old).searches is None
    with pytest.raises(ValueError, match="less than or equal to 3"):
        BrowserSearch.model_validate({**old, "searches": 4})


def test_m8_08_from_page_reads_the_text_search_fixture(
    harness: Harness, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC8: the fixture parsed with --from-page: `text_search`, `searches: null`, exit 3, no
    browser."""
    monkeypatch.setitem(browsersearch.ADAPTERS, "bing", bing_web)
    fixture = REPO_ROOT / "tests" / "fixtures" / "browser" / "bing" / "text-search.html"
    rel = saved_page(harness, fixture.read_text("utf-8"), "search/browser/bing-person.html")
    argv = ["--run", str(harness.run.path), "--engine", "bing", "--from-page", rel]
    code, _, err = cli(browsersearch.main, argv, capsys)
    assert code == ExitCode.UNAVAILABLE
    assert "outcome text_search" in err
    info = result(harness).browser
    assert info is not None
    assert (info.outcome, info.searches, info.parser) == ("text_search", None, "bing-web/2")
    assert harness.launches == []
