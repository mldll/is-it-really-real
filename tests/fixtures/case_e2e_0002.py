"""Recorded answers and inputs of the regression case `cases/e2e-0002` (task M6-04).

AI-generated: a picture shared on 15 October 2025 as "last night's storm over the harbour in
Sète" carries the SDXL generator watermark (`tests/fixtures/watermarks/sdxl-diffusers.png`,
M4-04). The person searched by hand and saved the result links (`recorded/results.txt`): the
same file on a gallery page of `example.net` that states it was generated with Stable
Diffusion XL, archived in August 2023, and a JPEG repost on `example.org` archived on
15 October 2025, whose page was updated with its creator's statement that it was generated with
AI (an outside source independent of the gallery, EVIDENCE-RULES 8.1 step 2). Every page is
synthetic, under RFC 2606 domains; licence: the project's (MIT).

Regenerate (after a change to what the scripts request), from `case.json`:
    uv run python -m tests.fixtures.case_e2e_0002
Before a dogfooding session (reference pipeline and every plausible weather window):
    uv run python -m tests.fixtures.case_e2e_0002 --session
"""

import io
from pathlib import Path

from PIL import Image

from tests.fixtures.case_web import FakeWeb, image, main_for, page, weather_windows

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "cases" / "e2e-0002"
SUBJECT = ROOT / "tests" / "fixtures" / "watermarks" / "sdxl-diffusers.png"
GALLERY_PAGE = "https://gallery.example.net/ai-art/harbour-storm"
GALLERY_IMAGE = "https://gallery.example.net/media/harbour-storm.png"
REPOST_PAGE = "https://blog.example.org/2025/10/storm-in-the-harbour"
REPOST_IMAGE = "https://blog.example.org/img/storm.jpg"
CONTEXT = (
    'Posted on 15 October 2025: "Last night\'s storm over the harbour in Sète. Incredible photo!"'
)
RESULTS = "results.txt"


def repost_bytes() -> bytes:
    buffer = io.BytesIO()
    with Image.open(SUBJECT) as picture:
        picture.convert("RGB").save(buffer, "JPEG", quality=85)
    return buffer.getvalue()


def web() -> FakeWeb:
    original = SUBJECT.read_bytes()
    repost = repost_bytes()
    return FakeWeb(
        routes={
            GALLERY_PAGE: page(
                "Harbour storm",
                [
                    "A digital artwork of a storm over a small harbour.",
                    "This picture was generated with Stable Diffusion XL from a text prompt.",
                ],
                published="2023-08-02T18:00:00Z",
            ),
            GALLERY_IMAGE: image(original, "image/png"),
            REPOST_PAGE: page(
                "Storm in the harbour",
                [
                    "Last night's storm over the harbour, shared by a reader.",
                    "Update, 16 October: the picture's creator says it was generated with AI "
                    "from a text prompt.",
                ],
                published="2025-10-15T09:00:00Z",
            ),
            REPOST_IMAGE: image(repost, "image/jpeg"),
        },
        captures={
            GALLERY_IMAGE: ("20230803101500", original),
            REPOST_IMAGE: ("20251015120000", repost),
        },
    )


def write_inputs(recorded: Path) -> None:
    lines = [f"{GALLERY_PAGE}\t{GALLERY_IMAGE}", f"{REPOST_PAGE}\t{REPOST_IMAGE}"]
    (recorded / RESULTS).write_text("\n".join(lines) + "\n", "utf-8")


REFERENCE = {
    "id": "e2e-0002", "title": "reference pipeline", "offline": True,
    "media": [{"fixture": "watermarks/sdxl-diffusers.png", "license": "MIT"}],
    "claimed_context": CONTEXT, "settings": {"report": "strict"},
    "claims": [
        {"kind": "time", "text": "The picture was taken on the night of 14 October 2025.",
         "value": {"start": "2025-10-14T18:00:00+02:00", "end": "2025-10-15T06:00:00+02:00"}},
        {"kind": "place", "text": "The picture was taken in the harbour of Sète.",
         "value": {"lat": 43.40, "lon": 3.69, "radius_m": 3000, "name": "Sète"}},
    ],
    "pipeline": [
        ["intake.py", "--run", "{run}"],
        ["revsearch.py", "import", "--run", "{run}", "--engine", "manual", "--results",
         "{recorded}/results.txt"],
        ["fetch.py", "--run", "{run}", "--candidates", "search/revsearch-manual-2ad9fc9d.json"],
        ["match.py", "--run", "{run}"],
        ["firstseen.py", "--run", "{run}", "--match", "match/match-2ad9fc9d.json"],
        ["aigen.py", "--run", "{run}"],
    ],
    "expected": {"verdict": "UNVERIFIED", "key_gates": []},
}  # fmt: skip

SESSION_WEATHER = weather_windows(
    [43.4], [3.6, 3.7], ["2025-10-10", "2025-10-11", "2025-10-12"], ["2025-10-14", "2025-10-15"]
)


def main() -> int:
    return main_for(CASE, web, REFERENCE, SESSION_WEATHER, write_inputs)


if __name__ == "__main__":
    raise SystemExit(main())
