"""Tests for `textmatch.py` (task M9-06; ADR-0036 section 4 rule 3), by acceptance criterion:
AC1 (the syndicated fixture clusters, independent reports do not, the threshold is measured)
and AC5 (the script contract); AC6's refusal of a media run is here too. The board's use of the
records is tested in `tests/test_board_claims_textmatch.py`.

Pages are recorded as `fetch.py` records them (`tests.conftest.record_fetch`), from the
synthetic texts of `tests/textmatch_fixtures.py`; nothing touches the network.
"""

import json
from pathlib import Path
from typing import Any

import pytest
import textmatch
from irr_common.envelope import Envelope
from irr_common.outputs import latest_records
from irr_common.rundir import RunDir
from irr_common.textmatch_model import SCHEMA, TextmatchResult
from irr_common.textshingles import near_identical, shingles

from tests.conftest import record_fetch, write_test_output
from tests.test_board_claims import (
    cli,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    init_argv,
    media_run,
    ok,
    pending_run,
    run_of,
    text_file,
)
from tests.textmatch_fixtures import PAGES, POST, SYNDICATED

SYNDICATION = ("daily", "herald", "post", "cut")


def post_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> RunDir:
    """A claims run of the synthetic post (long enough to be compared)."""
    argv = init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path, POST)))
    return run_of(ok([*argv, *extra], capsys))


def fetch_pages(run: RunDir, names: tuple[str, ...] = tuple(PAGES)) -> dict[str, str]:
    """Record each named fixture page as fetched, one fetch output each; name -> output path."""
    fetched: dict[str, str] = {}
    for name in names:
        url, text = PAGES[name]
        _, fetch_rel = record_fetch(run, url, text)
        fetched[name] = fetch_rel
    return fetched


def textmatch_cli(
    run: RunDir, capsys: pytest.CaptureFixture[str], fetches: list[str], *extra: str
) -> tuple[int, str, str]:
    argv = ["--run", str(run.path)]
    for rel in fetches:
        argv += ["--fetch", rel]
    return cli([*argv, *extra], capsys, main=textmatch.main)


def compare(
    run: RunDir, capsys: pytest.CaptureFixture[str], fetches: list[str], *extra: str
) -> tuple[Envelope[TextmatchResult], str]:
    code, out, err = textmatch_cli(run, capsys, fetches, *extra)
    assert code == 0, err
    rel = out.strip().splitlines()[-1].removeprefix("-> ")
    path = run.path / rel if not Path(rel).is_absolute() else Path(rel)
    doc = Envelope[TextmatchResult].model_validate_json(path.read_text(encoding="utf-8"))
    return doc, run.relative(path)


def ids_by_name(doc: Envelope[TextmatchResult], fetched: dict[str, str]) -> dict[str, str]:
    by_fetch = {t.fetch: t.id for t in doc.result.texts}
    return {name: by_fetch[rel] for name, rel in fetched.items()}


# AC1: the syndicated story is one cluster; independent reports do not pair


