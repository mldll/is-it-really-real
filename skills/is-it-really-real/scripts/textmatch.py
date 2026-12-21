# /// script
# requires-python = "==3.14.*"
# dependencies = ["pydantic>=2.7", "tldextract==5.4.0"]
# ///
"""Compare the visible texts of a claims run's fetched pages with each other and with the input
(task M9-06; ADR-0036 section 4 rule 3).

Flooding and syndication make one text look like many sources. This script reads every fetched
page item with a visible-text file (`.txt`) of the given `irr.fetch/1` outputs of the run, and
the board's input text (`input/text.txt`), splits each into words (`textnorm.text_words`: after
quote normalisation, runs of letters and digits) and shingles of 5 consecutive words, and
records every **near-identical** pair: containment |A and B| / min(|A|, |B|) of the two shingle
sets at least 0.6 (and the Jaccard similarity beside it). A text under 40 words is recorded
`too_short` and is in no pair. Clusters are the connected components of the pairs. The record
is `textmatch/textmatch-<sha8>.json` (`irr.textmatch/1`), `<sha8>` of the fetch outputs
compared.

The board (claims mode) reads every latest `irr.textmatch/1` output of the run, cited or not:
the origins of each cluster's pages are one origin, a page in a cluster with the input is the
input's own origin, and `SUPPORTED` and `CONTRADICTED` wait until one comparison holds every page
a claim's items of that direction count (EVIDENCE-RULES 11.5). Pass every fetch output of the run.

Threshold (measured in M9-06 on the synthetic fixtures of `tests/textmatch_fixtures.py`): one
wire story (about 235 words) under three outlets' different headers and footers (about 40 words
each) pairs at containment 0.80-0.81, and the story with one paragraph cut at 0.98; an
independent report of the same event, the story rewritten in other words and an unrelated page
stay at 0.00-0.01 against it, and a post sharing one sentence's facts with it at 0.05. The gap is
wide, so 0.6 is kept as the starting value. A page that reproduces a shorter text in full
reaches containment 1.0 against it (the page quoting the input: Jaccard 0.69), which is why the
shorter text's shingle count is the denominator.

Meaning: a near-identical pair says the two texts share most of their wording, not who copied
whom, not that either is true. A pair not found says nothing: a translated, summarised or
rewritten copy shares few shingles, and a text under 40 words is not compared.

Example:
    uv run scripts/textmatch.py --run irr-runs/20260101T000000Z-1a2b3c4d \
        --fetch fetch/1a2b3c4d5e6f.json --fetch fetch/0f1e2d3c4b5a.json
"""

