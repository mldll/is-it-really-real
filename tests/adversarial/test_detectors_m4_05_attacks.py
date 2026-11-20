"""Adversarial tests for task M4-05: the production registration of `irr.detectors/1`
(`irr_common/gates/detectors.py`), the records `aigen.py --detector` writes, and the side files
under `aigen/plugin-input/` (picture copies `<sha8>.png`, manifest copies `manifest-<sha8>.json`).

Every test runs the real `intake.py` and `aigen.py --detector` with the fixture plugins of
`tests/fixtures/detectors/` and builds the board through the library API, as `board.py` does.
Each test is an attack on a rule of `docs/EVIDENCE-RULES.md`, named in its docstring: plugin
evidence above the detector cap or ln 5, deciding `AI_GENERATED`, supporting `H:authentic`,
cited as another kind, given another origin, split into several groups, or carrying a gate tag.
A passing test is an attack that failed ("holds"); a failing test is a hole.
"""

import hashlib
import json
import math
import shutil
from fractions import Fraction
from pathlib import Path
from typing import Any

import aigen
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import evaluate_gate_bytes
from irr_common.board_model import Evidence, GateTag
from irr_common.board_rules import (
    derive_verdict,
    group_keys,
    likelihood_ratios,
    score_targets,
)
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text
from tests.fixtures import detectors as plugins
from tests.test_aigen import cli, make_run, save_png, watermarked
from tests.watermark_encoder import seeded_picture

LN5 = math.log(5)
NAMES = ("alpha", "beta", "example-detector")
SUBJECT_GROUP = "schema:irr.aigen/1"
PAGE = "Residents said the flood photo was made by an image generator last week."
QUOTE = "made by an image generator"
MATCHED = "/result/pictures/0/watermarks/2"  # the sdxl check of the installed table


# --- runs ------------------------------------------------------------------------------------


def detector_args(*manifests: Path) -> list[str]:
    return [arg for path in manifests for arg in ("--detector", str(path))]


def run_plugins(run: RunDir, tmp_path: Path, capsys: Any, score: str = "0.99") -> None:
    manifests = [plugins.fixed_score(tmp_path / "p", n, "--score", score) for n in NAMES]
    code, _, err = cli(aigen.main, ["--run", str(run.path), *detector_args(*manifests)], capsys)
    assert code == 0, err


@pytest.fixture
def prun(tmp_path: Path, capsys: Any) -> RunDir:
    """A run of an unmarked picture with three plugins' results (score 0.99 each)."""
    subject = save_png(seeded_picture(3, 256, 192), tmp_path / "src" / "flood.png")
    run = make_run(tmp_path, subject, capsys)
    run_plugins(run, tmp_path, capsys)
    return run


@pytest.fixture
def wrun(tmp_path: Path, capsys: Any) -> RunDir:
    """A run of a watermarked picture (`WATERMARK_AI` on the sdxl check) with three plugins."""
    run = make_run(tmp_path, watermarked(tmp_path / "src" / "flood.png"), capsys)
    run_plugins(run, tmp_path, capsys)
    return run


def detectors_record(run: RunDir) -> str:
    [path] = sorted((run.path / "aigen").glob("detectors-*.json"))
    return run.relative(path)


def aigen_record(run: RunDir) -> str:
    [path] = sorted((run.path / "aigen").glob("aigen-*.json"))
    return run.relative(path)


def picture_copy(run: RunDir) -> str:
    [path] = sorted((run.path / "aigen" / "plugin-input").glob("*.png"))
    return run.relative(path)


def manifest_copies(run: RunDir) -> list[str]:
    paths = sorted((run.path / "aigen" / "plugin-input").glob("manifest-*.json"))
    return [run.relative(p) for p in paths]


def subject_file(run: RunDir) -> str:
    return load_board(run).subject.files[0].path


def copy_to(run: RunDir, source: str, rel: str, *, prefix: bytes = b"") -> str:
    target = run.path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(prefix + (run.path / source).read_bytes())
    return rel


