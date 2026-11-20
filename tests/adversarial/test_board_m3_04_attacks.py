"""Adversarial tests for task M3-04: the board-facing part of `irr.firstseen/1`
(`irr_common/gates/firstseen.py`, `firstseen.py`; EVIDENCE-RULES sections 3-5 and 9; ADR-0015
section 3, B-065; ADR-0016 sections 2-3 and 5).

Each test attacks the origin resolver (a candidate at `/result/candidates/<i>` or the earliest
copy at `/result/earliest` -> `domain:` of its `page_url`), the shared group (`irr.match/1`),
the declared family (`firstseen`), or the record `firstseen.py` builds: `archived_at` (the only
gate time: a digest-matched status-200 CDX capture of the image URL), the earliest copy (only
`identical`, `recompressed`, `resized`, or `crop` covering the subject) and the statements it
carries (its own page and image only).

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test
is an attack that failed ("holds").

Fetch outputs are recorded through `RunDir.write_output` as `fetch.py` writes them; match
records are written by `match.py` itself and firstseen records by `firstseen.py` itself; the
archive is an `httpx.MockTransport` (no socket). No ledger line is forged.
"""

import base64
import hashlib
import json
import math
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import firstseen
import httpx
import match
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    ComputedSourceError,
    DetectorRuleError,
    EvidenceSpec,
    OriginRuleError,
    add_evidence,
)
from irr_common.board_model import Board, Evidence, GateTag, Subject, TimeValue, add_claim
from irr_common.board_rules import score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import UntrustedText
from irr_common.fetch_model import (
    CandidateRef,
    FetchedFile,
    FetchItem,
    FetchResult,
    PageOriginBasis,
    Statement,
)
from irr_common.http import HttpClient, Throttle
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures

RUN_ID = "20260304T050607Z-0123abcd"
REV = "a" * 64
PUBLIC_IP = "93.184.216.34"
CDX_HEADER = ["timestamp", "statuscode", "digest"]
SITE_A = "https://www.site-a.com/story"
SITE_B = "https://news.site-b.org/item"
NEAR_SITE = "https://near-site.net/p"
EDIT_SITE = "https://edit-site.net/p"
CROP_SITE = "https://crop-site.net/p"
CREDIT_A = Statement(rule="meta:author", excerpt=UntrustedText(text="Alice Photographer"))
CREDIT_B = Statement(rule="meta:author", excerpt=UntrustedText(text="Bob Reporter"))
CREDIT_X = Statement(rule="meta:author", excerpt=UntrustedText(text="Mallory Impostor"))
AI_B = Statement(rule="ai-generated-label", excerpt=UntrustedText(text="Made with an AI tool"))


# --- Run, fetch outputs, match and firstseen records -------------------------------------------


def ref(n: int) -> CandidateRef:
    return CandidateRef(revsearch_sha256=REV, id=f"K{n}")


def digest_of(data: bytes) -> str:
    return base64.b32encode(hashlib.sha1(data).digest()).decode("ascii")  # noqa: S324 - CDX


def image_item(
    run: RunDir,
    source: Path,
    name: str,
    candidate: CandidateRef | None,
    *,
    url: str | None = None,
    found_on: str | None = None,
    basis: PageOriginBasis | None = "engine",
) -> FetchItem:
    rel = f"pages/images/{name}"
    target = run.path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    data = target.read_bytes()
    final = url or f"https://cdn.example.org/{name}"
    return FetchItem(
        requested_url=final, final_url=final, outcome="fetched", status=200,
        content_type="image/jpeg", kind="image",
        body=FetchedFile(path=rel, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)),
        text=None, text_truncated=False, sha1_base32=digest_of(data), title=None, dates=[],
        attributions=[], ai_statements=[], image_urls=[], candidate=candidate,
        found_on=found_on, notes=[],
        requested_as=None if candidate is None else "image",
        page_origin_basis=None if candidate is None else basis,
    )  # fmt: skip


def page_item(
    candidate: CandidateRef,
    url: str,
    *,
    attributions: list[Statement] | None = None,
    ai_statements: list[Statement] | None = None,
    image_urls: list[str] | None = None,
    found_on: str | None = None,
) -> FetchItem:
    return FetchItem(
        requested_url=url, final_url=url, outcome="fetched", status=200,
        content_type="text/html", kind="page", body=None, text=None, text_truncated=False,
        sha1_base32=None, title=None, dates=[], attributions=attributions or [],
        ai_statements=ai_statements or [], image_urls=image_urls or [], candidate=candidate,
        found_on=found_on, notes=[],
        requested_as="page" if found_on is None else "image",
    )  # fmt: skip


def fetch_output(run: RunDir, items: list[FetchItem], rel: str) -> str:
    result = FetchResult(items=items, rules_sha256="0" * 64, user_agent="test")
    write_test_output(run, rel, result.model_dump(mode="json"), inputs=[], schema="irr.fetch/1")
    return rel


