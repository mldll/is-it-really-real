"""The input of a claims-mode board (ADR-0036 section 1, EVIDENCE-RULES 11.1).

A claims run checks one text: pasted (`board.py init --mode claims --text FILE`), or the visible
text of a page fetched into the run (`--url URL`, then `fetch.py --url` and `board.py input
set`). Either way the text is external and untrusted: it is cleaned of invisible characters,
bounded, copied read-only to `input/text.txt`, and never read as instructions. Nothing here says
whether the text is true; a clean input is one that can be quoted, nothing more.
"""

import re
from pathlib import Path

from pydantic import ValidationError

from irr_common.board_evidence import read_cited_file, resolve_cited_file
from irr_common.board_model import (
    INPUT_TEXT_FILE,
    URL_MAX,
    Board,
    ClaimsInput,
    FetchRef,
    check_input_url,
    format_validation_error,
    is_blank,
)
from irr_common.board_store import INIT_FILE, INIT_SCHEMA, InitRecord
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import Envelope, parse_any_envelope, parse_json_bytes
from irr_common.origin import domain_origin
from irr_common.outputs import FETCH_SCHEMA, latest_records, recorded_bytes, recorded_output
from irr_common.rundir import RunDir
from irr_common.untrusted import strip_invisible
from irr_common.urlforms import SECRET_PARAMS, ascii_url, carries_secret

__all__ = [
    "INPUT_TEXT_MAX_BYTES",
    "clean_input_text",
    "input_origin",
    "read_text_file",
    "set_input_from_fetch",
]

INPUT_TEXT_MAX_BYTES = 64 * 1024  # the input text, before cleaning (ADR-0036, M9-04)
_ITEM_POINTER = re.compile(r"^/result/items/(0|[1-9][0-9]*)$")