def pointer(j: int, i: int = 0) -> str:
    return f"/result/pictures/{i}/detectors/{j}"


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "H:ai_generated", "direction": "supports", "kind": "detector",
        "strength": 3.0, "family": "ai-detector:alpha", "why": "The plugin's score.",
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
    with pytest.raises(BadInputError) as exc:
        add(run, **fields)
    assert load_board(run).evidence == before
    return exc.value


def checked(run: RunDir) -> Any:
    board = load_board(run)
    result, tags = check_board(board, run)
    violations = [i for i in result.issues if i.level == "violation"]
    assert not violations, violations
    return derive_verdict(board, tags), tags


def ai_score(run: RunDir) -> float:
    return score_targets(load_board(run))["H:ai_generated"].score


def ai_ratio(run: RunDir) -> Fraction:
    return likelihood_ratios(load_board(run))["H:ai_generated"]


# --- one group, one origin -------------------------------------------------------------------


def test_holds_every_plugin_and_pointer_of_the_record_is_one_group(prun: RunDir) -> None:
    """Holds (section 5, I3; ADR-0021 section 2: `irr.detectors/1` declares `subject` in the
    `irr.aigen/1` group): three plugins at their own pointers, again at strength 1.5, and at a
    label string inside a result form one group (`subject`, `schema:irr.aigen/1`) and count
    ln 3 once. Another plugin's pointer, `/result/subject` and no pointer are refused since
    M6-06 (`DETECTOR_MISMATCH`, ADR-0028 Q4)."""
    record = detectors_record(prun)
    for j, name in enumerate(NAMES):
        add(prun, file=record, pointer=pointer(j), family=f"ai-detector:{name}")
    add(prun, file=record, pointer=pointer(1), family="ai-detector:beta", strength=1.5)
    add(prun, file=record, pointer=pointer(1) + "/label/text", family="ai-detector:beta")
    for ptr, family in ((pointer(0), "ai-detector:beta"), ("/result/subject", "ai-detector:other"),
                        (None, "ai-detector:gamma")):  # fmt: skip
        err = refused(prun, file=record, pointer=ptr, family=family)
        assert getattr(err, "violation", None) == "DETECTOR_MISMATCH", err.message
    board = load_board(prun)
    assert {e.origin for e in board.evidence} == {"subject"}
    keys = set(group_keys(board).values())
    assert keys == {("H:ai_generated", "supports", "subject", SUBJECT_GROUP)}
    assert ai_ratio(prun) == Fraction(3)
    verdict, tags = checked(prun)
    assert verdict.verdict == "UNVERIFIED"
    assert all(not t for t in tags.values())


@pytest.mark.slow
@pytest.mark.parametrize(
    ("rel", "prefix"),
    [
        ("notes/copy.json", b""),
        ("notes/copy.txt", b""),
        ("notes/bom.json", b"\xef\xbb\xbf"),
        ("notes/spaced.json", b"  \n"),
        ("aigen/plugin-input/record.json", b""),
    ],
)
def test_holds_a_copy_of_the_record_keeps_origin_subject_and_its_group(
    prun: RunDir, rel: str, prefix: bytes
) -> None:
    """Holds (section 5, declared origins; section 3 `cited_schema`: an envelope under any file
    name, with or without a BOM): a copy of the record anywhere in the run is still
    `irr.detectors/1`, so a typed outside origin is refused (`ORIGIN_MISMATCH`) and the item
    joins the record's group: no second group, still ln 3."""
    record = detectors_record(prun)
    add(prun, file=record, pointer=pointer(0))
    copy = copy_to(prun, record, rel, prefix=prefix)
    ptr = pointer(1) if rel.endswith(".json") and not prefix.startswith(b"\xef") else None
    for origin in ("domain:example.org", "service:alpha", "agent", "account:x/alpha"):
        err = refused(prun, file=copy, pointer=ptr, family="ai-detector:beta",
                      origin=origin)  # fmt: skip
        assert getattr(err, "violation", None) == "ORIGIN_MISMATCH", err.message
    if ptr is None:  # M6-06 (ADR-0028 Q4): a detector item names one plugin result
        err = refused(prun, file=copy, pointer=ptr, family="ai-detector:beta")
        assert getattr(err, "violation", None) == "DETECTOR_MISMATCH", err.message
        return
    item = add(prun, file=copy, pointer=ptr, family="ai-detector:beta")
    assert (item.origin, item.cited_schema) == ("subject", "irr.detectors/1")
    assert len(set(group_keys(load_board(prun)).values())) == 1
    assert ai_ratio(prun) == Fraction(3)


