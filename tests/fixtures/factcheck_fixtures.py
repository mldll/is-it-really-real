"""Fixtures for `factcheck.py` and the ClaimReview reading of `fetch.py` (M5-03).

**API answers are WRITTEN, not recorded.** They follow the Fact Check Tools API's discovery
document (`v1alpha1`, revision 20261108: `claims:search` answers `claims[*]`,
`claims:imageSearch` answers `results[*].claim`) and the error format observed in M5-00 (403
without a key, 400 `API_KEY_INVALID` with a wrong one). No request was made to
`factchecktools.googleapis.com` for them (`docs/dev/WORKFLOW.md`, "API keys"); M5-07 records
real answers. They are written through `HttpClient`'s own recording path (`record_dir`) from an
`httpx.MockTransport`, so they are in the replay format of `tests/fixtures/http/README.md`.
The key used here, `TEST_KEY`, must never appear in the recorded bytes (headers are never
stored).

Review pages (`tests/fixtures/http/factcheck/pages/`, see the README there) are served in tests
by a scripted site, their pictures by synthetic images.

Regenerate with `uv run python -m tests.fixtures.factcheck_fixtures`;
`tests/test_factcheck.py` checks the committed files are current.
"""

import contextlib
import json
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from irr_common.cli import UnavailableError  # noqa: E402
from irr_common.engines import factchecktools  # noqa: E402
from irr_common.http import HttpClient  # noqa: E402
from irr_common.jsonio import canonical_dumps  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "http" / "factcheck"
RECORDINGS = FIXTURES
# Real Fact Check Tools API answers recorded on 2026-11-18 (M5-07), trimmed by
# `scripts/dev/trim_factcheck_fixture.py api` (M5-10); see the README there.
RECORDED_API = FIXTURES / "recorded"
PAGES = FIXTURES / "pages"
IFCN_ANSWER = FIXTURES / "ifcn" / "signatories-2026-11-16.json"
IFCN_DATE = "2026-11-16"
PUBLIC_IP = "93.184.216.34"
TEST_KEY = "test-key-AIzaSy-0123456789abcdef"

QUERY = "flood photo"
LANGUAGE = "en"
LIMIT = 20
IMAGE_URL = "https://img.site-a.com/copies/flood.jpg"
NO_KEY_QUERY = "answered 403"
BAD_KEY_QUERY = "answered 400"
NO_MATCH_QUERY = "nothing reported"

FULLFACT_URL = "https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/"
SNOPES_URL = "https://www.snopes.com/fact-check/hurricane-milton-from-space/"
MALDITA_URL = "https://maldita.es/malditobulo/written-fixture/foto-inundacion-antigua/"
AFP_URL = "https://factuel.afp.com/written-fixture/photo-ancienne-manifestation"
CORRECTIV_URL = "https://correctiv.org/faktencheck/written-fixture/altes-foto-hochwasser/"
AOSFATOS_URL = "https://www.aosfatos.org/noticias/written-fixture/foto-antiga-enchente/"
VOX_URL = "https://voxukraine.org/written-fixture/stare-foto-povin"
REUTERS_URL = "https://www.reuters.com/fact-check/written-fixture-old-flood-photo-2026-06-01/"

# Real review pages recorded on 2026-11-18 (M5-07), trimmed by
# `scripts/dev/trim_factcheck_fixture.py page` (M5-10).
BOOM_URL = (
    "https://www.boomlive.in/fact-check/"
    "fake-news-old-photo-malabar-gold-showroom-boycott-call-online-factcheck-29769"
)
BOOM_REVIEW_IMAGE = "https://www.boomlive.in/h-upload/2025/10/21/1049672-untitled-design2.webp"
BOOM_LEAD_IMAGE = "https://www.boomlive.in/h-upload/2025/10/21/1049672-untitled-design2.jpg"
REAL_MALDITA_URL = "https://maldita.es/malditobulo/20220711/madrid-orgullo-lgtbi-2022-basura/"
REAL_MALDITA_IMAGE = "https://maldita.es/system/articles/16074/image"
REAL_CORRECTIV_URL = (
    "https://correctiv.org/faktencheck/2021/08/20/"
    "afghanistan-altes-foto-zu-evakuierungsflug-der-bundeswehr-im-umlauf/"
)
REAL_CORRECTIV_IMAGE = (
    "https://correctiv.org/wp-content/uploads/2021/08/Design-ohne-Titel-34-1445x790.png"
)
REAL_AOSFATOS_URL = (
    "https://www.aosfatos.org/noticias/"
    "foto-antiga-da-rua-25-de-marco-cheia-circula-em-posts-como-se-fosse-recente/"
)
REAL_AOSFATOS_IMAGE = REAL_AOSFATOS_URL + "opengraph-image?00e45b2b8eeb2e8b"
# The picture the Aos Fatos review's markup names (the page does not show it). Its response in
# tests is written, not recorded: M5-07 never fetched it, so a test serves a synthetic picture
# at this address (ADR-0028 Q13, M6-06).
REAL_AOSFATOS_REVIEW_IMAGE = (
    "https://static.aosfatos.org/media/images/entries/destaque_foto_antiga_25_de_marco.jpg"
    ".684x465_q85_box-16,0,947,540_crop_upscale.jpg"
)

