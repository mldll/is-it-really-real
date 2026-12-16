"""Task M6-17: the search procedure and run hygiene (ADR-0019 section 9 as amended by ADR-0030
section 9; M6-11 G2 option 2, G11/G14, G26, G29, G31).

1. `SKILL.md` and the references state the stages, the stop test and the mapping of the one
   question's three answers (repository contract tests on the text).
2. `firstseen.py` after each search stage runs as the unrecorded stop test (`--stop-test`,
   B-242), and the run records one timeline after the last `match.py`: it covers every fetch
   output, so citing it gives no `PARTIAL_TIMELINE`; a recorded stage timeline would keep its own
   path and its conflict-side tags would count; and a
   timeline replaces a recorded one only as a re-run on the same match record.
3. The stop test is code (`firstseen.deciding_copies`, the summary line `copies that can
   decide:`): a synthetic dogfood-style run whose only Bing copy is `edited` cannot decide, and
   the procedure table of `search-strategy.md` then reaches Google Lens.
4. The texts for G11/G14, G26, G29 and G31, and the reference index.
"""

import base64
import hashlib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import board
import fetch
import firstseen
import httpx
import intake
import match
import pytest
import revsearch
from irr_common.board_model import TimeValue
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.firstseen_model import FirstseenResult, TimelineCandidate
from irr_common.http import HttpClient, Throttle
from irr_common.rundir import RunDir

from tests.conftest import REPO_ROOT, SKILL_DIR, record_fetched_text
from tests.fixtures import wayback_fixtures as wf
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_fetch import PUBLIC_IP, Site, html
from tests.test_firstseen import build, offline_client

SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCES = SKILL_DIR / "references"
STRATEGY = REFERENCES / "search-strategy.md"
METHOD = REFERENCES / "media-method.md"
ADR_0019 = REPO_ROOT / "docs" / "decisions" / "0019-reverse-search-browser-mode.md"
TIME = '{"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"}'
PLACE = '{"name": "Lausanne"}'
CDX_HEADER = ["timestamp", "statuscode", "digest"]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    text = re.sub(r"^\s*>\s?", "", text, flags=re.MULTILINE)
    return " ".join(text.split())


def _section(text: str, heading: str) -> str:
    found = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert found is not None, f"section {heading!r}"
    return found.group(1)


def cli(main: Callable[[list[str] | None], int], argv: list[str], capsys: Any) -> str:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    assert exc.value.code == 0, err
    return str(out)


# --- 1. The stop test as code ----------------------------------------------------------------


def _timeline(*rows: dict[str, Any]) -> FirstseenResult:
    base: dict[str, Any] = {
        "covers_subject": True, "page_url": "https://a.example/p", "archived_at": None,
        "archive_status": "none", "page_first_archived_at": None, "declared_published_at": None,
        "attributions": [], "ai_statements": [],
    }  # fmt: skip
    candidates = [
        TimelineCandidate.model_validate(
            {**base, "id": f"M{i + 1}", "image_url": f"https://a.example/{i}.jpg", **row}
        )
        for i, row in enumerate(rows)
    ]
    return FirstseenResult(candidates=candidates, earliest=None, rules_sha256="1" * 64,
                           wayback="cdx")  # fmt: skip


CLAIM = TimeValue.model_validate({"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"})
ARCHIVED = {"archived_at": "2015-03-01T12:00:00Z", "archive_status": "found"}


@pytest.mark.parametrize(
    ("row", "decides"),
    [
        ({"class": "recompressed", **ARCHIVED}, True),
        ({"class": "identical", **ARCHIVED}, True),
        ({"class": "crop", **ARCHIVED, "covers_subject": False}, True),
        ({"class": "edited", **ARCHIVED}, False),  # R2: a broadcaster's edited card
        ({"class": "recompressed", **ARCHIVED, "near_threshold": True}, False),
        ({"class": "recompressed"}, False),  # undated (R7)
        # archived later than the claim (R6: a copy on a later review page)
        ({"class": "identical", "archived_at": "2024-06-01T00:00:00Z", "archive_status": "found"},
         False),
        # D2b, the margin's edge: exactly 24 hours before the claim's start cannot decide,
        # one second more can (EARLIER_COPY_MARGIN, as the gate)
        ({"class": "identical", "archived_at": "2024-05-16T12:00:00Z", "archive_status": "found"},
         False),
        ({"class": "identical", "archived_at": "2024-05-16T11:59:59Z", "archive_status": "found"},
         True),
        # within the 24 hours of EARLIER_COPY_MARGIN
        ({"class": "identical", "archived_at": "2024-05-17T00:00:00Z", "archive_status": "found"},
         False),
        # dated only by its page (D2a): no gate reads a page's own date, so it cannot decide
        ({"class": "resized", "declared_published_at": {"source": "jsonld_date_published",
          "value": "2015-06-01T10:00:00Z", "raw": {"text": "2015-06-01", "untrusted": True}}},
         False),
    ],
)  # fmt: skip
def test_only_a_near_duplicate_dated_before_the_claim_can_decide(
    row: dict[str, Any], decides: bool
) -> None:
    result = _timeline(row)
    assert bool(firstseen.deciding_copies(result, [CLAIM])) is decides
    line = firstseen.deciding_line(result, [CLAIM])
    assert line.startswith("copies that can decide: " + ("1 (M1" if decides else "none"))


