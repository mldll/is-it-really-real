"""Adversarial tests for task M3-06: the provenance predicates of `irr.match/1` and
`irr.firstseen/1` (`irr_common/gates/match.py`, `irr_common/gates/firstseen.py`; EVIDENCE-RULES
section 7 rows `NEAR_DUP`, `LOCAL_EDIT`, `EARLIER_COPY`, `ORIGIN_TRACED`, `ORIGIN_AI`, sections
8.0-8.3, I7, I9, I10, I12; ADR-0016 sections 2-3, ADR-0007, ADR-0012, ADR-0013 section 5).

Each docstring names the rule under attack. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test is
an attack that failed ("Holds.").

Known questions are not re-reported: B-096 (an image joined to any page by the candidate key),
B-098 (keyframes in merge links) and B-099 (the earliest
copy depends on which fetch outputs the agent passes to `match.py`, which also steers
`LOCAL_EDIT`, `ORIGIN_TRACED` and `ORIGIN_AI`).

Fetch outputs are recorded through `RunDir.write_output` as `fetch.py` writes them (with the
installed statement-rules hash), match records are written by `match.py` itself and firstseen
records by `firstseen.py` itself against an `httpx.MockTransport` archive, except in the
"record consistency" tests, which record `irr.firstseen/1` results `firstseen.py` would not
write (as the predicate unit tests do). No ledger line is forged.
"""

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import firstseen
import httpx
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import GateTag, evaluate_gate_bytes
from irr_common.board_model import Board, Evidence, Subject, TimeValue, add_claim
from irr_common.board_rules import VerdictReport, derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.envelope import UntrustedText
from irr_common.fetch_model import FetchItem, FetchResult, PageDate, Statement
from irr_common.firstseen_model import TimelineCandidate
from irr_common.gates import firstseen as gate
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import (
    FakeArchive,
    body_digest,
    cdn,
    image_item,
    index_of,
    match_index,
    page_item,
    ref,
    run_firstseen,
    run_match,
)
from tests.conftest import record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.gate_records import evaluate
from tests.gate_records import make_run as make_gate_run

C = GateTag
RUN_ID = "20260304T050607Z-0123abcd"
SITE_A = "https://www.site-a.com/story"
SITE_B = "https://news.site-b.org/item"
EDIT_SITE = "https://edit-site.net/p"
NEAR_SITE = "https://near-site.net/p"
CREDIT_A = Statement(rule="meta:author", excerpt=UntrustedText(text="Alice Photographer"))
AI_B = Statement(rule="ai-generated", excerpt=UntrustedText(text="Made with an AI tool"))
TIME = {"start": "2024-05-17T12:00:00Z", "end": "2024-05-17T13:00:00Z"}
CONTEXT_TEXT = "The photo was taken in Lausanne on 17 May 2024 during the flood.\n"
CONTEXT_QUOTE = "taken in Lausanne on 17 May 2024 during the flood"


# --- Run, records and board helpers ----------------------------------------------------------


def make_run(tmp_path: Path, subject: Path, claims: list[tuple[str, Any]]) -> RunDir:
    """A run of `subject` with `claims` ((kind, value) pairs: C1, C2, ...) and an intake
    record, so match records trace to the subject."""
    run = RunDir.create(tmp_path / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    for kind, value in claims:
        parsed = TimeValue.model_validate(value) if kind == "time" and value else value
        board, _ = add_claim(board, kind, f"A {kind} claim.", parsed)  # type: ignore[arg-type]
    save_board(run, board, expected_revision=0)
    write_test_output(run, "intake/intake.json", {"files": []}, schema="irr.intake/1")
    return run


def fetch_output(run: RunDir, items: list[FetchItem], rel: str, rules: str | None = None) -> str:
    """A fetch output as `fetch.py` writes it, with the installed statement rules' hash."""
    result = FetchResult(
        items=items, rules_sha256=rules or gate.installed_rules_sha256(), user_agent="test"
    )
    write_test_output(run, rel, result.model_dump(mode="json"), inputs=[], schema="irr.fetch/1")
    return rel


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "supports", "kind": "computed", "strength": 20.0,
        "family": "firstseen", "origin": None, "why": "The archived record shows it.", **fields,
    }  # fmt: skip
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def support_context(run: RunDir, *claims: str) -> None:
    """Support each claim with `read` items quoting fetched pages of two sites."""
    for site in ("news-one.com", "news-two.org"):
        page = record_fetched_text(run, f"https://{site}/story", CONTEXT_TEXT)
        for claim in claims:
            add(run, target=claim, kind="read", strength=4.0, family=None, file=page,
                quote=CONTEXT_QUOTE)  # fmt: skip


