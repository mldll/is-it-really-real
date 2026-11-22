"""Board walkthrough (task M1-08): six scenarios built through the real `board.py` CLI.

Each scenario creates a run in a temporary directory, writes the files its evidence cites, runs
`board.py` commands in this process (through `run_main`, exactly as the script entry point
does) and prints every command with its output, exit code and the files it cites. The
walkthrough `docs/BOARD-WALKTHROUGH.md` embeds this output, and
`tests/test_board_demo.py` checks that the two still agree.

Gate tags need predicates, and the production predicates arrive with their output schemas in
M2 and M3. This demo registers stand-ins for the test schemas `irr.test/1` and `irr.test/2` (the
latter stands in for `irr.intake/1`, declared origin `subject`) (`register_demo_gates`)
that follow the conditions of docs/EVIDENCE-RULES.md section 7 in simplified form: they show
how the board uses tags, not how the real predicates will read real files. Each scenario also
records a plain `irr.intake/1` output of the subject (`Demo.plain_intake`), since a board whose
subject files no intake output measures is `UNVERIFIED` (EVIDENCE-RULES 8.1, M6-09).

Output is deterministic: fixed run IDs (`20260301T120000Z-0000000<n>`), fixed file contents,
and the temporary directory printed as `<run>`. Nothing touches the network.

Example:
    uv run python scripts/dev/board_demo.py
    uv run python scripts/dev/board_demo.py --scenario 2
"""

import argparse
import contextlib
import io
import json
import shlex
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import board  # noqa: E402
from irr_common.board_gates import (  # noqa: E402
    GateContext,
    GateTag,
    register_gate,
    register_origin,
)
from irr_common.board_model import TimeValue  # noqa: E402
from irr_common.cli import ExitCode, run_main  # noqa: E402
from irr_common.envelope import Envelope, InputRef  # noqa: E402
from irr_common.gates import intake as intake_gate  # noqa: E402
from irr_common.hashing import sha256_file  # noqa: E402
from irr_common.intake_model import IntakeResult  # noqa: E402
from irr_common.rundir import RunDir  # noqa: E402

DEMO_SCHEMA = "irr.test/1"
# Stands in for irr.intake/1: a schema that measures the subject (declared origin `subject`,
# ADR-0011), so everything cited from it is one group per target and direction.
DEMO_INTAKE_SCHEMA = "irr.test/2"
DEMO_TOOL = "board_demo"
FETCH_SCHEMA = "irr.fetch/1"  # stand-in fetch outputs: what fetch.py records (ADR-0015)
INTAKE_SCHEMA = "irr.intake/1"  # the plain intake record every scenario writes (M6-09)
INTAKE_PATH = "intake/intake.json"
CREATED_AT = datetime(2026, 3, 2, 8, 0, tzinfo=UTC)
SUBJECT_NAME = "photo.jpg"
SUBJECT_BYTES = b"demo subject: stands in for the shared JPEG"
CONTEXT = "Flood in X: the old bridge under water on 1 March 2026"
RUN_PLACEHOLDER = "<run>"
SUBCOMMAND_GROUPS = frozenset({"claim", "evidence", "origins"})
WRAP = 96

# IPTC digital source types (https://cv.iptc.org/newscodes/digitalsourcetype/).
IPTC = "http://cv.iptc.org/newscodes/digitalsourcetype/"
CAPTURE_TYPE = IPTC + "digitalCapture"
AI_TYPES = frozenset({IPTC + "trainedAlgorithmicMedia", IPTC + "compositeSynthetic"})
NEAR_DUP_CLASSES = frozenset({"identical", "near_duplicate", "resized", "recompressed", "crop"})
EARLIER_COPY_TOLERANCE = timedelta(hours=24)


# --- Demo gate predicates (stand-ins for the M2/M3 predicates, schema irr.test/1) -----------


