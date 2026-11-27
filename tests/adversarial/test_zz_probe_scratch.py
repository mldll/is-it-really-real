from pathlib import Path
from typing import Any
import pytest
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.cli import BadInputError
from tests.conftest import record_fetched_text, write_test_output
from tests.test_board_timeline import AI, CREDIT, T10, T11, T12, cand, rec
from tests.test_board_uncited_timelines import (
    TEST_SCHEMA,
    TIMELINE,
    add,
    make_run,
    report,
    tags_from_file,
    write_timeline,
)


@pytest.fixture(autouse=True)
def registry():
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


def _failed(cid, cls="recompressed", **f):
    return cand(cid, cls, None, archive_status="unavailable", **f)


def test_probe(tmp_path: Path) -> None:
    for name, rows in [
        (
            "found",
            (cand("M1", "recompressed", T10, attributions=[CREDIT]), cand("M3", "edited", T12)),
        ),
        (
            "failed",
            (cand("M1", "recompressed", T10, attributions=[CREDIT]), _failed("M3", "edited")),
        ),
    ]:
        d = tmp_path / name
        d.mkdir()
        run = make_run(d)
        write_timeline(run, rec(*rows))
        e = add(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
        write_test_output(run, "out/edit.json", {"tags": ["LOCAL_EDIT"]})
        add(run, file="out/edit.json", family="pixel", target="H:manipulated", origin="subject")
        r = report(run)
        print(
            name,
            e.gate_tags,
            r.integrity,
            r.verdict,
            [n for n in r.notes if n.startswith("conflict")],
        )


def test_probe_lone(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    write_timeline(run, rec(_failed("M1", attributions=[CREDIT])))
    try:
        add(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    except BadInputError as err:
        print("REFUSED:", err)
    for kind in ("observed", "inferred"):
        try:
            e = add(
                run,
                kind=kind,
                file=TIMELINE,
                pointer="/result/candidates/0",
                target="H:authentic",
                strength=1.0,
            )
            print(kind, e.gate_tags)
        except BadInputError as err:
            print(kind, "REFUSED", err)
