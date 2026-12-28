"""Read evidence cites fetched files; derived origins; merges; quote rules (task M3-09).

ADR-0015 and EVIDENCE-RULES sections 3-5, 8.1 step 2, 8.3 step 0 and 9: a `read` item quotes a
fetched `.txt` or an allowed recorded output (`READ_NOT_FETCHED`), the origin of a fetched file
or of an object of a schema with a resolver is derived (`ORIGIN_UNRESOLVED`,
`ORIGIN_MISMATCH`), the agent's own items carry `agent`, a merge cites one object linking both
origins (`MERGE_UNSUPPORTED`) and joins supporting items only, and `META_AI` corroboration needs
an outside origin.
"""

import hashlib
import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    CitationRuleError,
    EvidenceSpec,
    MergeSourceError,
    OriginRuleError,
    add_evidence,
    add_merge,
)
from irr_common.board_gates import (
    GateContext,
    clear_gates_for_tests,
    merge_links,
    register_gate,
    register_origin,
    register_origin_resolver,
    resolve_origin,
)
from irr_common.board_model import (
    Board,
    Claim,
    Evidence,
    GateTag,
    OriginMerge,
    Subject,
    add_claim,
)
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.outputs import fetched_file
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, record_fetched_text, record_test_file, write_test_output
from tests.test_gates_intake import write_plain_intake

RUN_ID = "20260304T050607Z-0123abcd"
TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"  # declared origin subject, like irr.intake/1
SOURCE_SCHEMA = "irr.test/3"  # an origin resolver, like irr.match/1 (M3-03)
SOURCE_SCHEMA_B = "irr.test/4"  # counts in SOURCE_SCHEMA's group, like irr.firstseen/1
QUOTE = "the photo was taken on 1 March 2026"
PAGE = f"Local news. Residents said {QUOTE} near the bridge.\n"
C = GateTag


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    target = ctx.target_object
    if not isinstance(target, Mapping):
        return frozenset()
    return frozenset(GateTag(t) for t in target.get("tags", ()))


def page_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """Test resolver: a candidate at `/result/candidates/<i>` names its page's domain."""
    if pointer is None or not pointer.startswith("/result/candidates/"):
        return None
    if not isinstance(target, Mapping) or "/" in pointer.removeprefix("/result/candidates/"):
        return None
    domain = target.get("domain")
    return f"domain:{domain}" if isinstance(domain, str) else None


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(SUBJECT_SCHEMA, tags_from_file)
    register_origin(SUBJECT_SCHEMA, "subject")
    register_origin_resolver(SOURCE_SCHEMA, page_origin)
    register_origin_resolver(SOURCE_SCHEMA_B, page_origin, group=SOURCE_SCHEMA)
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    subject = tmp_path / "subject.jpg"
    subject.write_bytes(b"fake jpeg bytes")
    run = RunDir.create(tmp_path / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    board, _ = add_claim(board, "event", "A flood in X.", None)
    save_board(run, board, expected_revision=0)
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    return run


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "quote": QUOTE,
        "origin": None,
        "why": "The page says so.",
        **fields,
    }
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    """Add one item and save the board; return the stored item."""
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, violation: str, **fields: Any) -> str:
    with pytest.raises(OriginRuleError) as caught:
        add_evidence(load_board(run), run, spec(**fields))
    assert caught.value.violation == violation, caught.value.message
    return caught.value.message


