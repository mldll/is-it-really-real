"""ADR-0028 Q5 (M6-06 AC5, SCRIPT-CONTRACT section 9): no script output replaces the board or
another schema's recorded output.

`RunDir.write_output` refuses (exit 4) `board.json` at the run's top level and any path whose
latest ledger line names another schema; the file is left unchanged. Each script that writes an
output is run with `--out board.json` and with `--out` onto a recorded output of another
schema, on one offline run that holds an output of every schema the pipeline makes
(`tests/test_provenance_end_to_end.pipeline`). A re-run onto its own schema's output still works
where the script allows it. A structural test checks that every script writes its envelopes
through `RunDir.write_output` only, so no script can skip the guard.
"""

import ast
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import aigen
import board
import browsersearch
import context
import crop
import evidence
import factcheck
import fetch
import firstseen
import forensics
import httpx
import intake
import keyframes
import match
import pytest
import report
import revsearch
from irr_common.cli import RefusedError
from irr_common.envelope import Envelope
from irr_common.http import HttpClient, Throttle
from irr_common.outputs import latest_records
from irr_common.rundir import RunDir

from tests.conftest import TEST_OUTPUT_CREATED_AT
from tests.context_fixtures import make_crop
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_fetch import PUBLIC_IP, Site, html
from tests.test_provenance_end_to_end import Copy, archive, cli, pipeline

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "is-it-really-real" / "scripts"
TIME = '{"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"}'
PLACE = '{"lat": 46.52, "lon": 6.63, "radius_m": 2000}'
INTAKE = "intake/intake.json"


@pytest.fixture(scope="module")
def made(
    tmp_path_factory: pytest.TempPathFactory, media: MediaFixtures
) -> tuple[RunDir, dict[str, str]]:
    """One run with an output of each pipeline schema: the run and schema -> recorded path."""
    tmp = tmp_path_factory.mktemp("guard")
    copies = [Copy("https://a-site.com/p", "https://a-site.com/i.jpg", media.camera)]

    class _Caps:  # pipeline() reads capsys only to drain it
        def readouterr(self) -> tuple[str, str]:
            return "", ""

    run, _ = pipeline(tmp, _Caps(), media, copies, [("time", TIME), ("place", PLACE)])
    make_crop(run)
    paths: dict[str, str] = {}
    for path, record in sorted(latest_records(run).items()):
        paths.setdefault(record.schema_, path)
    return run, paths


def _snapshot(run: RunDir, rel: str) -> bytes:
    return (run.path / rel).read_bytes()


def _ledger_lines(run: RunDir) -> int:
    return len((run.path / ".irr" / "outputs.jsonl").read_text("utf-8").splitlines())


Caller = Callable[[RunDir, str, Any], tuple[int, str]]


def _cli(main: Callable[[list[str] | None], int], *argv: str) -> Caller:
    def call(run: RunDir, out: str, capsys: Any) -> tuple[int, str]:
        code, _, err = cli(main, [*(a.replace("{run}", str(run.path)) for a in argv),
                                  "--out", out], capsys)  # fmt: skip
        return code, err

    return call


def _fetch(run: RunDir, out: str, capsys: Any) -> tuple[int, str]:
    request = fetch.Request(url="https://a-site.com/p")
    site = Site({"https://a-site.com/p": html("A photo.")})
    try:
        with site.client(run.path.parent / "fetch-cache") as client:
            fetch.run_fetch(run, [request], client=client, inputs=[], params={}, out=out,
                            throttle=Throttle(enabled=False))  # fmt: skip
    except RefusedError as err:
        return int(err.code), err.message
    return 0, ""


def _firstseen(run: RunDir, out: str, capsys: Any) -> tuple[int, str]:
    match_path = next(p for p, r in latest_records(run).items() if r.schema_ == "irr.match/1")
    client = HttpClient(
        run.path.parent / "wayback-cache",
        transport=httpx.MockTransport(archive([], run)),
        resolver=lambda host: [PUBLIC_IP],
        sleep=lambda s: None,
    )
    try:
        with client:
            firstseen.run_firstseen(run, match=match_path, out=out, client=client,
                                    throttle=Throttle(enabled=False))  # fmt: skip
    except RefusedError as err:
        return int(err.code), err.message
    return 0, ""


