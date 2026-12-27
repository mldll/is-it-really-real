"""The claims-mode regression cases and their tooling (task M9-10; ADR-0036 section 9).

`tests/test_cases.py` replays every offline case, the claims ones included (criterion 1). Here:
what the two cases check, that a changed expectation fails (criterion 2), that their texts and
pages are the project's own (criterion 4), the fields of each mode, and `record_case.py` on a
claims run.
"""

import importlib
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
import record_case
import run_case

from tests.conftest import REPO_ROOT

CONTRADICTED = REPO_ROOT / "cases" / "claims-0001"
SUPPORTED = REPO_ROOT / "cases" / "claims-0002"
BOTH = [CONTRADICTED, SUPPORTED]
# Every claims case, a later one too: each needs a generator `tests/fixtures/case_<id>.py`.
CLAIMS = sorted(
    p.parent
    for p in (REPO_ROOT / "cases").glob("*/case.json")
    if not p.parent.name.startswith("bench-")
    and json.loads(p.read_text("utf-8")).get("mode") == "claims"
)
RESERVED = ("example.org", "example.net", "example.com")
RUN = run_case.RUN_ID
Change = Callable[[dict[str, Any]], object]


@pytest.fixture(autouse=True)
def offline(no_real_network: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IRR_OFFLINE", "1")


def load(case: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((case / "case.json").read_text("utf-8"))
    return data


def edited(source: Path, tmp_path: Path, change: Change) -> Path:
    case = tmp_path / source.name
    shutil.copytree(source, case)
    data = load(case)
    change(data)
    (case / "case.json").write_text(json.dumps(data), "utf-8")
    return case


def problems(case: Path) -> list[str | None]:
    return [o.problem for o in run_case.run_case(case)]


# --- 1. Both cases reach their verdicts and checkpoints ---------------------------------------


@pytest.mark.slow
def test_a_listed_review_contradicts_the_claim_and_the_other_claim_stays_open() -> None:
    (main,) = run_case.run_case(CONTRADICTED)
    assert main.problem is None
    assert main.verdict is not None
    assert main.verdict["verdict"] == "CONTRADICTED"
    (gate,) = main.verdict["deciding_gates"]
    assert (gate["tag"], gate["target"], gate["origins"]) == (
        "FACTCHECK_RATED", "C1", ["domain:factcheck.org"]
    )  # fmt: skip
    assert any(note.startswith("open: C2 (event) is UNVERIFIED") for note in main.verdict["notes"])


@pytest.mark.slow
def test_a_syndicated_copy_is_one_source_with_its_original() -> None:
    """Three pages, two origins: `SUPPORTED`. The two copies alone: one origin, `UNVERIFIED`."""
    main, copies = run_case.run_case(SUPPORTED)
    assert (main.problem, copies.problem) == (None, None)
    assert main.verdict is not None
    assert copies.verdict is not None
    (gate,) = main.verdict["deciding_gates"]
    assert (gate["tag"], gate["evidence_ids"]) == ("SOURCE_QUOTED", ["E1", "E2", "E3"])
    assert gate["origins"] == ["domain:example.com", "domain:example.net"]
    assert (copies.scenario, copies.verdict["verdict"]) == ("copies-only", "UNVERIFIED")


@pytest.mark.slow
def test_without_the_text_comparison_the_claim_is_not_supported(tmp_path: Path) -> None:
    """The case rests on `textmatch.py`: `SUPPORTED` is withheld from pages not compared."""

    def change(data: dict[str, Any]) -> None:
        data["pipeline"] = [c for c in data["pipeline"] if c[0] != "textmatch.py"]
        del data["variants"]

    assert problems(edited(SUPPORTED, tmp_path, change)) == [
        "verdict: expected 'SUPPORTED', found 'UNVERIFIED'"
    ]


@pytest.mark.parametrize("case", BOTH, ids=lambda p: p.name)
def test_each_case_checks_the_status_and_the_origins_of_its_claims(case: Path) -> None:
    points = {(p["file"], p["pointer"]) for p in load(case)["checkpoints"] if isinstance(p, dict)}
    assert ("report/report.json", "/result/claims/0/status") in points
    assert any(pointer.startswith("/result/claims/0/origins_") for _, pointer in points)


# --- 2. A changed expectation fails -----------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize(
    ("case", "found", "other"),
    [(CONTRADICTED, "CONTRADICTED", "SUPPORTED"), (SUPPORTED, "SUPPORTED", "UNVERIFIED")],
    ids=lambda v: v.name if isinstance(v, Path) else v,
)
def test_a_changed_expected_verdict_fails(
    case: Path, found: str, other: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    changed = edited(case, tmp_path, lambda d: d["expected"].update(verdict=other))
    assert run_case.main([str(changed)]) == 1
    out = capsys.readouterr().out
    assert f"[main]: {found}: FAIL: verdict: expected '{other}', found '{found}'" in out


@pytest.mark.slow
def test_a_changed_claim_status_fails_its_checkpoint(tmp_path: Path) -> None:
    def change(data: dict[str, Any]) -> None:
        for point in data["checkpoints"]:
            if isinstance(point, dict) and point["pointer"] == "/result/claims/1/status":
                point["equals"] = "SUPPORTED"

    (problem,) = problems(edited(CONTRADICTED, tmp_path, change))
    assert problem is not None
    assert "/result/claims/1/status: expected 'SUPPORTED', found 'UNVERIFIED'" in problem


# --- 4. No third-party text -------------------------------------------------------------------


def test_every_claims_case_is_checked() -> None:
    assert set(BOTH) <= set(CLAIMS)


@pytest.mark.parametrize("case", CLAIMS, ids=lambda p: p.name)
def test_the_case_is_marked_as_written_for_the_project(case: Path) -> None:
    data = load(case)
    assert data["license"] == "MIT (project; synthetic text and pages written for the case)"
    assert data["sources"] == []
    assert "synthetic" in data["title"]


@pytest.mark.parametrize("case", CLAIMS, ids=lambda p: p.name)
def test_every_recorded_answer_is_the_generators_own_page(case: Path) -> None:
    """Each recording is a page of the case's generator, byte for byte, or the absent robots
    file: nothing fetched from a real site is stored. An address outside the reserved domains
    (a rating counts only from a listed fact-checker) says on the page that it is synthetic."""
    name = case.name.replace("-", "_")
    generator: Any = importlib.import_module(f"tests.fixtures.case_{name}")
    routes = generator.web().routes
    answers = [
        json.loads(p.read_text("utf-8"))
        | {"body": p.with_suffix(".body").read_bytes()}
        for p in (case / "recorded").glob("*.json")
    ]  # fmt: skip
    assert {a["url"] for a in answers if not a["url"].endswith("/robots.txt")} == set(routes)
    for answer in answers:
        if answer["url"].endswith("/robots.txt"):
            assert answer["body"] == b"not found"
            continue
        assert answer["body"] == routes[answer["url"]].content
        host = urlsplit(answer["url"]).hostname or ""
        if not any(host == name or host.endswith(f".{name}") for name in RESERVED):
            text = answer["body"].decode("utf-8")
            assert "<title>Synthetic test page" in text
            assert "No fact-checker published it" in text
    assert "synthetic" in (generator.__doc__ or "")


@pytest.mark.parametrize("case", CLAIMS, ids=lambda p: p.name)
def test_the_input_text_names_no_account_and_no_address(case: Path) -> None:
    text = (case / load(case)["input"]["text"]).read_text("utf-8")
    assert not re.search(r"@\w|https?://", text)


# --- The fields of each mode ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda d: d.pop("input"), "needs input"),
        (lambda d: d["claims"][0].pop("span"), "a span for each claim"),
        (lambda d: d.update(media=[{"fixture": "camera", "license": "MIT"}]), "for a media case"),
        (lambda d: d.update(media=[]), "for a media case"),
        (lambda d: d.update(claimed_context="x"), "for a media case"),
        (lambda d: d.update(search_skipped="declined"), "for a media case"),
        (lambda d: d["expected"].update(image="report/evidence.jpg"), "no evidence image"),
        (lambda d: d["input"].update(text="none.txt"), "no none.txt in the case"),
        (lambda d: d["input"].update(text="../post.txt"), "input.text"),
        (lambda d: d.pop("mode"), "a media case needs media"),
        (lambda d: d.update(mode="text"), "mode"),
    ],
    ids=["no-input", "no-span", "media", "empty-media", "context", "search-skipped", "image",
         "missing-text", "outside", "no-mode", "unknown-mode"],
)  # fmt: skip
def test_a_claims_case_takes_its_own_fields_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Change, why: str
) -> None:
    case = edited(CONTRADICTED, tmp_path, change)
    assert run_case.main([str(case)]) == 2
    assert why in capsys.readouterr().err


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(input={"text": "case.txt"}),
        lambda d: d.update(skips=[{"span": "old town", "reason": "other"}]),
        lambda d: d.update(skips=[]),
        lambda d: d["claims"][0].update(span="old town"),
        lambda d: d["variants"][0]["claims"][0].update(span="old town"),
        lambda d: d.pop("claimed_context"),
    ],
    ids=["input", "skips", "empty-skips", "span", "variant-span", "no-context"],
)
def test_a_media_case_takes_no_claims_field(tmp_path: Path, change: Change) -> None:
    case = edited(REPO_ROOT / "cases" / "ooc-0001", tmp_path, change)
    with pytest.raises(run_case.CaseError, match=r"media case|claims case"):
        run_case.load_case(case)


