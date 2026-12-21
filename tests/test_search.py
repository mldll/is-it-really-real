"""Tests for `search.py` (`irr.search/1`, task M9-07 acceptance criterion 6; ADR-0036 section 6)
and for `fetch.py --candidates` on its records. No test opens a connection."""

import json
from pathlib import Path
from typing import Any

import fetch
import pytest
import revsearch
import search
from irr_common.board_gates import (
    declared_families,
    declared_origin,
    read_citable,
    registered_schemas,
)
from irr_common.board_store import load_board
from irr_common.envelope import Envelope
from irr_common.factcheck_rules import load_sites
from irr_common.fetch_model import FetchResult
from irr_common.hashing import sha256_bytes
from irr_common.outputs import latest_records
from irr_common.rundir import RunDir
from irr_common.search_model import SearchResult

from tests.test_board_claims import (
    claim,
    claims_run,
    cli,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    media_run,
    ok,
    refused,
)
from tests.test_fetch_claimreview import Web

Capsys = pytest.CaptureFixture[str]
QUERY = "Riverton flood number of people evacuated"
URLS = ["https://a-news.org/one", "https://b-news.org/two?x=1&y=2", "https://c-news.org/three"]


@pytest.fixture(autouse=True)
def offline(no_real_network: None) -> None:
    """Every test here also proves that `search.py` opens no connection."""


@pytest.fixture
def run(tmp_path: Path, capsys: Capsys) -> RunDir:
    return claims_run(tmp_path, capsys)


def results(tmp_path: Path, content: str | bytes) -> Path:
    path = tmp_path / "results.txt"
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return path


def argv(run: RunDir, command: str, *extra: str) -> list[str]:
    return [command, "--run", str(run.path), "--query", QUERY, *extra]


def call(run: RunDir, capsys: Capsys, args: list[str]) -> tuple[Envelope[SearchResult], str, str]:
    code, out, err = cli(args, capsys, main=search.main)
    assert code == 0, err
    rel = out.strip().splitlines()[-1].removeprefix("-> ")
    path = Path(rel) if Path(rel).is_absolute() else run.path / rel
    doc = Envelope[SearchResult].model_validate_json(path.read_text("utf-8"))
    return doc, run.relative(path), out


def imported(run: RunDir, tmp_path: Path, capsys: Capsys, urls: list[str] = URLS) -> str:
    path = results(tmp_path, "\n".join(urls) + "\n")
    return call(run, capsys, argv(run, "import", "--results", str(path)))[1]


# links


def test_links_records_every_engine_and_site(run: RunDir, capsys: Capsys) -> None:
    doc, rel, out = call(run, capsys, argv(run, "links"))
    assert (doc.schema_, doc.tool, doc.inputs) == ("irr.search/1", "search", [])
    assert doc.network.requests == []
    result = doc.result
    assert (result.query.text, result.query.untrusted) == (QUERY, True)
    assert (result.language, result.engine, result.candidates) == (None, None, [])
    encoded = "Riverton%20flood%20number%20of%20people%20evacuated"
    named = {link.engine: link.url for link in result.links}
    assert list(named)[:4] == ["google", "bing", "duckduckgo", "euvsdisinfo"]
    assert named["google"] == f"https://www.google.com/search?q={encoded}"
    assert named["duckduckgo"] == f"https://duckduckgo.com/?q={encoded}"
    assert named["euvsdisinfo"] == f"https://euvsdisinfo.eu/disinformation-cases/?text={encoded}"
    assert list(named)[4:] == [f"site:{domain}" for _, domain, _ in load_sites()]
    assert named["site:stopfake.org"] == (
        f"https://www.bing.com/search?q=site%3Astopfake.org%20{encoded}"
    )
    assert "site:voxukraine.org" in named
    assert rel.startswith("search/search-")
    assert latest_records(run)[rel].schema_ == "irr.search/1"
    assert "nothing was sent or fetched" in out


def test_links_by_language(run: RunDir, capsys: Capsys) -> None:
    doc, _, _ = call(run, capsys, argv(run, "links", "--language", "uk-UA"))
    sites = [link.engine for link in doc.result.links][4:]
    assert sites == [f"site:{domain}" for _, domain, languages in load_sites() if "uk" in languages]
    assert "site:fullfact.org" not in sites
    assert doc.result.language == "uk-UA"