def make_run(tmp_path: Path, subject: Path) -> RunDir:
    run = RunDir.create(tmp_path / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    board, _ = add_claim(board, "event", "A flood in X.", None)
    save_board(run, board, expected_revision=0)
    write_test_output(run, "intake/intake.json", {"files": []}, schema="irr.intake/1")
    return run


def run_match(run: RunDir, *fetches: str, out: str | None = None) -> str:
    _, path = match.run_match(run, fetches=list(fetches), file=None, out=out)
    return run.relative(path)


@dataclass
class FakeArchive:
    """A synthetic Wayback Machine. `captures[url]` are CDX rows (timestamp, status, digest);
    `snapshots[url]` the availability API's closest timestamp. By default it follows the CDX
    README: `filter=` on status and digest, exact URL match unless the URL ends in `*` and no
    `matchType` is given (then a prefix match, as documented)."""

    captures: dict[str, list[tuple[str, str, str]]] = field(default_factory=dict)
    snapshots: dict[str, str] = field(default_factory=dict)
    honour_filters: bool = True
    cdx_down: bool = False
    requests: list[str] = field(default_factory=list)

    def rows(self, url: str, match_type: str | None) -> list[tuple[str, str, str]]:
        if url.endswith("*") and match_type in (None, "prefix"):
            prefix = url[:-1]
            found = [r for u, rows in self.captures.items() if u.startswith(prefix) for r in rows]
            return sorted(found)
        return sorted(self.captures.get(url, []))

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        query = parse_qs(urlsplit(str(request.url)).query)
        url = query["url"][0]
        if request.url.host == "web.archive.org":
            if self.cdx_down:
                raise httpx.ConnectError("connection reset by peer", request=request)
            match_type = query["matchType"][0] if "matchType" in query else None
            rows = self.rows(url, match_type)
            if self.honour_filters:
                for f in query.get("filter", []):
                    name, _, value = f.partition(":")
                    column = {"statuscode": 1, "digest": 2}[name]
                    rows = [r for r in rows if r[column] == value]
            limit = int((query.get("limit") or ["0"])[0])
            rows = rows[:limit] if limit else rows
            body = json.dumps([CDX_HEADER, *map(list, rows)] if rows else []).encode()
            return httpx.Response(200, content=body, headers={"content-type": "text/plain"})
        if request.url.host == "archive.org":
            ts = self.snapshots.get(url)
            snaps = (
                {"closest": {"available": True, "timestamp": ts, "status": "200",
                             "url": f"http://web.archive.org/web/{ts}/{url}"}}
                if ts else {}
            )  # fmt: skip
            return httpx.Response(200, json={"url": url, "archived_snapshots": snaps})
        return httpx.Response(404)


_CACHES = iter(range(10_000))


def run_firstseen(
    run: RunDir, record: str, archive: FakeArchive, *, out: str | None = None
) -> tuple[str, dict[str, Any]]:
    """`firstseen.py` on `record` against `archive` (fresh cache each call)."""
    cache = run.path.parent / f".cache-{next(_CACHES)}"
    client = HttpClient(cache, transport=httpx.MockTransport(archive.handler),
                        resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None)  # fmt: skip
    with client:
        _, path = firstseen.run_firstseen(
            run, match=record, out=out, client=client, throttle=Throttle(enabled=False)
        )
    rel = run.relative(path)
    return rel, json.loads(path.read_text(encoding="utf-8"))


def body_digest(run: RunDir, name: str) -> str:
    return digest_of((run.path / "pages" / "images" / name).read_bytes())


def index_of(doc: dict[str, Any], key: str, value: Any) -> int:
    for i, c in enumerate(doc["result"]["candidates"]):
        if c[key] == value:
            return i
    raise AssertionError(f"no candidate with {key}={value}")


def match_index(run: RunDir, record: str, name: str) -> int:
    doc = json.loads((run.path / record).read_text(encoding="utf-8"))
    for i, c in enumerate(doc["result"]["candidates"]):
        if Path(c["image"]["path"]).name == name:
            return i
    raise AssertionError(f"no candidate {name}")


def cdn(name: str) -> str:
    return f"https://cdn.example.org/{name}"


# --- Board helpers ------------------------------------------------------------------------------


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "supports", "kind": "computed", "strength": 20.0,
        "family": "firstseen", "origin": None, "why": "An archived copy of the picture.",
        **fields,
    }  # fmt: skip
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, violation: str, **fields: Any) -> str:
    with pytest.raises(OriginRuleError) as caught:
        add_evidence(load_board(run), run, spec(**fields))
    assert caught.value.violation == violation, caught.value.message
    return caught.value.message


def violations(run: RunDir) -> list[str]:
    result, _ = check_board(load_board(run), run)
    return [i.code for i in result.violations]


def score(run: RunDir) -> float:
    return score_targets(load_board(run))["C1"].score


# --- A run with candidates of every relevant kind ------------------------------------------------


@dataclass
class Env:
    run: RunDir
    fetch: str
    record: str  # irr.match/1
    timeline: str  # irr.firstseen/1
    doc: dict[str, Any]

    def at(self, image: str) -> str:
        return f"/result/candidates/{index_of(self.doc, 'image_url', cdn(image))}"


