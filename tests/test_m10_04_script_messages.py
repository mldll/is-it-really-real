"""Scripts say what they did and what comes next (task M10-04), by acceptance criterion.

Offline: pages come from an `httpx.MockTransport`; nothing here changes an origin, a gate, a score
or a verdict, only what the scripts print, refuse and warn about.
"""

import re
from collections.abc import Callable
from pathlib import Path, PureWindowsPath
from typing import Any

import board
import factcheck
import fetch
import httpx
import pytest
import search
import textmatch
from irr_common.board_evidence import _on_another_share, resolve_cited_file
from irr_common.board_rules import VerdictReport, derive_verdict
from irr_common.board_store import load_board
from irr_common.cli import BadInputError, IrrError
from irr_common.envelope import Envelope, read_envelope
from irr_common.factcheck_model import FactcheckResult, Review
from irr_common.fetch_model import FetchResult
from irr_common.http import BlockedAddressError, HttpClient, Throttle
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.test_board_claims import (
    SPAN_NUMBER,
    claim,
    claims_run,
    cli,
    media_run,
    ok,
    pending_run,
)
from tests.test_fetch import PUBLIC_IP, Site, html

Capsys = pytest.CaptureFixture[str]
INVALID_HOSTS = ["https://xn--a/x", "https://xn--/", "https://xn--zzzzzzz99999.com/"]
MEDIA_NEXT_API = (
    "Fetch the review pages (fetch.py --candidates <this file>) and compare their pictures\n"
    "(match.py): a review counts only when its page shows the picture (ADR-0026)."
)


@pytest.fixture(autouse=True)
def offline(no_real_network: None) -> None:
    """No test here may open a connection."""


def serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, answer: httpx.Response | None = None,
          routes: dict[str, httpx.Response] | None = None) -> list[str]:  # fmt: skip
    """`fetch.py` reads every page from a stub; returns the list of the URLs it requests."""
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if url.endswith("/robots.txt"):
            return httpx.Response(404, content=b"none")
        if routes is not None and url in routes:
            return routes[url]
        return answer or html("<p>Words of the page.</p>")

    def client(run: RunDir, offline: bool) -> HttpClient:
        return HttpClient(tmp_path / "cache", offline=False, resolver=lambda host: [PUBLIC_IP],
                          transport=httpx.MockTransport(handler), sleep=lambda s: None,
                          max_bytes=fetch.MAX_IMAGE_BYTES)  # fmt: skip

    monkeypatch.setattr(fetch, "make_client", client)
    monkeypatch.setattr(Throttle, "wait", lambda self, url: None)
    return seen


def fetch_cli(
    run: RunDir, capsys: Capsys, *args: str
) -> tuple[Envelope[FetchResult], list[str], str]:
    """Run `fetch.py`; its envelope, its summary lines and the record's run-relative path."""
    code, out, err = cli(["--run", str(run.path), *args], capsys, main=fetch.main)
    assert code == 0, err
    lines = out.strip().splitlines()
    path = Path(lines[-1].removeprefix("-> "))
    return read_envelope(path, FetchResult), lines, run.relative(path)


# --- AC1: an invalid host name is one refused item ------------------------------------------