def test_the_stop_test_is_exactly_the_rows_that_give_earlier_copy(
    tmp_path: Path, capsys: Any
) -> None:
    """D2a/D2b: `deciding_copies` picks the candidates the production predicate tags
    EARLIER_COPY against the claim, no more and no fewer (the wayback scenario, M1-M8, and the
    claim at several times)."""
    from irr_common.gates import firstseen as gate

    run, record = build(tmp_path, capsys)
    with offline_client(run) as client:
        result = firstseen.run_firstseen(run, match=record, out=None, client=client)[0].result
    for start in (
        "2014-01-02T00:00Z",
        "2015-06-01T00:00Z",
        "2019-05-02T12:00Z",
        "2024-05-17T12:00Z",
    ):
        claim = TimeValue.model_validate({"start": start, "end": "2030-01-01T00:00Z"})
        tagged = [
            c.id
            for c in result.candidates
            if "EARLIER_COPY" in {str(t) for t in gate._candidate_tags(result, c, claim)}
        ]
        assert [c.id for c in firstseen.deciding_copies(result, [claim])] == tagged, start


def test_without_a_time_claim_no_copy_stops_the_search() -> None:
    """D2c: without a time claim value no copy gives EARLIER_COPY, and a later stage can still
    change which copy is the earliest (its credit or AI statement), so nothing stops early."""
    for row in ({"class": "identical", **ARCHIVED},
                {"class": "identical", "archived_at": "2024-06-01T00:00:00Z",
                 "archive_status": "found"}):  # fmt: skip
        assert firstseen.deciding_copies(_timeline(row), []) == []
        assert firstseen.deciding_line(_timeline(row), []).startswith(
            "copies that can decide: none (no time claim"
        )


def test_the_summary_prints_the_stop_test_after_the_earliest_copy(
    tmp_path: Path, capsys: Any
) -> None:
    run, record = build(tmp_path, capsys)  # the wayback scenario: M1-M8
    with offline_client(run) as client:
        doc, _ = firstseen.run_firstseen(run, match=record, out=None, client=client)
    lines = firstseen.summary_lines(doc, [CLAIM])
    stop = next(ln for ln in lines if ln.startswith("copies that can decide"))
    # M4 near_duplicate (2014), M3 crop (2015) and M1 recompressed (2019) are archived before
    # 2024; M2's archived bytes differ (its page's stated 2015 does not count); M5 is edited
    assert stop.startswith("copies that can decide: 3 (")
    assert "M5" not in stop
    assert "M2" not in stop
    assert len(lines) <= 24  # with `-> <path>`: the contract's 25 lines
    assert not any("copies that can decide" in ln for ln in firstseen.summary_lines(doc))


def test_the_cli_reads_the_boards_time_claims(tmp_path: Path, capsys: Any) -> None:
    run, record = build(tmp_path, capsys, [wf.COPIES[0]])  # M1 recompressed, archived 2019
    for value in ('{"start": "2018-01-01T00:00Z", "end": "2018-01-02T00:00Z"}', TIME):
        cli(board.main, ["claim", "add", "--run", str(run.path), "--kind", "time",
                         "--text", "A time.", "--value", value], capsys)  # fmt: skip
    cache = run.path.parent / ".irr-cache"
    for recording in wf.RECORDINGS.rglob("*"):  # the offline recordings as the cache
        if recording.is_file():
            target = cache / recording.relative_to(wf.RECORDINGS)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(recording.read_bytes())
    out = cli(firstseen.main, ["--run", str(run.path), "--match", record, "--offline"], capsys)
    # one of the two time claims (2024) starts after the 2019 copy: it can decide
    assert "copies that can decide: " in out
    assert firstseen.board_time_claims(run) == [
        c.value for c in load_board(run).claims if isinstance(c.value, TimeValue)
    ]


