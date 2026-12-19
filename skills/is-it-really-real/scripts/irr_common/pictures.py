"""The pictures of a subject file for the scripts that measure its pixels (`aigen.py`, M4-04):
the subject image, or every keyframe intake extracted from a video subject.

The same rules as `forensics.py` (M4-01): the subject is a file the board lists; intake's record
of it must be in a recorded `irr.intake/1` output of this run; a video needs a recorded
`irr.keyframes/1` output that traces to the subject, with unchanged frames (exit 2 otherwise).
"""

from dataclasses import dataclass
from pathlib import Path

from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, read_envelope
from irr_common.hashing import sha256_file
from irr_common.intake_model import IntakeFile, IntakeResult, KeyframesResult
from irr_common.outputs import recorded_output, traces_to_subject
from irr_common.rundir import RunDir

INTAKE_PATH = "intake/intake.json"
INTAKE_SCHEMA = "irr.intake/1"
KEYFRAMES_SCHEMA = "irr.keyframes/1"


@dataclass(frozen=True)
class Picture:
    """One picture to measure: the subject image, or keyframe `keyframe` of a video."""

    ref: InputRef
    keyframe: int | None


def choose_subject(run: RunDir, file: str | None) -> InputRef:
    """The subject file named by `--file`, or the board's only subject file (exit 2 if several)."""
    from irr_common.board_model import media_subject
    from irr_common.board_store import load_board, subject_file

    if file is not None:
        return subject_file(run, file)
    files = media_subject(load_board(run), "this script").files
    if len(files) != 1:
        raise BadInputError(
            f"the board has {len(files)} subject files; name one with --file",
            hint="see `board.py show` for the subject files",
        )
    return subject_file(run, files[0].path)


def recorded(run: RunDir, rel: str, schema: str, hint: str) -> tuple[Path, InputRef]:
    """A recorded output of `schema` at run-relative `rel` (exit 2 otherwise)."""
    path = run.resolve_inside(rel)
    canonical = run.relative(path)
    if not path.is_file():
        raise BadInputError(f"{canonical} is missing", hint=hint)
    sha = sha256_file(path)
    if recorded_output(run, canonical, sha, schema) is None:
        raise BadInputError(f"{canonical} is not a recorded {schema} output of this run", hint=hint)
    return path, InputRef(path=canonical, sha256=sha)


def intake_record(run: RunDir, ref: InputRef, hint: str) -> tuple[IntakeFile, InputRef]:
    """Intake's record of the subject file `ref` and the intake envelope's reference (exit 2
    when the envelope is not a recorded output of this run or does not list `ref`)."""
    path, intake_ref = recorded(run, INTAKE_PATH, INTAKE_SCHEMA, hint)
    doc = read_envelope(path, IntakeResult)
    if doc.run_id != run.run_id:
        raise BadInputError(f"{INTAKE_PATH} is the output of another run", hint=hint)
    for record in doc.result.files:
        if record.path == ref.path and record.sha256 == ref.sha256:
            return record, intake_ref
    raise BadInputError(f"{INTAKE_PATH} does not list {ref.path} with its sha256", hint=hint)


def subject_pictures(
    run: RunDir, ref: InputRef, record: IntakeFile
) -> tuple[list[Picture], list[InputRef]]:
    """The pictures of the subject and the inputs they add (a video's keyframes record)."""
    if not record.media_type.startswith("video/"):
        return [Picture(ref, None)], []
    hint = "run intake.py without --no-keyframes: it extracts the keyframes of a video subject"
    if record.keyframes is None:
        raise BadInputError(f"{INTAKE_PATH} lists no keyframes of {ref.path}", hint=hint)
    kf_path, kf_ref = recorded(run, record.keyframes, KEYFRAMES_SCHEMA, hint)
    if not traces_to_subject(run, kf_ref.path, kf_ref.sha256, [ref]):
        raise BadInputError(f"{kf_ref.path} does not trace to {ref.path}", hint=hint)
    doc = read_envelope(kf_path, KeyframesResult)
    if not doc.result.frames:
        raise BadInputError(f"{kf_ref.path} lists no keyframes of {ref.path}", hint=hint)
    pictures: list[Picture] = []
    for index, frame in enumerate(doc.result.frames):
        frame_path = run.resolve_inside(frame.path)
        if not frame_path.is_file() or sha256_file(frame_path) != frame.sha256:
            raise BadInputError(f"keyframe {frame.path} is missing or changed", hint=hint)
        pictures.append(Picture(InputRef(path=frame.path, sha256=frame.sha256), index))
    return pictures, [kf_ref]