def test_the_syndicated_story_is_one_cluster_and_independent_reports_are_not(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    fetched = fetch_pages(run)
    doc, _ = compare(run, capsys, list(fetched.values()))
    ids = ids_by_name(doc, fetched)
    found = sorted(sorted(cluster) for cluster in doc.result.clusters)
    assert found == sorted(
        [sorted(ids[name] for name in SYNDICATION), sorted([ids["quoting"], "INPUT"])]
    )
    paired = {t for pair in doc.result.pairs for t in (pair.a, pair.b)}
    for name in ("rewritten", "independent", "unrelated"):
        assert ids[name] not in paired, name
    by_pair = {(p.a, p.b): p for p in doc.result.pairs}
    by_pair |= {(p.b, p.a): p for p in doc.result.pairs}
    for first, second in (("daily", "herald"), ("daily", "post"), ("herald", "post")):
        pair = by_pair[(ids[first], ids[second])]
        assert 0.75 <= pair.containment <= 0.85, (first, second, pair)
    assert by_pair[(ids["quoting"], "INPUT")].containment == 1.0


def test_the_threshold_measurement_is_recorded() -> None:
    """AC1: the measurement is in the script's docstring (and the task's Decisions)."""
    doc = textmatch.__doc__ or ""
    assert "Threshold (measured in M9-06" in doc
    assert "0.80-0.81" in doc
    assert "0.00-0.01" in doc


@pytest.mark.parametrize("name", ["rewritten", "independent", "unrelated"])
def test_no_unrelated_text_reaches_the_threshold(name: str) -> None:
    """The gap the threshold sits in: every non-copy stays far below 0.6 against the story."""
    from irr_common.textnorm import text_words

    story = shingles(text_words(SYNDICATED["daily"]))
    other = shingles(text_words(PAGES[name][1]))
    assert len(story & other) / min(len(story), len(other)) < 0.1
    assert not near_identical(story, other)


def test_a_short_text_is_recorded_and_in_no_pair(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    short = " ".join(POST.split()[:30])  # under 40 words, copied from the input
    _, a = record_fetch(run, "https://short-a.org/x", short)
    _, b = record_fetch(run, "https://short-b.org/x", short)
    doc, _ = compare(run, capsys, [a, b])
    assert [t.too_short for t in doc.result.texts] == [True, True, False]
    assert doc.result.pairs == []
    assert doc.result.clusters == []


# AC5: the script contract


def test_the_envelope_summary_and_default_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    fetched = fetch_pages(run, ("daily", "herald", "unrelated"))
    code, out, err = textmatch_cli(run, capsys, list(fetched.values()))
    assert code == 0, err
    lines = out.strip().splitlines()
    assert len(lines) <= 25
    rel = run.relative(Path(lines[-1].removeprefix("-> ")))
    assert rel.startswith("textmatch/textmatch-")
    assert rel.endswith(".json")
    assert any(line.startswith("cluster 1: T") and "(domain:dailycourier-news.com)" in line
               and "(domain:valleyherald.org)" in line for line in lines)  # fmt: skip
    data = json.loads((run.path / rel).read_text(encoding="utf-8"))
    assert data["schema"] == SCHEMA
    assert data["tool"] == "textmatch"
    assert data["params"] == {"fetch": sorted(fetched.values())}
    assert data["inputs"][0]["path"] == "input/text.txt"
    assert {i["path"] for i in data["inputs"]} >= set(fetched.values())
    assert latest_records(run)[rel].schema_ == SCHEMA
    texts = data["result"]["texts"]
    assert [t["id"] for t in texts] == ["T1", "T2", "T3", "INPUT"]
    assert [t["fetch"] for t in texts[:-1]] == sorted(fetched.values())  # by path
    daily = next(t for t in texts if t["fetch"] == fetched["daily"])
    assert daily["origin"] == "domain:dailycourier-news.com"
    assert daily["pointer"] == "/result/items/0"
    assert texts[-1] == {
        "file": "input/text.txt", "fetch": None, "id": "INPUT", "origin": None, "pointer": None,
        "too_short": False, "url": None, "words": texts[-1]["words"],
    }  # fmt: skip
    assert data["result"]["threshold"] == {
        "containment": 0.6, "min_words": 40, "shingle_words": 5,
    }  # fmt: skip


def test_the_same_inputs_give_the_same_result(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    fetched = list(fetch_pages(run).values())
    first, path = compare(run, capsys, fetched)
    second, again = compare(run, capsys, fetched)  # a re-run onto its own output
    third, other = compare(run, capsys, fetched, "--out", "textmatch/again.json")
    assert path == again
    assert other == "textmatch/again.json"
    assert first.result == second.result == third.result
    assert first.result.model_dump_json() == third.result.model_dump_json()


def test_the_order_of_the_fetch_outputs_does_not_change_the_result(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    fetched = list(fetch_pages(run).values())
    first, path = compare(run, capsys, fetched)
    second, again = compare(run, capsys, list(reversed(fetched)))
    assert path == again
    assert first.result == second.result
    assert [t.fetch for t in first.result.texts[:-1]] == sorted(fetched)


def test_a_fetch_output_given_twice_is_read_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    fetched = fetch_pages(run, ("daily", "herald"))
    doc, _ = compare(run, capsys, [fetched["daily"], fetched["daily"], fetched["herald"]])
    assert [t.id for t in doc.result.texts] == ["T1", "T2", "INPUT"]


def test_items_without_a_page_text_are_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only fetched page items with a `.txt` are texts: an image or failed item is not."""
    from irr_common.fetch_model import FetchResult

    run = post_run(tmp_path, capsys)
    _, rel = record_fetch(run, *PAGES["daily"])
    data = json.loads((run.path / rel).read_text(encoding="utf-8"))
    item = data["result"]["items"][0]
    image = {**item, "kind": "image", "text": None, "requested_url": "https://x.org/i.jpg"}
    failed = {**item, "outcome": "http_error", "status": 404, "text": None}
    result = FetchResult.model_validate(
        {**data["result"], "items": [image, failed, item]}
    ).model_dump(mode="json")
    write_test_output(run, "fetch/mixed.json", result, schema="irr.fetch/1")
    doc, _ = compare(run, capsys, ["fetch/mixed.json"])
    assert [(t.id, t.pointer) for t in doc.result.texts] == [
        ("T1", "/result/items/2"), ("INPUT", None),
    ]  # fmt: skip


def test_a_media_run_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """AC6: a media-mode run refuses `textmatch.py` (exit 2)."""
    run = media_run(tmp_path, capsys)
    _, rel = record_fetch(run, *PAGES["daily"])
    code, _, err = textmatch_cli(run, capsys, [rel])
    assert code == 2
    assert "claims run" in err
    assert not (run.path / "textmatch").exists()


def test_a_pending_input_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = pending_run(tmp_path, capsys)
    _, rel = record_fetch(run, *PAGES["daily"])
    code, _, err = textmatch_cli(run, capsys, [rel])
    assert code == 2
    assert "board.py input set" in err


@pytest.mark.parametrize("case", ["unrecorded", "missing", "changed_text", "changed_input"])
def test_untraced_or_changed_files_are_refused(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    txt, rel = record_fetch(run, *PAGES["daily"])
    if case == "unrecorded":
        copy = run.path / "fetch" / "copy.json"
        copy.write_bytes((run.path / rel).read_bytes())
        rel = "fetch/copy.json"
    elif case == "missing":
        rel = "fetch/none.json"
    elif case == "changed_text":
        (run.path / txt).write_text("Another text.", encoding="utf-8")
    else:
        path = run.path / "input" / "text.txt"
        path.chmod(0o644)
        path.write_text(POST + " Edited.", encoding="utf-8")
    code, _, err = textmatch_cli(run, capsys, [rel])
    assert code == 2, err
    assert not (run.path / "textmatch").exists()


@pytest.mark.parametrize("out", ["board.json", "../elsewhere.json", "input/x.json"])
def test_out_is_refused_where_the_rules_refuse_it(
    out: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    _, rel = record_fetch(run, *PAGES["daily"])
    before = (run.path / "board.json").read_bytes()
    code, _, _ = textmatch_cli(run, capsys, [rel], "--out", out)
    assert code == 4
    assert (run.path / "board.json").read_bytes() == before


def test_a_fetch_output_outside_the_run_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = post_run(tmp_path, capsys)
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    code, _, _ = textmatch_cli(run, capsys, [str(outside)])
    assert code == 4


def test_help_explains_the_meaning_and_gives_an_example(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        textmatch.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "does not say who copied whom" in out.replace("\n", " ").replace("  ", " ")
    assert "Example: textmatch.py --run" in out.replace("\n", " ")


def test_the_result_model_refuses_inconsistent_records() -> None:
    texts: list[dict[str, Any]] = [
        {"id": "T1", "file": "pages/a.txt", "fetch": "fetch/a.json", "pointer": "/result/items/0",
         "url": "https://a.org/", "origin": "domain:a.org", "words": 50, "too_short": False},
        {"id": "INPUT", "file": "input/text.txt", "origin": None, "words": 50, "too_short": False},
    ]  # fmt: skip
    threshold = {"shingle_words": 5, "min_words": 40, "containment": 0.6}
    TextmatchResult.model_validate(
        {"texts": texts, "pairs": [], "clusters": [], "threshold": threshold}
    )
    bad: list[tuple[dict[str, Any], str]] = [
        ({"pairs": [{"a": "INPUT", "b": "T1", "containment": 1, "jaccard": 1}]}, "unordered"),
        ({"clusters": [["T1", "INPUT"]]}, "exactly the texts of the pairs"),
        ({"texts": texts[:1]}, "the input text is missing"),
    ]
    for change, message in bad:
        data = {"texts": texts, "pairs": [], "clusters": [], "threshold": threshold, **change}
        with pytest.raises(ValueError, match=message):
            TextmatchResult.model_validate(data)