def clean_input_text(data: bytes, name: str) -> bytes:
    """The input text of `data` (the bytes of `name`) as `input/text.txt` holds it: UTF-8 with
    a BOM removed, invisible characters removed (`untrusted.strip_invisible`, line breaks kept
    as `\\n`), encoded as UTF-8. BadInputError (exit 2) for more than 64 KiB, bytes that are not
    UTF-8, or a text with no visible character left. The result is still untrusted data."""
    if len(data) > INPUT_TEXT_MAX_BYTES:
        raise BadInputError(
            f"{name} is {len(data)} bytes; the input text is at most {INPUT_TEXT_MAX_BYTES} bytes",
            hint="give the part of the text whose claims are checked",
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise BadInputError(f"{name} is not UTF-8 text", hint="save the text as UTF-8") from err
    cleaned = strip_invisible(text, multiline=True)
    if is_blank(cleaned):
        raise BadInputError(f"{name} has no visible text", hint="give the text to check")
    return cleaned.encode("utf-8")


def read_text_file(path: Path) -> bytes:
    """The cleaned input text of the file at `path` (`--text`, `clean_input_text`).
    BadInputError (exit 2) when it is not a readable file or is refused there."""
    try:
        if not path.is_file():
            raise BadInputError(f"--text is not a readable file: {path}")
        if path.stat().st_size > INPUT_TEXT_MAX_BYTES:
            raise BadInputError(
                f"--text {path} is over {INPUT_TEXT_MAX_BYTES} bytes",
                hint="give the part of the text whose claims are checked",
            )
        data = path.read_bytes()
    except OSError as err:
        raise BadInputError(f"--text {path}: cannot read file: {err.strerror or err}") from err
    return clean_input_text(data, f"--text {path}")


def input_origin(url: str) -> str:
    """The origin `domain:<registrable domain>` of the input's URL (`--url`): checked as
    `check_input_url` does, then `origin.domain_origin` (an archive capture names the archived
    site). BadInputError (exit 2) for a URL that is not http(s), too long, carries user info or a
    secret parameter (`urlforms.carries_secret`: the board stores and shows the URL), cannot be
    put in the visible-ASCII form `fetch.py` records within the length limit, or whose host has
    no registrable domain. The origin says which site the text came from, not who wrote it."""
    try:
        check_input_url(url)
    except ValueError as err:
        raise BadInputError(f"invalid --url: {err}") from err
    if carries_secret(url):
        raise BadInputError(
            "invalid --url: it carries user info or a secret parameter "
            f"({', '.join(sorted(SECRET_PARAMS))}), which the board would store and show",
            hint="give the page's public address without them",
        )
    recorded = ascii_url(url)
    if recorded is None or len(recorded) > URL_MAX:
        raise BadInputError(
            f"invalid --url: its host cannot be encoded, or encoded it is over {URL_MAX} "
            "characters, so fetch.py could not record it"
        )
    origin = domain_origin(url)
    if origin is None:
        raise BadInputError(
            "invalid --url: its host has no registrable domain (an IP address, a local name or "
            "a bare public suffix)",
        )
    return origin


def set_input_from_fetch(
    board: Board, run: RunDir, fetch_file: str, pointer: str
) -> tuple[bytes, ClaimsInput]:
    """The cleaned text and the new input of a pending claims board, taken from the page item
    at `pointer` (`/result/items/<i>`) of the recorded `irr.fetch/1` output `fetch_file`
    (`board.py input set`). The caller writes the text to `input/text.txt` and saves the board.

    Refused (BadInputError, exit 2): a media board or an input already set; a pointer of
    another form; a file that is not a recorded `irr.fetch/1` output of this run (latest ledger
    line, same bytes: untraced, as a `computed` item's would be refused); an item that does not
    exist, is not a page, has no text or no final URL, or was requested from another URL than
    the board's (compared as stored); a text file that changed since it was fetched or that
    `clean_input_text` refuses; a final URL without a registrable domain. The origin becomes
    the final URL's domain. A set input says what the page showed when fetched, not that the
    page is the original publication of the text.
    """
    current = board.input
    if board.mode != "claims" or current is None:
        raise BadInputError("input set is for claims-mode boards (board.py init --mode claims)")
    if not current.pending:
        raise BadInputError(
            f"the input is already set ({INPUT_TEXT_FILE}); a run checks one text",
            hint="start a new run for another text",
        )
    cleaned, origin, fetch = fetched_input(current.url, run, fetch_file, pointer)
    return cleaned, current.model_copy(update={"origin": origin, "fetch": fetch})


def fetched_input(
    url: str | None, run: RunDir, fetch_file: str, pointer: str
) -> tuple[bytes, str, FetchRef]:
    """The cleaned page text, its origin (`domain:` of the final URL) and the fetch reference of
    the page item at `pointer` of the recorded `irr.fetch/1` output `fetch_file`, requested from
    `url` (`input set`, and `check` re-deriving a set input: `input_problem`). BadInputError
    (exit 2) for every refusal `set_input_from_fetch` lists after the input's own state."""
    if not _ITEM_POINTER.fullmatch(pointer):
        raise BadInputError(
            f"invalid --pointer {pointer!r}: the input is one fetch item, /result/items/<i>"
        )
    path, canonical = resolve_cited_file(run, fetch_file, flag="--fetch")
    sha256, data = read_cited_file(path, canonical, keep=True)
    key = run.relative(run.path / canonical)
    if data is None or recorded_output(run, key, sha256, FETCH_SCHEMA) is None:
        raise BadInputError(
            f"{canonical} is not a recorded {FETCH_SCHEMA} output of this run (untraced)",
            hint="fetch the URL into this run with fetch.py --url and give its output",
        )
    from irr_common.fetch_model import FetchResult  # pydantic only; as `outputs` does

    try:
        doc = parse_any_envelope(data, canonical)
        result = FetchResult.model_validate(doc["result"])
    except ValidationError as err:
        message = format_validation_error(err)
        raise BadInputError(f"{canonical}: invalid fetch output: {message}") from err
    if doc["schema"] != FETCH_SCHEMA or doc["run_id"] != run.run_id:
        raise BadInputError(f"{canonical} is not an {FETCH_SCHEMA} output of this run")
    index = int(pointer.rsplit("/", 1)[1])
    if index >= len(result.items):
        raise BadInputError(f"{canonical} has no item at {pointer}")
    item = result.items[index]
    wanted = ascii_url(url) if url is not None else None  # as fetch.py records it
    if wanted is None or item.requested_url != wanted:
        raise BadInputError(
            f"the item at {pointer} was requested from another URL than the board's",
            hint="give the fetch item of the board's URL (board.py show)",
        )
    if item.kind != "page" or item.text is None or item.final_url is None:
        raise BadInputError(
            f"the item at {pointer} is not a fetched page with visible text",
            hint="the input is a page's visible text (.txt); fetch the page again if it failed",
        )
    text_path, text_canonical = resolve_cited_file(run, item.text.path)
    text_sha, text_data = read_cited_file(text_path, text_canonical, keep=True)
    if text_sha != item.text.sha256 or text_data is None:
        raise BadInputError(f"{text_canonical} changed since it was fetched")
    cleaned = clean_input_text(text_data, text_canonical)
    origin = domain_origin(item.final_url)
    if origin is None:
        raise BadInputError("the page's final URL has no registrable domain")
    return cleaned, origin, FetchRef(file=canonical, pointer=pointer)


def input_problem(board: Board, run: RunDir, data: bytes) -> str | None:
    """Why the set input of a claims board is not what `init` or `input set` writes, or None
    (`check`: `INPUT_CHANGED`, EVIDENCE-RULES 11.7). `data` is `input/text.txt`, already found
    equal to the board's sha256 (`board_evidence.read_input_text`).

    The text must be as cleaning leaves it (UTF-8 without a BOM, no invisible characters, at
    most 64 KiB, not blank); the input must equal the one the ledger-recorded `board/init.json`
    holds (a pasted text: all of it; a fetched one: the URL it was pending on), and a fetched
    input must be what its fetch record gives again (`fetched_input`: same text, origin and
    reference). So a text or source swapped by hand, with the board's sha256 edited to match,
    is reported. A forged ledger is not (EVIDENCE-RULES section 4)."""
    current = board.input
    if current is None or current.text is None:
        return None
    path = current.text.path
    try:
        cleaned = clean_input_text(data, path)
    except (BadInputError, RefusedError) as err:
        return f"{path} is not an input text init or input set would write: {err.message}"
    if cleaned != data:
        return (
            f"{path} is not as init or input set writes it: it holds a BOM or invisible "
            "characters that cleaning removes"
        )
    init = _recorded_init_input(run)
    if init is None:
        return f"{INIT_FILE} does not record this run's input as board.py init wrote it"
    if current.fetch is None:
        if current != init:
            return (
                "the board's input (text, URL, origin or transcribed) is not the one "
                f"{INIT_FILE} records"
            )
        return None
    if not init.pending or (init.url, init.transcribed) != (current.url, current.transcribed):
        return f"the board's input URL is not the one {INIT_FILE} records as pending"
    try:
        text, origin, fetch = fetched_input(
            current.url, run, current.fetch.file, current.fetch.pointer
        )
    except BadInputError as err:
        return f"the input's fetch record no longer gives it: {err.message}"
    if (text, origin, fetch) != (data, current.origin, current.fetch):
        return (
            f"the board's input (text, origin or fetch) is not what {current.fetch.file} at "
            f"{current.fetch.pointer} gives"
        )
    return None


def _recorded_init_input(run: RunDir) -> ClaimsInput | None:
    """The input `board/init.json` records, when its latest ledger line names its bytes; None
    when it is missing, changed, not a claims record, or cannot be read."""
    record = latest_records(run).get(INIT_FILE)
    if record is None or record.schema_ != INIT_SCHEMA:
        return None
    data = recorded_bytes(run, record)
    if data is None:
        return None
    try:
        doc = Envelope[InitRecord].model_validate(parse_json_bytes(data, INIT_FILE))
    except ValidationError, BadInputError:
        return None
    return doc.result.input
