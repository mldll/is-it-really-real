"""Tests for `revsearch.py` manual mode: search links and result import (task M3-01)."""

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

import board
import pytest
import revsearch
from irr_common import metadata, revsearch_common
from irr_common.board_gates import declared_families, registered_schemas
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.gates import revsearch as revsearch_gates
from irr_common.hashing import sha256_file
from irr_common.media import open_image
from irr_common.outputs import recorded_output, traces_to_subject
from irr_common.revsearch_model import RevsearchResult
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import SCRIPTS_DIR, requires_tool
from tests.fixtures.make_fixtures import MediaFixtures

ENGINES = ["google-lens", "bing", "yandex", "tineye"]
# The first bytes of an MP4 file: enough for the sniffer, not a playable video.
FAKE_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64


def cli(
    main: Callable[[list[str] | None], int], argv: list[str], capsys: Any
) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def make_run(tmp_path: Path, subjects: list[Path], capsys: Any) -> RunDir:
    target = tmp_path / "20260101T000000Z-0000000a"
    argv = ["init", "--run", str(target), "--context", "a picture"]
    for subject in subjects:
        argv += ["--subject", str(subject)]
    code, _, err = cli(board.main, argv, capsys)
    assert code == 0, err
    return RunDir.open(target)


def envelope(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def result_of(path: Path) -> RevsearchResult:
    return RevsearchResult.model_validate(envelope(path)["result"])


def only_output(run: RunDir, pattern: str) -> Path:
    found = sorted(run.path.glob(pattern))
    assert len(found) == 1, found
    return found[0]


@pytest.fixture
def image_run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    return make_run(tmp_path, [media.camera], capsys)


def mean_abs_diff(a: Image.Image, b: Image.Image) -> float:
    """Mean absolute difference of two pictures in RGB, the second resized to the first."""
    left = a.convert("RGB")
    right = b.convert("RGB").resize(left.size)
    pairs = zip(left.tobytes(), right.tobytes(), strict=True)
    return sum(abs(x - y) for x, y in pairs) / (left.size[0] * left.size[1] * 3)


def write_results(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "results.txt"
    path.write_text(text, encoding="utf-8")
    return path


# --- links (AC1, AC2) ---------------------------------------------------------------------------


def test_links_writes_a_metadata_free_copy_and_upload_pages(
    image_run: RunDir, media: MediaFixtures, capsys: Any
) -> None:
    code, out, err = cli(revsearch.main, ["links", "--run", str(image_run.path)], capsys)
    assert code == 0, err
    result = result_of(only_output(image_run, "search/revsearch-links-*.json"))
    assert result.upload is not None
    upload = image_run.path / result.upload.path
    assert result.upload.path.startswith("search/upload/")
    assert sha256_file(upload) == result.upload.sha256
    assert [(link.engine, link.mode) for link in result.links] == [
        (engine, "upload_page") for engine in ENGINES
    ]
    assert result.candidates == []
    # The camera fixture carries GPS and camera EXIF; the copy carries no metadata at all.
    assert metadata.read_metadata(media.camera, exiftool=None).capture.gps_lat is not None
    copy_meta = metadata.read_metadata(upload, exiftool=None)
    assert copy_meta.capture.gps_lat is None
    assert copy_meta.capture.datetime_original is None
    # The copy shows the subject's pixels (JPEG noise only), not just any picture.
    assert mean_abs_diff(open_image(upload), open_image(media.camera)) < 4
    with Image.open(upload) as img:
        assert not img.getexif()
        assert "icc_profile" not in img.info
        assert "xmp" not in img.info
        assert max(img.size) <= 2048
    assert result.upload.path in out


def test_links_with_an_image_url_gives_search_by_url_links(image_run: RunDir, capsys: Any) -> None:
    url = "https://example.org/a%20picture.jpg?x=1&y=2"
    code, _, err = cli(
        revsearch.main, ["links", "--run", str(image_run.path), "--image-url", url], capsys
    )
    assert code == 0, err
    result = result_of(only_output(image_run, "search/revsearch-links-*.json"))
    assert [link.mode for link in result.links] == ["by_url"] * 4
    for link in result.links:
        assert quote(url, safe="") in link.url
        assert " " not in link.url


def test_links_for_a_video_uses_its_first_keyframe_and_needs_keyframes(
    tmp_path: Path, capsys: Any
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(FAKE_MP4)
    run = make_run(tmp_path, [video], capsys)
    code, _, err = cli(revsearch.main, ["links", "--run", str(run.path)], capsys)
    assert code == 2
    assert "keyframes" in err


@requires_tool("ffmpeg", "ffprobe")
def test_links_for_a_real_video_copies_the_first_keyframe(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    import intake

    assert media.video is not None
    run = make_run(tmp_path, [media.video], capsys)
    code, _, err = cli(intake.main, ["--run", str(run.path)], capsys)
    assert code == 0, err
    code, _, err = cli(revsearch.main, ["links", "--run", str(run.path)], capsys)
    assert code == 0, err
    doc = envelope(only_output(run, "search/revsearch-links-*.json"))
    result = RevsearchResult.model_validate(doc["result"])
    keyframes = only_output(run, "intake/keyframes/*/keyframes.json")
    assert run.relative(keyframes) in [ref["path"] for ref in doc["inputs"]]
    first = envelope(keyframes)["result"]["frames"][0]["path"]
    assert result.upload is not None
    copy = open_image(run.path / result.upload.path)
    frame = open_image(run.path / first)
    assert copy.size == frame.size
    assert mean_abs_diff(copy, frame) < 4


# --- import (AC3, AC4) --------------------------------------------------------------------------


RESULTS = (
    "# copied from Google Lens\n"
    "\n"
    "HTTPS://Example.ORG/news/2019/photo.html#comments\thttps://cdn.example.org/p.jpg\n"
    "not a url\n"
    "https://www.example.net/post/1\n"
    "ftp://example.com/file\n"
    "https://sub.example.co.uk/a\thttps://img.example.co.uk/b.png\textra\n"
)


def test_import_keeps_order_normalises_and_skips_bad_lines(
    image_run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    results = write_results(tmp_path, RESULTS)
    argv = ["import", "--run", str(image_run.path), "--engine", "google-lens"]
    code, _, err = cli(revsearch.main, [*argv, "--results", str(results)], capsys)
    assert code == 0, err
    path = only_output(image_run, "search/revsearch-google-lens-*.json")
    doc = envelope(path)
    result = RevsearchResult.model_validate(doc["result"])
    assert [(c.id, c.rank, c.page_url, c.image_url, c.page_domain) for c in result.candidates] == [
        (
            "K1",
            1,
            "https://example.org/news/2019/photo.html",
            "https://cdn.example.org/p.jpg",
            "example.org",
        ),
        ("K2", 2, "https://www.example.net/post/1", None, "example.net"),
    ]
    assert all(c.engine == "google-lens" and c.imported for c in result.candidates)
    assert all(c.crawl_date is None and c.title is None for c in result.candidates)
    assert result.engine == "google-lens"
    warnings = doc["warnings"]
    assert any("line 4" in w for w in warnings)
    assert any("line 6" in w for w in warnings)
    assert any("line 7" in w for w in warnings)
    copy = only_output(image_run, "search/imported/*.txt")
    assert copy.read_bytes() == results.read_bytes()
    assert {"path": image_run.relative(copy), "sha256": sha256_file(copy)} in doc["inputs"]


def test_import_keeps_the_first_200_results_with_a_warning(
    image_run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    lines = "".join(f"https://example.org/p/{n}\n" for n in range(1, 251))
    results = write_results(tmp_path, lines)
    argv = ["import", "--run", str(image_run.path), "--engine", "bing", "--results", str(results)]
    code, _, err = cli(revsearch.main, argv, capsys)
    assert code == 0, err
    doc = envelope(only_output(image_run, "search/revsearch-bing-*.json"))
    candidates = doc["result"]["candidates"]
    assert len(candidates) == 200
    assert candidates[-1]["page_url"] == "https://example.org/p/200"
    assert any("200" in w for w in doc["warnings"])


def test_import_refuses_a_results_file_that_is_not_utf8(
    image_run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    results = tmp_path / "results.txt"
    results.write_bytes(b"https://example.org/\xff\n")
    argv = ["import", "--run", str(image_run.path), "--engine", "manual", "--results", str(results)]
    code, _, err = cli(revsearch.main, argv, capsys)
    assert code == 2
    assert "UTF-8" in err
    assert not (image_run.path / "search").exists()


def test_import_of_a_missing_results_file_is_exit_2(image_run: RunDir, capsys: Any) -> None:
    argv = ["import", "--run", str(image_run.path), "--engine", "manual"]
    code, _, _ = cli(revsearch.main, [*argv, "--results", "/nonexistent/results.txt"], capsys)
    assert code == 2


# --- subject choice and refusals ------------------------------------------------------------


def test_several_subjects_need_file(tmp_path: Path, media: MediaFixtures, capsys: Any) -> None:
    run = make_run(tmp_path, [media.camera, media.different], capsys)
    code, _, err = cli(revsearch.main, ["links", "--run", str(run.path)], capsys)
    assert code == 2
    assert "--file" in err
    subject = load_board(run).subject_files[1].path
    code, _, err = cli(revsearch.main, ["links", "--run", str(run.path), "--file", subject], capsys)
    assert code == 0, err
    result = result_of(only_output(run, "search/revsearch-links-*.json"))
    assert result.subject.path == subject


def test_out_outside_the_run_is_refused(image_run: RunDir, capsys: Any) -> None:
    argv = ["links", "--run", str(image_run.path), "--out", "../elsewhere.json"]
    code, _, _ = cli(revsearch.main, argv, capsys)
    assert code == 4


# --- tracing and the board (AC5) ------------------------------------------------------------


def test_output_is_recorded_traces_to_the_subject_and_cannot_be_computed(
    image_run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    results = write_results(tmp_path, "https://example.org/a\n")
    argv = ["import", "--run", str(image_run.path), "--engine", "tineye"]
    assert cli(revsearch.main, [*argv, "--results", str(results)], capsys)[0] == 0
    path = only_output(image_run, "search/revsearch-tineye-*.json")
    rel = image_run.relative(path)
    assert recorded_output(image_run, rel, sha256_file(path), "irr.revsearch/1") is not None
    assert traces_to_subject(image_run, rel, sha256_file(path), load_board(image_run).subject_files)
    assert revsearch_gates.SCHEMA == "irr.revsearch/1"
    assert declared_families("irr.revsearch/1") == frozenset()
    assert "irr.revsearch/1" not in registered_schemas()  # no predicates
    code, _, err = cli(
        board.main,
        [
            "evidence",
            "add",
            "--run",
            str(image_run.path),
            "--target",
            "H:authentic",
            "--direction",
            "contradicts",
            "--kind",
            "computed",
            "--strength",
            "5",
            "--file",
            rel,
            "--pointer",
            "/result/candidates/0",
            "--origin",
            "agent",
            "--family",
            "revsearch",
            "--why",
            "An engine lists a similar picture.",
        ],
        capsys,
    )
    assert code == 2
    assert "irr.revsearch/1 declares; it declares no families" in " ".join(err.split())


# --- no network, determinism, help (AC6-AC8) --------------------------------------------------


def test_links_and_import_load_no_http_client(image_run: RunDir, tmp_path: Path) -> None:
    results = write_results(tmp_path, "https://example.org/a\n")
    code = (
        "import sys, revsearch\n"
        "from irr_common.cli import run_main\n"
        "for argv in (sys.argv[1:4], sys.argv[4:]):\n"
        "    try:\n"
        "        run_main(revsearch.main, argv)\n"
        "    except SystemExit as exc:\n"
        "        assert exc.code == 0, exc.code\n"
        "print('LOADED', sorted(m for m in ('httpx', 'irr_common.http') if m in sys.modules))\n"
    )
    argv = [
        *["links", "--run", str(image_run.path)],
        *["import", "--run", str(image_run.path), "--engine", "manual"],
        *["--results", str(results), "--offline"],
    ]
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-c", code, *argv],
        capture_output=True,
        text=True,
        check=False,
        cwd=SCRIPTS_DIR,
    )
    assert "LOADED []" in done.stdout, done.stdout + done.stderr


def test_same_inputs_give_the_same_result(image_run: RunDir, tmp_path: Path, capsys: Any) -> None:
    results = write_results(tmp_path, RESULTS)
    first: list[dict[str, Any]] = []
    for name in ("a.json", "b.json"):
        for argv in (
            ["links", "--run", str(image_run.path), "--out", f"search/links-{name}"],
            [
                *["import", "--run", str(image_run.path), "--engine", "yandex"],
                *["--results", str(results), "--out", f"search/import-{name}"],
            ],
        ):
            assert cli(revsearch.main, argv, capsys)[0] == 0
        first.append(
            {
                "links": envelope(image_run.path / f"search/links-{name}")["result"],
                "import": envelope(image_run.path / f"search/import-{name}")["result"],
            }
        )
    assert first[0] == first[1]


def test_help_says_what_a_candidate_means(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        revsearch.main(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "not that it does" in text
    assert "nor when" in text


# --- review findings ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://exa\x7fmple.org/",  # DEL
        "https://example.org/\u202egpj.exe",  # right-to-left override
        "https://example.org/\u200bx",  # zero-width space
        "https://example.org/a\u00a0b",  # no-break space
        "https://user@example.org/",  # a user part
        "https://example.org/" + "a" * 2048,  # too long
        "javascript:alert(1)",
    ],
)
def test_hidden_characters_user_parts_and_odd_schemes_are_refused(url: str) -> None:
    assert revsearch_common.normalise_url(url) is None


def test_ipv6_hosts_keep_their_brackets() -> None:
    assert (
        revsearch_common.normalise_url("https://[2001:DB8::1]:8443/a#x")
        == "https://[2001:db8::1]:8443/a"
    )
    assert revsearch_common.normalise_url("https://[2001:db8::1]/a") == "https://[2001:db8::1]/a"


def test_line_numbers_count_newlines_only(image_run: RunDir, tmp_path: Path, capsys: Any) -> None:
    results = write_results(tmp_path, "https://example.org/a\x0cstill line 1\nbad line\n")
    argv = ["import", "--run", str(image_run.path), "--engine", "manual"]
    assert cli(revsearch.main, [*argv, "--results", str(results)], capsys)[0] == 0
    warnings = envelope(only_output(image_run, "search/revsearch-manual-*.json"))["warnings"]
    assert [w.split(":")[0] for w in warnings] == ["line 1", "line 2"]


def test_a_results_file_over_the_limit_is_refused(
    image_run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    results = tmp_path / "big.txt"
    results.write_bytes(b"#" * (revsearch.MAX_RESULTS_BYTES + 1))
    argv = ["import", "--run", str(image_run.path), "--engine", "manual"]
    code, _, err = cli(revsearch.main, [*argv, "--results", str(results)], capsys)
    assert code == 2
    assert "bytes" in err


def test_a_results_path_that_is_a_directory_is_refused(
    image_run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    argv = ["import", "--run", str(image_run.path), "--engine", "manual"]
    code, _, _ = cli(revsearch.main, [*argv, "--results", str(tmp_path)], capsys)
    assert code == 2


def test_an_invalid_image_url_is_refused(image_run: RunDir, capsys: Any) -> None:
    argv = ["links", "--run", str(image_run.path), "--image-url", "file:///etc/passwd"]
    code, _, err = cli(revsearch.main, argv, capsys)
    assert code == 2
    assert "--image-url" in err


def test_import_with_several_subjects_needs_file(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, [media.camera, media.different], capsys)
    results = write_results(tmp_path, "https://example.org/a\n")
    argv = ["import", "--run", str(run.path), "--engine", "manual", "--results", str(results)]
    code, _, err = cli(revsearch.main, argv, capsys)
    assert code == 2
    assert "--file" in err


@pytest.mark.parametrize("out", ["search/upload/x.json", "search/imported/x.json"])
def test_out_into_the_side_file_directories_is_refused(
    image_run: RunDir, out: str, capsys: Any
) -> None:
    code, _, _ = cli(revsearch.main, ["links", "--run", str(image_run.path), "--out", out], capsys)
    assert code == 4


def test_links_and_import_envelopes_carry_their_mode(
    image_run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    """M3-15 (ADR-0019 section 6): `mode` says how the record was made; `browser` is null."""
    code, _, err = cli(revsearch.main, ["links", "--run", str(image_run.path)], capsys)
    assert code == 0, err
    links = envelope(only_output(image_run, "search/revsearch-links-*.json"))["result"]
    assert (links["mode"], links["browser"]) == ("links", None)
    results = write_results(tmp_path, RESULTS)
    argv = ["import", "--run", str(image_run.path), "--engine", "bing", "--results", str(results)]
    code, _, err = cli(revsearch.main, argv, capsys)
    assert code == 0, err
    imported = envelope(only_output(image_run, "search/revsearch-bing-*.json"))["result"]
    assert (imported["mode"], imported["browser"]) == ("import", None)


def test_out_into_the_saved_browser_pages_is_refused(image_run: RunDir, capsys: Any) -> None:
    argv = ["links", "--run", str(image_run.path), "--out", "search/browser/x.json"]
    code, _, _ = cli(revsearch.main, argv, capsys)
    assert code == 4