def _browsersearch(run: RunDir, out: str, capsys: Any) -> tuple[int, str]:
    page = run.path / "saved" / "page.html"
    page.parent.mkdir(exist_ok=True)
    page.write_text("<html><body><p>No results.</p></body></html>", "utf-8")
    code, _, err = cli(browsersearch.main, ["--run", str(run.path), "--engine", "bing",
                                          "--from-page", "saved/page.html", "--out", out],
                     capsys)  # fmt: skip
    return code, err


CALLERS: dict[str, tuple[Caller, str]] = {
    # script -> (how it is run with --out, the schema it writes)
    "intake.py": (_cli(intake.main, "--run", "{run}"), "irr.intake/1"),
    "forensics.py": (_cli(forensics.main, "--run", "{run}"), "irr.forensics/1"),
    "aigen.py": (_cli(aigen.main, "--run", "{run}"), "irr.aigen/1"),
    "revsearch.py": (_cli(revsearch.main, "links", "--run", "{run}"), "irr.revsearch/1"),
    "browsersearch.py": (_browsersearch, "irr.revsearch/1"),
    "fetch.py": (_fetch, "irr.fetch/1"),
    "match.py": (_cli(match.main, "--run", "{run}"), "irr.match/1"),
    "firstseen.py": (_firstseen, "irr.firstseen/1"),
    "factcheck.py": (
        _cli(factcheck.main, "links", "--run", "{run}"),
        "irr.factcheck/1",
    ),
    "context.py": (
        _cli(
            context.main,
            "sun",
            "--run",
            "{run}",
            "--time",
            "C1",
            "--place",
            "C2",
            "--crop",
            "crops/street.png",
            "--shows",
            "direct-sunlight",
        ),
        "irr.context/1",
    ),
    "crop.py": (
        _cli(crop.main, "--run", "{run}", "--from", "crops/street.png", "--box", "0,0,8,8"),
        "irr.crop/1",
    ),
    "board.py": (_cli(board.main, "verdict", "--run", "{run}"), "irr.verdict/1"),
    # M6-03: its --out must lie under report/, so both refusals come before the verdict is read
    "evidence.py": (_cli(evidence.main, "--run", "{run}"), "irr.evidence/1"),
    # M6-02: as evidence.py, its --out must lie under report/ (refused before the verdict)
    "report.py": (_cli(report.main, "--run", "{run}"), "irr.report/1"),
}


@pytest.mark.parametrize("script", sorted(CALLERS))
def test_no_script_writes_over_the_board(
    made: tuple[RunDir, dict[str, str]], capsys: Any, script: str
) -> None:
    run, _ = made
    call, _ = CALLERS[script]
    before, lines = _snapshot(run, "board.json"), _ledger_lines(run)
    code, message = call(run, "board.json", capsys)
    assert code == 4
    assert "board.json" in message
    assert _snapshot(run, "board.json") == before
    assert _ledger_lines(run) == lines


@pytest.mark.parametrize("script", sorted(CALLERS))
def test_no_script_replaces_another_schemas_recorded_output(
    made: tuple[RunDir, dict[str, str]], capsys: Any, script: str
) -> None:
    run, paths = made
    call, schema = CALLERS[script]
    victim = paths["irr.match/1" if schema == "irr.intake/1" else "irr.intake/1"]
    before, lines = _snapshot(run, victim), _ledger_lines(run)
    code, message = call(run, victim, capsys)
    assert code == 4
    assert victim in message
    assert _snapshot(run, victim) == before
    assert _ledger_lines(run) == lines


@pytest.mark.parametrize(
    "script", ["intake.py", "forensics.py", "match.py", "revsearch.py", "crop.py"]
)
def test_a_rerun_onto_its_own_schemas_output_still_works(
    made: tuple[RunDir, dict[str, str]], capsys: Any, script: str
) -> None:
    run, _ = made
    call, schema = CALLERS[script]
    rel = f"guard/{script}.json"
    assert call(run, rel, capsys)[0] == 0
    assert call(run, rel, capsys)[0] == 0
    assert latest_records(run)[rel].schema_ == schema