def codes(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.issues:
        found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


# --- AC1: read cites a fetched .txt; the origin is derived ---------------------------------------


def test_a_fetched_page_is_quoted_and_its_origin_filled_in(run: RunDir) -> None:
    rel = record_fetched_text(run, "https://www.news.example.co.uk/a?x=1", PAGE)
    item = add(run, file=rel)
    assert item.origin == "domain:example.co.uk"
    assert codes(run) == {}
    ref = fetched_file(run, rel, item.file_sha256)
    assert ref is not None
    assert ref.final_url == "https://www.news.example.co.uk/a?x=1"
    assert ref.pointer == "/result/items/0"


def test_a_typed_origin_equal_to_the_derived_one_is_accepted(run: RunDir) -> None:
    rel = record_fetched_text(run, "https://example.org/a", PAGE)
    assert add(run, file=rel, origin="domain:https://www.example.org/b").origin == (
        "domain:example.org"
    )


def test_a_hand_written_text_is_not_a_fetched_page(run: RunDir) -> None:
    path = run.path / "pages" / "abc.txt"
    path.parent.mkdir()
    path.write_text(PAGE, encoding="utf-8")
    message = refused(run, "READ_NOT_FETCHED", origin="domain:example.org")
    assert "not listed by a recorded irr.fetch/1 output" in message


def test_an_edited_copy_of_a_fetched_page_is_not_fetched(run: RunDir) -> None:
    rel = record_fetched_text(run, "https://example.org/a", PAGE)
    copy = run.path / "pages" / "copy.txt"
    copy.write_text(PAGE + "Added by hand.\n", encoding="utf-8")
    refused(run, "READ_NOT_FETCHED", file="pages/copy.txt", origin="domain:example.org")
    (run.path / rel).write_text(PAGE + " ", encoding="utf-8")  # the fetched file, edited
    refused(run, "READ_NOT_FETCHED", file=rel, origin="domain:example.org")


def test_a_fetch_output_of_another_run_lists_nothing(run: RunDir) -> None:
    rel = "pages/abc.txt"
    (run.path / "pages").mkdir()
    (run.path / rel).write_text(PAGE, encoding="utf-8")
    data = (run.path / rel).read_bytes()
    item = {
        "requested_url": "https://example.org/a", "final_url": "https://example.org/a",
        "outcome": "fetched", "status": 200, "content_type": "text/html", "kind": "page",
        "body": None, "text": {"path": rel, "sha256": hashlib.sha256(data).hexdigest(),
                               "bytes": len(data)},
        "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
        "attributions": [], "ai_statements": [], "image_urls": [], "candidate": None,
        "found_on": None, "notes": [],
    }  # fmt: skip
    result = {"items": [item], "rules_sha256": "0" * 64, "user_agent": "test"}
    write_test_output(
        run,
        "fetch/f.json",
        result,
        inputs=[],
        schema="irr.fetch/1",
        run_id="20260101T000000Z-ffffffff",
    )
    assert fetched_file(run, rel, hashlib.sha256(data).hexdigest()) is None
    refused(run, "READ_NOT_FETCHED", origin="domain:example.org")


@pytest.mark.parametrize("copy", ["byte-copy", "wrapped", "renamed-txt"])
def test_copies_of_a_subject_output_cannot_be_read_evidence(run: RunDir, copy: str) -> None:
    """B-062, B-064: no copy of a subject output is a fetched page or a recorded output."""
    write_test_output(run, "intake/intake.json", {"tags": ["META_AI"], "note": QUOTE},
                      schema=SUBJECT_SCHEMA)  # fmt: skip
    data = (run.path / "intake" / "intake.json").read_bytes()
    rel, content = {
        "byte-copy": ("notes/copy.json", data),
        "wrapped": ("notes/copy.json", json.dumps({"copy": json.loads(data)}).encode()),
        "renamed-txt": ("notes/copy.txt", data),
    }[copy]
    (run.path / "notes").mkdir()
    (run.path / rel).write_bytes(content)
    with pytest.raises(OriginRuleError) as caught:
        add_evidence(load_board(run), run, spec(file=rel, origin="domain:example.org"))
    assert caught.value.violation == "READ_NOT_FETCHED"


# --- AC2: recorded outputs that read may and may not quote ---------------------------------------


def test_read_quoting_a_recorded_subject_output_carries_subject(run: RunDir) -> None:
    write_test_output(run, "intake/intake.json", {"note": QUOTE}, schema=SUBJECT_SCHEMA)
    item = add(run, file="intake/intake.json")
    assert (item.origin, item.cited_schema) == ("subject", SUBJECT_SCHEMA)
    refused(run, "ORIGIN_MISMATCH", file="intake/intake.json", origin="domain:example.org")


def test_read_quoting_the_production_intake_schema_carries_subject(run: RunDir) -> None:
    write_test_output(run, "intake/intake.json", {"files": [], "note": QUOTE},
                      schema="irr.intake/1")  # fmt: skip
    current = load_board(run)
    _, result = add_evidence(current, run, spec(file="intake/intake.json"))
    assert result.evidence.origin == "subject"


@pytest.mark.parametrize("schema", ["irr.fetch/1", "irr.revsearch/1", "irr.match/1",
                                    "irr.firstseen/1", "irr.factcheck/1"])  # fmt: skip
def test_read_never_quotes_the_m3_schemas(run: RunDir, schema: str) -> None:
    """ADR-0015 section 2: their strings are URLs the agent chose, engine reports or excerpts."""
    write_test_output(run, "out/m3.json", {"url": f"https://example.org/{QUOTE}", "note": QUOTE},
                      inputs=[], schema=schema)  # fmt: skip
    message = refused(run, "READ_NOT_FETCHED", file="out/m3.json", origin="domain:example.org")
    assert "may not quote" in message


def test_read_quoting_a_recorded_output_of_another_schema_is_accepted(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"note": QUOTE})
    assert add(run, file="out/a.json", origin="domain:example.org").origin == "domain:example.org"


# --- AC3: redirects derive the final site (B-013) -----------------------------------------------


def test_a_redirect_from_twitter_to_x_derives_the_final_domain(run: RunDir) -> None:
    rel = record_fetched_text(
        run, "https://x.com/bbc/status/1", PAGE, requested_url="https://twitter.com/bbc/status/1"
    )
    for typed in ("account:x/bbc", "domain:twitter.com"):
        message = refused(run, "ORIGIN_MISMATCH", file=rel, origin=typed)
        assert "must carry origin domain:x.com" in message
    assert add(run, file=rel).origin == "domain:x.com"


def test_the_ss_spelling_is_not_the_origin_of_a_sharp_s_site(run: RunDir) -> None:
    """ADR-0038 section 4 (M10-03): `stra\u00dfe.de` and `strasse.de` are two sites."""
    rel = record_fetched_text(run, "https://xn--strae-oqa.de/x", PAGE)
    message = refused(run, "ORIGIN_MISMATCH", file=rel, origin="domain:strasse.de")
    assert "must carry origin domain:xn--strae-oqa.de" in message
    assert add(run, file=rel, origin="domain:stra\u00dfe.de").origin == "domain:xn--strae-oqa.de"


def test_an_archive_copy_is_the_archived_sites_origin(run: RunDir) -> None:
    """B-090 (ADR-0023 section 1.5): a Wayback capture is the publisher's page; the archive's own
    pages stay archive.org."""
    rel = record_fetched_text(run, "https://web.archive.org/web/2020/https://example.org/", PAGE)
    assert add(run, file=rel).origin == "domain:example.org"
    own = record_fetched_text(run, "https://web.archive.org/web/*/example.org*", PAGE)
    assert add(run, file=own).origin == "domain:archive.org"


def test_identical_bodies_from_two_sites_are_two_files_and_two_origins(run: RunDir) -> None:
    a = record_fetched_text(run, "https://a-site.com/p", PAGE)
    b = record_fetched_text(run, "https://b-site.com/p", PAGE)
    assert a != b
    assert {add(run, file=a).origin, add(run, file=b).origin} == {"domain:a-site.com",
                                                                   "domain:b-site.com"}  # fmt: skip


def test_fetch_items_listing_one_file_with_two_final_urls_are_malformed(run: RunDir) -> None:
    rel = record_fetched_text(run, "https://a-site.com/p", PAGE, rel="pages/p.txt")
    record_fetched_text(run, "https://b-site.com/p", rel=rel)
    with pytest.raises(BadInputError, match="different final URLs"):
        add_evidence(load_board(run), run, spec(file=rel))