# Page fixture file -> the address it is served at in tests.
PAGE_URLS: dict[str, str] = {
    "fullfact-ceasefire-photo.html": FULLFACT_URL,
    "snopes-hurricane-milton.html": SNOPES_URL,
    "written-es-maldita.html": MALDITA_URL,
    "written-fr-afp.html": AFP_URL,
    "written-de-correctiv.html": CORRECTIV_URL,
    "written-pt-aosfatos.html": AOSFATOS_URL,
    "written-uk-voxukraine.html": VOX_URL,
    "written-en-reuters.html": REUTERS_URL,
    "boom-malabar-gold-showroom.html": BOOM_URL,
    "maldita-madrid-orgullo-basura.html": REAL_MALDITA_URL,
    "correctiv-afghanistan-evakuierungsflug.html": REAL_CORRECTIV_URL,
    "aosfatos-rua-25-de-marco.html": REAL_AOSFATOS_URL,
}
FULLFACT_RATING = "This is an old photo. It shows Palestinians celebrating a ceasefire in May 2021."
# Every rating string the page fixtures state, with the class `classify_rating` must give.
PAGE_RATINGS: dict[str, list[tuple[str, str]]] = {
    "fullfact-ceasefire-photo.html": [(FULLFACT_RATING, "false_context")],
    "snopes-hurricane-milton.html": [("Mixture", "mixed")],
    "written-es-maldita.html": [("Falso", "false_context")],
    "written-fr-afp.html": [("Hors contexte", "false_context"), ("Vrai", "true")],
    "written-de-correctiv.html": [("Fehlender Kontext", "false_context")],
    "written-pt-aosfatos.html": [("Fora de contexto", "false_context")],
    "written-uk-voxukraine.html": [("Неправда", "false_context")],
    "written-en-reuters.html": [("Miscaptioned", "false_context")],
    "boom-malabar-gold-showroom.html": [("False", "false_context")],
    "maldita-madrid-orgullo-basura.html": [("Bulo", "false_context")],
    "correctiv-afghanistan-evakuierungsflug.html": [],  # no ClaimReview markup
    "aosfatos-rua-25-de-marco.html": [("distorcido", "false_context")],
}


def page_bytes(name: str) -> bytes:
    return (PAGES / name).read_bytes()


def _review(
    publisher: str, site: str, url: str | None, title: str, rating: str, date: str, lang: str
) -> dict[str, Any]:
    review: dict[str, Any] = {
        "publisher": {"name": publisher, "site": site},
        "title": title,
        "reviewDate": date,
        "textualRating": rating,
        "languageCode": lang,
    }
    if url is not None:
        review["url"] = url
    return review