def test_a_repeated_call_gives_the_same_record(run: RunDir, capsys: Capsys) -> None:
    first, second = (call(run, capsys, argv(run, "links"))[:2] for _ in range(2))
    assert first == second


def test_the_image_engines_of_revsearch_are_unchanged() -> None:
    assert sorted(revsearch.load_engines()) == ["bing", "google-lens", "tineye", "yandex"]


# import


def test_import_keeps_order_and_drops_comments_and_repeats(
    run: RunDir, tmp_path: Path, capsys: Capsys
) -> None:
    text = "\ufeff# found with a web search\n\n" + "\n".join(
        [URLS[0], f"  {URLS[1]}  ", "HTTPS://A-News.org/one#part", URLS[2]]
    )
    path = results(tmp_path, text)
    args = argv(run, "import", "--results", str(path), "--engine", "DuckDuckGo")
    doc, rel, out = call(run, capsys, args)
    assert [(c.id, c.url) for c in doc.result.candidates] == [
        ("S1", URLS[0]), ("S2", URLS[1]), ("S3", URLS[2]),
    ]  # fmt: skip
    assert (doc.result.engine, doc.result.links) == ("DuckDuckGo", [])
    copy = f"search/imported/{sha256_bytes(path.read_bytes())}.txt"
    assert [ref.path for ref in doc.inputs] == [copy]
    assert (run.path / copy).read_bytes() == path.read_bytes()
    assert f"--candidates {rel} --top 3" in out


def test_import_takes_fifty_addresses(run: RunDir, tmp_path: Path, capsys: Capsys) -> None:
    urls = [f"https://a-news.org/{n}" for n in range(50)]
    path = results(tmp_path, "\n".join([*urls, urls[0]]))
    doc, _, _ = call(run, capsys, argv(run, "import", "--results", str(path)))
    assert doc.result.candidates[-1].id == "S50"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "holds no address"),
        ("# only a comment\n\n", "holds no address"),
        ("\n".join(f"https://a-news.org/{n}" for n in range(51)), "holds 51 addresses"),
        (f"{URLS[0]}\nftp://a-news.org/x\n", "line 2"),
        ("javascript:alert(1)\n", "line 1"),
        ("file:///etc/passwd\n", "line 1"),
        ("https://user:pw@a-news.org/\n", "line 1"),
        (f"{URLS[0]} {URLS[1]}\n", "line 1"),
        ("https://a-news.org/" + "a" * 2048, "line 1"),
        (b"\xff\xfe\x00", "not UTF-8"),
    ],
    ids=[
        "empty",
        "comments",
        "51",
        "ftp",
        "javascript",
        "file",
        "userinfo",
        "two",
        "long",
        "bytes",
    ],
)
def test_import_refuses_the_whole_file(
    run: RunDir, tmp_path: Path, capsys: Capsys, content: str | bytes, message: str
) -> None:
    path = results(tmp_path, content)
    code, _, err = cli(argv(run, "import", "--results", str(path)), capsys, main=search.main)
    assert code == 2
    assert message in err
    assert not (run.path / "search").exists()


@pytest.mark.parametrize(
    "extra",
    [["links", "--language", "not a code"], ["import", "--results", "absent.txt"],
     ["import", "--results", "R", "--engine", "<b>x</b>"]],
    ids=["language", "missing-file", "engine"],
)  # fmt: skip
def test_bad_arguments_are_exit_2(
    run: RunDir, tmp_path: Path, capsys: Capsys, extra: list[str]
) -> None:
    good = str(results(tmp_path, URLS[0]))
    args = argv(run, extra[0], *(good if a == "R" else a for a in extra[1:]))
    assert cli(args, capsys, main=search.main)[0] == 2
    assert not (run.path / "search").exists()


@pytest.mark.parametrize("query", ["", " \u200b ", "x " * 200])
def test_an_empty_or_long_query_is_exit_2(run: RunDir, capsys: Capsys, query: str) -> None:
    args = ["links", "--run", str(run.path), "--query", query]
    assert cli(args, capsys, main=search.main)[0] == 2


def test_a_media_run_is_refused(tmp_path: Path, capsys: Capsys) -> None:
    run = media_run(tmp_path, capsys)
    code, _, err = cli(argv(run, "links"), capsys, main=search.main)
    assert code == 2
    assert "claims run" in err