def c2pa_tags(ctx: GateContext) -> frozenset[GateTag]:
    """C2PA_CAPTURE or C2PA_AI from a manifest object whose signature is valid.

    Shape: `{"manifest": "c2pa", "signature": "valid", "actions": [...],
    "digital_source_type": <IPTC URI>}`. A capture needs the `c2pa.created` action and the
    `digitalCapture` source type; an AI declaration needs an AI source type.
    """
    obj = ctx.target_object
    if not hasattr(obj, "get") or obj.get("manifest") != "c2pa" or obj.get("signature") != "valid":
        return frozenset()
    source = obj.get("digital_source_type")
    if source in AI_TYPES:
        return frozenset({GateTag.C2PA_AI})
    if source == CAPTURE_TYPE and "c2pa.created" in obj.get("actions", ()):
        return frozenset({GateTag.C2PA_CAPTURE})
    return frozenset()


def metadata_tags(ctx: GateContext) -> frozenset[GateTag]:
    """META_AI from unsigned metadata (`{"metadata": "xmp", "digital_source_type": ...}`)."""
    obj = ctx.target_object
    if (
        hasattr(obj, "get")
        and obj.get("metadata") in {"xmp", "iptc", "png-text"}
        and obj.get("digital_source_type") in AI_TYPES
    ):
        return frozenset({GateTag.META_AI})
    return frozenset()


def copy_tags(ctx: GateContext) -> frozenset[GateTag]:
    """Stand-in for the M3-06 predicates on a firstseen candidate (ADR-0016 section 3).

    Shape: `{"match_class": ..., "archived_at": ISO-8601, "url": ...}`, alone or in the
    record's `candidates` list. NEAR_DUP for a near-duplicate class; EARLIER_COPY when such a
    copy's `archived_at` is before the time claim's start minus 24 hours; LOCAL_EDIT for an
    `edited` copy archived before every near-duplicate copy of the record.
    """
    obj = ctx.target_object
    if not hasattr(obj, "get"):
        return frozenset()
    cls = obj.get("match_class")
    raw = obj.get("archived_at")
    archived_at = datetime.fromisoformat(str(raw)) if raw is not None else None
    if cls == "edited":
        if archived_at is None:
            return frozenset()
        result = ctx.document.get("result")
        others: Any = result.get("candidates", ()) if result is not None else ()
        earlier_copy = any(
            hasattr(c, "get")
            and c.get("match_class") in NEAR_DUP_CLASSES
            and c.get("archived_at") is not None
            and datetime.fromisoformat(str(c.get("archived_at"))) < archived_at
            for c in others
        )
        return frozenset() if earlier_copy else frozenset({GateTag.LOCAL_EDIT})
    if cls not in NEAR_DUP_CLASSES:
        return frozenset()
    tags = {GateTag.NEAR_DUP}  # from the class alone (ADR-0016 section 3)
    claim = ctx.claim_value
    if (
        isinstance(claim, TimeValue)
        and archived_at is not None
        and archived_at < claim.start - EARLIER_COPY_TOLERANCE
    ):
        tags.add(GateTag.EARLIER_COPY)
    return frozenset(tags)


def register_demo_gates() -> None:
    """Register the demo predicates for `irr.test/1` and `irr.test/2`, and the declared origin
    of `irr.test/2` (idempotent)."""
    for schema in (DEMO_SCHEMA, DEMO_INTAKE_SCHEMA):
        for predicate in (c2pa_tags, metadata_tags, copy_tags):
            register_gate(schema, predicate)
    register_origin(DEMO_INTAKE_SCHEMA, "subject")


# --- Transcript ---------------------------------------------------------------------------


