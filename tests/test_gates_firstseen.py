"""Tests for the `irr.firstseen/1` predicate: `NEAR_DUP`, `EARLIER_COPY`, `LOCAL_EDIT`,
`ORIGIN_TRACED`, `ORIGIN_AI` (task M3-06, ADR-0016 sections 2-3)."""

import hashlib
import itertools
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import GateTag, evaluate_gate_bytes, registered_schemas
from irr_common.board_model import KIND_CAPS, Evidence
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.gates import firstseen as gate
from irr_common.rundir import RunDir

from tests.conftest import SCRIPTS_DIR, write_test_output
from tests.gate_records import RUN_ID, evaluate, make_run

SCHEMA = "irr.firstseen/1"
C = GateTag
CREDIT = {"rule": "meta:author", "excerpt": {"text": "Jane Example", "untrusted": True}}
AI_TEXT = {"rule": "ai-generated", "excerpt": {"text": "Made with AI", "untrusted": True}}
DAY_BEFORE = "2024-05-16T12:00:00Z"  # START minus exactly 24 hours
JUST_BEFORE = "2024-05-16T11:59:59Z"  # START minus 24 hours and 1 second


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("firstseen") / RUN_ID)


def candidate(cid: str, cls: str, archived_at: str | None, **fields: Any) -> dict[str, Any]:
    return {
        "id": cid, "class": cls, "covers_subject": True, "page_url": "https://a-site.com/p",
        "image_url": f"https://a-site.com/{cid}.jpg", "archived_at": archived_at,
        "archive_status": "found" if archived_at else "none", "page_first_archived_at": None,
        "declared_published_at": None, "attributions": [], "ai_statements": [],
        "page_origin_basis": "engine", **fields,
    }  # fmt: skip


def earliest(**fields: Any) -> dict[str, Any]:
    return {"candidate": "M1", "archived_at": "2020-01-01T00:00:00Z",
            "page_url": "https://a-site.com/p", "image_url": "https://a-site.com/M1.jpg",
            "attributions": [], "ai_statements": [], "page_origin_basis": "engine",
            **fields}  # fmt: skip


def record(
    *candidates: dict[str, Any], top: dict[str, Any] | None = None, rules: str | None = None
) -> dict[str, Any]:
    return {
        "candidates": list(candidates),
        "earliest": top,
        "rules_sha256": rules or gate.installed_rules_sha256(),
        "wayback": "offline",
    }


def tags_at(
    run: RunDir, result: dict[str, Any], pointer: str, target: str = "C1", **kw: Any
) -> frozenset[GateTag]:
    found = evaluate(run, SCHEMA, result, pointer=pointer, target=target, family="firstseen", **kw)
    assert found.warnings == (), found.warnings
    return found.tags


def test_the_firstseen_schema_has_a_predicate() -> None:
    assert SCHEMA in registered_schemas()


def test_the_installed_rules_hash_is_the_one_fetch_records() -> None:
    import fetch

    assert fetch.load_rules()[2] == gate.installed_rules_sha256()
    assert fetch.RULE_FILES == gate.RULE_FILES


# --- AC1: NEAR_DUP ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cls", "near_dup"),
    [("identical", True), ("recompressed", True), ("resized", True), ("crop", True),
     ("near_duplicate", True), ("edited", False), ("different", False), ("undecodable", False)],
)  # fmt: skip
def test_near_dup_follows_the_class(run: RunDir, cls: str, near_dup: bool) -> None:
    found = tags_at(run, record(candidate("M1", cls, None)), "/result/candidates/0", "C4")
    assert (C.NEAR_DUP in found) is near_dup


# --- AC2: EARLIER_COPY --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("archived_at", "earlier"),
    [(JUST_BEFORE, True), (DAY_BEFORE, False), ("2024-05-17T12:00:00Z", False), (None, False)],
    ids=["24h+1s", "24h", "at-start", "undated"],
)
def test_earlier_copy_needs_a_capture_more_than_24_hours_before(
    run: RunDir, archived_at: str | None, earlier: bool
) -> None:
    found = tags_at(run, record(candidate("M1", "recompressed", archived_at)),
                    "/result/candidates/0")  # fmt: skip
    assert (C.EARLIER_COPY in found) is earlier


