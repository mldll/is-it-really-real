"""Adversarial tests for the board changes of M6-06 (ADR-0028 "Decision", EVIDENCE-RULES
sections 1, 4, 7, 8.1 and 9, invariants I20 to I24).

Each test is an attack that obtains a verdict or an accepted item the rules forbid; it fails
until the implementation is fixed. Each docstring names the invariant it breaks.
"""

import shutil
from pathlib import Path
from typing import Any

import pytest
from irr_common.cli import RefusedError
from irr_common.rundir import RunDir

from tests.adversarial.test_gates_intake_attacks import authentic_attempt, subject_run
from tests.conftest import record_fetched_text, write_test_output
from tests.test_board_citations import PNG, refused
from tests.test_board_citations import run as run
from tests.test_gates_aigen import picture as aigen_picture
from tests.test_gates_aigen import record as aigen_record
from tests.test_gates_intake import (
    COMPOSITE,
    SCHEMA,
    act,
    capture_store,
    declaration,
    record,
    result,
    verdict,
)

AIGEN_SCHEMA = "irr.aigen/1"


# --- Q3 (b) and Q2 (b): every subject file is measured, every rule covers all of them --------


def test_an_exiftool_ai_declaration_of_the_second_file_hidden_by_a_narrower_rerun(
    tmp_path: Path, capsys: Any
) -> None:
    """EVIDENCE-RULES section 1 ("every subject file is measured by intake, and every rule
    covers all of them", ADR-0028 Q3 (b) 1 and 2), 8.1 step 1 ("a capture of one subject file
    conflicts with an AI declaration or a watermark of another, and citing only a fallback
    reading of a file never hides what an exiftool reading of it shows"), I22.

    Attack: a two-file subject (a.png, b.png). `intake.py` (default `--out intake/intake.json`)
    records a trusted capture of a and an exiftool-read XMP AI declaration of b (`META_AI` at
    `/result/files/1`). Then `intake.py --file input/a.png` runs again onto the same default
    path: same schema, so `RunDir.write_output` allows it, and the new latest ledger line lists
    only a. The conflict check reads only latest lines, so b's `META_AI`, still recorded in the
    ledger, is gone: the capture of a alone gives `AUTHENTIC`, with no note that b was never
    measured by any latest intake output.
    """
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    both = result(
        record(capture_store(), path=a.path, sha256=a.sha256),
        record(declarations=[declaration()], path=b.path, sha256=b.sha256),
    )
    write_test_output(run, "intake/intake.json", both, schema=SCHEMA)
    only_a = result(record(capture_store(), path=a.path, sha256=a.sha256))
    write_test_output(run, "intake/intake.json", only_a, schema=SCHEMA)  # intake.py --file a
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


