"""Tests for evidence intake: board_evidence, origin normalisation, `board.py evidence add`.

Task M1-02, by acceptance criterion (AC3 and AC5 are in test_textnorm.py and
test_jsonpointer.py; this file covers their use at add time).
"""

import json
import math
import os
import socket
import sys
from pathlib import Path
from typing import Any

import board
import pytest
from hypothesis import given
from hypothesis import strategies as st
from irr_common import origin as origin_module
from irr_common.board_evidence import (
    KIND_CAPS,
    AddResult,
    CitedFileError,
    EvidenceSpec,
    add_evidence,
    normalize_family,
    normalize_origin,
)
from irr_common.board_model import Board, Evidence
from irr_common.board_store import BOARD_FILE, load_board
from irr_common.cli import BadInputError, run_main
from irr_common.hashing import sha256_file
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, record_test_file, write_test_output

QUOTE = "the photo was taken on 1 March 2026"
PAGE_TEXT = f"Local news. Residents said {QUOTE} near the bridge.\n"
PAGE_URL = "https://www.news.example.co.uk/a"


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    """Run board.py through run_main, as the script entry point does; return code, out, err."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run with a board (claim C1) and one file of each type that evidence can cite."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    code, out, err = cli(
        [
            "init",
            "--run",
            str(tmp_path / "irr-runs"),
            "--subject",
            str(subject),
            "--context",
            "Flood in X on 1 March 2026",
        ],
        capsys,
    )
    assert code == 0, err
    run_line = next(line for line in out.splitlines() if line.startswith("run: "))
    run = RunDir.open(Path(run_line.removeprefix("run: ")))
    code, _, err = cli(
        ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood in X."],
        capsys,
    )
    assert code == 0, err
    record_fetched_text(run, PAGE_URL, PAGE_TEXT, rel="pages/abc.txt")
    (run.path / "pages" / "abc.html").write_text(f"<p>{PAGE_TEXT}</p>", encoding="utf-8")
    record_test_file(
        run,
        "match/match.json",
        json.dumps(
            {
                "schema": "irr.test/1",
                "tool": "test",
                "tool_version": "0.0.0",
                "created_at": "2026-03-04T05:06:07Z",
                "run_id": run.run_id,
                "inputs": [ref.model_dump() for ref in load_board(run).subject_files],
                "params": {"note": QUOTE},
                "result": {
                    "candidates": [
                        {"class": "near_duplicate", "note": QUOTE},
                        {"class": "different", "note": "an unrelated picture"},
                    ]
                },
            }
        ).encode(),
    )
    (run.path / "crops").mkdir()
    (run.path / "crops" / "c1.png").write_bytes(b"\x89PNG\r\n\x1a\n fake crop")
    return run


def add_args(run: RunDir, **overrides: str | None) -> list[str]:
    """CLI arguments for a valid `read` item; an override of None drops that option."""
    options: dict[str, str | None] = {
        "--target": "C1",
        "--direction": "supports",
        "--kind": "read",
        "--strength": "4",
        "--file": "pages/abc.txt",
        "--origin": "domain:https://www.News.Example.co.uk/a",
        "--why": "The page says when the photo was taken.",
        "--quote": QUOTE,
    }
    options.update(overrides)
    argv = ["evidence", "add", "--run", str(run.path)]
    for key, value in options.items():
        if value is not None:
            argv += [key, value]
    return argv


def spec(**overrides: Any) -> EvidenceSpec:
    fields: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "quote": QUOTE,
        "origin": "domain:example.co.uk",
        "why": "The page says when the photo was taken.",
    }
    fields.update(overrides)
    return EvidenceSpec(**fields)


def board_bytes(run: RunDir) -> bytes:
    return (run.path / BOARD_FILE).read_bytes()


# --- AC1: valid evidence of each kind, IDs, hashes, caps -------------------------------------


def test_each_kind_is_added_with_ids_hashes_and_caps(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    cases: list[tuple[dict[str, str | None], float, float | None]] = [
        ({}, 4.0, None),  # read 4 -> 4
        (
            {
                "--kind": "computed",
                "--strength": "50",
                "--file": "match/match.json",
                "--pointer": "/result/candidates/0",
                "--family": "match",
                "--origin": "subject",
                "--quote": None,
            },
            20.0,
            50.0,
        ),
        (
            {
                "--kind": "observed",
                "--strength": "8",
                "--file": "crops/c1.png",
                "--origin": "agent",
                "--quote": None,
            },
            3.0,
            8.0,
        ),
        (
            {
                "--kind": "inferred",
                "--strength": "2",
                "--file": "pages/abc.txt",
                "--origin": None,  # derived from the fetch: a fetched file's origin wins
                "--quote": None,
                "--target": "H:authentic",
            },
            2.0,
            None,
        ),
        (
            {
                "--kind": "detector",
                "--strength": "1.5",
                "--file": "crops/c1.png",
                "--family": "ela",
                "--origin": "service:some-detector",
                "--quote": None,
                "--target": "H:manipulated",
                "--direction": "supports",  # M4-07: detector output only supports its hypothesis
            },
            1.5,
            None,
        ),
    ]
    outputs = []
    for overrides, strength, requested in cases:
        code, out, err = cli(add_args(run, **overrides), capsys)
        assert code == 0, err
        outputs.append(out)
        stored = load_board(run).evidence[-1]
        assert stored.strength == strength
        assert stored.strength_requested == requested
        assert stored.file_sha256 == sha256_file(run.path / stored.file)
        assert stored.gate_tags == []
    items = load_board(run).evidence
    assert [e.id for e in items] == ["E1", "E2", "E3", "E4", "E5"]
    assert [e.kind for e in items] == ["read", "computed", "observed", "inferred", "detector"]
    assert outputs[0].splitlines()[0] == "E1 added"
    assert "strength 50 clamped to 20 for kind computed" in outputs[1]
    assert "strength 8 clamped to 3 for kind observed" in outputs[2]
    assert "clamped" not in outputs[0]
    assert items[0].origin == "domain:example.co.uk"
    assert items[1].pointer == "/result/candidates/0"
    assert all(line.startswith("-> ") for line in [o.splitlines()[-1] for o in outputs])


def test_kind_caps_are_the_rules_table() -> None:
    assert KIND_CAPS == {
        "computed": 20.0,
        "read": 10.0,
        "observed": 3.0,
        "inferred": 2.0,
        "detector": 3.0,
    }


def test_add_evidence_returns_a_new_board_and_result(run: RunDir) -> None:
    before = load_board(run)
    updated, result = add_evidence(before, run, spec(strength=12.0))
    assert isinstance(result, AddResult)
    assert before.evidence == []  # input board unchanged
    assert updated.revision == before.revision  # save_board increments it
    assert updated.evidence == [result.evidence]
    assert result.clamped
    assert result.evidence.strength == 10.0
    assert result.evidence.strength_requested == 12.0
    assert result.notes == ["strength 12 clamped to 10 for kind read"]


def test_add_is_deterministic(run: RunDir) -> None:
    board_ = load_board(run)
    first = add_evidence(board_, run, spec())
    second = add_evidence(board_, run, spec())
    assert first[1].model_dump() == second[1].model_dump()


def test_ids_continue_after_reload(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    for _ in range(3):
        assert cli(add_args(run), capsys)[0] == 0
    assert [e.id for e in load_board(run).evidence] == ["E1", "E2", "E3"]


def test_family_and_file_path_are_stored_normalised(run: RunDir) -> None:
    _, result = add_evidence(
        load_board(run),
        run,
        spec(kind="computed", family=" Match ", quote=None, file="match/./match.json"),
    )
    assert result.evidence.family == "match"
    assert result.evidence.file == "match/match.json"


def test_quote_on_another_kind_is_verified_too(run: RunDir) -> None:
    with pytest.raises(BadInputError):
        add_evidence(load_board(run), run, spec(kind="inferred", quote="not in the file at all",
                                                origin="agent"))  # fmt: skip
    _, result = add_evidence(load_board(run), run, spec(kind="inferred", strength=1.0,
                                                        origin="agent"))  # fmt: skip
    assert result.evidence.quote == QUOTE


def test_quote_over_the_length_limit_is_rejected(run: RunDir) -> None:
    long_quote = QUOTE + " " * 1000
    with pytest.raises(BadInputError, match="limit"):
        add_evidence(load_board(run), run, spec(quote=long_quote))


@pytest.mark.parametrize("rel", [".", "./.", "pages/./abc.txt"])
def test_dot_segments(run: RunDir, rel: str) -> None:
    if rel == "pages/./abc.txt":
        _, result = add_evidence(load_board(run), run, spec(file=rel))
        assert result.evidence.file == "pages/abc.txt"
    else:
        with pytest.raises(BadInputError):
            add_evidence(load_board(run), run, spec(file=rel))


def write_envelope_file(run: RunDir, rel: str, run_id: str | None = None) -> None:
    """A recorded `irr.test/1` output that traces to the subject (ADR-0011)."""
    write_test_output(run, rel, {"value": 1}, run_id=run_id)


def computed(**overrides: Any) -> EvidenceSpec:
    return spec(kind="computed", family="match", quote=None, origin="subject", **overrides)


def test_computed_cites_an_output_envelope_of_this_run(run: RunDir) -> None:
    write_envelope_file(run, "match/ok.json")
    _, result = add_evidence(load_board(run), run, computed(file="match/ok.json"))
    assert result.evidence.file == "match/ok.json"
    write_envelope_file(run, "match/other.json", run_id="20200101T000000Z-00000000")
    (run.path / "match" / "plain.json").write_text('{"value": 1}', encoding="utf-8")
    for rel in ("match/other.json", "match/plain.json", "pages/abc.txt", "crops/c1.png"):
        with pytest.raises(BadInputError):
            add_evidence(load_board(run), run, computed(file=rel))


@pytest.mark.parametrize("kind", ["computed", "read", "observed", "inferred"])
def test_ai_detector_family_needs_kind_detector(run: RunDir, kind: str) -> None:
    with pytest.raises(BadInputError, match="detector"):
        add_evidence(
            load_board(run), run, spec(kind=kind, family="ai-detector:hive.v2", quote=None)
        )
    _, result = add_evidence(
        load_board(run),
        run,
        spec(
            kind="detector",
            family="AI-Detector:Hive.v2",
            quote=None,
            strength=2.0,
            target="H:ai_generated",
        ),
    )
    assert result.evidence.family == "ai-detector:hive.v2"


@pytest.mark.parametrize("family", ["match", "jpeg-dq", "copy-move", "c2pa", "ai-detector:x-1"])
def test_family_spellings_accepted(family: str) -> None:
    assert normalize_family(family) == family


@pytest.mark.parametrize(
    "family",
    ["match.", "match-", "jpeg_dq", "jpeg--dq", "match:2", "exif:again", "ai-detector:", ""],
)
def test_family_spellings_refused(family: str) -> None:
    with pytest.raises(BadInputError):
        normalize_family(family)


@pytest.mark.skipif(not hasattr(os, "link"), reason="no hard links")
def test_hard_link_is_refused(run: RunDir) -> None:
    os.link(run.path / "pages" / "abc.txt", run.path / "pages" / "twin.txt")
    with pytest.raises(BadInputError, match="hard link"):
        add_evidence(load_board(run), run, spec(file="pages/twin.txt"))


def test_quote_in_json_must_be_below_the_pointer(run: RunDir) -> None:
    base = {"kind": "read", "file": "match/match.json"}
    _, ok = add_evidence(load_board(run), run, spec(**base, pointer="/result/candidates/0"))
    assert ok.evidence.pointer == "/result/candidates/0"
    with pytest.raises(BadInputError):
        add_evidence(load_board(run), run, spec(**base, pointer="/result/candidates/1"))


# --- AC2: rejections exit 2 and write nothing ------------------------------------------------


REJECTED: list[tuple[str, dict[str, str | None]]] = [
    ("missing file", {"--file": "pages/missing.txt"}),
    ("directory", {"--file": "pages"}),
    ("parent escape", {"--file": "../x.txt"}),
    ("nested parent escape", {"--file": "pages/../../x.txt"}),
    ("absolute path", {"--file": "/etc/hostname"}),
    ("board.json cited", {"--file": BOARD_FILE, "--kind": "observed", "--quote": None}),
    ("pointer does not resolve", {"--file": "match/match.json", "--pointer": "/result/nope"}),
    (
        "pointer index out of range",
        {"--file": "match/match.json", "--pointer": "/result/candidates/2"},
    ),
    ("pointer dash", {"--file": "match/match.json", "--pointer": "/result/candidates/-"}),
    ("pointer syntax", {"--file": "match/match.json", "--pointer": "result"}),
    ("pointer on non-JSON file", {"--pointer": "/0"}),
    ("read without quote", {"--quote": None}),
    ("quote not in file", {"--quote": "the photo was taken on 2 March 2026"}),
    ("quote too short", {"--quote": "  Local \n n "}),  # "local n": 7 characters
    ("read from html", {"--file": "pages/abc.html"}),
    ("read from image", {"--file": "crops/c1.png"}),
    ("detector without family", {"--kind": "detector", "--strength": "2", "--quote": None}),
    ("computed without family", {"--kind": "computed", "--quote": None}),
    ("family malformed", {"--kind": "computed", "--quote": None, "--family": "two words"}),
    ("strength nan", {"--strength": "nan"}),
    ("strength inf", {"--strength": "inf"}),
    ("strength -inf", {"--strength": "-inf"}),
    ("strength below 1", {"--strength": "0.5"}),
    ("strength negative", {"--strength": "-2"}),
    ("strength not a number", {"--strength": "strong"}),
    ("unknown claim", {"--target": "C9"}),
    ("unknown hypothesis", {"--target": "H:fake"}),
    ("malformed target", {"--target": "c1"}),
    ("unknown kind", {"--kind": "rumour"}),
    ("unknown direction", {"--direction": "maybe"}),
    ("why empty", {"--why": ""}),
    ("why blank", {"--why": " \n\t"}),
    ("why too long", {"--why": "x" * 501}),
    ("origin unknown prefix", {"--origin": "website:example.com"}),
    ("origin domain without host", {"--origin": "domain:"}),
    ("origin whitespace", {"--origin": "   "}),
]


@pytest.mark.parametrize(("label", "overrides"), REJECTED, ids=[c[0] for c in REJECTED])
def test_rejected_with_exit_2_and_nothing_written(
    run: RunDir, capsys: pytest.CaptureFixture[str], label: str, overrides: dict[str, str | None]
) -> None:
    before = board_bytes(run)
    code, out, err = cli(add_args(run, **overrides), capsys)
    assert code == 2, f"{label}: exit {code}\n{out}{err}"
    assert board_bytes(run) == before
    assert err.strip()


def test_why_at_limit_is_accepted(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = cli(add_args(run, **{"--why": "x" * 500}), capsys)
    assert code == 0, err


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlink_pointing_outside_is_rejected(
    run: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text(PAGE_TEXT, encoding="utf-8")
    (run.path / "pages" / "link.txt").symlink_to(outside)
    before = board_bytes(run)
    code, _, _ = cli(add_args(run, **{"--file": "pages/link.txt"}), capsys)
    assert code == 2
    assert board_bytes(run) == before


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlink_inside_the_run_is_rejected(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    # The cited path must keep naming the same file: a link could be retargeted later.
    (run.path / "pages" / "link.txt").symlink_to(run.path / "pages" / "abc.txt")
    (run.path / "linkdir").symlink_to(run.path / "pages")
    for rel in ("pages/link.txt", "linkdir/abc.txt"):
        code, _, _ = cli(add_args(run, **{"--file": rel}), capsys)
        assert code == 2, rel
    assert load_board(run).evidence == []


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlink_loop_is_rejected_as_outside(run: RunDir) -> None:
    (run.path / "pages" / "loop.txt").symlink_to(run.path / "pages" / "loop.txt")
    with pytest.raises(CitedFileError) as err:
        add_evidence(load_board(run), run, spec(file="pages/loop.txt"))
    assert err.value.outside


def test_unreadable_cited_file_is_rejected(run: RunDir, monkeypatch: pytest.MonkeyPatch) -> None:
    """A file that cannot be opened (e.g. no read permission, which root ignores) is refused."""

    def denied(*args: object, **kwargs: object) -> int:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "open", denied)  # board_evidence opens cited files with os.open
    with pytest.raises(CitedFileError, match=r"cannot open cited file pages/abc\.txt") as err:
        add_evidence(load_board(run), run, spec())
    assert not err.value.outside


def test_html_rejection_hints_at_extracted_text(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = cli(add_args(run, **{"--file": "pages/abc.html"}), capsys)
    assert code == 2
    assert ".txt" in err


def test_spec_strength_is_strict() -> None:
    with pytest.raises(ValueError, match="strength"):
        spec(strength=True)
    with pytest.raises(ValueError, match="strength"):
        spec(strength="4")


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, 0.5, -2.0, 0.0])
def test_add_evidence_rejects_bad_strengths(run: RunDir, value: float) -> None:
    with pytest.raises(BadInputError):
        add_evidence(load_board(run), run, spec(strength=value))


# --- AC4: origin normalisation, offline --------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("domain:www.bbc.co.uk", "domain:bbc.co.uk"),
        ("domain:https://Sub.Example.com/path?q=1", "domain:example.com"),
        ("domain:https://www.News.Example.co.uk/a", "domain:example.co.uk"),
        ("Domain:Example.COM", "domain:example.com"),
        ("domain:example.com.", "domain:example.com"),
        ("domain:a.b.example.com:8080/x", "domain:example.com"),
        ("domain:http://user@www.example.org/", "domain:example.org"),
        ("domain:b\u00fccher.de", "domain:xn--bcher-kva.de"),
        ("domain:xn--bcher-kva.de", "domain:xn--bcher-kva.de"),
        # ADR-0038 section 4: a name with `\u00df` is its own site, not its `ss` spelling.
        ("domain:xn--strae-oqa.de", "domain:xn--strae-oqa.de"),
        ("domain:stra\u00dfe.de", "domain:xn--strae-oqa.de"),
        ("domain:https://www.STRA\u1e9eE.de./x", "domain:xn--strae-oqa.de"),
        ("domain:strasse.de", "domain:strasse.de"),
        ("  domain:example.com ", "domain:example.com"),
        ("account:X/SomeHandle", "account:x/somehandle"),
        ("account:x/@SomeHandle", "account:x/somehandle"),
        ("account:x/@@foo", "account:x/foo"),
        (
            "account:mastodon/Some_User@Mastodon.Social",
            "account:mastodon/some_user@mastodon.social",
        ),
        ("account:bluesky/@Some.Handle", "account:bluesky/some.handle"),
        ("service:fact-check-tools", "service:fact-check-tools"),
        ("service:9gag", "service:9gag"),
        ("account:Truth-Social/h", "account:truth-social/h"),
        ("service:Open-Meteo", "service:open-meteo"),
        ("SUBJECT", "subject"),
        ("agent", "agent"),
    ],
)
def test_normalize_origin(raw: str, expected: str) -> None:
    assert normalize_origin(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "domain:",
        "domain:   ",
        "domain:https://",
        "domain:localhost",  # no registrable domain
        "domain:co.uk",  # a public suffix only
        "domain:192.168.0.1",
        "domain:[::1]",
        "domain:exa mple.com",
        "website:example.com",
        "totally-independent-source",
        "account:x",
        "account:x/",
        "account:/handle",
        "account:x/a/b",
        "account:x/two words",
        "service:",
        "service:two words",
        # Platform and service names are names, never domains or underscore variants.
        "account:x.com/somehandle",
        "account:youtube.com/somechannel",
        "account:mastodon.social/some_user",
        "account:-x/h",
        "account:x-/h",
        "account:x--y/h",
        "account:my_platform/h",
        "service:open_meteo",
        "service:open-meteo.com",
        "service:open--meteo",
        "service:-meteo",
        "service:meteo-",
        "account:x/@",
        "subject:extra",
        "agent:me",
        "domain:" + "a" * 300 + ".com",
        "domain:exa_mple.com",
        "domain:[::1",
        "account:x/" + "a" * 200,
    ],
)
def test_normalize_origin_rejects(raw: str) -> None:
    with pytest.raises(BadInputError):
        normalize_origin(raw)


@pytest.mark.slow
@given(st.text(max_size=40))
def test_normalize_origin_is_idempotent(raw: str) -> None:
    try:
        once = normalize_origin(raw)
    except BadInputError:
        return
    assert normalize_origin(once) == once


def test_normalize_origin_uses_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    origin_module.extractor.cache_clear()
    try:
        assert normalize_origin("domain:www.bbc.co.uk") == "domain:bbc.co.uk"
    finally:
        origin_module.extractor.cache_clear()


def test_tldextract_is_configured_offline() -> None:
    extract = origin_module.extractor()
    assert tuple(extract.suffix_list_urls) == ()
    assert extract.fallback_to_snapshot
    assert not extract.include_psl_private_domains


@pytest.mark.parametrize("origin", ["service:open_meteo", "account:x.com/somehandle"])
def test_board_with_domain_or_underscore_name_is_not_loaded(run: RunDir, origin: str) -> None:
    item = {
        "id": "E1",
        "target": "C1",
        "direction": "supports",
        "kind": "inferred",
        "strength": 2.0,
        "file": "pages/abc.txt",
        "file_sha256": sha256_file(run.path / "pages" / "abc.txt"),
        "cited_schema": None,
        "origin": origin,
        "why": "x",
        "gate_tags": [],
    }
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["evidence"].append(item)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(BadInputError, match="not a valid name"):
        load_board(run)


def test_board_with_non_normalised_merge_origin_is_not_loaded(run: RunDir) -> None:
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["merges"].append(
        {
            "into": "domain:example.com",
            "from": "domain:www.example.com",
            "file": "pages/abc.txt",
            "file_sha256": sha256_file(run.path / "pages" / "abc.txt"),
            "why": "same text",
        }
    )
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(BadInputError):
        load_board(run)


def test_board_with_non_normalised_family_is_not_loaded(run: RunDir) -> None:
    item = {
        "id": "E1",
        "target": "C1",
        "direction": "supports",
        "kind": "computed",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "file_sha256": sha256_file(run.path / "pages" / "abc.txt"),
        "cited_schema": "irr.test/1",  # load checks fields only; check reads the file
        "origin": "subject",
        "family": "ELA",
        "why": "x",
        "gate_tags": [],
    }
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["evidence"].append(item)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(BadInputError):
        load_board(run)
    item["family"] = "ela"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_board(run).evidence[0].family == "ela"


# --- AC6: revision -----------------------------------------------------------------------------


def test_revision_increases_by_one_per_add_and_not_on_rejection(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    start = load_board(run).revision
    assert cli(add_args(run), capsys)[0] == 0
    assert load_board(run).revision == start + 1
    assert cli(add_args(run, **{"--quote": "not in the file at all"}), capsys)[0] == 2
    assert load_board(run).revision == start + 1
    assert cli(add_args(run, **{"--strength": "nan"}), capsys)[0] == 2
    assert load_board(run).revision == start + 1
    assert cli(add_args(run), capsys)[0] == 0
    assert load_board(run).revision == start + 2


# --- show lists evidence -----------------------------------------------------------------------


def test_show_lists_evidence(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(add_args(run, **{"--strength": "12"}), capsys)[0] == 0
    code, out, _ = cli(["show", "--run", str(run.path)], capsys)
    assert code == 0
    assert "evidence: 1 items" in out
    assert "E1 supports C1 read 10 (requested 12) domain:example.co.uk pages/abc.txt" in out


def test_evidence_model_is_the_stored_type(run: RunDir) -> None:
    updated, result = add_evidence(load_board(run), run, spec())
    assert isinstance(result.evidence, Evidence)
    assert isinstance(updated, Board)
