"""Tests for irr_common.rundir (M0-03 acceptance criteria 5, 6 and 7)."""

import hashlib
import os
import re
import stat
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import crop
import pytest
from irr_common import board_evidence, envelope, outputs
from irr_common.cli import BadInputError, ExitCode, RefusedError
from irr_common.rundir import RUN_ID_RE, PathOutsideRunError, RunDir

FIXED_NOW = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)


def _can_create_symlinks() -> bool:
    """Probe the capability: Windows allows symlinks only with Developer Mode or admin rights."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            (Path(tmp) / "link").symlink_to(Path(tmp) / "target")
        except OSError:
            return False
    return True


needs_symlinks = pytest.mark.skipif(
    not _can_create_symlinks(),
    reason="cannot create symlinks here (on Windows: needs Developer Mode or admin rights)",
)
windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="directory junctions exist only on Windows"
)


def make_junction(link: Path, target: Path) -> None:
    """Create a Windows directory junction `link` -> `target` (no special rights needed)."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        raise OSError("directory junctions exist only on Windows")


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> datetime:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)
    return FIXED_NOW


@pytest.fixture
def subject(tmp_path: Path) -> Path:
    path = tmp_path / "src" / "subject.jpg"
    path.parent.mkdir()
    path.write_bytes(b"fake jpeg bytes")
    return path


@pytest.fixture
def run(tmp_path: Path, subject: Path, fixed_clock: datetime) -> RunDir:
    return RunDir.create(tmp_path / "irr-runs", subject)


def test_create_derives_run_id_from_clock_and_subject_hash(
    tmp_path: Path, subject: Path, fixed_clock: datetime
) -> None:
    run = RunDir.create(tmp_path / "irr-runs", subject)
    digest = hashlib.sha256(b"fake jpeg bytes").hexdigest()
    assert run.run_id == f"20260304T050607Z-{digest[:8]}"
    assert re.fullmatch(RUN_ID_RE, run.run_id)
    assert run.path == (tmp_path / "irr-runs" / run.run_id).resolve()
    assert run.path.is_dir()


def test_create_twice_with_same_id_is_rejected(
    tmp_path: Path, subject: Path, fixed_clock: datetime
) -> None:
    RunDir.create(tmp_path / "irr-runs", subject)
    with pytest.raises(BadInputError, match="already exists") as info:
        RunDir.create(tmp_path / "irr-runs", subject)
    assert info.value.code == ExitCode.BAD_INPUT


def test_create_with_explicit_run_id(tmp_path: Path, subject: Path) -> None:
    run = RunDir.create(tmp_path, subject, run_id="20200101T000000Z-deadbeef")
    assert run.run_id == "20200101T000000Z-deadbeef"
    with pytest.raises(BadInputError, match="run ID"):
        RunDir.create(tmp_path, subject, run_id="../escape")


def test_create_requires_existing_subject_file(tmp_path: Path) -> None:
    with pytest.raises(BadInputError, match="subject"):
        RunDir.create(tmp_path, tmp_path / "missing.jpg")
    with pytest.raises(BadInputError, match="subject"):
        RunDir.create(tmp_path, tmp_path)


def test_open_existing_run(run: RunDir) -> None:
    reopened = RunDir.open(run.path)
    assert reopened.run_id == run.run_id
    assert reopened.path == run.path


def test_open_rejects_missing_or_badly_named_directory(tmp_path: Path) -> None:
    with pytest.raises(BadInputError, match="does not exist"):
        RunDir.open(tmp_path / "20260101T000000Z-00000000")
    bad = tmp_path / "not-a-run"
    bad.mkdir()
    with pytest.raises(BadInputError, match="run ID"):
        RunDir.open(bad)


def test_subdir_created_on_demand(run: RunDir) -> None:
    path = run.subdir("intake")
    assert path == run.path / "intake"
    assert path.is_dir()
    assert run.subdir("intake") == path