def test_a_subject_file_no_intake_output_measures_still_gives_authentic(
    tmp_path: Path, capsys: Any
) -> None:
    """EVIDENCE-RULES section 1 ("every subject file is measured by intake, and every rule
    covers all of them", ADR-0028 Q3 (b) 1), I22.

    Attack: a two-file subject; only `intake.py --file input/a.png` is run (a trusted capture).
    b, which could carry the AI declaration, a signed AI edit or a watermark, is never measured:
    the board has no rule that every subject file appears in a latest intake output, so the
    verdict is `AUTHENTIC` for a subject one of whose files nobody looked at.
    """
    run, [a, _b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    only_a = result(record(capture_store(), path=a.path, sha256=a.sha256))
    write_test_output(run, "intake/intake.json", only_a, schema=SCHEMA)
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


def test_a_signed_ai_edit_of_the_second_file_hidden_by_a_narrower_rerun(
    tmp_path: Path, capsys: Any
) -> None:
    """ADR-0028 Q3 (b) 3 ("an uncited C2PA_AI_EDIT of any subject file withholds AUTHENTIC"),
    EVIDENCE-RULES 8.3 step 5, I22 ("AUTHENTIC is never produced while any subject file shows
    C2PA_AI_EDIT").

    Attack: as above, the first intake output records b's signed generative edit
    (`C2PA_AI_EDIT` at `/result/files/1`); a re-run with `--file input/a.png` onto the default
    path replaces the latest line, and the capture of a gives `AUTHENTIC`.
    """
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    edited = capture_store(act("c2pa.edited", dst=COMPOSITE))
    both = result(record(capture_store(), path=a.path, sha256=a.sha256),
                  record(edited, path=b.path, sha256=b.sha256))  # fmt: skip
    write_test_output(run, "intake/intake.json", both, schema=SCHEMA)
    only_a = result(record(capture_store(), path=a.path, sha256=a.sha256))
    write_test_output(run, "intake/intake.json", only_a, schema=SCHEMA)
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


def test_a_watermark_of_the_second_file_hidden_by_an_aigen_run_of_the_first_onto_its_path(
    tmp_path: Path, capsys: Any
) -> None:
    """ADR-0028 Q3 (b) 2 ("a capture against a WATERMARK_AI of any subject file in the run's
    latest irr.aigen/1 outputs"), EVIDENCE-RULES 8.1 step 1, I22.

    Attack: `aigen.py --file input/b.png` writes `aigen/aigen-<b8>.json` with a matched open
    watermark (`WATERMARK_AI`). Then `aigen.py --file input/a.png --out aigen/aigen-<b8>.json`
    (same schema: `write_output` allows it) supersedes it with a's clean record. The trusted
    capture of a then gives `AUTHENTIC` although b's watermark was measured and recorded.
    """
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    doc = result(record(capture_store(), path=a.path, sha256=a.sha256),
                 record(path=b.path, sha256=b.sha256))  # fmt: skip
    write_test_output(run, "intake/intake.json", doc, schema=SCHEMA)
    rel = f"aigen/aigen-{b.sha256[:8]}.json"
    marked = aigen_record(aigen_picture(path=b.path, sha256=b.sha256),
                          subject={"path": b.path, "sha256": b.sha256})  # fmt: skip
    write_test_output(run, rel, marked, schema=AIGEN_SCHEMA, inputs=[b])
    assert authentic_attempt(run, capsys) == "UNVERIFIED"  # b's watermark conflicts: it holds
    clean = aigen_record(aigen_picture(path=a.path, sha256=a.sha256, watermarks=[]),
                         subject={"path": a.path, "sha256": a.sha256})  # fmt: skip
    # aigen.py --file a --out <b's>: its inputs name a, not b. Fixed by RunDir.check_rerun
    # (a re-run onto an output must keep its subject inputs): refused, b's record stays.
    with pytest.raises(RefusedError, match="which this output does not"):
        write_test_output(run, rel, clean, schema=AIGEN_SCHEMA, inputs=[a])
    report = verdict(run, capsys)
    assert (report["integrity"], report["verdict"]) == ("CONFLICT", "UNVERIFIED")


# --- Q4: a detector item names the method of the map it cites ---------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="stated gap (EVIDENCE-RULES section 5, derived-origin step 4, and section 4 'A "
    "detector item names what it cites'): the map rules are path rules, so a byte copy of a map "
    "placed elsewhere in the run escapes them; it is still bounded by the detector cap (ln 5) "
    "and never decides a verdict. Kept as a strict xfail so a fix by bytes is noticed",
)
def test_a_copy_of_a_noise_map_outside_the_maps_dir_cited_as_ela(run: RunDir) -> None:
    """ADR-0028 Q4 and I21 ("one citing a forensic map names the map's method"); EVIDENCE-RULES
    section 4 holds every other file rule on the cited bytes, "so a copy of a record at another
    path, recorded or not, is held to the same rule".

    Attack: copy `forensics/maps/<sha8>/<pic>-noise.png` to `crops/<pic>-noise.png` and cite the
    copy as a `detector` item of family `ela`. The map rule looks only at paths under
    `forensics/maps/`, so the noise map is accepted as an ELA result (`DETECTOR_MISMATCH`
    escaped); the bytes are the forensic map the forensics record lists.
    """
    maps = run.path / "forensics" / "maps" / "9f8e7d6c"
    maps.mkdir(parents=True)
    (maps / "1a2b3c4d-noise.png").write_bytes(PNG + b" noise map")
    (run.path / "crops").mkdir()
    shutil.copyfile(maps / "1a2b3c4d-noise.png", run.path / "crops" / "1a2b3c4d-noise.png")
    err = refused(run, kind="detector", target="H:manipulated", strength=3.0,
                  file="crops/1a2b3c4d-noise.png", family="ela", origin="subject")  # fmt: skip
    assert getattr(err, "violation", None) == "DETECTOR_MISMATCH"


# --- Q8: query parameter names are read as values by the echo rule ---------------------------


def test_a_request_echo_split_over_two_parameter_names_is_accepted(run: RunDir) -> None:
    """ADR-0028 Q8 (a), "Decision": "Query parameter names are read as values by the echo
    rule"; I23 (a `read` quote that echoes the request is never accepted).

    Attack: request `https://news.example.org/p?the+photo=1&shows+the+flood=2` and quote "the
    photo shows the flood", which the page repeats from the request. Spread over two values
    (`?a=the+photo&b=shows+the+flood`) the quote is an echo, since the value "shows the flood"
    (13 letters) lies inside it. Spread over two parameter names it is accepted: names are read
    only for "inside it" and "4 shared words" (EVIDENCE-RULES section 4 narrows the decision,
    so `utm_source` stays quotable), and neither name holds 4 of the quote's words. The
    decision reads names as values; the spec text does not, and the board follows the spec.
    """
    url = "https://news.example.org/p?the+photo=1&shows+the+flood=2"
    rel = record_fetched_text(run, url, "Readers asked: the photo shows the flood, they say.")
    err = refused(run, kind="read", file=rel, quote="the photo shows the flood", strength=5.0,
                  origin=None)  # fmt: skip
    assert "echo" in err.message or "request" in err.message