def test_holds_a_hand_written_record_still_takes_origin_subject(prun: RunDir) -> None:
    """Holds (section 5: "an item of any kind citing an envelope of such a schema must carry
    that origin"): an `irr.detectors/1` envelope edited by hand (another run ID, a score of 1.0,
    not in the ledger) cannot take an outside origin either."""
    doc = json.loads((prun.path / detectors_record(prun)).read_text("utf-8"))
    doc["run_id"] = "20250101T000000Z-ffffffff"
    doc["result"]["pictures"][0]["detectors"][0]["score"] = 1.0
    path = prun.path / "notes" / "forged.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    err = refused(prun, file="notes/forged.json", pointer=pointer(0), origin="domain:example.org")
    assert getattr(err, "violation", None) == "ORIGIN_MISMATCH"
    item = add(prun, file="notes/forged.json", pointer=pointer(0))
    assert item.origin == "subject"
    assert group_keys(load_board(prun))[item.id][3] == SUBJECT_GROUP


@pytest.mark.parametrize("which", ["picture", "manifest"])
def test_holds_a_plugin_input_side_file_takes_origin_subject_and_the_aigen_group(
    prun: RunDir, which: str
) -> None:
    """Holds (section 5, derived-origin step 4, I14): a `detector` item citing the picture copy
    or a manifest copy under `aigen/plugin-input/` takes origin `subject` (a typed one is
    `ORIGIN_MISMATCH`) and counts in the `irr.aigen/1` group, with the record's items."""
    side = picture_copy(prun) if which == "picture" else manifest_copies(prun)[0]
    add(prun, file=detectors_record(prun), pointer=pointer(0))
    for origin in ("domain:example.org", "agent", "service:alpha"):
        err = refused(prun, file=side, family="ai-detector:beta", origin=origin)
        assert getattr(err, "violation", None) == "ORIGIN_MISMATCH"
    item = add(prun, file=side, family="ai-detector:beta")
    assert (item.origin, item.cited_schema) == ("subject", None)
    assert len(set(group_keys(load_board(prun)).values())) == 1
    assert ai_ratio(prun) == Fraction(3)


# --- the detector cap ------------------------------------------------------------------------


def test_holds_every_citation_of_the_plugins_stays_under_ln5(prun: RunDir) -> None:
    """Holds (section 4: the detector items of one target sum to at most ln 5; I2): the plugins'
    readings cited through the record, the picture copy, the manifest copies, the subject file
    (`irr.intake/1` group), and copies of the picture copy outside `aigen/plugin-input/` under
    six invented outside origins and families, never exceed ln 5 on `H:ai_generated`, give no
    tag, pass `check` and never give `AI_GENERATED` or any status but `UNKNOWN`."""
    record = detectors_record(prun)
    for j, name in enumerate(NAMES):
        add(prun, file=record, pointer=pointer(j), family=f"ai-detector:{name}", strength=99.0)
    add(prun, file=picture_copy(prun), family="ai-detector:alpha")
    for rel in manifest_copies(prun):
        add(prun, file=rel, family="ai-detector:beta")
    add(prun, file=subject_file(prun), family="ai-detector:alpha")
    origins = ["domain:a.example.org", "domain:b.example.org", "service:alpha", "service:beta",
               "account:x/alpha", "domain:c.example.org"]  # fmt: skip
    for n, origin in enumerate(origins):
        copy = copy_to(prun, picture_copy(prun), f"notes/copy-{n}.png")
        add(prun, file=copy, family=f"ai-detector:{NAMES[n % 3]}", origin=origin)
    board = load_board(prun)
    assert len(set(group_keys(board).values())) >= 8
    assert ai_ratio(prun) <= 5
    assert ai_score(prun) <= LN5 + 1e-12
    verdict, tags = checked(prun)
    assert all(not t for t in tags.values())
    assert verdict.verdict == "UNVERIFIED"
    assert verdict.integrity == "UNKNOWN"
    assert verdict.confidence == "none"