def test_an_invalid_host_is_one_refused_item_of_a_batch(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    seen = serve(monkeypatch, tmp_path)
    good = ["https://a.example.org/1", "https://b.example.org/2"]
    urls = [good[0], *INVALID_HOSTS, good[1]]
    doc, _, _ = fetch_cli(run, capsys, *(arg for url in urls for arg in ("--url", url)))
    outcomes = {item.requested_url: item.outcome for item in doc.result.items}
    assert outcomes == dict.fromkeys(good, "fetched") | dict.fromkeys(INVALID_HOSTS, "refused")
    assert not [url for url in seen if "xn--" in url]


@pytest.mark.parametrize("target", INVALID_HOSTS)
def test_a_redirect_to_an_invalid_host_ends_only_its_item(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    run = claims_run(tmp_path, capsys)
    moved, good = "https://a.example.org/moved", "https://b.example.org/2"
    serve(monkeypatch, tmp_path,
          routes={moved: httpx.Response(302, headers={"location": target})})  # fmt: skip
    doc, _, _ = fetch_cli(run, capsys, "--url", moved, "--url", good)
    outcomes = {item.requested_url: item.outcome for item in doc.result.items}
    assert outcomes == {moved: "refused", good: "fetched"}


@pytest.mark.parametrize("url", INVALID_HOSTS)
def test_the_client_refuses_an_invalid_host_before_any_contact(tmp_path: Path, url: str) -> None:
    site = Site({})
    with pytest.raises(BadInputError, match="invalid URL"):
        site.client(tmp_path).get(url)
    assert site.requests == []


def test_a_redirect_to_an_invalid_host_is_a_policy_refusal(tmp_path: Path) -> None:
    """Not BadInputError: the caller's URL was good, the server's answer was not."""
    start = "https://a.example.org/moved"
    site = Site({start: httpx.Response(302, headers={"location": "https://xn--a/"})})
    with pytest.raises(BlockedAddressError, match="invalid host"):
        site.client(tmp_path).get(start)


@pytest.mark.parametrize("url", ["https://a..b.org/x", f"https://{'a' * 70}.org/x"])
def test_a_name_the_resolver_cannot_encode_is_an_invalid_url(tmp_path: Path, url: str) -> None:
    """An empty or too long label makes the real `getaddrinfo` raise UnicodeError, not OSError."""

    def resolver(host: str) -> list[str]:
        host.encode("idna")
        return [PUBLIC_IP]

    client = HttpClient(tmp_path / "cache", offline=False, resolver=resolver,
                        transport=httpx.MockTransport(lambda r: html("x")))  # fmt: skip
    with pytest.raises(BadInputError, match="invalid URL"):
        client.get(url)


def test_valid_international_names_are_still_fetched(tmp_path: Path) -> None:
    for url in ("https://b\u00fccher.example/a", "https://xn--bcher-kva.example/b"):
        client = HttpClient(tmp_path / "cache", offline=False, resolver=lambda host: [PUBLIC_IP],
                            transport=httpx.MockTransport(lambda r: html("x")))  # fmt: skip
        assert client.get(url).status == 200


# --- AC2: candidates left out ---------------------------------------------------------------


def results_file(tmp_path: Path, urls: list[str]) -> Path:
    path = tmp_path / "results.txt"
    path.write_text("".join(f"{url}\n" for url in urls), encoding="utf-8")
    return path


def review(number: int, url: str) -> Review:
    empty = dict.fromkeys(("claim_text", "claimant", "claim_date", "publisher_name", "title",
                           "publisher_site", "textual_rating", "review_date", "language",
                           "listed_publisher"))  # fmt: skip
    return Review.model_validate({"id": f"K{number}", "url": url, **empty})


def factcheck_api_record(run: RunDir, urls: list[str]) -> str:
    result = FactcheckResult(
        mode="api", query=None, image_url="https://img.example.org/p.jpg", language=None, links=[],
        reviews=[review(n, url) for n, url in enumerate(urls, start=1)], tools={},
    )  # fmt: skip
    rel = "factcheck/factcheck-0000000a.json"
    write_test_output(run, rel, result.model_dump(mode="json"), inputs=[], schema="irr.factcheck/1")
    return rel


def revsearch_record(run: RunDir, rows: list[tuple[str | None, str | None]]) -> str:
    candidates = [
        {"id": f"K{n}", "rank": n, "page_url": page, "image_url": image, "title": None,
         "engine": "manual", "page_domain": "example.org", "crawl_date": None, "imported": True}
        for n, (page, image) in enumerate(rows, start=1)
    ]  # fmt: skip
    rel = "search/revsearch-0000000a.json"
    subject = {"path": "input/subject.jpg", "sha256": "0" * 64}
    result = {"mode": "import", "candidates": candidates, "links": [], "browser": None,
              "subject": subject, "upload": None, "engine": None}  # fmt: skip
    write_test_output(run, rel, result, inputs=[], schema="irr.revsearch/1")
    return rel


def candidates_record(kind: str, run: RunDir, tmp_path: Path, capsys: Capsys, count: int) -> str:
    urls = [f"https://s{n}.example.org/a" for n in range(count)]
    if kind == "revsearch":
        return revsearch_record(run, [(url, None) for url in urls])
    main = search.main if kind == "search" else factcheck.main
    argv = ["import", "--run", str(run.path), "--results", str(results_file(tmp_path, urls)),
            "--query", "evacuated Riverton flood"]  # fmt: skip
    code, out, err = cli(argv, capsys, main=main)
    assert code == 0, err
    return run.relative(Path(out.strip().splitlines()[-1].removeprefix("-> ")))


@pytest.mark.parametrize("kind", ["search", "factcheck", "revsearch"])
def test_candidates_over_top_are_named_in_summary_and_warnings(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    run = claims_run(tmp_path, capsys)
    serve(monkeypatch, tmp_path)
    rel = candidates_record(kind, run, tmp_path, capsys, 21)
    doc, lines, _ = fetch_cli(run, capsys, "--candidates", rel)
    expected = "1 of 21 candidates not fetched (--top 20): run again with --top 21"
    assert doc.warnings == [expected]
    assert expected in lines
    assert len({item.requested_url for item in doc.result.items}) == 20
    doc, lines, _ = fetch_cli(run, capsys, "--candidates", rel, "--top", "21")
    assert doc.warnings == []
    assert not any("not fetched (--top" in line for line in lines)


@pytest.mark.parametrize("kind", ["search", "factcheck", "revsearch"])
def test_twenty_candidates_give_no_warning(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    run = claims_run(tmp_path, capsys)
    serve(monkeypatch, tmp_path)
    rel = candidates_record(kind, run, tmp_path, capsys, 20)
    doc, lines, _ = fetch_cli(run, capsys, "--candidates", rel)
    assert doc.warnings == []
    assert not any("not fetched (--top" in line for line in lines)


def test_repeated_candidates_are_counted_once_and_the_named_top_fetches_all(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The index reports one page once per claim it reviews. `--top` counts the record's rows, so
    the `--top` named is the one that reaches the last new page, not the number of pages."""
    run = claims_run(tmp_path, capsys)
    serve(monkeypatch, tmp_path)
    urls = [f"https://s{n}.example.org/a" for n in range(5)]
    rel = factcheck_api_record(run, [urls[0], urls[0], *urls[1:], urls[0]])  # 7 rows, 5 pages
    doc, _, _ = fetch_cli(run, capsys, "--candidates", rel, "--top", "3", "--page-pictures", "0")
    assert doc.warnings == [
        "3 of 5 candidates not fetched (--top 3): run again with --top 6"
    ]  # fmt: skip
    doc, _, _ = fetch_cli(run, capsys, "--candidates", rel, "--top", "6", "--page-pictures", "0")
    assert doc.warnings == []  # row 7 repeats a fetched page
    assert {item.requested_url for item in doc.result.items} == set(urls)


def test_a_candidate_that_pairs_fetched_addresses_anew_is_counted(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Found by the audit: the third row adds no address, but gives the picture another page."""
    run = media_run(tmp_path, capsys)
    serve(monkeypatch, tmp_path)
    page, other, picture = (f"https://s0.example.org/{name}" for name in ("a", "b", "p.jpg"))
    rows = [(page, None), (other, picture), (page, picture), (other, picture)]
    rel = revsearch_record(run, [*rows])
    doc, _, _ = fetch_cli(run, capsys, "--candidates", rel, "--top", "2")
    assert doc.warnings == ["1 of 3 candidates not fetched (--top 2): run again with --top 3"]


def test_the_advice_never_names_a_top_that_fetch_refuses(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reverse search holds up to 200 candidates of two URLs each; a call takes 50 URLs."""
    run = media_run(tmp_path, capsys)
    serve(monkeypatch, tmp_path)
    rows = [(f"https://s{n}.example.org/a", f"https://s{n}.example.org/p.jpg") for n in range(60)]
    rel = revsearch_record(run, [*rows])
    doc, _, _ = fetch_cli(run, capsys, "--candidates", rel)
    assert doc.warnings == [
        "40 of 60 candidates not fetched (--top 20): a call takes at most 50 URLs; run again with "
        "--top 25 and fetch the rest with --url"
    ]
    doc, _, _ = fetch_cli(run, capsys, "--candidates", rel, "--top", "25")
    assert doc.warnings == [
        "35 of 60 candidates not fetched (--top 25): a call takes at most 50 URLs; fetch the rest "
        "with --url"
    ]


# --- AC3: what each page gave ---------------------------------------------------------------

REVIEW = (
    '{{"@type": "ClaimReview", "url": "https://c.example.org/{n}", "claimReviewed": '
    '"1,200 people were evacuated {n}", "reviewRating": {{"alternateName": "False"}}}}'
)


def reviews_head(count: int) -> str:
    blocks = ", ".join(REVIEW.format(n=n) for n in range(count))
    return f'<script type="application/ld+json">[{blocks}]</script>'


def page_line(lines: list[str], url: str) -> str:
    (line,) = [ln for ln in lines if url in ln]
    return line


def test_a_page_line_gives_its_text_file_and_its_reviews(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    base = "https://c.example.org/"
    body = f"<p>Officials said {SPAN_NUMBER} on 3 May 2026.</p>"
    serve(monkeypatch, tmp_path, routes={
        base + "none": html(body), base + "one": html(body + "<p>1</p>", reviews_head(1)),
        base + "two": html(body + "<p>2</p>", reviews_head(2)), base + "empty": html(""),
        base + "gone": httpx.Response(404, content=b"gone"),
    })  # fmt: skip
    names = ("none", "one", "two", "empty", "gone")
    doc, lines, _ = fetch_cli(run, capsys, *(a for n in names for a in ("--url", base + n)))
    texts = {item.requested_url: item.text for item in doc.result.items}
    for name, tail in (("none", ""), ("one", ", 1 review"), ("two", ", 2 reviews")):
        text = texts[base + name]
        assert text is not None
        assert page_line(lines, base + name).endswith(f" text {text.path}{tail}")
    for name in ("empty", "gone"):
        assert "text " not in page_line(lines, base + name)
    printed = re.search(r" text (\S+)$", page_line(lines, base + "none"))
    assert printed is not None
    assert (run.path / printed[1]).is_file()
    ok(["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", "supports",
        "--kind", "read", "--strength", "4", "--file", printed[1], "--quote", SPAN_NUMBER,
        "--why", "The page gives the figure"], capsys)  # fmt: skip


def test_cut_items_name_the_record_and_the_summary_keeps_its_limits(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    serve(monkeypatch, tmp_path)
    rel = candidates_record("search", run, tmp_path, capsys, 21)
    _, lines, record = fetch_cli(run, capsys, "--candidates", rel)
    assert f"... 5 more items in {record}" in lines
    assert sum(1 for line in lines if " text pages/" in line) == 15
    assert len(lines) <= 25


# --- AC4: the next step of a fact-check search ----------------------------------------------


def import_out(run: RunDir, tmp_path: Path, capsys: Capsys, urls: list[str]) -> str:
    argv = ["import", "--run", str(run.path), "--results", str(results_file(tmp_path, urls))]
    code, out, err = cli(argv, capsys, main=factcheck.main)
    assert code == 0, err
    return out


def api_out(run: RunDir, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, count: int) -> str:
    from irr_common.engines import factchecktools

    rows = [
        factchecktools.ReviewRow(
            claim_text="x", claimant=None, claim_date=None, publisher_name="A", publisher_site=None,
            url=f"https://s{n}.example.org/a", title=None, textual_rating="False",
            review_date=None, language="en",
        )
        for n in range(count)
    ]  # fmt: skip
    monkeypatch.setenv(factcheck.KEY_ENV, "test-key")
    monkeypatch.setattr(factchecktools, "search", lambda *args, **kwargs: rows)
    argv = ["api", "--run", str(run.path), "--query", "evacuated Riverton"]
    code, out, err = cli(argv, capsys, main=factcheck.main)
    assert code == 0, err
    return out


@pytest.mark.parametrize("command", ["api", "import"])
def test_a_claims_run_is_told_to_fetch_quote_and_compare_texts(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    run = claims_run(tmp_path, capsys)
    urls = [f"https://s{n}.example.org/a" for n in range(3)]
    out = (
        api_out(run, capsys, monkeypatch, 3)
        if command == "api"
        else import_out(run, tmp_path, capsys, urls)
    )
    record = run.relative(Path(out.strip().splitlines()[-1].removeprefix("-> ")))
    (step,) = [line for line in out.splitlines() if line.startswith("next: ")]
    assert f"fetch.py --run <run> --candidates {record} --top 3 --page-pictures 0" in step
    assert step.index("--page-pictures 0") < step.index("--quote") < step.index("textmatch.py")
    for media_only in ("--page-pictures 8", "match.py", "picture"):
        assert media_only not in out.replace("textmatch.py", "").replace("--page-pictures 0", "")


@pytest.mark.parametrize("command", ["api", "import"])
def test_a_claims_run_without_a_review_gets_no_next_step(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    run = claims_run(tmp_path, capsys)
    out = (
        api_out(run, capsys, monkeypatch, 0)
        if command == "api"
        else import_out(run, tmp_path, capsys, ["not a url"])
    )
    assert "fetch.py" not in out
    assert "match.py" not in out


def test_a_media_run_prints_what_it_printed_before(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = media_run(tmp_path, capsys)
    out = import_out(run, tmp_path, capsys, ["https://s0.example.org/a"])
    path = Path(out.strip().splitlines()[-1].removeprefix("-> "))
    assert out == (
        "reviews imported: 1 (0 listed) (review pages to fetch)\n"
        "K1 not listed | https://s0.example.org/a\n"
        f"next: fetch.py --run <run> --candidates {run.relative(path)} --top 1 --page-pictures 8, "
        "then match.py: a review counts only when its page shows the picture (ADR-0026)\n"
        f"-> {path.as_posix()}\n"
    )
    out = api_out(run, capsys, monkeypatch, 1)
    path = Path(out.strip().splitlines()[-1].removeprefix("-> "))
    assert out == (
        "query (untrusted text): evacuated Riverton\n"
        "reviews reported: 1 (leads from the index, untrusted)\n"
        "K1 A (not listed) | False | - | https://s0.example.org/a\n"
        f"{MEDIA_NEXT_API}\n-> {path.as_posix()}\n"
    )


def test_factcheck_help_names_each_next_step_with_its_mode(capsys: Capsys) -> None:
    for argv in (["--help"], ["api", "--help"], ["import", "--help"]):
        text = help_text(factcheck.main, argv, capsys)
        media, _, claims = text.partition("In a claims run: ")
        assert re.search(r"in a media run: fetch\.py .*--page-pictures 8, then match\.py", media)
        assert re.search(r"^fetch\.py .*--page-pictures 0, .*--quote.*textmatch\.py", claims), argv
        assert "match.py" not in claims.replace("textmatch.py", "")


# --- AC5: help texts name files the scripts write -------------------------------------------


def help_text(main: Callable[..., int], argv: list[str], capsys: Capsys) -> str:
    """The help of a script on one line (argparse wraps it, also after a hyphen)."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 0
    return re.sub(r"-\s*\n\s*", "-", capsys.readouterr().out).replace("\n", " ").replace("  ", " ")


def test_the_fetch_records_named_in_help_are_those_fetch_writes(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    serve(monkeypatch, tmp_path)
    _, _, record = fetch_cli(run, capsys, "--url", "https://a.example.org/1")
    named = [
        name
        for text in (help_text(textmatch.main, ["--help"], capsys), textmatch.__doc__ or "",
                     help_text(fetch.main, ["--help"], capsys), fetch.__doc__ or "")
        for name in re.findall(r"[\w/<>-]*fetch[-/][\w/<>-]*\.json", text)
    ]  # fmt: skip
    assert len(named) >= 4
    assert re.fullmatch(r"pages/fetch-[0-9a-f]{8}\.json", record)
    for name in named:  # `-2` is the name of a repeated call
        written = r"pages/fetch-(<sha8>|[0-9a-f]{8})(-2)?\.json"
        assert re.fullmatch(written, name), name


# --- AC6: notes are printed whole -----------------------------------------------------------


def long_note(prefix: str, length: int) -> str:
    words = " ".join(f"word{n}" for n in range(length))
    return f"{prefix} {words}"[:length].rstrip()


def verdict_out(
    run: RunDir, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, notes: list[str], *extra: str
) -> list[str]:
    def with_notes(*args: Any, **kwargs: Any) -> VerdictReport:
        return derive_verdict(*args, **kwargs).model_copy(update={"notes": notes})

    monkeypatch.setattr(board, "derive_verdict", with_notes)
    return ok(["verdict", "--run", str(run.path), *extra], capsys).splitlines()


def test_a_long_open_note_is_printed_whole_in_a_claims_run(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    notes = [long_note("missing: SUPPORTED needs", 700), long_note("open: C1 (number)", 900)]
    lines = verdict_out(run, capsys, monkeypatch, notes)
    printed = " ".join(line.strip() for line in lines)
    for note in notes:
        assert f"note: {note}" in printed
    assert len(lines) <= 25
    start = next(i for i, line in enumerate(lines) if line.startswith("note: open:"))
    assert lines[start + 1].startswith("  word")
    assert all(line.startswith(("  ", "note: ", "warning ")) for line in lines[start:-1])
    assert not any("not shown" in line for line in lines)


def test_notes_over_the_limit_are_counted_with_the_file_that_holds_them(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    notes = [long_note(f"open: C{n} (number)", 900) for n in range(1, 9)]
    lines = verdict_out(run, capsys, monkeypatch, notes, "--out", "report/verdict-2.json")
    assert len(lines) <= 25
    assert lines[-1].endswith("report/verdict-2.json")
    printed = " ".join(line.strip() for line in lines)
    whole = [note for note in notes if f"note: {note}" in printed]
    assert whole == notes[: len(whole)]
    assert whole
    left = 8 - len(whole)
    assert lines[-2] == f"... not shown: {left} notes, 1 warning, whole in report/verdict-2.json"
    assert sum(1 for line in lines if line.startswith("note: ")) == len(whole)  # none in part


def test_other_lines_over_the_limit_are_counted_too(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    for number in range(30):
        claim(run, capsys, text=f"About 1,200 people were evacuated, count {number}.")
    lines = verdict_out(run, capsys, monkeypatch, [long_note("open: C1 (number)", 300)])
    assert len(lines) == 25
    # 32 lines come before the note (verdict, confidence, 30 claims), of which 23 fit; each claim
    # without evidence also has a warning
    assert lines[-2] == (
        "... not shown: 1 note, 30 warnings, 9 other lines, whole in report/verdict.json"
    )


def test_media_runs_and_other_notes_are_cut_as_before(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    note = long_note("not counted: E1 carries", 900)
    run = claims_run(tmp_path, capsys)
    assert f"note: {note[:397]}..." in verdict_out(run, capsys, monkeypatch, [note])
    monkeypatch.undo()
    media = media_run(tmp_path / "media", capsys)
    note = long_note("missing: AUTHENTIC needs", 900)
    assert f"note: {note[:397]}..." in verdict_out(media, capsys, monkeypatch, [note])


def test_control_characters_never_reach_the_terminal_from_a_note(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = claims_run(tmp_path, capsys)
    lines = verdict_out(
        run, capsys, monkeypatch, ["open: C1 \x1b[31mred\u202e\nverdict: SUPPORTED"]
    )
    assert "note: open: C1 [31mred verdict: SUPPORTED" in lines
    assert "verdict: SUPPORTED" not in lines


# --- AC7: a path that starts with the run folder --------------------------------------------


@pytest.fixture
def cited(tmp_path: Path, capsys: Capsys) -> RunDir:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    page = run.path / "pages" / "a.txt"
    page.parent.mkdir(exist_ok=True)
    page.write_text(f"Officials said {SPAN_NUMBER}.\n", encoding="utf-8")
    return run


def long_forms(run: RunDir) -> dict[str, str]:
    folder = run.path
    return {
        "relative": f"{folder.parent.name}/{folder.name}",
        "name only": folder.name,
        "dot": f"./{folder.parent.name}/{folder.name}",
        "absolute": folder.as_posix(),
    }


def add_error(run: RunDir, capsys: Capsys, file: str) -> str:
    code, _, err = cli(
        ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", "supports",
         "--kind", "read", "--strength", "4", "--file", file, "--quote", SPAN_NUMBER,
         "--why", "The page gives the figure"], capsys)  # fmt: skip
    assert code == 2
    assert load_board(run).evidence == []
    return err


@pytest.mark.parametrize("form", ["relative", "name only", "dot", "absolute"])
def test_a_path_with_the_run_folder_gets_the_short_path_as_hint(
    cited: RunDir, capsys: Capsys, form: str
) -> None:
    err = add_error(cited, capsys, f"{long_forms(cited)[form]}/pages/a.txt")
    assert "hint: paths are relative to the run: --file pages/a.txt\n" in err


def test_a_path_relative_to_the_working_directory_gets_the_hint(
    cited: RunDir, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    inside = cited.path.parent / "elsewhere"
    inside.mkdir()
    monkeypatch.chdir(inside)
    err = add_error(cited, capsys, f"../{cited.path.name}/pages/a.txt")
    assert "hint: paths are relative to the run: --file pages/a.txt\n" in err


@pytest.mark.parametrize(
    "rest", ["pages/missing.txt", "pages", "", "../outside.txt", "pages/../../outside.txt",
             "board.json"]
)  # fmt: skip
@pytest.mark.parametrize("form", ["relative", "absolute"])
def test_no_hint_when_the_short_path_is_no_file_of_the_run(
    cited: RunDir, capsys: Capsys, form: str, rest: str
) -> None:
    (cited.path.parent / "outside.txt").write_text(SPAN_NUMBER, encoding="utf-8")
    err = add_error(cited, capsys, f"{long_forms(cited)[form]}/{rest}".rstrip("/"))
    assert "relative to the run:" not in err


def test_another_runs_folder_gets_no_hint(cited: RunDir, capsys: Capsys) -> None:
    other = f"{cited.path.parent.as_posix()}/20250101T000000Z-0000000b/pages/a.txt"
    assert "relative to the run:" not in add_error(cited, capsys, other)
    assert "relative to the run:" not in add_error(cited, capsys, "elsewhere/pages/a.txt")


def test_a_windows_share_is_not_looked_at_for_the_hint() -> None:
    run = PureWindowsPath(r"C:\runs\r")
    for given in (r"\\host\share\runs\r\a.txt", "//host/share/runs/r/a.txt"):
        assert _on_another_share(PureWindowsPath(given), run)
        assert not _on_another_share(PureWindowsPath(given), PureWindowsPath(r"\\HOST\share\r"))
    assert not _on_another_share(PureWindowsPath(r"C:\runs\r\a.txt"), run)
    assert not _on_another_share(PureWindowsPath("runs/r/a.txt"), run)


def test_input_set_names_its_own_flag(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`input set` reads the same rule through `--fetch`."""
    run = pending_run(tmp_path, capsys)
    path = run.path / "pages" / "fetch-0000000a.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    argv = ["input", "set", "--run", str(run.path), "--pointer", "/result/items/0", "--fetch",
            path.as_posix()]  # fmt: skip
    code, _, err = cli(argv, capsys)
    assert code == 2
    assert "hint: paths are relative to the run: --fetch pages/fetch-0000000a.json\n" in err


def test_the_message_and_the_error_are_those_of_before(cited: RunDir) -> None:
    long = f"{cited.path.parent.name}/{cited.path.name}/pages/a.txt"
    with pytest.raises(IrrError) as info:
        resolve_cited_file(cited, long)
    assert info.value.message == f"cited file is missing: {long}"
    assert info.value.code == 2