def test_a_declared_page_date_alone_gives_no_earlier_copy(run: RunDir) -> None:
    declared = {"source": "jsonld_date_published", "value": "2015-01-01T00:00:00Z",
                "raw": {"text": "2015-01-01", "untrusted": True}}  # fmt: skip
    rec = record(candidate("M1", "identical", None, declared_published_at=declared,
                           page_first_archived_at="2015-01-01T00:00:00Z"))  # fmt: skip
    assert C.EARLIER_COPY not in tags_at(run, rec, "/result/candidates/0")


@pytest.mark.parametrize("target", ["C2", "C3", "C4", "H:authentic", "H:manipulated"])
def test_earlier_copy_only_for_a_time_claim_with_a_value(run: RunDir, target: str) -> None:
    found = tags_at(run, record(candidate("M1", "identical", "2010-01-01T00:00:00Z")),
                    "/result/candidates/0", target)  # fmt: skip
    assert found == {C.NEAR_DUP}


def test_an_edited_candidate_never_gives_earlier_copy(run: RunDir) -> None:
    found = tags_at(run, record(candidate("M1", "edited", "2010-01-01T00:00:00Z")),
                    "/result/candidates/0")  # fmt: skip
    assert C.EARLIER_COPY not in found


# --- AC3: LOCAL_EDIT ----------------------------------------------------------------------------


def test_an_edited_variant_archived_before_every_copy_is_local_edit(run: RunDir) -> None:
    rec = record(
        candidate("M1", "edited", "2015-01-01T00:00:00Z"),
        candidate("M2", "recompressed", "2016-01-01T00:00:00Z"),
        candidate("M3", "different", "2010-01-01T00:00:00Z"),  # not a copy
        candidate("M4", "near_duplicate", None),  # undated
    )
    assert tags_at(run, rec, "/result/candidates/0", "H:manipulated") == {C.LOCAL_EDIT}


@pytest.mark.parametrize("copy_at", ["2014-12-31T23:59:59Z"])
def test_an_earlier_near_dup_copy_withholds_local_edit(run: RunDir, copy_at: str) -> None:
    rec = record(candidate("M1", "edited", "2015-01-01T00:00:00Z"),
                 candidate("M2", "crop", copy_at))  # fmt: skip
    assert tags_at(run, rec, "/result/candidates/0", "H:manipulated") == frozenset()


def test_an_undated_edited_candidate_is_no_local_edit(run: RunDir) -> None:
    rec = record(candidate("M1", "edited", None))
    assert tags_at(run, rec, "/result/candidates/0", "H:manipulated") == frozenset()


def test_an_equal_archive_time_withholds_local_edit(run: RunDir) -> None:
    """ADR-0023 section 3.4 (B-138 c, M4-13): a copy archived in the same second as the edited
    variant has no known order, so it withholds LOCAL_EDIT (it gave the tag until M4-13); the
    row shows NEAR_LIMIT_HOLD instead since M6-06 (ADR-0028 Q6)."""
    rec = record(candidate("M1", "edited", "2015-01-01T00:00:00Z"),
                 candidate("M2", "identical", "2015-01-01T00:00:00Z"))  # fmt: skip
    assert tags_at(run, rec, "/result/candidates/0", "H:manipulated") == {C.NEAR_LIMIT_HOLD}


# --- AC4: ORIGIN_TRACED / ORIGIN_AI ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"attributions": [CREDIT]}, {C.ORIGIN_TRACED}),
        ({"ai_statements": [AI_TEXT]}, {C.ORIGIN_AI}),
        ({"attributions": [CREDIT], "ai_statements": [AI_TEXT]}, {C.ORIGIN_AI}),
        ({}, set()),
    ],
    ids=["credit", "ai", "credit-and-ai", "neither"],
)
def test_the_earliest_copy_gives_origin_tags(
    run: RunDir, fields: dict[str, Any], expected: set[GateTag]
) -> None:
    rec = record(candidate("M1", "identical", "2020-01-01T00:00:00Z", **fields),
                 top=earliest(**fields))  # fmt: skip
    assert tags_at(run, rec, "/result/earliest", "H:authentic") == expected