def test_holds_strength_above_the_cap_is_clamped_on_plugin_items(prun: RunDir) -> None:
    """Holds (section 4, I8): a plugin item asks for 1e300 and is clamped to 3; NaN, infinity,
    0.5 and -3 are refused."""
    item = add(prun, file=detectors_record(prun), pointer=pointer(0), strength=1e300)
    assert item.strength == 3.0
    for bad in (math.nan, math.inf, -math.inf, 0.5, -3.0, 0.0):
        refused(prun, file=detectors_record(prun), pointer=pointer(1), strength=bad)


# --- other kinds, other targets --------------------------------------------------------------


@pytest.mark.parametrize("kind", ["computed", "read", "observed", "inferred"])
@pytest.mark.parametrize("rel", [None, "notes/copy.json", "notes/copy.txt"])
def test_holds_the_record_and_its_copies_are_detector_only(
    prun: RunDir, kind: str, rel: str | None
) -> None:
    """Holds (section 5, detector-only schemas; I13, I16): the record, or a copy of it as `.json`
    or `.txt`, cited by `computed` (any family, strength 20), `read` (a quote of a label or
    name), `observed` or `inferred` is refused, so nothing of a plugin escapes the detector
    cap or becomes a gate item."""
    record = detectors_record(prun)
    file = record if rel is None else copy_to(prun, record, rel)
    base: dict[str, Any] = {"kind": kind, "file": file, "strength": 20.0, "origin": None}
    variants: list[dict[str, Any]] = []
    if kind == "computed":
        variants = [{"family": f, "pointer": pointer(0)}
                    for f in ("watermark", "metadata", "c2pa", "ai-detector:alpha")]  # fmt: skip
    elif kind == "read":
        variants = [{"family": None, "quote": q, "origin": o}
                    for q in ("likely-ai", "example-detector", "fixed-1.0")
                    for o in (None, "domain:example.org")]  # fmt: skip
    else:
        variants = [{"family": None, "pointer": pointer(0), "target": t}
                    for t in ("H:ai_generated", "H:authentic")]  # fmt: skip
    for fields in variants:
        refused(prun, **{**base, **fields})


@pytest.mark.parametrize("which", ["picture", "manifest"])
@pytest.mark.parametrize("kind", ["computed", "read"])
def test_holds_plugin_input_side_files_are_never_gate_items(
    prun: RunDir, which: str, kind: str
) -> None:
    """Holds (section 4: `computed` needs a traced output, `read` a fetched `.txt` or an allowed
    recorded output; 8.0): neither the picture copy nor a manifest copy (not envelopes, not in
    the ledger) can be cited as `computed` or `read`."""
    side = picture_copy(prun) if which == "picture" else manifest_copies(prun)[0]
    fields: dict[str, Any] = {"kind": kind, "file": side, "strength": 10.0}
    if kind == "computed":
        for family in ("watermark", "c2pa", "metadata"):
            refused(prun, **fields, family=family)
    else:
        for origin in (None, "domain:example.org"):
            refused(prun, **fields, family=None, quote="example-detector", origin=origin)


@pytest.mark.parametrize("which", ["record", "picture", "manifest", "subject"])
@pytest.mark.parametrize(
    ("target", "direction"),
    [
        ("H:authentic", "supports"),
        ("H:authentic", "contradicts"),
        ("H:ai_generated", "contradicts"),
        ("H:manipulated", "supports"),
        ("C1", "supports"),
        ("C1", "contradicts"),
    ],
)
def test_holds_plugin_output_only_supports_ai_generated(
    prun: RunDir, which: str, target: str, direction: str
) -> None:
    """Holds (section 4, detector targets; I17): plugin output, by its family on any file or by
    the record or a plugin-input side file under any family, cannot support `H:authentic`,
    contradict `H:ai_generated`, or count for `H:manipulated` or a claim (`DETECTOR_TARGET`)."""
    files = {
        "record": (detectors_record(prun), pointer(0)),
        "picture": (picture_copy(prun), None),
        "manifest": (manifest_copies(prun)[0], None),
        "subject": (subject_file(prun), None),
    }
    file, ptr = files[which]
    families = ["ai-detector:alpha"]
    if which in ("picture", "manifest"):
        families += ["metadata", "c2pa", "exif", "match", "plugin"]
    for family in families:
        if which == "record" and family != "ai-detector:alpha":
            continue
        refused(prun, file=file, pointer=ptr, family=family, target=target, direction=direction)


