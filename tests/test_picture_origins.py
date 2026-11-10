"""Pictures and their pages after M3 (task M4-11; ADR-0023 sections 1.8, 2.1-2.3; EVIDENCE-RULES
I14 and I14a).

`fetch.py` records what each URL was requested as (B-151) and why an image item may carry its
page's origin (`page_origin_basis`, B-096); `match.py` copies the basis and the picture's final
URL to its rows (B-112) with the overlap box of the candidate on the subject, and `irr.match/1`
links two near-duplicate sites only for one keyframe and intersecting crops (B-098).
"""

from types import SimpleNamespace
from typing import Any

import fetch
import match
import numpy as np
import pytest
from irr_common.fetch_model import CandidateRef, FetchItem, FetchResult
from irr_common.gates.match import copy_links, row_origin

REV = "a" * 64
K1 = CandidateRef(revsearch_sha256=REV, id="K1")
PAGE = "https://www.news-site.com/story"


def item(**fields: Any) -> FetchItem:
    values: dict[str, Any] = {
        "requested_url": "https://cdn.example.org/a.jpg", "final_url": None,
        "outcome": "fetched", "status": 200, "content_type": "image/jpeg", "kind": "image",
        "body": None, "text": None, "text_truncated": False, "sha1_base32": None,
        "title": None, "dates": [], "attributions": [], "ai_statements": [], "image_urls": [],
        "candidate": K1, "found_on": PAGE, "notes": [], "requested_as": "image",
    }  # fmt: skip
    values.update(fields)
    if values["final_url"] is None and values["outcome"] == "fetched":
        values["final_url"] = values["requested_url"]
    return FetchItem.model_validate(values)


def page(**fields: Any) -> FetchItem:
    values: dict[str, Any] = {"requested_url": PAGE, "kind": "page", "content_type": "text/html",
                              "found_on": None, "requested_as": "page", **fields}  # fmt: skip
    return item(**values)


def basis(items: list[FetchItem], *, engine: bool = False) -> list[str | None]:
    requests = [fetch.Request(url=i.requested_url, candidate=i.candidate, engine=engine)
                for i in items]  # fmt: skip
    return [i.page_origin_basis for i in fetch.page_origin_bases(items, requests)]


# --- AC5 and AC8: the page origin basis -----------------------------------------------------


def test_an_engine_candidate_keeps_its_page_whether_or_not_the_page_lists_the_picture() -> None:
    assert basis([page(), item()], engine=True) == [None, "engine"]


def test_an_imported_picture_needs_to_be_listed_or_on_the_pages_domain() -> None:
    assert basis([page(), item()]) == [None, None]  # cdn.example.org, not listed
    listed = page(image_urls=["https://cdn.example.org/a.jpg"])
    assert basis([listed, item()]) == [None, "listed"]
    redirected = item(final_url="https://img.other.net/a.jpg")
    final_listed = page(image_urls=["https://img.other.net/a.jpg"])
    assert basis([final_listed, redirected]) == [None, "listed"]
    same = item(requested_url="https://img.news-site.com/a.jpg")
    assert basis([page(), same]) == [None, "same_domain"]


def test_no_basis_without_a_fetched_page_or_for_pages_and_url_items() -> None:
    assert basis([item()], engine=True) == [None]  # no page fetched
    assert basis([page(outcome="http_error", status=403, final_url=None), item()],
                 engine=True) == [None, None]  # fmt: skip
    url_item = item(candidate=None, found_on=None, requested_as=None)
    assert basis([page(), url_item], engine=True) == [None, None]


def doc(mode: str | None, *, browser: str | None = None, from_page: str | None = None) -> Any:
    run = None if browser is None and mode != "browser" else SimpleNamespace(browser=browser)
    return SimpleNamespace(
        result=SimpleNamespace(mode=mode, browser=run), params={"from_page": from_page}
    )


@pytest.mark.parametrize(
    ("record", "engine"),
    [
        (doc("api"), True),
        (doc("browser", browser="chromium"), True),
        (doc("browser", browser=None, from_page="search/browser/page.html"), False),  # AC8
        (doc("browser", browser="chromium", from_page="x.html"), False),
        (doc("import"), False),
        (doc("links"), False),
        (doc(None), False),
    ],
)
def test_only_api_and_live_browser_searches_are_engines(record: Any, engine: bool) -> None:
    """AC8 (ADR-0023 section 2.1): a record parsed from a saved page (`--from-page`), which any
    file in the run can feed, counts as an import."""
    assert fetch.from_engine(record) is engine


# --- AC9, B-151: an image URL that answers HTML is not the candidate's page ------------------