def verdict(run: RunDir) -> VerdictReport:
    board = load_board(run)
    result, tags = check_board(board, run)
    assert not result.violations, [i.message for i in result.violations]
    return derive_verdict(board, tags, result.predicate_errors)


def tags_at(run: RunDir, rel: str, pointer: str, target: str = "C1") -> frozenset[GateTag]:
    """The tags an item citing `rel` at `pointer` for `target` would get (nothing is added)."""
    data = (run.path / rel).read_bytes()
    item = Evidence.model_validate(
        {
            "id": "E99", "target": target, "direction": "supports", "kind": "computed",
            "strength": 20.0, "file": rel, "file_sha256": hashlib.sha256(data).hexdigest(),
            "cited_schema": json.loads(data)["schema"], "pointer": pointer,
            "origin": "domain:x.com", "family": "firstseen", "why": "probe",
        }
    )  # fmt: skip
    found = evaluate_gate_bytes(data, item, load_board(run), run)
    assert found.warnings == (), found.warnings
    return found.tags


def timeline(
    run: RunDir,
    copies: list[tuple[str, Path, str, list[FetchItem]]],
    archive: FakeArchive,
    times: dict[str, str],
) -> tuple[str, str, dict[str, Any]]:
    """Fetch output of `copies` (image name, image file, page URL, extra page items), a match
    record and a firstseen record whose archive dates image `name` at `times[name]`."""
    items: list[FetchItem] = []
    for n, (name, source, page_url, page) in enumerate(copies, start=1):
        items += page or [page_item(ref(n), page_url)]
        items.append(image_item(run, source, name, ref(n), found_on=page_url))
    n = len(list(run.path.glob("pages/*.json")))
    fetch = fetch_output(run, items, f"pages/fetch-{n}.json")
    record = run_match(run, fetch, out=f"match/match-{n}.json")  # one record per call
    for name, at in times.items():
        archive.captures[cdn(name)] = [(at, "200", body_digest(run, name))]
    rel, doc = run_firstseen(run, record, archive)
    return record, rel, doc


def at(doc: dict[str, Any], name: str) -> str:
    return f"/result/candidates/{index_of(doc, 'image_url', cdn(name))}"


# --- Record-consistency fixtures (predicate level, `tests/gate_records.py`) -------------------

CREDIT = {"rule": "meta:author", "excerpt": {"text": "Jane Example", "untrusted": True}}


def candidate(cid: str, cls: str, archived_at: str | None, **fields: Any) -> dict[str, Any]:
    return {
        "id": cid, "class": cls, "covers_subject": True, "page_url": "https://a-site.com/p",
        "image_url": f"https://a-site.com/{cid}.jpg", "archived_at": archived_at,
        "archive_status": "found" if archived_at else "none", "page_first_archived_at": None,
        "declared_published_at": None, "attributions": [], "ai_statements": [],
        "page_origin_basis": "engine", **fields,  # an engine candidate (B-096, M4-11)
    }  # fmt: skip


def earliest(cid: str = "M1", archived_at: str = "2020-01-01T00:00:00Z", **fields: Any) -> Any:
    return {"candidate": cid, "archived_at": archived_at, "page_url": "https://a-site.com/p",
            "image_url": f"https://a-site.com/{cid}.jpg", "attributions": [CREDIT],
            "ai_statements": [], "page_origin_basis": "engine", **fields}  # fmt: skip


def record(*candidates: dict[str, Any], top: dict[str, Any] | None) -> dict[str, Any]:
    return {"candidates": list(candidates), "earliest": top,
            "rules_sha256": gate.installed_rules_sha256(), "wayback": "cdx"}  # fmt: skip


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m306") / RUN_ID)


# --- Broken -----------------------------------------------------------------------------------