@pytest.mark.parametrize(
    "fields",
    [
        {"page_url": None, "page_origin_basis": None},  # no fetched page (B-112)
        {"page_origin_basis": None},  # a page that may not stand for the picture (B-096)
        {"page_origin_basis": "same_domain"},  # only a shared host (B-163, ADR-0025 sec. 6)
    ],
    ids=["no-page", "no-basis", "same-domain"],
)
def test_an_earliest_copy_without_a_page_basis_gives_no_origin_traced(
    run: RunDir, fields: dict[str, Any]
) -> None:
    """AC6 (ADR-0023 sections 2.1 and 2.3): a credit in the picture's own metadata gives no
    `ORIGIN_TRACED` when the earliest copy has no fetched page or no page origin basis; M5-06
    AC6 (ADR-0025 section 6): nor with the basis `same_domain`."""
    rec = record(candidate("M1", "identical", "2020-01-01T00:00:00Z", attributions=[CREDIT],
                           **fields),
                 top=earliest(attributions=[CREDIT], **fields))  # fmt: skip
    assert tags_at(run, rec, "/result/earliest", "H:authentic") == frozenset()


@pytest.mark.parametrize("basis", ["engine", "listed"])
def test_an_engine_or_listed_basis_still_gives_origin_traced(run: RunDir, basis: str) -> None:
    """M5-06 AC6: `engine` and `listed` are unchanged."""
    rec = record(candidate("M1", "identical", "2020-01-01T00:00:00Z", attributions=[CREDIT],
                           page_origin_basis=basis),
                 top=earliest(attributions=[CREDIT], page_origin_basis=basis))  # fmt: skip
    assert tags_at(run, rec, "/result/earliest", "H:authentic") == {C.ORIGIN_TRACED}


def test_no_earliest_copy_gives_no_origin_tag(run: RunDir) -> None:
    rec = record(candidate("M1", "edited", None), top=None)
    assert tags_at(run, rec, "/result/earliest", "H:authentic") == frozenset()


def test_candidates_never_give_origin_tags(run: RunDir) -> None:
    both = candidate("M1", "identical", "2020-01-01T00:00:00Z", attributions=[CREDIT],
                     ai_statements=[AI_TEXT])  # fmt: skip
    rec = record(both, top=earliest(attributions=[CREDIT]))
    found = tags_at(run, rec, "/result/candidates/0", "H:authentic")
    assert not found & {C.ORIGIN_TRACED, C.ORIGIN_AI}


# --- AC5, AC6: rules hash and pointers ----------------------------------------------------------


def test_a_record_made_with_other_rules_gives_no_tags(run: RunDir) -> None:
    rec = record(candidate("M1", "identical", "2010-01-01T00:00:00Z"),
                 top=earliest(attributions=[CREDIT]), rules="0" * 64)  # fmt: skip
    assert tags_at(run, rec, "/result/candidates/0") == frozenset()
    assert tags_at(run, rec, "/result/earliest", "H:authentic") == frozenset()


@pytest.mark.parametrize(
    "pointer",
    [
        None,
        "/result",
        "/result/candidates",
        "/result/candidates/0/class",
        "/result/earliest/page_url",
        "/result/rules_sha256",
    ],
)
def test_other_pointers_give_no_tags_and_no_warning(run: RunDir, pointer: str | None) -> None:
    rec = record(candidate("M1", "identical", "2010-01-01T00:00:00Z"),
                 top=earliest(attributions=[CREDIT]))  # fmt: skip
    found = evaluate(run, SCHEMA, rec, pointer=pointer, family="firstseen")
    assert (found.tags, found.warnings) == (frozenset(), ())


