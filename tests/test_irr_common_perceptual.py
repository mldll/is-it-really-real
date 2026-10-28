"""Tests for irr_common.perceptual: pHash, dHash, Hamming distance (M2-01 criteria 1-3)."""

import sys
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from irr_common.media import open_image
from irr_common.perceptual import ImageHashes, dhash, hamming, image_hashes, phash
from PIL import Image

from tests.fixtures.make_fixtures import MediaFixtures, make_scene

IMAGE_FIXTURES = (
    "camera",
    "resized",
    "crop",
    "recompressed",
    "edited",
    "different",
    "no_meta",
    "ai_tagged",
)
HEX16 = st.text(alphabet="0123456789abcdef", min_size=16, max_size=16)


def fixture_path(media: MediaFixtures, name: str) -> Path:
    path = getattr(media, name)
    assert isinstance(path, Path)
    return path


@pytest.mark.skipif(sys.version_info < (3, 12), reason="ImageHash needs scipy (Python >= 3.12)")
@pytest.mark.parametrize("name", IMAGE_FIXTURES)
def test_hashes_equal_imagehash_on_every_fixture(media: MediaFixtures, name: str) -> None:
    imagehash = pytest.importorskip("imagehash")
    image = open_image(fixture_path(media, name))
    assert phash(image) == str(imagehash.phash(image))
    assert dhash(image) == str(imagehash.dhash(image))


@pytest.mark.skipif(sys.version_info < (3, 12), reason="ImageHash needs scipy (Python >= 3.12)")
@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "P", "CMYK"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_hashes_equal_imagehash_across_modes_and_sizes(mode: str, seed: int) -> None:
    imagehash = pytest.importorskip("imagehash")
    size = [(37, 23), (640, 480), (9, 8)][seed - 1]
    image = Image.fromarray(make_scene(seed, (640, 480)), "RGB").resize(size).convert(mode)
    assert phash(image) == str(imagehash.phash(image))
    assert dhash(image) == str(imagehash.dhash(image))


def test_hashes_are_16_lowercase_hex_digits(media: MediaFixtures) -> None:
    image = open_image(media.camera)
    hashes = image_hashes(image)
    assert hashes == ImageHashes(phash=phash(image), dhash=dhash(image))
    for value in (hashes.phash, hashes.dhash):
        assert len(value) == 16
        assert value == value.lower()
        int(value, 16)


def test_known_dhash_values() -> None:
    # A 9x8 image is not resampled, so the bits follow the pixels directly.
    assert dhash(Image.new("L", (9, 8), 128)) == "0000000000000000"
    rising = np.tile(np.arange(9, dtype=np.uint8) * 20, (8, 1))
    assert dhash(Image.fromarray(rising, "L")) == "ffffffffffffffff"
    # Each row rises once, from column 3 to column 4: bit 3 of 8 (0b00010000) in every row.
    step = np.zeros((8, 9), dtype=np.uint8)
    step[:, 4:] = 255
    assert dhash(Image.fromarray(step, "L")) == "1010101010101010"


def test_copies_are_close_and_unrelated_image_is_far(media: MediaFixtures) -> None:
    # Properties of the fixtures, not thresholds of a rule (M3-00 sets matching thresholds).
    camera = phash(open_image(media.camera))
    for copy in (media.resized, media.recompressed, media.no_meta):
        assert hamming(camera, phash(open_image(copy))) <= 6, copy.name
    assert hamming(camera, phash(open_image(media.different))) > 20


def test_hamming_known_values() -> None:
    assert hamming("0000000000000000", "0000000000000000") == 0
    assert hamming("0000000000000000", "ffffffffffffffff") == 64
    assert hamming("8000000000000001", "0000000000000000") == 2
    assert hamming("ABCDEF", "abcdef") == 0


@given(HEX16, HEX16)
def test_hamming_is_symmetric_and_zero_only_for_equal(a: str, b: str) -> None:
    assert hamming(a, b) == hamming(b, a)
    assert hamming(a, a) == 0
    assert (hamming(a, b) == 0) == (a == b)
    assert 0 <= hamming(a, b) <= 64


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("0" * 16, "0" * 15),
        ("0" * 16, "0" * 17),
        ("", ""),
        ("0" * 15 + "g", "0" * 16),
        ("0x" + "0" * 14, "0" * 16),
        ("0" * 15 + "_", "0" * 16),
        (" " + "0" * 15, "0" * 16),
        ("+" + "0" * 15, "0" * 16),
        ("\u0660" * 16, "0" * 16),  # Arabic-Indic zeros: int() accepts them, they are not hex
    ],
)
def test_hamming_rejects_mismatched_or_non_hex(a: str, b: str) -> None:
    with pytest.raises(ValueError, match="hash"):
        hamming(a, b)