def test_detector_items_citing_a_fetched_file_carry_its_origin_and_the_agents_carry_agent(
    run: RunDir,
) -> None:
    """B-088 (ADR-0023 section 1.1): inferred items carry agent, whatever they cite (an
    observed item cites a picture, ADR-0028 Q1); a detector item carries the fetched file's
    origin."""
    rel = record_fetched_text(run, "https://example.org/p", PAGE)
    with pytest.raises(CitationRuleError, match="cites a picture"):
        add(run, file=rel, kind="observed", quote=None, strength=2.0)
    assert add(run, file=rel, kind="inferred", quote=None, strength=2.0).origin == "agent"
    refused(run, "ORIGIN_MISMATCH", file=rel, kind="inferred", quote=None, strength=2.0,
            origin="domain:example.org")  # fmt: skip
    # M5-05 (ADR-0025 amendment A1): a detector item targets a hypothesis, never a claim.
    refused(run, "ORIGIN_MISMATCH", file=rel, kind="detector", quote=None, strength=2.0,
            family="pixel-stats", origin="service:x", target="H:manipulated")  # fmt: skip


# --- AC4: resolver schemas --------------------------------------------------------------------


def source_output(run: RunDir, rel: str = "match/m.json", schema: str = SOURCE_SCHEMA) -> str:
    write_test_output(
        run,
        rel,
        {"candidates": [{"domain": "a-site.com", "note": QUOTE}, {"note": "no page fetched"}]},
        schema=schema,
    )
    return rel


@pytest.mark.parametrize("kind", ["computed", "detector"])
def test_an_item_at_a_resolved_pointer_gets_the_derived_origin(run: RunDir, kind: str) -> None:
    rel = source_output(run)
    item = add(run, kind=kind, file=rel, pointer="/result/candidates/0", quote=None,
               strength=2.0, family="match", target="H:manipulated")  # fmt: skip  # M5-05
    assert item.origin == "domain:a-site.com"
    assert codes(run).get("ORIGIN_MISMATCH") is None


@pytest.mark.parametrize("kind", ["inferred"])  # an observed item cites a picture (Q1)
@pytest.mark.parametrize("pointer", [None, "/result/candidates/0", "/params"])
def test_the_agents_items_on_a_resolver_schema_carry_agent(
    run: RunDir, kind: str, pointer: str | None
) -> None:
    """B-088: the resolver is not asked for the agent's own items."""
    rel = source_output(run)
    item = add(run, kind=kind, file=rel, pointer=pointer, quote=None, strength=2.0)
    assert item.origin == "agent"
    refused(run, "ORIGIN_MISMATCH", kind=kind, file=rel, pointer=pointer, quote=None,
            strength=2.0, origin="domain:a-site.com")  # fmt: skip


@pytest.mark.parametrize(
    "pointer", [None, "/result", "/result/candidates/0/domain", "/result/candidates/1", "/params"]
)
def test_an_item_at_an_unresolved_pointer_is_refused(run: RunDir, pointer: str | None) -> None:
    rel = source_output(run)
    refused(run, "ORIGIN_UNRESOLVED", kind="computed", file=rel, pointer=pointer, quote=None,
            strength=2.0, family="match", origin="domain:a-site.com")  # fmt: skip


def test_an_unrecorded_envelope_of_a_resolver_schema_resolves_nothing(run: RunDir) -> None:
    rel = source_output(run)
    data = (run.path / rel).read_bytes()
    record = run.path / "match" / "copy.json"
    record.write_bytes(data)  # not in the ledger
    refused(run, "ORIGIN_UNRESOLVED", kind="detector", file="match/copy.json", family="match",
            pointer="/result/candidates/0", quote=None, strength=2.0,
            target="H:manipulated")  # fmt: skip  # M5-05: never a claim


def test_two_schemas_sharing_a_resolver_group_form_one_group(run: RunDir) -> None:
    """B-065, ADR-0015 section 3: a match record and a firstseen record of one candidate."""
    a = source_output(run, "match/m.json", SOURCE_SCHEMA)
    b = source_output(run, "timeline/f.json", SOURCE_SCHEMA_B)
    for rel, family, strength in ((a, "match", 8.0), (b, "wayback", 5.0)):
        add(run, kind="computed", file=rel, pointer="/result/candidates/0", quote=None,
            strength=strength, family=family)  # fmt: skip
    (group,) = score_targets(load_board(run))["C1"].groups
    assert (group.family_or_kind, group.evidence_ids) == (f"schema:{SOURCE_SCHEMA}", ["E1", "E2"])


def test_a_schema_has_a_declared_origin_or_a_resolver_not_both() -> None:
    with pytest.raises(ValueError, match="resolver"):
        register_origin(SOURCE_SCHEMA, "subject")
    with pytest.raises(ValueError, match="declares an origin"):
        register_origin_resolver(SUBJECT_SCHEMA, page_origin)