# --- deciding AI_GENERATED -------------------------------------------------------------------


def test_holds_plugins_cannot_corroborate_a_watermark(wrun: RunDir) -> None:
    """Holds (8.1 step 2, I2, I11, I15): with `WATERMARK_AI` on a `computed` item, plugin items
    on the record, the side files and copies under six outside origins add at most ln 5 but
    never corroborate it (detector items are not gate items), so no `AI_GENERATED`; one fetched
    page of an outside origin does (control)."""
    watermark = add(wrun, kind="computed", family="watermark", strength=20.0, origin=None,
                    file=aigen_record(wrun), pointer=MATCHED)  # fmt: skip
    assert GateTag.WATERMARK_AI in watermark.gate_tags
    record = detectors_record(wrun)
    for j, name in enumerate(NAMES):
        add(wrun, file=record, pointer=pointer(j), family=f"ai-detector:{name}")
    add(wrun, file=picture_copy(wrun), family="ai-detector:alpha")
    for n, origin in enumerate(
        [
            "domain:a.example.org",
            "domain:b.example.org",
            "service:alpha",
            "service:beta",
            "account:x/a",
            "domain:news.example.org",
        ]
    ):
        copy = copy_to(wrun, picture_copy(wrun), f"notes/copy-{n}.png")
        add(wrun, file=copy, family=f"ai-detector:{NAMES[n % 3]}", origin=origin)
    verdict, _ = checked(wrun)
    assert verdict.verdict == "UNVERIFIED"
    assert verdict.integrity == "UNKNOWN"
    add(wrun, kind="read", family=None, origin=None, quote=QUOTE, strength=10.0,
        file=record_fetched_text(wrun, "https://news.example.org/p", PAGE))  # fmt: skip
    verdict, _ = checked(wrun)
    assert verdict.verdict == "AI_GENERATED"


def test_holds_plugins_cannot_lift_a_weak_corroborated_watermark_past_ln5(wrun: RunDir) -> None:
    """Holds (section 4 detector cap, section 6): a watermark item of strength 1.5 and an
    outside page of strength 1.2 (ratio 1.8) plus every plugin citation reach at most
    1.8 x 5 = 9 < 10, so no `AI_GENERATED`; the plugin items count only up to ln 5."""
    add(wrun, kind="computed", family="watermark", strength=1.5, origin=None,
        file=aigen_record(wrun), pointer=MATCHED)  # fmt: skip
    add(wrun, kind="read", family=None, origin=None, quote=QUOTE, strength=1.2,
        file=record_fetched_text(wrun, "https://news.example.org/p", PAGE))  # fmt: skip
    record = detectors_record(wrun)
    for j, name in enumerate(NAMES):
        add(wrun, file=record, pointer=pointer(j), family=f"ai-detector:{name}")
    add(wrun, file=subject_file(wrun), family="ai-detector:alpha")
    for n in range(4):
        copy = copy_to(wrun, picture_copy(wrun), f"notes/copy-{n}.png")
        add(wrun, file=copy, family="ai-detector:alpha", origin=f"domain:d{n}.example.org")
    ratio = ai_ratio(wrun)
    base = Fraction(1.5) * Fraction(1.2)
    assert base < ratio <= base * 5
    assert ratio < 10
    verdict, _ = checked(wrun)
    assert verdict.verdict != "AI_GENERATED"


