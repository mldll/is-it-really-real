"""Tests for irr_common.c2pa_read, irr_common.c2pa_trust and the C2PA models (M2-03 criteria 1-13).

Fixtures are signed at test time with a generated CA (`tests/fixtures/c2pa_fixtures.py`);
tests pass that CA as `trust_anchors_pem` to make it trusted.
"""

import ast
import hashlib
import http.server
import json
import re
import threading
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import c2pa
import pytest
from irr_common import c2pa_read, c2pa_trust
from irr_common.c2pa_read import c2pa_settings, read_c2pa
from irr_common.cli import BadInputError
from irr_common.envelope import UntrustedText
from irr_common.intake_model import MAX_ACTIONS, MAX_INGREDIENTS, C2paResult

from tests.conftest import requires_tool
from tests.fixtures.c2pa_fixtures import (
    AI,
    AI_COMPOSITE,
    CAPTURE,
    CAPTURE_EXIF,
    CAPTURE_LAT,
    CAPTURE_LON,
    CAPTURE_WHEN,
    SOURCE_TYPE,
    SigningCa,
    actions,
    corrupt_manifest,
    flip_scan_byte,
    make_ca,
    sign,
)
from tests.fixtures.make_fixtures import MediaFixtures

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "is-it-really-real"
DATA_DIR = SKILL_DIR / "data" / "c2pa"
JPEG = "image/jpeg"


@dataclass(frozen=True)
class Signed:
    """Signed copies of camera.jpg and the CAs that signed them."""

    trusted: SigningCa  # passed as trust_anchors_pem
    other: SigningCa  # never trusted
    capture: Path  # trusted: created + digitalCapture + when, EXIF assertion
    tampered: Path  # capture with one pixel-data byte changed after signing
    ai: Path  # trusted: created + trainedAlgorithmicMedia
    ai_other: Path  # other CA: created + trainedAlgorithmicMedia
    edited_ai: Path  # trusted editor, parentOf ai (trusted)
    edited_ai_other: Path  # trusted editor, parentOf ai_other (untrusted ingredient)
    recorded_trusted: Path  # as edited_ai_other, but the editor trusted the other CA too
    composite: Path  # trusted: parentOf capture, componentOf ai_other
    garbage: Path  # capture with its JUMBF payload overwritten after the box headers
    odd: Path  # trusted: an action with a space, a source type with a newline, a bad time
    many: Path  # trusted: MAX_ACTIONS + 1 actions


@pytest.fixture(scope="module")
def signed(media: MediaFixtures, tmp_path_factory: pytest.TempPathFactory) -> Signed:
    out = tmp_path_factory.mktemp("c2pa")
    trusted, other = make_ca("IRR Trusted Root"), make_ca("IRR Other Root")
    camera = media.camera
    capture = sign(
        camera,
        out / "capture.jpg",
        trusted,
        [
            actions(
                {
                    "action": "c2pa.created",
                    "digitalSourceType": CAPTURE,
                    "when": CAPTURE_WHEN,
                    "softwareAgent": "IRR Cam 1.0",
                }
            ),
            {"label": "stds.exif", "data": CAPTURE_EXIF},
        ],
    )
    created_ai = actions({"action": "c2pa.created", "digitalSourceType": AI})
    ai = sign(camera, out / "ai.jpg", trusted, [created_ai])
    ai_other = sign(camera, out / "ai_other.jpg", other, [created_ai])
    edit = actions(
        {"action": "c2pa.opened", "parameters": {"ingredientIds": ["parent"]}},
        {"action": "c2pa.edited"},
    )
    parent = {"title": "parent.jpg", "relationship": "parentOf", "label": "parent"}
    composite_actions = actions(
        {"action": "c2pa.opened", "parameters": {"ingredientIds": ["photo"]}},
        {"action": "c2pa.placed", "parameters": {"ingredientIds": ["part"]}},
    )
    return Signed(
        trusted=trusted,
        other=other,
        capture=capture,
        tampered=flip_scan_byte(capture, out / "tampered.jpg"),
        ai=ai,
        ai_other=ai_other,
        edited_ai=sign(ai, out / "edited_ai.jpg", trusted, [edit], ingredients=[(parent, ai)]),
        edited_ai_other=sign(
            ai_other, out / "edited_ai_other.jpg", trusted, [edit], ingredients=[(parent, ai_other)]
        ),
        recorded_trusted=sign(
            ai_other,
            out / "recorded_trusted.jpg",
            trusted,
            [edit],
            ingredients=[(parent, ai_other)],
            settings=c2pa_settings(trusted.ca_pem + other.ca_pem, None),
        ),
        composite=sign(
            capture,
            out / "composite.jpg",
            trusted,
            [composite_actions],
            ingredients=[
                ({"title": "photo.jpg", "relationship": "parentOf", "label": "photo"}, capture),
                ({"title": "part.jpg", "relationship": "componentOf", "label": "part"}, ai_other),
            ],
        ),
        garbage=corrupt_manifest(capture, out / "garbage.jpg"),
        odd=sign(
            camera,
            out / "odd.jpg",
            trusted,
            [
                actions(
                    {"action": "c2pa.created", "digitalSourceType": CAPTURE},
                    {"action": "c2pa.created now"},
                    {"action": "c2pa.edited", "digitalSourceType": AI + "\nx"},
                    {"action": "c2pa.color_adjustments", "when": "yesterday"},
                )
            ],
        ),
        many=sign(
            camera,
            out / "many.jpg",
            trusted,
            [
                actions(
                    {"action": "c2pa.created", "digitalSourceType": CAPTURE},
                    *[{"action": "c2pa.edited"}] * MAX_ACTIONS,
                )
            ],
        ),
    )