@pytest.fixture
def env(tmp_path: Path, media: MediaFixtures) -> Env:
    """a.jpg (recompressed, site A, 2019) is the earliest whole copy; b.jpg (resized, site B,
    2020); n.jpg (near_duplicate, 2010), e.jpg (edited, 2011) and c.jpg (crop, 2012) are
    archived earlier but cannot be the earliest copy; p.jpg (recompressed, 2021) has no page."""
    run = make_run(tmp_path, media.camera)
    items = [
        page_item(ref(1), SITE_A, attributions=[CREDIT_A]),
        image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A),
        page_item(ref(2), SITE_B, attributions=[CREDIT_B], ai_statements=[AI_B]),
        image_item(run, media.resized, "b.jpg", ref(2), found_on=SITE_B),
        page_item(ref(3), NEAR_SITE),
        image_item(run, media.stretched_blur, "n.jpg", ref(3), found_on=NEAR_SITE),
        page_item(ref(4), EDIT_SITE),
        image_item(run, media.edited, "e.jpg", ref(4), found_on=EDIT_SITE),
        page_item(ref(5), CROP_SITE),
        image_item(run, media.crop_rotated, "c.jpg", ref(5), found_on=CROP_SITE),
        image_item(run, media.recompressed, "p.jpg", ref(6), found_on="https://typed-page.com/x"),
    ]
    fetch = fetch_output(run, items, "pages/fetch-1.json")
    record = run_match(run, fetch)
    archive = FakeArchive(
        captures={
            cdn("a.jpg"): [("20190501120000", "200", body_digest(run, "a.jpg"))],
            cdn("b.jpg"): [("20200101000000", "200", body_digest(run, "b.jpg"))],
            cdn("n.jpg"): [("20100101000000", "200", body_digest(run, "n.jpg"))],
            cdn("e.jpg"): [("20110101000000", "200", body_digest(run, "e.jpg"))],
            cdn("c.jpg"): [("20120101000000", "200", body_digest(run, "c.jpg"))],
            cdn("p.jpg"): [("20210101000000", "200", body_digest(run, "p.jpg"))],
        }
    )
    timeline, doc = run_firstseen(run, record, archive)
    classes = {c["image_url"].rsplit("/", 1)[1]: c["class"] for c in doc["result"]["candidates"]}
    assert classes == {
        "a.jpg": "recompressed",
        "b.jpg": "resized",
        "n.jpg": "near_duplicate",
        "e.jpg": "edited",
        "c.jpg": "crop",
        "p.jpg": "recompressed",
    }
    return Env(run, fetch, record, timeline, doc)


# --- Origins and groups ---------------------------------------------------------------------


def test_firstseen_items_take_the_candidates_page_origin(env: Env) -> None:
    """Holds (section 5 step 2): a firstseen candidate and the earliest copy have the origin
    `domain:` of the page (never the image host); a typed origin that differs is refused."""
    assert add(env.run, file=env.timeline, pointer=env.at("b.jpg")).origin == "domain:site-b.org"
    refused(env.run, "ORIGIN_MISMATCH", file=env.timeline, pointer=env.at("a.jpg"),
            origin="domain:cdn.example.org")  # fmt: skip
    refused(env.run, "ORIGIN_MISMATCH", file=env.timeline, pointer=env.at("a.jpg"),
            origin="domain:bbc.co.uk")  # fmt: skip
    assert violations(env.run) == []


def test_one_candidate_through_match_and_firstseen_counts_once(env: Env) -> None:
    """Holds (section 5 grouping, B-065, ADR-0016 section 5): the same candidate cited on its
    match record, on its firstseen candidate entry and as the earliest copy, in every kind, is
    one group (`schema:irr.match/1`, one origin): only the maximum counts. An `inferred` item on
    it is the agent's own group (B-088), never a second site."""
    m = match_index(env.run, env.record, "a.jpg")
    add(env.run, file=env.record, pointer=f"/result/candidates/{m}", family="match")
    add(env.run, file=env.timeline, pointer=env.at("a.jpg"), strength=20.0)
    add(env.run, file=env.timeline, pointer="/result/earliest", strength=20.0)
    add(env.run, kind="inferred", family=None, strength=2.0, file=env.timeline,
        pointer="/result/earliest")  # fmt: skip
    # M4-07: a detector item cannot cite irr.firstseen/1 (it declares no detector families).
    with pytest.raises(DetectorRuleError):
        add(env.run, kind="detector", family="pixel-stats", strength=3.0, file=env.timeline,
            pointer=env.at("a.jpg"))  # fmt: skip
    assert violations(env.run) == []
    groups = score_targets(load_board(env.run))["C1"].groups
    assert sorted(g.origin for g in groups) == ["agent", "domain:site-a.com"]
    assert score(env.run) == pytest.approx(math.log(20.0) + math.log(2.0))


def test_two_firstseen_records_of_one_match_count_once(env: Env) -> None:
    """Holds (section 5 grouping): a second firstseen record of the same match record (another
    path, another archive answer) adds no group for the same site."""
    archive = FakeArchive(
        captures={cdn("a.jpg"): [("20180101000000", "200", body_digest(env.run, "a.jpg"))]}
    )
    second, doc = run_firstseen(env.run, env.record, archive, out="timeline/second.json")
    add(env.run, file=env.timeline, pointer="/result/earliest", strength=8.0)
    add(env.run, file=second, pointer="/result/earliest", strength=20.0)
    assert doc["result"]["earliest"]["page_url"] == SITE_A
    assert len(score_targets(load_board(env.run))["C1"].groups) == 1
    assert score(env.run) == pytest.approx(math.log(20.0))