@pytest.mark.parametrize("name", ["..", ".", "", "a/b", "/abs", "a\\b", ".hidden"])
def test_subdir_rejects_unsafe_names(run: RunDir, name: str) -> None:
    with pytest.raises(BadInputError):
        run.subdir(name)


def test_resolve_inside_accepts_nested_relative_paths(run: RunDir) -> None:
    assert run.resolve_inside("search/candidates/a.jpg") == run.path / "search/candidates/a.jpg"
    assert run.resolve_inside(Path("match") / "x" / ".." / "y") == run.path / "match" / "y"
    assert run.resolve_inside(run.path / "report" / "r.md") == run.path / "report" / "r.md"
    assert run.resolve_inside(".") == run.path


@pytest.mark.parametrize("bad", ["..", "../other", "a/../../x", "input/../../.."])
def test_resolve_inside_rejects_dotdot_escapes(run: RunDir, bad: str) -> None:
    with pytest.raises(PathOutsideRunError) as info:
        run.resolve_inside(bad)
    assert info.value.code == ExitCode.REFUSED
    assert int(info.value.code) == 4


def test_resolve_inside_rejects_absolute_paths_outside(run: RunDir, tmp_path: Path) -> None:
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside(tmp_path / "elsewhere.json")
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside("/etc/passwd")
    # A sibling whose name merely starts with the run ID is still outside.
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside(run.path.parent / (run.run_id + "-evil") / "x")


@needs_symlinks
def test_resolve_inside_rejects_symlink_pointing_outside(run: RunDir, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (run.path / "link").symlink_to(outside, target_is_directory=True)
    (run.path / "filelink").symlink_to(outside / "f.txt")
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside("link/secret.txt")
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside("filelink")
    with pytest.raises(PathOutsideRunError):
        run.subdir("link")


@needs_symlinks
def test_resolve_inside_accepts_symlink_staying_inside(run: RunDir) -> None:
    target = run.subdir("intake")
    (run.path / "alias").symlink_to(target, target_is_directory=True)
    assert run.resolve_inside("alias/x.json") == target / "x.json"


def test_relative_is_posix_and_guarded(run: RunDir, tmp_path: Path) -> None:
    assert run.relative(run.path / "search" / "candidates" / "a.jpg") == "search/candidates/a.jpg"
    with pytest.raises(PathOutsideRunError):
        run.relative(tmp_path / "x")


def test_copy_input_stores_read_only_copy(run: RunDir, subject: Path) -> None:
    ref = run.copy_input(subject)
    stored = run.path / "input" / "subject.jpg"
    assert ref.path == "input/subject.jpg"
    assert ref.sha256 == hashlib.sha256(b"fake jpeg bytes").hexdigest()
    assert stored.read_bytes() == b"fake jpeg bytes"
    mode = stat.S_IMODE(stored.stat().st_mode)
    assert mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) == 0
    geteuid = getattr(os, "geteuid", None)  # POSIX only; Windows has no superuser bypass here
    if geteuid is None or geteuid() != 0:  # root ignores permission bits
        with pytest.raises(PermissionError):
            stored.write_bytes(b"tamper")


def test_copy_input_same_file_twice_is_idempotent(run: RunDir, subject: Path) -> None:
    first = run.copy_input(subject)
    second = run.copy_input(subject)
    assert first == second
    assert sorted(p.name for p in (run.path / "input").iterdir()) == ["subject.jpg"]