def test_a_failing_resolver_resolves_nothing() -> None:
    def boom(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
        raise RuntimeError("bug")

    def wrong(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
        return "domain:"  # not an origin key

    doc = {"schema": "irr.test/5", "result": {}}
    for fn in (boom, wrong):
        register_origin_resolver("irr.test/5", fn)
        assert resolve_origin("irr.test/5", doc, "/result") is None


def test_revsearch_candidates_resolve_to_their_reporter() -> None:
    doc = {
        "schema": "irr.revsearch/1",
        "result": {
            "candidates": [
                {"engine": "tineye", "imported": False},
                {"engine": "manual", "imported": True},
                {"engine": "unknown-engine", "imported": False},
            ]
        },
    }
    origins = [resolve_origin("irr.revsearch/1", doc, f"/result/candidates/{i}") for i in range(3)]
    assert origins == ["service:tineye", "agent", None]
    assert resolve_origin("irr.revsearch/1", doc, "/result") is None
    assert resolve_origin("irr.revsearch/1", doc, "/result/candidates/0/engine") is None


def test_fetch_items_resolve_to_their_final_domain() -> None:
    item = {"requested_url": "https://t.co/x", "final_url": "https://www.example.org/a"}
    doc = {"schema": "irr.fetch/1", "result": {"items": [item, {**item, "final_url": None}]}}
    assert resolve_origin("irr.fetch/1", doc, "/result/items/0") == "domain:example.org"
    assert resolve_origin("irr.fetch/1", doc, "/result/items/1") is None
    assert resolve_origin("irr.fetch/1", doc, "/result/items") is None
    assert merge_links("irr.fetch/1", doc, "/result/items/0") == {
        frozenset({"domain:t.co", "domain:example.org"})
    }
    assert merge_links("irr.fetch/1", doc, "/result") == frozenset()


# --- AC5: the agent's own items carry agent (B-030) ---------------------------------------------


def test_observed_and_inferred_items_carry_agent(run: RunDir) -> None:
    crop = run.path / "crops" / "c1.png"
    crop.parent.mkdir()
    crop.write_bytes(b"\x89PNG\r\n\x1a\n fake crop")
    for kind in ("observed", "inferred"):
        for origin in ("domain:example.org", "subject", "service:x", "account:x/someone"):
            message = refused(run, "ORIGIN_MISMATCH", kind=kind, file="crops/c1.png",
                              quote=None, strength=2.0, origin=origin)  # fmt: skip
            assert "must carry origin agent" in message
        assert add(run, kind=kind, file="crops/c1.png", quote=None, strength=2.0).origin == "agent"


def test_inferred_items_citing_a_subject_output_carry_agent(run: RunDir) -> None:
    """B-088: the agent's own reading of a subject output is the agent's (`inferred`: an
    observed item cites a picture, ADR-0028 Q1)."""
    write_test_output(run, "intake/intake.json", {"note": QUOTE}, schema=SUBJECT_SCHEMA)
    item = add(run, kind="inferred", file="intake/intake.json", quote=None, strength=2.0)
    assert item.origin == "agent"


def test_check_reports_an_observed_item_hand_edited_to_another_origin(run: RunDir) -> None:
    crop = run.path / "crops" / "c1.png"
    crop.parent.mkdir()
    crop.write_bytes(b"\x89PNG\r\n\x1a\n fake crop")
    add(run, kind="observed", file="crops/c1.png", quote=None, strength=2.0)
    board = load_board(run)
    edited = board.evidence[0].model_copy(update={"origin": "domain:example.org"})
    save_board(
        run, board.model_copy(update={"evidence": [edited]}), expected_revision=board.revision
    )
    assert codes(run).get("ORIGIN_MISMATCH") == ["E1"]


# --- AC6: merges cite one linking object and join supporting items only (B-029) ------------------


def merge(run: RunDir, into: str, from_: str, file: str, pointer: str | None) -> None:
    current = load_board(run)
    updated, _ = add_merge(current, run, into=into, from_=from_, file=file, pointer=pointer,
                           why="b-site.com serves the a-site.com page")  # fmt: skip
    save_board(run, updated, expected_revision=current.revision)


def two_sites(run: RunDir, direction: str) -> None:
    for site in ("a", "b"):
        rel = record_fetched_text(run, f"https://{site}-site.com/story", PAGE)
        add(run, file=rel, direction=direction, strength=5.0)


def test_a_redirect_merges_its_two_sites_for_supporting_items(run: RunDir) -> None:
    two_sites(run, "supports")
    assert len(score_targets(load_board(run))["C1"].groups) == 2
    _, fetch = record_fetch(run, "https://a-site.com/story", "copy\n", rel="pages/r.txt",
                            requested_url="https://b-site.com/story")  # fmt: skip
    merge(run, "domain:a-site.com", "domain:b-site.com", fetch, "/result/items/0")
    (group,) = score_targets(load_board(run))["C1"].groups
    assert group.evidence_ids == ["E1", "E2"]
    assert codes(run) == {}


def test_merged_origins_still_count_twice_against_a_target(run: RunDir) -> None:
    two_sites(run, "contradicts")
    _, fetch = record_fetch(run, "https://a-site.com/story", "copy\n", rel="pages/r.txt",
                            requested_url="https://b-site.com/story")  # fmt: skip
    merge(run, "domain:a-site.com", "domain:b-site.com", fetch, "/result/items/0")
    groups = score_targets(load_board(run))["C1"].groups
    assert sorted(g.origin for g in groups) == ["domain:a-site.com", "domain:b-site.com"]


@pytest.mark.parametrize(
    ("into", "from_", "case"),
    [
        ("domain:a-site.com", "domain:b-site.com", "lists-both"),
        ("domain:a-site.com", "domain:b-site.com", "lists-both-0"),
        ("domain:a-site.com", "domain:b-site.com", "lists-both-1"),
        ("domain:a-site.com", "domain:b-site.com", "agent-txt"),
        ("domain:a-site.com", "domain:b-site.com", "no-pointer"),
        ("domain:a-site.com", "domain:c-site.com", "other-pair"),
        ("subject", "domain:b-site.com", "redirect"),
        ("domain:a-site.com", "agent", "redirect"),
    ],
)
def test_a_merge_without_a_linking_object_is_refused(
    run: RunDir, into: str, from_: str, case: str
) -> None:
    _, redirect = record_fetch(run, "https://a-site.com/story", "copy\n", rel="pages/r.txt",
                               requested_url="https://b-site.com/story")  # fmt: skip
    _, a = record_fetch(run, "https://a-site.com/p", "a page\n", rel="pages/a.txt")
    _, b = record_fetch(run, "https://b-site.com/p", "b page\n", rel="pages/b.txt")
    both = run.path / "fetch" / "both.json"
    doc_a, doc_b = (json.loads((run.path / f).read_text(encoding="utf-8")) for f in (a, b))
    doc_a["result"]["items"] += doc_b["result"]["items"]
    record_test_file(run, "fetch/both.json", json.dumps(doc_a).encode())
    note = run.path / "notes" / "copy.txt"
    note.parent.mkdir()
    note.write_text("b-site.com copies a-site.com\n", encoding="utf-8")
    file, pointer = {
        "lists-both": ("fetch/both.json", "/result"),
        "lists-both-0": ("fetch/both.json", "/result/items/0"),
        "lists-both-1": ("fetch/both.json", "/result/items/1"),
        "agent-txt": ("notes/copy.txt", "/result"),
        "no-pointer": (redirect, None),
        "other-pair": (redirect, "/result/items/0"),
        "redirect": (redirect, "/result/items/0"),
    }[case]
    assert both.exists()
    with pytest.raises(MergeSourceError) as caught:
        merge(run, into, from_, file, pointer)
    expected = {
        "lists-both": "does not link",
        "lists-both-0": "does not link",
        "lists-both-1": "does not link",
        "agent-txt": "recorded output",
        "no-pointer": "needs --pointer",
        "other-pair": "does not link",
        "redirect": "cannot be merged",
    }[case]
    assert expected in caught.value.message


def test_check_reports_a_merge_whose_object_no_longer_links_the_pair(run: RunDir) -> None:
    _, fetch = record_fetch(run, "https://a-site.com/story", "copy\n", rel="pages/r.txt",
                            requested_url="https://b-site.com/story")  # fmt: skip
    merge(run, "domain:a-site.com", "domain:b-site.com", fetch, "/result/items/0")
    board = load_board(run)
    moved = board.merges[0].model_copy(update={"pointer": "/result"})
    save_board(run, board.model_copy(update={"merges": [moved]}), expected_revision=board.revision)
    assert codes(run).get("MERGE_UNSUPPORTED") == [None]


def test_a_merge_from_before_pointers_is_unsupported(run: RunDir) -> None:
    _, fetch = record_fetch(run, "https://a-site.com/story", "copy\n", rel="pages/r.txt",
                            requested_url="https://b-site.com/story")  # fmt: skip
    data = (run.path / fetch).read_bytes()
    old = OriginMerge.model_validate(
        {"into": "domain:a-site.com", "from": "domain:b-site.com", "file": fetch,
         "file_sha256": hashlib.sha256(data).hexdigest(), "why": "copy"}
    )  # fmt: skip
    board = load_board(run)
    save_board(run, board.model_copy(update={"merges": [old]}), expected_revision=board.revision)
    assert codes(run).get("MERGE_UNSUPPORTED") == [None]


# --- AC7: META_AI corroboration needs an outside origin (B-064) ---------------------------------


def pure_item(number: int, origin: str, **fields: Any) -> Evidence:
    values: dict[str, Any] = {
        "id": f"E{number}",
        "target": "H:ai_generated",
        "direction": "supports",
        "kind": "read",
        "strength": 10.0,
        "file": f"out/e{number}.json",
        "file_sha256": "0" * 64,
        "cited_schema": None,
        "quote": QUOTE,
        "origin": origin,
        **fields,
    }
    return Evidence.model_validate({"why": "generated", **values})


@pytest.mark.parametrize(
    ("other", "verdict"),
    [
        ("agent", "UNVERIFIED"),
        ("subject", "AI_GENERATED"),  # ADR-0029: a second origin, the first being outside
        ("domain:a-site.com", "UNVERIFIED"),  # the META_AI item's own origin
        ("domain:example.org", "AI_GENERATED"),
        ("account:x/someone", "AI_GENERATED"),
        ("service:x", "AI_GENERATED"),
    ],
)
def test_meta_ai_is_corroborated_only_by_an_outside_origin(other: str, verdict: str) -> None:
    meta = pure_item(1, "domain:a-site.com", kind="computed", strength=20.0, family="exif",
                     cited_schema=TEST_SCHEMA, quote=None)  # fmt: skip
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=1,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256="0" * 64)],
            claimed_context=UntrustedText(text="X"),
        ),
        claims=[Claim(id="C1", kind="event", text="A flood.", value=None)],
        evidence=[meta, pure_item(2, other)],
    )
    report = derive_verdict(board, {"E1": frozenset({C.META_AI})})
    assert report.verdict == verdict