def trusted_read(path: Path, signed: Signed) -> C2paResult:
    return read_c2pa(path, JPEG, trust_anchors_pem=signed.trusted.ca_pem)


# --- criteria 1-4: trust, tampering, source types ---------------------------------------------


def test_capture_signed_copy_reads_trusted_with_its_signed_values(signed: Signed) -> None:
    result = trusted_read(signed.capture, signed)
    assert result.present
    assert result.embedded
    assert result.validation_state == "Trusted"
    assert result.failure_codes == []
    assert result.active is not None
    created = result.active.actions[0]
    assert (created.action, created.digital_source_type, created.when) == (
        "c2pa.created",
        CAPTURE,
        CAPTURE_WHEN,
    )
    assert created.software_agent == UntrustedText(text="IRR Cam 1.0")
    capture = result.active.signed_capture
    assert capture is not None
    assert capture.datetime_original == "2024-05-17T14:32:10+02:00"
    assert capture.offset_time_original == "+02:00"
    assert (capture.gps_lat, capture.gps_lon) == (CAPTURE_LAT, CAPTURE_LON)
    assert result.active.signer_common_name == UntrustedText(text="IRR Trusted Root Signer")
    assert result.source_types == [CAPTURE]
    assert result.ingredients == []
    assert (result.dropped, result.truncated, result.read_error) == (0, False, None)


def test_bundled_lists_do_not_trust_a_generated_ca(signed: Signed) -> None:
    result = read_c2pa(signed.capture, JPEG)
    assert result.validation_state == "Valid"
    assert "signingCredential.untrusted" in result.failure_codes
    assert result.active is not None
    assert "signingCredential.untrusted" in result.active.failure_codes
    assert result.trust_list_sha256 == c2pa_trust.trust_anchors_sha256()


def test_pixels_changed_after_signing_read_invalid(signed: Signed) -> None:
    result = trusted_read(signed.tampered, signed)
    assert result.present
    assert result.validation_state == "Invalid"
    assert any(code.startswith("assertion.dataHash") for code in result.failure_codes)


def test_ai_source_types_are_listed_for_the_active_manifest_and_ingredients(
    signed: Signed,
) -> None:
    ai = trusted_read(signed.ai, signed)
    assert ai.validation_state == "Trusted"
    assert ai.source_types == [AI]
    composite = trusted_read(signed.composite, signed)
    assert composite.active is not None
    assert {a.digital_source_type for a in composite.active.actions} == {None}
    assert composite.source_types == sorted([AI, CAPTURE])


# --- criterion 5: no manifest -----------------------------------------------------------------


@pytest.mark.parametrize(("name", "media_type"), [("camera", JPEG), ("ai_tagged", "image/png")])
def test_images_without_a_manifest_are_absent(
    media: MediaFixtures, name: str, media_type: str
) -> None:
    result = read_c2pa(getattr(media, name), media_type)
    assert result.present is False
    assert result.validation_state is None
    assert (result.embedded, result.remote_url, result.read_error, result.active) == (None,) * 4
    assert (result.failure_codes, result.ingredients, result.source_types) == ([], [], [])


@requires_tool("ffmpeg")
def test_video_without_a_manifest_is_absent(media: MediaFixtures) -> None:
    assert media.video is not None
    result = read_c2pa(media.video, "video/mp4")
    assert (result.present, result.read_error) == (False, None)


def test_media_type_the_sdk_does_not_support_is_absent(signed: Signed) -> None:
    result = read_c2pa(signed.capture, "text/plain")
    assert (result.present, result.read_error) == (False, None)


def test_missing_file_is_bad_input(tmp_path: Path) -> None:
    with pytest.raises(BadInputError):
        read_c2pa(tmp_path / "missing.jpg", JPEG)


# --- criterion 6: unreadable store ------------------------------------------------------------


def test_garbage_jumbf_segment_reads_present_invalid_with_an_error(signed: Signed) -> None:
    result = trusted_read(signed.garbage, signed)
    assert result.present is True
    assert result.validation_state == "Invalid"
    assert result.read_error is not None
    assert result.read_error.untrusted is True
    assert 0 < len(result.read_error.text) <= 300
    assert result.active is None


# --- criterion 7: no network ------------------------------------------------------------------


class _CountingHandler(http.server.BaseHTTPRequestHandler):
    requests: list[str]

    def do_GET(self) -> None:
        self.requests.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def local_server() -> Iterator[tuple[str, list[str]]]:
    """A server on 127.0.0.1 that records every request path; yields (base URL, requests)."""
    requests: list[str] = []
    handler = type("Handler", (_CountingHandler,), {"requests": requests})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        server.shutdown()
        server.server_close()


def test_remote_manifest_url_is_recorded_and_never_fetched(
    signed: Signed, media: MediaFixtures, tmp_path: Path, local_server: tuple[str, list[str]]
) -> None:
    base, requests = local_server
    url = f"{base}/manifest.c2pa"
    remote = sign(
        media.camera,
        tmp_path / "remote.jpg",
        signed.trusted,
        [actions({"action": "c2pa.created", "digitalSourceType": CAPTURE})],
        remote_url=url,
    )
    result = trusted_read(remote, signed)
    assert (result.present, result.embedded) == (True, False)
    assert result.remote_url == UntrustedText(text=url)
    assert result.validation_state is None
    assert result.active is None
    assert requests == []