import argparse
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import irr_common
from irr_common import envelope
from irr_common.board_store import load_board
from irr_common.cli import (
    BadInputError,
    ExitCode,
    RefusedError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope, InputRef, read_envelope
from irr_common.fetch_model import FetchResult
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.origin import domain_origin, network_origin
from irr_common.outputs import FETCH_SCHEMA, recorded_output
from irr_common.rundir import PathOutsideRunError, RunDir
from irr_common.textmatch_model import (
    CONTAINMENT,
    INPUT_ID,
    INPUT_TEXT_FILE,
    MAX_TEXTS,
    MIN_WORDS,
    SCHEMA,
    SHINGLE_WORDS,
    TEXTMATCH_DIR,
    TextEntry,
    TextmatchResult,
    TextPair,
    Threshold,
)
from irr_common.textnorm import MAX_TEXT_BYTES, text_words
from irr_common.untrusted import strip_invisible

TOOL = "textmatch"
SHOWN_MAX = 120  # characters of an agent-given path echoed in an error
_FETCH_HINT = "pass an output that fetch.py wrote for this run (its path is in its summary)"
SHOWN_CLUSTERS = 12  # summary lines


def _shown(text: str) -> str:
    return strip_invisible(text)[:SHOWN_MAX]


@dataclass(frozen=True)
class Text:
    """One text to compare: its record entry and its shingle set."""

    entry: TextEntry
    shingles: frozenset[int]


def shingles(words: Sequence[str], size: int = SHINGLE_WORDS) -> frozenset[int]:
    """The set of `size` consecutive words of `words` (empty for fewer words), each kept as
    the first 8 bytes of its BLAKE2b digest (deterministic across processes, unlike `hash`), so
    500 long texts fit in memory; two distinct shingles share a key with negligible chance."""
    return frozenset(
        int.from_bytes(
            hashlib.blake2b(
                "\x1f".join(words[i : i + size]).encode("utf-8"), digest_size=8
            ).digest()
        )
        for i in range(len(words) - size + 1)
    )


def near_identical(a: frozenset[int], b: frozenset[int]) -> bool:
    """Whether two shingle sets reach the containment threshold, compared exactly."""
    smaller = min(len(a), len(b))
    return smaller > 0 and Fraction(len(a & b), smaller) >= CONTAINMENT


def compare(texts: Sequence[Text]) -> tuple[list[TextPair], list[list[str]]]:
    """The near-identical pairs of `texts` (in text order) and their clusters (connected
    components, union-find; each in text order, sorted by its first member). Texts marked
    `too_short` are in no pair. Pure."""
    pairs: list[TextPair] = []
    parent = list(range(len(texts)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, first in enumerate(texts):
        if first.entry.too_short:
            continue
        for j in range(i + 1, len(texts)):
            second = texts[j]
            if second.entry.too_short or not near_identical(first.shingles, second.shingles):
                continue
            common = len(first.shingles & second.shingles)
            union = len(first.shingles | second.shingles)
            pairs.append(
                TextPair(
                    a=first.entry.id,
                    b=second.entry.id,
                    containment=round(common / min(len(first.shingles), len(second.shingles)), 4),
                    jaccard=round(common / union, 4),
                )
            )
            root_i, root_j = find(i), find(j)
            if root_i != root_j:
                parent[max(root_i, root_j)] = min(root_i, root_j)
    index = {t.entry.id: k for k, t in enumerate(texts)}
    members: dict[int, set[int]] = {}
    for pair in pairs:
        for k in (index[pair.a], index[pair.b]):
            members.setdefault(find(k), set()).add(k)
    clusters = [
        [texts[i].entry.id for i in sorted(group)] for group in sorted(members.values(), key=min)
    ]
    return pairs, clusters


def _read_text(run: RunDir, rel: str, sha256: str, what: str) -> str:
    """The UTF-8 text at run-relative `rel`, which must have bytes `sha256` (exit 2 otherwise:
    missing, changed, too large, not UTF-8); a path outside the run is refused (exit 4)."""
    try:
        path = run.resolve_inside(rel)
    except PathOutsideRunError:
        raise RefusedError(f"{what} {_shown(rel)} is outside the run directory") from None
    if run.relative(path) != rel or not path.is_file():
        raise BadInputError(
            f"{what} {_shown(rel)} is missing or reached through a link",
            hint="start a new run: the run's files must stay as the scripts wrote them",
        )
    if path.stat().st_size > MAX_TEXT_BYTES:
        raise RefusedError(f"{what} {_shown(rel)} is over the {MAX_TEXT_BYTES}-byte limit")
    data = path.read_bytes()
    if sha256_bytes(data) != sha256:
        raise BadInputError(
            f"{what} {_shown(rel)} changed since it was written (sha256 {sha256_bytes(data)[:12]}, "
            f"recorded {sha256[:12]})",
            hint="start a new run: the run's files must stay as the scripts wrote them",
        )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as err:
        raise BadInputError(f"{what} {_shown(rel)} is not UTF-8: {err.reason}") from err


def _text(entry: TextEntry, text: str) -> Text:
    """`entry` with the word count of `text`, and its shingles (none when too short)."""
    words = text_words(text)
    short = len(words) < MIN_WORDS
    counted = entry.model_copy(update={"words": len(words), "too_short": short})
    return Text(entry=counted, shingles=frozenset() if short else shingles(words))


def _page_origin(url: str) -> str | None:
    """The page's origin as the board derives it for a fetched `.txt` (EVIDENCE-RULES section 5
    step 3, then 11.5): `domain:` of the final URL, or a listed network's `network:` key."""
    origin = domain_origin(url)
    listed = network_origin(origin)
    return listed.origin if listed is not None else origin


def recorded_fetch(run: RunDir, given: str) -> tuple[InputRef, FetchResult]:
    """A recorded `irr.fetch/1` output of this run at `given` (exit 2 otherwise; exit 4 outside
    the run), with its result."""
    try:
        path = run.resolve_inside(given)
    except PathOutsideRunError:
        raise RefusedError(f"--fetch is outside the run directory: {_shown(given)}") from None
    rel = run.relative(path)
    if not path.is_file():
        raise BadInputError(f"--fetch {_shown(rel)} is missing", hint=_FETCH_HINT)
    sha = sha256_file(path)
    if recorded_output(run, rel, sha, FETCH_SCHEMA) is None:
        raise BadInputError(
            f"--fetch {_shown(rel)} is not a recorded {FETCH_SCHEMA} output of this run",
            hint=_FETCH_HINT,
        )
    doc = read_envelope(path, FetchResult)
    if doc.run_id != run.run_id:
        raise BadInputError(f"--fetch {_shown(rel)} is the output of another run", hint=_FETCH_HINT)
    return InputRef(path=rel, sha256=sha), doc.result


def page_texts(
    run: RunDir, fetches: Sequence[str]
) -> tuple[list[Text], list[InputRef], list[InputRef]]:
    """Every fetched page item with a visible-text file of the `fetches` outputs (in the order
    sorted by path, then item order, whatever order they are given in; an output or a file
    listed twice is read once) as `T1`, `T2`...,
    the references of the fetch outputs and those of the text files read."""
    texts: list[Text] = []
    fetch_refs: list[InputRef] = []
    text_refs: list[InputRef] = []
    seen: set[str] = set()
    loaded: dict[str, tuple[InputRef, FetchResult]] = {}
    for given in fetches:  # every output checked first, then read in path order (determinism)
        ref, result = recorded_fetch(run, given)
        loaded.setdefault(ref.path, (ref, result))
    for _, (ref, result) in sorted(loaded.items()):
        fetch_refs.append(ref)
        for index, item in enumerate(result.items):
            listed = item.text
            if (
                item.kind != "page"
                or item.outcome != "fetched"
                or listed is None
                or item.final_url is None
                or listed.path in seen
            ):
                continue
            seen.add(listed.path)
            text = _read_text(run, listed.path, listed.sha256, "page text")
            entry = TextEntry(
                id=f"T{len(texts) + 1}",
                file=listed.path,
                fetch=ref.path,
                pointer=f"/result/items/{index}",
                url=item.final_url,
                origin=_page_origin(item.final_url),
                words=MIN_WORDS,  # counted by _text
                too_short=False,
            )
            texts.append(_text(entry, text))
            text_refs.append(InputRef(path=listed.path, sha256=listed.sha256))
            if len(texts) > MAX_TEXTS:
                raise BadInputError(
                    f"more than {MAX_TEXTS} page texts in one comparison",
                    hint="the run fetched more pages than one comparison holds; check fewer "
                    "sources",
                )
    return texts, fetch_refs, text_refs


def default_out(fetch_refs: Sequence[InputRef]) -> str:
    """`textmatch/textmatch-<sha8>.json`, `<sha8>` of the compared fetch outputs (path and
    sha256, sorted): the same outputs give the same file, other outputs another one."""
    key = "\n".join(sorted(f"{r.path}|{r.sha256}" for r in fetch_refs))
    return f"{TEXTMATCH_DIR}/textmatch-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:8]}.json"


def run_textmatch(
    run: RunDir, *, fetches: Sequence[str], out: str | None
) -> tuple[Envelope[TextmatchResult], Path]:
    """Compare the page texts of `fetches` and the input text and write the record. A media
    run, a pending input, or a changed input text is refused (exit 2) before anything is
    written."""
    board = load_board(run)
    if board.mode != "claims" or board.input is None:
        raise BadInputError(
            "textmatch.py compares the texts of a claims run; this run checks a picture",
            hint="near-identical pictures are found by match.py",
        )
    if board.input.text is None:
        raise BadInputError(
            "the input is pending: set it first (board.py input set)",
            hint="fetch the page the run was started from and take its text with "
            "board.py input set",
        )
    if not fetches:
        raise BadInputError("pass at least one --fetch output", hint=_FETCH_HINT)
    pages, fetch_refs, text_refs = page_texts(run, fetches)
    input_ref = board.input.text
    text = _read_text(run, INPUT_TEXT_FILE, input_ref.sha256, "the input text")
    entry = TextEntry(
        id=INPUT_ID, file=INPUT_TEXT_FILE, origin=board.input.origin, words=MIN_WORDS,
        too_short=False,
    )  # fmt: skip
    texts = [*pages, _text(entry, text)]
    pairs, clusters = compare(texts)
    result = TextmatchResult(
        texts=[t.entry for t in texts],
        pairs=pairs,
        clusters=clusters,
        threshold=Threshold(
            shingle_words=SHINGLE_WORDS,
            min_words=MIN_WORDS,
            containment=float(CONTAINMENT),
        ),
    )
    inputs = [
        InputRef(path=INPUT_TEXT_FILE, sha256=input_ref.sha256),
        *sorted(fetch_refs, key=lambda r: r.path),
        *sorted(text_refs, key=lambda r: r.path),
    ]
    doc = Envelope[TextmatchResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=inputs,
        params={"fetch": [r.path for r in sorted(fetch_refs, key=lambda r: r.path)]},
        result=result,
    )
    path = run.output_path(out or default_out(fetch_refs))
    run.write_output(path, doc)
    return doc, path


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(doc: Envelope[TextmatchResult]) -> list[str]:
    result = doc.result
    by_id = {t.id: t for t in result.texts}
    pages = [t for t in result.texts if t.id != INPUT_ID]
    short = sum(1 for t in result.texts if t.too_short)
    lines = [
        f"texts: {len(pages)} page(s) and the input; {short} under {MIN_WORDS} words, not compared",
        f"near-identical pairs: {len(result.pairs)}; clusters: {len(result.clusters)}",
    ]
    for number, cluster in enumerate(result.clusters[:SHOWN_CLUSTERS], start=1):
        named = ", ".join(
            f"{tid} ({by_id[tid].origin or 'no origin'})" if tid != INPUT_ID else "the input"
            for tid in cluster
        )
        lines.append(f"cluster {number}: {named}")
    if len(result.clusters) > SHOWN_CLUSTERS:
        lines.append(f"... {len(result.clusters) - SHOWN_CLUSTERS} more cluster(s) in the record")
    lines.append(
        "A cluster's pages count as one origin on the board, and a page in the input's cluster "
        "as the input's own; an unpaired page may still be a translated or rewritten copy."
    )
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="textmatch.py",
        description=(
            "Compare the visible texts of a claims run's fetched pages (the .txt of every page "
            "item of the given fetch outputs) with each other and with the input text, by "
            f"shingles of {SHINGLE_WORDS} words: a pair is near-identical when at least "
            f"{float(CONTAINMENT):g} of the shorter text's shingles are in the other; texts "
            f"under {MIN_WORDS} words are not compared. Writes textmatch/textmatch-<sha8>.json "
            "(irr.textmatch/1: texts, near-identical pairs, clusters). Pass every fetch output "
            "of the run: the board counts a cluster's pages as one origin and withholds "
            "SUPPORTED and CONTRADICTED until one comparison holds every page a claim counts."
        ),
        epilog=(
            "Meaning: a near-identical pair shares most of its wording; it does not say who "
            "copied whom or that either text is true. A pair not found says nothing: "
            "translated, summarised or rewritten copies share few shingles. Exit codes: 2 a "
            "media run, a pending input, no --fetch, a --fetch file that is not a recorded "
            "irr.fetch/1 output of this run, a page text or the input text that is missing, "
            f"changed or not UTF-8, more than {MAX_TEXTS} page texts; 4 a --fetch or --out path "
            "outside the run or the rules, a text over the size limit, --out on board.json or "
            "another script's output. Example: textmatch.py --run irr-runs/<run> --fetch "
            "fetch/<sha12>.json --fetch fetch/<sha12>.json"
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument(
        "--fetch",
        action="append",
        required=True,
        metavar="PATH",
        help="a recorded irr.fetch/1 output of this run (repeatable; pass every one)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    doc, path = run_textmatch(run, fetches=args.fetch, out=args.out)
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
