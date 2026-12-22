"""Tests for the board in claims mode (task M9-04, ADR-0036), by acceptance criterion.

Boards are built through the CLI. Gate tags come from a test-only predicate for `irr.test/1`
that returns the tags listed in the cited object's `tags` field (as in
`test_board_cli_check_verdict.py`), so `SOURCE_QUOTED` and `FACTCHECK_RATED` can be
put on any item; the board's own ones (M9-07) are in `test_board_claims_gates.py`.
"""

import json
import stat
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common import envelope
from irr_common.board_check import check_board
from irr_common.board_gates import GateContext, GateTag, clear_gates_for_tests, register_gate
from irr_common.board_model import Board, ClaimsInput, FetchRef
from irr_common.board_rules import VerdictReport, derive_verdict
from irr_common.board_store import BOARD_FILE, load_board
from irr_common.cli import BadInputError, run_main
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.conftest import record_fetch, write_test_output

FIXED_NOW = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
TEST_SCHEMA = "irr.test/1"
BROKEN_SCHEMA = "irr.test/2"
INPUT = "input/text.txt"
SPAN_NUMBER = "1,200 people were evacuated from Riverton"
SPAN_QUOTE = "the worst flood in a century"
SPAN_OPINION = "I think it will happen again"
CLEAN_TEXT = (
    f"Officials said {SPAN_NUMBER} on 3 May 2026. "
    f'The mayor called it "{SPAN_QUOTE}". {SPAN_OPINION}.\n'
)
# A BOM and two invisible characters (U+200B, U+2060) that the input must not keep.
RAW_TEXT = "\ufeff" + CLEAN_TEXT.replace("Officials", "Offi\u200bcials").replace(
    "mayor", "may\u2060or"
)
URL = "https://news.example.co.uk/riverton/flood"
PAGE_TEXT = f"Riverton news.\nOfficials said {SPAN_NUMBER} on 3 May 2026.\n"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