def test_the_counting_server_sees_a_fetch_when_the_sdk_is_allowed_to(
    signed: Signed, media: MediaFixtures, tmp_path: Path, local_server: tuple[str, list[str]]
) -> None:
    """Control for the test above: the setup would notice a fetch."""
    base, requests = local_server
    remote = sign(
        media.camera,
        tmp_path / "remote.jpg",
        signed.trusted,
        [actions({"action": "c2pa.created", "digitalSourceType": CAPTURE})],
        remote_url=f"{base}/manifest.c2pa",
    )
    context = c2pa.Context.from_dict({"verify": {"remote_manifest_fetch": True}})
    with context, remote.open("rb") as stream, pytest.raises(c2pa.C2paError):
        c2pa.Reader(JPEG, stream, None, context)
    assert requests == ["/manifest.c2pa"]


# --- criteria 8 and 13: untrusted strings, limits ---------------------------------------------


def test_every_manifest_string_is_untrusted_text_or_matched_a_pattern(signed: Signed) -> None:
    result = trusted_read(signed.composite, signed)
    texts = (
        [
            result.active.claim_generator,
            result.active.signer_issuer,
            result.active.signer_common_name,
        ]
        if result.active
        else []
    )
    assert texts
    assert all(isinstance(text, UntrustedText) for text in texts)
    dump = result.model_dump(mode="json")
    for key in ("claim_generator", "signer_issuer", "signer_common_name"):
        for manifest in [dump["active"], *dump["ingredients"]]:
            value = manifest[key]
            assert value is None or value["untrusted"] is True


def test_more_than_max_actions_sets_truncated(signed: Signed) -> None:
    result = trusted_read(signed.many, signed)
    assert result.validation_state == "Trusted"
    assert result.active is not None
    assert len(result.active.actions) == MAX_ACTIONS
    assert result.truncated is True


def test_strings_that_break_a_pattern_are_dropped_and_counted(signed: Signed) -> None:
    result = trusted_read(signed.odd, signed)
    assert result.active is not None
    assert [a.action for a in result.active.actions] == [
        "c2pa.created",
        "c2pa.edited",
        "c2pa.color_adjustments",
    ]
    edited, adjusted = result.active.actions[1:]
    assert edited.digital_source_type is None
    assert adjusted.when is None
    assert result.dropped == 3
    assert result.source_types == [CAPTURE]


# --- criterion 9: settings, seam, contracts ---------------------------------------------------


def test_settings_keep_remote_fetching_and_ocsp_off() -> None:
    settings = c2pa_settings("TRUST", "TSA")
    verify = settings["verify"]
    assert verify["remote_manifest_fetch"] is False
    assert verify["ocsp_fetch"] is False
    assert verify["verify_trust"] is True
    assert verify["verify_timestamp_trust"] is True
    assert settings["core"]["allowed_network_hosts"] == []
    assert settings["core"]["decode_identity_assertions"] is False
    trust = settings["trust"]
    assert trust["trust_config"].split() == ["1.3.6.1.5.5.7.3.4", "1.3.6.1.5.5.7.3.36"]
    assert [(a["trust_anchors"], a["trust_kind"]) for a in trust["anchors"]] == [
        ("TRUST", "manifest"),
        ("TSA", "tsa"),
    ]
    assert "trust_anchors" not in trust  # the form the SDK deprecates in 0.91.0
    assert len(c2pa_settings("TRUST", None)["trust"]["anchors"]) == 1


def test_a_bundled_read_after_a_test_ca_read_is_not_trusted(signed: Signed) -> None:
    assert trusted_read(signed.capture, signed).validation_state == "Trusted"
    assert read_c2pa(signed.capture, JPEG).validation_state == "Valid"
    assert trusted_read(signed.capture, signed).validation_state == "Trusted"