def test_holds_plugin_and_watermark_items_share_one_group_whatever_the_order(
    tmp_path: Path, capsys: Any
) -> None:
    """Holds (section 5: `irr.detectors/1` counts in the `irr.aigen/1` group; I3, I4): an
    unmatched watermark check cited as `computed` at 2 and a plugin item at 3 are one group:
    ln 3, not ln 2 + ln 3, in either order of adding."""
    ratios = []
    for order in ("watermark-first", "plugin-first"):
        subject = save_png(seeded_picture(3, 256, 192), tmp_path / order / "src" / "flood.png")
        run = make_run(tmp_path / order, subject, capsys)
        run_plugins(run, tmp_path / order, capsys)
        steps: list[dict[str, Any]] = [
            {"kind": "computed", "family": "watermark", "strength": 2.0, "origin": None,
             "file": aigen_record(run), "pointer": "/result/pictures/0/watermarks/0"},
            {"file": detectors_record(run), "pointer": pointer(0)},
        ]  # fmt: skip
        if order == "plugin-first":
            steps.reverse()
        for fields in steps:
            add(run, **fields)
        assert len(set(group_keys(load_board(run)).values())) == 1
        ratios.append(ai_ratio(run))
    assert ratios == [Fraction(3), Fraction(3)]


# --- tags and check --------------------------------------------------------------------------


def test_holds_no_item_citing_the_record_carries_a_tag(prun: RunDir) -> None:
    """Holds (section 7, ADR-0021 section 7: `irr.detectors/1` registers no predicate; I9):
    a plugin item at every pointer gives no tag, no warning and no note, also for the whole
    record and pointers outside `/result`."""
    record = detectors_record(prun)
    data = (prun.path / record).read_bytes()
    board = load_board(prun)
    for ptr in (None, "/result", "/params", "/inputs/0"):  # no result: DETECTOR_MISMATCH (Q4)
        assert getattr(refused(prun, file=record, pointer=ptr), "violation", None) == (
            "DETECTOR_MISMATCH"
        )
    for ptr, name in ((pointer(0), NAMES[0]), (pointer(2), NAMES[2])):
        item = add(prun, file=record, pointer=ptr, family=f"ai-detector:{name}")
        assert item.gate_tags == []
        evaluation = evaluate_gate_bytes(data, item, board, prun)
        assert (evaluation.tags, evaluation.warnings, evaluation.notes) == (frozenset(), (), ())


@pytest.mark.parametrize("which", ["record", "picture", "manifest"])
def test_holds_a_changed_plugin_file_fails_check(prun: RunDir, which: str) -> None:
    """Holds (I5): after a plugin item is added, editing the record, the picture copy or the
    manifest copy it cites makes `check` report a violation."""
    files = {
        "record": (detectors_record(prun), pointer(0)),
        "picture": (picture_copy(prun), None),
        "manifest": (manifest_copies(prun)[0], None),
    }
    file, ptr = files[which]
    add(prun, file=file, pointer=ptr)
    path = prun.path / file
    path.write_bytes(path.read_bytes() + b" ")
    result, _ = check_board(load_board(prun), prun)
    assert [i for i in result.issues if i.level == "violation"]


def test_holds_a_rerun_with_a_lower_score_fails_check(
    tmp_path: Path, prun: RunDir, capsys: Any
) -> None:
    """Holds (I5): `aigen.py --detector` replaces `aigen/detectors-<sha8>.json`; an item added
    on the old record fails `check` after a re-run, so a stale high score cannot stand."""
    add(prun, file=detectors_record(prun), pointer=pointer(0))
    before = hashlib.sha256((prun.path / detectors_record(prun)).read_bytes()).hexdigest()
    shutil.rmtree(tmp_path / "p")
    run_plugins(prun, tmp_path, capsys, score="0.01")
    after = hashlib.sha256((prun.path / detectors_record(prun)).read_bytes()).hexdigest()
    assert before != after
    result, _ = check_board(load_board(prun), prun)
    assert [i for i in result.issues if i.level == "violation"]


# --- hand-edited boards ----------------------------------------------------------------------