# --- record_case.py ---------------------------------------------------------------------------


def kept_run(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, Path]:
    """A replay of the case's main scenario with a command log: the run, its log and a new case
    directory that holds the recordings only."""
    case = edited(source, tmp_path / "source", lambda d: d.pop("variants", None))
    log = tmp_path / "commands.jsonl"
    monkeypatch.setenv("IRR_COMMAND_LOG", str(log))
    outcomes = run_case.run_case(case, tmp_path / "runs")
    monkeypatch.delenv("IRR_COMMAND_LOG")
    assert [o.problem for o in outcomes] == [None]
    out = tmp_path / "cases" / "claims-9001"
    out.mkdir(parents=True)
    shutil.copytree(source / "recorded", out / "recorded")
    return tmp_path / "runs" / "main" / RUN, log, out


def record(run: Path, log: Path, out: Path, *extra: str) -> int:
    argv = ["--run", str(run), "--log", str(log), "--out", str(out), "--title", "Recorded"]
    return record_case.main([*argv, *extra])


@pytest.mark.slow
@pytest.mark.parametrize("source", BOTH, ids=lambda p: p.name)
def test_a_claims_run_becomes_an_equivalent_case_that_replays(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, log, out = kept_run(source, tmp_path, monkeypatch)
    assert record(run, log, out) == 0
    made, want = load(out), load(source)
    for key in ("mode", "claims", "skips", "pipeline", "evidence", "expected", "settings"):
        assert made[key] == want[key], key
    assert made["input"] == want["input"] | {"text": "input.txt"}
    text = (source / want["input"]["text"]).read_text("utf-8")
    assert (out / "input.txt").read_text("utf-8").split() == text.split()
    assert not {"media", "claimed_context", "search_skipped"} & set(made)
    pointers = {p["pointer"] for p in made["checkpoints"] if isinstance(p, dict)}
    assert {"/result/input", "/result/claims", "/result/not_checked"} <= pointers
    assert made["license"].startswith("not stated"), "a person states who wrote the text"
    assert problems(out) == [None]


@pytest.mark.slow
def test_a_text_or_an_input_changed_after_the_run_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The case would say that the run checked another text, or one typed out from a picture."""
    run, log, out = kept_run(CONTRADICTED, tmp_path, monkeypatch)
    board, text = run / "board.json", run / "input" / "text.txt"
    as_run = board.read_text("utf-8")
    data = json.loads(as_run)
    data["result"]["input"]["transcribed"] = True
    board.write_text(json.dumps(data), "utf-8")
    assert record(run, log, out) == 1
    assert "/result/input" in capsys.readouterr().err
    board.write_text(as_run, "utf-8")
    text.chmod(0o644)
    text.write_text(text.read_text("utf-8") + "One more sentence.\n", "utf-8")
    assert record(run, log, out) == 1
    assert "/result/input" in capsys.readouterr().err
    assert not (out / "case.json").exists()


@pytest.mark.slow
def test_force_leaves_no_text_of_the_replaced_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, log, out = kept_run(CONTRADICTED, tmp_path, monkeypatch)
    shutil.copyfile(CONTRADICTED / "case.json", out / "case.json")
    shutil.copyfile(CONTRADICTED / "post.txt", out / "post.txt")
    assert record(run, log, out, "--force") == 0
    assert sorted(p.name for p in out.glob("*.txt")) == ["input.txt"]


LOCAL_PAGE = "https://harbour-news.example.org/2026/06/water-points"


def from_a_page(data: dict[str, Any]) -> None:
    """`claims-0001` as a check of the local report it fetches: the run starts from its address."""
    data["input"] = {"url": LOCAL_PAGE, "fetch": "pages/input.json", "pointer": "/result/items/0"}
    data["claims"] = [{"kind": "event", "text": "Three water points opened in Marlow Bay in June "
                       "2026.", "span": "opened three water points at the harbour"}]  # fmt: skip
    data["skips"] = [{"span": "Volunteers of the rowing club carried bottles", "reason": "other"}]
    fetch = ["fetch.py", "--run", "{run}", "--url", LOCAL_PAGE, "--page-pictures", "0",
             "--out", "pages/input.json"]  # fmt: skip
    review = data["pipeline"][:2]
    compare = ["textmatch.py", "--run", "{run}", "--fetch", "pages/input.json",
               "--fetch", "pages/reviews.json"]  # fmt: skip
    data["pipeline"] = [fetch, *review, compare]
    data["evidence"] = [data["evidence"][0] | {"target": "C1", "strength": 1}]
    data["expected"] = {"verdict": "UNVERIFIED", "key_gates": []}
    data["checkpoints"] = [
        {"file": "board.json", "pointer": "/result/input/origin", "equals": "domain:example.org"}
    ]


@pytest.mark.slow
def test_a_run_whose_text_came_from_a_page_becomes_a_case_that_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = edited(CONTRADICTED, tmp_path / "page", from_a_page)
    run, log, out = kept_run(source, tmp_path, monkeypatch)
    assert "input set" in " ".join(
        " ".join(json.loads(line)["argv"]) for line in log.read_text("utf-8").splitlines()
    )
    assert record(run, log, out) == 0
    made, want = load(out), load(source)
    for key in ("input", "claims", "skips", "pipeline", "evidence"):
        assert made[key] == want[key], key
    assert made["expected"]["verdict"] == "UNVERIFIED"
    assert list(out.glob("*.txt")) == [], "the page's text is in recorded/ only"
    (stated,) = [p["equals"] for p in made["checkpoints"]
                 if isinstance(p, dict) and p["pointer"] == "/result/input"]  # fmt: skip
    assert stated["url"]["text"] == LOCAL_PAGE
    assert problems(out) == [None]


@pytest.mark.slow
def test_a_page_input_that_the_pipeline_does_not_fetch_fails(tmp_path: Path) -> None:
    def change(data: dict[str, Any]) -> None:
        from_a_page(data)
        data["pipeline"] = data["pipeline"][1:3]
        del data["evidence"]

    (problem,) = problems(edited(CONTRADICTED, tmp_path, change))
    assert problem is not None
    assert "no command of the pipeline writes the input's pages/input.json" in problem


@pytest.mark.parametrize(
    "change",
    [
        lambda i: i.update(text="post.txt"),
        lambda i: i.pop("url"),
        lambda i: i.pop("fetch"),
        lambda i: i.pop("pointer"),
        lambda i: i.update(transcribed=True),
        lambda i: i.update(fetch="../input.json"),
        lambda i: i.update(pointer="/result/items/0/text"),
    ],
    ids=["text-too", "no-url", "no-fetch", "no-pointer", "transcribed", "outside", "pointer"],
)
def test_a_page_input_takes_an_address_a_fetch_output_and_a_pointer(
    tmp_path: Path, change: Change
) -> None:
    def both(data: dict[str, Any]) -> None:
        from_a_page(data)
        change(data["input"])

    with pytest.raises(run_case.CaseError, match="input"):
        run_case.load_case(edited(CONTRADICTED, tmp_path, both))


@pytest.mark.slow
def test_a_claims_run_takes_no_fixture_and_needs_its_input_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run, log, out = kept_run(CONTRADICTED, tmp_path, monkeypatch)
    assert record(run, log, out, "--fixture", "camera") == 2
    assert "a claims run has none" in capsys.readouterr().err
    board = json.loads((run / "board.json").read_text("utf-8"))
    board["result"]["input"]["text"] = None
    (run / "board.json").write_text(json.dumps(board), "utf-8")
    assert record(run, log, out) == 2
    assert "the run has no input text" in capsys.readouterr().err
    assert not (out / "case.json").exists()


@pytest.mark.slow
def test_a_run_on_a_picture_still_needs_its_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run, log, out = kept_run(REPO_ROOT / "cases" / "ooc-0001", tmp_path, monkeypatch)
    assert record(run, log, out) == 2
    assert "--fixture is required" in capsys.readouterr().err