# --- AC11: boards written before M3-09 load, and check reports their read items ---------------


def test_an_old_board_with_a_read_item_on_an_agent_text_loads_and_fails_check(
    run: RunDir,
) -> None:
    path = run.path / "pages" / "abc.txt"
    path.parent.mkdir()
    path.write_text(PAGE, encoding="utf-8")
    old = Evidence.model_validate(
        {"id": "E1", "target": "C1", "direction": "supports", "kind": "read", "strength": 4.0,
         "file": "pages/abc.txt", "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
         "cited_schema": None, "quote": QUOTE, "origin": "domain:example.org", "why": "old"}
    )  # fmt: skip
    board = load_board(run)
    save_board(run, board.model_copy(update={"evidence": [old]}), expected_revision=board.revision)
    stored = json.loads((run.path / "board.json").read_text(encoding="utf-8"))
    stored["result"]["evidence"][0].pop("predicate_error_at_add")  # as written before M3-09
    (run.path / "board.json").write_text(json.dumps(stored), encoding="utf-8")
    loaded = load_board(run)
    assert loaded.evidence[0].predicate_error_at_add is False
    assert codes(run).get("READ_NOT_FETCHED") == ["E1"]


# --- AC9: quotes count letters and digits and keep superscripts (B-040) ------------------------


@pytest.mark.parametrize(
    ("quote", "accepted"),
    [
        ("a²b²c²d²e²f²g²h", True),
        ("a b c d e f g", False),
        ("!?!?!?!?", False),
        ("by 102 metres", False),
        ("by 10² metres", True),
    ],
)
def test_board_quotes_follow_the_letter_minimum(run: RunDir, quote: str, accepted: bool) -> None:
    text = "x a²b²c²d²e²f²g²h a b c d e f g !?!?!?!? up by 10² metres\n"
    rel = record_fetched_text(run, "https://example.org/q", text)
    if accepted:
        assert add(run, file=rel, quote=quote).quote == quote
    else:
        with pytest.raises(BadInputError, match="quote"):
            add_evidence(load_board(run), run, spec(file=rel, quote=quote))


