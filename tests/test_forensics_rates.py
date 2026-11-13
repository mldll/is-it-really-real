"""Tests for `scripts/dev/forensics_rates.py`, the M4-06 measurement aid that turns runs into the
runbook's results tables. Hand-written records for the counting rules, a real `forensics.py`
run for the end-to-end and sweep checks, a signed C2PA file for the B-140 reader."""

import json
from pathlib import Path
from typing import Any

import forensics_rates as fr
import numpy as np
import pytest
from irr_common import forensics as fx
from PIL import Image

from tests.fixtures import forensics_fixtures as ff
from tests.test_forensics import make_run, run_forensics

CAPTURE = "http://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture"
HEADER = (
    "group\tinput\trun\tintake_s\tforensics_s\taigen_s\tintake_exit\tforensics_exit\taigen_exit\n"
)


def region(rank: int, box: ff.Box, direction: str = "high", score: float = 7.0) -> dict[str, Any]:
    x, y, w, h = box
    return {
        "rank": rank,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
        "score": score,
        "area_fraction": 0.01,
        "direction": direction,
    }


def ok(regions: list[dict[str, Any]] | None = None, **summary: Any) -> dict[str, Any]:
    return {
        "status": "ok",
        "reason": None,
        "params": {},
        "summary": summary,
        "regions": regions or [],
        "map": None,
    }


