"""Tests for the `dwtDct` decoder port `irr_common/watermark.py` (task M4-04).

The port's decoder is checked against the test-only port of the encoder
(`tests/watermark_encoder.py`) on textured seeded pictures, and, once they are recorded, against
reference pictures encoded by `invisible-watermark` 0.2.0 itself
(`tests/fixtures/watermarks/`, `record.py`; AC1-AC3).
"""

import io
import json
from dataclasses import fields
from pathlib import Path

import cv2
import numpy as np
import pytest
from irr_common import watermark as wm
from irr_common.aigen_model import load_rules
from PIL import Image

from tests.fixtures.make_fixtures import MediaFixtures
from tests.watermark_encoder import PAYLOADS, encode, seeded_picture

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "watermarks"
MANIFEST = FIXTURES / "manifest.json"
# (rule, seed, width, height) that the port decodes with 0 bit errors (record.py uses them).
PORT_PICTURES = (("sd-v1", 7, 384, 384), ("sdxl-diffusers", 1, 256, 256), ("flux", 1, 256, 256))
RULES = {rule.id: rule for rule in load_rules().rules}
needs_reference = pytest.mark.skipif(
    not MANIFEST.is_file(),
    reason="reference fixtures not recorded yet: run tests/fixtures/watermarks/record.py "
    "(M4-04, needs the maintainer: it runs invisible-watermark 0.2.0 code)",
)