def test_a_time_claim_starting_in_year_one_is_no_predicate_error(tmp_path: Path) -> None:
    """EARLIER_COPY row (section 7), ADR-0012: for a valid record and a time claim with a value
    the predicate gives the tag or none; only a record that does not validate is a predicate
    error. A claim starting on 0001-01-01 (a valid `TimeValue`) makes `start - 24 h` overflow,
    so every dated near-duplicate cited against it is a predicate error, and the verdict
    `UNVERIFIED` (8.3 step 0), from the agent's claim value alone."""
    run = make_gate_run(tmp_path / RUN_ID)
    board = load_board(run)
    value = TimeValue.model_validate({"start": "0001-01-01T00:00:00Z", "end": "2024-05-17T12:00Z"})
    board, claim = add_claim(board, "time", "Some time in history.", value)
    save_board(run, board, expected_revision=board.revision)
    found = evaluate(run, "irr.firstseen/1",
                     record(candidate("M1", "recompressed", "2010-01-01T00:00:00Z"), top=None),
                     pointer="/result/candidates/0", target=claim.id,
                     family="firstseen")  # fmt: skip
    assert found.warnings == ()
    assert found.tags == {C.NEAR_DUP}


INCONSISTENT_EARLIEST = {
    # earliest names no candidate of the record
    "not-a-candidate": ([candidate("M1", "identical", "2020-01-01T00:00:00Z")], earliest("M9")),
    # earliest of a class that can never be the earliest copy (ADR-0016 section 2)
    "near_duplicate": ([candidate("M1", "near_duplicate", "2020-01-01T00:00:00Z")], earliest()),
    "edited": ([candidate("M1", "edited", "2020-01-01T00:00:00Z")], earliest()),
    "crop-not-covering": (
        [candidate("M1", "crop", "2020-01-01T00:00:00Z", covers_subject=False)],
        earliest(),
    ),
    # an undated candidate as earliest copy
    "undated": ([candidate("M1", "identical", None)], earliest()),
    # a later copy as earliest (M1 is archived first and carries no credit)
    "not-the-earliest": (
        [
            candidate("M1", "identical", "2010-01-01T00:00:00Z"),
            candidate("M2", "identical", "2020-01-01T00:00:00Z", attributions=[CREDIT]),
        ],
        earliest("M2"),
    ),
    # the earliest copy's credit is not its candidate's
    "other-statements": ([candidate("M1", "identical", "2020-01-01T00:00:00Z")], earliest()),
}


@pytest.mark.parametrize("case", list(INCONSISTENT_EARLIEST))
def test_origin_traced_needs_the_records_own_earliest_copy(gate_run: RunDir, case: str) -> None:
    """ORIGIN_TRACED row (section 7), ADR-0016 section 2: the tag speaks about "the earliest
    archived candidate that shows the whole subject" of the record. The predicate reads only
    the `earliest` field and never checks it against the candidates (the intake predicate, by
    contrast, refuses a record whose file is not a subject input of its envelope), so a recorded
    `irr.firstseen/1` result whose earliest copy is not a candidate, is of an ineligible class,
    is undated, is not the earliest, or carries other statements than its candidate gives
    ORIGIN_TRACED. Low: `firstseen.py` does not write such records; it needs another writer of
    the schema (or a future bug in `earliest()`), and the board then trusts the derived field."""
    cands, top = INCONSISTENT_EARLIEST[case]
    found = evaluate(gate_run, "irr.firstseen/1", record(*cands, top=top),
                     pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert C.ORIGIN_TRACED not in found.tags


@pytest.mark.parametrize("status", ["none", "digest_mismatch", "unavailable"])
@pytest.mark.parametrize(
    ("cls", "target", "tag"),
    [("recompressed", "C1", C.EARLIER_COPY), ("edited", "H:manipulated", C.LOCAL_EDIT)],
)
def test_time_tags_need_a_found_capture(
    gate_run: RunDir, status: str, cls: str, target: str, tag: GateTag
) -> None:
    """EARLIER_COPY and LOCAL_EDIT rows, ADR-0016 section 2: `archived_at` is a digest-matched
    status-200 capture; `archive_status` says why it is missing. A record with an
    `archived_at` and `archive_status` `none`, `digest_mismatch` or `unavailable` contradicts
    itself, yet the predicate dates the candidate and tags it. Low, as above: a record
    `firstseen.py` does not write."""
    rec = record(candidate("M1", cls, "2010-01-01T00:00:00Z", archive_status=status), top=None)
    found = evaluate(gate_run, "irr.firstseen/1", rec, pointer="/result/candidates/0",
                     target=target, family="firstseen")  # fmt: skip
    assert tag not in found.tags


# --- Former [ARCH] questions (B-100 to B-102, ADR-0018) ----------------------------------------


B100_EARLIER_COPY = pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-100 (EARLIER_COPY part, decided in M4-00): a predicate does not see the "
    "board's time claims (I9), so ORIGIN_TRACED at /result/earliest cannot be withheld when the "
    "same record shows an EARLIER_COPY before a claimed time; the LOCAL_EDIT part is fixed "
    "(ADR-0018)",
)