# --- M4-11 (ADR-0023 section 1): URL echoes, archives, redirect hubs, older boards ------------

ECHO = "the flood photo was made by a generator"


@pytest.mark.parametrize(
    "url",
    [
        "https://news.example.org/search?q=the+flood+photo+was+made+by+a+generator",
        "https://news.example.org/search?q=the%20flood%20photo%20was%20made%20by%20a%20generator",
        "https://news.example.org/a#the flood photo was made by a generator",
        "https://news.example.org/a?x=1&q=THE+FLOOD+PHOTO+WAS+MADE+BY+A+GENERATOR",
    ],
)
def test_a_quote_in_the_requested_query_or_fragment_is_refused(run: RunDir, url: str) -> None:
    """AC2, B-089 (ADR-0023 section 1.2): the page echoes the requester's words."""
    rel = record_fetched_text(run, url, f"No results for {ECHO}. Try again.\n")
    message = refused(run, "READ_NOT_FETCHED", file=rel, quote=ECHO)
    assert "part of the URL that was requested" in message


def test_a_quote_in_the_requested_but_not_the_final_url_is_refused(run: RunDir) -> None:
    requested = "https://news.example.org/s?q=" + ECHO.replace(" ", "+")
    rel, _ = record_fetch(run, "https://news.example.org/results", f"Results: {ECHO}.\n",
                          requested_url=requested)  # fmt: skip
    refused(run, "READ_NOT_FETCHED", file=rel, quote=ECHO)


def test_a_quote_found_only_in_the_path_is_accepted(run: RunDir) -> None:
    """AC2: news URLs repeat their headline (a slug), which may be quoted."""
    url = "https://news.example.org/2026/the-flood-photo-was-made-by-a-generator"
    rel = record_fetched_text(run, url, f"Headline: {ECHO}, the agency said.\n")
    assert add(run, file=rel, quote=ECHO).origin == "domain:example.org"


def test_a_quote_holding_an_echoed_value_of_8_or_more_is_refused(run: RunDir) -> None:
    """AC2: an echoed query value quoted with the page's own words around it."""
    url = "https://news.example.org/search?q=floodgenerator2026"
    rel = record_fetched_text(run, url, "Results for floodgenerator2026 in our archive.\n")
    refused(
        run, "READ_NOT_FETCHED", file=rel, quote="Results for floodgenerator2026 in our archive"
    )


def test_a_quote_holding_only_a_short_echoed_value_is_accepted(run: RunDir) -> None:
    """AC2: a value under 8 letters or digits (`lang=en`) is no echo."""
    url = "https://news.example.org/story?lang=en&page=2"
    rel = record_fetched_text(run, url, f"Residents said {QUOTE} in en and 2 parts.\n")
    assert add(run, file=rel, quote=f"Residents said {QUOTE} in en").origin == (
        "domain:example.org"
    )


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        (
            "https://web.archive.org/web/20260302000000/https://www.a-news.com/x",
            "domain:a-news.com",
        ),
        ("https://web.archive.org/web/20260302000000id_/http://a-news.com/x", "domain:a-news.com"),
        ("http://web.archive.org/web/2026im_/a-news.com/x", "domain:a-news.com"),
        ("https://web.archive.org/web/*/a-news.com*", "domain:archive.org"),
        ("https://archive.org/details/x", "domain:archive.org"),
        ("https://web.archive.org/save/https://a-news.com/x", "domain:archive.org"),
    ],
)
def test_a_wayback_capture_is_the_archived_sites_origin(url: str, origin: str) -> None:
    """AC3, B-090 (ADR-0023 section 1.5)."""
    from irr_common.origin import domain_origin

    assert domain_origin(url) == origin


def test_one_redirect_links_and_a_second_site_makes_the_requested_domain_a_hub(
    run: RunDir,
) -> None:
    """AC4, B-091 (ADR-0023 section 1.7): one `t.co` redirect links; a second to another site
    refuses both, and the earlier merge becomes `MERGE_UNSUPPORTED`."""
    _, first = record_fetch(run, "https://a-site.com/p", PAGE, rel="pages/a.txt",
                            requested_url="https://t.co/aaa")  # fmt: skip
    merge(run, "domain:t.co", "domain:a-site.com", first, "/result/items/0")
    assert "MERGE_UNSUPPORTED" not in codes(run)
    # a fetch that stays on t.co does not count
    record_fetch(run, "https://t.co/about", PAGE, rel="pages/t.txt")
    assert "MERGE_UNSUPPORTED" not in codes(run)
    _, second = record_fetch(run, "https://b-site.com/p", PAGE, rel="pages/b.txt",
                             requested_url="https://t.co/bbb")  # fmt: skip
    with pytest.raises(MergeSourceError, match="redirect hub"):
        merge(run, "domain:t.co", "domain:b-site.com", second, "/result/items/0")
    assert "MERGE_UNSUPPORTED" in codes(run)


def test_an_older_boards_items_whose_derived_origin_changed_are_origin_mismatch(
    run: RunDir,
) -> None:
    """AC11: a board written before M4-11 stored an inferred item on a fetched page with the
    page's domain, and a read item on a Wayback copy with `domain:archive.org`; `check` reports
    both as `ORIGIN_MISMATCH` (the remedy is a new run)."""
    page = record_fetched_text(run, "https://a-site.com/p", PAGE)
    copy = record_fetched_text(
        run, "https://web.archive.org/web/2020/https://a-news.com/x", PAGE, rel="pages/w.txt"
    )
    add(run, file=page, kind="inferred", quote=None, strength=2.0)
    add(run, file=copy)
    board = load_board(run)
    old = [
        board.evidence[0].model_copy(update={"origin": "domain:a-site.com"}),
        board.evidence[1].model_copy(update={"origin": "domain:archive.org"}),
    ]
    save_board(run, board.model_copy(update={"evidence": old}), expected_revision=board.revision)
    assert codes(run)["ORIGIN_MISMATCH"] == ["E1", "E2"]