@dataclass
class Demo:
    """One scenario's run directory and the lines printed so far."""

    run: RunDir
    lines: list[str]

    def say(self, text: str) -> None:
        self.lines.append(f"# {text}")

    def board(self, *argv: str, expect: int = 0) -> None:
        """Run `board.py <argv> --run <run>`, recording the command, its output and exit code."""
        words = 2 if argv[0] in SUBCOMMAND_GROUPS else 1
        full = [*argv[:words], "--run", str(self.run.path), *argv[words:]]
        shown = [RUN_PLACEHOLDER if arg == str(self.run.path) else arg for arg in full]
        self.lines.extend(command_lines(shown))
        code, output = call_board(full)
        self.lines.extend(
            line.replace(self.run.path.as_posix(), RUN_PLACEHOLDER) for line in output.splitlines()
        )
        if code != 0:
            self.lines.append(f"[exit {code}]")
        if code != expect:
            raise SystemExit(f"board_demo: expected exit {expect}, got {code}: {shlex.join(shown)}")

    def picture_file(self, rel: str, text: str) -> None:
        """A stand-in picture: the PNG signature followed by `text` (an `observed` item cites a
        file whose first bytes announce an image, ADR-0028 Q1; nothing decodes it)."""
        path = self.run.path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + text.encode("utf-8") + b"\n")
        self.lines.append(f"# file {rel}: {text}")

    def fetched_page(self, rel: str, url: str, text: str, *, requested: str | None = None) -> str:
        """Write a page's visible text at `rel` and record an `irr.fetch/1` output listing it
        with final URL `url` (requested `requested`, default `url`), as `fetch.py` does: a
        stand-in for a real fetch, so `read` items may quote it and the board derives its
        origin from `url` (ADR-0015). Returns the fetch output's path."""
        path = self.run.path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        listed = {"path": rel, "sha256": sha256_file(path), "bytes": path.stat().st_size}
        item = {
            "requested_url": requested or url, "final_url": url, "outcome": "fetched",
            "status": 200, "content_type": "text/html", "kind": "page", "body": None,
            "text": listed, "text_truncated": False, "sha1_base32": None, "title": None,
            "dates": [], "attributions": [], "ai_statements": [], "image_urls": [],
            "candidate": None, "found_on": None, "notes": [],
        }  # fmt: skip
        out = f"fetch/{Path(rel).stem}.json"
        doc = Envelope[dict[str, Any]](
            schema_=FETCH_SCHEMA,
            tool=DEMO_TOOL,
            tool_version="0.0.0",
            created_at=CREATED_AT,
            run_id=self.run.run_id,
            inputs=[],
            params={},
            result={"items": [item], "rules_sha256": "0" * 64, "user_agent": DEMO_TOOL},
        )
        self.run.write_output(out, doc)
        via = f" (requested {requested})" if requested else ""
        self.lines.append(f"# file {rel}: {text}")
        self.lines.append(f"#   fetched from {url}{via}, listed by {out} ({FETCH_SCHEMA})")
        return out

    def plain_intake(self) -> None:
        """Record an `irr.intake/1` output measuring the subject, as `intake.py` would for a
        file with no C2PA store and no AI metadata: every subject file of a board is measured
        by intake, or the verdict is `UNVERIFIED` (EVIDENCE-RULES 8.1, ADR-0028 Q3 (b) 1). The
        production intake predicate reads it as showing no tags."""
        subject = self.run.path / "input" / SUBJECT_NAME
        no_store: dict[str, Any] = {
            "present": False, "embedded": None, "remote_url": None, "validation_state": None,
            "failure_codes": [], "read_error": None, "active": None, "ingredients": [],
            "source_types": [], "dropped": 0, "sdk_version": "0.91.0",
            "trust_list_sha256": intake_gate.installed_trust_sha256(), "truncated": False,
        }  # fmt: skip
        metadata: dict[str, Any] = {
            "extractor": "exiftool", "exiftool_version": "12.76", "capture": {},
            "xmp_digital_source_types": [], "ai_declarations": [], "tags": {},
            "truncated": False, "dropped": 0, "notes": [],
        }  # fmt: skip
        jpeg: dict[str, Any] = {  # the stand-in subject's bytes hold no JPEG markers
            "is_jpeg": False, "segments": [], "sof": None, "width": None, "height": None,
            "subsampling": None, "quant_tables": [], "estimated_quality": None,
            "restart_interval": None, "trailing_bytes": 0, "hints": [], "parse_error": None,
        }  # fmt: skip
        measured: dict[str, Any] = {
            "path": f"input/{SUBJECT_NAME}", "sha256": sha256_file(subject),
            "bytes": subject.stat().st_size, "media_type": "image/jpeg", "image": None,
            "thumbnail": None, "metadata": metadata, "c2pa": no_store, "jpeg": jpeg,
            "keyframes": None, "keyframe_count": None, "notes": [],
        }  # fmt: skip
        tools: dict[str, Any] = {
            "exiftool": "12.76", "ffmpeg": None, "c2pa_sdk": "0.91.0",
            "trust_list_sha256": intake_gate.installed_trust_sha256(),
            "ai_rules_sha256": intake_gate.installed_ai_rules_sha256(),
            "source_types_sha256": intake_gate.installed_source_types_sha256(),
        }  # fmt: skip
        result = IntakeResult.model_validate({"files": [measured], "tools": tools})
        doc = Envelope[IntakeResult](
            schema_=INTAKE_SCHEMA,
            tool=DEMO_TOOL,
            tool_version="0.0.0",
            created_at=CREATED_AT,
            run_id=self.run.run_id,
            inputs=[InputRef(path=f"input/{SUBJECT_NAME}", sha256=sha256_file(subject))],
            params={},
            result=result,
        )
        self.run.write_output(INTAKE_PATH, doc)
        self.lines.append(
            f"# file {INTAKE_PATH} ({INTAKE_SCHEMA}): the subject measured, no C2PA store, "
            "no AI metadata"
        )

    def output_file(self, rel: str, result: dict[str, Any], schema: str = DEMO_SCHEMA) -> None:
        """Write an envelope of `schema` for this run whose input is the subject, recorded in
        the output ledger like a script's output (`RunDir.write_output`, ADR-0011)."""
        subject = self.run.path / "input" / SUBJECT_NAME
        doc = Envelope[dict[str, Any]](
            schema_=schema,
            tool=DEMO_TOOL,
            tool_version="0.0.0",
            created_at=CREATED_AT,
            run_id=self.run.run_id,
            inputs=[InputRef(path=f"input/{SUBJECT_NAME}", sha256=sha256_file(subject))],
            params={},
            result=result,
        )
        self.run.write_output(rel, doc)
        compact = json.dumps(result, sort_keys=True, ensure_ascii=False)
        self.lines.append(f"# file {rel} ({schema}), result: {compact}")


