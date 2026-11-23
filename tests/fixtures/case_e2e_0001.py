"""Recorded answers and inputs of the regression case `cases/e2e-0001` (task M6-04).

Out of context: a picture shared on 3 June 2025 as "yesterday's flood in Lausanne". The person
saved Bing's result page (`recorded/bing-results.html`, the markup the Bing parser reads); its
first tile is the same picture (the quality-60 re-encoding, `recompressed.jpg`) on a page of
`example.org` archived in April 2016; the second a half-size repost (`resized.jpg`) on
`example.net` archived on 3 June 2025; the third an unrelated picture (`different.jpg`). The
subject is `no_meta.jpg` (the camera pixels without metadata), from
`tests/fixtures/make_fixtures.py`. Every page and picture is synthetic, under RFC 2606
domains; licence: the project's (MIT).

Regenerate (after a change to what the scripts request), from `case.json`:
    uv run python -m tests.fixtures.case_e2e_0001
Before a dogfooding session (reference pipeline and every plausible weather window):
    uv run python -m tests.fixtures.case_e2e_0001 --session
"""

from pathlib import Path

from tests.fixtures.case_web import (
    FakeWeb,
    bing_page,
    image,
    main_for,
    page,
    weather_windows,
)
from tests.fixtures.make_fixtures import make_all

CASE = Path(__file__).resolve().parents[2] / "cases" / "e2e-0001"
EARLIER_PAGE = "https://www.example.org/news/2016/04/river-flood"
EARLIER_IMAGE = "https://static.example.org/2016/04/flood-river.jpg"
REPOST_PAGE = "https://forum.example.net/t/flood-pictures/88"
REPOST_IMAGE = "https://forum.example.net/uploads/flood.jpg"
OTHER_PAGE = "https://photos.example.com/river-landscape"
OTHER_IMAGE = "https://photos.example.com/img/river.jpg"
CONTEXT = 'Posted on 3 June 2025: "Yesterday\'s flood in Lausanne. The river burst its banks."'
SAVED_PAGE = "bing-results.html"


def web() -> FakeWeb:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        media = make_all(Path(tmp))
        earlier = media.recompressed.read_bytes()
        repost = media.resized.read_bytes()
        other = media.different.read_bytes()
    return FakeWeb(
        routes={
            EARLIER_PAGE: page(
                "River floods the old town",
                ["Water reached the market square on Tuesday morning.", "Photo: the newsroom."],
                published="2016-04-12T07:30:00Z",
            ),
            EARLIER_IMAGE: image(earlier, "image/jpeg"),
            REPOST_PAGE: page("Flood pictures", ["Seen today, what a mess."]),
            REPOST_IMAGE: image(repost, "image/jpeg"),
            OTHER_PAGE: page("River landscape", ["A quiet river in spring."]),
            OTHER_IMAGE: image(other, "image/jpeg"),
        },
        captures={
            EARLIER_IMAGE: ("20160412093000", earlier),
            REPOST_IMAGE: ("20250603081500", repost),
        },
    )


def write_inputs(recorded: Path) -> None:
    tiles = [
        (EARLIER_PAGE, EARLIER_IMAGE, "River floods the old town"),
        (REPOST_PAGE, REPOST_IMAGE, "Flood pictures"),
        (OTHER_PAGE, OTHER_IMAGE, "River landscape"),
    ]
    (recorded / SAVED_PAGE).write_text(bing_page(tiles), "utf-8")


REFERENCE = {
    "id": "e2e-0001", "title": "reference pipeline", "offline": True,
    "media": [{"fixture": "no_meta", "license": "MIT"}],
    "claimed_context": CONTEXT, "settings": {"report": "strict"},
    "claims": [
        {"kind": "time", "text": "The picture was taken on 2 June 2025.",
         "value": {"start": "2025-06-02T00:00:00+02:00", "end": "2025-06-02T23:59:59+02:00"}},
        {"kind": "place", "text": "The picture was taken in Lausanne.",
         "value": {"lat": 46.52, "lon": 6.63, "radius_m": 10000, "name": "Lausanne"}},
    ],
    "files": [{"from": SAVED_PAGE, "to": "search/browser/bing-3f4254b2.html"}],
    "pipeline": [
        ["intake.py", "--run", "{run}"],
        ["browsersearch.py", "--run", "{run}", "--engine", "bing", "--from-page",
         "search/browser/bing-3f4254b2.html"],
        ["fetch.py", "--run", "{run}", "--candidates",
         "search/browsersearch-bing-3f4254b2.json"],
        ["match.py", "--run", "{run}"],
        ["factcheck.py", "links", "--run", "{run}", "--query", "Lausanne flood river"],
        ["firstseen.py", "--run", "{run}", "--match", "match/match-3f4254b2.json"],
    ],
    "expected": {"verdict": "UNVERIFIED", "key_gates": []},
}  # fmt: skip

SESSION_WEATHER = weather_windows(
    [46.5], [6.6, 6.7], ["2025-05-29", "2025-05-30", "2025-05-31"], ["2025-06-01", "2025-06-02"]
)


def main() -> int:
    return main_for(CASE, web, REFERENCE, SESSION_WEATHER, write_inputs)


if __name__ == "__main__":
    raise SystemExit(main())