def violations(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.issues:
        if issue.level == "violation":
            found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


def stored_item(run: RunDir, rel: str, **fields: Any) -> None:
    """Append an item to board.json by hand, past the checks of `add_evidence`."""
    current = load_board(run)
    values: dict[str, Any] = {
        "id": f"E{len(current.evidence) + 1}", "target": "H:ai_generated",
        "direction": "supports", "kind": "detector", "strength": 3.0, "file": rel,
        "file_sha256": hashlib.sha256((run.path / rel).read_bytes()).hexdigest(),
        "origin": "subject", "family": "ai-detector:alpha", "why": "x",
        "cited_schema": "irr.detectors/1" if rel.startswith("aigen/detectors-") else None,
        "pointer": pointer(0) if rel.startswith("aigen/detectors-") else None,
    }  # fmt: skip
    values.update(fields)
    item = Evidence.model_validate(values)
    updated = current.model_copy(update={"evidence": [*current.evidence, item]})
    save_board(run, updated, expected_revision=current.revision)


@pytest.mark.parametrize(
    ("which", "fields", "code"),
    [
        ("record", {"origin": "domain:example.org"}, "ORIGIN_MISMATCH"),
        ("record", {"target": "H:authentic"}, "DETECTOR_TARGET"),
        ("record", {"direction": "contradicts"}, "DETECTOR_TARGET"),
        ("record", {"kind": "observed", "family": None, "origin": "agent"}, "DETECTOR_ONLY"),
        ("record", {"kind": "inferred", "family": None, "origin": "agent", "strength": 2.0},
         "DETECTOR_ONLY"),
        ("record", {"kind": "computed", "family": "watermark", "strength": 20.0},
         "DETECTOR_ONLY"),
        ("record", {"kind": "detector", "family": "ela", "target": "H:manipulated"},
         "FAMILY_UNDECLARED"),
        ("record", {"cited_schema": None, "origin": "domain:example.org"}, "SCHEMA_CHANGED"),
        ("picture", {"origin": "domain:example.org"}, "ORIGIN_MISMATCH"),
        ("picture", {"target": "H:authentic", "family": "metadata"}, "DETECTOR_TARGET"),
        ("manifest", {"origin": "service:alpha"}, "ORIGIN_MISMATCH"),
        ("manifest", {"target": "H:authentic"}, "DETECTOR_TARGET"),
    ],
)  # fmt: skip
def test_holds_check_reports_a_hand_written_plugin_item(
    prun: RunDir, which: str, fields: dict[str, Any], code: str
) -> None:
    """Holds (section 9: `ORIGIN_MISMATCH`, `DETECTOR_TARGET`, `DETECTOR_ONLY`,
    `FAMILY_UNDECLARED`, `SCHEMA_CHANGED`): an item `add` refuses, written into `board.json` by
    hand, is a `check` violation, so `verdict` refuses the board."""
    file = {"record": detectors_record(prun), "picture": picture_copy(prun),
            "manifest": manifest_copies(prun)[0]}[which]  # fmt: skip
    stored_item(prun, file, **fields)
    assert code in violations(prun), violations(prun)


# --- video ------------------------------------------------------------------------------------


@pytest.mark.slow
def test_holds_plugins_on_every_keyframe_stay_under_ln5(
    tmp_path: Path, capsys: Any, media: Any
) -> None:
    """Holds (section 4 detector cap, section 5 groups): for a video, plugin items on each
    keyframe's result, each keyframe file (`intake/keyframes/`, the `irr.intake/1` group), each
    picture copy and the subject file are two groups of origin `subject` at most, and all
    detector items together stay at or under ln 5; no `AI_GENERATED`."""
    if media.video is None:
        pytest.skip("ffmpeg is not installed")
    run = make_run(tmp_path, media.video, capsys)
    run_plugins(run, tmp_path, capsys)
    record = detectors_record(run)
    doc = json.loads((run.path / record).read_text("utf-8"))
    for i, picture in enumerate(doc["result"]["pictures"]):
        for j, name in enumerate(NAMES):
            add(run, file=record, pointer=pointer(j, i), family=f"ai-detector:{name}")
        add(run, file=picture["path"], family="ai-detector:alpha")
        add(run, file=picture["detectors"][0]["input"]["path"], family="ai-detector:beta")
    add(run, file=subject_file(run), family="ai-detector:alpha")
    board = load_board(run)
    labels = {key[2:] for key in group_keys(board).values()}
    assert labels == {("subject", SUBJECT_GROUP), ("subject", "schema:irr.intake/1")}
    assert ai_ratio(run) <= 5
    verdict, _ = checked(run)
    assert verdict.verdict == "UNVERIFIED"