def test_an_image_url_answering_html_is_not_the_candidates_page() -> None:
    html = item(kind="page", content_type="text/html", requested_as="image", found_on=None)
    result = FetchResult(items=[html], rules_sha256="0" * 64, user_agent="t")
    assert match._page_urls(result) == {}
    assert fetch.page_picture_plan([html], [fetch.Request(url=html.requested_url,
                                                          candidate=K1)], 2) == []  # fmt: skip
    real = page()
    result = FetchResult(items=[html, real], rules_sha256="0" * 64, user_agent="t")
    assert match._page_urls(result) == {K1: PAGE}


def test_an_item_written_before_m4_11_names_no_page() -> None:
    old = page(requested_as=None)
    assert match._page_urls(FetchResult(items=[old], rules_sha256="0" * 64,
                                        user_agent="t")) == {}  # fmt: skip


# --- AC6, B-112: the origin of a row --------------------------------------------------------


@pytest.mark.parametrize(
    ("row", "origin"),
    [
        ({"page_url": PAGE, "page_origin_basis": "engine", "image_url": "https://c.org/a.jpg",
          "image_final_url": "https://c.org/a.jpg"}, "domain:news-site.com"),
        ({"page_url": PAGE, "page_origin_basis": None, "image_url": "https://c.org/a.jpg",
          "image_final_url": "https://c.org/a.jpg"}, "domain:c.org"),
        ({"page_url": None, "page_origin_basis": None, "image_url": "https://c.org/a.jpg",
          "image_final_url": "https://d.net/a.jpg"}, "domain:d.net"),
        ({"page_url": PAGE, "image_url": "https://c.org/a.jpg"}, "domain:c.org"),  # older record
    ],
)  # fmt: skip
def test_a_row_carries_its_page_only_with_a_basis(row: dict[str, Any], origin: str) -> None:
    assert row_origin(row) == origin


# --- AC10, B-098: merge links ----------------------------------------------------------------


def row(site: str, cls: str = "recompressed", keyframe: int | None = None,
        box: list[int] | None = None) -> dict[str, Any]:  # fmt: skip
    alignment = None if box is None else {"overlap_box": box}
    return {"class": cls, "keyframe": keyframe, "page_url": f"https://{site}/1",
            "page_origin_basis": "engine", "image_url": f"https://{site}/a.jpg",
            "alignment": alignment}  # fmt: skip


def links(*rows: dict[str, Any]) -> frozenset[frozenset[str]]:
    result = {"candidates": list(rows)}
    return copy_links({"result": result}, result, "/result")


def test_near_duplicates_of_one_keyframe_link_and_of_two_do_not() -> None:
    pair = frozenset({frozenset({"domain:a-site.com", "domain:b-site.org"})})
    assert links(row("a-site.com", keyframe=3), row("b-site.org", keyframe=3)) == pair
    assert links(row("a-site.com", keyframe=0), row("b-site.org", keyframe=7)) == frozenset()


def test_two_crops_link_only_when_their_boxes_intersect() -> None:
    pair = frozenset({frozenset({"domain:a-site.com", "domain:b-site.org"})})
    left, right = [0, 0, 100, 200], [150, 0, 100, 200]
    overlapping = [90, 0, 100, 200]
    assert links(row("a-site.com", "crop", box=left), row("b-site.org", "crop", box=right)) == (
        frozenset()
    )
    assert links(row("a-site.com", "crop", box=left),
                 row("b-site.org", "crop", box=overlapping)) == pair  # fmt: skip
    assert links(row("a-site.com", "crop"), row("b-site.org", "crop", box=left)) == frozenset()
    # a crop and a whole copy show the same picture
    assert links(row("a-site.com", "crop", box=left), row("b-site.org")) == pair


# --- the overlap box -------------------------------------------------------------------------


def test_the_overlap_box_maps_the_candidates_corners_onto_the_subject() -> None:
    whole = SimpleNamespace(relation="scaled", quarter_turns=0)
    assert match.overlap_box(whole, (400, 600), (200, 300)) == (0, 0, 600, 400)
    shifted = SimpleNamespace(relation="similarity", quarter_turns=0,
                              matrix=np.array([[1.0, 0.0, 100.0], [0.0, 1.0, 50.0]]))  # fmt: skip
    assert match.overlap_box(shifted, (400, 600), (200, 300)) == (100, 50, 300, 200)
    clipped = SimpleNamespace(relation="similarity", quarter_turns=0,
                              matrix=np.array([[1.0, 0.0, 500.0], [0.0, 1.0, 300.0]]))  # fmt: skip
    assert match.overlap_box(clipped, (400, 600), (200, 300)) == (500, 300, 100, 100)
    outside = SimpleNamespace(relation="similarity", quarter_turns=0,
                              matrix=np.array([[1.0, 0.0, 900.0], [0.0, 1.0, 0.0]]))  # fmt: skip
    assert match.overlap_box(outside, (400, 600), (200, 300)) is None
    turned = SimpleNamespace(relation="similarity", quarter_turns=1,
                             matrix=np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]))  # fmt: skip
    assert match.overlap_box(turned, (400, 600), (200, 300)) == (0, 0, 200, 300)