def command_lines(argv: Sequence[str]) -> list[str]:
    """`$ board.py ...` wrapped at WRAP characters with ` \\` continuations, flags kept whole."""
    words: list[str] = []
    for arg in argv:
        quoted = arg if arg == RUN_PLACEHOLDER else shlex.quote(arg)
        if words and words[-1].startswith("--") and not arg.startswith("--"):
            words[-1] += f" {quoted}"
        else:
            words.append(quoted)
    lines: list[str] = []
    current = "$ board.py"
    for word in words:
        if len(current) + 1 + len(word) > WRAP - 2:
            lines.append(current + " \\")
            current = "    " + word
        else:
            current += " " + word
    lines.append(current)
    return lines


def call_board(argv: list[str]) -> tuple[int, str]:
    """Run board.py in this process; return its exit code and stdout followed by stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            run_main(board.main, argv)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else int(ExitCode.INTERNAL)
    return code, out.getvalue() + err.getvalue()


def start(root: Path, number: int) -> Demo:
    """Create the subject, run `board.py init` with a fixed run ID and record the subject's
    plain intake record."""
    subject = root / "src" / SUBJECT_NAME
    subject.parent.mkdir(parents=True, exist_ok=True)
    subject.write_bytes(SUBJECT_BYTES)
    run_path = root / "irr-runs" / f"20260301T120000Z-{number:08x}"
    demo = Demo(RunDir(run_path.resolve(), run_path.name), [])
    run_path.parent.mkdir(parents=True, exist_ok=True)
    full = ["init", "--run", str(run_path.resolve()), "--subject", str(subject)]
    shown = ["init", "--run", RUN_PLACEHOLDER, "--subject", SUBJECT_NAME, "--context", CONTEXT]
    demo.lines.extend(command_lines(shown))
    code, output = call_board([*full, "--context", CONTEXT])
    if code != 0:
        raise SystemExit(f"board_demo: init failed: {output}")
    demo.lines.extend(
        line.replace(run_path.resolve().as_posix(), RUN_PLACEHOLDER) for line in output.splitlines()
    )
    demo.plain_intake()
    return demo


TIME_VALUE = '{"start": "2026-03-01T00:00Z", "end": "2026-03-01T23:59Z"}'


# --- Scenarios ----------------------------------------------------------------------------


def looks_ai(demo: Demo) -> None:
    demo.board(
        "claim", "add", "--kind", "event",
        "--text", "The photo shows the old bridge in X under flood water.",
    )  # fmt: skip
    demo.output_file("outputs/detector-alpha.json", {"detector": "alpha", "p_ai": 0.97})
    demo.output_file("outputs/detector-beta.json", {"detector": "beta", "p_ai": 0.91})
    demo.picture_file(
        "crops/hands.png", "(stand-in for a crop of the hands: six fingers on the left hand)"
    )
    demo.board(
        "evidence", "add", "--target", "H:ai_generated", "--direction", "supports",
        "--kind", "detector", "--strength", "3", "--family", "ai-detector:alpha",
        "--file", "outputs/detector-alpha.json", "--origin", "subject",
        "--why", "Detector alpha scores the image 0.97 AI.",
    )  # fmt: skip
    demo.board(
        "evidence", "add", "--target", "H:ai_generated", "--direction", "supports",
        "--kind", "detector", "--strength", "3", "--family", "ai-detector:beta",
        "--file", "outputs/detector-beta.json", "--origin", "subject",
        "--why", "Detector beta scores the image 0.91 AI.",
    )  # fmt: skip
    demo.board(
        "evidence", "add", "--target", "H:ai_generated", "--direction", "supports",
        "--kind", "observed", "--strength", "3", "--file", "crops/hands.png",
        "--origin", "agent", "--why", "Six fingers on the left hand.",
    )  # fmt: skip
    demo.board("rank")
    demo.board("verdict")


def old_photo(demo: Demo) -> None:
    demo.board(
        "claim", "add", "--kind", "time",
        "--text", "The photo was taken on 1 March 2026.", "--value", TIME_VALUE,
    )  # fmt: skip
    demo.output_file(
        "outputs/firstseen.json",
        {
            "earliest": {
                "match_class": "near_duplicate",
                "archived_at": "2024-02-14T09:30:00+00:00",
                "url": "https://example.net/2024/02/storm-damage",
            }
        },
    )
    demo.fetched_page(
        "pages/example-net-2024.txt",
        "https://example.net/2024/02/storm-damage",
        "Storm damage in X. Photo taken on 14 February 2024 at the old bridge.",
    )
    demo.board(
        "evidence", "add", "--target", "C1", "--direction", "contradicts",
        "--kind", "computed", "--strength", "20", "--family", "firstseen",
        "--file", "outputs/firstseen.json", "--pointer", "/result/earliest",
        "--origin", "domain:example.net",
        "--why", "A near-duplicate was online on 14 February 2024.",
    )  # fmt: skip
    demo.board(
        "evidence", "add", "--target", "C1", "--direction", "contradicts",
        "--kind", "read", "--strength", "5", "--file", "pages/example-net-2024.txt",
        "--quote", "Photo taken on 14 February 2024",
        "--why", "The earlier page dates the photo to 2024.",
    )  # fmt: skip
    demo.board("rank")
    demo.board("verdict")


def signed_ai(demo: Demo) -> None:
    demo.board(
        "claim", "add", "--kind", "event",
        "--text", "The photo shows the old bridge in X under flood water.",
    )  # fmt: skip
    demo.output_file(
        "outputs/intake.json",
        {
            "c2pa": {
                "manifest": "c2pa",
                "signature": "valid",
                "actions": ["c2pa.created"],
                "digital_source_type": IPTC + "trainedAlgorithmicMedia",
                "claim_generator": "ExampleImageGen/2.1",
            }
        },
        schema=DEMO_INTAKE_SCHEMA,
    )
    demo.board(
        "evidence", "add", "--target", "H:ai_generated", "--direction", "supports",
        "--kind", "computed", "--strength", "20", "--family", "c2pa",
        "--file", "outputs/intake.json", "--pointer", "/result/c2pa", "--origin", "subject",
        "--why", "Signed C2PA manifest declares trainedAlgorithmicMedia.",
    )  # fmt: skip
    demo.board("verdict")


COPY_QUOTE = "flood water covered the old bridge in X on 1 March 2026"
COPY_SENTENCE = "Flood water covered the old bridge in X on 1 March 2026."
# Final URLs of the ten fetched copies: hosts of one registrable domain, so one origin.
COPY_URLS = (
    "https://example.com/flood",
    "https://www.example.com/flood?page=2",
    "https://news.example.com/flood",
    "https://m.example.com/flood",
    "https://example.com/live/flood",
    "https://amp.example.com/flood",
    "https://example.com/flood/update-7",
    "https://www.example.com/flood/update-8",
    "https://news.example.com/flood/update-9",
    "https://m.example.com/flood/update-10",
)


def ten_copies(demo: Demo) -> None:
    demo.board(
        "claim", "add", "--kind", "event",
        "--text", "The photo shows the old bridge in X under flood water on 1 March 2026.",
    )  # fmt: skip
    for n, url in enumerate(COPY_URLS, start=1):
        rel = f"pages/copy-{n:02d}.txt"
        demo.fetched_page(rel, url, f"Update {n}: {COPY_SENTENCE}")
        demo.board(
            "evidence", "add", "--target", "C1", "--direction", "supports",
            "--kind", "read", "--strength", "4", "--file", rel, "--quote", COPY_QUOTE,
            "--why", f"Page {n} of the story states it.",
        )  # fmt: skip
    demo.fetched_page(
        "pages/mirror.txt",
        "https://example.org/repost/flood",
        f"Reposted from example.com: {COPY_SENTENCE}",
    )
    demo.board(
        "evidence", "add", "--target", "C1", "--direction", "supports",
        "--kind", "read", "--strength", "4", "--file", "pages/mirror.txt",
        "--quote", COPY_QUOTE, "--why", "A second site states it.",
    )  # fmt: skip
    redirect = demo.fetched_page(
        "pages/redirect.txt",
        "https://example.com/flood",
        f"Update 1: {COPY_SENTENCE}",
        requested="https://example.org/flood",
    )
    demo.say("before the merge: example.org looks like a second, independent origin")
    demo.board("rank")
    demo.board("verdict", "--out", "report/verdict-before-merge.json")
    demo.board(
        "origins", "merge", "--into", "domain:example.com", "--from", "domain:example.org",
        "--file", redirect, "--pointer", "/result/items/0",
        "--why", "example.org redirects its flood page to example.com.",
    )  # fmt: skip
    demo.say("after the merge: one origin")
    demo.board("rank")
    demo.board("verdict")


def conflict(demo: Demo) -> None:
    demo.board(
        "claim", "add", "--kind", "time",
        "--text", "The photo was taken on 1 March 2026.", "--value", TIME_VALUE,
    )  # fmt: skip
    demo.output_file(
        "outputs/intake.json",
        {
            "c2pa": {
                "manifest": "c2pa",
                "signature": "valid",
                "actions": ["c2pa.created"],
                "digital_source_type": CAPTURE_TYPE,
                "claim_generator": "ExampleCam/1.0",
            },
            "xmp": {
                "metadata": "xmp",
                "digital_source_type": IPTC + "trainedAlgorithmicMedia",
            },
        },
        schema=DEMO_INTAKE_SCHEMA,
    )
    demo.board(
        "evidence", "add", "--target", "H:authentic", "--direction", "supports",
        "--kind", "computed", "--strength", "20", "--family", "c2pa",
        "--file", "outputs/intake.json", "--pointer", "/result/c2pa", "--origin", "subject",
        "--why", "Signed C2PA manifest records a camera capture.",
    )  # fmt: skip
    demo.board(
        "evidence", "add", "--target", "H:ai_generated", "--direction", "supports",
        "--kind", "computed", "--strength", "5", "--family", "xmp",
        "--file", "outputs/intake.json", "--pointer", "/result/xmp", "--origin", "subject",
        "--why", "Unsigned XMP declares trainedAlgorithmicMedia.",
    )  # fmt: skip
    demo.board("verdict")


def tampering(demo: Demo) -> None:
    demo.board(
        "claim", "add", "--kind", "time",
        "--text", "The photo was taken on 1 March 2026.", "--value", TIME_VALUE,
    )  # fmt: skip
    earliest = {
        "match_class": "near_duplicate",
        "archived_at": "2024-02-14T09:30:00+00:00",
        "url": "https://example.net/2024/02/storm-damage",
    }
    demo.output_file("outputs/firstseen.json", {"earliest": earliest})
    demo.board(
        "evidence", "add", "--target", "C1", "--direction", "contradicts",
        "--kind", "computed", "--strength", "20", "--family", "firstseen",
        "--file", "outputs/firstseen.json", "--pointer", "/result/earliest",
        "--origin", "domain:example.net",
        "--why", "A near-duplicate was online on 14 February 2024.",
    )  # fmt: skip
    demo.board("check")
    demo.say("the cited file is rewritten after the evidence was added: copy now dated 2026")
    demo.output_file(
        "outputs/firstseen.json",
        {"earliest": {**earliest, "archived_at": "2026-03-01T10:00:00+00:00"}},
    )
    demo.board("check", expect=1)
    demo.board("verdict", expect=1)


@dataclass(frozen=True)
class Scenario:
    number: int
    title: str
    build: Callable[[Demo], None]


SCENARIOS = (
    Scenario(1, "Looks AI, nothing else", looks_ai),
    Scenario(2, "Old photo, new claim", old_photo),
    Scenario(3, "Signed AI provenance", signed_ai),
    Scenario(4, "Ten copies, one source", ten_copies),
    Scenario(5, "Conflict", conflict),
    Scenario(6, "Tampering", tampering),
)


def run_scenario(scenario: Scenario) -> list[str]:
    """Build one scenario in a fresh temporary directory; return its transcript lines."""
    register_demo_gates()
    with tempfile.TemporaryDirectory(prefix="irr-board-demo-") as tmp:
        demo = start(Path(tmp), scenario.number)
        scenario.build(demo)
    return [f"=== Scenario {scenario.number}: {scenario.title}", *demo.lines]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="board_demo.py",
        description="Build the M1-08 walkthrough scenarios through board.py and print them.",
    )
    parser.add_argument(
        "--scenario",
        type=int,
        choices=[s.number for s in SCENARIOS],
        action="append",
        help="run only this scenario (repeatable; default: all)",
    )
    args = parser.parse_args(argv)
    chosen = [s for s in SCENARIOS if not args.scenario or s.number in args.scenario]
    blocks = ["\n".join(run_scenario(s)) for s in chosen]
    print("\n\n".join(blocks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