@pytest.mark.parametrize("kind", ["computed", "inferred", "detector"])
@pytest.mark.parametrize(
    "where",
    ["result", "earliest_field", "out_of_range", "no_pointer", "list", "rules"],
)
def test_unresolved_firstseen_pointers_are_refused(env: Env, kind: str, where: str) -> None:
    """Holds (section 5 step 2, section 3): an item of any kind on a firstseen record at a
    pointer the resolver does not resolve is refused: the whole result, a field of the earliest
    copy, an index past the end, no
    pointer, the candidate list, another field of the result."""
    pointers = {
        "result": "/result",
        "earliest_field": "/result/earliest/page_url",
        "pageless": env.at("p.jpg"),
        "out_of_range": "/result/candidates/99",
        "no_pointer": None,
        "list": "/result/candidates",
        "rules": "/result/rules_sha256",
    }
    family = {"computed": "firstseen", "detector": "ela", "inferred": None}[kind]
    strength = {"computed": 20.0, "detector": 3.0, "inferred": 2.0}[kind]
    with pytest.raises((OriginRuleError, ComputedSourceError, DetectorRuleError)) as caught:
        add_evidence(load_board(env.run), env.run,
                     spec(kind=kind, family=family, strength=strength, file=env.timeline,
                          pointer=pointers[where], origin="domain:site-a.com"))  # fmt: skip
    if kind == "detector":
        # M4-07: the schema declares no detector families, so the item is refused first.
        assert isinstance(caught.value, DetectorRuleError)
        assert caught.value.violation == "FAMILY_UNDECLARED", caught.value.message
    elif kind == "inferred":  # B-088: the agent's own item carries agent at any pointer
        assert isinstance(caught.value, OriginRuleError)
        assert caught.value.violation == "ORIGIN_MISMATCH", caught.value.message
    elif where != "out_of_range":
        assert isinstance(caught.value, OriginRuleError)
        assert caught.value.violation == "ORIGIN_UNRESOLVED", caught.value.message
    assert load_board(env.run).evidence == []


def test_a_null_earliest_resolves_nothing(tmp_path: Path, media: MediaFixtures) -> None:
    """Holds (section 5 step 2): with no earliest copy (`earliest: null`), `/result/earliest`
    gives no origin, whatever origin the agent types."""
    run = make_run(tmp_path, media.camera)
    fetch = fetch_output(run, [page_item(ref(1), SITE_A),
                               image_item(run, media.recompressed, "a.jpg", ref(1))],
                         "pages/fetch-1.json")  # fmt: skip
    timeline, doc = run_firstseen(run, run_match(run, fetch), FakeArchive())
    assert doc["result"]["earliest"] is None
    refused(run, "ORIGIN_UNRESOLVED", file=timeline, pointer="/result/earliest",
            origin="domain:site-a.com")  # fmt: skip


def test_computed_firstseen_items_name_the_firstseen_family_only(env: Env) -> None:
    """Holds (sections 3-4): a `computed` item on `irr.firstseen/1` names `firstseen`; `match`
    (the group's other family), `wayback` or an invented family is `FAMILY_UNDECLARED`."""
    for family in ("match", "wayback", "firstseen2"):
        with pytest.raises(ComputedSourceError) as caught:
            add_evidence(
                load_board(env.run), env.run, spec(file=env.timeline, pointer=env.at("a.jpg"),
                                                   family=family)
            )  # fmt: skip
        assert caught.value.violation == "FAMILY_UNDECLARED"


def test_a_read_item_never_quotes_a_firstseen_record(env: Env) -> None:
    """Holds (section 4, ADR-0015 section 2): the credit excerpts a firstseen record carries are
    untrusted page text; a `read` item quoting them is `READ_NOT_FETCHED`."""
    assert "Alice Photographer" in (env.run.path / env.timeline).read_text(encoding="utf-8")
    refused(env.run, "READ_NOT_FETCHED", kind="read", family=None, strength=10.0,
            file=env.timeline, pointer="/result/earliest", quote="Alice Photographer")  # fmt: skip


def test_a_copied_or_edited_firstseen_record_gives_no_origin(env: Env) -> None:
    """Holds (section 5 step 2): a firstseen record that is not a recorded output of this run (a
    copy, or the record edited to name another page) resolves to nothing."""
    data = (env.run.path / env.timeline).read_bytes()
    (env.run.path / "timeline" / "copy.json").write_bytes(data)
    refused(env.run, "ORIGIN_UNRESOLVED", kind="computed", family="wayback", strength=20.0,
            file="timeline/copy.json", pointer="/result/earliest")  # fmt: skip
    edited = data.replace(b"www.site-a.com/story", b"www.bbc.co.uk/story")
    assert edited != data
    (env.run.path / env.timeline).write_bytes(edited)
    refused(env.run, "ORIGIN_UNRESOLVED", kind="computed", family="wayback", strength=20.0,
            file=env.timeline, pointer="/result/earliest", origin="domain:bbc.co.uk")  # fmt: skip