def broken(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate with a bug: it raises on every object."""
    raise KeyError("rating")


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(BROKEN_SCHEMA, broken)
    yield
    clear_gates_for_tests()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)


def cli(
    argv: list[str], capsys: pytest.CaptureFixture[str], main: Callable[..., int] = board.main
) -> tuple[int, str, str]:
    """Run a script's main through run_main, as its entry point does; return code, out, err."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def ok(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    code, out, err = cli(argv, capsys)
    assert code == 0, err
    return out


def refused(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    """Run argv, which must exit 2; return stderr."""
    code, out, err = cli(argv, capsys)
    assert code == 2, out + err
    return err


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under `root` with its bytes: to show that a refused command wrote nothing."""
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def run_of(out: str) -> RunDir:
    line = next(line for line in out.splitlines() if line.startswith("run: "))
    return RunDir.open(Path(line.removeprefix("run: ")))


def text_file(tmp_path: Path, data: bytes | str = RAW_TEXT, name: str = "post.txt") -> Path:
    path = tmp_path / "src" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return path


def init_argv(tmp_path: Path, *extra: str) -> list[str]:
    return ["init", "--run", str(tmp_path / "irr-runs"), *extra]


def claims_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> RunDir:
    """A claims run of RAW_TEXT (pasted), with any further init flags."""
    out = ok(
        init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path)), *extra), capsys
    )
    return run_of(out)


def media_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir(parents=True, exist_ok=True)
    subject.write_bytes(b"fake jpeg bytes")
    argv = init_argv(tmp_path, "--subject", str(subject), "--context", "Flood in Riverton")
    return run_of(ok(argv, capsys))


def claim(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    kind: str = "number",
    span: str = SPAN_NUMBER,
    text: str = "About 1,200 people were evacuated from Riverton.",
) -> None:
    argv = ["claim", "add", "--run", str(run.path), "--kind", kind, "--text", text, "--span", span]
    ok(argv, capsys)


def gate_item(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    tags: list[str],
    *,
    direction: str = "supports",
    origin: str = "domain:a.org",
    strength: float = 20,
    target: str = "C1",
    schema: str = TEST_SCHEMA,
) -> None:
    """A `computed` item citing a recorded output that traces to the input and carries `tags`."""
    rel = f"test/out-{len(load_board(run).evidence) + 1}.json"
    write_test_output(run, rel, {"tags": tags, "output": rel}, schema=schema)
    argv = ["evidence", "add", "--run", str(run.path), "--target", target]
    argv += ["--direction", direction, "--kind", "computed", "--strength", f"{strength:g}"]
    argv += ["--file", rel, "--family", "test", "--origin", origin, "--why", "Test evidence."]
    ok(argv, capsys)


def verdict(run: RunDir, capsys: pytest.CaptureFixture[str]) -> VerdictReport:
    out = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    return VerdictReport.model_validate(json.loads(out)["result"])


def edit_board(run: RunDir, change: Callable[[dict[str, Any]], None]) -> None:
    """Edit board.json by hand, as an agent could."""
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data["result"])
    path.write_text(json.dumps(data), encoding="utf-8")


def issue_codes(run: RunDir, capsys: pytest.CaptureFixture[str]) -> dict[str, list[dict[str, Any]]]:
    _, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    by_code: dict[str, list[dict[str, Any]]] = {}
    for issue in json.loads(out)["result"]["issues"]:
        by_code.setdefault(issue["code"], []).append(issue)
    return by_code


# AC1: init --mode claims --text, --url, --transcribed; media boards unchanged


def test_init_claims_writes_a_read_only_clean_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    path = run.path / INPUT
    assert path.read_bytes() == CLEAN_TEXT.encode("utf-8")  # BOM and invisible characters gone
    assert not path.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    b = load_board(run)
    assert b.mode == "claims"
    assert b.subject is None
    assert b.input is not None
    assert b.input.text is not None
    assert b.input.text.path == INPUT
    assert (b.input.url, b.input.origin, b.input.transcribed) == (None, None, False)
    assert b.subject_files == [b.input.text]
    raw = json.loads((run.path / BOARD_FILE).read_text(encoding="utf-8"))["result"]
    assert "subject" not in raw
    assert raw["input"]["untrusted"] is True


def test_init_claims_records_url_origin_and_transcribed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys, "--url", URL, "--transcribed")
    claims_input = load_board(run).input
    assert claims_input is not None
    assert claims_input.url == URL
    assert claims_input.origin == "domain:example.co.uk"
    assert claims_input.transcribed is True
    assert claims_input.fetch is None


def test_init_claims_names_the_run_after_the_clean_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import hashlib

    run = claims_run(tmp_path, capsys)
    assert run.path.name.endswith("-" + hashlib.sha256(CLEAN_TEXT.encode()).hexdigest()[:8])
    out = ok(init_argv(tmp_path / "u", "--mode", "claims", "--url", URL), capsys)
    assert run_of(out).path.name.endswith("-" + hashlib.sha256(URL.encode()).hexdigest()[:8])


def test_media_board_is_unchanged(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = media_run(tmp_path, capsys)
    raw = json.loads((run.path / BOARD_FILE).read_text(encoding="utf-8"))["result"]
    assert raw["mode"] == "media"
    assert "input" not in raw
    assert "not_checked" not in raw
    assert not (run.path / INPUT).exists()
    report_ = verdict(run, capsys)
    assert report_.mode == "media"
    assert report_.media_integrity() is not None


def test_a_board_written_before_m9_04_loads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A media board without the new fields (as written before M9-04) loads in media mode."""
    run = media_run(tmp_path, capsys)
    b = load_board(run)
    data = b.model_dump(mode="json")
    for key in ("input", "not_checked"):
        data.pop(key, None)
    old = Board.model_validate(data)
    assert old.mode == "media"
    assert old.input is None
    assert old.not_checked == []
    assert derive_verdict(old, {}).verdict == derive_verdict(b, {}).verdict


# AC2: every refusal exits 2 and writes nothing


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--mode", "claims", "--text", "T", "--subject", "S"], "takes no --subject"),
        (["--mode", "claims", "--text", "T", "--context", "x"], "takes no --context"),
        (["--mode", "claims"], "needs --text FILE or --url URL"),
        (["--mode", "claims", "--url", URL, "--transcribed"], "--transcribed"),
        (["--subject", "S", "--context", "x", "--text", "T"], "only for --mode claims"),
        (["--subject", "S", "--context", "x", "--url", URL], "only for --mode claims"),
        (["--subject", "S", "--context", "x", "--transcribed"], "only for --mode claims"),
    ],
    ids=[
        "subject",
        "context",
        "none",
        "transcribed-alone",
        "media-text",
        "media-url",
        "media-transcribed",
    ],
)
def test_init_refuses_mixed_mode_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str], message: str
) -> None:
    files = {"T": str(text_file(tmp_path)), "S": str(text_file(tmp_path, b"jpeg", "s.jpg"))}
    err = refused(init_argv(tmp_path, *(files.get(a, a) for a in extra)), capsys)
    assert message in err
    assert snapshot(tmp_path / "irr-runs") == {}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"caf\xe9 au lait is not UTF-8 at all", "UTF-8"),
        (b"   \n\t\n", "no visible text"),
        ("\u200b\u2060 \n".encode(), "no visible text"),
        (b"x" * (64 * 1024 + 1), "over 65536 bytes"),
    ],
    ids=["not-utf8", "blank", "invisible-only", "oversized"],
)
def test_init_refuses_bad_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], data: bytes, message: str
) -> None:
    argv = init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path, data)))
    assert message in refused(argv, capsys)
    assert snapshot(tmp_path / "irr-runs") == {}


