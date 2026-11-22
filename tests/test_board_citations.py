"""M6-06 AC1, AC4 and AC11: the file rules of ADR-0028 for what an item may cite
(`irr_common/board_citations.py`, EVIDENCE-RULES sections 3-5 and 9).

Q1: an `observed` item cites a picture (`OBSERVED_NOT_PICTURE`), and no item cites a file under
`report/` (`BOARD_OUTPUT_CITED`). Q4: a `detector` item names the plugin or method of the `ok`
result it cites (`DETECTOR_MISMATCH`). Q12: `weather` is a bound family (`FAMILY_UNDECLARED`).
Each rule is refused at add time (exit 2) and reported by `check` on a board edited by hand.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common.board_check import check_board
from irr_common.board_citations import CitationRuleError
from irr_common.board_evidence import EvidenceSpec, add_evidence, envelope_schema
from irr_common.board_model import Evidence
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, run_main
from irr_common.forensics_model import FAMILY_OF_METHOD
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.test_gates_intake import write_plain_intake

PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff\xe0 a jpeg"
MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"
PAGE = "Residents said the flood photo shows the old bridge."


def cli(argv: list[str], capsys: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: Any) -> RunDir:
    """A run of a PNG subject with claim C1 (event)."""
    subject = tmp_path / "src" / "subject.png"
    subject.parent.mkdir()
    subject.write_bytes(PNG + b" subject")
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, _, err = cli(["init", "--run", str(target), "--subject", str(subject),
                        "--context", "A flood in X"], capsys)  # fmt: skip
    assert code == 0, err
    run = RunDir.open(target)
    code, _, err = cli(["claim", "add", "--run", str(run.path), "--kind", "event",
                        "--text", "A flood in X."], capsys)  # fmt: skip
    assert code == 0, err
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    return run


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "supports", "kind": "observed", "strength": 2.0,
        "file": "crops/c.png", "origin": None, "family": None, "why": "It shows it.",
    }  # fmt: skip
    values.update(fields)
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, **fields: Any) -> BadInputError:
    before = load_board(run).evidence
    with pytest.raises(BadInputError) as caught:
        add_evidence(load_board(run), run, spec(**fields))
    assert load_board(run).evidence == before
    return caught.value


def put(run: RunDir, rel: str, data: bytes) -> str:
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def stored(run: RunDir, **fields: Any) -> None:
    """Append an item to board.json as a hand edit would (no add-time rules)."""
    current = load_board(run)
    data = (run.path / fields["file"]).read_bytes()
    values: dict[str, Any] = {
        "id": f"E{len(current.evidence) + 1}", "target": "C1", "direction": "supports",
        "kind": "observed", "strength": 2.0, "origin": "agent", "family": None, "why": "x",
        "file_sha256": hashlib.sha256(data).hexdigest(),
        "cited_schema": envelope_schema(data, fields["file"]),
    }  # fmt: skip
    values.update(fields)
    item = Evidence.model_validate(values)
    save_board(run, current.model_copy(update={"evidence": [*current.evidence, item]}),
               expected_revision=current.revision)  # fmt: skip


def violations(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.violations:
        found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


# --- Q1: an observed item cites a picture -------------------------------------------------------


@pytest.mark.parametrize(
    ("rel", "data"),
    [
        ("intake/intake.json", None),
        ("notes/n.txt", b"The shop sign is in Polish."),
        ("notes/page.html", b"<html><body><img src=a.jpg></body></html>"),
        ("input/clip.mp4", MP4),
        ("crops/fake.png", b"not a png at all"),
    ],
    ids=["envelope", "text", "html", "video", "named-png"],
)
def test_an_observed_item_citing_anything_but_a_picture_is_refused(
    run: RunDir, rel: str, data: bytes | None
) -> None:
    if data is None:
        write_test_output(run, rel, {"note": "a record"})
    elif rel.startswith("input/"):
        (run.path / "input").chmod(0o755)
        put(run, rel, data)
    else:
        put(run, rel, data)
    err = refused(run, file=rel)
    assert isinstance(err, CitationRuleError)
    assert err.violation == "OBSERVED_NOT_PICTURE"
    assert f"an observed item cites a picture: {rel} is" in err.message
    stored(run, file=rel)  # a hand-edited board
    assert violations(run) == {"OBSERVED_NOT_PICTURE": ["E1"]}


def test_an_observed_item_citing_any_picture_in_the_run_is_accepted(run: RunDir) -> None:
    subject = load_board(run).subject.files[0].path
    pictures = [
        subject,
        put(run, "intake/keyframes/1a2b3c4d/kf-0001.png", PNG + b" frame"),
        put(run, "crops/c.png", PNG + b" crop"),
        put(run, "pages/images/a.jpg", JPEG),
        put(run, "intake/thumbs/t.webp", b"RIFF\x10\x00\x00\x00WEBPVP8 "),
    ]
    for rel in pictures:
        assert add(run, file=rel).origin == "agent"
    assert violations(run) == {}


def test_an_inferred_item_still_cites_any_file(run: RunDir) -> None:
    write_test_output(run, "intake/intake.json", {"note": "a record"})
    put(run, "notes/n.txt", b"The numbers look like night.")
    assert add(run, kind="inferred", file="intake/intake.json").origin == "agent"
    assert add(run, kind="inferred", file="notes/n.txt").origin == "agent"
    assert violations(run) == {}


@pytest.mark.parametrize("rel", ["report/evidence.jpg", "Report/verdict.png", "report/x.txt"])
@pytest.mark.parametrize("kind", ["observed", "inferred", "detector"])
def test_no_item_of_any_kind_cites_a_file_under_report(run: RunDir, rel: str, kind: str) -> None:
    put(run, rel, JPEG)
    family = "pixel-stats" if kind == "detector" else None
    target = "H:manipulated" if kind == "detector" else "C1"
    err = refused(run, file=rel, kind=kind, family=family, target=target, origin="agent")
    assert isinstance(err, CitationRuleError)
    assert err.violation == "BOARD_OUTPUT_CITED"
    stored(run, file=rel, kind=kind, family=family, target=target, origin="agent")
    assert "BOARD_OUTPUT_CITED" in violations(run)


def test_a_read_item_cannot_quote_a_text_under_report(run: RunDir) -> None:
    rel = record_fetched_text(run, "https://example.org/p", PAGE, rel="report/page.txt")
    err = refused(run, file=rel, kind="read", quote="the flood photo shows", strength=5.0)
    assert isinstance(err, CitationRuleError)
    assert err.violation == "BOARD_OUTPUT_CITED"


# --- Q4: a detector item names the plugin or method of the ok result it cites ----------------


def detectors_doc(*results: tuple[str, str]) -> dict[str, Any]:
    """An `irr.detectors/1` result with one picture and a result per (name, status)."""
    rows = [{"name": n, "family": f"ai-detector:{n}", "status": st} for n, st in results]
    return {"pictures": [{"detectors": rows}]}


def detector(run: RunDir, **fields: Any) -> dict[str, Any]:
    return {"kind": "detector", "target": "H:ai_generated", "strength": 3.0, "origin": None,
            **fields}  # fmt: skip


def test_a_detector_item_names_the_plugin_of_an_ok_result(run: RunDir) -> None:
    write_test_output(run, "aigen/d.json", detectors_doc(("alpha", "ok"), ("beta", "failed")),
                      schema="irr.detectors/1")  # fmt: skip
    at = "/result/pictures/0/detectors/{}"
    item = add(run, **detector(run, file="aigen/d.json", pointer=at.format(0),
                               family="ai-detector:alpha"))  # fmt: skip
    assert item.origin == "subject"
    for pointer, family, shown in (
        (at.format(0), "ai-detector:beta", "ai-detector:alpha/ok, not ai-detector:beta/ok"),
        (at.format(1), "ai-detector:beta", "ai-detector:beta/failed, not ai-detector:beta/ok"),
    ):
        err = refused(run, **detector(run, file="aigen/d.json", pointer=pointer, family=family))
        assert isinstance(err, CitationRuleError)
        assert err.violation == "DETECTOR_MISMATCH"
        assert f"the result at {pointer} is {shown}" in err.message
    err = refused(run, **detector(run, file="aigen/d.json", pointer=None,
                                  family="ai-detector:alpha"))  # fmt: skip
    assert getattr(err, "violation", None) == "DETECTOR_MISMATCH"
    stored(run, **detector(run, file="aigen/d.json", pointer=at.format(1),
                           family="ai-detector:beta", origin="subject"))  # fmt: skip
    assert violations(run) == {"DETECTOR_MISMATCH": ["E2"]}


def forensics_doc(**methods: str) -> dict[str, Any]:
    return {"pictures": [{"methods": {m: {"status": s} for m, s in methods.items()}}]}


def test_the_method_keys_map_to_the_family_names() -> None:
    assert FAMILY_OF_METHOD == {
        "ela": "ela", "noise": "noise", "jpeg_dq": "jpeg-dq", "copy_move": "copy-move"
    }  # fmt: skip


@pytest.mark.parametrize(("method", "family"), sorted(FAMILY_OF_METHOD.items()))
def test_a_detector_item_names_the_method_of_the_forensic_row(
    run: RunDir, method: str, family: str
) -> None:
    write_test_output(run, "forensics/f.json", forensics_doc(**{method: "ok", "noise": "ok",
                      "ela": "failed"} if method != "ela" else {"ela": "ok", "noise": "ok"}),
                      schema="irr.forensics/1")  # fmt: skip
    pointer = f"/result/pictures/0/methods/{method}"
    fields = {"kind": "detector", "target": "H:manipulated", "strength": 3.0, "origin": None}
    assert add(run, file="forensics/f.json", pointer=pointer, family=family, **fields)
    other = "noise" if method != "noise" else "ela"
    err = refused(run, file="forensics/f.json", pointer=pointer, family=other, **fields)
    assert getattr(err, "violation", None) == "DETECTOR_MISMATCH"
    assert f"the result at {pointer} is {family}/ok, not {other}/ok" in err.message
    inside = add(run, file="forensics/f.json", pointer=pointer + "/status", family=family,
                 **fields)  # fmt: skip
    assert inside.family == family


def test_a_failed_forensic_method_cannot_be_cited(run: RunDir) -> None:
    write_test_output(run, "forensics/f.json", forensics_doc(ela="failed"),
                      schema="irr.forensics/1")  # fmt: skip
    err = refused(run, file="forensics/f.json", pointer="/result/pictures/0/methods/ela",
                  kind="detector", family="ela", target="H:manipulated", strength=3.0)  # fmt: skip
    assert getattr(err, "violation", None) == "DETECTOR_MISMATCH"
    assert "ela/failed, not ela/ok" in err.message


@pytest.mark.parametrize(
    ("name", "family", "accepted"),
    [
        ("1a2b3c4d-ela.png", "ela", True),
        ("1a2b3c4d-copy_move.png", "copy-move", True),
        ("1a2b3c4d-noise.png", "ela", False),
        ("1a2b3c4d-copy_move.png", "noise", False),
        ("map.png", "ela", False),
    ],
)
def test_a_detector_item_on_a_map_names_the_maps_method(
    run: RunDir, name: str, family: str, accepted: bool
) -> None:
    rel = put(run, f"forensics/maps/9f8e7d6c/{name}", PNG + b" map")
    fields = {"kind": "detector", "target": "H:manipulated", "strength": 3.0, "file": rel,
              "family": family, "origin": None}  # fmt: skip
    if accepted:
        assert add(run, **fields).origin == "subject"
        assert violations(run) == {}
        return
    err = refused(run, **fields)
    assert getattr(err, "violation", None) == "DETECTOR_MISMATCH"
    stored(run, **{**fields, "origin": "subject"})
    assert violations(run) == {"DETECTOR_MISMATCH": ["E1"]}


# --- Q12: weather is a bound family -------------------------------------------------------------


@pytest.mark.parametrize("cited", ["page", "envelope", "picture"])
def test_the_weather_family_outside_a_weather_record_is_refused(run: RunDir, cited: str) -> None:
    if cited == "page":
        rel = record_fetched_text(run, "https://example.org/weather", PAGE)
    elif cited == "envelope":
        rel = "notes/w.json"
        write_test_output(run, rel, {"rain_mm": 0})
    else:
        rel = put(run, "crops/sky.png", PNG + b" sky")
    origin = "domain:example.org" if cited == "page" else "service:x"
    fields = {"kind": "detector", "family": "weather", "target": "H:manipulated",
              "strength": 3.0, "file": rel, "origin": origin}  # fmt: skip
    err = refused(run, **fields)
    assert isinstance(err, CitationRuleError)
    assert err.violation == "FAMILY_UNDECLARED"
    assert "only an item citing an irr.weather/1 record" in err.message
    stored(run, **fields)
    assert "FAMILY_UNDECLARED" in violations(run)


def test_the_check_messages_are_one_line_each(run: RunDir) -> None:
    put(run, "notes/n.txt", b"text")
    stored(run, file="notes/n.txt")
    result, _ = check_board(load_board(run), run)
    [issue] = result.violations
    assert "\n" not in issue.message
    assert json.loads(json.dumps(issue.model_dump()))["code"] == "OBSERVED_NOT_PICTURE"


# --- Q9: a wide time or place claim warns WIDE_CLAIM -------------------------------------------


@pytest.mark.parametrize(
    ("kind", "value", "warned"),
    [
        ("time", {"start": "2024-01-01T00:00Z", "end": "2024-02-02T00:00Z"}, "C2 spans 32 days"),
        ("time", {"start": "2024-01-01T00:00Z", "end": "2024-02-01T00:00Z"}, None),
        ("place", {"lat": 39.47, "lon": -0.38, "radius_m": 50_001.0},
         "C2 spans a radius of 50.001 km"),
        ("place", {"lat": 39.47, "lon": -0.38, "radius_m": 50_000.0}, None),
        ("place", {"name": "Europe"}, None),
    ],
)  # fmt: skip
def test_a_wide_claim_warns_and_changes_no_verdict(
    run: RunDir, capsys: Any, kind: str, value: dict[str, Any], warned: str | None
) -> None:
    before, _ = check_board(load_board(run), run)
    code, _, err = cli(["claim", "add", "--run", str(run.path), "--kind", kind, "--text",
                        f"A {kind} claim.", "--value", json.dumps(value)], capsys)  # fmt: skip
    assert code == 0, err
    result, tags = check_board(load_board(run), run)
    wide = [i.message for i in result.warnings if i.code == "WIDE_CLAIM"]
    assert wide == ([f"{warned}; a verdict says little about it"] if warned else [])
    assert result.violations == before.violations == []
    report = derive_verdict(load_board(run), tags, result.predicate_errors, result.run_facts)
    assert report.verdict == "UNVERIFIED"