def test_keyframes_refuses_the_board_and_another_schemas_output(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    if media.video is None:
        pytest.skip("ffmpeg is not installed")
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, _, err = cli(board.main, ["init", "--run", str(target), "--subject", str(media.video),
                                    "--context", "a video"], capsys)  # fmt: skip
    assert code == 0, err
    run = RunDir.open(target)
    code, _, err = cli(intake.main, ["--run", str(run.path)], capsys)
    assert code == 0, err
    for victim in ("board.json", INTAKE):
        before = _snapshot(run, victim)
        argv = ["--run", str(run.path), "--file", "input/video.mp4", "--out", victim]
        assert cli(keyframes.main, argv, capsys)[0] == 4
        assert _snapshot(run, victim) == before


def test_textmatch_refuses_the_board_and_another_schemas_output(
    tmp_path: Path, capsys: Any
) -> None:
    """`textmatch.py` takes a claims run (the module's run is a media run, which it refuses)."""
    from tests.conftest import record_fetch, write_test_output
    from tests.test_textmatch import post_run, textmatch_cli
    from tests.textmatch_fixtures import PAGES

    run = post_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(run, *PAGES["daily"])
    write_test_output(run, "other/record.json", {}, schema="irr.test/1")
    for victim in ("board.json", "other/record.json", fetch_rel):
        before, lines = _snapshot(run, victim), _ledger_lines(run)
        code, _, err = textmatch_cli(run, capsys, [fetch_rel], "--out", victim)
        assert code == 4
        assert victim in err
        assert _snapshot(run, victim) == before
        assert _ledger_lines(run) == lines
    assert textmatch_cli(run, capsys, [fetch_rel], "--out", "guard/t.json")[0] == 0
    assert textmatch_cli(run, capsys, [fetch_rel], "--out", "guard/t.json")[0] == 0


def test_write_output_refuses_case_variants_and_reads_the_ledger(tmp_path: Path) -> None:
    """The unit rule: `BOARD.json` and a case variant of a recorded path are refused too; a
    path the ledger does not know, or one it records with the same schema, is written."""
    path = tmp_path / "20260101T000000Z-0000000a"
    path.mkdir()
    run = RunDir.open(path)

    def doc(schema: str) -> Envelope[Any]:
        return Envelope[Any](schema_=schema, tool="t", tool_version="0",
                             created_at=TEST_OUTPUT_CREATED_AT, run_id=run.run_id, inputs=[],
                             params={}, result={})  # fmt: skip

    (path / "board.json").write_text("{}", "utf-8")
    for name in ("board.json", "BOARD.json", "./board.json"):
        with pytest.raises(RefusedError, match=r"refusing to write over board\.json"):
            run.write_output(name, doc("irr.test/1"))
    assert (path / "board.json").read_text("utf-8") == "{}"
    run.write_output("out/a.json", doc("irr.test/1"))
    run.write_output("out/a.json", doc("irr.test/1"))  # a re-run of the same schema
    with pytest.raises(
        RefusedError, match=r"refusing to replace out/a\.json: it holds irr\.test/1"
    ):
        run.write_output("out/a.json", doc("irr.test/2"))
    if (path / "out" / "A.json").exists():  # a case-insensitive file system
        with pytest.raises(RefusedError):
            run.write_output("out/A.json", doc("irr.test/2"))
    assert json.loads((path / "out" / "a.json").read_text("utf-8"))["schema"] == "irr.test/1"
    run.write_output("board.json.bak", doc("irr.test/2"))  # only the board's own name


def _writes_envelopes_only_through_write_output(source: str) -> list[str]:
    """Calls in `source` that write an envelope or a JSON file past `RunDir.write_output`."""
    bad: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
            )
            if name in {"write_envelope", "write_json"}:
                bad.append(name)
    return bad


@pytest.mark.parametrize(
    "script", sorted(p.name for p in SCRIPTS.glob("*.py") if p.name != "doctor.py")
)
def test_every_script_writes_its_outputs_through_write_output(script: str) -> None:
    """SCRIPT-CONTRACT section 9: one guard for all scripts. `doctor.py` writes no run output;
    `board.py` writes `board.json` through `board_store.save_board`, not a script output.
    `search.py` takes a claims run: its refusals are in `tests/test_search.py` (M9-07)."""
    source = (SCRIPTS / script).read_text("utf-8")
    assert _writes_envelopes_only_through_write_output(source) == []
    assert "write_output(" in source
    assert script in CALLERS or script in ("keyframes.py", "textmatch.py", "search.py")