def test_init_takes_text_of_exactly_64_kib(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = b"y" * (64 * 1024)
    out = ok(
        init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path, data))), capsys
    )
    assert (run_of(out).path / INPUT).read_bytes() == data


@pytest.mark.parametrize(
    "url",
    [
        "https://localhost/a",
        "https://192.0.2.1/a",
        "https://co.uk/a",
        "ftp://example.com/a",
        "https://example.com/a b",
        "example.com/a",
        "https://example.com/" + "a" * 2048,
        "https://user:pw@example.com/a",
        "https://example.com/a?id=1&Token=abc",
        "https://example.com/a?api_key=abc",
    ],
    ids=[
        "localhost",
        "ip",
        "public-suffix",
        "ftp",
        "space",
        "no-scheme",
        "too-long",
        "userinfo",
        "token",
        "api-key",
    ],
)
def test_init_refuses_a_url_without_a_registrable_domain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str
) -> None:
    refused(init_argv(tmp_path, "--mode", "claims", "--url", url), capsys)
    assert snapshot(tmp_path / "irr-runs") == {}


def pending_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str = URL) -> RunDir:
    return run_of(ok(init_argv(tmp_path, "--mode", "claims", "--url", url), capsys))


@pytest.mark.parametrize(
    "argv",
    [
        ["claim", "add", "--kind", "number", "--text", "A number.", "--span", SPAN_NUMBER],
        ["skip", "add", "--span", SPAN_OPINION, "--reason", "opinion"],
    ],
    ids=["claim", "skip"],
)
def test_claim_and_skip_need_a_set_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    run = pending_run(tmp_path, capsys)
    before = snapshot(run.path)
    err = refused([*argv[:2], "--run", str(run.path), *argv[2:]], capsys)
    assert "set the input first: board.py input set" in err
    assert snapshot(run.path) == before


def input_set(run: RunDir, fetch_rel: str, pointer: str = "/result/items/0") -> list[str]:
    return ["input", "set", "--run", str(run.path), "--fetch", fetch_rel, "--pointer", pointer]


def test_input_set_refuses_a_set_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = pending_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(run, URL, PAGE_TEXT)
    ok(input_set(run, fetch_rel), capsys)
    before = snapshot(run.path)
    refused(input_set(run, fetch_rel), capsys)
    assert snapshot(run.path) == before
    # a run started with --text has its input set from the start
    pasted = claims_run(tmp_path / "p", capsys, "--url", URL)
    _, other = record_fetch(pasted, URL, PAGE_TEXT)
    before = snapshot(pasted.path)
    refused(input_set(pasted, other), capsys)
    assert snapshot(pasted.path) == before


