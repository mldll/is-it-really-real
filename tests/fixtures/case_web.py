"""A synthetic web for regression cases, and the recorder of its answers (task M6-04).

A case generator (`tests/fixtures/case_<id>.py`) describes its pages, pictures and archive
captures as a `FakeWeb` under RFC 2606 domains and calls `record_answers`. The recorder runs
commands of the skill's scripts in this process, online, with every `HttpClient` sent to the
fake web through an `httpx.MockTransport` (no socket opens) and recording each answer into the
case's `recorded/` directory, in the replay format of `tests/fixtures/http/README.md`.

Two uses:

- **Before a dogfooding session** (`--session`): the generator runs a reference pipeline (the
  commands the procedure leads to) and asks for every Open-Meteo window an agent could choose
  (`weather_windows`), so the session finds its answers offline (`IRR_OFFLINE=1`,
  `IRR_HTTP_FIXTURES=<case>/recorded`).
- **After it** (the default): the recorder replays the case's own `case.json` pipeline, so
  `recorded/` holds exactly the answers the case uses (every recording is replayed, none is
  missing). The fake web is deterministic, so both give the same bytes for one request.

Licence: the project's (MIT); every page and picture is synthetic.
"""

import base64
import contextlib
import hashlib
import json
import os
import sys
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "is-it-really-real" / "scripts"
for _path in (SCRIPTS, ROOT / "scripts" / "dev", ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import run_case  # noqa: E402
from irr_common import http, openmeteo  # noqa: E402
from irr_common.context_model import WeatherRequest  # noqa: E402

PUBLIC_IP = "93.184.216.34"
CDX_HEADER = ["timestamp", "statuscode", "digest"]
ENTRY_FORMAT = "irr.http-entry/1"


def page(title: str, paragraphs: list[str], *, published: str | None = None,
         images: list[str] | None = None,
         reviews: list[dict[str, Any]] | None = None) -> httpx.Response:  # fmt: skip
    """An HTML page with a title, paragraphs, optional publication date, pictures and
    ClaimReview markup (one JSON-LD object per review)."""
    meta = f'<meta property="article:published_time" content="{published}">' if published else ""
    body = "".join(f"<p>{text}</p>" for text in paragraphs)
    pictures = "".join(f'<img src="{src}" alt="">' for src in images or [])
    markup = "".join(f'<script type="application/ld+json">{json.dumps(review)}</script>'
                     for review in reviews or [])  # fmt: skip
    html = (f"<!doctype html><html><head><title>{title}</title>{meta}{markup}</head>"
            f"<body><h1>{title}</h1>{pictures}{body}</body></html>")  # fmt: skip
    return httpx.Response(200, content=html.encode("utf-8"),
                          headers={"content-type": "text/html; charset=utf-8"})  # fmt: skip


def image(data: bytes, media_type: str) -> httpx.Response:
    return httpx.Response(200, content=data, headers={"content-type": media_type})


def sha1_base32(data: bytes) -> str:
    return base64.b32encode(hashlib.sha1(data).digest()).decode()  # noqa: S324 - Wayback digest


def weather_body(lat: float, lon: float, start: str, end: str) -> dict[str, Any]:
    """An Open-Meteo archive answer: mild, dry, partly cloudy hours from `start` to `end`."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    hours = []
    moment = datetime(first.year, first.month, first.day)
    while moment.date() <= last:
        hours.append(moment)
        moment += timedelta(hours=1)
    count = len(hours)
    return {
        "latitude": lat, "longitude": lon, "generationtime_ms": 0.1, "utc_offset_seconds": 0,
        "timezone": "UTC", "timezone_abbreviation": "GMT", "elevation": 400.0,
        "hourly_units": {"time": "iso8601", **openmeteo.UNITS},
        "hourly": {
            "time": [h.strftime("%Y-%m-%dT%H:%M") for h in hours],
            "temperature_2m": [round(12 + 6 * ((h.hour - 4) % 24 < 12), 1) for h in hours],
            "precipitation": [0.0] * count, "rain": [0.0] * count, "snowfall": [0.0] * count,
            "snow_depth": [0.0] * count, "cloud_cover": [40] * count, "weather_code": [2] * count,
            "is_day": [1 if 5 <= h.hour < 19 else 0 for h in hours],
        },
    }  # fmt: skip


@dataclass
class FakeWeb:
    """Pages and pictures by URL, Wayback captures by URL (timestamp and bytes), and the
    Open-Meteo archive (any window). Robots files are absent (404), the availability API
    holds nothing; any other request fails the recording."""

    routes: dict[str, httpx.Response] = field(default_factory=dict)
    captures: dict[str, tuple[str, bytes]] = field(default_factory=dict)

    def answer(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.url.host == "web.archive.org":
            query = parse_qs(urlsplit(url).query)
            rows = []
            capture = self.captures.get(query["url"][0])
            if capture is not None:
                digest = sha1_base32(capture[1])
                wanted = [f[7:] for f in query.get("filter", []) if f.startswith("digest:")]
                if not wanted or wanted[0] == digest:
                    rows = [[capture[0], "200", digest]]
            return httpx.Response(200, json=[CDX_HEADER, *rows] if rows else [])
        if request.url.host == "archive.org":
            return httpx.Response(200, json={"archived_snapshots": {}})
        if url.startswith(openmeteo.ARCHIVE_URL):
            q = parse_qs(urlsplit(url).query)
            return httpx.Response(200, json=weather_body(
                float(q["latitude"][0]), float(q["longitude"][0]), q["start_date"][0],
                q["end_date"][0]))  # fmt: skip
        if url in self.routes:
            return self.routes[url]
        if url.endswith("/robots.txt"):
            return httpx.Response(404, content=b"not found")
        raise AssertionError(f"the fake web has no answer for {url}")


@contextlib.contextmanager
def online(web: FakeWeb, record_dir: Path, cache: Path) -> Iterator[None]:
    """Every HttpClient made while active is online, answered by `web` and recorded."""
    original = http.HttpClient.__init__
    original_throttle = http.Throttle.__init__

    def init(self: http.HttpClient, cache_dir: Path, *args: Any, **kwargs: Any) -> None:
        kwargs.update(offline=False, transport=httpx.MockTransport(web.answer),
                      resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None,
                      record_dir=record_dir, fixtures_dir=None)  # fmt: skip
        original(self, cache, *args, **kwargs)

    def throttle(self: http.Throttle, *args: Any, **kwargs: Any) -> None:
        kwargs["enabled"] = False
        original_throttle(self, *args, **kwargs)

    saved = {name: os.environ.pop(name, None) for name in ("IRR_OFFLINE", "IRR_HTTP_FIXTURES")}
    http.HttpClient.__init__ = init  # type: ignore[method-assign]
    http.Throttle.__init__ = throttle  # type: ignore[method-assign]
    try:
        yield
    finally:
        http.HttpClient.__init__ = original  # type: ignore[method-assign]
        http.Throttle.__init__ = original_throttle  # type: ignore[method-assign]
        for name, value in saved.items():
            if value is not None:
                os.environ[name] = value


def clear_answers(recorded: Path) -> None:
    """Remove the recorded HTTP answers of `recorded/`, keeping its input files."""
    for entry in recorded.glob("*.json"):
        try:
            data = json.loads(entry.read_text("utf-8"))
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("format") == ENTRY_FORMAT:
            entry.unlink()
            entry.with_suffix(".body").unlink(missing_ok=True)


def record_answers(case_dir: Path, web: FakeWeb, case: dict[str, Any],
                   extra: Callable[[http.HttpClient], None] | None = None) -> int:  # fmt: skip
    """Run `case`'s main scenario (a `case.json` object) online against `web`, recording every
    answer into `case_dir/recorded/` (old answers removed first); then `extra` with one more
    recording client. Returns the number of recorded answers. A failed command or a request the
    web cannot answer raises."""
    recorded = case_dir / "recorded"
    clear_answers(recorded)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        trial = work / case_dir.name
        trial.mkdir()
        Path(trial / "recorded").symlink_to(recorded, target_is_directory=True)
        given = case.get("input", {}).get("text")  # a claims case's text
        for name in (run_case.DRAFT_FILE, run_case.NOTE_FILE, *([given] if given else [])):
            if (case_dir / name).is_file():
                (trial / name).write_bytes((case_dir / name).read_bytes())
        (trial / "case.json").write_text(json.dumps(case), "utf-8")
        loaded = run_case.load_case(trial)
        subject = run_case.subject_file(loaded, trial, work / "media")
        main = run_case.scenarios(loaded)[0]
        with online(web, recorded, work / "cache"):
            outcome = run_case.run_scenario(loaded, trial, main, subject, work / "runs")
            if extra is not None:
                extra(http.HttpClient(work / "cache"))
        if outcome.problem is not None and outcome.problem.startswith("command failed"):
            raise RuntimeError(f"{case_dir.name}: {outcome.problem}")
    return sum(1 for p in recorded.glob("*.json")
               if json.loads(p.read_text("utf-8")).get("format") == ENTRY_FORMAT)  # fmt: skip


def weather_windows(lats: list[float], lons: list[float], starts: list[str],
                    ends: list[str]) -> Callable[[http.HttpClient], None]:  # fmt: skip
    """Ask the archive for every combination (pre-session recordings only)."""

    def ask(client: http.HttpClient) -> None:
        for lat in lats:
            for lon in lons:
                for start in starts:
                    for end in ends:
                        request = WeatherRequest(lat=lat, lon=lon, start_date=start,
                                                           end_date=end)  # fmt: skip
                        openmeteo.fetch(client, request)

    return ask


def bing_page(tiles: list[tuple[str, str, str]]) -> str:
    """A Bing Visual Search result page (the markup `irr_common/engines/bing_web.py` reads):
    one tile per (page URL, picture URL, title), in reading order."""
    from html import escape
    from urllib.parse import quote

    cells = []
    for index, (page_url, image_url, title) in enumerate(tiles):
        link = f"/images/search?view=detailV2&mediaurl={quote(image_url, safe='')}"
        data = {"dm": urlsplit(page_url).hostname, "purl": page_url, "t": title, "url": link}
        cells.append(
            f'<div class="iacfmit" style="width:15.0000%;height:180px;left:0.0000%;'
            f'top:{index * 252}px;" role="listitem"><div class="mimg"><a m="'
            f'{escape(json.dumps(data))}" class="iacf_imglnk"><div class="iacfimgc"></div></a>'
            f'</div><div class="iacf_info"><div class="iacf_tt"><a>{escape(title)}</a></div>'
            "</div></div>"
        )
    return ("<!doctype html><html><head><title>Bing Visual Search</title></head><body>"
            '<div class="vs_tab"><a>Overview</a></div><div id="i_results">'
            + "".join(cells) + "</div></body></html>")  # fmt: skip


def main_for(case_dir: Path, web: Callable[[], FakeWeb], reference: dict[str, Any],
             session_extra: Callable[[http.HttpClient], None] | None,
             write_inputs: Callable[[Path], None]) -> int:  # fmt: skip
    """The command line of a case generator: `--session` records the reference pipeline and
    `session_extra` for a dogfooding session; otherwise the case's `case.json` pipeline."""
    session = "--session" in sys.argv[1:]
    recorded = case_dir / "recorded"
    recorded.mkdir(parents=True, exist_ok=True)
    write_inputs(recorded)
    if session or not (case_dir / "case.json").is_file():
        count = record_answers(case_dir, web(), reference, session_extra)
        what = "reference pipeline (for a dogfooding session)"
    else:
        case = json.loads((case_dir / "case.json").read_text("utf-8"))
        count = record_answers(case_dir, web(), case)
        what = "case.json pipeline"
    print(f"recorded {count} answers of the {what} into {recorded.relative_to(ROOT)}")
    return 0