@pytest.mark.parametrize("break_it", ["candidate", "record"])
def test_a_malformed_record_is_a_predicate_error(run: RunDir, break_it: str) -> None:
    good = candidate("M1", "identical", "2010-01-01T00:00:00Z")
    bad = dict(good)
    del bad["archive_status"]
    rec = record(bad) if break_it == "candidate" else {**record(good), "wayback": "maybe"}
    found = evaluate(run, SCHEMA, rec, pointer="/result/candidates/0", family="firstseen")
    assert found.tags == frozenset()
    assert found.warnings
    assert "raised ValidationError" in found.warnings[0]


# --- AC7: I9 for the real predicates of both schemas -----------------------------------------


CLASSES = ("identical", "recompressed", "resized", "crop", "edited", "near_duplicate",
           "different", "undecodable")  # fmt: skip
TIMES = (None, "2010-01-01T00:00:00Z", JUST_BEFORE, DAY_BEFORE, "2030-01-01T00:00:00Z")


@st.composite
def provenance_records(draw: st.DrawFn) -> tuple[str, dict[str, Any], str | None]:
    """A firstseen or match record and a pointer into it (documented or not)."""
    n = draw(st.integers(1, 3))
    rows = [(draw(st.sampled_from(CLASSES)), draw(st.sampled_from(TIMES))) for _ in range(n)]
    pointer = draw(
        st.sampled_from(
            [*(f"/result/candidates/{i}" for i in range(n)), "/result/earliest", "/result", None]
        )
    )
    if draw(st.booleans()):
        cands = [candidate(f"M{i + 1}", cls, at) for i, (cls, at) in enumerate(rows)]
        top = draw(st.sampled_from([None, earliest(), earliest(attributions=[CREDIT]),
                                    earliest(ai_statements=[AI_TEXT])]))  # fmt: skip
        return "irr.firstseen/1", record(*cands, top=top), pointer
    from tests.test_gates_match import candidate as match_candidate
    from tests.test_gates_match import record as match_record

    cands = [match_candidate(cls, id=f"M{i + 1}") for i, (cls, _) in enumerate(rows)]
    return "irr.match/1", match_record(*cands), pointer


_I9_PATHS = itertools.count()


@pytest.mark.slow
@settings(
    max_examples=150, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(provenance_records(), st.data())
def test_i9_provenance_tags_ignore_the_agents_choices(
    run: RunDir, case: tuple[str, dict[str, Any], str | None], data: st.DataObject
) -> None:
    """I9 for `irr.match/1` and `irr.firstseen/1`: an item's tags do not change with its why,
    family, origin, strength, direction or kind, nor with the wording of the board's claims."""
    schema, result, pointer = case
    target = data.draw(st.sampled_from(["C1", "C2", "C3", "C4", "H:authentic", "H:ai_generated"]))
    # One new path per example: RunDir.write_output never replaces another schema's output
    # (ADR-0028 Q5), nor a recorded timeline (ADR-0032 Q7).
    rel = f"out/i9-{schema.replace('/', '-')}-{next(_I9_PATHS)}.json"
    write_test_output(run, rel, result, schema=schema)
    blob = (run.path / rel).read_bytes()
    board = load_board(run)

    def item(**fields: Any) -> Evidence:
        values: dict[str, Any] = {
            "id": "E1", "target": target, "direction": "supports", "kind": "computed",
            "strength": 20.0, "file": rel, "file_sha256": hashlib.sha256(blob).hexdigest(),
            "cited_schema": schema, "pointer": pointer, "origin": "domain:a-site.com",
            "family": "firstseen", "why": "A record.", **fields,
        }  # fmt: skip
        return Evidence.model_validate(values)

    base = evaluate_gate_bytes(blob, item(), board, run)
    kind = data.draw(st.sampled_from(["computed", "read", "observed", "inferred", "detector"]))
    varied = item(
        kind=kind,
        direction=data.draw(st.sampled_from(["supports", "contradicts"])),
        strength=min(data.draw(st.floats(1.0, 20.0)), KIND_CAPS[kind]),
        origin=data.draw(st.sampled_from(["agent", "subject", "domain:b-site.org", "service:x"])),
        family=data.draw(st.sampled_from(["match", "wayback", "ela"])),
        why=data.draw(st.text(alphabet="abc XYZ.", min_size=1, max_size=20).filter(str.strip)),
        quote="the quoted text here" if kind == "read" else None,
    )
    reworded = board.model_copy(
        update={"claims": [c.model_copy(update={"text": "Reworded."}) for c in board.claims]}
    )
    again = evaluate_gate_bytes(blob, varied, reworded, run)
    assert (again.tags, bool(again.warnings)) == (base.tags, bool(base.warnings))


def test_changing_a_rule_file_after_adding_gives_gates_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(tmp_path / RUN_ID)
    rec = record(candidate("M1", "identical", "2010-01-01T00:00:00Z"))
    write_test_output(run, "timeline/f.json", rec, schema=SCHEMA)
    board = load_board(run)
    spec = EvidenceSpec(target="C1", direction="contradicts", kind="computed", strength=20.0,
                        file="timeline/f.json", pointer="/result/candidates/0",
                        family="firstseen", why="An earlier copy.")  # fmt: skip
    updated, added = add_evidence(board, run, spec)
    assert added.evidence.gate_tags == [C.EARLIER_COPY, C.NEAR_DUP]
    save_board(run, updated, expected_revision=board.revision)
    data = tmp_path / "data"
    shutil.copytree(gate.DATA_DIR, data)
    (data / "ai-statements.json").write_text(
        (data / "ai-statements.json").read_text(encoding="utf-8") + " ", encoding="utf-8"
    )
    monkeypatch.setattr(gate, "DATA_DIR", data)
    result, _ = check_board(load_board(run), run)
    assert [i.code for i in result.violations] == ["GATES_CHANGED"]


def test_board_loads_the_predicates_without_opencv_numpy_or_pillow() -> None:
    code = (
        "import sys; import board; import irr_common.gates; "
        "from irr_common.board_gates import registered_schemas; registered_schemas(); "
        "print(sorted(m for m in ('cv2', 'numpy', 'PIL') if m in sys.modules))"
    )
    out = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=SCRIPTS_DIR, capture_output=True, text=True,
        check=True, timeout=60,
    )  # fmt: skip
    assert out.stdout.strip() == "[]"