SEARCH_PAGE_1: dict[str, Any] = {
    "claims": [
        {
            "text": "A photo shows Palestinians celebrating the recent ceasefire deal",
            "claimant": "Claimant 1",
            "claimDate": "2025-01-16T00:00:00Z",
            "claimReview": [
                _review("Full Fact", "fullfact.org", FULLFACT_URL,
                        "Old photo of Palestinians celebrating shared as recent",
                        "This is an old photo.", "2025-01-21T15:34:08Z", "en"),
            ],
        },
        {
            "text": "Images show Hurricane Milton from space",
            "claimant": "Claimant 2",
            "claimDate": "2024-10-09T12:00:00+02:00",
            "claimReview": [
                _review("Snopes", "snopes.com", SNOPES_URL,
                        "Authentic Images of Hurricane Milton from Space?", "Mixture",
                        "2024-10-10T12:24:29Z", "en"),
                _review("Some Blog", "blog-d.org", "https://blog-d.org/checks/milton",
                        "Milton\u200b pictures <b>checked</b>", "Fake\u202e news", "not a date",
                        "en-US"),
            ],
        },
    ],
    "nextPageToken": "CAo-page-2",
}  # fmt: skip
SEARCH_PAGE_2: dict[str, Any] = {
    "claims": [
        {
            "text": "Una foto muestra una inundación ocurrida esta semana",
            "claimReview": [
                _review("Maldita.es", "maldita.es", MALDITA_URL,
                        "La foto de la inundación es antigua", "Falso",
                        "2026-03-02T08:30:00Z", "es"),
                _review("No Address", "nowhere.example", None, "A review without a URL",
                        "False", "2026-03-02T08:30:00Z", "en"),
            ],
        },
        {
            "text": "A photo shows flooding in a European city in May 2026",
            "claimant": "Claimant 3",
            "claimDate": "2026-05-30T00:00:00Z",
            "claimReview": [
                _review("Reuters", "reuters.com", REUTERS_URL,
                        "Fact Check: Flood photo is from 2019", "Miscaptioned",
                        "2026-06-01T14:05:00Z", "en"),
            ],
        },
    ]
}  # fmt: skip
IMAGE_ANSWER: dict[str, Any] = {
    "results": [
        {
            "claim": {
                "text": "A photo shows flooding in a European city in May 2026",
                "claimReview": [
                    _review("Reuters", "reuters.com", REUTERS_URL,
                            "Fact Check: Flood photo is from 2019", "Miscaptioned",
                            "2026-06-01T14:05:00Z", "en"),
                ],
            }
        }
    ]
}  # fmt: skip
ERROR_403: dict[str, Any] = {
    "error": {
        "code": 403,
        "message": "Method doesn't allow unregistered callers (callers without established "
        "identity). Please use API Key or other form of API consumer identity to call this API.",
        "status": "PERMISSION_DENIED",
    }
}
ERROR_400: dict[str, Any] = {
    "error": {
        "code": 400,
        "message": "API key not valid. Please pass a valid API key.",
        "status": "INVALID_ARGUMENT",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "API_KEY_INVALID",
                "domain": "googleapis.com",
                "metadata": {"service": "factchecktools.googleapis.com"},
            }
        ],
    }
}


def _json(status: int, data: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        status,
        content=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        headers={"content-type": "application/json; charset=UTF-8"},
    )


def handler(request: httpx.Request) -> httpx.Response:
    """The written API: answers by path and query, whatever key header the request carries."""
    if request.url.host != "factchecktools.googleapis.com":
        return httpx.Response(404)
    params = request.url.params
    if request.url.path.endswith("claims:imageSearch"):
        return _json(200, IMAGE_ANSWER if params.get("imageUri") == IMAGE_URL else {})
    query = params.get("query")
    if query == NO_KEY_QUERY:
        return _json(403, ERROR_403)
    if query == BAD_KEY_QUERY:
        return _json(400, ERROR_400)
    if query == QUERY:
        return _json(200, SEARCH_PAGE_2 if params.get("pageToken") else SEARCH_PAGE_1)
    return _json(200, {})


def make_recordings(directory: Path, cache: Path) -> None:
    client = HttpClient(cache, record_dir=directory, transport=httpx.MockTransport(handler),
                        resolver=lambda host: [PUBLIC_IP])  # fmt: skip
    with client:
        for query, image_url in (
            (QUERY, None),
            (None, IMAGE_URL),
            (NO_KEY_QUERY, None),
            (BAD_KEY_QUERY, None),
            (NO_MATCH_QUERY, None),
        ):
            with contextlib.suppress(UnavailableError):  # the refused answers are recorded too
                factchecktools.search(
                    client,
                    TEST_KEY,
                    query=query,
                    image_url=image_url,
                    language=LANGUAGE,
                    max_age_days=None,
                    limit=LIMIT,
                )
    keep_fixture_headers(directory)


def keep_fixture_headers(directory: Path) -> None:
    """Keep only the stored headers a fact-check fixture may hold, `content-type` and `date`
    (M5-09: the privacy check refuses any other; `HttpClient` stores `content-length` too)."""
    for meta in sorted(directory.glob("*.json")):
        entry = json.loads(meta.read_text(encoding="utf-8"))
        entry["headers"] = {
            k: v for k, v in entry["headers"].items() if k in ("content-type", "date")
        }
        meta.write_text(canonical_dumps(entry), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    import tempfile

    for old in RECORDINGS.iterdir():
        if old.is_file() and old.suffix in (".body", ".json"):
            old.unlink()
    with tempfile.TemporaryDirectory() as tmp:
        make_recordings(RECORDINGS, Path(tmp))
    print(f"recorded into {RECORDINGS}")