@pytest.mark.parametrize(
    "shown", ["LOCAL_EDIT", pytest.param("EARLIER_COPY", marks=B100_EARLIER_COPY)]
)
def test_citing_the_earliest_copy_cannot_leave_out_what_its_record_shows(
    tmp_path: Path, media: MediaFixtures, shown: str
) -> None:
    """8.1 step 4 / 8.3 step 5 with ADR-0013 section 5 and ADR-0016 section 3. LOCAL_EDIT: an
    edited variant archived in 2011, before the credited copy (2019) that is the earliest whole
    copy; the record says the subject is the later, edited picture. EARLIER_COPY: the credited
    earliest copy itself was archived in 2015, years before the claimed 2024 time. The agent
    cites `/result/earliest` for H:authentic only and supports the context with two pages."""
    if shown == "LOCAL_EDIT":
        run = make_run(tmp_path, media.camera, [("event", None)])
        copies = [("a.jpg", media.recompressed, SITE_A,
                   [page_item(ref(1), SITE_A, attributions=[CREDIT_A])]),
                  ("e.jpg", media.edited, EDIT_SITE, [])]  # fmt: skip
        times = {"a.jpg": "20190501120000", "e.jpg": "20110101000000"}
        hidden, target = "e.jpg", "H:manipulated"
    else:
        run = make_run(tmp_path, media.camera, [("time", TIME)])
        copies = [("a.jpg", media.recompressed, SITE_A,
                   [page_item(ref(1), SITE_A, attributions=[CREDIT_A])])]  # fmt: skip
        times = {"a.jpg": "20150301120000"}
        hidden, target = "a.jpg", "C1"
    _, rel, doc = timeline(run, copies, FakeArchive(), times)
    assert GateTag(shown) in tags_at(run, rel, at(doc, hidden), target)  # the record shows it
    earliest_tags = tags_at(run, rel, "/result/earliest", "H:authentic")
    # ADR-0018: a record that shows a later edit gives no ORIGIN_TRACED
    assert earliest_tags == (frozenset() if shown == "LOCAL_EDIT" else {C.ORIGIN_TRACED})
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1")
    assert verdict(run).verdict != "AUTHENTIC"