def test_monkeypatching_the_trust_module_reaches_read_c2pa(
    signed: Signed, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled_sha = c2pa_trust.trust_anchors_sha256()
    monkeypatch.setattr(c2pa_trust, "load_trust_anchors", lambda: signed.trusted.ca_pem)
    result = read_c2pa(signed.capture, JPEG)
    assert result.validation_state == "Trusted"
    assert result.trust_list_sha256 == c2pa_trust.trust_anchors_sha256() != bundled_sha


def test_sdk_trusts_claim_signers_under_tsa_anchors(signed: Signed) -> None:
    """Records an SDK behaviour (c2pa-rs 0.91.0) documented in data/c2pa/README.md: claim
    signers are checked against every anchor set, whatever its kind. If this fails after an
    SDK update, update that README and `docs/DATA-SOURCES.md`."""
    settings = c2pa_settings(c2pa_trust.load_trust_anchors(), signed.trusted.ca_pem)
    with (
        c2pa.Context.from_dict(settings) as context,
        signed.capture.open("rb") as stream,
        c2pa.Reader(JPEG, stream, None, context) as reader,
    ):
        assert reader.get_validation_state() == "Trusted"


SKILL_PY = sorted(SKILL_DIR.rglob("*.py"))


def _rel(path: Path) -> str:
    return path.relative_to(SKILL_DIR).as_posix()


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_only_c2pa_read_imports_the_sdk() -> None:
    importers = [_rel(p) for p in SKILL_PY if "c2pa" in _imports(p)]
    assert importers == ["scripts/irr_common/c2pa_read.py"]


def test_c2pa_trust_uses_the_standard_library_only() -> None:
    import sys

    assert _imports(SKILL_DIR / "scripts/irr_common/c2pa_trust.py") <= set(sys.stdlib_module_names)


def test_only_c2pa_trust_names_the_bundled_pem_files() -> None:
    pattern = re.compile(r"\.pem\b|TRUST-LIST|TRUST_LIST\b|TSA_TRUST_LIST\b")
    readers = [_rel(p) for p in SKILL_PY if pattern.search(p.read_text(encoding="utf-8"))]
    assert readers == ["scripts/irr_common/c2pa_trust.py"]


def test_only_c2pa_read_passes_trust_anchors_pem() -> None:
    users = [_rel(p) for p in SKILL_PY if "trust_anchors_pem" in p.read_text(encoding="utf-8")]
    assert users == ["scripts/irr_common/c2pa_read.py"]


def test_no_environment_variable_or_cli_flag_reaches_the_anchors() -> None:
    for name in ("c2pa_read.py", "c2pa_trust.py"):
        assert _imports(SKILL_DIR / "scripts/irr_common" / name).isdisjoint({"os", "argparse"})
    flags = re.compile(r"""["']--[a-z-]*(anchor|trust)[a-z-]*["']""")
    offenders = [_rel(p) for p in SKILL_PY if flags.search(p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_locked_c2pa_python_has_windows_and_linux_wheels() -> None:
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    (package,) = [p for p in lock["package"] if p["name"] == "c2pa-python"]
    wheels = [Path(w["url"]).name for w in package.get("wheels", [])]
    assert any("win_amd64" in name for name in wheels), wheels
    assert any("manylinux" in name and "x86_64" in name for name in wheels), wheels
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'"c2pa-python=={package["version"]}"' in pyproject


# --- criteria 10 and 11: bundled data, determinism --------------------------------------------


def test_readme_hashes_match_the_bundled_files() -> None:
    readme = (DATA_DIR / "README.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| `([^`]+\.pem)` \| `([0-9a-f]{64})` \|", readme, re.MULTILINE))
    bundled = sorted(p.name for p in DATA_DIR.glob("*.pem"))
    assert sorted(rows) == bundled == ["C2PA-TRUST-LIST.pem", "C2PA-TSA-TRUST-LIST.pem"]
    for name, digest in rows.items():
        assert hashlib.sha256((DATA_DIR / name).read_bytes()).hexdigest() == digest


# ADR-0022 context table: the IPTC definitions (en-GB) read 2026-11-06, re-read 2026-11-10.
IPTC_DEFINITIONS = {
    "composite": (
        "Mix or composite of several elements, any of which may or may not be generative AI"
    ),
    "compositeCapture": "Mix or composite of several elements that are all captures of real life",
    "humanEdits": (
        "Augmentation, correction or enhancement by one or more humans using non-generative tools"
    ),
    "minorHumanEdits": (
        "Minor augmentation or correction by a human, such as a digitally-retouched photo used"
        " in a magazine"
    ),
}


def test_source_type_sets_follow_adr_0013_0017_and_0022() -> None:
    data = json.loads((DATA_DIR / "source-types.json").read_text(encoding="utf-8"))
    assert data["schema"] == "irr.c2pa-source-types/1"
    assert data["version"] == 2
    assert "0022" in data["source"]["decision"]
    assert "http://cv.iptc.org/newscodes/digitalsourcetype/" in data["source"]["vocabulary"]
    assert "2026-11-06" in data["source"]["vocabulary"]
    synthetic = SOURCE_TYPE + "compositeSynthetic"
    assert data["sets"] == {
        "ai_generated": [AI],
        "ai_involved": sorted([AI, AI_COMPOSITE, synthetic]),
        "capture": sorted([CAPTURE, SOURCE_TYPE + "computationalCapture"]),
        "capture_compatible": sorted([CAPTURE, SOURCE_TYPE + "computationalCapture"]),
        "known_other": sorted(SOURCE_TYPE + term for term in IPTC_DEFINITIONS),
    }


def test_known_other_notes_quote_the_iptc_definitions() -> None:
    """AC8: each note starts with the IPTC definition recorded in ADR-0022."""
    notes = c2pa_trust.load_source_type_notes()
    assert sorted(notes) == sorted(SOURCE_TYPE + term for term in IPTC_DEFINITIONS)
    for term, definition in IPTC_DEFINITIONS.items():
        assert notes[SOURCE_TYPE + term].startswith(definition)
        if term != "minorHumanEdits":
            assert notes[SOURCE_TYPE + term] == definition
    assert "retired" in notes[SOURCE_TYPE + "minorHumanEdits"]
    assert "2024-09-17" in notes[SOURCE_TYPE + "minorHumanEdits"]


def test_source_types_hash_is_the_sha256_of_the_installed_table() -> None:
    table = DATA_DIR / "source-types.json"
    assert c2pa_trust.source_types_sha256() == hashlib.sha256(table.read_bytes()).hexdigest()


def test_a_changed_table_is_reread_with_its_new_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = tmp_path / "source-types.json"
    data = json.loads((DATA_DIR / "source-types.json").read_text(encoding="utf-8"))
    table.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(c2pa_trust, "SOURCE_TYPES", table)
    before = c2pa_trust.source_types_sha256()
    data["sets"]["capture_compatible"].append(SOURCE_TYPE + "screenCapture")
    table.write_text(json.dumps(data, indent=1), encoding="utf-8")
    assert c2pa_trust.source_types_sha256() != before
    assert SOURCE_TYPE + "screenCapture" in c2pa_trust.load_source_types()["capture_compatible"]


@pytest.mark.parametrize(
    "change",
    ["overlap", "missing-note", "extra-note", "empty-note", "no-notes"],
)
def test_a_malformed_table_is_a_broken_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    data = json.loads((DATA_DIR / "source-types.json").read_text(encoding="utf-8"))
    composite = SOURCE_TYPE + "composite"
    if change == "overlap":
        data["sets"]["capture_compatible"].append(composite)
    elif change == "missing-note":
        del data["notes"][composite]
    elif change == "extra-note":
        data["notes"][CAPTURE] = "a capture"
    elif change == "empty-note":
        data["notes"][composite] = ""
    else:
        del data["notes"]
    table = tmp_path / "source-types.json"
    table.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(c2pa_trust, "SOURCE_TYPES", table)
    with pytest.raises(RuntimeError, match="broken skill install"):
        c2pa_trust.load_source_types()


def test_trust_anchor_hash_covers_both_lists() -> None:
    base = c2pa_trust.anchors_sha256("A", "B")
    assert (
        len({base, c2pa_trust.anchors_sha256("A", "C"), c2pa_trust.anchors_sha256("C", "B")}) == 3
    )
    assert c2pa_trust.anchors_sha256("AB", "") != c2pa_trust.anchors_sha256("A", "B")


def test_same_file_gives_the_same_result(signed: Signed) -> None:
    for path in (signed.capture, signed.composite, signed.garbage):
        assert trusted_read(path, signed) == trusted_read(path, signed)


# --- criterion 12: ingredients and the provenance chain ---------------------------------------


def test_edited_ai_chain_lists_the_parent_with_its_relationship(signed: Signed) -> None:
    result = trusted_read(signed.edited_ai, signed)
    assert result.validation_state == "Trusted"
    assert result.active is not None
    (parent,) = result.ingredients
    assert parent.relationship == "parentOf"
    assert parent.parent_label == result.active.label
    assert parent.failure_codes == []
    assert [(a.action, a.digital_source_type) for a in parent.actions] == [("c2pa.created", AI)]
    assert parent.signed_capture is None
    assert result.source_types == [AI]


def test_an_ingredient_signed_by_an_untrusted_ca_shows_its_own_failure(signed: Signed) -> None:
    result = trusted_read(signed.edited_ai_other, signed)
    assert result.validation_state == "Trusted"
    assert result.active is not None
    assert "signingCredential.untrusted" not in result.active.failure_codes
    (parent,) = result.ingredients
    assert parent.relationship == "parentOf"
    assert "signingCredential.untrusted" in parent.failure_codes


def test_an_ingredient_recorded_untrusted_but_trusted_now_has_no_failure(signed: Signed) -> None:
    """The editor recorded `signingCredential.untrusted` for the AI parent (signing used no
    anchors); the reader's own delta replaces it when the parent's CA is trusted now."""
    anchors = signed.trusted.ca_pem + signed.other.ca_pem
    result = read_c2pa(signed.edited_ai_other, JPEG, trust_anchors_pem=anchors)
    (parent,) = result.ingredients
    assert parent.failure_codes == []


def test_a_photo_with_an_ai_component_keeps_both_relationships(signed: Signed) -> None:
    result = trusted_read(signed.composite, signed)
    assert result.validation_state == "Trusted"
    assert result.active is not None
    by_relationship = {i.relationship: i for i in result.ingredients}
    assert set(by_relationship) == {"parentOf", "componentOf"}
    photo, part = by_relationship["parentOf"], by_relationship["componentOf"]
    assert {photo.parent_label, part.parent_label} == {result.active.label}
    assert [a.digital_source_type for a in photo.actions] == [CAPTURE]
    assert [a.digital_source_type for a in part.actions] == [AI]
    assert photo.failure_codes == []
    assert "signingCredential.untrusted" in part.failure_codes
    assert result.active.ingredients_without_manifest == []


def test_an_ingredient_without_a_manifest_is_listed_by_relationship(
    signed: Signed, media: MediaFixtures, tmp_path: Path
) -> None:
    edited = sign(
        media.camera,
        tmp_path / "from_plain.jpg",
        signed.trusted,
        [
            actions(
                {"action": "c2pa.opened", "parameters": {"ingredientIds": ["plain"]}},
                {"action": "c2pa.edited"},
            )
        ],
        ingredients=[
            ({"title": "plain.jpg", "relationship": "parentOf", "label": "plain"}, media.camera)
        ],
    )
    result = trusted_read(edited, signed)
    assert result.active is not None
    assert result.active.ingredients_without_manifest == ["parentOf"]
    assert result.ingredients == []


# --- unit tests of normalisation --------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "offset", "expected"),
    [
        ("2024-05-17T14:32:10+02:00", None, "2024-05-17T14:32:10+02:00"),
        ("2024-05-17T14:32:10Z", None, "2024-05-17T14:32:10Z"),
        ("2024-05-17T14:32:10.123+02:00", None, "2024-05-17T14:32:10.123+02:00"),
        ("2024:05:17 14:32:10", "+02:00", "2024-05-17T14:32:10+02:00"),
        ("2024:05:17 14:32:10", None, "2024:05:17 14:32:10"),
        ("2024-05-17T14:32:10", None, "2024:05:17 14:32:10"),
        ("2024-05-17T14:32:10", "-05:00", "2024-05-17T14:32:10-05:00"),
    ],
)
def test_capture_time_is_normalised(value: str, offset: str | None, expected: str) -> None:
    cuts = c2pa_read._Cuts()
    assert c2pa_read._capture_time(cuts, value, offset) == expected
    assert cuts.dropped == 0


@pytest.mark.parametrize(
    "value", ["2024:02:30 10:00:00", "2024-05-17T25:00:00+02:00", "yesterday", 1715949130, ""]
)
def test_capture_time_that_is_no_real_time_is_dropped(value: object) -> None:
    cuts = c2pa_read._Cuts()
    assert c2pa_read._capture_time(cuts, value, None) is None
    assert cuts.dropped == 1


@pytest.mark.parametrize(
    ("value", "refs", "expected"),
    [
        ("46,12.0N", "NS", 46.2),
        ("46,12,30N", "NS", 46.2083333),
        ("33,51.6S", "NS", -33.86),
        ("6,9.0E", "EW", 6.15),
        ("122,25.2W", "EW", -122.42),
    ],
)
def test_gps_is_parsed_from_the_xmp_form(value: str, refs: str, expected: float) -> None:
    cuts = c2pa_read._Cuts()
    assert c2pa_read._gps(cuts, value, refs, 90.0 if refs == "NS" else 180.0) == expected
    assert cuts.dropped == 0


@pytest.mark.parametrize("value", ["46,12.0E", "46.2", "91,0.0N", "46,61.0N", 46.2, "46,12.0N\n"])
def test_unparsable_gps_is_dropped(value: object) -> None:
    cuts = c2pa_read._Cuts()
    assert c2pa_read._gps(cuts, value, "NS", 90.0) is None
    assert cuts.dropped == 1


def test_failure_codes_are_sorted_deduplicated_and_capped() -> None:
    cuts = c2pa_read._Cuts()
    entries = [{"code": f"code.n{i:03d}"} for i in range(MAX_ACTIONS, -1, -1)]
    codes = cuts.codes([*entries, {"code": "code.n000"}, {"code": "bad code"}, "not a dict"])
    assert codes == sorted(codes)
    assert len(codes) == len(set(codes)) == MAX_ACTIONS
    assert (cuts.truncated, cuts.dropped) == (True, 2)  # the bad code and the non-mapping


# --- review follow-ups: chain health, settings behaviour, text limits, crafted stores ---------


def test_a_failure_the_reader_finds_in_a_recorded_clean_ingredient_is_reported(
    signed: Signed,
) -> None:
    """The editor trusted the AI parent's CA and recorded it clean; with the bundled (here: test)
    anchors the reader's delta brings `signingCredential.untrusted` back."""
    result = trusted_read(signed.recorded_trusted, signed)
    (parent,) = result.ingredients
    assert "signingCredential.untrusted" in parent.failure_codes
    assert "signingCredential.untrusted" in result.failure_codes


def test_a_trusted_store_can_hold_a_failing_ingredient(signed: Signed) -> None:
    """Pins the meaning of `validation_state`: the SDK reports `Trusted` although the parent
    recorded the ingredient as untrusted; chain health comes from each summary's codes, and the
    store-level codes include them."""
    result = trusted_read(signed.edited_ai_other, signed)
    assert result.validation_state == "Trusted"
    (parent,) = result.ingredients
    assert "signingCredential.untrusted" in parent.failure_codes
    assert "signingCredential.untrusted" in result.failure_codes


@pytest.mark.parametrize(
    ("change", "section"),
    [
        ({"remote_manifest_fetch": True}, "verify"),  # the host allow-list alone blocks it
        ({"allowed_network_hosts": None, "allow_redirects": True}, "core"),  # fetch flag alone
    ],
)
def test_each_network_setting_alone_keeps_the_sdk_offline(
    signed: Signed,
    media: MediaFixtures,
    tmp_path: Path,
    local_server: tuple[str, list[str]],
    change: dict[str, object],
    section: str,
) -> None:
    base, requests = local_server
    remote = sign(
        media.camera,
        tmp_path / "remote.jpg",
        signed.trusted,
        [actions({"action": "c2pa.created", "digitalSourceType": CAPTURE})],
        remote_url=f"{base}/manifest.c2pa",
    )
    settings = c2pa_settings(signed.trusted.ca_pem, None)
    settings[section] = {
        key: value for key, value in {**settings[section], **change}.items() if value is not None
    }
    context = c2pa.Context.from_dict(settings)
    with context, remote.open("rb") as stream, pytest.raises(c2pa.C2paError):
        c2pa.Reader(JPEG, stream, None, context)
    assert requests == []


def test_long_manifest_text_is_cut_to_300_characters(
    signed: Signed, media: MediaFixtures, tmp_path: Path
) -> None:
    long_text = "x" * 400
    path = sign(
        media.camera,
        tmp_path / "long.jpg",
        signed.trusted,
        [
            actions(
                {"action": "c2pa.created", "digitalSourceType": CAPTURE, "softwareAgent": long_text}
            )
        ],
        generator=long_text,
    )
    result = trusted_read(path, signed)
    assert result.active is not None
    agent = result.active.actions[0].software_agent
    assert agent is not None
    assert agent.text == "x" * 300
    assert result.active.claim_generator is not None
    assert len(result.active.claim_generator.text) == 300
    assert result.truncated is True


def _crafted(manifests: dict[str, object], deltas: list[object]) -> C2paResult:
    store = {
        "active_manifest": "urn:c2pa:active",
        "manifests": manifests,
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": deltas},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": "0" * 64}
    return c2pa_read._summarise(store, "Trusted", True, None, c2pa_read._Cuts(), common)


def test_crafted_store_hides_no_ingredient_and_no_delta_failure() -> None:
    created = {"label": "c2pa.actions", "data": {"actions": [{"action": "c2pa.created"}]}}
    result = _crafted(
        {
            "urn:c2pa:active": {
                "assertions": [created],
                "ingredients": [
                    {"relationship": "parentOf", "active_manifest": "bad label!"},
                    {"relationship": "madeUp", "active_manifest": "urn:c2pa:child", "label": "i"},
                ],
            },
            "bad label!": {"assertions": [created]},
            "urn:c2pa:child": {"assertions": [created]},
        },
        [
            {
                "ingredientAssertionURI": "somewhere else",
                "validationDeltas": {"failure": [{"code": "claimSignature.mismatch"}]},
            }
        ],
    )
    assert result.active is not None
    assert result.active.ingredients_without_manifest == ["parentOf"]
    assert [(i.label, i.relationship) for i in result.ingredients] == [("urn:c2pa:child", "other")]
    assert "claimSignature.mismatch" in result.failure_codes
    assert result.dropped == 3  # the bad label, the unknown relationship, the unattributed delta


def test_source_types_of_refused_and_surplus_actions_still_count() -> None:
    many = [{"action": "c2pa.edited"}] * MAX_ACTIONS
    surplus = {"action": "c2pa.edited", "digitalSourceType": AI}
    refused = {"action": "Not An Action", "digitalSourceType": AI_COMPOSITE}
    actions_data = {"actions": [{"action": "c2pa.created"}, refused, *many, surplus]}
    result = _crafted(
        {"urn:c2pa:active": {"assertions": [{"label": "c2pa.actions.v2", "data": actions_data}]}},
        [],
    )
    assert result.source_types == sorted([AI, AI_COMPOSITE])
    assert result.truncated is True


def test_a_recorded_failure_stays_unless_the_reader_reports_its_opposite() -> None:
    url = "self#jumbf=/c2pa/urn:c2pa:child/c2pa.signature"
    ingredient = {
        "validation_results": {
            "activeManifest": {
                "failure": [
                    {"code": "signingCredential.untrusted", "url": url},
                    {"code": "signingCredential.revoked", "url": url},
                ]
            }
        }
    }
    delta: tuple[list[object], list[object]] = (
        [{"code": "signingCredential.trusted", "url": url}],
        [],
    )
    failures = c2pa_read._ingredient_failures(ingredient, delta)
    assert [f["code"] for f in failures] == ["signingCredential.revoked"]


# --- Real-file summaries (M2-13) ---------------------------------------------------------------


def _delta(parent: str, ingredient: str, *failures: str) -> dict[str, object]:
    return {
        "ingredientAssertionURI": f"self#jumbf=/c2pa/{parent}/c2pa.assertions/{ingredient}",
        "validationDeltas": {
            "success": [{"code": "ingredient.manifest.validated"}],
            "failure": [{"code": code} for code in failures],
        },
    }


def _active(*actions: str, ingredients: list[object] | None = None) -> dict[str, object]:
    data = {"actions": [{"action": name} for name in actions]}
    return {
        "assertions": [{"label": "c2pa.actions.v2", "data": data}],
        "ingredients": ingredients or [],
    }


def test_a_capitalised_action_is_kept_under_its_own_name() -> None:
    result = _crafted({"urn:c2pa:active": _active("c2pa.created", "c2pa.adjustedColor")}, [])
    assert result.active is not None
    assert [a.action for a in result.active.actions] == ["c2pa.created", "c2pa.adjustedColor"]
    assert result.dropped == 0


@pytest.mark.parametrize("name", ["c2pa.adjusted Color", "c2pa.edited\x00", "a" * 65, ""])
def test_an_action_name_outside_the_pattern_is_still_refused(name: str) -> None:
    result = _crafted({"urn:c2pa:active": _active("c2pa.created", name)}, [])
    assert result.active is not None
    assert [a.action for a in result.active.actions] == ["c2pa.created"]
    assert result.dropped == 1


def test_capitals_name_another_action() -> None:
    result = _crafted({"urn:c2pa:active": _active("c2pa.Created")}, [])
    assert result.active is not None
    assert [a.action for a in result.active.actions] == ["c2pa.Created"]


def _plain_component(label: object = "c2pa.ingredient.v3") -> dict[str, object]:
    return {"relationship": "componentOf", "label": label}


def test_a_clean_delta_of_an_ingredient_without_a_manifest_is_not_dropped() -> None:
    result = _crafted(
        {"urn:c2pa:active": _active("c2pa.created", ingredients=[_plain_component()])},
        [_delta("urn:c2pa:active", "c2pa.ingredient.v3")],
    )
    assert result.active is not None
    assert result.active.ingredients_without_manifest == ["componentOf"]
    assert result.failure_codes == []
    assert result.dropped == 0


def test_a_failing_delta_of_an_ingredient_without_a_manifest_stays_dropped() -> None:
    result = _crafted(
        {"urn:c2pa:active": _active("c2pa.created", ingredients=[_plain_component()])},
        [_delta("urn:c2pa:active", "c2pa.ingredient.v3", "assertion.dataHash.mismatch")],
    )
    assert result.failure_codes == ["assertion.dataHash.mismatch"]
    assert result.dropped == 1


@pytest.mark.parametrize(
    ("ingredients", "uri_parent", "uri_ingredient"),
    [
        # An unexpected URI: attributed to no ingredient.
        ([_plain_component()], "urn:c2pa:active", "other"),
        # A delta for a manifest that is not summarised.
        ([_plain_component()], "urn:c2pa:nowhere", "c2pa.ingredient.v3"),
        # An ingredient without a label of its own.
        ([_plain_component(None)], "urn:c2pa:active", "None"),
        # An ingredient past the limit, which is not summarised.
        (
            [_plain_component(f"c2pa.ingredient.v3__{i}") for i in range(MAX_INGREDIENTS)]
            + [_plain_component("c2pa.ingredient.v3__last")],
            "urn:c2pa:active",
            "c2pa.ingredient.v3__last",
        ),
        # An ingredient that names a manifest the store does not hold.
        (
            [{**_plain_component(), "active_manifest": "urn:c2pa:missing"}],
            "urn:c2pa:active",
            "c2pa.ingredient.v3",
        ),
    ],
    ids=["unexpected-uri", "unsummarised-parent", "no-label", "past-limit", "missing-manifest"],
)
def test_a_clean_delta_that_no_plain_ingredient_takes_stays_dropped(
    ingredients: list[object], uri_parent: str, uri_ingredient: str
) -> None:
    result = _crafted(
        {"urn:c2pa:active": _active("c2pa.created", ingredients=ingredients)},
        [_delta(uri_parent, uri_ingredient)],
    )
    assert result.dropped == 1


# --- M4-08: action templates whose `action` is not a string (ADR-0022 section 3) -----------


def _templated(*templates: object, created: dict[str, object] | None = None) -> C2paResult:
    data = {
        "templates": list(templates),
        "actions": [created if created is not None else {"action": "c2pa.created"}],
    }
    assertion = {"label": "c2pa.actions.v2", "data": data}
    return _crafted({"urn:c2pa:active": {"assertions": [assertion]}}, [])


@pytest.mark.parametrize(
    "template",
    [
        {"action": 7, "digitalSourceType": AI},
        {"digitalSourceType": AI},
        {"action": {"name": "*"}, "digitalSourceType": AI},
    ],
    ids=["int", "missing", "object"],
)
def test_a_template_without_a_string_action_is_dropped_and_sets_no_default(
    template: dict[str, object],
) -> None:
    result = _templated(template)
    assert result.dropped == 1
    assert result.active is not None
    assert [a.digital_source_type for a in result.active.actions] == [None]
    assert result.source_types == [AI]  # still blocks capture


def test_a_star_and_a_named_template_still_set_defaults() -> None:
    star = _templated({"action": "*", "digitalSourceType": AI})
    assert star.dropped == 0
    assert star.active is not None
    assert star.active.actions[0].digital_source_type == AI
    named = _templated(
        {"action": "c2pa.edited", "digitalSourceType": CAPTURE},
        {"action": 7, "digitalSourceType": AI},
        created={"action": "c2pa.edited"},
    )
    assert named.dropped == 1
    assert named.active is not None
    assert named.active.actions[0].digital_source_type == CAPTURE
    assert named.source_types == sorted([AI, CAPTURE])


def test_a_malformed_template_does_not_override_a_later_star_template() -> None:
    result = _templated(
        {"action": 7, "digitalSourceType": AI}, {"action": "*", "digitalSourceType": CAPTURE}
    )
    assert result.active is not None
    assert result.active.actions[0].digital_source_type == CAPTURE
    assert result.dropped == 1


def test_signed_capture_with_retired_or_composite_types_keeps_them_in_source_types(
    signed: Signed, tmp_path: Path, media: MediaFixtures
) -> None:
    """The signing SDK accepts every IPTC term; the reader keeps each one as signed."""
    terms = [SOURCE_TYPE + t for t in ("minorHumanEdits", "composite", "compositeSynthetic")]
    entries = [{"action": "c2pa.created", "digitalSourceType": CAPTURE}] + [
        {"action": "c2pa.edited", "digitalSourceType": term} for term in terms
    ]
    path = sign(media.camera, tmp_path / "terms.jpg", signed.trusted, [actions(*entries)])
    result = trusted_read(path, signed)
    assert result.validation_state == "Trusted"
    assert result.dropped == 0
    assert result.source_types == sorted([CAPTURE, *terms])


@pytest.mark.parametrize(
    "data",
    [
        {"actions": [{"action": "c2pa.created"}], "templates": {"action": "*"}},
        {"actions": {"action": "c2pa.created", "digitalSourceType": CAPTURE}},
        {"actions": [{"action": "c2pa.created"}], "templates": "c2pa.edited"},
        "not an object",
        None,
    ],
    ids=["templates-object", "actions-object", "templates-text", "data-text", "data-null"],
)
def test_an_actions_assertion_with_a_malformed_container_is_dropped(data: object) -> None:
    """M4-08 audit: a container that is present but not an array (or data that is not an
    object) is refused, not read as empty, so the types it may hold cannot go unseen."""
    assertion = {"label": "c2pa.actions.v2", "data": data}
    assert _crafted({"urn:c2pa:active": {"assertions": [assertion]}}, []).dropped == 1


def test_null_containers_read_as_absent() -> None:
    data = {"actions": [{"action": "c2pa.created"}], "templates": None}
    assertion = {"label": "c2pa.actions.v2", "data": data}
    assert _crafted({"urn:c2pa:active": {"assertions": [assertion]}}, []).dropped == 0