def test_input_set_refuses_another_url(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = pending_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(run, "https://news.example.co.uk/other", PAGE_TEXT)
    before = snapshot(run.path)
    refused(input_set(run, fetch_rel), capsys)
    assert snapshot(run.path) == before


def test_input_set_refuses_an_untraced_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fetch record copied by hand is not a recorded output of the run."""
    run = pending_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(run, URL, PAGE_TEXT)
    copy = run.path / "fetch" / "copied.json"
    copy.write_bytes((run.path / fetch_rel).read_bytes())
    before = snapshot(run.path)
    err = refused(input_set(run, "fetch/copied.json"), capsys)
    assert "untraced" in err
    assert snapshot(run.path) == before


def test_input_set_refuses_a_missing_item_and_a_media_board(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = pending_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(run, URL, PAGE_TEXT)
    before = snapshot(run.path)
    refused(input_set(run, fetch_rel, "/result/items/1"), capsys)
    refused(input_set(run, fetch_rel, "/result/items/0/text"), capsys)
    assert snapshot(run.path) == before
    media = media_run(tmp_path / "m", capsys)
    _, media_fetch = record_fetch(media, URL, PAGE_TEXT)
    before = snapshot(media.path)
    refused(input_set(media, media_fetch), capsys)
    assert snapshot(media.path) == before


@pytest.mark.parametrize(
    ("span", "message"),
    [
        ("the river burst its banks overnight", "the span is not in the input"),
        ("3 May", "8 letters or digits"),
        ("x" * 501, "500"),
    ],
    ids=["absent", "short", "too-long"],
)
def test_claim_and_skip_refuse_a_bad_span(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], span: str, message: str
) -> None:
    run = claims_run(tmp_path, capsys)
    before = snapshot(run.path)
    base = ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "An event."]
    assert message in refused([*base, "--span", span], capsys)
    skip = ["skip", "add", "--run", str(run.path), "--span", span, "--reason", "other"]
    assert message in refused(skip, capsys)
    assert snapshot(run.path) == before


def test_claim_needs_a_span_in_claims_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    before = snapshot(run.path)
    refused(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "E."], capsys)
    assert snapshot(run.path) == before


def test_span_matches_across_spacing_and_case(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`quote_in_file` normalisation: the agent may retype the words with other spacing."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys, span="1,200  people were\nEVACUATED from Riverton")
    assert load_board(run).claims[0].span == "1,200  people were\nEVACUATED from Riverton"


@pytest.mark.parametrize("kind", ["source"])
def test_claims_mode_refuses_media_only_kinds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    run = claims_run(tmp_path, capsys)
    before = snapshot(run.path)
    argv = ["claim", "add", "--run", str(run.path), "--kind", kind, "--text", "A source claim."]
    assert "is a media-mode kind" in refused([*argv, "--span", SPAN_NUMBER], capsys)
    assert snapshot(run.path) == before


@pytest.mark.parametrize("kind", ["quote", "number"])
def test_media_mode_refuses_claims_only_kinds_and_spans(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    run = media_run(tmp_path, capsys)
    before = snapshot(run.path)
    err = refused(["claim", "add", "--run", str(run.path), "--kind", kind, "--text", "C."], capsys)
    assert "is a claims-mode kind" in err
    argv = ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "An event."]
    assert "--span is for claims-mode boards" in refused([*argv, "--span", SPAN_NUMBER], capsys)
    skip = ["skip", "add", "--run", str(run.path), "--span", SPAN_NUMBER, "--reason", "other"]
    assert "skip add is for claims-mode boards" in refused(skip, capsys)
    assert snapshot(run.path) == before


@pytest.mark.parametrize(
    ("target", "kind"),
    [
        ("H:authentic", "computed"),
        ("H:ai_generated", "computed"),
        ("C1", "detector"),
        ("C1", "observed"),
    ],
    ids=["hypothesis", "hypothesis-ai", "detector", "observed"],
)
def test_claims_mode_refuses_hypothesis_targets_and_picture_items(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], target: str, kind: str
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    write_test_output(run, "test/out.json", {"tags": [], "output": "x"})
    before = snapshot(run.path)
    argv = [
        "evidence",
        "add",
        "--run",
        str(run.path),
        "--target",
        target,
        "--direction",
        "supports",
        "--kind",
        kind,
        "--strength",
        "3",
        "--file",
        "test/out.json",
        "--origin",
        "domain:a.org",
        "--why",
        "Test.",
    ]
    err = refused(argv, capsys)
    expected = "has no integrity hypotheses" if target.startswith("H:") else "holds no picture"
    assert expected in err
    assert snapshot(run.path) == before


# AC3: init --url, then input set from a recorded fetch


def test_input_set_takes_the_fetched_page_text_and_the_final_domain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = pending_run(tmp_path, capsys)
    assert load_board(run).input == ClaimsInput(text=None, url=URL, origin="domain:example.co.uk")
    page = PAGE_TEXT.replace("Riverton news", "River\u200bton news")
    _, fetch_rel = record_fetch(
        run, "https://www.riverton-news.org/a", page, requested_url=URL, fetch_rel="fetch/p.json"
    )
    out = ok(input_set(run, fetch_rel), capsys)
    assert "input set" in out
    assert (run.path / INPUT).read_bytes() == PAGE_TEXT.encode("utf-8")
    claims_input = load_board(run).input
    assert claims_input is not None
    assert claims_input.text is not None
    assert claims_input.text.path == INPUT
    assert claims_input.url == URL
    assert claims_input.origin == "domain:riverton-news.org"
    assert claims_input.fetch == FetchRef(file="fetch/p.json", pointer="/result/items/0")
    assert claims_input.transcribed is False
    claim(run, capsys)  # the input is set: claims cite its words
    assert "fetched (fetch/p.json /result/items/0)" in ok(["show", "--run", str(run.path)], capsys)


# AC4: claim statuses with the claims-mode gates


def status(run: RunDir, capsys: pytest.CaptureFixture[str]) -> str:
    return verdict(run, capsys).claims["C1"]


Build = Callable[[RunDir, pytest.CaptureFixture[str]], None]


def two_quoted(direction: str, strength: float = 20) -> Build:
    def build(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
        gate_item(run, capsys, ["SOURCE_QUOTED"], direction=direction, strength=strength)
        gate_item(
            run,
            capsys,
            ["SOURCE_QUOTED"],
            direction=direction,
            strength=strength,
            origin="domain:b.org",
        )

    return build


def one_origin(tag: str, direction: str) -> Build:
    def build(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
        gate_item(run, capsys, [tag], direction=direction)
        gate_item(run, capsys, [tag], direction=direction)  # the same origin twice

    return build


def single(tag: str, direction: str, strength: float = 20) -> Build:
    def build(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
        gate_item(run, capsys, [tag], direction=direction, strength=strength)

    return build


def rated_outweighed(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    """A contradicting FACTCHECK_RATED item whose claim scores above -T."""
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=20)
    gate_item(run, capsys, [], direction="supports", strength=20, origin="domain:b.org")


def mixed_two_origins(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    gate_item(run, capsys, ["SOURCE_QUOTED"], direction="contradicts")
    gate_item(
        run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=5, origin="domain:b.org"
    )


def untagged_two_origins(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    gate_item(run, capsys, [], direction="supports")
    gate_item(run, capsys, [], direction="supports", origin="domain:b.org")


def media_tags(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    gate_item(run, capsys, ["EARLIER_COPY"], direction="contradicts")
    gate_item(run, capsys, ["EARLIER_COPY"], direction="contradicts", origin="domain:b.org")


@pytest.mark.parametrize(
    ("build", "expected"),
    [
        (two_quoted("supports"), "SUPPORTED"),
        (one_origin("SOURCE_QUOTED", "supports"), "UNVERIFIED"),  # one origin only
        (two_quoted("supports", strength=3), "UNVERIFIED"),  # score below T
        (single("FACTCHECK_RATED", "supports"), "UNVERIFIED"),  # supporting rating alone
        (untagged_two_origins, "UNVERIFIED"),  # no claims-mode tag
        (single("FACTCHECK_RATED", "contradicts"), "CONTRADICTED"),  # one rating suffices
        (two_quoted("contradicts"), "CONTRADICTED"),
        (mixed_two_origins, "CONTRADICTED"),
        (one_origin("SOURCE_QUOTED", "contradicts"), "UNVERIFIED"),  # one origin only
        (two_quoted("contradicts", strength=3), "UNVERIFIED"),  # score above -T
        (single("FACTCHECK_RATED", "contradicts", strength=5), "UNVERIFIED"),  # above -T
        (rated_outweighed, "UNVERIFIED"),  # a rating outweighed: score above -T
        (media_tags, "UNVERIFIED"),  # media-mode tags decide nothing
    ],
    ids=[
        "supported",
        "supported-missed-one-origin",
        "supported-missed-score",
        "supported-missed-rating-alone",
        "supported-missed-no-tag",
        "contradicted-rating",
        "contradicted-two-quoted",
        "contradicted-quoted-and-rating",
        "contradicted-missed-one-origin",
        "contradicted-missed-score",
        "contradicted-missed-weak-rating",
        "contradicted-missed-outweighed-rating",
        "media-tags",
    ],
)
def test_claim_statuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], build: Build, expected: str
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    build(run, capsys)
    assert status(run, capsys) == expected


def test_merged_origins_count_once(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Two origins merged into one (EVIDENCE-RULES section 5) are one canonical origin."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    two_quoted("supports")(run, capsys)
    assert status(run, capsys) == "SUPPORTED"
    _, merge_file = record_fetch(
        run, "https://a.org/story", "A copy.\n", requested_url="https://b.org/story"
    )
    ok(
        [
            "origins",
            "merge",
            "--run",
            str(run.path),
            "--into",
            "domain:a.org",
            "--from",
            "domain:b.org",
            "--file",
            merge_file,
            "--pointer",
            "/result/items/0",
            "--why",
            "b.org redirects to a.org.",
        ],
        capsys,
    )
    report_ = verdict(run, capsys)
    assert report_.claims["C1"] == "UNVERIFIED"
    assert any(n.startswith("missing: ") for n in report_.notes)


def test_media_mode_tags_are_listed_as_not_counted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    media_tags(run, capsys)
    notes = verdict(run, capsys).notes
    assert (
        "not counted: media-mode tag: E1, E2 carry EARLIER_COPY for C1 (contradicts), which "
        "decides nothing in claims mode" in notes
    )


# AC5: the verdict


def test_verdict_supported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    claim(run, capsys, kind="quote", span=SPAN_QUOTE, text="The mayor called it the worst flood.")
    two_quoted("supports")(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], target="C2", strength=5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], target="C2", strength=5, origin="domain:b.org")
    report_ = verdict(run, capsys)
    assert report_.mode == "claims"
    assert report_.integrity is None
    assert report_.claims == {"C1": "SUPPORTED", "C2": "SUPPORTED"}
    assert report_.verdict == "SUPPORTED"
    assert report_.confidence == "medium"  # the weakest claim: ratio 25, below 100


def test_verdict_contradicted_wins(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    claim(run, capsys, kind="quote", span=SPAN_QUOTE, text="The mayor called it the worst flood.")
    two_quoted("supports")(run, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", target="C2")
    report_ = verdict(run, capsys)
    assert report_.claims == {"C1": "SUPPORTED", "C2": "CONTRADICTED"}
    assert report_.verdict == "CONTRADICTED"
    assert report_.confidence == "medium"  # one origin only
    gate_item(
        run, capsys, ["SOURCE_QUOTED"], direction="contradicts", target="C2", origin="domain:c.org"
    )
    assert verdict(run, capsys).confidence == "high"  # two origins, ratio 1/400


def test_verdict_unverified_with_an_unverified_claim(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    claim(run, capsys, kind="quote", span=SPAN_QUOTE, text="The mayor called it the worst flood.")
    two_quoted("supports")(run, capsys)
    report_ = verdict(run, capsys)
    assert report_.claims == {"C1": "SUPPORTED", "C2": "UNVERIFIED"}
    assert report_.verdict == "UNVERIFIED"
    assert any(n.startswith("open: ") and "C2" in n for n in report_.notes)


def test_verdict_without_claims_is_unverified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    report_ = verdict(run, capsys)
    assert (report_.verdict, report_.confidence) == ("UNVERIFIED", "none")
    assert any(n.startswith("missing: no claim") for n in report_.notes)
    out = ok(["verdict", "--run", str(run.path)], capsys)
    assert "UNVERIFIED" in out
    assert "(claims mode)" in out


def test_predicate_error_gives_unverified_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    two_quoted("supports")(run, capsys)
    assert verdict(run, capsys).verdict == "SUPPORTED"
    gate_item(
        run,
        capsys,
        ["FACTCHECK_RATED"],
        direction="contradicts",
        strength=5,
        origin="domain:c.org",
        schema=BROKEN_SCHEMA,
    )
    report_ = verdict(run, capsys)
    assert (report_.verdict, report_.confidence) == ("UNVERIFIED", "none")
    assert report_.integrity is None
    assert any(n.startswith("predicate error: E3 ") for n in report_.notes)
    assert any(f.startswith("the computed tags alone give ") for f in report_.secondary_findings)


# AC6: check


def built_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    run = claims_run(tmp_path, capsys, "--url", URL)
    claim(run, capsys)
    ok(
        ["skip", "add", "--run", str(run.path), "--span", SPAN_OPINION, "--reason", "opinion"],
        capsys,
    )
    two_quoted("supports")(run, capsys)
    return run


MODE_CODES = {"INPUT_CHANGED", "SPAN_NOT_IN_INPUT", "TARGET_MODE"}


def test_check_reports_nothing_on_a_cli_built_board(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = built_run(tmp_path, capsys)
    code, out, err = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0, out + err
    assert json.loads(out)["result"]["issues"] == []


def test_check_reports_a_changed_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = built_run(tmp_path, capsys)
    path = run.path / INPUT
    path.chmod(0o644)
    path.write_text(CLEAN_TEXT.replace("1,200", "12,000"), encoding="utf-8")
    found = issue_codes(run, capsys)
    assert set(found) & MODE_CODES == {"INPUT_CHANGED"}
    result, _ = check_board(load_board(run), run)
    assert any(v.code == "INPUT_CHANGED" for v in result.violations)


def test_check_reports_a_span_not_in_the_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = built_run(tmp_path, capsys)

    def change(b: dict[str, Any]) -> None:
        b["claims"][0]["span"] = "the river burst its banks overnight"
        b["not_checked"][0]["span"] = "the dam will hold next year"

    edit_board(run, change)
    found = issue_codes(run, capsys)
    assert set(found) & MODE_CODES == {"SPAN_NOT_IN_INPUT"}
    messages = [i["message"] for i in found["SPAN_NOT_IN_INPUT"]]
    assert any("C1" in m for m in messages)
    assert any("N1" in m for m in messages)


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b["claims"][0].update(kind="source"),
        lambda b: b["evidence"][0].update(kind="observed", strength=2),
        lambda b: b["evidence"][0].update(kind="detector", strength=2),
        lambda b: b["evidence"][0].update(target="H:authentic"),
    ],
    ids=["source-kind", "observed", "detector", "hypothesis-target"],
)
def test_check_reports_target_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Callable[[dict[str, Any]], None]
) -> None:
    run = built_run(tmp_path, capsys)
    edit_board(run, change)
    found = issue_codes(run, capsys)
    assert set(found) & MODE_CODES == {"TARGET_MODE"}


# AC7: show, rank and verdict --json


def test_show_and_rank_print_input_spans_and_not_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = built_run(tmp_path, capsys)
    ok(
        [
            "claim",
            "add",
            "--run",
            str(run.path),
            "--kind",
            "quote",
            "--text",
            "The mayor's words.",
            "--span",
            SPAN_QUOTE,
        ],
        capsys,
    )
    for command in ("show", "rank"):
        out = ok([command, "--run", str(run.path)], capsys)
        assert "input: input/text.txt sha256 " in out, command
        assert "pasted" in out, command
        assert f"url (untrusted): {URL} (origin domain:example.co.uk)" in out, command
        assert f'span (untrusted): "{SPAN_NUMBER}"' in out, command
        assert f'span (untrusted): "{SPAN_QUOTE}"' in out, command
        assert "not checked: 1" in out, command
        assert f'N1 [opinion] span (untrusted): "{SPAN_OPINION}"' in out, command


def test_show_prints_a_transcribed_and_a_pending_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys, "--transcribed")
    assert "transcribed" in ok(["show", "--run", str(run.path)], capsys)
    pending = pending_run(tmp_path / "p", capsys)
    assert "input: pending" in ok(["show", "--run", str(pending.path)], capsys)


def test_verdict_json_validates_and_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = built_run(tmp_path, capsys)
    out = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    doc = json.loads(out)
    assert doc["schema"] == "irr.verdict/1"
    result = VerdictReport.model_validate(doc["result"])
    assert (result.mode, result.verdict, result.integrity) == ("claims", "SUPPORTED", None)
    assert doc["result"]["integrity"] is None
    with pytest.raises(ValueError, match="claims"):
        result.media_verdict()


def test_verdict_report_refuses_values_of_the_other_mode() -> None:
    base: dict[str, Any] = {
        "confidence": "none",
        "claims": {},
        "scores": {},
        "deciding_gates": [],
        "secondary_findings": [],
        "notes": [],
    }
    cases: list[tuple[dict[str, Any], str]] = [
        ({"mode": "claims", "verdict": "AUTHENTIC", "integrity": None}, "not a verdict of claims"),
        (
            {"mode": "claims", "verdict": "SUPPORTED", "integrity": "AUTHENTIC_CAPTURE"},
            "integrity is given in media mode only",
        ),
        (
            {"mode": "media", "verdict": "SUPPORTED", "integrity": "UNKNOWN"},
            "not a verdict of media",
        ),
    ]
    for fields, message in cases:
        with pytest.raises(ValidationError, match=message):
            VerdictReport.model_validate({**base, **fields})


def test_check_reports_a_claims_kind_on_a_media_board(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    edit_board(run, lambda b: b["claims"][0].update(kind="quote"))
    found = issue_codes(run, capsys)
    assert set(found) & MODE_CODES == {"TARGET_MODE"}
    assert found["TARGET_MODE"][0]["message"].startswith("C1: ")


def test_picture_scripts_refuse_a_claims_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import intake

    run = claims_run(tmp_path, capsys)
    before = snapshot(run.path)
    code, out, err = cli(["--run", str(run.path)], capsys, main=intake.main)
    assert code == 2, out + err
    assert "claims" in err
    assert snapshot(run.path) == before


def test_a_merge_joins_contradicting_origins(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (decided by the maintainer on 2026-12-21): in claims mode a merge joins
    contradicting origins too, so two contradicting quotes from one site under two names (a
    recorded redirect) are one origin and give no `CONTRADICTED` without `FACTCHECK_RATED`."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    two_quoted("contradicts")(run, capsys)
    _, merge_file = record_fetch(
        run, "https://a.org/story", "A copy.\n", requested_url="https://b.org/story"
    )
    argv = ["origins", "merge", "--run", str(run.path), "--into", "domain:a.org"]
    argv += ["--from", "domain:b.org", "--file", merge_file, "--pointer", "/result/items/0"]
    ok([*argv, "--why", "b.org redirects to a.org."], capsys)
    assert status(run, capsys) == "UNVERIFIED"


# Reviewer findings (M9-04): the URL forms fetch.py records, more refusals, settings


@pytest.mark.parametrize(
    "url",
    [
        "https://de.example.org/wiki/K\u00f6ln",
        "https://b\u00fccher.de/a",
        "https://example.com/a%20b",
        "https://example.com/search?q=caf\u00e9&page=2",
    ],
    ids=["non-ascii-path", "idn-host", "encoded", "non-ascii-query"],
)
def test_input_set_matches_the_url_as_fetch_records_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str
) -> None:
    """`fetch.py` records `requested_url` as `safe_url(record_url(url))`; `input set` takes it."""
    import fetch
    from irr_common.http import record_url

    run = pending_run(tmp_path, capsys, url)
    requested = fetch.safe_url(record_url(url))
    assert requested is not None
    _, fetch_rel = record_fetch(
        run, "https://news.example.com/a", PAGE_TEXT, requested_url=requested
    )
    ok(input_set(run, fetch_rel), capsys)
    claims_input = load_board(run).input
    assert claims_input is not None
    assert claims_input.url == url  # stored as given
    assert claims_input.origin == "domain:example.com"


def rewrite_fetch_item(
    run: RunDir, fetch_rel: str, change: Callable[[dict[str, Any]], None]
) -> str:
    """A recorded copy of the fetch record at `fetch_rel` with its first item changed."""
    doc = json.loads((run.path / fetch_rel).read_text(encoding="utf-8"))
    result = doc["result"]
    change(result["items"][0])
    rel = "fetch/changed.json"
    write_test_output(run, rel, result, inputs=[], schema="irr.fetch/1")
    return rel


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda item: item.update(kind="image"), "not a fetched page with visible text"),
        (lambda item: item.update(text=None), "not a fetched page with visible text"),
    ],
    ids=["not-a-page", "no-text"],
)
def test_input_set_refuses_an_item_without_page_text(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[dict[str, Any]], None],
    message: str,
) -> None:
    run = pending_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(run, URL, PAGE_TEXT)
    rel = rewrite_fetch_item(run, fetch_rel, change)
    before = snapshot(run.path)
    assert message in refused(input_set(run, rel), capsys)
    assert snapshot(run.path) == before


def test_input_set_refuses_a_changed_page_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = pending_run(tmp_path, capsys)
    txt, fetch_rel = record_fetch(run, URL, PAGE_TEXT)
    (run.path / txt).write_text(PAGE_TEXT.replace("1,200", "12,000"), encoding="utf-8")
    before = snapshot(run.path)
    refused(input_set(run, fetch_rel), capsys)
    assert snapshot(run.path) == before


def test_a_board_from_input_set_checks_clean_and_rank_prints_its_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = pending_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(run, URL, PAGE_TEXT, fetch_rel="fetch/p.json")
    ok(input_set(run, fetch_rel), capsys)
    claim(run, capsys)
    two_quoted("supports")(run, capsys)
    code, out, err = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0, out + err
    assert json.loads(out)["result"]["issues"] == []
    assert "fetched (fetch/p.json /result/items/0)" in ok(["rank", "--run", str(run.path)], capsys)


def test_rank_prints_a_transcribed_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys, "--transcribed")
    assert "transcribed (typed out from a screenshot)" in ok(
        ["rank", "--run", str(run.path)], capsys
    )


def test_evidence_refuses_a_claims_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import evidence

    run = built_run(tmp_path, capsys)
    ok(["verdict", "--run", str(run.path)], capsys)
    before = snapshot(run.path)
    code, out, err = cli(["--run", str(run.path)], capsys, main=evidence.main)
    assert code == 2, out + err
    assert "claims-mode run, which has no picture" in err
    assert snapshot(run.path) == before


def test_claims_init_reads_the_claims_settings_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A claims run resolves its settings from `[claims]`, never from `[media]` (M9-08)."""
    from irr_common import settings as irr_settings

    cwd = tmp_path / "cwd"
    cwd.mkdir()
    (cwd / "irr.toml").write_text(
        '[media]\nreport = "noted"\njudgement = "strict"\n[claims]\njudgement = "strict"\n',
        encoding="utf-8",
    )
    sandbox = irr_settings.default_context()
    monkeypatch.setattr(
        irr_settings,
        "default_context",
        lambda: irr_settings.SettingsContext(
            environ=sandbox.environ, home=sandbox.home, cwd=cwd, platform=sandbox.platform
        ),
    )
    run = claims_run(tmp_path, capsys)
    setting = load_board(run).settings["judgement"]
    assert setting.value == "strict"
    assert "irr.toml" in setting.source
    report_setting = load_board(run).settings["report"]
    assert (report_setting.value, report_setting.source) == ("agent", "default")


def test_a_claims_board_from_before_its_own_variables_loads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A claims run started before M9-08 may have recorded a media variable as its source."""
    run = claims_run(tmp_path, capsys, "--judgement", "strict")
    edit_board(run, lambda b: b["settings"]["judgement"].update(source="env:IRR_JUDGEMENT"))
    assert load_board(run).settings["judgement"].source == "env:IRR_JUDGEMENT"
    edit_board(run, lambda b: b["settings"]["judgement"].update(source="env:IRR_REPORT"))
    with pytest.raises(BadInputError):
        load_board(run)


def test_a_claims_conflict_is_refused_or_overridden_as_in_media_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """M9-08, AC1: `open` with `noted` (ADR-0035 section 1), here from `IRR_CLAIMS_REPORT`; a media
    run does not read that variable."""
    monkeypatch.setenv("IRR_CLAIMS_REPORT", "noted")
    argv = init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path)))
    err = refused(argv, capsys)
    assert "IRR_CLAIMS_REPORT" in err
    assert "judgement" in err
    assert not (tmp_path / "irr-runs").exists()
    refused([*argv, "--judgement", "open", "--report", "noted"], capsys)
    settings = load_board(run_of(ok([*argv, "--judgement", "open"], capsys))).settings
    assert (settings["report"].value, settings["report"].source) == (
        "agent",
        "run (judgement open)",
    )
    media = load_board(media_run(tmp_path, capsys)).settings
    assert (media["report"].value, media["report"].source) == ("agent", "default")