def test_predicates_still_run_on_an_untraced_envelope(run: RunDir) -> None:
    """B-093 (ADR-0023): an envelope that does not trace gives no tags, but a failing predicate
    on it is a predicate error, not "tags known to be none"."""

    def boom(ctx: GateContext) -> frozenset[GateTag]:
        if "boom" in ctx.target_object:
            raise KeyError("x")
        return frozenset({GateTag.C2PA_CAPTURE})

    register_gate(TEST_SCHEMA, boom)
    write_test_output(run, "out/ok.json", {"note": QUOTE}, inputs=[])
    write_test_output(run, "out/bad.json", {"boom": 1, "note": QUOTE}, inputs=[])
    ok = add(run, file="out/ok.json", origin="domain:example.org", target="H:authentic")
    assert (ok.gate_tags, ok.predicate_error_at_add) == ([], False)
    bad = add(run, file="out/bad.json", origin="domain:example.org", target="H:authentic")
    assert (bad.gate_tags, bad.predicate_error_at_add) == ([], True)
    found = codes(run)
    assert found["UNTRACED_ENVELOPE"] == ["E1", "E2"]
    assert found["PREDICATE_ERROR"] == ["E2"]


# --- M5-06 (ADR-0025 sections 3-5): echoes over every hop, other archives, open redirects ------


def test_a_quote_echoing_an_intermediate_hop_is_refused(run: RunDir) -> None:
    """AC2/AC3: a shortener redirects through a search URL to a results page; the hop is in
    `redirects` and its query is read."""
    hop = "https://news.example.org/search?q=" + ECHO.replace(" ", "+")
    rel, _ = record_fetch(run, "https://news.example.org/results/77", f"Results: {ECHO}.\n",
                          requested_url="https://sho.rt/Ab3",
                          redirects=[hop, "https://news.example.org/results/77"])  # fmt: skip
    message = refused(run, "READ_NOT_FETCHED", file=rel, quote=ECHO)
    assert "part of the URL that was requested" in message


def test_a_record_without_redirects_reads_the_requested_and_final_url(run: RunDir) -> None:
    """AC3: an `irr.fetch/1` item written before M5-06 has no `redirects`; it validates and its
    requested and final URL are read as before."""
    from irr_common.fetch_model import FetchItem

    rel, fetch = record_fetch(run, "https://news.example.org/results/77", f"Results: {ECHO}.\n",
                              requested_url="https://sho.rt/Ab3")  # fmt: skip
    document = json.loads((run.path / fetch).read_text(encoding="utf-8"))
    item = document["result"]["items"][0]
    assert item["redirects"] == []
    del item["redirects"]
    assert FetchItem.model_validate(item).redirects == []
    assert add(run, file=rel, quote=ECHO).origin == "domain:example.org"


def test_a_record_that_calls_a_5xx_robots_answer_disallowed_still_checks(run: RunDir) -> None:
    """M11-09 AC6: a record made before `robots_unreadable` keeps its value, loads, and its board
    still checks; the item beside it can still be cited."""
    from irr_common.outputs import parse_fetch_output

    rel, source = record_fetch(run, "https://news.example.org/a", PAGE)
    result = json.loads((run.path / source).read_text(encoding="utf-8"))["result"]
    (page,) = result["items"]
    down = {
        **page,
        "requested_url": "https://office.example.net/b",
        "final_url": None,
        "outcome": "robots_disallowed",
        "status": None,
        "content_type": None,
        "kind": None,
        "text": None,
    }
    before = {**result, "items": [page, down]}
    (run.path / source).unlink()
    write_test_output(run, source, before, inputs=[], schema="irr.fetch/1")
    data = (run.path / source).read_bytes()
    assert [i.outcome for i in parse_fetch_output(data, source).items] == [
        "fetched",
        "robots_disallowed",
    ]
    add(run, file=rel)
    result, _ = check_board(load_board(run), run)
    assert result.violations == []


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://archive.ph/2026.03.02-000000/https://www.a-news.com/x", "domain:a-news.com"),
        ("https://archive.is/20260302000000/https://a-news.com/x", "domain:a-news.com"),
        ("https://archive.li/2026/http://a-news.com/x?id=1", "domain:a-news.com"),
        ("https://archive.today/20260302/a-news.com/x", "domain:a-news.com"),
        ("https://archive.vn/o/AbCdE/https://www.a-news.com/x", "domain:a-news.com"),
        ("https://ARCHIVE.MD./2026.03.02-000000/https://a-news.com/x", "domain:a-news.com"),
        ("https://archive.fo/o/x1Y2/https://a-news.com/x", "domain:a-news.com"),
        (
            "https://wayback.archive-it.org/1234/20260302000000/https://www.a-news.com/x",
            "domain:a-news.com",
        ),
        (
            "https://archive.ph/2026/https://web.archive.org/web/2020/https://a-news.com/x",
            "domain:a-news.com",
        ),  # a capture of a capture is unwrapped across archives
        # forms that hide the original URL, and other paths of the listed archives: no origin
        ("https://ghostarchive.org/archive/AbCdE", None),
        ("https://ghostarchive.org/varchive/AbCdE", None),
        ("https://archive.ph/AbCdE", None),
        ("https://www.archive.ph/AbCdE", None),
        ("https://archive.ph/", None),
        ("https://archive.ph/newest/https://a-news.com/x", None),  # kept out (M5-08, A-2)
        ("https://wayback.archive-it.org/1234/*/https://a-news.com/x", None),
        # nested deeper than the unwrapping limit: no origin, never the archive's (review)
        ("https://archive.ph/2026/" * 9 + "https://a-news.com/x", None),
        ("https://web.archive.org/web/2026/" * 9 + "https://a-news.com/x", None),
        # Wayback unchanged; Archive-It's own site is its own
        ("https://web.archive.org/web/2026/https://a-news.com/x", "domain:a-news.com"),
        ("https://web.archive.org/save/https://a-news.com/x", "domain:archive.org"),
        ("https://archive-it.org/collections/1234", "domain:archive-it.org"),
    ],
)
def test_other_web_archives_are_the_archived_site(url: str, origin: str | None) -> None:
    """AC4, B-161 (ADR-0025 section 4): the closed list of archive URL forms."""
    from irr_common.origin import domain_origin

    assert domain_origin(url) == origin