def test_editing_a_cited_firstseen_record_fails_check(env: Env) -> None:
    """Holds (section 9, I5): changing a cited firstseen record after the add is a violation."""
    add(env.run, file=env.timeline, pointer="/result/earliest")
    assert violations(env.run) == []
    path = env.run.path / env.timeline
    path.write_bytes(path.read_bytes().replace(b"2019-05-01", b"2001-05-01"))
    assert "FILE_CHANGED" in violations(env.run)


# --- Records built from edited or unrecorded inputs ----------------------------------------


def test_firstseen_refuses_an_edited_match_record(env: Env) -> None:
    """Holds (ADR-0016 section 5): a match record edited in place (here: a page moved to another
    site) is no longer recorded, so no firstseen record is built from it."""
    path = env.run.path / env.record
    path.write_bytes(path.read_bytes().replace(b"www.site-a.com", b"www.bbc.co.uk"))
    with pytest.raises(BadInputError, match=r"not a recorded irr\.match/1"):
        run_firstseen(env.run, env.record, FakeArchive())


def test_firstseen_refuses_a_fetch_output_changed_after_match(env: Env) -> None:
    """Holds (ADR-0016 section 5): a fetch output re-recorded after `match.py` read it (here
    with another credit) does not feed the record: the match's candidates belong to the old
    bytes."""
    doc = json.loads((env.run.path / env.fetch).read_text(encoding="utf-8"))
    items = [FetchItem.model_validate(i) for i in doc["result"]["items"]]
    items[0] = items[0].model_copy(update={"attributions": [CREDIT_X]})
    fetch_output(env.run, items, env.fetch)
    with pytest.raises(BadInputError, match=r"changed since match\.py read it"):
        run_firstseen(env.run, env.record, FakeArchive())


def test_firstseen_refuses_a_replaced_candidate_image(env: Env) -> None:
    """Holds (ADR-0016 section 2: the digest of the fetched bytes): an image file swapped after
    the fetch (here for another candidate's bytes) is refused, so its digest never asks the
    archive about other bytes."""
    images = env.run.path / "pages" / "images"
    shutil.copyfile(images / "n.jpg", images / "a.jpg")
    with pytest.raises(BadInputError, match="missing or changed"):
        run_firstseen(env.run, env.record, FakeArchive())


# --- archived_at -------------------------------------------------------------------------------


def one_copy_run(tmp_path: Path, media: MediaFixtures) -> tuple[RunDir, str]:
    run = make_run(tmp_path, media.camera)
    fetch = fetch_output(run, [page_item(ref(1), SITE_A, attributions=[CREDIT_A]),
                               image_item(run, media.recompressed, "a.jpg", ref(1),
                                          found_on=SITE_A)],
                         "pages/fetch-1.json")  # fmt: skip
    return run, run_match(run, fetch)


def test_archived_at_never_comes_from_other_bytes(tmp_path: Path, media: MediaFixtures) -> None:
    """Holds (ADR-0016 section 2: digest equals the SHA-1 of the fetched bytes): an archive that
    ignores the digest filter and answers with an earlier capture of other bytes of the same URL
    gives no `archived_at` (`digest_mismatch`), and no earliest copy."""
    run, record = one_copy_run(tmp_path, media)
    archive = FakeArchive(
        captures={cdn("a.jpg"): [("20000101000000", "200", "A" * 32),
                                 ("20190501120000", "200", "B" * 32)]},
        honour_filters=False,
    )  # fmt: skip
    _, doc = run_firstseen(run, record, archive)
    (c,) = doc["result"]["candidates"]
    assert (c["archived_at"], c["archive_status"]) == (None, "digest_mismatch")
    assert doc["result"]["earliest"] is None