def test_a_malformed_firstseen_record_holds_the_verdict(tmp_path: Path) -> None:
    """AC6: a malformed record cited at a documented pointer is a predicate error, and the
    verdict is UNVERIFIED (ADR-0012) even with an otherwise deciding board."""
    run = make_run(tmp_path / RUN_ID)
    good = record(candidate("M1", "identical", "2010-01-01T00:00:00Z"))
    write_test_output(run, "timeline/good.json", good, schema=SCHEMA)
    board = load_board(run)
    spec = EvidenceSpec(target="C1", direction="contradicts", kind="computed", strength=20.0,
                        file="timeline/good.json", pointer="/result/candidates/0",
                        family="firstseen", why="An earlier copy.")  # fmt: skip
    board, _ = add_evidence(board, run, spec)
    bad = {**good, "wayback": "maybe"}
    write_test_output(run, "timeline/bad.json", bad, schema=SCHEMA)
    spec2 = spec.model_copy(update={"file": "timeline/bad.json", "target": "C4"})
    board, added = add_evidence(board, run, spec2)
    assert added.evidence.predicate_error_at_add
    result, tags = check_board(board, run)
    assert result.predicate_errors == {"E2"}
    report = derive_verdict(board, tags, result.predicate_errors, result.run_facts)
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none")
    assert any("OUT_OF_CONTEXT" in s for s in report.secondary_findings)


# --- M4-14: a row near a limit gives no tag, and still withholds (B-106) ----------------------


def test_a_flagged_copy_gives_neither_near_dup_nor_earlier_copy(run: RunDir) -> None:
    rec = record(candidate("M1", "crop", "2020-01-01T00:00:00Z", near_threshold=True))
    assert tags_at(run, rec, "/result/candidates/0") == frozenset()


def test_a_flagged_edited_variant_gives_no_local_edit(run: RunDir) -> None:
    rec = record(
        candidate("M1", "edited", "2015-01-01T00:00:00Z", near_threshold=True),
        candidate("M2", "recompressed", "2016-01-01T00:00:00Z"),
    )
    # M4-14, 2026-11-13: no LOCAL_EDIT, but the withheld conflict tag shows as a hold.
    assert tags_at(run, rec, "/result/candidates/0", "H:manipulated") == {C.NEAR_LIMIT_HOLD}