def check(rule: str, bit_errors: int, *, limit: int = 2, bits: int = 48) -> dict[str, Any]:
    return {
        "rule": rule,
        "generator": rule,
        "status": "ok",
        "reason": None,
        "bits": bits,
        "decoded": "0" * (bits // 4),
        "bit_errors": bit_errors,
        "max_bit_errors": limit,
        "order": "bgr",
        "matched": bit_errors <= limit,
    }


def envelope(path: Path, result: dict[str, Any], *, schema: str = "irr.test/1") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": schema, "result": result}), "utf-8")


def fake_run(
    root: Path,
    name: str,
    methods: dict[str, dict[str, Any]],
    watermarks: list[dict[str, Any]] | None = None,
    *,
    sha: str = "a" * 64,
) -> Path:
    """A run directory holding only the records the helper reads."""
    run = root / f"run-{name}"
    envelope(
        run / "intake" / "intake.json",
        {
            "files": [
                {
                    "path": f"input/{name}",
                    "image": {"width": 1000, "height": 800, "orientation": 1},
                    "c2pa": {"present": False},
                    "metadata": {"xmp_digital_source_types": [], "ai_declarations": []},
                }
            ]
        },
    )
    picture = {"path": f"input/{name}", "sha256": sha, "keyframe": None, "methods": methods}
    envelope(run / "forensics" / "forensics-aaaaaaaa.json", {"pictures": [picture]})
    checks = watermarks if watermarks is not None else [check("sdxl-diffusers", 20)]
    envelope(
        run / "aigen" / "aigen-aaaaaaaa.json",
        {"pictures": [{"path": f"input/{name}", "sha256": sha, "watermarks": checks}]},
    )
    return run


def write_index(root: Path, rows: list[tuple[str, str, Path]]) -> Path:
    index = root / "index.tsv"
    lines = [f"{g}\t{i}\t{r.name}\t1.00\t2.00\t0.50\t0\t0\t0\n" for g, i, r in rows]
    index.write_text(HEADER + "".join(lines), "utf-8")
    return index


def lines_with(lines: list[str], *parts: str) -> list[str]:
    return [line for line in lines if all(p in line for p in parts)]


def test_rates_count_files_with_a_region_per_group_and_method(tmp_path: Path) -> None:
    pair = {"rank": 1, "verified": True, "inliers": 20, "source": {}, "target": {}}
    ends = [region(1, (0, 0, 32, 32), "source"), region(1, (64, 0, 32, 32), "target")]
    one = fake_run(
        tmp_path,
        "R01.jpg",
        {
            "ela": ok([region(1, (0, 0, 32, 32))]),
            "noise": ok(),
            "copy_move": ok(ends, pairs=[pair]),
        },
    )
    unverified = {**pair, "verified": False}
    two = fake_run(
        tmp_path, "R02.jpg", {"ela": ok(), "noise": ok(), "copy_move": ok(ends, pairs=[unverified])}
    )
    lines = fr.method_rates(
        fr.read_index(
            write_index(tmp_path, [("original", "R01.jpg", one), ("original", "R02.jpg", two)])
        )
    )
    assert lines_with(lines, "| original | ela | 2 | 1/2 (50 %) |")
    assert lines_with(lines, "| original | noise | 2 | 0/2 (0 %) |")
    # copy-move rows are the pairs' ends: both files have a pair, one a verified one
    rows = lines_with(lines, "| original | copy_move |")
    assert rows
    assert "| 2/2 (100 %) | 1/2 (50 %) |" in rows[0]


def test_not_applicable_methods_are_not_counted_as_measured(tmp_path: Path) -> None:
    na: dict[str, Any] = {
        "status": "not_applicable",
        "reason": "not a JPEG",
        "params": {},
        "summary": None,
        "regions": [],
        "map": None,
    }
    run = fake_run(tmp_path, "A01.png", {"ela": na, "noise": ok(), "copy_move": ok(pairs=[])})
    lines = fr.method_rates(fr.read_index(write_index(tmp_path, [("ai", "A01.png", run)])))
    assert lines_with(lines, "| ai | ela | 0 | - |", "not_applicable: not a JPEG (1)")


def test_an_edit_box_under_a_top_3_region_gives_its_best_rank(tmp_path: Path) -> None:
    edit = (400, 300, 100, 100)
    ela = [region(n, (0, 0, 32, 32)) for n in (1, 2, 3)] + [region(4, edit)]
    noise = [region(1, (900, 0, 32, 32)), region(2, (450, 350, 64, 64), "low")]
    run = fake_run(
        tmp_path, "E01.jpg", {"ela": ok(ela), "noise": ok(noise), "copy_move": ok(pairs=[])}
    )
    media = tmp_path / "media"
    media.mkdir()
    (media / "E01.edit.txt").write_text("400 300 100 100  # pasted label\n", "utf-8")
    rows = fr.read_index(write_index(tmp_path, [("edited", (media / "E01.jpg").as_posix(), run)]))
    line = lines_with(fr.edited_hits(rows), "| E01.jpg |")[0]
    assert "| 1 | no (of 4) | rank 2 of 2 | no (of 0) |" in line


def test_an_edited_file_without_a_sidecar_says_so(tmp_path: Path) -> None:
    run = fake_run(tmp_path, "E02.jpg", {"ela": ok([region(1, (0, 0, 32, 32))])})
    rows = fr.read_index(write_index(tmp_path, [("edited", "nowhere/E02.jpg", run)]))
    assert lines_with(fr.edited_hits(rows), "| E02.jpg | no .edit.txt |")


def test_touching_boxes_do_not_overlap() -> None:
    assert fr.overlaps((0, 0, 10, 10), (5, 5, 10, 10))
    assert not fr.overlaps((0, 0, 10, 10), (10, 0, 10, 10))
    assert not fr.overlaps((0, 0, 10, 10), (0, 10, 10, 10))


def test_a_watermark_match_on_a_real_file_is_a_blocking_finding(tmp_path: Path) -> None:
    real = fake_run(tmp_path, "R01.jpg", {}, [check("sdxl-diffusers", 1)])
    ai = fake_run(tmp_path, "A01.png", {}, [check("sdxl-diffusers", 0), check("flux", 7, bits=46)])
    rows = fr.read_index(
        write_index(tmp_path, [("original", "R01.jpg", real), ("ai", "A01.png", ai)])
    )
    lines = fr.watermark_rates(rows)
    assert "BLOCKING" in lines_with(lines, "| original | sdxl-diffusers |")[0]
    ai_row = lines_with(lines, "| ai | sdxl-diffusers |")[0]
    assert "BLOCKING" not in ai_row
    assert "| 1 | 0 | 2 | - |" in ai_row
    assert lines_with(fr.watermark_files(rows), "| A01.png | sdxl-diffusers | 0/48 | bgr | yes |")


def test_the_margin_is_the_smallest_bit_errors_minus_the_limit(tmp_path: Path) -> None:
    runs = [
        fake_run(tmp_path, f"R0{n}.jpg", {}, [check("flux", e, bits=46)])
        for n, e in ((1, 15), (2, 9))
    ]
    rows = fr.read_index(write_index(tmp_path, [("original", r.name, r) for r in runs]))
    assert lines_with(fr.watermark_rates(rows), "| original | flux | 2 | 0 | 0 | 9 | 2 | 7 | - |")


def test_compare_separates_findings_from_number_differences(tmp_path: Path) -> None:
    a_root, b_root = tmp_path / "a", tmp_path / "b"
    same = {"ela": ok([region(1, (0, 0, 32, 32), score=7.0)])}
    a1 = fake_run(a_root, "R01.jpg", same)
    b1 = fake_run(b_root, "R01.jpg", {"ela": ok([region(1, (0, 0, 32, 32), score=7.001)])})
    a2 = fake_run(a_root, "R02.jpg", same)
    b2 = fake_run(b_root, "R02.jpg", {"ela": ok([region(1, (16, 0, 32, 32))])})
    a3 = fake_run(a_root, "R03.jpg", same)
    first = write_index(
        a_root,
        [("original", "R01.jpg", a1), ("original", "R02.jpg", a2), ("original", "R03.jpg", a3)],
    )
    second = write_index(b_root, [("original", "R01.jpg", b1), ("original", "R02.jpg", b2)])
    lines = fr.compare(fr.read_index(first), fr.read_index(second))
    assert lines_with(lines, "| R01.jpg | equal |", "rounded numbers differ")
    assert lines_with(lines, "| R02.jpg | ela: status, regions or pairs differ |")
    assert lines_with(lines, "| R03.jpg | missing on the second platform |")


def test_compare_reports_a_changed_watermark_match(tmp_path: Path) -> None:
    a = fake_run(tmp_path / "a", "A01.png", {}, [check("flux", 2, bits=46)])
    b = fake_run(tmp_path / "b", "A01.png", {}, [check("flux", 3, bits=46)])
    lines = fr.compare(
        fr.read_index(write_index(tmp_path / "a", [("ai", "A01.png", a)])),
        fr.read_index(write_index(tmp_path / "b", [("ai", "A01.png", b)])),
    )
    assert lines_with(lines, "| A01.png | watermark flux: status or match differs |")


def test_near_lists_the_cited_rows_of_a_rerun_match_record(tmp_path: Path, capsys: Any) -> None:
    """The board is the envelope `board.py init` writes (evidence under `result`); rows of a
    reverse-search import are not match rows and are left out."""
    subject = ff.save_png(ff.noise_pixels(), tmp_path / "s.png")
    run = make_run(tmp_path, subject, capsys, run_intake=False).path
    envelope(
        run / "timeline" / "firstseen.json",
        {"candidates": [{"id": "M2", "class": "crop"}, {"id": "M5", "class": "resized"}]},
        schema="irr.firstseen/1",
    )
    envelope(
        run / "search" / "revsearch-bing.json",
        {"candidates": [{"id": "K1"}]},
        schema="irr.revsearch/1",
    )
    rows = [
        {
            "id": "M2",
            "class": "recompressed",
            "alignment": {"psnr_db": 30.8},
            "near_threshold": True,
            "image_url": "https://example.org/a.jpg",
        },
        {
            "id": "M5",
            "class": "resized",
            "alignment": {"psnr_db": 35.6},
            "near_threshold": False,
            "image_url": "https://example.org/b.jpg",
        },
    ]
    envelope(run / "match" / "match-m4-06.json", {"candidates": rows}, schema="irr.match/1")
    board = json.loads((run / "board.json").read_text("utf-8"))
    board["result"]["evidence"] = [
        {"id": "E1", "file": "timeline/firstseen.json", "pointer": "/result/candidates/0"},
        {"id": "E2", "file": "timeline/firstseen.json", "pointer": "/result/candidates/1"},
        {"id": "E3", "file": "intake/intake.json", "pointer": "/result/files/0"},
        {"id": "E4", "file": "search/revsearch-bing.json", "pointer": "/result/candidates/0"},
    ]
    (run / "board.json").write_text(json.dumps(board), "utf-8")
    lines = fr.near(run, "match/match-m4-06.json")
    assert lines[0] == f"# {run.name}: 2 cited row(s), 1 near_threshold"
    assert lines_with(lines, "| E1 | M2 | crop | recompressed | 30.8 | True |")
    assert lines_with(lines, "| E2 | M5 | resized | resized | 35.6 | False |")
    assert not lines_with(lines, "| E4 |")


def test_compare_reports_a_method_measured_on_one_platform_only(tmp_path: Path) -> None:
    a = fake_run(tmp_path / "a", "R01.jpg", {"ela": ok(), "noise": ok()})
    b = fake_run(tmp_path / "b", "R01.jpg", {"ela": ok()})
    lines = fr.compare(
        fr.read_index(write_index(tmp_path / "a", [("original", "R01.jpg", a)])),
        fr.read_index(write_index(tmp_path / "b", [("original", "R01.jpg", b)])),
    )
    assert lines_with(lines, "| R01.jpg | noise: measured on one platform only |")


def test_jpeg_dq_rates_are_split_by_reshare_route(tmp_path: Path) -> None:
    runs = [
        ("S01-R01-msg.jpg", True),
        ("S02-R01-social.jpg", False),
        ("S03-R02-msg.jpg", True),
    ]
    rows = [
        ("reshared", name, fake_run(tmp_path, name, {"jpeg_dq": ok(periodic=p, periodicity=0.2)}))
        for name, p in runs
    ]
    lines = fr.dq_rates(fr.read_index(write_index(tmp_path, rows)))
    assert lines_with(lines, "| reshared | 2/3 (67 %) |")
    assert lines_with(lines, "| reshared (msg) | 2/2 (100 %) |")
    assert lines_with(lines, "| reshared (social) | 0/1 (0 %) |")


def test_pairs_compare_the_keyframe_that_gave_the_class(tmp_path: Path) -> None:
    run = tmp_path / "run"
    envelope(
        run / "intake" / "intake.json",
        {"files": [{"path": "input/v.mp4", "keyframes": "intake/keyframes/k/keyframes.json"}]},
    )
    envelope(
        run / "intake" / "keyframes" / "k" / "keyframes.json",
        {
            "frames": [
                {"index": 0, "path": "intake/keyframes/k/kf-0000.png"},
                {"index": 1, "path": "intake/keyframes/k/kf-0001.png"},
            ]
        },
    )
    envelope(
        run / "match" / "match.json",
        {
            "candidates": [
                {
                    "id": "M1",
                    "class": "resized",
                    "keyframe": 1,
                    "image": {"path": "fetch/img/1.jpg"},
                    "image_url": "https://example.org/1.jpg",
                },
                {
                    "id": "M2",
                    "class": "undecodable",
                    "keyframe": None,
                    "image": {"path": "fetch/img/2"},
                    "image_url": "https://example.org/2",
                },
            ]
        },
    )
    lines = fr.pairs(run, "match/match.json")
    assert lines == [
        "# M1 resized https://example.org/1.jpg",
        f'--pair "{(run / "intake/keyframes/k/kf-0001.png").as_posix()}" '
        f'"{(run / "fetch/img/1.jpg").as_posix()}"',
    ]


def test_tables_and_sweep_on_a_real_forensics_run(tmp_path: Path, capsys: Any) -> None:
    """End to end: `forensics.py` on the ELA fixture (a pasted patch at `ff.ELA_BOX`), filed as
    an edited file with its edit box; the sweep's regions at the record's thresholds equal the
    record."""
    media = tmp_path / "media"
    media.mkdir()
    subject = ff.ela_jpeg(media / "E01.jpg")
    x, y, w, h = ff.ELA_BOX
    (media / "E01.edit.txt").write_text(f"{x} {y} {w} {h}\n", "utf-8")
    run = make_run(tmp_path, subject, capsys)
    run_forensics(run, capsys)
    index = write_index(run.path.parent, [("edited", subject.as_posix(), run.path)])
    out = tmp_path / "tables.md"
    assert fr.main(["tables", str(index), "--out", str(out)]) == 0
    text = out.read_text("utf-8")
    assert "| E01.jpg | 1 | rank 1 of " in text
    assert "| edited | ela | 1 | 1/1 (100 %) |" in text
    sweep = fr.sweep(fr.read_index(index))
    assert "Recomputed regions equal the records." in sweep
    assert lines_with(sweep, "| 6.0 | 4 | - | - | 1/1 (100 %) |")


@pytest.mark.slow
def test_recomputed_regions_equal_the_library_at_its_thresholds(tmp_path: Path) -> None:
    """The sweep's z grids reproduce `irr_common.forensics` exactly at the provisional
    thresholds, on a JPEG with a pasted patch and a PNG with a noisier patch."""
    jpeg = ff.ela_jpeg(tmp_path / "e.jpg")
    png = ff.save_png(ff.noise_pixels(patch="high"), tmp_path / "n.png")
    for path in (jpeg, png):
        with Image.open(path) as image:
            rgb = np.ascontiguousarray(np.asarray(image.convert("RGB"), dtype=np.uint8))
        grids = fr.z_grids(path, ela=True)
        ela = [(r.x, r.y, r.width, r.height) for r in fx.ela(rgb, 10).regions]
        noise = [(r.x, r.y, r.width, r.height) for r in fx.noise(rgb, 10).regions]
        assert fr.regions_at(grids, "ela", fx.ELA_Z_MIN, fx.ELA_MIN_BLOCKS) == ela
        assert fr.regions_at(grids, "noise", fx.NOISE_Z_MIN, fx.NOISE_MIN_BLOCKS) == noise
    assert noise  # the noise fixture has its patch region


def test_noise_regions_of_a_reduced_picture_map_back_as_the_library_maps_them(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Above the pixel limit noise runs on an area-reduced copy; a lower limit exercises it."""
    limit = 300_000
    monkeypatch.setattr(fx, "MAX_PIXELS", limit)
    pixels = ff.noise_pixels(patch="high")
    path = ff.save_png(pixels, tmp_path / "n.png")
    grids = fr.z_grids(path, ela=False)
    assert grids.reduced != grids.full
    expected = [(r.x, r.y, r.width, r.height) for r in fx.noise(pixels, 10, limit).regions]
    assert expected
    assert fr.regions_at(grids, "noise", fx.NOISE_Z_MIN, fx.NOISE_MIN_BLOCKS) == expected


def test_c2pa_statuses_lists_each_ingredient(tmp_path: Path) -> None:
    from tests.fixtures.c2pa_fixtures import actions, make_ca, sign

    source = tmp_path / "photo.jpg"
    Image.fromarray(ff.texture(1, (256, 192))).save(source, "JPEG", quality=90)
    ca = make_ca("IRR Rates Root")
    created = sign(
        source,
        tmp_path / "created.jpg",
        ca,
        [actions({"action": "c2pa.created", "digitalSourceType": CAPTURE})],
    )
    edit = actions(
        {"action": "c2pa.opened", "parameters": {"ingredientIds": ["parent"]}},
        {"action": "c2pa.edited"},
    )
    parent = {"title": "parent.jpg", "relationship": "parentOf", "label": "parent"}
    edited = sign(created, tmp_path / "edited.jpg", ca, [edit], ingredients=[(parent, created)])
    lines = fr.c2pa_statuses(edited)
    assert lines[0] == "edited.jpg: 2 manifest(s)"
    ingredient = lines_with(lines, "relationship parentOf")
    assert len(ingredient) == 1
    assert "manifest yes" in ingredient[0]


def test_rematch_repeats_the_fetch_outputs_of_the_match_record(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    params = {
        "fetch": ["fetch/fetch-bing.json", "fetch/fetch-factcheck.json"],
        "file": "input/s.png",
    }
    (run / "match").mkdir()
    (run / "match" / "match.json").write_text(json.dumps({"params": params}), "utf-8")
    assert fr.rematch(run, "match/match.json") == [
        f"uv run skills/is-it-really-real/scripts/match.py --run {run.as_posix()} "
        "--fetch fetch/fetch-bing.json --fetch fetch/fetch-factcheck.json --file input/s.png "
        "--out match/match-m4-06.json"
    ]


def test_ghosts_count_ghosts_regions_and_edit_hits(tmp_path: Path) -> None:
    media = tmp_path / "edited"
    media.mkdir()
    (media / "E01.edit.txt").write_text("100 100 50 50\n", "utf-8")
    (media / "E02.edit.txt").write_text("0 0 10 10\n", "utf-8")
    results = {
        (media / "E01.jpg").as_posix(): {
            "ghost": 60,
            "regions": [[0, 0, 16, 16, 0.9], [96, 96, 32, 32, 0.8]],
        },
        (media / "E02.jpg").as_posix(): {"ghost": 60, "regions": [[500, 500, 16, 16, 0.9]]},
        (media / "E03.jpg").as_posix(): {"ghost": None, "regions": []},
    }
    path = tmp_path / "ghosts-edited.json"
    path.write_text(json.dumps(results), "utf-8")
    out = tmp_path / "ghosts.md"
    assert fr.main(["ghosts", f"edited={path.as_posix()}", "--out", str(out)]) == 0
    assert "| edited | 3 | 2/3 (67 %) | 2/3 (67 %), 3 region(s) | 1/2 (50 %) |" in out.read_text(
        "utf-8"
    )


def test_a_region_covering_most_of_the_picture_is_not_an_edit_hit(tmp_path: Path) -> None:
    """M4-06: a noise region over 75 % of the picture "found" the edit under it; a hit needs a
    region of at most a quarter of the picture (`MAX_HIT_SHARE`)."""
    edit = (400, 300, 100, 100)
    noise = [region(1, (0, 0, 1000, 600)), region(2, (420, 320, 64, 64))]
    giant_only = [region(1, (0, 0, 900, 800))]
    run1 = fake_run(tmp_path, "E01.jpg", {"noise": ok(noise)})
    run2 = fake_run(tmp_path, "E02.jpg", {"noise": ok(giant_only)})
    media = tmp_path / "media"
    media.mkdir()
    for name in ("E01", "E02"):
        (media / f"{name}.edit.txt").write_text("400 300 100 100\n", "utf-8")
    index = write_index(
        tmp_path,
        [
            ("edited", (media / "E01.jpg").as_posix(), run1),
            ("edited", (media / "E02.jpg").as_posix(), run2),
        ],
    )
    lines = fr.edited_hits(fr.read_index(index))
    assert "| rank 2 of 2 |" in lines_with(lines, "| E01.jpg |")[0]
    assert "| no (of 1) |" in lines_with(lines, "| E02.jpg |")[0]
    assert edit[2] * edit[3] <= fr.MAX_HIT_SHARE * 1000 * 800  # the edit itself is small


def test_a_ghost_region_over_a_quarter_of_the_picture_is_not_an_edit_hit(tmp_path: Path) -> None:
    """The share is taken from the picture file (200 x 100): a 120 x 60 region (36 %) over the
    edit is no hit, a 90 x 50 one (22.5 %) is."""
    media = tmp_path / "edited"
    media.mkdir()
    for name in ("E01", "E02"):
        Image.new("RGB", (200, 100)).save(media / f"{name}.jpg")
        (media / f"{name}.edit.txt").write_text("50 20 20 20\n", "utf-8")
    results = {
        (media / "E01.jpg").as_posix(): {"ghost": 60, "regions": [[0, 0, 120, 60, 0.9]]},
        (media / "E02.jpg").as_posix(): {"ghost": 60, "regions": [[0, 0, 90, 50, 0.9]]},
    }
    path = tmp_path / "ghosts-edited.json"
    path.write_text(json.dumps(results), "utf-8")
    out = tmp_path / "ghosts.md"
    assert fr.main(["ghosts", f"edited={path.as_posix()}", "--out", str(out)]) == 0
    assert "| 1/2 (50 %) |" in out.read_text("utf-8").splitlines()[-2]


def test_xmp_source_types_recorded_as_untrusted_text_print_their_term(tmp_path: Path) -> None:
    """Intake records each XMP source type as `{text, untrusted}`; the table shows the term."""
    run = fake_run(tmp_path, "E61.jpg", {"ela": ok()})
    record = run / "intake" / "intake.json"
    data = json.loads(record.read_text("utf-8"))
    uri = "http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia"
    data["result"]["files"][0]["metadata"]["xmp_digital_source_types"] = [
        {"text": uri, "untrusted": True}
    ]
    record.write_text(json.dumps(data), "utf-8")
    rows = fr.read_index(write_index(tmp_path, [("edited", "media/E61.jpg", run)]))
    line = lines_with(fr.provenance(rows), "| E61.jpg |")[0]
    assert "| compositeWithTrainedAlgorithmicMedia |" in line
    assert "untrusted" not in line
