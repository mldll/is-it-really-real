# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "numpy>=1.26",
#     "pillow>=10.3",
#     "pydantic>=2.7",
#     "tldextract==5.4.0",
# ]
# ///
"""The evidence image of a run (task M6-03; ADR-0027 section 4).

Reads `report/verdict.json` and requires it current (`irr_common.report_inputs`: the board
derives the same verdict from the same files now; else exit 1 "run board.py verdict first",
nothing written). Then draws, in fixed panels and each only when the board cites its material,
numbered 1..n in the order drawn (M6-16):

- **Subject** (always first when any other panel is drawn): the subject (a match row's keyframe
  for a video) next to the copy a deciding `EARLIER_COPY`, `ORIGIN_TRACED` or `ORIGIN_AI` item
  cites, else the earliest dated `NEAR_DUP`-class copy of the cited timelines, else a cited
  timeline's earliest copy; labelled with the archived date (UTC), the domain and the match
  class. Without such a copy, the subject alone at its fitted size with "no earlier copy cited"
  beside it (no empty picture box); without a cited match record, the board's first subject file
  (keyframe 0 of a video).
- **Compared picture** (M6-16): for each fetched picture (`pages/images/`) a cited crop was cut
  from (at most 2; a crop of a crop counts for its first source), the subject next to that
  picture with the crops' boxes, labelled with the domain its fetch record names.
- **Signature** (M6-16): for each intake record whose C2PA tag decides (an item that is not
  withdrawn, cited at `/result/files/<i>`, whose `C2PA_CAPTURE`, `C2PA_AI` or `C2PA_AI_EDIT` a
  deciding gate use names or matches the integrity status; at most 4), text only from the
  record: state, signer and issuer, signature time and source types.
- **Edit mask**: for each cited `edited` row (at most 2), its difference mask in red at 50 %
  with the region outlined, over the subject (the mask is in subject pixels), next to the copy.
- **Timeline**: every dated `NEAR_DUP`-class copy of the cited timelines on a date axis (the
  earliest 20), the time claims' intervals shaded and labelled in the offset each claim was
  given in (`Claim.offset`; UTC in a note below), the copies archived more than 24 hours
  before a claim's start marked "archived before C<n>".
- **Forensic regions**: for each cited `detector` item on an `irr.forensics/1` method (at most
  4), the method's map next to the analysed picture with its top regions boxed (`copy_move`
  boxes grown by `COPY_MOVE_BOX_MARGIN_PX`, the two ends of a pair joined), labelled
  "<method>: detector, not decisive".
- **Crops**: each crop an `observed` item or a sun record cites (at most 6), its box drawn on a
  small copy of its source, labelled "E<n>: looked here".

Every label comes from a file field or fixed words, never from `why`, quotes or claim texts.
File fields include run paths: the subject's path keeps the name of the file the person gave
(`input/<name>`), which may hold any text they or the agent chose; it is drawn as ASCII.
The picture is written to `report/evidence.jpg` (1600 px wide, JPEG quality 90, no metadata)
and its record to `report/evidence.json` (`irr.evidence/1`: each panel's evidence IDs, the files
drawn with their sha256 and their boxes on the canvas; inputs `verdict.json` and every file
read). With nothing drawable (the subject alone, with no cited match or timeline, is not
enough): exit 1, nothing written.

Meaning: the image shows what the board cites; it is not evidence itself, and the board never
cites it (`BOARD_OUTPUT_CITED`). A drawn copy, mask or region repeats what its file says: a
mask says where two pictures differ, not which one was changed; a forensic region is a place
to look, not a finding; a crop shows where the agent looked, not what is there; a compared
picture is what the agent compared, not proof that the two are one picture; a signature says
who signed the manifest and what it declares, not that the picture shows what is claimed.

Example:
    uv run scripts/evidence.py --run irr-runs/20260101T000000Z-1a2b3c4d
"""

import argparse
import math
import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeVar

import irr_common
from irr_common import envelope, evidence_draw, media, outputs
from irr_common.board_model import Evidence, GateTag, TimeValue
from irr_common.cli import (
    BadInputError,
    ExitCode,
    IrrError,
    RefusedError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.context_model import CONTEXT_SCHEMA, SunResult
from irr_common.crop_model import SCHEMA as CROP_SCHEMA
from irr_common.crop_model import CropResult
from irr_common.envelope import Envelope, InputRef, UntrustedText, read_envelope
from irr_common.evidence_draw import GAP, LINE, Sheet, ascii_text, fit_size
from irr_common.evidence_model import (
    CANVAS_WIDTH,
    EVIDENCE_FILE,
    HINT,
    NOTHING,
    SCHEMA,
    DrawnPicture,
    EvidenceResult,
    Mark,
    MarkKind,
    Panel,
    PictureRole,
    Rect,
)
from irr_common.fetch_model import FetchResult
from irr_common.firstseen_model import EARLIER_COPY_MARGIN, FirstseenResult, TimelineCandidate
from irr_common.forensics_model import (
    COPY_MOVE_BOX_MARGIN_PX,
    CopyMoveSummary,
    ForensicPicture,
    ForensicsResult,
    MethodResult,
    Region,
)
from irr_common.gates.match import row_origin
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.intake_model import IntakeFile, IntakeResult, KeyframesResult
from irr_common.jsonio import atomic_write_bytes
from irr_common.match_model import (
    NEAR_DUP_CLASSES,
    LocalDifference,
    MatchCandidate,
    MatchResult,
)
from irr_common.origin import domain_origin
from irr_common.outputs import FETCH_SCHEMA
from irr_common.report_inputs import CurrentVerdict, current_verdict
from irr_common.rundir import RunDir
from irr_common.sniff import SNIFF_BYTES, sniff_media_type
from PIL import Image
from pydantic import BaseModel

TOOL = "evidence"
REPORT_DIR = "report"
RESERVED_STEMS = ("verdict", "report")  # board.py verdict, report.py (M6-02)
MATCH_SCHEMA = "irr.match/1"
FIRSTSEEN_SCHEMA = "irr.firstseen/1"
FORENSICS_SCHEMA = "irr.forensics/1"
KEYFRAMES_SCHEMA = "irr.keyframes/1"
INTAKE_SCHEMA = "irr.intake/1"
COPY_TAGS = ("EARLIER_COPY", "ORIGIN_TRACED", "ORIGIN_AI")
MAX_EDITS = 2
MAX_DOTS = 20
MAX_FORENSICS = 4
MAX_CROPS = 6
TOP_RANKS = 3  # forensic regions (copy_move pairs) of rank 1-3 are boxed
PICTURE_BOX = (760, 560)  # panels 1 and 2: each picture fits this
FORENSIC_BOX = (760, 400)
CROP_SOURCE_BOX = (380, 285)
LEFT = GAP
RIGHT = GAP + PICTURE_BOX[0] + GAP + 32  # second column (1600 - 16 - 760 = 824)
_CANDIDATE = re.compile(r"/result/candidates/(0|[1-9][0-9]*)(?:/.*)?")
_METHOD = re.compile(r"/result/pictures/(0|[1-9][0-9]*)/methods/([a-z_]+)(?:/.*)?")
_EARLIEST = "/result/earliest"

ModelT = TypeVar("ModelT", bound=BaseModel)


# --- reading the cited files -----------------------------------------------------------------


def _more(omitted: int) -> str:
    """The title suffix of a panel whose limit left cited items out."""
    return f" (+{omitted} more cited, not drawn)" if omitted else ""


def _number(evidence_or_candidate_id: str) -> int:
    return int(evidence_or_candidate_id[1:])


def verified(run: RunDir, ref: InputRef, named_by: str) -> Path:
    """The file `ref` names, inside the run and with the recorded sha256; BadInputError (exit 2)
    when it is missing or changed (a side file `board.py check` does not hash), RefusedError
    (exit 4) outside the run."""
    path = run.resolve_inside(ref.path)
    if not path.is_file() or sha256_file(path) != ref.sha256:
        raise BadInputError(
            f"{ref.path} is missing or has changed since {named_by} named it",
            hint="run the script that wrote it again, then board.py verdict",
        )
    return path


def load(run: RunDir, ref: InputRef, model: type[ModelT], named_by: str) -> Envelope[ModelT]:
    return read_envelope(verified(run, ref, named_by), model)


@dataclass
class Cited:
    """The records the board cites, by path, with the items citing each (by ID number)."""

    run: RunDir
    current: CurrentVerdict
    items: list[Evidence]
    matches: dict[str, Envelope[MatchResult]] = field(default_factory=dict)
    timelines: dict[str, Envelope[FirstseenResult]] = field(default_factory=dict)
    forensics: dict[str, Envelope[ForensicsResult]] = field(default_factory=dict)
    suns: dict[str, Envelope[SunResult]] = field(default_factory=dict)
    refs: dict[str, InputRef] = field(default_factory=dict)
    _timeline_matches: dict[str, tuple[InputRef, Envelope[MatchResult]] | None] = field(
        default_factory=dict
    )
    _crops: dict[tuple[str, str], tuple[InputRef, CropResult]] | None = None

    def citing(self, paths: Iterable[str]) -> list[str]:
        wanted = set(paths)
        return [e.id for e in self.items if e.file in wanted]

    def timeline_match(self, path: str) -> tuple[InputRef, Envelope[MatchResult]] | None:
        """The `irr.match/1` record a cited timeline dated (its first recorded match input)."""
        if path not in self._timeline_matches:
            latest = outputs.latest_records(self.run)
            found: tuple[InputRef, Envelope[MatchResult]] | None = None
            for ref in self.timelines[path].inputs:
                record = latest.get(ref.path)
                if record is not None and (record.schema_, record.sha256) == (
                    MATCH_SCHEMA,
                    ref.sha256,
                ):
                    found = (ref, load(self.run, ref, MatchResult, path))
                    break
            self._timeline_matches[path] = found
        return self._timeline_matches[path]

    def crop_records(self) -> dict[tuple[str, str], tuple[InputRef, CropResult]]:
        """Every latest recorded `irr.crop/1` output, by the crop PNG it names (path, sha256)."""
        if self._crops is None:
            self._crops = {}
            for path, record in sorted(outputs.latest_records(self.run).items()):
                if record.schema_ != CROP_SCHEMA:
                    continue
                ref = InputRef(path=path, sha256=record.sha256)
                try:
                    doc = load(self.run, ref, CropResult, "the output ledger")
                except BadInputError:
                    continue  # changed since recorded: no record of that crop
                key = (doc.result.crop.path, doc.result.crop.sha256)
                self._crops.setdefault(key, (ref, doc.result))
        return self._crops


def collect(run: RunDir, current: CurrentVerdict) -> Cited:
    items = sorted(current.board.evidence, key=lambda e: _number(e.id))
    cited = Cited(run=run, current=current, items=items)
    stores: dict[str, tuple[dict[str, Any], type[BaseModel]]] = {
        MATCH_SCHEMA: (cited.matches, MatchResult),
        FIRSTSEEN_SCHEMA: (cited.timelines, FirstseenResult),
        FORENSICS_SCHEMA: (cited.forensics, ForensicsResult),
    }
    for item in items:
        ref = InputRef(path=item.file, sha256=item.file_sha256)
        if item.cited_schema in stores:
            store, model = stores[item.cited_schema]
            if item.file not in store:
                store[item.file] = load(run, ref, model, item.id)
                cited.refs[item.file] = ref
        elif item.cited_schema == CONTEXT_SCHEMA and item.file not in cited.suns:
            try:
                cited.suns[item.file] = load(run, ref, SunResult, item.id)
            except BadInputError:
                continue  # an irr.context/1 record that is not a sun check: no crop to draw
            cited.refs[item.file] = ref
    return cited


# --- labels from file fields -----------------------------------------------------------------


def domain(row: BaseModel) -> str:
    """The registrable domain the row's origin names (`gates.match.row_origin`), in punycode;
    "no domain" without one."""
    origin = row_origin(row.model_dump(mode="json", by_alias=True))
    if origin is None:
        return "no domain"
    return _punycode(origin.removeprefix("domain:"))


def _punycode(name: str) -> str:
    try:
        return name.encode("idna").decode("ascii")
    except UnicodeError:
        return ascii_text(name)


def day(timestamp: str | None) -> str:
    return "not archived" if timestamp is None else f"archived {timestamp[:10]}"


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _seconds(value: datetime) -> float:
    """Seconds since 1970 by datetime arithmetic: valid for years 1 to 9999 on every platform
    (`datetime.fromtimestamp` refuses negative values on Windows)."""
    return (_utc(value) - _EPOCH).total_seconds()


_FIRST_S = _seconds(datetime.min.replace(tzinfo=UTC))
_LAST_S = _seconds(datetime(9999, 12, 31, tzinfo=UTC))  # a whole day short: float rounding


def _instant(seconds: float) -> datetime:
    """The UTC instant `seconds` after 1970, clamped to years 1 to 9999."""
    return _EPOCH + timedelta(seconds=min(_LAST_S, max(_FIRST_S, seconds)))


def _ymd(value: datetime) -> str:
    """`YYYY-MM-DD` with a four-digit year on every platform (`%Y` drops zeros on Linux)."""
    return f"{value.year:04d}-{value.month:02d}-{value.day:02d}"


def _parse_utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _in_offset(value: datetime, offset: str) -> datetime | None:
    """`value` in the UTC offset `offset` (`+HH:MM`), or None past the calendar's ends."""
    sign = -1 if offset.startswith("-") else 1
    hours, minutes = int(offset[1:3]), int(offset[4:6])
    zone = timezone(sign * timedelta(hours=hours, minutes=minutes))
    try:
        return value.astimezone(zone)
    except OverflowError:
        return None


def claim_window(cid: str, start: datetime, end: datetime, offset: str | None) -> str:
    """The label of a time claim's window: its days in the offset the claim was given in
    (`Claim.offset`, M6-16), else in UTC; the offset named in brackets."""
    if offset is not None:
        local = (_in_offset(start, offset), _in_offset(end, offset))
        if local[0] is not None and local[1] is not None:
            return f"{cid} claimed {_ymd(local[0])} to {_ymd(local[1])} ({offset})"
    return f"{cid} claimed {_ymd(start)} to {_ymd(end)} (UTC)"


def claim_in_utc(cid: str, start: datetime, end: datetime) -> str:
    """The note giving a time claim's window in UTC, where its label uses the claim's offset."""
    return f"{cid} in UTC: {_ymd(start)} {start:%H:%M} to {_ymd(end)} {end:%H:%M}"


# --- pictures --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Picture:
    ref: InputRef
    image: Image.Image


def open_picture(run: RunDir, ref: InputRef, named_by: str, *, stored: bool = False) -> Picture:
    path = verified(run, ref, named_by)
    opener = media.open_image_stored if stored else media.open_image
    return Picture(ref, opener(path))


def subject_ref(
    run: RunDir, match_path: str, doc: Envelope[MatchResult], keyframe: int | None
) -> tuple[InputRef, list[InputRef]]:
    """The picture the match record compared: its subject image, or keyframe `keyframe` (0
    when None) of a video subject, from the keyframes record among the match inputs; and the
    records read to find it (the keyframes record for a video), for the output's `inputs`."""
    subject = doc.result.subject
    path = verified(run, subject, match_path)
    with path.open("rb") as handle:
        kind = sniff_media_type(handle.read(SNIFF_BYTES))
    if kind is None or not kind.startswith("video/"):
        return subject, []
    latest = outputs.latest_records(run)
    for ref in doc.inputs:
        record = latest.get(ref.path)
        if record is None or (record.schema_, record.sha256) != (KEYFRAMES_SCHEMA, ref.sha256):
            continue
        frames = load(run, ref, KeyframesResult, match_path)
        if subject in frames.inputs and frames.result.frames:
            index = keyframe if keyframe is not None else 0
            if 0 <= index < len(frames.result.frames):
                frame = frames.result.frames[index]
                return InputRef(path=frame.path, sha256=frame.sha256), [ref]
    raise BadInputError(
        f"{match_path} compares keyframes of {subject.path} that no recorded keyframes record "
        "names",
        hint="run intake.py and match.py again, then board.py verdict",
    )


@dataclass
class Draft:
    """A panel being laid out: what it read and drew, before it is placed on the canvas. The
    title is numbered when the panel is placed (`render`), by its place among the panels drawn,
    so the numbers run 1..n without gaps."""

    kind: str
    title: str
    evidence: list[str]
    records: list[InputRef]
    height: int
    steps: list[Any] = field(default_factory=list)
    omitted: int = 0  # items left out by a limit (timeline dots past the earliest 20)


@dataclass
class Placed:
    """What a panel drew on its sheet."""

    pictures: list[DrawnPicture] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    untrusted: list[UntrustedText] = field(default_factory=list)

    def picture(
        self, sheet: Sheet, pic: Picture, role: PictureRole, x: int, y: int, box: tuple[int, int]
    ) -> tuple[int, Rect]:
        rect = sheet.picture(pic.image, x, y, *box)
        self.pictures.append(
            DrawnPicture(
                path=pic.ref.path,
                sha256=pic.ref.sha256,
                role=role,
                width=pic.image.width,
                height=pic.image.height,
                canvas=rect,
            )
        )
        return len(self.pictures) - 1, rect

    def text(self, sheet: Sheet, x: int, y: int, line: str, **kw: Any) -> None:
        self.labels.append(sheet.text(x, y, line, **kw))


def source_to_canvas(rect: Rect, pic: Picture, box: Rect) -> tuple[int, int, int, int]:
    """Panel-local x, y, w, h of `box` (in the picture's pixels) drawn in `rect` (canvas)."""
    sx, sy = rect.w / pic.image.width, rect.h / pic.image.height
    x0, y0 = math.floor(box.x * sx), math.floor(box.y * sy)
    x1, y1 = math.ceil((box.x + box.w) * sx), math.ceil((box.y + box.h) * sy)
    return rect.x + x0, rect.y + y0, max(1, x1 - x0), max(1, y1 - y0)


def _local(sheet: Sheet, x: int, y: int) -> tuple[int, int]:
    return x, y - sheet.top


# --- panel 1: subject and earliest copy -----------------------------------------------------


@dataclass(frozen=True)
class CopyChoice:
    timeline: str
    candidate: TimelineCandidate


def _candidate_at(doc: Envelope[FirstseenResult], pointer: str | None) -> TimelineCandidate | None:
    result = doc.result
    if pointer == _EARLIEST:
        if result.earliest is None:
            return None
        return next((c for c in result.candidates if c.id == result.earliest.candidate), None)
    found = _CANDIDATE.fullmatch(pointer or "")
    if found is None or int(found.group(1)) >= len(result.candidates):
        return None
    return result.candidates[int(found.group(1))]


def choose_copy(cited: Cited) -> CopyChoice | None:
    """The deciding copy item's candidate, else the earliest dated near-duplicate of the cited
    timelines (by date, file, candidate number), else a cited timeline's earliest copy."""
    by_id = {e.id: e for e in cited.items}
    for use in cited.current.verdict.result.deciding_gates:
        if use.tag not in COPY_TAGS:
            continue
        for eid in sorted(use.evidence_ids, key=_number):
            item = by_id.get(eid)
            if item is None or item.file not in cited.timelines:
                continue
            candidate = _candidate_at(cited.timelines[item.file], item.pointer)
            if candidate is not None:
                return CopyChoice(item.file, candidate)
    dated = sorted(
        (
            (c.archived_at, path, _number(c.id), c)
            for path, doc in cited.timelines.items()
            for c in doc.result.candidates
            if c.cls in NEAR_DUP_CLASSES and c.archived_at is not None
        ),
        key=lambda row: row[:3],
    )
    if dated:
        return CopyChoice(dated[0][1], dated[0][3])
    for path, doc in sorted(cited.timelines.items()):
        candidate = _candidate_at(doc, _EARLIEST)
        if candidate is not None:
            return CopyChoice(path, candidate)
    return None


def _row(doc: Envelope[MatchResult], candidate_id: str) -> MatchCandidate | None:
    return next((c for c in doc.result.candidates if c.id == candidate_id), None)


def board_subject(cited: Cited) -> tuple[Picture | None, str, list[InputRef]]:
    """The board's first subject file as drawn without a match record: the file itself for a
    picture, keyframe 0 of the first latest keyframes record naming it for a video; None for a
    video without one or a file the skill cannot decode (the label line says so). Also the
    records read to find it. BadInputError (exit 2) when the file changed since `init`."""
    run = cited.run
    ref = cited.current.board.subject.files[0]
    path = verified(run, ref, "board.json")
    with path.open("rb") as handle:
        kind = sniff_media_type(handle.read(SNIFF_BYTES))
    if kind is None or not kind.startswith("video/"):
        try:
            return open_picture(run, ref, "board.json"), f"subject: {ref.path}", []
        except BadInputError:  # a type the skill cannot decode: named, not drawn
            return None, f"subject: {ref.path} (cannot be drawn)", []
    for rel, record in sorted(outputs.latest_records(run).items()):
        if record.schema_ != KEYFRAMES_SCHEMA:
            continue
        frames_ref = InputRef(path=rel, sha256=record.sha256)
        try:
            frames = load(run, frames_ref, KeyframesResult, "the output ledger")
        except BadInputError:
            continue  # changed since recorded: not a record of this run's keyframes
        if ref in frames.inputs and frames.result.frames:
            frame = frames.result.frames[0]
            picture = open_picture(run, InputRef(path=frame.path, sha256=frame.sha256), rel)
            return picture, f"subject: {frame.path} keyframe 0 of {ref.path}", [frames_ref]
    return None, f"subject: {ref.path} (a video without recorded keyframes)", []


def _subject_alone(
    title: str, subject: Picture | None, line: str, evidence: list[str], records: list[InputRef]
) -> Draft:
    """The subject panel without a copy: the subject at its fitted size with its labels beside
    it, so no picture box is left empty (M6-16)."""
    width, height = (
        fit_size(subject.image.width, subject.image.height, *PICTURE_BOX)
        if subject is not None
        else (0, 0)
    )

    def draw(sheet: Sheet, placed: Placed) -> None:
        y = LINE * 2
        x = LEFT
        if subject is not None:
            placed.picture(sheet, subject, "subject", LEFT, y, PICTURE_BOX)
            x = LEFT + width + GAP
        placed.text(sheet, x, y, line)
        placed.text(sheet, x, y + LINE, "no earlier copy cited", muted=True)

    return Draft("copy", title, evidence, records, LINE * 2 + max(height, LINE * 2) + LINE, [draw])


def panel_copy(cited: Cited, *, required: bool = False) -> Draft | None:
    """The subject panel: the subject next to the copy `choose_copy` picks, or the subject
    alone. Drawn when a match or timeline record is cited, and always when another panel is
    drawn (`required`, M6-16): then the subject comes from the board (`board_subject`)."""
    if not cited.matches and not cited.timelines:
        if not required:
            return None
        picture, line, read = board_subject(cited)
        return _subject_alone("Subject", picture, line, [], read)
    run = cited.run
    choice = choose_copy(cited)
    records: list[InputRef] = []
    copy: tuple[Picture, str] | None = None
    match_path: str
    match_doc: Envelope[MatchResult]
    keyframe: int | None = None
    if choice is not None:
        linked = cited.timeline_match(choice.timeline)
        row = _row(linked[1], choice.candidate.id) if linked is not None else None
        if linked is not None and row is not None:
            match_path, match_doc = linked[0].path, linked[1]
            records += [cited.refs[choice.timeline], linked[0]]
            keyframe = row.keyframe
            label = (
                f"{row.id} {row.cls} | {day(choice.candidate.archived_at)} | "
                f"{domain(choice.candidate)}"
            )
            copy = (open_picture(run, row.image, match_path), label)
    if copy is None:
        if cited.matches:
            match_path = sorted(cited.matches)[0]
            match_doc = cited.matches[match_path]
            records.append(cited.refs[match_path])
        else:
            timeline = sorted(cited.timelines)[0]
            linked = cited.timeline_match(timeline)
            if linked is None:
                if not required:
                    return None
                picture, line, read = board_subject(cited)
                ids = cited.citing([timeline])
                return _subject_alone("Subject", picture, line, ids, [cited.refs[timeline], *read])
            records.append(cited.refs[timeline])
            match_path, match_doc = linked[0].path, linked[1]
            records.append(linked[0])
    subject_at, read = subject_ref(run, match_path, match_doc, keyframe)
    records += [r for r in read if r not in records]
    subject = open_picture(run, subject_at, match_path)
    paths = [r.path for r in records]
    frame = f" keyframe {keyframe}" if keyframe is not None else ""
    subject_line = f"subject: {subject.ref.path}{frame}"
    if copy is None:
        return _subject_alone("Subject", subject, subject_line, cited.citing(paths), records)
    shown = copy
    height = LINE * 2 + PICTURE_BOX[1] + LINE * 4

    def draw(sheet: Sheet, placed: Placed) -> None:
        y = LINE * 2
        placed.picture(sheet, subject, "subject", LEFT, y, PICTURE_BOX)
        below = y + PICTURE_BOX[1] + 6
        placed.text(sheet, LEFT, below, subject_line, width=PICTURE_BOX[0])
        placed.picture(sheet, shown[0], "copy", RIGHT, y, PICTURE_BOX)
        placed.text(sheet, RIGHT, below, shown[1], width=PICTURE_BOX[0])
        placed.text(
            sheet,
            RIGHT,
            below + LINE,
            f"copy: {shown[0].ref.path}",
            width=PICTURE_BOX[0],
            muted=True,
        )
        placed.text(
            sheet, LEFT, below + 2 * LINE,
            "archived: when the Wayback Machine first stored these bytes, not when the picture "
            "was taken",
            muted=True,
        )  # fmt: skip

    return Draft("copy", "Subject and earliest copy", cited.citing(paths), records, height, [draw])


# --- the compared picture: a cited crop's source that is not the subject (M6-16) --------------

FETCHED_PICTURES = "pages/images/"
MAX_COMPARED = 2
MAX_CROP_DEPTH = 8  # crops of crops followed back to their first source


def _root_source(cited: Cited, result: CropResult) -> tuple[str, str]:
    """The picture a crop was first cut from: its source, or, for a crop of a crop, that
    crop's source, followed through the recorded crop outputs (path, sha256)."""
    source = (result.source.path, result.source.sha256)
    records = cited.crop_records()
    for _ in range(MAX_CROP_DEPTH):
        parent = records.get(source)
        if parent is None:
            break
        source = (parent[1].source.path, parent[1].source.sha256)
    return source


def _fetched_from(run: RunDir, path: str) -> tuple[str | None, list[InputRef]]:
    """The domain a fetched picture came from (its fetch item's final URL), by the first latest
    `irr.fetch/1` output that lists it, and that output; None without one."""
    for rel, record in sorted(outputs.latest_records(run).items()):
        if record.schema_ != FETCH_SCHEMA:
            continue
        ref = InputRef(path=rel, sha256=record.sha256)
        try:
            doc = load(run, ref, FetchResult, "the output ledger")
        except BadInputError:
            continue
        for item in doc.result.items:
            if item.body is not None and item.body.path == path:
                origin = domain_origin(item.final_url)
                name = origin.removeprefix("domain:") if origin else "no domain"
                return _punycode(name), [ref]
    return None, []


def panel_compared(cited: Cited) -> Draft | None:
    """For each fetched picture a cited crop was cut from (`pages/images/`, at most
    MAX_COMPARED, by the first item citing a crop of it): the subject next to that picture, with
    the boxes of the crops cut from it directly. A crop's source shows what the agent compared
    with the subject, not that the two are the same picture."""
    groups: dict[tuple[str, str], tuple[list[str], list[tuple[CropResult, InputRef]]]] = {}
    for ids, ref, result, _ in cited_crops(cited):
        root = _root_source(cited, result)
        if not root[0].startswith(FETCHED_PICTURES):
            continue
        entry = groups.setdefault(root, ([], []))
        entry[0].extend(i for i in ids if i not in entry[0])
        entry[1].append((result, ref))
    if not groups:
        return None
    found = list(groups.items())
    chosen, omitted = found[:MAX_COMPARED], max(0, len(found) - MAX_COMPARED)
    run = cited.run
    subject, subject_line, read = board_subject(cited)
    records: list[InputRef] = list(read)
    evidence: list[str] = []
    loaded = []
    for (path, sha256), (ids, crops) in chosen:
        first_ref = crops[0][1]
        picture = open_picture(run, InputRef(path=path, sha256=sha256), first_ref.path)
        where, fetch_refs = _fetched_from(run, path)
        for ref in (*(r for _, r in crops), *fetch_refs):
            if ref not in records:
                records.append(ref)
        evidence += [i for i in ids if i not in evidence]
        loaded.append((ids, crops, picture, where))
    each = PICTURE_BOX[1] + LINE * 4
    height = LINE * 2 + each * len(loaded)

    def draw(sheet: Sheet, placed: Placed) -> None:
        y = LINE * 2
        for ids, crops, picture, where in loaded:
            below = y + PICTURE_BOX[1] + 6
            if subject is not None:
                placed.picture(sheet, subject, "subject", LEFT, y, PICTURE_BOX)
            placed.text(sheet, LEFT, below, subject_line, width=PICTURE_BOX[0])
            index, rect = placed.picture(sheet, picture, "compared", RIGHT, y, PICTURE_BOX)
            label = f"{', '.join(ids)}: crops of this picture"
            for result, _ in crops:
                if (result.source.path, result.source.sha256) != (
                    picture.ref.path,
                    picture.ref.sha256,
                ):
                    continue  # a crop of a crop: its box is in the parent crop's pixels
                box = Rect(x=result.box.x, y=result.box.y, w=result.box.w, h=result.box.h)
                cx, cy, cw, ch = source_to_canvas(rect, picture, box)
                drawn = sheet.outline(*_local(sheet, cx, cy), cw, ch)
                placed.marks.append(
                    Mark(kind="crop", picture=index, source=box, canvas=drawn, label=label)
                )
            origin = f", fetched from {where}" if where else ""
            placed.text(sheet, RIGHT, below, f"compared picture{origin}", width=PICTURE_BOX[0])
            placed.text(sheet, RIGHT, below + LINE, picture.ref.path, width=PICTURE_BOX[0],
                        muted=True)  # fmt: skip
            placed.text(sheet, RIGHT, below + 2 * LINE, label, width=PICTURE_BOX[0], muted=True)
            y += each

    title = "Subject and the picture it was compared with" + _more(omitted)
    return Draft("compared", title, evidence, records, height, [draw], omitted)


# --- the signature: a C2PA tag that decides (M6-16) -------------------------------------------

_FILE = re.compile(r"/result/files/(0|[1-9][0-9]*)")
MAX_SIGNATURES = 4
# The integrity status each C2PA tag can decide (EVIDENCE-RULES section 8.1).
C2PA_INTEGRITY = {
    GateTag.C2PA_CAPTURE: "AUTHENTIC_CAPTURE",
    GateTag.C2PA_AI: "AI_GENERATED",
    GateTag.C2PA_AI_EDIT: "MANIPULATED",
}


def deciding_signatures(cited: Cited) -> list[tuple[list[str], list[str], str, int]]:
    """The intake records whose C2PA tag decides: cited (at `/result/files/<i>`) by an item
    that is not withdrawn and carries a C2PA tag that a deciding gate use names, or whose
    integrity status is the board's (`C2PA_INTEGRITY`: an `UNVERIFIED` verdict can still rest
    its integrity on a signature). Each: the items, their C2PA tags, the record, the index."""
    verdict = cited.current.verdict.result
    deciding = {
        (eid, use.tag)
        for use in verdict.deciding_gates
        if use.tag in C2PA_INTEGRITY
        for eid in use.evidence_ids
    }
    found: dict[tuple[str, int], tuple[list[str], list[str], str, int]] = {}
    for item in cited.items:
        hit = _FILE.fullmatch(item.pointer or "")
        if item.withdrawn is not None or hit is None or item.cited_schema != INTAKE_SCHEMA:
            continue
        tags = sorted(
            tag
            for tag in cited.current.tags.get(item.id, frozenset())
            if tag in C2PA_INTEGRITY
            and ((item.id, tag) in deciding or C2PA_INTEGRITY[tag] == verdict.integrity)
        )
        if not tags:
            continue
        key = (item.file, int(hit.group(1)))
        ids, names, _, _ = found.setdefault(key, ([], [], item.file, key[1]))
        ids.append(item.id)
        names.extend(str(t) for t in tags if str(t) not in names)
    return list(found.values())


def _source_type(uri: str) -> str:
    return uri.rstrip("/").rsplit("/", 1)[-1]


def signature_lines(file: IntakeFile) -> tuple[list[str], list[UntrustedText]]:
    """What the intake record states about the file's signature: the lines drawn (state,
    signer, signature time, source types) and the certificate texts the signer line holds. The
    signer's common name and issuer come from the file's certificate (external text, not a
    verified identity unless the state is `Trusted`): drawn, but recorded only as untrusted
    text (`Panel.untrusted`), the label naming them `[untrusted n]`."""
    c2pa = file.c2pa
    active = c2pa.active
    texts = [
        t
        for t in ((active.signer_common_name, active.signer_issuer) if active else ())
        if t is not None and t.text
    ]
    signed = (active.signature_time if active else None) or "not recorded"
    types = ", ".join(dict.fromkeys(_source_type(t) for t in c2pa.source_types)) or "none"
    lines = [
        f"state: {c2pa.validation_state or 'no store'}",
        "signer: " + (" | ".join(t.text for t in texts) or "not named"),
        f"signature time: {signed}",
        f"source types: {types}",
    ]
    return lines, texts


def panel_signature(cited: Cited) -> Draft | None:
    """The signature of each intake record whose C2PA tag decides (at most MAX_SIGNATURES), as
    text from the record, in two columns. A trusted signer can sign a false declaration: the
    lines say what the manifest states and who signed it, not that the picture is genuine."""
    found = deciding_signatures(cited)
    if not found:
        return None
    chosen, omitted = found[:MAX_SIGNATURES], max(0, len(found) - MAX_SIGNATURES)
    records: list[InputRef] = []
    evidence: list[str] = []
    blocks: list[list[str]] = []
    records_as: list[str] = []
    untrusted: list[UntrustedText] = []
    for ids, tags, path, index in chosen:
        ref = InputRef(path=path, sha256=next(e.file_sha256 for e in cited.items if e.file == path))
        doc = load(cited.run, ref, IntakeResult, ids[0])
        if index >= len(doc.result.files):
            continue
        file = doc.result.files[index]
        if ref not in records:
            records.append(ref)
        evidence += [i for i in ids if i not in evidence]
        lines, texts = signature_lines(file)
        names = " | ".join(f"[untrusted {len(untrusted) + n}]" for n in range(len(texts)))
        untrusted.extend(texts)
        recorded = f"signer: {names}" if texts else lines[1]
        blocks.append([f"{', '.join(ids)}: {', '.join(tags)} | {file.path}", *lines])
        records_as.append(recorded)
    if not blocks:
        return None
    rows = math.ceil(len(blocks) / 2)
    each = LINE * 6
    height = LINE * 2 + each * rows + LINE * 2

    def draw(sheet: Sheet, placed: Placed) -> None:
        for n, block in enumerate(blocks):
            row, column = divmod(n, 2)
            x, y = LEFT + column * 784, LINE * 2 + row * each
            for k, line in enumerate(block):
                drawn = sheet.text(x, y + k * LINE, line, width=776, muted=k > 0)
                # the signer line holds certificate text: recorded by reference (`untrusted`)
                placed.labels.append(records_as[n] if k == 2 else drawn)
        placed.untrusted.extend(untrusted)
        placed.text(
            sheet, LEFT, LINE * 2 + rows * each,
            "a signature says who signed the manifest and what it declares, not that the picture "
            "shows what is claimed",
            muted=True,
        )  # fmt: skip

    title = "Signature (C2PA, from the intake record)" + _more(omitted)
    return Draft("signature", title, evidence, records, height, [draw], omitted)


# --- panel 2: edit masks ---------------------------------------------------------------------


@dataclass(frozen=True)
class EditRow:
    """A cited `edited` row with its mask: the items citing it, its match record, the row."""

    ids: list[str]
    ref: InputRef
    doc: Envelope[MatchResult]
    row: MatchCandidate
    diff: LocalDifference


def _cited_row(
    cited: Cited, item: Evidence
) -> tuple[InputRef, Envelope[MatchResult], MatchCandidate] | None:
    """The match row an item cites at `/result/candidates/<i>`: of a match record, or of the
    match record a cited timeline dated (same candidate ID)."""
    found = _CANDIDATE.fullmatch(item.pointer or "")
    if found is None:
        return None
    index = int(found.group(1))
    if item.file in cited.matches:
        doc = cited.matches[item.file]
        if index < len(doc.result.candidates):
            return cited.refs[item.file], doc, doc.result.candidates[index]
        return None
    if item.file in cited.timelines:
        candidates = cited.timelines[item.file].result.candidates
        linked = cited.timeline_match(item.file)
        if index < len(candidates) and linked is not None:
            row = _row(linked[1], candidates[index].id)
            if row is not None:
                return linked[0], linked[1], row
    return None


def edited_rows(cited: Cited) -> list[EditRow]:
    """Cited `edited` rows with a mask, in the order of the first item citing each (the panel
    draws the first MAX_EDITS)."""
    rows: dict[tuple[str, str], EditRow] = {}
    for item in cited.items:
        found = _cited_row(cited, item)
        if found is None:
            continue
        ref, doc, row = found
        if row.cls != "edited" or row.local_difference is None:
            continue
        key = (ref.path, row.id)
        if key in rows:
            rows[key].ids.append(item.id)
        else:
            rows[key] = EditRow([item.id], ref, doc, row, row.local_difference)
    return list(rows.values())


def panel_edit(cited: Cited) -> Draft | None:
    found = edited_rows(cited)
    if not found:
        return None
    rows, omitted = found[:MAX_EDITS], max(0, len(found) - MAX_EDITS)
    run = cited.run
    title = "Edit mask" + _more(omitted)
    entries = []
    records: list[InputRef] = []
    evidence: list[str] = []
    for edit in rows:
        named_by = edit.ref.path
        subject_at, read = subject_ref(run, named_by, edit.doc, edit.row.keyframe)
        subject = open_picture(run, subject_at, named_by)
        copy = open_picture(run, edit.row.image, named_by)
        mask = media.open_image_stored(verified(run, edit.diff.mask, named_by))
        entries.append((subject, copy, mask, edit))
        # the mask is drawn over the subject, not placed as a picture: listed with the records
        for ref in (edit.ref, *read, edit.diff.mask):
            if ref not in records:
                records.append(ref)
        evidence += [i for i in edit.ids if i not in evidence]
    each = PICTURE_BOX[1] + LINE * 3
    height = LINE * 2 + each * len(entries)

    def draw(sheet: Sheet, placed: Placed) -> None:
        y = LINE * 2
        for subject, copy, mask, edit in entries:
            row, diff = edit.row, edit.diff
            index, rect = placed.picture(sheet, subject, "subject", LEFT, y, PICTURE_BOX)
            lx, ly = _local(sheet, rect.x, rect.y)
            sheet.mask(mask, lx, ly, rect.w, rect.h)
            bx, by, bw, bh = diff.bbox
            box = Rect(x=bx, y=by, w=max(1, bw), h=max(1, bh))
            cx, cy, cw, ch = source_to_canvas(rect, subject, box)
            outline = sheet.outline(*_local(sheet, cx, cy), cw, ch)
            label = f"{row.id} edited: differs here ({diff.blocks} blocks)"
            placed.marks.append(
                Mark(kind="mask", picture=index, source=box, canvas=outline, label=label)
            )
            placed.picture(sheet, copy, "copy", RIGHT, y, PICTURE_BOX)
            below = y + PICTURE_BOX[1] + 6
            placed.text(sheet, LEFT, below, f"subject: {subject.ref.path}; red: {label}",
                        width=PICTURE_BOX[0])  # fmt: skip
            placed.text(sheet, RIGHT, below, f"{row.id} {row.cls} | {domain(row)}",
                        width=PICTURE_BOX[0])  # fmt: skip
            placed.text(
                sheet, LEFT, below + LINE,
                "a mask says where the two pictures differ, not which one was changed",
                muted=True,
            )  # fmt: skip
            y += each

    return Draft("edit", title, evidence, records, height, [draw], omitted)


# --- panel 3: timeline -----------------------------------------------------------------------


@dataclass(frozen=True)
class Dot:
    timeline: str
    candidate: TimelineCandidate
    at: datetime
    before: tuple[str, ...]


def panel_timeline(cited: Cited) -> Draft | None:
    claims = [
        (c.id, _utc(c.value.start), _utc(c.value.end), c.offset)
        for c in cited.current.board.claims
        if c.kind == "time" and isinstance(c.value, TimeValue)
    ]
    dots: list[Dot] = []
    undated = 0
    for path, doc in sorted(cited.timelines.items()):
        for c in doc.result.candidates:
            if c.cls not in NEAR_DUP_CLASSES:
                continue
            if c.archived_at is None:
                undated += 1
                continue
            at = _parse_utc(c.archived_at)
            before = tuple(cid for cid, start, *_ in claims if start - at > EARLIER_COPY_MARGIN)
            dots.append(Dot(path, c, at, before))
    if not dots:
        return None
    dots.sort(key=lambda d: (d.at, d.timeline, _number(d.candidate.id)))
    shown, omitted = dots[:MAX_DOTS], len(dots) - min(len(dots), MAX_DOTS)
    times = [d.at for d in shown] + [t for _, s, e, _ in claims for t in (s, e)]
    low, high = _seconds(min(times)), _seconds(max(times))
    if high - low < 86400:
        low, high = low - 43200, high + 43200
    pad = (high - low) * 0.03
    low, high = max(_FIRST_S, low - pad), min(_LAST_S, high + pad)  # years 1 to 9999
    x0, x1 = LEFT + 40, CANVAS_WIDTH - GAP - 40
    axis_y = LINE * 2 + 60
    legend_y = axis_y + 50
    legend_rows = math.ceil(len(shown) / 2)
    in_utc = [claim_in_utc(cid, start, end) for cid, start, end, offset in claims if offset]
    extra = (1 if omitted else 0) + (1 if undated else 0) + len(in_utc)
    height = legend_y + LINE * (legend_rows + extra + 1)
    title = "Timeline of the copies (archived dates, UTC)"
    paths = sorted(cited.timelines)
    records = [cited.refs[p] for p in paths]

    def at_x(seconds: float) -> int:
        return round(x0 + (seconds - low) / (high - low) * (x1 - x0))

    def draw(sheet: Sheet, placed: Placed) -> None:
        for cid, start, end, offset in claims:
            sx, ex = at_x(_seconds(start)), at_x(_seconds(end))
            band = sheet.shade(sx, axis_y - 30, max(2, ex - sx + 1), 60)
            label = claim_window(cid, start, end, offset)
            placed.marks.append(
                Mark(kind="interval", picture=None, source=None, canvas=band, label=label)
            )
            room = round(evidence_draw.font().getlength(ascii_text(label)))
            placed.text(sheet, max(LEFT, min(sx, CANVAS_WIDTH - GAP - room)), axis_y + 32, label)
        sheet.axis(x0, x1, axis_y)
        placed.text(sheet, x0, axis_y + 6, _ymd(_instant(low)), muted=True)
        end_label = _ymd(_instant(high))
        placed.text(sheet, x1 - 60, axis_y + 6, end_label, muted=True)
        for n, dot in enumerate(shown, start=1):
            cx = at_x(_seconds(dot.at))
            box = sheet.dot(cx, axis_y, 5)
            c = dot.candidate
            marks = "".join(f" | archived before {cid}" for cid in dot.before)
            label = f"{n}: {c.id} {_ymd(dot.at)} | {domain(c)} | {c.cls}{marks}"
            placed.marks.append(
                Mark(kind="dot", picture=None, source=None, canvas=box, label=label)
            )
            placed.text(sheet, cx - 3, axis_y - 8 - LINE * (1 + (n - 1) % 2), str(n), width=24)
        for n, mark in enumerate([m for m in placed.marks if m.kind == "dot"]):
            column, row = divmod(n, legend_rows)
            placed.text(sheet, LEFT + column * 784, legend_y + row * LINE, mark.label, width=776)
        y = legend_y + legend_rows * LINE
        if omitted:
            placed.text(sheet, LEFT, y, f"+{omitted} more", muted=True)
            y += LINE
        if undated:
            placed.text(sheet, LEFT, y, f"{undated} near-duplicate copies not archived", muted=True)
            y += LINE
        for note in in_utc:
            placed.text(sheet, LEFT, y, note, muted=True)
            y += LINE

    return Draft("timeline", title, cited.citing(paths), records, height, [draw], omitted)


# --- panel 4: forensic regions ---------------------------------------------------------------


@dataclass(frozen=True)
class Forensic:
    ids: list[str]
    ref: InputRef
    picture: ForensicPicture
    method: str
    result: MethodResult
    map: InputRef


def forensic_methods(cited: Cited) -> list[Forensic]:
    found: dict[tuple[str, int, str], Forensic] = {}
    for item in cited.items:
        if item.kind != "detector" or item.file not in cited.forensics:
            continue
        hit = _METHOD.fullmatch(item.pointer or "")
        if hit is None:
            continue
        index, method = int(hit.group(1)), hit.group(2)
        pictures = cited.forensics[item.file].result.pictures
        if index >= len(pictures):
            continue
        result = next((r for name, r in pictures[index].methods.items() if name == method), None)
        if result is None or result.status != "ok" or result.map is None:
            continue
        map_ref = result.map
        key = (item.file, index, method)
        if key in found:
            found[key].ids.append(item.id)
        else:
            found[key] = Forensic(
                [item.id], cited.refs[item.file], pictures[index], method, result, map_ref
            )
    return list(found.values())


def map_extent(
    entry: Forensic, width: int, height: int, map_size: tuple[int, int]
) -> tuple[int, int]:
    """The part of the analysed picture (stored pixels) the map covers: blocks times the block
    size over the analysed scale for `ela` and `noise`, the whole picture for `copy_move`."""
    block = entry.result.params.get("block")
    summary = entry.result.summary
    if entry.method == "copy_move" or not isinstance(block, int) or not isinstance(summary, dict):
        return width, height
    scale = summary.get("scale", 1.0) or 1.0
    w = min(width, round(map_size[0] * block / scale))
    h = min(height, round(map_size[1] * block / scale))
    return max(1, w), max(1, h)


def region_box(entry: Forensic, region: Region, width: int, height: int) -> Rect:
    """The region in stored pixels; a `copy_move` end grown by COPY_MOVE_BOX_MARGIN_PX (in
    analysed pixels, so divided by the analysed scale) on every side, within the picture."""
    if entry.method != "copy_move":
        return Rect(x=region.x, y=region.y, w=region.width, h=region.height)
    summary = entry.result.summary
    scale = summary.scale if isinstance(summary, CopyMoveSummary) else 1.0
    margin = math.ceil(COPY_MOVE_BOX_MARGIN_PX / scale)
    x0, y0 = max(0, region.x - margin), max(0, region.y - margin)
    x1 = min(width, region.x + region.width + margin)
    y1 = min(height, region.y + region.height + margin)
    return Rect(x=x0, y=y0, w=max(1, x1 - x0), h=max(1, y1 - y0))


def panel_forensics(cited: Cited) -> Draft | None:
    found = forensic_methods(cited)
    if not found:
        return None
    entries, omitted = found[:MAX_FORENSICS], max(0, len(found) - MAX_FORENSICS)
    run = cited.run
    loaded = []
    for entry in entries:
        ref = InputRef(path=entry.picture.path, sha256=entry.picture.sha256)
        analysed = open_picture(run, ref, entry.ref.path, stored=True)
        if analysed.image.size != (entry.picture.width, entry.picture.height):
            raise BadInputError(
                f"{entry.picture.path} is not the size {entry.ref.path} records",
                hint="run forensics.py again, then board.py verdict",
            )
        map_pic = open_picture(run, entry.map, entry.ref.path, stored=True)
        loaded.append((entry, analysed, map_pic))
    each = FORENSIC_BOX[1] + LINE * 3
    height = LINE * 2 + each * len(loaded)
    title = "Forensic regions (detectors: a region is a place to look, not a finding)" + _more(
        omitted
    )
    records: list[InputRef] = []
    evidence: list[str] = []
    for entry in entries:
        if entry.ref not in records:
            records.append(entry.ref)
        evidence += [i for i in entry.ids if i not in evidence]

    def draw(sheet: Sheet, placed: Placed) -> None:
        y = LINE * 2
        for entry, analysed, map_pic in loaded:
            width, height_px = analysed.image.size
            index, rect = placed.picture(sheet, analysed, "analysed", RIGHT, y, FORENSIC_BOX)
            ew, eh = map_extent(entry, width, height_px, map_pic.image.size)
            mw, mh = max(1, round(ew * rect.w / width)), max(1, round(eh * rect.h / height_px))
            placed.picture(sheet, map_pic, "map", LEFT, y, (mw, mh))
            regions = [
                r
                for r in sorted(
                    entry.result.regions, key=lambda r: (r.rank, r.direction != "source")
                )
                if r.rank <= TOP_RANKS
            ]
            ends: dict[int, list[tuple[int, int]]] = {}
            for region in regions:
                box = region_box(entry, region, width, height_px)
                cx, cy, cw, ch = source_to_canvas(rect, analysed, box)
                local = _local(sheet, cx, cy)
                drawn = sheet.outline(*local, cw, ch)
                kind: MarkKind = "pair" if entry.method == "copy_move" else "region"
                label = f"{region.rank} {region.direction}"
                placed.marks.append(
                    Mark(kind=kind, picture=index, source=box, canvas=drawn, label=label)
                )
                sheet.text(local[0] + 2, local[1] + 2, label, width=max(8, cw - 4))
                ends.setdefault(region.rank, []).append((local[0] + cw // 2, local[1] + ch // 2))
            if entry.method == "copy_move":
                for centres in ends.values():
                    if len(centres) == 2:
                        sheet.join(centres[0], centres[1])
            below = y + FORENSIC_BOX[1] + 6
            ids = ", ".join(entry.ids)
            placed.text(sheet, LEFT, below, f"{entry.method}: detector, not decisive")
            placed.text(
                sheet, LEFT, below + LINE,
                f"{ids} | map of {entry.picture.path} (left) | {len(entry.result.regions)} "
                f"region(s), top {TOP_RANKS} ranks boxed (right)",
                muted=True,
            )  # fmt: skip
            y += each

    return Draft("forensics", title, evidence, records, height, [draw], omitted)


# --- panel 5: crops --------------------------------------------------------------------------


def cited_crops(cited: Cited) -> list[tuple[list[str], InputRef, CropResult, list[InputRef]]]:
    """The crops cited by `observed` items (the PNG) and sun records (`result.crop`) that a
    recorded `irr.crop/1` output names, by the first item citing each: the items, the crop
    record, its result and the sun records read to find it (the panel draws the first
    MAX_CROPS)."""
    found: dict[str, tuple[list[str], InputRef, CropResult, list[InputRef]]] = {}
    records = cited.crop_records()
    for item in cited.items:
        key: tuple[str, str] | None = None
        via: list[InputRef] = []
        if item.kind == "observed":
            key = (item.file, item.file_sha256)
        elif item.file in cited.suns:
            crop = cited.suns[item.file].result.crop
            key, via = (crop.path, crop.sha256), [cited.refs[item.file]]
        if key is None or key not in records:
            continue
        ref, result = records[key]
        if result.crop.path not in found:
            found[result.crop.path] = ([], ref, result, [])
        ids, _, _, read = found[result.crop.path]
        ids += [] if item.id in ids else [item.id]
        read += [r for r in via if r not in read]
    return list(found.values())


def panel_crops(cited: Cited) -> Draft | None:
    found = cited_crops(cited)
    if not found:
        return None
    crops, omitted = found[:MAX_CROPS], max(0, len(found) - MAX_CROPS)
    run = cited.run
    loaded = []
    for ids, ref, result, _ in crops:
        source = open_picture(
            run, InputRef(path=result.source.path, sha256=result.source.sha256), ref.path
        )
        if source.image.size != (result.source.width, result.source.height):
            raise BadInputError(f"{result.source.path} is not the size {ref.path} records")
        crop = open_picture(
            run, InputRef(path=result.crop.path, sha256=result.crop.sha256), ref.path
        )
        loaded.append((ids, ref, result, source, crop))
    rows = math.ceil(len(loaded) / 2)
    each = CROP_SOURCE_BOX[1] + LINE * 3
    height = LINE * 2 + each * rows
    title = "Crops the agent looked at (where, not what)" + _more(omitted)
    records: list[InputRef] = []
    evidence: list[str] = []
    for ids, ref, _, read in crops:
        records += [r for r in (ref, *read) if r not in records]
        evidence += [i for i in ids if i not in evidence]

    def draw(sheet: Sheet, placed: Placed) -> None:
        for n, (ids, _, result, source, crop) in enumerate(loaded):
            row, column = divmod(n, 2)
            x = LEFT + column * 784
            y = LINE * 2 + row * each
            index, rect = placed.picture(sheet, source, "source", x, y, CROP_SOURCE_BOX)
            box = Rect(x=result.box.x, y=result.box.y, w=result.box.w, h=result.box.h)
            cx, cy, cw, ch = source_to_canvas(rect, source, box)
            label = f"{', '.join(ids)}: looked here"
            drawn = sheet.outline(*_local(sheet, cx, cy), cw, ch)
            placed.marks.append(
                Mark(kind="crop", picture=index, source=box, canvas=drawn, label=label)
            )
            placed.picture(sheet, crop, "crop", x + CROP_SOURCE_BOX[0] + 12, y, CROP_SOURCE_BOX)
            below = y + CROP_SOURCE_BOX[1] + 6
            placed.text(sheet, x, below, label, width=776)
            placed.text(
                sheet, x, below + LINE,
                f"{result.source.path} box {box.x},{box.y},{box.w},{box.h}"
                + (f" zoom {result.zoom}" if result.zoom else ""),
                width=776, muted=True,
            )  # fmt: skip

    return Draft("crops", title, evidence, records, height, [draw], omitted)


# --- the image and its record ----------------------------------------------------------------

# The panels after the subject panel, in drawing order (PANEL_ORDER).
BUILDERS = (
    panel_compared,
    panel_signature,
    panel_edit,
    panel_timeline,
    panel_forensics,
    panel_crops,
)


def spelled_first(run: RunDir, given: str) -> str:
    """How `--out` spells its first part inside the run: the part of `given` (with `.` and `..`
    collapsed lexically) right after the last prefix of it that resolves to the run directory,
    or "" when none does. Resolving gives an existing folder's own spelling where the file
    system ignores case (Windows: `REPORT/` resolves to `report/`), so the caller's spelling is
    read here. The prefix itself may be spelled in any way that leads to the run (case, drive,
    links, 8.3 short names, `../<run-id>/`), and links further down are read by the name the
    caller typed. It says nothing about where the path leads (`output_path` checks that)."""
    raw = Path(os.path.normpath(given))
    parts = raw.parts
    root = run.path.resolve()
    first = 1 if raw.is_absolute() else 0
    spelled = ""
    for i in range(first, len(parts)):
        prefix = Path(*parts[:i]) if raw.is_absolute() else run.path.joinpath(*parts[:i])
        if prefix.resolve() == root:
            spelled = parts[i]
    return spelled


def out_paths(run: RunDir, out: str | None) -> tuple[Path, Path]:
    """The record's path (`--out`, default `report/evidence.json`) and the picture's (same
    stem, `.jpg`). RunDir rules first; then RefusedError (exit 4) unless it lies under `report/`
    (spelled exactly so), has a `.json` name and its stem is not `verdict` or `report`, the
    names of the board's other outputs (`board.py verdict`, `report.py`)."""
    given = out or EVIDENCE_FILE
    path = run.output_path(given)
    rel = run.relative(path)
    parts = rel.split("/")
    if len(parts) < 2 or parts[0] != REPORT_DIR or spelled_first(run, given) != REPORT_DIR:
        raise RefusedError(
            f"--out must name a file under {REPORT_DIR}/: {ascii_text(given)[:120]}",
            hint=f"the evidence image is a board output; use {EVIDENCE_FILE}",
        )
    if path.suffix.casefold() != ".json" or path.stem.casefold() in RESERVED_STEMS:
        raise RefusedError(
            f"--out must name a .json record other than report/verdict.* and report/report.*, "
            f"not {ascii_text(rel)[:120]}",
            hint=f"use {EVIDENCE_FILE}; the picture is written next to it as .jpg",
        )
    return path, path.with_suffix(".jpg")


def render(drafts: Sequence[Draft]) -> tuple[Image.Image, list[Panel]]:
    sheets: list[Sheet] = []
    panels: list[Panel] = []
    top = GAP
    for number, draft in enumerate(drafts, start=1):
        sheet = Sheet(top, draft.height)
        placed = Placed()
        placed.text(sheet, LEFT, 0, f"{number}. {draft.title}")
        for step in draft.steps:
            step(sheet, placed)
        panels.append(
            Panel(
                kind=draft.kind,  # type: ignore[arg-type]
                evidence=draft.evidence,
                canvas=Rect(x=0, y=top, w=CANVAS_WIDTH, h=draft.height),
                pictures=placed.pictures,
                records=draft.records,
                marks=placed.marks,
                labels=placed.labels,
                untrusted=placed.untrusted,
                omitted=draft.omitted,
            )
        )
        sheets.append(sheet)
        top += draft.height + GAP
    return evidence_draw.stack(sheets, top), panels


def run_evidence(
    run: RunDir, out: str | None
) -> tuple[Envelope[EvidenceResult], Path, list[Panel]]:
    """Draw the evidence image and write it with its record. The `--out` rules, the current
    verdict and every file drawn are checked before anything is written."""
    record_path, image_path = out_paths(run, out)
    current = current_verdict(run)
    cited = collect(run, current)
    others = [d for d in (build(cited) for build in BUILDERS) if d is not None]
    # The subject panel comes first whenever anything is drawn (M6-16).
    first = panel_copy(cited, required=bool(others))
    drafts = ([first] if first is not None else []) + others
    if not drafts:
        raise IrrError(
            NOTHING,
            hint="cite a match or timeline record, a forensic method or a crop",
            code=ExitCode.CHECK_FAILED,
        )
    image, panels = render(drafts)
    data = evidence_draw.jpeg_bytes(image)
    image_rel = run.relative(image_path)
    refs: dict[str, InputRef] = {current.ref.path: current.ref}
    for panel in panels:
        for ref in [
            *panel.records,
            *(InputRef(path=p.path, sha256=p.sha256) for p in panel.pictures),
        ]:
            refs.setdefault(ref.path, ref)
    doc = Envelope[EvidenceResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[refs[p] for p in sorted(refs)],
        params={},
        result=EvidenceResult(
            image=InputRef(path=image_rel, sha256=sha256_bytes(data)),
            width=image.width,
            height=image.height,
            panels=panels,
        ),
    )
    # The checks `write_output` makes, before the picture is written (nothing left on refusal).
    outputs.ledger_file(run)
    run.check_replace(record_path, SCHEMA)
    run.check_replace(image_path, SCHEMA)
    run.check_rerun(record_path, doc)
    if image_rel in refs:
        raise RefusedError(f"refusing to write the picture over a file it draws: {image_rel}")
    try:
        image_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(image_path, data)
    except OSError as err:
        raise BadInputError(f"cannot write {image_rel}: {err.strerror or err}") from err
    try:
        run.write_output(record_path, doc)
    except BaseException:
        image_path.unlink(missing_ok=True)  # no picture without its record
        raise
    return doc, record_path, panels


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(doc: Envelope[EvidenceResult]) -> list[str]:
    lines = []
    for panel in doc.result.panels:
        ids = ", ".join(panel.evidence) or "no item"
        files = ", ".join(sorted({p.path for p in panel.pictures}))
        more = f", +{panel.omitted} more" if panel.omitted else ""
        lines.append(f"{panel.kind}: {ids}; {len(panel.marks)} mark(s){more}; {files}")
    lines.append(HINT)
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evidence.py",
        description=(
            "Draw the evidence image of a run from a current report/verdict.json, panels "
            "numbered in the order drawn: the subject first (next to its earliest cited copy "
            "when there is one), a fetched picture a cited crop was cut from next to the "
            "subject, the signature of a deciding C2PA tag (text from the intake record), the "
            "difference mask of cited edited rows, the cited timelines' copies on a date axis "
            "with the claimed times shaded (in each claim's own offset), the maps and top "
            "regions of cited forensic methods, and the crops cited by observed items and sun "
            "records. Writes report/evidence.jpg and its record report/evidence.json "
            "(irr.evidence/1)."
        ),
        epilog=(
            "Meaning: the image shows what the board cites; it is not evidence itself and is "
            "never cited. Labels come from the cited files and fixed words only. A mask says "
            "where two pictures differ, not which one was changed; a forensic region is a "
            "place to look, not a finding; a crop shows where the agent looked; a compared "
            "picture is what the agent compared, not proof that the two are one picture; a "
            "signature says who signed the manifest and what it declares, not that the picture "
            "shows what is claimed (the signer's names are recorded as untrusted text). "
            "Exit codes: 1 "
            "a missing or stale verdict (run board.py verdict first) or nothing drawable; 2 a "
            "drawn file missing or changed since the record that names it; 4 an --out outside "
            "report/, not .json, or on the verdict or another script's output."
        ),
    )
    add_run_arguments(parser, out_default=EVIDENCE_FILE)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    doc, path, _ = run_evidence(run, args.out)
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