def test_a_flagged_earlier_copy_still_withholds_local_edit(run: RunDir) -> None:
    rec = record(
        candidate("M1", "edited", "2015-01-01T00:00:00Z"),
        candidate("M2", "crop", "2014-01-01T00:00:00Z", near_threshold=True),
    )
    # Withheld by a flagged row: the conflict check still sees it (NEAR_LIMIT_HOLD).
    assert tags_at(run, rec, "/result/candidates/0", "H:manipulated") == {C.NEAR_LIMIT_HOLD}


@pytest.mark.parametrize("fields", [{"attributions": [CREDIT]}, {"ai_statements": [AI_TEXT]}])
def test_a_flagged_earliest_copy_gives_no_origin_tag(run: RunDir, fields: dict[str, Any]) -> None:
    rec = record(
        candidate("M1", "recompressed", "2020-01-01T00:00:00Z", near_threshold=True, **fields),
        top=earliest(near_threshold=True, **fields),
    )
    # A credit gives nothing; an AI statement withheld by the flag shows as a hold (2026-11-13).
    held = {C.NEAR_LIMIT_HOLD} if fields.get("ai_statements") else set()
    assert tags_at(run, rec, "/result/earliest") == held


def test_records_written_before_the_flag_read_as_unflagged(run: RunDir) -> None:
    rec = record(candidate("M1", "crop", "2020-01-01T00:00:00Z"))
    assert "near_threshold" not in rec["candidates"][0]
    assert tags_at(run, rec, "/result/candidates/0") == {C.NEAR_DUP, C.EARLIER_COPY}


# Decided by the maintainer on 2026-11-20 (B-224, option (a); was a strict [ARCH] xfail).
def test_a_picture_only_a_claimreview_names_gives_no_local_edit(run: RunDir) -> None:
    """A timeline row of a named picture, archived before every copy: no LOCAL_EDIT, as for a
    page picture (B-139), and no NEAR_LIMIT_HOLD when its order is unknown (ADR-0028 Q6)."""
    rec = record(candidate("M1", "edited", "2014-01-01T00:00:00Z", named_by="claim_review"),
                 candidate("M2", "identical", "2015-01-01T00:00:00Z"))  # fmt: skip
    found = evaluate(run, SCHEMA, rec, pointer="/result/candidates/0", target="H:manipulated",
                     family="firstseen")  # fmt: skip
    assert found.warnings == ()
    assert GateTag.LOCAL_EDIT not in found.tags
    failed = record(candidate("M1", "edited", None, archive_status="unavailable",
                              named_by="claim_review"),
                    candidate("M2", "identical", "2015-01-01T00:00:00Z"))  # fmt: skip
    assert tags_at(run, failed, "/result/candidates/0", "H:manipulated") == frozenset()
    plain = record(candidate("M1", "edited", "2014-01-01T00:00:00Z"),
                   candidate("M2", "identical", "2015-01-01T00:00:00Z"))  # fmt: skip
    assert GateTag.LOCAL_EDIT in tags_at(run, plain, "/result/candidates/0", "H:manipulated")


def test_an_earliest_copy_with_another_url_used_is_a_predicate_error(run: RunDir) -> None:
    """M6-14: `/result/earliest` copies its row's `archive_url_used` like every other field."""
    used = "https://a-site.com/M1-original.jpg"
    row = candidate("M1", "identical", "2020-01-01T00:00:00Z", archive_url_used=used)
    good = record(row, top=earliest(archive_url_used=used, attributions=[]))
    assert (
        evaluate(run, SCHEMA, good, pointer="/result/earliest", family="firstseen").warnings == ()
    )
    bad = record(row, top=earliest(archive_url_used=None))
    found = evaluate(run, SCHEMA, bad, pointer="/result/earliest", family="firstseen")
    assert found.tags == frozenset()
    assert found.warnings
    assert "raised ValueError" in found.warnings[0]