def test_a_copy_behind_a_hidden_archive_url_is_origin_unresolved(run: RunDir) -> None:
    """AC4: a page kept only behind a short link cannot be cited."""
    rel = record_fetched_text(run, "https://archive.ph/AbCdE", PAGE)
    refused(run, "ORIGIN_UNRESOLVED", file=rel)


@pytest.mark.parametrize(
    ("requested", "redirects", "final"),
    [
        (
            "https://old-site.com/2026/story?utm_source=x",
            ["https://www.old-site.com/2026/story", "https://new-site.com/2026/story"],
            "https://new-site.com/2026/story",
        ),
        # hops already on the target may name it (a consent page, a tracking parameter)
        (
            "https://old-site.com/story",
            [
                "https://new-site.com/consent?return=https%3A%2F%2Fnew-site.com%2Fstory",
                "https://new-site.com/story",
            ],
            "https://new-site.com/story",
        ),
        (
            "https://old-site.com/story",
            ["https://new-site.com/story?src=new-site.com", "https://www.new-site.com/story"],
            "https://www.new-site.com/story",
        ),
        # a move seen through the Wayback Machine
        (
            "https://web.archive.org/web/2024/https://old-site.com/story",
            [
                "https://web.archive.org/web/20240101000000/https://new-site.com/story",
                "https://web.archive.org/web/20240102000000/https://new-site.com/story",
            ],
            "https://web.archive.org/web/20240102000000/https://new-site.com/story",
        ),
    ],
)
def test_a_domain_move_still_merges(
    run: RunDir, requested: str, redirects: list[str], final: str
) -> None:
    """AC5: `old.com/story` redirected to `new.com/story` names no target: a merge link. Only
    the URL before each step onto another site is read (review finding)."""
    _, fetch = record_fetch(run, final, PAGE, rel="pages/m.txt", requested_url=requested,
                            redirects=redirects)  # fmt: skip
    merge(run, "domain:old-site.com", "domain:new-site.com", fetch, "/result/items/0")
    assert "MERGE_UNSUPPORTED" not in codes(run)


@pytest.mark.parametrize(
    ("requested", "redirects"),
    [
        ("https://a-site.com/out?url=https://b-site.com/ai", []),
        ("https://a-site.com/out?url=https%3A%2F%2Fwww.b-site.com%2Fai", []),
        ("https://a-site.com/out?url=https%253A%252F%252Fb-site.com%252Fai", []),  # twice
        ("https://a-site.com/out?to=B-SITE.COM", []),
        ("https://a-site.com/out?x=1;to=b-site.com:443/ai", []),
        ("https://a-site.com/go#b-site.com/ai", []),
        ("https://a-site.com/r/https://b-site.com/ai", []),
        ("https://a-site.com/r/b-site.com", []),
        ("https://a-site.com/x?u=https://web.archive.org/web/2026/https://b-site.com/ai", []),
        # named only by an earlier hop
        (
            "https://a-site.com/r/77",
            ["https://a-site.com/out?u=b-site.com", "https://b-site.com/ai"],
        ),
        # a shortener between the open redirect and the target (review finding)
        (
            "https://a-site.com/out?u=https://bit.ly/x",
            ["https://bit.ly/x", "https://b-site.com/ai"],
        ),
        # an archive short link between them
        (
            "https://a-site.com/out?u=https://archive.ph/AbC1",
            ["https://archive.ph/2024/https://b-site.com/ai"],
        ),
    ],
)
def test_an_open_redirect_merges_nothing(run: RunDir, requested: str, redirects: list[str]) -> None:
    """AC5, B-162 (ADR-0025 section 5): the request (or an earlier hop) names the target's
    registrable domain; refused at merge time and reported by `check`."""
    final = (redirects or ["https://b-site.com/ai"])[-1]
    if "web.archive.org" in requested:
        final = "https://web.archive.org/web/2026/https://b-site.com/ai"
    _, fetch = record_fetch(run, final, PAGE, rel="pages/o.txt", requested_url=requested,
                            redirects=redirects)  # fmt: skip
    with pytest.raises(MergeSourceError, match="open redirect") as caught:
        merge(run, "domain:a-site.com", "domain:b-site.com", fetch, "/result/items/0")
    assert caught.value.message.startswith(
        "a-site.com forwarded to an address its request named (an open redirect); redirects "
        "of that kind merge nothing (ADR-0025 section 5)"
    )
    # a board stored before M5-06 holds the merge; check reports it
    data = (run.path / fetch).read_bytes()
    stored = OriginMerge.model_validate(
        {"into": "domain:a-site.com", "from": "domain:b-site.com", "file": fetch,
         "file_sha256": hashlib.sha256(data).hexdigest(), "pointer": "/result/items/0",
         "why": "one serves the other's page"}
    )  # fmt: skip
    board = load_board(run)
    save_board(run, board.model_copy(update={"merges": [stored]}), expected_revision=board.revision)
    assert codes(run).get("MERGE_UNSUPPORTED") == [None]


@pytest.mark.parametrize(
    "requested",
    [
        "https://a-site.com/out?url=https://notb-site.com/ai",  # another domain's label
        "https://a-site.com/news/b-site.com-launches",  # '-' does not bound a host label
        "https://a-site.com/r/77?ref=b-site",
    ],
)
def test_a_request_not_naming_the_target_still_links(run: RunDir, requested: str) -> None:
    _, fetch = record_fetch(run, "https://b-site.com/ai", PAGE, rel="pages/n.txt",
                            requested_url=requested)  # fmt: skip
    merge(run, "domain:a-site.com", "domain:b-site.com", fetch, "/result/items/0")
    assert "MERGE_UNSUPPORTED" not in codes(run)
