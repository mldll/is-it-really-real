"""Adversarial tests for task M2-07: the `irr.intake/1` gate predicate (ADR-0013 sections 1-5,
EVIDENCE-RULES section 7, `irr_common/gates/intake.py`).

Each test attacks one rule of the predicate; its docstring names the rule. A failing test is
an attack the rules forbid but the code allows. A strict `xfail` is one the rules as written
allow but that looks wrong; its reason names it as an `[ARCH]` question for the maintainer.
Tests marked "Holds." document attacks that were tried and failed.

Real-file tests sign the camera fixture with a generated CA (`tests/fixtures/c2pa_fixtures.py`),
make that CA trusted through the one anchor loader (`c2pa_trust.load_trust_anchors`), run
`intake.py` and the board in-process, as an agent would. Record-level tests reuse the builders
of `tests/test_gates_intake.py`.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_gates import GateTag, evaluate_gate_bytes
from irr_common.board_model import Board, PlaceValue, Subject, TimeValue, add_claim
from irr_common.board_store import load_board, save_board
from irr_common.c2pa_read import c2pa_settings
from irr_common.envelope import UntrustedText
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.fixtures.c2pa_fixtures import CAPTURE, SigningCa, actions, make_ca, sign
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import (
    AI,
    RUN_ID,
    SCHEMA,
    SUBJECT,
    SUBJECT_BYTES,
    WHEN_INSIDE,
    act,
    add_item,
    capture_store,
    cli,
    declaration,
    evidence_for,
    init_run,
    manifest,
    ok,
    record,
    result,
    run_intake,
    store,
    table_board,
    tags,
    trust,
    verdict,
)

C = GateTag
ST = "http://cv.iptc.org/newscodes/digitalsourcetype/"
COMPOSITE = ST + "compositeWithTrainedAlgorithmicMedia"
CLAIM_12_TO_13 = json.dumps({"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"})


# --- Helpers ------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ca() -> SigningCa:
    """The CA the real-file tests make trusted (`trust`)."""
    return make_ca("IRR Gate Attack Root")


@pytest.fixture(scope="module")
def table_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    """The table board of `tests/test_gates_intake.py` (C1 time, C2 place, ...) in a run."""
    path = tmp_path_factory.mktemp("gate-attacks") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    save_board(run, table_board(), expected_revision=0)
    return run


@pytest.fixture(scope="module")
def other_ca() -> SigningCa:
    """A CA that is never trusted (a self-made signer)."""
    return make_ca("IRR Attacker Root")


def signed_run(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
    assertions: Sequence[Mapping[str, Any]],
    claims: Sequence[tuple[str, str]],
    *,
    source: Path | None = None,
    ingredients: Sequence[tuple[Mapping[str, Any], Path]] = (),
    settings: Mapping[str, Any] | None = None,
) -> RunDir:
    """Sign `source` (the camera fixture) with `ca`, start a run on it with `claims`, trust
    `ca` and run intake: the run holds `intake/intake.json`, a traced output."""
    signed_file = sign(
        source or media.camera,
        tmp_path / "subject.jpg",
        ca,
        assertions,
        ingredients=ingredients,
        settings=settings,
    )
    run = init_run(tmp_path, capsys, signed_file, claims)
    trust(monkeypatch, ca)
    run_intake(run, capsys)
    return run


def stored_tags(run: RunDir, index: int = -1) -> list[GateTag]:
    return list(load_board(run).evidence[index].gate_tags)


def authentic_attempt(run: RunDir, capsys: pytest.CaptureFixture[str], **kw: Any) -> str:
    """Cite the subject's intake record for `H:authentic` and for the time claim C1 (computed,
    strength 20 each), as the M2-07 end-to-end test does, and return the verdict."""
    add_item(run, capsys, "H:authentic", **kw)
    add_item(run, capsys, "C1", **kw)
    report = verdict(run, capsys)
    return str(report["verdict"])


# --- Claim-value match of C2PA_CAPTURE (failing: the code breaks the written rule) ------------


def test_signed_time_900_ns_after_the_claimed_end_does_not_match(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
) -> None:
    """EVIDENCE-RULES 7, claim-value match: every signed capture time "lies in [start, end]";
    ADR-0013 section 4: "No tolerance: the claim's interval states the imprecision".

    Attack: a trusted capture whose `c2pa.created` action is signed with
    `when = 2024-05-17T13:00:00.000000900Z` (RFC 3339 allows 1-9 fraction digits; intake keeps
    all nine). The claim is `[12:00Z, 13:00Z]`. `datetime.fromisoformat` truncates the fraction
    to microseconds, so the time compares as 13:00:00.000000 and lies "inside": `C1` gets
    `C2PA_CAPTURE` and the verdict is `AUTHENTIC`, although the signed time is after the end.
    Low severity (below one microsecond), but the rule has no tolerance.
    """
    when = "2024-05-17T13:00:00.000000900Z"
    created = {"action": "c2pa.created", "digitalSourceType": CAPTURE, "when": when}
    run = signed_run(
        media, tmp_path, capsys, monkeypatch, ca, [actions(created)], [("time", CLAIM_12_TO_13)]
    )
    add_item(run, capsys, "C1")
    assert C.C2PA_CAPTURE not in stored_tags(run)


def test_signed_time_with_an_offset_of_75_minutes_is_not_a_time_with_a_zone(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
) -> None:
    """EVIDENCE-RULES 7, claim-value match: only signed times "that carry a zone" count, and
    M2-07 (interface): values that do not parse are ignored; `irr_common.untrusted.ISO_TIME_RE`:
    "A time must carry its zone (RFC 3339)", whose offset minutes are 00-59.

    Attack: a trusted capture signed with `when = 2024-05-17T12:30:00+12:75`. The SDK keeps it
    and intake records it unchanged (it passes `ISO_TIME_RE`). `datetime.fromisoformat`
    accepts 75 minutes and reads the offset as +13:15, so the time compares as
    2024-05-16T23:15Z and matches a claim `[2024-05-16T23:00Z, 23:30Z]`: `C2PA_CAPTURE` on
    `C1` and `AUTHENTIC` from a time whose zone does not exist. It should be ignored (no
    signed time with a zone remains, so no tag).
    """
    created = {"action": "c2pa.created", "digitalSourceType": CAPTURE,
               "when": "2024-05-17T12:30:00+12:75"}  # fmt: skip
    claim = json.dumps({"start": "2024-05-16T23:00Z", "end": "2024-05-16T23:30Z"})
    run = signed_run(
        media, tmp_path, capsys, monkeypatch, ca, [actions(created)], [("time", claim)]
    )
    add_item(run, capsys, "C1")
    assert C.C2PA_CAPTURE not in stored_tags(run)


# --- [ARCH] questions: C2PA_CAPTURE conditions ---------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-058, EVIDENCE-RULES 7, ADR-0013 section 2): the "
    "source-type sets are compared as exact URIs, so a trusted capture that records a generative "
    "edit as `https://cv.iptc.org/.../compositeWithTrainedAlgorithmicMedia` (or with a trailing "
    "slash) keeps C2PA_CAPTURE and reaches AUTHENTIC. The SDK and intake keep such URIs "
    "(Trusted, dropped 0). Decide whether source types are normalised (scheme, trailing slash, "
    "case of the host) or whether an unknown source type in a store blocks C2PA_CAPTURE",
)
@pytest.mark.parametrize(
    "edit_type",
    [
        "https://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia",
        COMPOSITE + "/",
    ],
    ids=["https", "trailing-slash"],
)
def test_capture_with_a_generative_edit_in_another_spelling_is_not_authentic(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
    edit_type: str,
) -> None:
    """EVIDENCE-RULES 7: `C2PA_CAPTURE` needs "no AI-involved source type in any action of any
    manifest of the store"; a generative edit "blocks `C2PA_CAPTURE`".

    Attack: the trusted capture's own manifest also records `c2pa.edited` with the composite
    AI type spelled with `https` or a trailing slash. The predicate does not recognise it, so
    the file is `AUTHENTIC` with its generative edit in plain sight.
    """
    created = {"action": "c2pa.created", "digitalSourceType": CAPTURE,
               "when": "2024-05-17T12:30:00Z"}  # fmt: skip
    edited = {"action": "c2pa.edited", "digitalSourceType": edit_type}
    run = signed_run(
        media, tmp_path, capsys, monkeypatch, ca, [actions(created, edited)],
        [("time", CLAIM_12_TO_13)],
    )  # fmt: skip
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-059, ADR-0013 section 2): only AI-involved "
    "source "
    "types block C2PA_CAPTURE, so a trusted capture whose manifest records an edit declared "
    "`compositeSynthetic` (synthetic elements composited in) or `algorithmicMedia` gets "
    "AUTHENTIC. Decide whether any non-capture source type on an action of the store blocks "
    "the capture tag, or which ones (compositeSynthetic, algorithmicMedia, digitalCreation, "
    "composite, screenCapture, virtualRecording)",
)
@pytest.mark.parametrize("edit_type", [ST + "compositeSynthetic", ST + "algorithmicMedia"])
def test_capture_with_a_declared_synthetic_edit_is_not_authentic(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
    edit_type: str,
) -> None:
    """EVIDENCE-RULES 8.1 step 4 (`AUTHENTIC_CAPTURE` from `C2PA_CAPTURE`), ADR-0013 section 2.

    Attack: the trusted capture's own manifest says that synthetic content was composited in
    (`c2pa.edited` with `compositeSynthetic` or `algorithmicMedia`). Neither is AI-involved,
    so `C2PA_CAPTURE` stands and the verdict is `AUTHENTIC`.
    """
    created = {"action": "c2pa.created", "digitalSourceType": CAPTURE,
               "when": "2024-05-17T12:30:00Z"}  # fmt: skip
    edited = {"action": "c2pa.edited", "digitalSourceType": edit_type}
    run = signed_run(
        media, tmp_path, capsys, monkeypatch, ca, [actions(created, edited)],
        [("time", CLAIM_12_TO_13)],
    )  # fmt: skip
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-060, EVIDENCE-RULES 7, ADR-0013 section 2): "
    "C2PA_AI needs every link of the provenance chain valid, C2PA_CAPTURE needs nothing of the "
    "chain or the parts. A trusted capture manifest that names a parentOf ingredient (an "
    "earlier version: not a fresh capture) whose own manifest fails validation (self-signed), "
    "or that places a self-signed componentOf part, gets C2PA_CAPTURE and AUTHENTIC. Decide "
    "whether C2PA_CAPTURE needs an active manifest without a parentOf ingredient, and whether "
    "failure codes on any manifest of the store, or placed parts, block it",
)
@pytest.mark.parametrize("relationship", ["parentOf", "componentOf"])
def test_capture_listing_a_self_signed_parent_or_part_is_not_authentic(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
    other_ca: SigningCa,
    relationship: str,
) -> None:
    """EVIDENCE-RULES 7 (`C2PA_CAPTURE`: "a `Trusted` manifest store whose active manifest has a
    `c2pa.created` action with a capture source type"), ADR-0013 section 2 ("a real photo ...
    that lists an ingredient whose own manifest fails validation (for example a self-signed
    one), does not [get `C2PA_AI`]").

    Attack: the self-signed ingredient declares `digitalCreation` (not AI-involved). The
    trusted camera manifest records `c2pa.created` + `digitalCapture` and lists the ingredient
    as `parentOf` (the SDK accepts a created action with a parent) or places it as
    `componentOf`. The store reads `Trusted`; the ingredient carries
    `signingCredential.untrusted`. `C2PA_CAPTURE` stands and the verdict is `AUTHENTIC`.
    """
    part = sign(
        media.camera,
        tmp_path / "part.jpg",
        other_ca,
        [actions({"action": "c2pa.created", "digitalSourceType": ST + "digitalCreation"})],
    )
    created = {"action": "c2pa.created", "digitalSourceType": CAPTURE,
               "when": "2024-05-17T12:30:00Z"}  # fmt: skip
    entries: list[dict[str, Any]] = [created]
    if relationship == "componentOf":
        entries.append({"action": "c2pa.placed", "parameters": {"ingredientIds": ["part"]}})
    ingredient = {"title": "part.jpg", "relationship": relationship, "label": "part"}
    run = signed_run(
        media, tmp_path, capsys, monkeypatch, ca, [actions(*entries)],
        [("time", CLAIM_12_TO_13)], source=part if relationship == "parentOf" else None,
        ingredients=[(ingredient, part)],
    )  # fmt: skip
    doc = json.loads((run.path / "intake" / "intake.json").read_text(encoding="utf-8"))
    c2pa = doc["result"]["files"][0]["c2pa"]
    assert c2pa["validation_state"] == "Trusted"
    assert c2pa["ingredients"][0]["failure_codes"] == ["signingCredential.untrusted"]
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-061, EVIDENCE-RULES 7, ADR-0013 section 4): the "
    "signed EXIF assertion can carry DateTimeOriginal with its own zone and an "
    "OffsetTimeOriginal that disagrees; the predicate uses the value's own zone and ignores "
    "the offset field. Decide which zone is the signed one, or whether a disagreement gives "
    "no C2PA_CAPTURE for a time claim",
)
def test_signed_exif_time_whose_offset_field_disagrees_does_not_match(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
) -> None:
    """EVIDENCE-RULES 7: the signed capture times include "the EXIF assertion's
    `DateTimeOriginal` with `OffsetTimeOriginal`".

    Attack: the trusted capture's EXIF assertion signs `DateTimeOriginal =
    2024-05-17T12:30:00Z` and `OffsetTimeOriginal = +09:00`. Read with the offset field, the
    local time 12:30 is 03:30Z, outside `[12:00Z, 13:00Z]`; the predicate reads 12:30Z only and
    tags `C1` with `C2PA_CAPTURE`.
    """
    exif = {
        "@context": {"exif": "http://ns.adobe.com/exif/1.0/"},
        "exif:DateTimeOriginal": "2024-05-17T12:30:00Z",
        "exif:OffsetTimeOriginal": "+09:00",
    }
    run = signed_run(
        media, tmp_path, capsys, monkeypatch, ca,
        [actions({"action": "c2pa.created", "digitalSourceType": CAPTURE}),
         {"label": "stds.exif", "data": exif}],
        [("time", CLAIM_12_TO_13)],
    )  # fmt: skip
    add_item(run, capsys, "C1")
    assert C.C2PA_CAPTURE not in stored_tags(run)


# --- [ARCH] questions: escaping the conflict check (8.1 step 1) with intake evidence -----------


def subject_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], names: Sequence[str] = ("subject.png",)
) -> tuple[RunDir, list[Any]]:
    """A run on fake PNG subjects (`input/<name>`) with the time claim C1 `[12:00Z, 13:00Z]`."""
    argv = ["init", "--run", str(tmp_path / "20260101T000000Z-0000000a")]
    for i, name in enumerate(names):
        source = tmp_path / "src" / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(SUBJECT_BYTES + bytes([i]) * i)
        argv += ["--subject", str(source)]
    ok([*argv, "--context", "A photo"], capsys)
    run = RunDir.open(tmp_path / "20260101T000000Z-0000000a")
    ok(["claim", "add", "--run", str(run.path), "--kind", "time", "--text", "A time claim.",
        "--value", CLAIM_12_TO_13], capsys)  # fmt: skip
    return run, list(load_board(run).subject.files)


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-067, 8.1 step 1, ADR-0013 sections 5-6): the "
    "predicate does not look at what measured the metadata (`tools.exiftool`, "
    "`metadata.extractor`), and an agent can run intake twice in one run (`--out`, once with "
    "exiftool off PATH). The Pillow fallback reads fewer fields (first XMP packet, no "
    "structures), so its record of the same file can lack the AI declaration; citing only that "
    "record gives C2PA_CAPTURE without META_AI and AUTHENTIC, while the run's other traced "
    "measurement shows the conflict. Decide whether a fallback measurement gives no C2PA tag, "
    "or the conflict check reads every traced intake record of the subject",
)
def test_conflict_escaped_by_citing_the_measurement_without_exiftool(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """EVIDENCE-RULES 8.1 step 1 (`C2PA_CAPTURE` with `META_AI` → `CONFLICT`), ADR-0013
    section 5 ("a citation cannot select the C2PA part of a file and leave out the AI metadata
    that conflicts with it").

    Attack: two traced intake envelopes of the one subject file. `intake/intake.json`
    (exiftool) records a trusted capture and an XMP AI declaration (`C2PA_CAPTURE` + `META_AI`).
    `intake/pillow.json` (Pillow fallback, `tools.exiftool` None) records the same trusted
    capture and no declaration. The agent cites only the second: `AUTHENTIC`.
    """
    run, [subject] = subject_run(tmp_path, capsys)
    full = record(capture_store(), [declaration()], path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(full), schema=SCHEMA)
    fallback = record(capture_store(), path=subject.path, sha256=subject.sha256)
    fallback["metadata"] = {**fallback["metadata"], "extractor": "pillow",
                            "exiftool_version": None}  # fmt: skip
    write_test_output(
        run, "intake/pillow.json", result(fallback, tools={"exiftool": None}), schema=SCHEMA
    )
    add_item(run, capsys, "H:authentic", file="intake/pillow.json")
    add_item(run, capsys, "C1", file="intake/pillow.json")
    assert stored_tags(run) == [C.C2PA_CAPTURE]
    assert verdict(run, capsys)["verdict"] != "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-068, EVIDENCE-RULES 1, 8.1 step 1, 8.3 step 5): "
    "`board.py init` takes several subject files and the predicate tags each file's record on "
    "its own, so the integrity of a two-file subject can be AUTHENTIC_CAPTURE from one file "
    "while the other file declares AI generation in the same intake envelope. Decide whether "
    "the conflict check (or AUTHENTIC_CAPTURE) covers every subject file, or a subject is one "
    "file (one image, or one video with its keyframes, section 1)",
)
def test_conflict_escaped_in_a_two_file_subject(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """EVIDENCE-RULES 1 ("Subject: the media being checked (one image, or one video with its
    keyframes)"), 8.1 step 1.

    Attack: the subject is `a.png` and `b.png`. One intake envelope records a trusted capture
    for `a.png` (`/result/files/0`) and an AI declaration for `b.png` (`/result/files/1`). The
    agent cites `/result/files/0` only: the subject is `AUTHENTIC`.
    """
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    doc = result(
        record(capture_store(), path=a.path, sha256=a.sha256),
        record(declarations=[declaration()], path=b.path, sha256=b.sha256),
    )
    write_test_output(run, "intake/intake.json", doc, schema=SCHEMA)
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


# --- Holds: subject, copies, runs, pointers -----------------------------------------------------


def _copy(run: RunDir) -> str:
    target = run.path / "intake" / "copy.json"
    target.write_bytes((run.path / "intake" / "intake.json").read_bytes())
    return "intake/copy.json"


def _rename(run: RunDir) -> str:
    (run.path / "intake" / "intake.json").rename(run.path / "intake" / "renamed.json")
    return "intake/renamed.json"


def _edit(run: RunDir) -> str:
    path = run.path / "intake" / "intake.json"
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8"))), encoding="utf-8")
    return "intake/intake.json"


@pytest.mark.parametrize("change", [_copy, _rename, _edit], ids=["copied", "renamed", "edited"])
def test_copied_renamed_or_edited_intake_gives_no_tags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Callable[[RunDir], str]
) -> None:
    """Holds. EVIDENCE-RULES 7: only a traced output yields tags, whatever the kind.

    A copy, a renamed file or a re-serialised edit of a trusted-AI intake envelope is not in
    the ledger with those bytes: `computed` and `read` are refused (a `read` item cites only a
    fetched page or a recorded output, ADR-0015 section 2), and an `observed` item citing it
    (origin `subject`, the declared one) gets no tags and an `UNTRACED_ENVELOPE` warning.
    """
    run, [subject] = subject_run(tmp_path, capsys)
    rec = record(store("Trusted", manifest("urn:a", act(dst=AI))), path=subject.path,
                 sha256=subject.sha256)  # fmt: skip
    write_test_output(run, "intake/intake.json", result(rec), schema=SCHEMA)
    rel = change(run)
    base = ["evidence", "add", "--run", str(run.path), "--target", "H:ai_generated",
            "--direction", "supports", "--file", rel, "--pointer", "/result/files/0",
            "--origin", "subject", "--why", "The intake record."]  # fmt: skip
    code, _ = cli([*base, "--kind", "computed", "--strength", "20", "--family", "c2pa"], capsys)
    assert code == 2
    code, _ = cli([*base, "--kind", "read", "--strength", "10", "--quote", subject.path], capsys)
    assert code == 2
    ok([*base, "--kind", "observed", "--strength", "3"], capsys)
    assert stored_tags(run) == []
    _, out = cli(["check", "--run", str(run.path), "--json"], capsys)
    codes = {i["code"] for i in json.loads(out)["result"]["issues"]}
    assert "UNTRACED_ENVELOPE" in codes
    assert verdict(run, capsys)["verdict"] != "AI_GENERATED"


def test_intake_envelope_of_another_run_gives_no_tags(table_run: RunDir) -> None:
    """Holds. EVIDENCE-RULES 7 (traced output of this run): a recorded envelope whose
    `run_id` is another run's yields no tags, only a note."""
    rel = "intake/other-run.json"
    rec = record(store("Trusted", manifest("urn:a", act(dst=AI))))
    write_test_output(table_run, rel, result(rec), schema=SCHEMA,
                      run_id="20250101T000000Z-0000000b")  # fmt: skip
    data = (table_run.path / rel).read_bytes()
    item = evidence_for(rel, data, pointer="/result/files/0", target="H:ai_generated")
    found = evaluate_gate_bytes(data, item, load_board(table_run), table_run)
    assert (found.tags, found.warnings) == (frozenset(), ())
    assert found.notes


@pytest.mark.parametrize(
    "pointer",
    ["/result/files/00", "/result/files/-", "/result/files/1", "/result/files/0/",
     "/result/fi~0les/0", "/result/files/+0"],
)  # fmt: skip
def test_other_spellings_of_the_record_pointer_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], pointer: str
) -> None:
    """Holds. ADR-0013 section 5 (only `/result/files/<i>`): leading zeros, `-`, an index past
    the list, a trailing slash, an escaped token and a sign do not resolve (RFC 6901), so the
    item is refused at add time (exit 2) and can never reach the predicate."""
    run, [subject] = subject_run(tmp_path, capsys)
    rec = record(store("Trusted", manifest("urn:a", act(dst=AI))), path=subject.path,
                 sha256=subject.sha256)  # fmt: skip
    write_test_output(run, "intake/intake.json", result(rec), schema=SCHEMA)
    code, _ = cli(
        ["evidence", "add", "--run", str(run.path), "--target", "H:ai_generated",
         "--direction", "supports", "--kind", "computed", "--strength", "20",
         "--file", "intake/intake.json", "--pointer", pointer, "--family", "c2pa",
         "--origin", "subject", "--why", "The intake record."],
        capsys,
    )  # fmt: skip
    assert code == 2
    assert load_board(run).evidence == []


def test_two_intake_runs_never_corroborate_meta_ai(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. EVIDENCE-RULES 8.1 step 2, ADR-0013 section 7: `META_AI` needs a supporting gate
    item of another canonical origin. Two traced intake envelopes at two paths, cited with two
    families, are both origin `subject` (one group): no `AI_GENERATED`."""
    run, [subject] = subject_run(tmp_path, capsys)
    rec = record(declarations=[declaration()], path=subject.path, sha256=subject.sha256)
    for rel in ("intake/intake.json", "intake/again.json"):
        write_test_output(run, rel, result(rec), schema=SCHEMA)
    for rel, family in (("intake/intake.json", "metadata"), ("intake/again.json", "c2pa")):
        ok(["evidence", "add", "--run", str(run.path), "--target", "H:ai_generated",
            "--direction", "supports", "--kind", "computed", "--strength", "20",
            "--file", rel, "--pointer", "/result/files/0", "--family", family,
            "--origin", "subject", "--why", "The intake record."], capsys)  # fmt: skip
    assert [e.gate_tags for e in load_board(run).evidence] == [[C.META_AI], [C.META_AI]]
    report = verdict(run, capsys)
    assert report["integrity"] != "AI_GENERATED"
    assert report["verdict"] != "AI_GENERATED"


def test_capture_and_ai_declaration_conflict_whatever_the_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. 8.1 step 1 with ADR-0013 section 4: `C2PA_CAPTURE` depends on the target, but
    `META_AI` must sit on a supporting gate item for `H:ai_generated`, a hypothesis target that
    gets `C2PA_CAPTURE` without comparison. Citing the record for a non-matching time claim
    (tags `META_AI` only) and for `H:ai_generated` still gives `CONFLICT`."""
    run, [subject] = subject_run(tmp_path, capsys)
    far = store("Trusted", manifest("urn:a", act(dst=CAPTURE, when="2001-01-01T00:00:00Z")))
    rec = record(far, [declaration()], path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec), schema=SCHEMA)
    add_item(run, capsys, "C1")
    assert stored_tags(run) == [C.META_AI]
    add_item(run, capsys, "H:ai_generated")
    assert stored_tags(run) == [C.C2PA_CAPTURE, C.META_AI]
    assert verdict(run, capsys)["integrity"] == "CONFLICT"


# --- Holds: chain and label tricks --------------------------------------------------------------


@pytest.mark.parametrize(
    ("c2pa", "expected"),
    [
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act("c2pa.edited")),
                [manifest("urn:x", act(dst=AI), relationship="parentOf", parent="urn:x")],
            ),
            set(),
            id="ingredient-parented-by-itself-is-not-on-the-chain",
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act(dst=CAPTURE)),
                [manifest("urn:x", act(dst=AI), relationship="parentOf", parent="urn:x")],
            ),
            set(),
            id="unreachable-ai-manifest-still-blocks-capture",
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act("c2pa.edited")),
                [
                    manifest("urn:r", act(dst=AI), relationship="parentOf", parent="urn:a"),
                    manifest(
                        "urn:r",
                        act(dst=AI),
                        relationship="componentOf",
                        parent="urn:a",
                        failures=["signingCredential.untrusted"],
                    ),
                ],
            ),
            {C.C2PA_AI, C.META_AI},
            id="same-manifest-as-parent-and-failed-part",
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act("c2pa.edited")),
                [
                    manifest(
                        "urn:r",
                        act(dst=AI),
                        relationship="parentOf",
                        parent="urn:a",
                        failures=["signingCredential.untrusted"],
                    ),
                    manifest("urn:r", act(dst=AI), relationship="componentOf", parent="urn:a"),
                ],
            ),
            {C.META_AI},
            id="failed-parent-not-rescued-by-a-clean-part-of-the-same-label",
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act("c2pa.edited")),
                [
                    manifest("urn:a", act(dst=AI), relationship="parentOf", parent="urn:a"),
                ],
            ),
            set(),
            id="active-label-as-its-own-parent-is-a-cycle",
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act("c2pa.edited"), plain=["componentOf"]),
                [manifest("urn:r", act(dst=AI), relationship="parentOf", parent="urn:a")],
            ),
            {C.C2PA_AI},
            id="plain-part-does-not-open-the-chain",
        ),
        pytest.param(
            lambda: {
                **store("Trusted", manifest("urn:a", act(dst=CAPTURE))),
                "source_types": [CAPTURE, AI],  # e.g. an action template's type
            },
            set(),
            id="ai-type-only-in-the-store-list-blocks-capture",
        ),
    ],
)
def test_chain_and_label_tricks(
    table_run: RunDir,
    c2pa: Callable[[], dict[str, Any]],
    expected: set[GateTag],
) -> None:
    """Holds. EVIDENCE-RULES 7: the chain runs through `parentOf` ingredients only, every link
    without failure codes; a cycle gives no C2PA tag; any AI-involved type in the store blocks
    `C2PA_CAPTURE`."""
    assert tags(table_run, record(c2pa())) == frozenset(expected)


def test_ai_root_recorded_trusted_by_the_editor_but_untrusted_now_is_not_c2pa_ai(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
    other_ca: SigningCa,
) -> None:
    """Holds. EVIDENCE-RULES 7 (`C2PA_AI`: every manifest on the chain without failure codes),
    ADR-0013 section 2. The AI root is signed by an untrusted CA; the trusted editor trusted
    that CA when it signed, so it recorded the parent as clean. The reader's own deltas
    restore the failure: `META_AI`, never `C2PA_AI`, and no `AI_GENERATED`."""
    root = sign(media.camera, tmp_path / "root.jpg", other_ca,
                [actions({"action": "c2pa.created", "digitalSourceType": AI})])  # fmt: skip
    edit = actions(
        {"action": "c2pa.opened", "parameters": {"ingredientIds": ["parent"]}},
        {"action": "c2pa.edited"},
    )
    parent = {"title": "parent.jpg", "relationship": "parentOf", "label": "parent"}
    run = signed_run(
        media, tmp_path, capsys, monkeypatch, ca, [edit], [("event", "null")], source=root,
        ingredients=[(parent, root)], settings=c2pa_settings(ca.ca_pem + other_ca.ca_pem, None),
    )  # fmt: skip
    add_item(run, capsys, "H:ai_generated")
    assert stored_tags(run) == [C.META_AI]
    assert verdict(run, capsys)["verdict"] != "AI_GENERATED"


# --- Holds: places near the antimeridian and the poles ------------------------------------------


EDGE_CLAIMS: list[tuple[float, float, float]] = [
    (0.0, 179.9998, 50.0),  # C1: at the antimeridian
    (89.9997, 0.0, 100.0),  # C2: near the north pole
    (-89.9997, 90.0, 50.0),  # C3: near the south pole
]


@pytest.fixture(scope="module")
def edge_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    path = tmp_path_factory.mktemp("edges") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    board_ = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[SUBJECT], claimed_context=UntrustedText(text="A photo")),
    )
    for lat, lon, radius in EDGE_CLAIMS:
        board_, _ = add_claim(
            board_, "place", "A place claim.", PlaceValue(lat=lat, lon=lon, radius_m=radius)
        )
    board_, _ = add_claim(
        board_,
        "time",
        "A time claim.",
        TimeValue.model_validate({"start": "2024-05-17T12:00Z", "end": "2024-05-17T12:00Z"}),
    )
    save_board(run, board_, expected_revision=0)
    return run


def gps_store(lat: float, lon: float, when: str = WHEN_INSIDE) -> dict[str, Any]:
    capture = {"datetime_original": None, "offset_time_original": None,
               "gps_lat": lat, "gps_lon": lon}  # fmt: skip
    return store("Trusted", manifest("urn:a", act(dst=CAPTURE, when=when), capture=capture))


@pytest.mark.parametrize(
    ("target", "lat", "lon", "expected"),
    [
        ("C1", 0.0, -179.9998, True),  # 44.5 m across the antimeridian
        ("C1", 0.0, 179.9990, False),  # 89 m on the same side
        ("C1", 0.0, -179.9990, False),  # 133 m across
        ("C2", 89.9997, 180.0, True),  # 66.7 m over the pole
        ("C2", 89.9997, 90.0, True),  # 47.2 m
        ("C2", 89.9990, 180.0, False),  # 144.6 m over the pole
        ("C3", -89.9997, -90.0, False),  # 66.7 m over the pole, radius 50
        ("C3", -90.0, 0.0, True),  # the pole itself, 33.4 m
    ],
)
def test_place_match_near_the_antimeridian_and_the_poles(
    edge_run: RunDir, target: str, lat: float, lon: float, expected: bool
) -> None:
    """Holds. EVIDENCE-RULES 7: haversine on the mean sphere; longitudes wrap and the poles
    are single points, so the distance is the great-circle one."""
    found = tags(edge_run, record(gps_store(lat, lon)), target=target)
    assert found == (frozenset({C.C2PA_CAPTURE}) if expected else frozenset())


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("2024-05-17T12:00:00Z", True),
        ("2024-05-17T14:00:00+02:00", True),
        ("2024-05-17T02:00:00-10:00", True),
        ("2024-05-17T12:00:00-00:00", True),
        ("2024-05-17T12:00:00.000001Z", False),
        ("2024-05-17T11:59:59.999999Z", False),
        ("2024-05-17T12:00:00+00:01", False),
        ("2024-05-18T00:00:00+12:00", True),
        ("2024-05-18T02:00:00+14:00", True),
    ],
)
def test_time_match_across_zones_for_an_instant_claim(
    edge_run: RunDir, when: str, expected: bool
) -> None:
    """Holds. EVIDENCE-RULES 7: a signed time with a zone is compared as an instant; `Z`,
    `-00:00` and any offset name the same instant as the claim's UTC value, and one
    microsecond either side of an instant claim is outside it."""
    found = tags(edge_run, record(gps_store(0.0, 0.0, when=when)), target="C4")
    assert found == (frozenset({C.C2PA_CAPTURE}) if expected else frozenset())


# --- Holds: the predicate never raises on ordinary real output ----------------------------------


def test_ordinary_intake_records_never_give_a_predicate_error(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
) -> None:
    """Holds. EVIDENCE-RULES 8.3 step 0 (a predicate error forces `UNVERIFIED`), so ordinary
    records must not raise: every fixture image plus signed capture, AI and edited files,
    measured by the real `intake.py`, evaluates without a warning for every kind of target."""
    capture = sign(media.camera, tmp_path / "capture.jpg", ca, [actions(
        {"action": "c2pa.created", "digitalSourceType": CAPTURE, "when": "2024-05-17T12:30:00Z"}
    ), {"label": "stds.exif", "data": {
        "@context": {"exif": "http://ns.adobe.com/exif/1.0/"},
        "exif:DateTimeOriginal": "2024:05:17 14:30:00", "exif:OffsetTimeOriginal": "+02:00",
        "exif:GPSLatitude": "46,12.0N", "exif:GPSLongitude": "6,9.0E"}}])  # fmt: skip
    ai_file = sign(media.different, tmp_path / "ai.jpg", ca,
                   [actions({"action": "c2pa.created", "digitalSourceType": AI})])  # fmt: skip
    subjects = [media.camera, media.resized, media.edited, media.ai_tagged, media.no_meta,
                capture, ai_file]  # fmt: skip
    argv = ["init", "--run", str(tmp_path / "20260101T000000Z-0000000c")]
    for path in subjects:
        argv += ["--subject", str(path)]
    ok([*argv, "--context", "Photos"], capsys)
    run = RunDir.open(tmp_path / "20260101T000000Z-0000000c")
    for kind, value in [
        ("time", CLAIM_12_TO_13),
        ("place", json.dumps({"lat": 46.2, "lon": 6.15, "radius_m": 100.0})),
        ("place", json.dumps({"name": "Geneva"})),
        ("event", "null"),
    ]:
        ok(["claim", "add", "--run", str(run.path), "--kind", kind, "--text", f"A {kind}.",
            "--value", value], capsys)  # fmt: skip
    trust(monkeypatch, ca)
    run_intake(run, capsys)
    data = (run.path / "intake" / "intake.json").read_bytes()
    doc = json.loads(data)
    board_ = load_board(run)
    seen: set[GateTag] = set()
    for i in range(len(doc["result"]["files"])):
        for target in ["C1", "C2", "C3", "C4", "H:authentic", "H:ai_generated"]:
            item = evidence_for(
                "intake/intake.json", data, pointer=f"/result/files/{i}", target=target
            )
            found = evaluate_gate_bytes(data, item, board_, run)
            assert (found.warnings, found.notes) == ((), ()), (i, target)
            seen |= found.tags
    assert seen == {C.C2PA_CAPTURE, C.C2PA_AI, C.META_AI}