def test_copy_input_does_not_overwrite_different_file(
    run: RunDir, subject: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other" / "subject.jpg"
    other.parent.mkdir()
    other.write_bytes(b"different content")
    first = run.copy_input(subject)
    second = run.copy_input(other)
    assert first.path == "input/subject.jpg"
    assert second.path == "input/subject-2.jpg"
    assert (run.path / "input" / "subject.jpg").read_bytes() == b"fake jpeg bytes"
    assert (run.path / "input" / "subject-2.jpg").read_bytes() == b"different content"
    assert second.sha256 == hashlib.sha256(b"different content").hexdigest()


def test_copy_input_rejects_missing_source(run: RunDir, tmp_path: Path) -> None:
    with pytest.raises(BadInputError):
        run.copy_input(tmp_path / "nope.jpg")


@needs_symlinks
def test_copy_input_refuses_symlink_in_input(run: RunDir, subject: Path) -> None:
    input_dir = run.subdir("input")
    (input_dir / "subject.jpg").symlink_to(run.path / "report.md")
    with pytest.raises(PathOutsideRunError, match="symlink"):
        run.copy_input(subject)
    assert not (run.path / "report.md").exists()


@needs_symlinks
def test_copy_input_refuses_input_dir_symlinked_elsewhere_in_run(
    run: RunDir, subject: Path
) -> None:
    (run.path / "input").symlink_to(run.subdir("report"), target_is_directory=True)
    with pytest.raises(PathOutsideRunError, match="input"):
        run.copy_input(subject)
    assert list((run.path / "report").iterdir()) == []


def test_copy_input_failure_leaves_no_partial_file(
    run: RunDir, subject: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    def failing_copy(fsrc: object, fdst: object, length: int = 0) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copyfileobj", failing_copy)
    with pytest.raises(OSError, match="disk full"):
        run.copy_input(subject)
    assert list((run.path / "input").iterdir()) == []


def test_resolve_inside_nul_byte_is_bad_input(run: RunDir) -> None:
    with pytest.raises(BadInputError, match="NUL"):
        run.resolve_inside("nul\0byte")


def test_resolve_inside_nul_byte_is_bad_input_when_resolve_does_not_raise(
    run: RunDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Some Python versions on Windows resolve a path with a NUL byte without raising; the guard
    # must not depend on that (found on a local Windows run, M0-09).
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: self)
    with pytest.raises(BadInputError, match="NUL"):
        run.resolve_inside("nul\0byte")
    with pytest.raises(BadInputError, match="NUL"):
        run.resolve_inside(Path("sub") / "a\0b")


@needs_symlinks
def test_resolve_inside_symlink_loop_is_not_an_internal_error(run: RunDir) -> None:
    (run.path / "loop").symlink_to(run.path / "loop")
    # Python 3.11/3.12 raise on loops (mapped to BadInputError); 3.13+ resolves them silently.
    try:
        resolved = run.resolve_inside("loop/x")
    except BadInputError as err:
        assert "cannot resolve" in err.message  # noqa: PT017
    else:
        assert resolved.is_relative_to(run.path)


# --- M0-09 AC8: directory junctions on Windows behave like symlinks for the guard -------------


@windows_only
def test_resolve_inside_rejects_junction_pointing_outside(run: RunDir, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    make_junction(run.path / "link", outside)
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside("link/secret.txt")
    with pytest.raises(PathOutsideRunError):
        run.subdir("link")


@windows_only
def test_resolve_inside_accepts_junction_staying_inside(run: RunDir) -> None:
    target = run.subdir("intake")
    make_junction(run.path / "alias", target)
    assert run.resolve_inside("alias/x.json") == target / "x.json"


@windows_only
def test_copy_input_refuses_input_dir_junctioned_elsewhere_in_run(
    run: RunDir, subject: Path
) -> None:
    make_junction(run.path / "input", run.subdir("report"))
    with pytest.raises(PathOutsideRunError, match="input"):
        run.copy_input(subject)
    assert list((run.path / "report").iterdir()) == []


def test_output_path_refuses_input_and_creates_nothing(run: RunDir, tmp_path: Path) -> None:
    """Backlog B-001: outputs never go under input/ (any case) or outside the run."""
    out = run.output_path("report/sub/verdict.json")
    assert out == run.path / "report" / "sub" / "verdict.json"
    assert not out.parent.exists()
    assert not out.exists()
    for refused in ("input/new.json", "INPUT/x/new.json", "./input/new.json"):
        with pytest.raises(RefusedError):
            run.output_path(refused)
    assert not (run.path / "input" / "new.json").exists()
    with pytest.raises(PathOutsideRunError):
        run.output_path(tmp_path / "elsewhere.json")
    run.subdir("report")
    for bad in (".", "report"):
        with pytest.raises(BadInputError):
            run.output_path(bad)


# --- Windows extended-length paths (M4-06: an intermittent exit 4 on a video's keyframe maps) ---

EXTENDED = "\\\\?\\"  # the four characters of a Windows extended-length prefix


@pytest.mark.parametrize(
    ("raw", "plain"),
    [
        (r"\\?\C:\runs\x\maps\a.png", r"C:\runs\x\maps\a.png"),
        (r"\\?\UNC\server\share\runs\a.png", r"\\server\share\runs\a.png"),
        (r"C:\runs\x\a.png", r"C:\runs\x\a.png"),
        ("/work/irr-runs/x/a.png", "/work/irr-runs/x/a.png"),
    ],
)
def test_extended_length_prefix_is_removed(raw: str, plain: str) -> None:
    from irr_common.rundir import without_extended_prefix

    assert without_extended_prefix(raw) == plain


def test_resolve_inside_accepts_a_path_resolved_with_the_extended_prefix(
    run: RunDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    r"""On Python 3.14 on Windows, `Path.resolve()` of a path whose folder another process is
    creating at that moment can come back as `\\?\C:\...`; that path is still inside the run
    (M4-06, the Runway video's `forensics` exit 4)."""
    real_resolve = Path.resolve

    def prefixed(self: Path, strict: bool = False) -> Path:
        resolved = real_resolve(self, strict=strict)
        if resolved.name == "a.png":
            return type(resolved)(EXTENDED + str(resolved))
        return resolved

    monkeypatch.setattr(Path, "resolve", prefixed)
    got = run.resolve_inside("forensics/maps/abcd1234/a.png")
    assert got == run.path / "forensics" / "maps" / "abcd1234" / "a.png"


def test_resolve_inside_still_refuses_a_prefixed_path_outside(
    run: RunDir, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = (tmp_path / "elsewhere" / "a.png").resolve()
    real_resolve = Path.resolve

    def prefixed(self: Path, strict: bool = False) -> Path:
        resolved = real_resolve(self, strict=strict)
        return type(resolved)(EXTENDED + str(outside)) if resolved.name == "a.png" else resolved

    monkeypatch.setattr(Path, "resolve", prefixed)
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside("forensics/a.png")


@windows_only
def test_a_prefixed_path_with_a_trailing_dot_cannot_pass_a_junction_outside(
    run: RunDir, tmp_path: Path
) -> None:
    r"""Under the extended-length prefix a trailing dot is literal; without it Windows drops the
    dot. So `<run>\link.\x` must not be checked as the prefix-free path, or a junction `link`
    pointing outside the run lets a read or write escape (review of the M4-06 fix)."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside", "utf-8")
    make_junction(run.path / "link", outside)
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside(EXTENDED + str(run.path / "link") + r".\secret.txt")
    with pytest.raises((PathOutsideRunError, BadInputError)):
        run.output_path(EXTENDED + str(run.path / "link") + r".\new.json")
    assert not (outside / "new.json").exists()


@windows_only
@pytest.mark.parametrize("folder", ["input", ".irr"])
def test_a_prefixed_path_with_a_trailing_dot_cannot_reach_a_refused_folder(
    run: RunDir, folder: str
) -> None:
    r"""`\\?\<run>\input.\x.json` names `input.` literally, which Windows opens as `input`:
    `output_path` must refuse it like `input/x.json`."""
    with pytest.raises((RefusedError, BadInputError)):
        run.output_path(EXTENDED + str(run.path / folder) + r".\x.json")


@windows_only
def test_a_prefix_from_resolve_is_kept_when_the_plain_path_names_another_file(
    run: RunDir, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    r"""The race case combined with a trailing-dot name: for the plain input `link./x.json`,
    `resolve()` returns `\\?\<run>\link.\x.json`. Without the prefix that string reads as inside
    the run, but Windows would open `<run>\link\x.json` through the junction outside; the prefix
    is kept (`os.path.abspath` changes the plain form) and the path refused."""
    outside = tmp_path / "outside"
    outside.mkdir()
    make_junction(run.path / "link", outside)
    real_resolve = Path.resolve

    def prefixed(self: Path, strict: bool = False) -> Path:
        if self.name == "x.json":
            return type(self)(EXTENDED + str(run.path) + r"\link.\x.json")
        return real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", prefixed)
    with pytest.raises(PathOutsideRunError):
        run.resolve_inside("link./x.json")


# --- spelled_first: the typed first part of an --out inside the run (B-227, M7-03) -----------


@pytest.mark.parametrize(
    ("given", "spelled"),
    [("report/e.json", "report"), ("REPORT/e.json", "REPORT"), ("./report/x/../e.json", "report"),
     ("../{run}/Report/e.json", "Report"), ("{abs}/report/e.json", "report"), ("e.json", "e.json"),
     ("/c/no-such-run/report/e.json", ""), ("../elsewhere/report/e.json", "..")],
)  # fmt: skip
def test_spelled_first_reads_the_typed_name(run: RunDir, given: str, spelled: str) -> None:
    text = given.format(run=run.path.name, abs=run.path.as_posix())
    assert run.spelled_first(text) == spelled


@needs_symlinks
def test_spelled_first_reads_a_link_by_its_typed_name(run: RunDir) -> None:
    """`REPORT` leading to `report/` (what Windows does by ignoring case) is read as typed. On a
    file system that ignores case, `REPORT` already leads there and no link is made."""
    (run.path / "report").mkdir()
    if not (run.path / "REPORT").exists():
        (run.path / "REPORT").symlink_to(run.path / "report", target_is_directory=True)
    assert run.spelled_first("REPORT/e.json") == "REPORT"


@needs_symlinks
def test_spelled_first_survives_a_link_loop(run: RunDir) -> None:
    """A prefix that cannot be resolved (a loop) is not the run; nothing is raised."""
    (run.path / "loop").symlink_to(run.path / "loop", target_is_directory=True)
    assert run.spelled_first("loop/x/e.json") == "loop"


# --- M11-06: a junction inside the run is a link to every reader of run files -------------------


def assert_a_link_everywhere(run: RunDir) -> None:
    """`pages/x.json` lies behind the junction `pages`: neither a cited file, nor an envelope,
    nor a picture to crop may be reached through it."""
    with pytest.raises(BadInputError, match="link"):
        board_evidence.resolve_cited_file(run, "pages/x.json")
    assert outputs._read_envelope_bytes(run, "pages/x.json") is None
    assert crop._through_link(run, "pages/x.json")


@windows_only
def test_a_junction_inside_the_run_is_found(run: RunDir) -> None:
    target = run.subdir("search")
    (target / "x.json").write_bytes(b"{}")
    make_junction(run.path / "pages", target)
    assert_a_link_everywhere(run)


def test_what_windows_calls_a_junction_is_refused(
    run: RunDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same on every platform: only the answer of `os.path.isjunction` stands in."""
    (run.subdir("pages") / "x.json").write_bytes(b"{}")
    assert board_evidence.resolve_cited_file(run, "pages/x.json")[1] == "pages/x.json"
    assert outputs._read_envelope_bytes(run, "pages/x.json") == b"{}"
    assert not crop._through_link(run, "pages/x.json")
    monkeypatch.setattr(os.path, "isjunction", lambda path: Path(path).name == "pages")
    assert_a_link_everywhere(run)