@pytest.mark.parametrize(
    "out",
    [
        "board.json",
        "search/imported/x.json",
        "SEARCH/Imported/x.json",
        "search/upload",
        "../x.json",
    ],
)
def test_out_may_not_replace_the_board_or_side_files(run: RunDir, capsys: Capsys, out: str) -> None:
    before = (run.path / "board.json").read_bytes()
    assert cli(argv(run, "links", "--out", out), capsys, main=search.main)[0] == 4
    assert (run.path / "board.json").read_bytes() == before


def test_out_may_not_replace_another_schemas_output(run: RunDir, capsys: Capsys) -> None:
    from tests.conftest import record_fetch

    _, victim = record_fetch(run, URLS[0], "A page.\n")
    before = (run.path / victim).read_bytes()
    assert cli(argv(run, "links", "--out", victim), capsys, main=search.main)[0] == 4
    assert (run.path / victim).read_bytes() == before


# fetch.py --candidates


def fetch_candidates(
    run: RunDir, tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch, *args: str
) -> tuple[FetchResult, dict[str, Any], list[str]]:
    page = (
        b"<!doctype html><html><head><title>t</title></head><body><p>Words.</p>"
        b'<img src="https://pics.a-news.org/p.jpg"></body></html>'
    )
    web = Web(dict.fromkeys(URLS, page))
    monkeypatch.setattr(fetch, "make_client", lambda run, offline: web.client(tmp_path))
    out = cli(["--run", str(run.path), *args], capsys, main=fetch.main)
    assert out[0] == 0, out[2]
    rel = out[1].strip().splitlines()[-1].removeprefix("-> ")
    path = Path(rel) if Path(rel).is_absolute() else run.path / rel
    doc = json.loads(path.read_text("utf-8"))
    return FetchResult.model_validate(doc["result"]), doc["params"], web.requests


def test_fetch_takes_the_imported_addresses(
    run: RunDir, tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    rel = imported(run, tmp_path, capsys)
    result, params, requests = fetch_candidates(
        run, tmp_path, capsys, monkeypatch, "--candidates", rel
    )
    found = {item.candidate.id: item for item in result.items if item.candidate is not None}
    assert {cid: item.requested_url for cid, item in found.items()} == dict(
        zip(["S1", "S2", "S3"], URLS, strict=True)
    )
    assert all(item.requested_as == "page" and item.text is not None for item in found.values())
    assert not [url for url in requests if "pics." in url]  # no page pictures for a text search
    assert params["page_pictures"] == 0


def test_fetch_top_limits_the_candidates(
    run: RunDir, tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    rel = imported(run, tmp_path, capsys)
    result, _, _ = fetch_candidates(
        run, tmp_path, capsys, monkeypatch, "--candidates", rel, "--top", "1"
    )
    assert [item.requested_url for item in result.items] == [URLS[0]]


def test_fetch_refuses_a_links_record_and_an_edited_one(
    run: RunDir, tmp_path: Path, capsys: Capsys
) -> None:
    _, links, _ = call(run, capsys, argv(run, "links"))
    code, _, err = cli(["--run", str(run.path), "--candidates", links], capsys, main=fetch.main)
    assert code == 2
    assert "holds no candidates" in err
    rel = imported(run, tmp_path, capsys)
    path = run.path / rel
    path.write_text(path.read_text("utf-8").replace("a-news", "z-news"), encoding="utf-8")
    code, _, err = cli(["--run", str(run.path), "--candidates", rel], capsys, main=fetch.main)
    assert code == 2
    assert "not a recorded" in err


# Discovery only


def test_a_search_record_is_discovery_only(run: RunDir, tmp_path: Path, capsys: Capsys) -> None:
    schema = "irr.search/1"
    assert schema not in registered_schemas()
    assert (declared_families(schema), declared_origin(schema)) == (frozenset(), "agent")
    assert not read_citable(schema)
    claim(run, capsys)
    rel = imported(run, tmp_path, capsys)
    base = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", "supports"]
    base += ["--strength", "2", "--file", rel, "--why", "Found."]
    refused([*base, "--kind", "read", "--quote", QUERY], capsys)
    refused([*base, "--kind", "computed", "--family", "match"], capsys)
    refused([*base, "--kind", "inferred", "--origin", "domain:a-news.org"], capsys)
    ok([*base, "--kind", "inferred"], capsys)
    (item,) = load_board(run).evidence
    assert (item.origin, item.gate_tags) == ("agent", [])