def test_a_tie_for_the_earliest_copy_does_not_follow_the_import_order(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """I9 in spirit and ADR-0016 section 2: the same two copies (site A credited, site B with an
    AI label), archived in the same second, fetched in two orders."""
    found = []
    for n, names in enumerate([("a.jpg", "b.jpg"), ("b.jpg", "a.jpg")]):
        run = make_run(tmp_path / str(n), media.camera, [("event", None)])
        pages = {"a.jpg": (media.recompressed, SITE_A, {"attributions": [CREDIT_A]}),
                 "b.jpg": (media.resized, SITE_B, {"ai_statements": [AI_B]})}  # fmt: skip
        copies = [
            (name, pages[name][0], pages[name][1],
             [page_item(ref(i), pages[name][1], **pages[name][2])])  # type: ignore[arg-type]
            for i, name in enumerate(names, start=1)
        ]  # fmt: skip
        _, rel, doc = timeline(run, copies, FakeArchive(),
                               {"a.jpg": "20190501120000", "b.jpg": "20190501120000"})  # fmt: skip
        found.append(tags_at(run, rel, "/result/earliest", "H:authentic"))
        assert doc["result"]["earliest"] is None  # ADR-0018: different copies tie
    assert found[0] == found[1] == frozenset(), found


class FlakyArchive(FakeArchive):
    """A CDX server that fails for the image URLs in `down` (as a rate limit or outage would,
    or a missing cache entry under `--offline`)."""

    down: frozenset[str] = frozenset()

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "web.archive.org" and request.url.params.get("url") in self.down:
            raise httpx.ConnectError("connection reset by peer", request=request)
        return super().handler(request)


def test_local_edit_waits_for_every_copy_to_be_looked_up(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """LOCAL_EDIT row, ADR-0016 section 3: the archive holds the unedited copy b.jpg from 2009
    and the edited variant e.jpg from 2011; the lookup of b.jpg fails, so the record holds only
    the edited variant's date and LOCAL_EDIT says the subject is the later, edited picture."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    archive = FlakyArchive()
    archive.down = frozenset({cdn("b.jpg")})
    copies: list[tuple[str, Path, str, list[FetchItem]]] = [
        ("b.jpg", media.resized, SITE_B, []),
        ("e.jpg", media.edited, EDIT_SITE, []),
    ]
    _, rel, doc = timeline(run, copies, archive,
                           {"b.jpg": "20090101000000", "e.jpg": "20110101000000"})  # fmt: skip
    statuses = {c["image_url"]: c["archive_status"] for c in doc["result"]["candidates"]}
    assert statuses[cdn("b.jpg")] == "unavailable"
    assert doc["result"]["wayback"] == "availability_only"
    assert C.LOCAL_EDIT not in tags_at(run, rel, at(doc, "e.jpg"), "H:manipulated")


# --- Holds ------------------------------------------------------------------------------------


def test_page_dates_and_page_captures_never_give_earlier_copy(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. EARLIER_COPY row, ADR-0016 section 2, I7: a page that declares 2005 and whose
    page URL was captured in 2005, carrying an image first archived after the claimed time,
    gives no EARLIER_COPY, so a contradicting item cannot make OUT_OF_CONTEXT."""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    page = page_item(ref(1), SITE_A).model_copy(update={"dates": [PageDate(
        source="jsonld_date_published", value="2005-01-01T00:00:00Z",
        raw=UntrustedText(text="2005-01-01"))]})  # fmt: skip
    archive = FakeArchive(snapshots={SITE_A: "20050101000000"})
    archive.captures[SITE_A] = [("20050101000000", "200", "X" * 32)]
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [page])], archive,
                           {"a.jpg": "20240601000000"})  # fmt: skip
    cand = doc["result"]["candidates"][0]
    assert cand["page_first_archived_at"] == "2005-01-01T00:00:00Z"
    assert cand["declared_published_at"]["value"] == "2005-01-01T00:00:00Z"
    add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    assert C.EARLIER_COPY not in tags_at(run, rel, at(doc, "a.jpg"))
    assert verdict(run).verdict == "UNVERIFIED"


@pytest.mark.parametrize(
    ("archived", "expected"),
    [("20240516120000", "UNVERIFIED"), ("20240516115959", "OUT_OF_CONTEXT")],
    ids=["exactly-24h", "24h-and-1s"],
)
def test_the_24_hour_margin_end_to_end(
    tmp_path: Path, media: MediaFixtures, archived: str, expected: str
) -> None:
    """Holds. EARLIER_COPY row (B-043, walkthrough Q8): a capture exactly 24 hours before the
    claim's start is no earlier copy; one second more is."""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": archived})  # fmt: skip
    add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    assert verdict(run).verdict == expected


