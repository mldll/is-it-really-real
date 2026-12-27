"""A synthetic claims run with many fetched pages in few fetch outputs (task M11-04).

Every page is on its own domain with its own invented text and one ClaimReview, as `fetch.py`
records a call with many URLs. The board's items cite the pages' `.txt` and, one in four, the
ClaimReview in the fetch output itself, so both ways of reading a page are exercised.
"""

import hashlib
import random
from pathlib import Path

import pytest
from irr_common.envelope import UntrustedText
from irr_common.fetch_model import (
    ClaimReview,
    FetchedFile,
    FetchItem,
    FetchResult,
    ReviewAuthor,
    ReviewRating,
)
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.test_board_claims import ok
from tests.test_textmatch import compare, post_run
from tests.textmatch_fixtures import SPAN_POST

_WORDS = (
    *("river", "town", "flood", "council", "water", "bridge", "school", "market", "crews"),
    *("evening", "hall", "district", "weather", "harbour", "street", "station", "report"),
    *("morning", "engineers", "shelter", "valley", "road", "mayor", "hospital", "rain"),
    *("forecast", "funds", "traffic", "volunteers", "church", "square", "families"),
)


def _item(run: RunDir, number: int) -> FetchItem:
    """Page `number`, its `.txt` written: distinct seeded words around one quotable sentence."""
    url = f"https://outlet-{number:04d}.com/news/riverton-{number}"
    words = random.Random(number).choices(_WORDS, k=300)
    text = " ".join([*words[:150], quote(number), *words[150:]])
    data = text.encode()
    sha256 = hashlib.sha256(data).hexdigest()
    rel = f"pages/{sha256[:8]}-{hashlib.sha256(url.encode()).hexdigest()[:8]}.txt"
    (run.path / rel).write_bytes(data)
    review = ClaimReview(
        url=url,
        date_published="2026-05-04",
        claim_reviewed=UntrustedText(text=claim_reviewed(number)),
        rating=ReviewRating(
            alternate_name=UntrustedText(text="False"),
            name=None,
            rating_value=None,
            best_rating=None,
            worst_rating=None,
        ),
        author=ReviewAuthor(name=UntrustedText(text=f"Outlet {number}"), url=None),
        image_urls=[],
    )
    return FetchItem(
        requested_url=url,
        final_url=url,
        outcome="fetched",
        status=200,
        content_type="text/html",
        kind="page",
        body=None,
        text=FetchedFile(path=rel, sha256=sha256, bytes=len(data)),
        text_truncated=False,
        sha1_base32=None,
        title=UntrustedText(text=f"Riverton report {number}"),
        dates=[],
        attributions=[],
        ai_statements=[],
        image_urls=[f"https://outlet-{number:04d}.com/pictures/{n}.jpg" for n in range(20)],
        candidate=None,
        found_on=None,
        notes=[],
        claim_reviews=[review],
    )


def quote(number: int) -> str:
    """The sentence only page `number` states."""
    return f"Outlet number {number} counted {1000 + number} evacuated people in Riverton."


def claim_reviewed(number: int) -> str:
    """The claim the ClaimReview of page `number` names."""
    return f"The post seen by outlet {number} says 1,200 people were evacuated from Riverton"


def large_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    pages: int,
    outputs: int,
    items: int,
) -> RunDir:
    """A claims run of `pages` pages in `outputs` fetch outputs, compared by `textmatch.py`, with
    `items` `read` items on different pages: every fourth cites its page's ClaimReview."""
    run = post_run(tmp_path, capsys)
    argv = ["claim", "add", "--run", str(run.path), "--kind", "number", "--text"]
    ok([*argv, "About 1,200 people were evacuated.", "--span", SPAN_POST], capsys)
    (run.path / "pages").mkdir()
    fetched = [_item(run, n) for n in range(pages)]
    size = -(-pages // outputs)
    paths = []
    for index in range(outputs):
        part = fetched[index * size : (index + 1) * size]
        result = FetchResult(items=part, rules_sha256="0" * 64, user_agent="test")
        rel = f"fetch/part-{index}.json"
        write_test_output(run, rel, result.model_dump(mode="json"), inputs=[], schema="irr.fetch/1")
        paths.append(rel)
    compare(run, capsys, paths)
    for n in range(items):
        page = n * pages // items
        argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--kind", "read"]
        argv += ["--direction", "contradicts" if n % 4 == 3 else "supports", "--strength", "2"]
        if n % 4 == 3:
            argv += ["--file", paths[page // size], "--quote", claim_reviewed(page)]
            argv += ["--pointer", f"/result/items/{page % size}/claim_reviews/0"]
        else:
            text = fetched[page].text
            assert text is not None
            argv += ["--file", text.path, "--quote", quote(page)]
        ok([*argv, "--why", "The page states it."], capsys)
    return run