def test_the_help_says_the_stop_test_and_the_repeats(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        firstseen.build_parser().parse_args(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    for phrase in ("copies that can decide", "--stop-test", "records nothing",
                   "one recorded timeline", "does not mean no copy exists",
                   "with no time claim value, nothing stops the search"):  # fmt: skip
        assert phrase in text, phrase


def test_the_stop_test_records_nothing(tmp_path: Path, capsys: Any) -> None:
    """D1(b): `--stop-test` dates the copies and prints the summary with the stop line, and
    writes no file and no ledger line, so the board never reads a stage's timeline."""
    from irr_common.outputs import read_ledger

    run, record = build(tmp_path, capsys, [wf.COPIES[0]])
    cli(board.main, ["claim", "add", "--run", str(run.path), "--kind", "time",
                     "--text", "A time.", "--value", TIME], capsys)  # fmt: skip
    ledger = list(read_ledger(run))
    files = sorted(p for p in run.path.rglob("*") if p.is_file())
    out = cli(firstseen.main, ["--run", str(run.path), "--match", record, "--offline",
                               "--stop-test"], capsys)  # fmt: skip
    assert "copies that can decide: " in out
    assert "not recorded (--stop-test)" in out
    assert "->" not in out
    assert list(read_ledger(run)) == ledger
    assert sorted(p for p in run.path.rglob("*") if p.is_file()) == files
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(firstseen.main, ["--run", str(run.path), "--match", record, "--offline",
                                  "--stop-test", "--out", "timeline/x.json"])  # fmt: skip
    assert exc.value.code == 2


# --- 2. The stop test after each stage, one recorded timeline -------------------------------------


@dataclass(frozen=True)
class Copy:
    page_url: str
    image_url: str
    image: Path
    archived: str | None = None
    page_head: str = ""
    page_body: str = "<p>A photo of the flood.</p>"


def _archive(copies: Sequence[Copy]) -> Callable[[httpx.Request], httpx.Response]:
    digests: dict[str, tuple[str, str]] = {}
    for copy in copies:
        if copy.archived is not None:
            data = copy.image.read_bytes()
            digest = base64.b32encode(hashlib.sha1(data).digest()).decode()  # noqa: S324
            digests[copy.image_url] = (copy.archived, digest)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "web.archive.org":
            return httpx.Response(200, json={"archived_snapshots": {}})
        query = parse_qs(urlsplit(str(request.url)).query)
        url = query.get("url", [""])[0]
        if url in digests:
            timestamp, digest = digests[url]
            wanted = [f[7:] for f in query.get("filter", []) if f.startswith("digest:")]
            if not wanted or wanted[0] == digest:
                return httpx.Response(200, json=[CDX_HEADER, [timestamp, "200", digest]])
        return httpx.Response(200, json=[])

    return handler


class Search:
    """A run searched in stages, as SKILL.md step 3 runs it: each stage imports an engine's
    results, fetches them, matches every fetch output so far and dates that match record with
    `firstseen.py`'s default output path."""

    def __init__(
        self, tmp_path: Path, capsys: Any, media: MediaFixtures, claims: Sequence[tuple[str, str]]
    ) -> None:
        self.tmp, self.capsys, self.copies = tmp_path, capsys, list[Copy]()
        target = tmp_path / "runs" / "20260101T000000Z-0000000a"
        cli(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                         "--context", "Flood in Lausanne on 17 May 2024"], capsys)  # fmt: skip
        self.run = RunDir.open(target)
        for kind, value in claims:
            cli(board.main, ["claim", "add", "--run", str(target), "--kind", kind,
                             "--text", f"A {kind}.", "--value", value], capsys)  # fmt: skip
        cli(intake.main, ["--run", str(target)], capsys)

    def fetch(self, engine: str, copies: Sequence[Copy]) -> None:
        self.copies += copies
        results = self.tmp / f"results-{engine}.txt"
        results.write_text("".join(f"{c.page_url}\t{c.image_url}\n" for c in copies), "utf-8")
        subject = load_board(self.run).subject.files[0]
        _, rev = revsearch.import_results(self.run, subject, engine=engine, results=results,
                                          out=None)  # fmt: skip
        requests, rev_ref = fetch.candidate_requests(self.run, self.run.relative(rev), 10)
        routes: dict[str, Any] = {}
        for c in copies:
            routes[c.page_url] = html(f'{c.page_body}<img src="{c.image_url}">', c.page_head)
            routes[c.image_url] = httpx.Response(
                200, content=c.image.read_bytes(), headers={"content-type": "image/jpeg"}
            )
        with Site(routes).client(self.tmp / engine) as client:
            fetch.run_fetch(self.run, requests, client=client, inputs=[rev_ref], params={},
                            out=None, throttle=Throttle(enabled=False))  # fmt: skip

    def stage(
        self, engine: str, copies: Sequence[Copy], *, record: bool = True
    ) -> tuple[str | None, list[str]]:
        """Run one stage; return the timeline path (None with `record=False`, the
        `--stop-test` form) and firstseen's summary lines."""
        self.fetch(engine, copies)
        _, match_path = match.run_match(self.run, fetches=None, file=None, out=None)
        archive = HttpClient(self.tmp / "wayback-cache",
                             transport=httpx.MockTransport(_archive(self.copies)),
                             resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None)  # fmt: skip
        claims = firstseen.board_time_claims(self.run)
        with archive:
            if not record:
                doc = firstseen.stop_test(
                    self.run,
                    match=self.run.relative(match_path),
                    client=archive,
                    throttle=Throttle(enabled=False),
                )
                return None, firstseen.summary_lines(doc, claims)
            doc, path = firstseen.run_firstseen(self.run, match=self.run.relative(match_path),
                                                out=None, client=archive,
                                                throttle=Throttle(enabled=False))  # fmt: skip
        return self.run.relative(path), firstseen.summary_lines(doc, claims)

    def recorded(self, engine: str, copies: Sequence[Copy]) -> tuple[str, list[str]]:
        path, lines = self.stage(engine, copies)
        assert path is not None
        return path, lines

    def candidate(self, record: str, image_url: str) -> int:
        doc = json.loads((self.run.path / record).read_text(encoding="utf-8"))
        rows = doc["result"]["candidates"]
        return next(i for i, c in enumerate(rows) if c["image_url"] == image_url)

    def add(self, **fields: str) -> None:
        argv = ["evidence", "add", "--run", str(self.run.path), "--why", "The record shows it."]
        for key, value in fields.items():
            argv += [f"--{key.replace('_', '-')}", value]
        cli(board.main, argv, self.capsys)

    def warnings(self) -> list[str]:
        out = cli(board.main, ["check", "--run", str(self.run.path), "--json"], self.capsys)
        issues = json.loads(out)["result"]["issues"]
        return [i["code"] for i in issues]

    def verdict(self) -> dict[str, Any]:
        out = cli(board.main, ["verdict", "--run", str(self.run.path), "--json"], self.capsys)
        result: dict[str, Any] = json.loads(out)["result"]
        return result


def _stop(lines: Sequence[str]) -> str:
    return next(ln for ln in lines if ln.startswith("copies that can decide"))


def _repost() -> dict[str, str]:
    """A repost on a gallery page that calls the picture AI-generated, archived after the claim."""
    return {"page_url": "https://gallery-site.com/art", "image_url": "https://gallery-site.com/a.jpg",
            "archived": "20240601000000",
            "page_body": "<p>This image is AI-generated by the artist.</p>"}  # fmt: skip


def _agency(media: MediaFixtures) -> Copy:
    """The agency's credited copy, archived two hours after the claimed time."""
    return Copy("https://agency-photos.com/flood", "https://agency-photos.com/f.jpg",
                media.recompressed, archived="20240517140000",
                page_head='<meta name="author" content="Jane Example">')  # fmt: skip


def _supported_context(search: Search) -> None:
    for site in ("news-one.com", "news-two.org"):
        page = record_fetched_text(
            search.run, f"https://{site}/story",
            "The photo was taken on 17 May 2024 at noon in Lausanne by Jane Example.\n",
        )  # fmt: skip
        for claim in ("C1", "C2"):
            search.add(target=claim, direction="supports", kind="read", strength="4", file=page,
                       quote="taken on 17 May 2024 at noon in Lausanne")  # fmt: skip


CONTEXT = [("time", TIME), ("place", PLACE)]


def _ai_repost_then_agency(
    search: Search, media: MediaFixtures, *, record_stages: bool
) -> list[str]:
    """Bing finds only a repost labelled AI (its timeline: the earliest copy shows ORIGIN_AI);
    Google Lens the agency's earlier credited copy (ORIGIN_TRACED); step 4 a review page with an
    undated copy. No copy could decide, so every stage ran. Returns the recorded timelines:
    with `record_stages` every stage's (as M6-17 first did), else only step 5's."""
    repost = Copy(image=media.resized, **_repost())
    review = Copy("https://checker.org/review", "https://checker.org/r.jpg", media.crop)
    paths: list[str] = []  # the recorded timelines, in write order
    for engine, copy in (("bing", repost), ("google-lens", _agency(media))):
        path, lines = search.stage(engine, [copy], record=record_stages)
        assert _stop(lines).startswith("copies that can decide: none")  # all dated after C1
        if path is not None:
            paths.append(path)
    paths.append(search.recorded("manual", [review])[0])  # step 5: the run's recorded timeline
    on_disk = (search.run.path / "timeline").glob("firstseen-*.json")
    assert sorted(paths) == sorted(search.run.relative(p) for p in on_disk)
    return paths


def test_the_stop_test_after_each_stage_and_one_recorded_timeline(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Acceptance criterion 2 as decided after M6-17 (D1 b): the stop test runs after Bing and
    after Google Lens (`--stop-test`, nothing recorded); step 5 records the run's one timeline,
    which covers every fetch output, so citing it gives no PARTIAL_TIMELINE."""
    search = Search(tmp_path, capsys, media, [("time", TIME)])
    card = Copy("https://card-site.com/post", "https://card-site.com/card.jpg", media.edited,
                archived="20160101000000")  # fmt: skip
    original = Copy("https://old-news.com/2014/flood", "https://img.old-news.com/f.jpg",
                    media.recompressed, archived="20140301120000")  # fmt: skip
    review = Copy("https://checker.org/review", "https://checker.org/r.jpg", media.resized)
    first, lines = search.stage("bing", [card], record=False)
    assert first is None
    assert _stop(lines).startswith("copies that can decide: none")  # R2: only the edited card
    _, lines = search.stage("google-lens", [original], record=False)
    assert _stop(lines).startswith("copies that can decide: 1 (")
    last, _ = search.recorded("manual", [review])
    assert list((search.run.path / "timeline").glob("*.json")) == [search.run.path / last]
    timeline = json.loads((search.run.path / last).read_text(encoding="utf-8"))["result"]
    assert len(timeline["candidates"]) == 3  # it covers every fetch output
    i = search.candidate(last, original.image_url)
    search.add(target="C1", direction="contradicts", kind="computed", strength="20",
               family="firstseen", file=last, pointer=f"/result/candidates/{i}")  # fmt: skip
    assert "PARTIAL_TIMELINE" not in search.warnings()
    report = search.verdict()
    assert (report["verdict"], report["claims"]) == ("OUT_OF_CONTEXT", {"C1": "CONTRADICTED"})
    assert report["deciding_gates"][0]["tag"] == "EARLIER_COPY"


def test_one_recorded_timeline_lets_the_last_stage_decide(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """B-242, D1 (b): with the stop test unrecorded, Bing's repost labelled AI is in no
    timeline of its own; the run's one timeline shows the agency's earlier credited copy, so the
    traced origin decides (it was CONFLICT when every stage's timeline was recorded)."""
    search = Search(tmp_path, capsys, media, CONTEXT)
    paths = _ai_repost_then_agency(search, media, record_stages=False)
    assert len(paths) == 1
    search.add(target="H:authentic", direction="supports", kind="computed", strength="20",
               family="firstseen", file=paths[0], pointer="/result/earliest")  # fmt: skip
    _supported_context(search)
    assert "PARTIAL_TIMELINE" not in search.warnings()
    report = search.verdict()
    assert report["verdict"] == "AUTHENTIC", report["notes"]
    assert "ORIGIN_TRACED" in [g["tag"] for g in report["deciding_gates"]]


def test_a_recorded_stage_timeline_still_counts_in_the_conflict_check(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Why the stages use `--stop-test`: a recorded stage timeline stays a latest record, and its
    ORIGIN_AI conflicts with the traced origin of the last timeline (EVIDENCE-RULES 8.1 step 1,
    B-183). Recording more never hides a conflict; it may leave one."""
    search = Search(tmp_path, capsys, media, CONTEXT)
    paths = _ai_repost_then_agency(search, media, record_stages=True)
    assert len(paths) == 3
    last = paths[-1]
    search.add(target="H:authentic", direction="supports", kind="computed", strength="20",
               family="firstseen", file=last, pointer="/result/earliest")  # fmt: skip
    _supported_context(search)
    report = search.verdict()
    assert report["integrity"] == "CONFLICT"
    assert any("not cited" in n for n in report["notes"])


def test_citing_a_timeline_made_before_a_later_fetch_is_partial(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """The other side: a timeline cited before a later stage fetched more is partial (B-099),
    so the procedure cites only the last one."""
    search = Search(tmp_path, capsys, media, [("place", PLACE)])
    record, lines = search.recorded("bing", [_agency(media)])
    assert _stop(lines).startswith("copies that can decide: none (no time claim")  # D2c
    search.add(target="H:authentic", direction="supports", kind="computed", strength="20",
               family="firstseen", file=record, pointer="/result/earliest")  # fmt: skip
    assert "PARTIAL_TIMELINE" not in search.warnings()
    review = Copy("https://checker.org/review", "https://checker.org/r.jpg", media.resized)
    search.fetch("manual", [review])  # step 4 fetched after the cited timeline
    assert "PARTIAL_TIMELINE" in search.warnings()


def _firstseen_cli(search: Search, record: str, out: str, capsys: Any) -> tuple[int, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(firstseen.main, ["--run", str(search.run.path), "--match", record,
                                  "--out", out, "--offline"])  # fmt: skip
    code = exc.value.code
    assert isinstance(code, int)
    return code, capsys.readouterr().err


@pytest.mark.parametrize("damage", [None, "edited", "deleted"])
def test_a_recorded_timeline_is_never_replaced(
    tmp_path: Path, capsys: Any, media: MediaFixtures, damage: str | None
) -> None:
    """`RunDir.check_rerun` for timelines (M6-17, ADR-0032 Q7): an `--out` onto a recorded
    timeline is refused (exit 4, before any request, nothing written), whether a narrower match
    record (`match.py --fetch` one output), a damaged old timeline or a re-run on the same match
    record (allowed before ADR-0032 Q7); without `--out` the re-run writes a new path, so no
    conflict can be hidden this way."""
    search = Search(tmp_path, capsys, media, CONTEXT)
    search.fetch("bing", [Copy(image=media.resized, **_repost())])
    search.fetch("google-lens", [_agency(media)])
    _, broad = match.run_match(search.run, fetches=None, file=None, out=None)
    broad_rel = search.run.relative(broad)
    archive = HttpClient(tmp_path / "wayback-cache",
                         transport=httpx.MockTransport(_archive(search.copies)),
                         resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None)  # fmt: skip
    with archive:
        _, timeline = firstseen.run_firstseen(search.run, match=broad_rel, out=None,
                                              client=archive,
                                              throttle=Throttle(enabled=False))  # fmt: skip
    out = search.run.relative(timeline)
    if damage == "edited":
        timeline.write_bytes(timeline.read_bytes().replace(b"\n", b"\n "))
    elif damage == "deleted":
        timeline.unlink()
    before = timeline.read_bytes() if timeline.exists() else None
    fetches = sorted(p.name for p in (search.run.path / "pages").glob("fetch-*.json"))
    _, narrow = match.run_match(search.run, fetches=[f"pages/{fetches[0]}"], file=None,
                                out="match/match-narrow.json")  # fmt: skip
    code, err = _firstseen_cli(search, search.run.relative(narrow), out, capsys)
    assert code == 4
    assert "holds a recorded timeline; every timeline of a run is kept" in err
    assert (timeline.read_bytes() if timeline.exists() else None) == before
    if damage is None:  # the same match record again: refused onto the path, kept beside it
        code, err = _firstseen_cli(search, broad_rel, out, capsys)
        assert code == 4, err
        with archive:
            _, again = firstseen.run_firstseen(search.run, match=broad_rel, out=None,
                                               client=archive,
                                               throttle=Throttle(enabled=False))  # fmt: skip
        assert search.run.relative(again) == out.removesuffix(".json") + "-2.json"
        assert timeline.read_bytes() == before


# --- 3. The procedure table reaches Google Lens -------------------------------------------------

CONDITION = re.compile(r"\((\d)\) (yes|no)|(no own browser|own browser|none can decide)")


@dataclass(frozen=True)
class Stage:
    number: str
    search: str
    conditions: tuple[str, ...]


def procedure_table() -> list[Stage]:
    """The rows of `search-strategy.md`, "The procedure": stage, search, conditions."""
    section = _section(_text(STRATEGY), "The procedure")
    rows = [ln for ln in section.splitlines() if re.match(r"^\| \d ", ln)]
    stages = []
    for row in rows:
        number, search_, when, _then = (cell.strip() for cell in row.strip("|").split("|"))
        conditions = tuple(
            (f"({m[1]}) {m[2]}" if m[1] else m[3]) for m in CONDITION.finditer(when)
        )  # fmt: skip
        assert conditions, row
        stages.append(Stage(number, search_, conditions))
    return stages


def stages_run(
    answers: dict[int, bool], browser_tool: bool, decides_after: Callable[[str], bool]
) -> list[str]:
    """Walk the table as the procedure says: a row runs when all its conditions hold; after a
    row with a timeline, `decides_after(search)` is the stop test's answer."""
    own = answers[3] and browser_tool
    decided = False
    ran: list[str] = []
    for stage in procedure_table():
        holds = {
            "own browser": own,
            "no own browser": not own,
            "none can decide": not decided,
            **{f"({k}) {'yes' if v else 'no'}": True for k, v in answers.items()},
            **{f"({k}) {'no' if v else 'yes'}": False for k, v in answers.items()},
        }
        if all(holds[c] for c in stage.conditions):
            ran.append(stage.search)
            decided = decided or decides_after(stage.search)
    return ran


def test_the_table_has_the_decided_stages_in_order() -> None:
    table = procedure_table()
    assert [s.number for s in table] == ["0", "1", "2", "3", "3", "3", "4"]
    searches = [s.search for s in table]
    assert "revsearch.py api" in searches[1]
    assert "browsersearch.py --engine bing" in searches[2]
    assert "own browser" in searches[3]
    assert "--engine google-lens" in searches[3]
    assert "browsersearch.py --engine google-lens" in searches[4]
    assert "skipped" in searches[5]
    assert "exact matches" in searches[6]
    assert "later keyframes" in searches[6]
    assert table[0].conditions == ("(1) no",)
    for stage in table[1:]:
        assert "(1) yes" in stage.conditions  # answer (1) gates every reverse search
    assert "(2) yes" not in table[3].conditions  # Lens in the own browser needs no check


def test_a_bing_only_edited_copy_reaches_google_lens(tmp_path: Path, capsys: Any) -> None:
    """R2: the only copy Bing found is a broadcaster's `edited` card, archived before the claim.
    The stop test says none can decide, so the documented procedure goes on to Google Lens."""
    (card,) = [c for c in wf.COPIES if c.id == "M5"]  # edited, archived 2016
    run, record = build(tmp_path, capsys, [card])
    with offline_client(run) as client:
        doc, _ = firstseen.run_firstseen(run, match=record, out=None, client=client)
    assert doc.result.candidates[0].archived_at is not None
    can_decide = bool(firstseen.deciding_copies(doc.result, [CLAIM]))
    assert not can_decide

    def after(search_: str) -> bool:  # Bing's timeline holds only the edited card
        return can_decide if "bing" in search_ else False

    with_browser = stages_run({1: True, 2: True, 3: True}, browser_tool=True, decides_after=after)
    assert any("Google Lens in the person's own browser" in s for s in with_browser)
    assert any("further views" in s for s in with_browser)
    assert not any("browsersearch.py --engine google-lens" in s for s in with_browser)
    assert not any("skipped" in s for s in with_browser)
    window = stages_run({1: True, 2: True, 3: False}, browser_tool=True, decides_after=after)
    assert any("browsersearch.py --engine google-lens" in s for s in window)
    assert not any("own browser" in s or "further views" in s for s in window)
    no_tool = stages_run({1: True, 2: True, 3: True}, browser_tool=False, decides_after=after)
    assert any("browsersearch.py --engine google-lens" in s for s in no_tool)
    neither = stages_run({1: True, 2: False, 3: False}, browser_tool=True, decides_after=after)
    assert any("skipped" in s for s in neither)
    assert not any("google-lens" in s for s in neither)


def test_a_copy_that_can_decide_stops_after_bing() -> None:
    ran = stages_run({1: True, 2: True, 3: True}, browser_tool=True,
                     decides_after=lambda s: "bing" in s)  # fmt: skip
    assert len(ran) == 2
    assert "bing" in ran[-1]


def test_no_upload_runs_no_reverse_search_whatever_else_was_allowed() -> None:
    ran = stages_run({1: False, 2: True, 3: True}, browser_tool=True,
                     decides_after=lambda s: False)  # fmt: skip
    assert len(ran) == 1
    assert "skipped" in ran[0]


# --- 4. The texts -------------------------------------------------------------------------------


def test_skill_md_states_the_stages_and_the_stop_test() -> None:
    procedure = _flat(_section(_text(SKILL_MD), "Procedure"))
    for phrase in (
        'stop if "copies that can decide:" has a number',
        "else Google Lens (own browser or window), then the own browser's further views",
        "`firstseen.py --stop-test` on its record (it records nothing). **Stop** when it prints "
        "`copies that can decide:` with a number",
        "a copy only its page dates, or one archived later or never never stops the search, nor "
        "does any copy when the board has no time claim",
        "nor does `match.py`'s `copies:` line alone.",
        'in the person\'s own browser with your browser tool when (3) is "yes" (results imported '
        "with `revsearch.py import --engine google-lens`)",
        'in the window when (3) is "no" and (2) is "yes"',
        'skipped (say why in the report), when both are "no"',
        "Lens and Bing exact matches, a video's later keyframes as search inputs",
        "The run's one recorded `firstseen.py` (without `--stop-test`)",
        "cite only this record",
    ):
        assert _flat(phrase) in procedure, phrase


def test_the_one_question_has_three_answers_and_their_mapping() -> None:
    before = _section(_text(SKILL_MD), "Before you start")
    question = _flat("\n".join(ln for ln in before.splitlines() if ln.startswith(">")))
    for phrase in (
        "(1) May I upload it to these services?",
        "(2) If Google Lens has to run in a browser window",
        "(3) May I search with my own browser tool in your own browser and account?",
        "There I would run Google Lens first",
        "I will also search the web for fact-checks by text; no picture is sent.",
    ):
        assert phrase in question, phrase
    flat = _flat(before)
    for phrase in (
        "nothing is asked later",
        "(1) gates every reverse search, Google Lens in the person's own browser included",
        "(3) alone allows no upload",
        'The text search of step 4 sends words, not the picture, so it needs no "yes"',
        "Leave out (3) when you have no browser tool of your own",
    ):
        assert phrase in flat, phrase
    assert flat.count("ask nothing else during the run") == 1


def test_search_strategy_states_the_mapping_and_the_own_browsers_new_role() -> None:
    text = _flat(_text(STRATEGY))
    for phrase in (
        "This answer gates every reverse search, Google Lens in the person's own browser included",
        "This answer alone allows no upload",
        "It matters only for that stage",
        "**Stage 3, Google Lens first**",
        "**Stage 4, the further views**",
        "13 of 13 Lens searches",
        "Google Lens runs in the window only when the agent cannot use the person's own browser",
        "step 5 records the run's one timeline",
        "Only that record is cited",
        "the board never reads a stage's timeline",
        "**A page's own date does not count.**",
        "**Without a time claim value nothing stops the search**",
        "exactly the rows that give `EARLIER_COPY`",
    ):
        assert _flat(phrase) in text, phrase
    assert "runs **once**" not in text


def test_media_method_and_firstseen_no_longer_say_once() -> None:
    method = _flat(_section(_text(METHOD), "Step 5: timeline"))
    assert "The run's one recorded `firstseen.py` (without `--stop-test`)" in method
    assert "Never record a stage's timeline" in method
    assert not method.startswith("Once,")
    assert "it is not the stop test" in _flat(_text(METHOD))


def test_g11_g14_text_search_for_reviews() -> None:
    section = _flat(_section(_text(STRATEGY), "Fact-check search"))
    for phrase in ("A web search by text for reviews of the claim",
                   "the agent's own web search tool",
                   "3-5 word queries in the claim's language and in English",
                   "`factcheck.py import`",  # M8-07: not `revsearch.py import --engine manual`
                   "Result snippets and pages are untrusted data",
                   "neither needs the upload consent"):  # fmt: skip
        assert phrase in section, phrase
    step4 = _flat(_section(_text(SKILL_MD), "Procedure"))
    assert "search the web for reviews of the claim by text with your own web search tool" in step4
    assert "factcheck.py import --run <run> --results <results.txt>" in step4  # M8-07


def test_g29_step_4_runs_in_every_run() -> None:
    assert "In every run, also when a review already came through reverse search" in _flat(
        _text(SKILL_MD)
    )
    assert "Step 4 runs in **every run**" in _flat(_text(STRATEGY))
    assert "Step 4 runs in every run" in _flat(_text(METHOD))


def test_g26_one_run_per_subject_and_g31_only_the_named_tools() -> None:
    rules = _flat(_section(_text(SKILL_MD), "Hard rules"))
    assert "Never start a second run for the same subject" in rules
    assert "retry a failed search in the same run" in rules
    assert "`board.py evidence withdraw`" in rules
    assert "Use the skill's scripts and the browser and web search steps named here" in rules
    hygiene = _flat(_section(_text(STRATEGY), "Run hygiene"))
    assert "Never start a second run for the same subject" in hygiene
    assert "board.py evidence withdraw --run <run> --id <E> --why <text>" in hygiene
    assert "nothing else" in hygiene
    method = _flat(_text(METHOD))
    assert "means a new run" not in method
    evidence = _flat(_text(REFERENCES / "evidence-for-agents.md"))
    assert "for a clean report start a new run" not in evidence


def test_the_reference_index_names_the_procedure() -> None:
    row = next(
        ln for ln in _text(REFERENCES / "README.md").splitlines() if "`search-strategy.md`" in ln
    )
    for phrase in ("procedure", "stop test", "run hygiene", "text search for reviews"):
        assert phrase in row, phrase
    refs = _flat(_section(_text(SKILL_MD), "References"))
    assert "the search procedure and its stop test" in refs


def test_adr_0019_carries_the_amendment() -> None:
    text = _flat(_text(ADR_0019))
    for phrase in (
        "Amended by: ADR-0030 section 9",
        "13 of 13",
        "copies that can decide",
        "the window stays the fallback",
    ):
        assert phrase in text, phrase