@pytest.mark.parametrize("target", ["C1", "C2", "C3", "H:authentic"])
def test_earlier_copy_never_reaches_another_target(
    tmp_path: Path, media: MediaFixtures, target: str
) -> None:
    """Holds. EARLIER_COPY row (B-043), I7: an image archived in 2010 cited against an event
    claim, a place claim, a time claim without a value or a hypothesis gives no tag and no
    OUT_OF_CONTEXT."""
    claims: list[tuple[str, Any]] = [("event", None), ("place", None), ("time", None)]
    run = make_run(tmp_path, media.camera, claims)
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20100101000000"})  # fmt: skip
    add(run, target=target, direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    assert C.EARLIER_COPY not in tags_at(run, rel, at(doc, "a.jpg"), target)
    assert verdict(run).verdict == "UNVERIFIED"


def test_an_edited_candidate_gives_no_earlier_copy_end_to_end(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. EARLIER_COPY row: an edited variant archived in 2010 is not an earlier copy of the
    subject, so it cannot contradict a 2024 time claim."""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    _, rel, doc = timeline(run, [("e.jpg", media.edited, EDIT_SITE, [])], FakeArchive(),
                           {"e.jpg": "20100101000000"})  # fmt: skip
    add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "e.jpg"))
    assert verdict(run).verdict == "UNVERIFIED"


def test_a_match_record_never_gives_local_edit(tmp_path: Path, media: MediaFixtures) -> None:
    """Holds. LOCAL_EDIT row: `irr.match/1` reports the difference without a tag; citing the
    edited candidate of the match record for H:manipulated is no MANIPULATED."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    record, _, _ = timeline(run, [("e.jpg", media.edited, EDIT_SITE, [])], FakeArchive(),
                            {"e.jpg": "20100101000000"})  # fmt: skip
    pointer = f"/result/candidates/{match_index(run, record, 'e.jpg')}"
    assert tags_at(run, record, pointer, "H:manipulated") == frozenset()
    add(run, target="H:manipulated", file=record, pointer=pointer, family="match")
    assert verdict(run).integrity != "MANIPULATED"


def test_an_earlier_near_dup_copy_withholds_local_edit_end_to_end(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. LOCAL_EDIT row: a near-duplicate archived in 2010, before the edited variant
    (2011), withholds LOCAL_EDIT, so H:manipulated stays below its gate."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    copies: list[tuple[str, Path, str, list[FetchItem]]] = [
        ("n.jpg", media.stretched_blur, NEAR_SITE, []),
        ("e.jpg", media.edited, EDIT_SITE, []),
    ]
    _, rel, doc = timeline(run, copies, FakeArchive(),
                           {"n.jpg": "20100101000000", "e.jpg": "20110101000000"})  # fmt: skip
    assert doc["result"]["candidates"][0]["class"] == "near_duplicate"
    add(run, target="H:manipulated", file=rel, pointer=at(doc, "e.jpg"))
    assert C.LOCAL_EDIT not in tags_at(run, rel, at(doc, "e.jpg"), "H:manipulated")
    assert verdict(run).integrity != "MANIPULATED"


def test_an_ai_statement_on_the_earliest_copy_withholds_origin_traced(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. ORIGIN_TRACED row: an earliest copy with a credit and an AI statement gives
    ORIGIN_AI only, so H:authentic cannot reach AUTHENTIC_CAPTURE through it."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    page = page_item(ref(1), SITE_A, attributions=[CREDIT_A], ai_statements=[AI_B])
    _, rel, _ = timeline(run, [("a.jpg", media.recompressed, SITE_A, [page])], FakeArchive(),
                         {"a.jpg": "20190101000000"})  # fmt: skip
    assert tags_at(run, rel, "/result/earliest", "H:authentic") == {C.ORIGIN_AI}
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1")
    report = verdict(run)
    assert (report.integrity, report.verdict) != ("AUTHENTIC_CAPTURE", "AUTHENTIC")


def test_origin_traced_and_origin_ai_of_two_records_conflict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. 8.1 step 1 (ADR-0016 section 4) with the real predicates: a credited earliest
    copy (one record) and an AI-labelled earliest copy (another record of the run, B-099) give
    CONFLICT and UNVERIFIED, whatever the kinds and targets the agent picks."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    archive = FakeArchive()
    _, traced, _ = timeline(run, [("a.jpg", media.recompressed, SITE_A,
                                   [page_item(ref(1), SITE_A, attributions=[CREDIT_A])])],
                            archive, {"a.jpg": "20190101000000"})  # fmt: skip
    _, ai, _ = timeline(run, [("b.jpg", media.resized, SITE_B,
                               [page_item(ref(1), SITE_B, ai_statements=[AI_B])])],
                        archive, {"b.jpg": "20180101000000"})  # fmt: skip
    add(run, target="H:authentic", file=traced, pointer="/result/earliest")
    add(run, target="H:manipulated", direction="contradicts", kind="observed", strength=2.0,
        family=None, file=ai, pointer="/result/earliest")  # fmt: skip
    support_context(run, "C1")
    report = verdict(run)
    assert (report.integrity, report.verdict) == ("CONFLICT", "UNVERIFIED")


def test_fetch_outputs_of_other_rules_give_no_tags(tmp_path: Path, media: MediaFixtures) -> None:
    """Holds. ADR-0016 consequences: statements found with other rule files (the fetch outputs'
    `rules_sha256`, which `firstseen.py` records) give no tag at any pointer."""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    items = [page_item(ref(1), SITE_A, attributions=[CREDIT_A]),
             image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A)]  # fmt: skip
    fetch = fetch_output(run, items, "pages/fetch-old.json", rules="0" * 64)
    record = run_match(run, fetch)
    archive = FakeArchive(captures={cdn("a.jpg"): [("20100101000000", "200",
                                                    body_digest(run, "a.jpg"))]})  # fmt: skip
    rel, doc = run_firstseen(run, record, archive)
    assert doc["result"]["rules_sha256"] == "0" * 64
    assert tags_at(run, rel, at(doc, "a.jpg")) == frozenset()
    assert tags_at(run, rel, "/result/earliest", "H:authentic") == frozenset()


def test_a_copied_firstseen_record_gives_no_tags(tmp_path: Path, media: MediaFixtures) -> None:
    """Holds. Section 7 (traced outputs only), ADR-0011: a byte-identical copy of a recorded
    firstseen record at another path, and an edited one, are not recorded outputs."""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20100101000000"})  # fmt: skip
    assert C.EARLIER_COPY in tags_at(run, rel, at(doc, "a.jpg"))
    copy = run.path / "timeline" / "copy.json"
    shutil.copyfile(run.path / rel, copy)
    for path in (copy, run.path / rel):
        data = path.read_bytes() if path == copy else path.read_bytes().replace(b"2010", b"2009")
        path.write_bytes(data)
        item = Evidence.model_validate(
            {"id": "E1", "target": "C1", "direction": "contradicts", "kind": "computed",
             "strength": 20.0, "file": run.relative(path),
             "file_sha256": hashlib.sha256(data).hexdigest(), "cited_schema": "irr.firstseen/1",
             "pointer": at(doc, "a.jpg"), "origin": "domain:site-a.com", "family": "firstseen",
             "why": "copy"}
        )  # fmt: skip
        assert evaluate_gate_bytes(data, item, load_board(run), run).tags == frozenset()


@pytest.mark.parametrize(
    "pointer",
    ["/result/candidates/00", "/result/candidates/-1", "/result/candidates/1",
     "/result/candidates/0/", "/result/earliest/", "/result/candidates/+0"],
)  # fmt: skip
def test_pointer_spellings_never_give_tags(gate_run: RunDir, pointer: str) -> None:
    """Holds. Section 7 (documented pointers only), ADR-0012: leading zeros, signs, an index
    past the end and trailing slashes give no tags (at most a predicate error)."""
    rec = record(candidate("M1", "identical", "2010-01-01T00:00:00Z"), top=earliest())
    found = evaluate(gate_run, "irr.firstseen/1", rec, pointer=pointer, family="firstseen")
    assert found.tags == frozenset()


def test_editing_the_claim_value_after_adding_gives_gates_changed(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. I9, section 9 (`GATES_CHANGED`): EARLIER_COPY depends on the claim's value; a
    hand edit of the value in `board.json` after the item was added is reported, and `verdict`
    refuses."""
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20100101000000"})  # fmt: skip
    item = add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    assert item.gate_tags == [C.EARLIER_COPY, C.NEAR_DUP]
    board = load_board(run)
    early = TimeValue.model_validate({"start": "2009-01-01T00:00Z", "end": "2009-01-02T00:00Z"})
    edited = board.model_copy(
        update={"claims": [c.model_copy(update={"value": early}) for c in board.claims]}
    )
    save_board(run, edited, expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    assert "GATES_CHANGED" in [i.code for i in result.violations]


def test_the_origin_ai_copy_cannot_corroborate_itself_through_its_candidate(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. 8.1 step 2, I15: the earliest copy's own candidate (same page, same origin) cited
    as a second item for H:ai_generated is no outside corroboration."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    page = page_item(ref(1), SITE_B, ai_statements=[AI_B])
    _, rel, doc = timeline(run, [("b.jpg", media.resized, SITE_B, [page])], FakeArchive(),
                           {"b.jpg": "20180101000000"})  # fmt: skip
    add(run, target="H:ai_generated", file=rel, pointer="/result/earliest")
    add(run, target="H:ai_generated", file=rel, pointer=at(doc, "b.jpg"))
    assert verdict(run).verdict == "UNVERIFIED"


# --- ADR-0018 edges (M3-13) -------------------------------------------------------------------

T2015, T2019 = "2015-01-01T00:00:00Z", "2019-01-01T00:00:00Z"


def test_one_copy_listed_twice_keeps_its_earliest_copy(gate_run: RunDir) -> None:
    """B-101: the same copy imported from two engines (same page, image URL and statements)
    is not a tie; the lowest ID stays the earliest copy, in the predicate and in firstseen.py."""
    same = {"image_url": "https://a-site.com/M1.jpg", "attributions": [CREDIT]}
    cands = [candidate("M1", "recompressed", T2019, **same),
             candidate("M2", "recompressed", T2019, **same)]  # fmt: skip
    rec = record(*cands, top=earliest("M1", T2019))
    found = evaluate(gate_run, "irr.firstseen/1", rec, pointer="/result/earliest",
                     target="H:authentic", family="firstseen")  # fmt: skip
    assert found.tags == {C.ORIGIN_TRACED}
    first = firstseen.earliest([TimelineCandidate.model_validate(c) for c in cands])
    assert first is not None
    assert first.candidate == "M1"


def test_different_copies_that_tie_leave_no_earliest_copy_in_firstseen() -> None:
    cands = [candidate("M1", "recompressed", T2019, attributions=[CREDIT]),
             candidate("M2", "resized", T2019)]  # fmt: skip
    timeline_cands = [TimelineCandidate.model_validate(c) for c in cands]
    assert firstseen.earliest(timeline_cands) is None
    assert firstseen.tie(timeline_cands)


def test_a_tie_after_the_earliest_copy_changes_nothing(gate_run: RunDir) -> None:
    cands = [candidate("M1", "recompressed", T2015, attributions=[CREDIT]),
             candidate("M2", "resized", T2019), candidate("M3", "recompressed", T2019)]  # fmt: skip
    rec = record(*cands, top=earliest("M1", T2015))
    found = evaluate(gate_run, "irr.firstseen/1", rec, pointer="/result/earliest",
                     target="H:authentic", family="firstseen")  # fmt: skip
    assert found.tags == {C.ORIGIN_TRACED}


def test_an_unavailable_copy_that_is_not_a_near_duplicate_does_not_withhold_local_edit(
    gate_run: RunDir,
) -> None:
    """B-102 counts only near-duplicate copies: another edited variant whose lookup failed says
    nothing about an unedited copy archived earlier."""
    cands = [candidate("M1", "edited", "2011-01-01T00:00:00Z"),
             candidate("M2", "edited", None, archive_status="unavailable")]  # fmt: skip
    found = evaluate(gate_run, "irr.firstseen/1", record(*cands, top=None),
                     pointer="/result/candidates/0", target="H:manipulated",
                     family="firstseen")  # fmt: skip
    assert found.tags == {C.LOCAL_EDIT}


def test_a_failed_lookup_does_not_switch_off_the_later_edit_guard(gate_run: RunDir) -> None:
    """B-100 with B-102: an edited variant archived in 2011, the credited earliest copy in 2019,
    and a third near-duplicate copy whose lookup failed. LOCAL_EDIT waits for that lookup, and
    ORIGIN_TRACED is still withheld: the record shows the later edit whatever the third copy's
    date is."""
    cands = [candidate("M1", "edited", "2011-01-01T00:00:00Z"),
             candidate("M2", "recompressed", T2019, attributions=[CREDIT]),
             candidate("M3", "resized", None, archive_status="unavailable")]  # fmt: skip
    rec = record(*cands, top=earliest("M2", T2019))
    at_edit = evaluate(gate_run, "irr.firstseen/1", rec, pointer="/result/candidates/0",
                       target="H:manipulated", family="firstseen")  # fmt: skip
    at_earliest = evaluate(gate_run, "irr.firstseen/1", rec, pointer="/result/earliest",
                           target="H:authentic", family="firstseen")  # fmt: skip
    assert C.LOCAL_EDIT not in at_edit.tags
    assert C.ORIGIN_TRACED not in at_earliest.tags


def test_one_image_on_two_pages_ties_by_construction(gate_run: RunDir) -> None:
    """ADR-0018 decision 3, consequence: `archived_at` belongs to the image URL, so one image
    embedded on two pages (a wire photo, an embed) always ties; with different pages and
    statements the record has no earliest copy, hence neither ORIGIN_TRACED nor ORIGIN_AI.
    Measured in M3-08 step 2.9 and revisited in M4-00."""
    shared = "https://cdn.example.org/wire.jpg"
    cands = [candidate("M1", "recompressed", T2019, image_url=shared, attributions=[CREDIT]),
             candidate("M2", "recompressed", T2019, image_url=shared,
                       page_url="https://b-site.org/p")]  # fmt: skip
    timeline_cands = [TimelineCandidate.model_validate(c) for c in cands]
    assert firstseen.earliest(timeline_cands) is None
    found = evaluate(gate_run, "irr.firstseen/1", record(*cands, top=None),
                     pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert found.tags == frozenset()