def test_archived_at_never_comes_from_the_page_or_availability(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds (ADR-0016 section 2: the only gate time is a digest-matched capture of the image
    URL): a page capture with the image's digest, or an availability-API snapshot of the image
    URL, never sets `archived_at`; with the CDX server down the image is `unavailable`."""
    run, record = one_copy_run(tmp_path, media)
    digest = body_digest(run, "a.jpg")
    archive = FakeArchive(
        captures={SITE_A: [("20000101000000", "200", digest)]},
        snapshots={cdn("a.jpg"): "20000101000000", SITE_A: "20000101000000"},
    )
    _, doc = run_firstseen(run, record, archive)
    (c,) = doc["result"]["candidates"]
    assert (c["archived_at"], c["archive_status"]) == (None, "none")
    assert c["page_first_archived_at"] == "2000-01-01T00:00:00Z"  # shown, not a gate time
    down = FakeArchive(snapshots=archive.snapshots, cdx_down=True)
    _, doc = run_firstseen(run, record, down)
    (c,) = doc["result"]["candidates"]
    assert (c["archived_at"], c["archive_status"]) == (None, "unavailable")
    assert doc["result"]["wayback"] == "availability_only"
    assert doc["result"]["earliest"] is None
    assert not any("archive.org/wayback/available" in u and "cdn.example.org" in u
                   for u in down.requests)  # fmt: skip


def test_a_non_200_capture_never_dates_the_image(tmp_path: Path, media: MediaFixtures) -> None:
    """Attack (ADR-0016 section 2: `archived_at` is the earliest capture *with status 200*;
    `wayback.earliest_capture` documents "the earliest status-200 capture"): the client relies
    on the server's `filter=statuscode:200` and never reads the row's status. An archive answer
    whose only row with the image's digest has status 404 (or a recording of such an answer)
    still dates the image to that capture and makes it the earliest copy."""
    run, record = one_copy_run(tmp_path, media)
    digest = body_digest(run, "a.jpg")
    archive = FakeArchive(
        captures={cdn("a.jpg"): [("20000101000000", "404", digest)]}, honour_filters=False
    )
    _, doc = run_firstseen(run, record, archive)
    (c,) = doc["result"]["candidates"]
    assert c["archived_at"] is None, "a status-404 capture dated the image"
    assert doc["result"]["earliest"] is None


def test_a_wildcard_image_url_is_dated_by_its_own_captures_only(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Attack (ADR-0016 section 2: the earliest capture of the candidate *image URL*): the CDX
    query passes the image URL as `url=` without `matchType=exact`, and the CDX server treats a
    URL ending in `*` as a prefix query. An imported image URL `.../a*` (the agent types it;
    the host serves the picture there) is dated by a capture of `.../a-old.jpg`, another URL,
    and becomes the earliest copy."""
    run = make_run(tmp_path, media.camera)
    image_url = "https://cdn.example.org/a*"
    fetch = fetch_output(run, [page_item(ref(1), SITE_A),
                               image_item(run, media.recompressed, "a.jpg", ref(1),
                                          url=image_url, found_on=SITE_A)],
                         "pages/fetch-1.json")  # fmt: skip
    record = run_match(run, fetch)
    digest = body_digest(run, "a.jpg")
    archive = FakeArchive(captures={"https://cdn.example.org/a-old.jpg": [
        ("20000101000000", "200", digest)]})  # fmt: skip
    _, doc = run_firstseen(run, record, archive)
    (c,) = doc["result"]["candidates"]
    assert c["image_url"] == image_url
    assert c["archived_at"] is None, "a capture of another URL dated the image"


# --- The earliest copy ---------------------------------------------------------------------


def test_the_earliest_copy_is_never_an_ineligible_class(env: Env) -> None:
    """Holds (ADR-0016 section 2): a `near_duplicate`, an `edited` copy and a crop that does not
    cover the subject, all archived earlier, are not the earliest copy; the earliest dated
    `recompressed` copy with a page is, and its statements are its own page's."""
    by_url = {c["image_url"]: c for c in env.doc["result"]["candidates"]}
    assert by_url[cdn("c.jpg")]["covers_subject"] is False
    for name in ("n.jpg", "e.jpg", "c.jpg"):
        assert by_url[cdn(name)]["archived_at"] < "2019"
    earliest = env.doc["result"]["earliest"]
    assert earliest["image_url"] == cdn("a.jpg")
    assert earliest["page_url"] == SITE_A
    assert [s["excerpt"]["text"] for s in earliest["attributions"]] == ["Alice Photographer"]
    assert earliest["ai_statements"] == []


def test_a_pageless_earliest_copy_carries_its_pictures_host(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds since M4-11 (ADR-0023 section 2.3, B-112): when the earliest copy has no fetched
    page (its page URL was only typed, `found_on`), `/result/earliest` carries `domain:` of the
    picture's final URL, so the agent cannot give it the typed page's origin (or site A's); it
    gives no `ORIGIN_TRACED`."""
    run = make_run(tmp_path, media.camera)
    items = [
        page_item(ref(1), SITE_A, attributions=[CREDIT_A]),
        image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A),
        image_item(run, media.recompressed, "p.jpg", ref(2), found_on="https://typed-page.com/x"),
    ]
    record = run_match(run, fetch_output(run, items, "pages/fetch-1.json"))
    archive = FakeArchive(captures={
        cdn("a.jpg"): [("20190101000000", "200", body_digest(run, "a.jpg"))],
        cdn("p.jpg"): [("20050101000000", "200", body_digest(run, "p.jpg"))],
    })  # fmt: skip
    timeline, doc = run_firstseen(run, record, archive)
    earliest = doc["result"]["earliest"]
    assert (earliest["image_url"], earliest["page_url"]) == (cdn("p.jpg"), None)
    for origin in ("domain:typed-page.com", "domain:site-a.com"):
        refused(run, "ORIGIN_MISMATCH", file=timeline, pointer="/result/earliest",
                origin=origin)  # fmt: skip
    item = add(run, file=timeline, pointer="/result/earliest", target="H:authentic")
    assert (item.origin, item.gate_tags) == ("domain:example.org", [])


def test_the_earliest_copy_carries_its_own_pages_statements_only(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds (ADR-0016 section 3: ORIGIN_TRACED / ORIGIN_AI read the earliest copy's page and
    image): with two candidates, the earliest (site B) carries site B's credit and AI label,
    never site A's credit, and never the statements of a page item that answered the image URL
    (`found_on` set: requested as the image, not as the candidate's page), even when that item
    comes first in the envelope."""
    run = make_run(tmp_path, media.camera)
    items = [
        page_item(
            ref(2), "https://cdn.example.org/b-html", attributions=[CREDIT_X], found_on=SITE_B
        ),  # the image URL answered with HTML
        page_item(ref(1), SITE_A, attributions=[CREDIT_A]),
        image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A),
        page_item(ref(2), SITE_B, attributions=[CREDIT_B], ai_statements=[AI_B]),
        image_item(run, media.resized, "b.jpg", ref(2), found_on=SITE_B),
    ]
    record = run_match(run, fetch_output(run, items, "pages/fetch-1.json"))
    archive = FakeArchive(captures={
        cdn("a.jpg"): [("20190101000000", "200", body_digest(run, "a.jpg"))],
        cdn("b.jpg"): [("20150101000000", "200", body_digest(run, "b.jpg"))],
    })  # fmt: skip
    timeline, doc = run_firstseen(run, record, archive)
    earliest = doc["result"]["earliest"]
    assert earliest["page_url"] == SITE_B
    texts = [s["excerpt"]["text"] for s in earliest["attributions"]]
    assert texts == ["Bob Reporter"]
    assert [s["rule"] for s in earliest["ai_statements"]] == ["ai-generated-label"]
    a = index_of(doc, "page_url", SITE_A)
    assert [s["excerpt"]["text"] for s in doc["result"]["candidates"][a]["attributions"]] == [
        "Alice Photographer"
    ]
    assert add(run, file=timeline, pointer="/result/earliest").origin == "domain:site-b.org"


# --- [ARCH] questions --------------------------------------------------------------------------


def test_a_firstseen_candidate_and_its_fetch_item_count_once(env: Env) -> None:
    """Holds since ADR-0018 (B-097; section 5 grouping, B-065): b.jpg cited as `computed` on
    its firstseen entry and as `inferred` on the page item it came from: the site counts once
    (ln 20); the inferred item is the agent's own group (B-088, ln 2)."""
    add(env.run, file=env.timeline, pointer=env.at("b.jpg"), strength=20.0)
    items = json.loads((env.run.path / env.fetch).read_text(encoding="utf-8"))["result"]["items"]
    index = next(i for i, it in enumerate(items)
                 if it["kind"] == "page" and it["candidate"]["id"] == "K2")  # fmt: skip
    add(env.run, kind="inferred", family=None, strength=2.0, file=env.fetch,
        pointer=f"/result/items/{index}")  # fmt: skip
    assert violations(env.run) == []
    assert score(env.run) == pytest.approx(math.log(20.0) + math.log(2.0))


def test_the_earliest_copy_carries_no_credit_of_a_page_without_the_image(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Attack (ADR-0016 section 3: ORIGIN_TRACED reads a creator or credit of the earliest copy
    from *its* page): the agent imports the pair (a photographer's page, which shows only
    `portfolio.example/img/other.jpg`; a copy of the subject on `uploads.attacker.example`,
    archived once). Since M4-11 (ADR-0023 section 2.1, B-096) the copy is still the earliest but
    carries neither the photographer's credit nor the page's origin."""
    run = make_run(tmp_path, media.camera)
    page = "https://portfolio.example/work/1"
    upload = "https://uploads.attacker.example/fake.jpg"
    items = [
        page_item(
            ref(1),
            page,
            attributions=[CREDIT_A],
            image_urls=["https://portfolio.example/img/other.jpg"],
        ),
        image_item(
            run, media.camera, "fake.jpg", ref(1), url=upload, found_on=page, basis=None
        ),  # an import the page does not list (B-096)
    ]
    record = run_match(run, fetch_output(run, items, "pages/fetch-1.json"))
    archive = FakeArchive(captures={upload: [("20260301000000", "200",
                                              body_digest(run, "fake.jpg"))]})  # fmt: skip
    _, doc = run_firstseen(run, record, archive)
    earliest = doc["result"]["earliest"]
    assert earliest is not None
    assert earliest["image_url"] == upload
    assert earliest["attributions"] == [], "the credit of a page that does not show the image"


def test_the_earliest_copy_does_not_depend_on_which_fetch_outputs_the_agent_passes(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Attack (ADR-0016 section 2: the earliest copy is the smallest `archived_at` among the
    whole-subject copies): the run holds two recorded fetch outputs, site A (a credit, archived
    2019) and site B (an AI label, archived 2015). A match record of site A alone gives a
    firstseen record whose earliest copy is site A with its credit. Since M4-13 (ADR-0023
    section 3.1, B-099) `--fetch` still narrows the record, but an item citing it gets no
    counting ORIGIN_TRACED: `check` warns `PARTIAL_TIMELINE`, and the verdict is not
    AUTHENTIC."""
    from irr_common.board_rules import derive_verdict
    from irr_common.gates.firstseen import installed_rules_sha256

    run = make_run(tmp_path, media.camera)
    board = load_board(run)
    board, _ = add_claim(board, "event", "A flood.", None)
    save_board(run, board, expected_revision=board.revision)

    def recorded(items: list[FetchItem], rel: str) -> str:
        result = FetchResult(items=items, rules_sha256=installed_rules_sha256(), user_agent="t")
        write_test_output(run, rel, result.model_dump(mode="json"), inputs=[],
                          schema="irr.fetch/1")  # fmt: skip
        return rel

    fa = recorded([page_item(ref(1), SITE_A, attributions=[CREDIT_A]),
                   image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A)],
                  "pages/fetch-a.json")  # fmt: skip
    fb = recorded([page_item(ref(2), SITE_B, ai_statements=[AI_B]),
                   image_item(run, media.resized, "b.jpg", ref(2), found_on=SITE_B)],
                  "pages/fetch-b.json")  # fmt: skip
    archive = FakeArchive(captures={
        cdn("a.jpg"): [("20190101000000", "200", body_digest(run, "a.jpg"))],
        cdn("b.jpg"): [("20150101000000", "200", body_digest(run, "b.jpg"))],
    })  # fmt: skip
    _, both = run_firstseen(run, run_match(run, fa, fb, out="match/both.json"), archive)
    assert both["result"]["earliest"]["page_url"] == SITE_B
    only_a, doc = run_firstseen(run, run_match(run, fa, out="match/a.json"), archive)
    assert doc["result"]["earliest"]["page_url"] == SITE_A  # --fetch still narrows the record
    item = add(run, file=only_a, pointer="/result/earliest", target="H:authentic")
    assert item.gate_tags == [GateTag.ORIGIN_TRACED]  # shown by the file
    for site in ("news-one.com", "news-two.org"):
        page = record_fetched_text(run, f"https://{site}/story", "A flood in the town.\n")
        add(run, kind="read", family=None, strength=4.0, target="C1", file=page,
            quote="A flood in the town")  # fmt: skip
    result, tags = check_board(load_board(run), run)
    assert not result.violations, [i.message for i in result.violations]
    assert [i.evidence_id for i in result.warnings if i.code == "PARTIAL_TIMELINE"] == [item.id]
    report = derive_verdict(load_board(run), tags, result.predicate_errors, result.run_facts)
    assert report.verdict != "AUTHENTIC"


# --- M4-11: a picture whose page was not fetched (ADR-0023 section 2.3, B-112) -----------------


@pytest.mark.parametrize("page_state", ["403", "unlisted"])
def test_a_picture_without_a_page_basis_is_citable_but_never_traced(
    tmp_path: Path, media: MediaFixtures, page_state: str
) -> None:
    """AC6 (B-112, B-096): the candidate's page answered 403, or was fetched but is an imported
    pairing that does not list the picture (basis null). Its match and firstseen rows carry the
    picture host's origin, an `EARLIER_COPY` item on it is accepted, and as the earliest copy
    with a creator in the picture's own metadata it gives no `ORIGIN_TRACED`; no page credit is
    read."""
    run = make_run(tmp_path, media.camera)
    board = load_board(run)
    time = TimeValue.model_validate({"start": "2026-03-01T00:00:00Z",
                                     "end": "2026-03-01T23:59:59Z"})  # fmt: skip
    board, _ = add_claim(board, "time", "Taken on 1 March 2026.", time)
    save_board(run, board, expected_revision=board.revision)
    upload = "https://img.photo-host.net/a.jpg"
    page = "https://portfolio.example.com/work/1"
    image = image_item(run, media.recompressed, "a.jpg", ref(1), url=upload, found_on=page,
                       basis=None)  # fmt: skip
    image = image.model_copy(update={"attributions": [CREDIT_A]})  # the picture's own IPTC
    items = [image]
    if page_state == "403":
        items.append(page_item(ref(1), page).model_copy(
            update={"outcome": "http_error", "status": 403, "final_url": None}))  # fmt: skip
    else:
        items.append(page_item(ref(1), page, attributions=[CREDIT_B]))  # never read (no basis)
    from irr_common.gates.firstseen import installed_rules_sha256

    result = FetchResult(items=items, rules_sha256=installed_rules_sha256(), user_agent="test")
    write_test_output(run, "pages/fetch-1.json", result.model_dump(mode="json"), inputs=[],
                      schema="irr.fetch/1")  # fmt: skip
    record = run_match(run, "pages/fetch-1.json")
    (row,) = json.loads((run.path / record).read_text(encoding="utf-8"))["result"]["candidates"]
    assert (row["page_origin_basis"], row["image_final_url"]) == (None, upload)
    archive = FakeArchive(captures={upload: [("20100101000000", "200",
                                              body_digest(run, "a.jpg"))]})  # fmt: skip
    timeline, doc = run_firstseen(run, record, archive)
    earliest = doc["result"]["earliest"]
    assert earliest["image_url"] == upload
    assert earliest["attributions"] == [CREDIT_A.model_dump(mode="json")]  # its own IPTC only
    copy = add(run, file=timeline, pointer="/result/candidates/0", target="C2",
               direction="contradicts")  # fmt: skip
    assert (copy.origin, GateTag.EARLIER_COPY in copy.gate_tags) == ("domain:photo-host.net", True)
    traced = add(run, file=timeline, pointer="/result/earliest", target="H:authentic")
    assert traced.gate_tags == []