def bgr_of(rgb: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(rgb[:, :, ::-1])


def payload(rule: str) -> str:
    return "".join(str(b) for b in PAYLOADS[rule])


def decode(bgr: np.ndarray, rule: str) -> list[int] | None:
    return wm.votes(bgr).bits(len(PAYLOADS[rule]))


# --- the building blocks ---------------------------------------------------------------------


def test_haar_ll_is_the_scaled_sum_of_each_2x2_block() -> None:
    data = np.random.default_rng(3).integers(0, 256, (24, 40)).astype(np.float64)
    expected = (data[0::2, 0::2] + data[0::2, 1::2] + data[1::2, 0::2] + data[1::2, 1::2]) / 2
    assert np.allclose(wm.haar_ll(data), expected, atol=1e-12)


def test_blocks_are_read_row_major_with_16_coefficients() -> None:
    picture = np.zeros((32, 48, 3), dtype=np.uint8)
    blocks = wm.ll_blocks(picture)
    assert blocks.shape == ((32 // 2 // 4) * (48 // 2 // 4), 16)


def test_bits_hex_pads_on_the_left() -> None:
    assert wm.bits_hex([1, 0, 1, 1]) == "b"
    assert wm.bits_hex([int(b) for b in payload("sdxl-diffusers")]) == "b3ec907bb19e"
    assert wm.bits_hex([int(b) for b in payload("flux")]) == "2afe879cf52e"
    assert wm.bits_hex([1]) == "1"


def test_bit_errors_is_the_hamming_distance() -> None:
    assert wm.bit_errors([1, 0, 1], "101") == 0
    assert wm.bit_errors([0, 1, 1], "101") == 2


def test_the_table_holds_the_three_payloads() -> None:
    assert {rule: (len(r.payload), r.max_bit_errors) for rule, r in RULES.items()} == {
        "flux": (46, 2),
        "sd-v1": (136, 4),
        "sdxl-diffusers": (48, 2),
    }
    for rule, r in RULES.items():
        assert r.payload == payload(rule)
    assert bytes(np.packbits([int(b) for b in RULES["sd-v1"].payload])) == b"StableDiffusionV1"


# --- the port, both ways (AC1 and AC3 on port-encoded pictures) ------------------------------


@pytest.mark.parametrize(("rule", "seed", "width", "height"), PORT_PICTURES)
def test_the_port_decodes_what_the_port_encodes(
    rule: str, seed: int, width: int, height: int
) -> None:
    bgr = bgr_of(seeded_picture(seed, width, height))
    encoded = encode(bgr.copy(), PAYLOADS[rule])
    bits = decode(encoded, rule)
    assert bits is not None
    assert wm.bit_errors(bits, payload(rule)) == 0
    for other in PAYLOADS:  # and only its own rule matches
        if other == rule:
            continue
        other_bits = decode(encoded, other)  # None: too small for that payload, no match
        if other_bits is not None:
            assert wm.bit_errors(other_bits, payload(other)) > RULES[other].max_bit_errors


@pytest.mark.parametrize(("rule", "seed", "width", "height"), PORT_PICTURES)
def test_a_png_round_trip_keeps_every_bit(rule: str, seed: int, width: int, height: int) -> None:
    encoded = encode(bgr_of(seeded_picture(seed, width, height)), PAYLOADS[rule])
    buffer = io.BytesIO()
    Image.fromarray(bgr_of(encoded), "RGB").save(buffer, "PNG")
    stored = bgr_of(np.asarray(Image.open(buffer).convert("RGB")))
    bits = decode(stored, rule)
    assert bits is not None
    assert wm.bit_errors(bits, payload(rule)) == 0


# --- AC5: too small --------------------------------------------------------------------------


def test_a_64px_picture_is_too_small_for_every_rule() -> None:
    votes = wm.votes(bgr_of(seeded_picture(1, 64, 64)))
    assert all(votes.bits(len(PAYLOADS[rule])) is None for rule in PAYLOADS)


# --- AC4: no match on unwatermarked pictures -------------------------------------------------

# The smallest bit errors seen per rule on unwatermarked pictures (the seeded pictures below and
# every image fixture of the suite), recorded in the spec's Decisions; far above every limit.
SMALLEST_ERRORS = {"flux": 15, "sd-v1": 55, "sdxl-diffusers": 13}


def smallest_errors(pictures: list[np.ndarray]) -> dict[str, int]:
    found: dict[str, int] = {}
    for bgr in pictures:
        for order in (bgr, np.ascontiguousarray(bgr[:, :, ::-1])):
            votes = wm.votes(order)
            for rule in PAYLOADS:
                bits = votes.bits(len(PAYLOADS[rule]))
                if bits is not None:
                    errors = wm.bit_errors(bits, payload(rule))
                    found[rule] = min(found.get(rule, errors), errors)
    return found


def test_unwatermarked_pictures_never_match(media: MediaFixtures) -> None:
    seeded = [
        bgr_of(seeded_picture(seed, w, h, texture))
        for seed in range(1, 9)
        for (w, h) in ((320, 288), (512, 512))
        for texture in (2.0, 30.0)
    ]
    suite = []
    for field in fields(media):
        value = getattr(media, field.name)
        if isinstance(value, Path) and value.suffix.lower() in (".jpg", ".png"):
            suite.append(bgr_of(np.asarray(Image.open(value).convert("RGB"))))
    found = smallest_errors(seeded + suite)
    for rule, errors in found.items():
        assert errors > RULES[rule].max_bit_errors, rule
    assert found == SMALLEST_ERRORS


# --- channel order (Diffusers 0.19-0.27) -----------------------------------------------------


def test_a_payload_embedded_in_rgb_order_is_found_with_red_and_blue_swapped() -> None:
    rgb = seeded_picture(1, 384, 384)
    embedded_as_rgb = encode(np.ascontiguousarray(rgb), PAYLOADS["sdxl-diffusers"])
    stored_bgr = bgr_of(embedded_as_rgb)  # the file holds the RGB array as RGB pixels
    as_stored = decode(stored_bgr, "sdxl-diffusers")
    swapped = decode(np.ascontiguousarray(stored_bgr[:, :, ::-1]), "sdxl-diffusers")
    assert as_stored is not None
    assert swapped is not None
    assert wm.bit_errors(swapped, payload("sdxl-diffusers")) == 0
    assert wm.bit_errors(as_stored, payload("sdxl-diffusers")) > 2


# --- AC1-AC3 on the reference pictures (recorded with invisible-watermark 0.2.0) -------------


def manifest() -> list[dict[str, object]]:
    pictures: list[dict[str, object]] = json.loads(MANIFEST.read_text("utf-8"))["pictures"]
    return pictures


@needs_reference
def test_each_reference_png_decodes_to_its_own_payload() -> None:
    for entry in manifest():
        name = entry.get("file")
        if not isinstance(name, str) or not name.endswith(".png"):
            continue
        rule = str(entry["rule"])
        stored = bgr_of(np.asarray(Image.open(FIXTURES / name).convert("RGB")))
        if entry["order"] == "rgb":
            stored = np.ascontiguousarray(stored[:, :, ::-1])
        bits = decode(stored, rule)
        assert bits is not None
        assert wm.bit_errors(bits, payload(rule)) == 0, name
        assert "".join(map(str, bits)) == entry["reference_bits"], name
        for other in PAYLOADS:  # and only its own rule matches
            other_bits = decode(stored, other)
            if other != rule and other_bits is not None:
                assert wm.bit_errors(other_bits, payload(other)) > RULES[other].max_bit_errors


@needs_reference
def test_each_reference_jpeg_decodes_as_the_reference_reads_it() -> None:
    """AC2: the bits the reference decoder reads from each quality-90 copy; their bit errors are
    recorded in the spec's Decisions, and whether they match follows from the rule table."""
    for entry in manifest():
        name = entry.get("file")
        if not isinstance(name, str) or not name.endswith(".jpg"):
            continue
        rule = str(entry["rule"])
        stored = bgr_of(np.asarray(Image.open(FIXTURES / name).convert("RGB")))
        bits = decode(stored, rule)
        assert bits is not None
        assert "".join(map(str, bits)) == entry["reference_bits"], name
        errors = wm.bit_errors(bits, payload(rule))
        assert errors == JPEG_Q90_BIT_ERRORS.get(rule), (name, errors)


# AC2: bit errors of each reference JPEG (quality 90), filled in when the fixtures are recorded
# (spec Decisions); a value above the rule's max_bit_errors means no match.
JPEG_Q90_BIT_ERRORS: dict[str, int] = {}


@needs_reference
def test_the_port_encoder_and_the_reference_agree() -> None:
    for entry in manifest():
        if entry.get("file") is not None or entry.get("input") == "float32":
            continue
        rule = str(entry["rule"])
        size = entry["size"]
        assert isinstance(size, list)
        seed = entry["seed"]
        assert isinstance(seed, int)
        encoded = encode(bgr_of(seeded_picture(seed, size[0], size[1])), PAYLOADS[rule])
        bits = decode(encoded, rule)
        assert bits is not None
        assert "".join(map(str, bits)) == entry["reference_bits_of_port"], rule
        assert entry["port_equals_reference"] is True, rule


def test_the_reference_fixtures_stay_under_1_mib() -> None:
    total = sum(p.stat().st_size for p in FIXTURES.glob("*") if p.suffix in (".png", ".jpg"))
    assert total < 1024 * 1024


def test_cv2_converts_as_the_reference_expects() -> None:
    """The decoder relies on OpenCV's BGR-to-YUV conversion, as the reference does."""
    pixel = np.array([[[10, 200, 30]]], dtype=np.uint8)
    yuv = cv2.cvtColor(pixel, cv2.COLOR_BGR2YUV)
    assert yuv[0, 0, 1] == 70  # U of an 8-bit picture: offset 128 (a float picture: 0.5)
