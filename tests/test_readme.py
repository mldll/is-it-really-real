"""The README, its result pages and the texts of the installed skill (task M7-02).

1. `scripts/dev/readme_demo.py` regenerates the demo's transcript and evidence image from
   `e2e-0001`'s recordings, offline: the transcript equals the committed one after normalising
   run IDs, temporary paths and timestamps, the image byte for byte on Linux only (JPEG encoders
   differ across platforms), and the README's excerpt is part of the transcript;
2. every link in `README.md`, `docs/CASE-STUDIES.md` and `docs/LIMITATIONS.md` resolves to a file
   of the repository (and its heading) or to a URL that `docs/VALIDATION.md` or
   `docs/DATA-SOURCES.md` already lists; the README's "Results" links the four result pages;
3. those pages embed no picture of a subject (the README links the demo's evidence image instead
   of showing it, a choice of the maintainer of 2026-12-02); the only pictures are the README's
   status badges (`BADGES`, the maintainer's decision of 2026-12-13), each listed in
   `docs/DATA-SOURCES.md`; the pages name no account (`@handle`), and each case study links its
   review; that they name no private person otherwise is checked by review;
4. `docs/LIMITATIONS.md` names each limitation of the task spec with a link to the document that
   states it;
5. no text an agent or a person gets from the installed skill (`SKILL.md`, `references/`, the
   `report.md` of the `e2e` cases, the `--help` of every script and subcommand, and every string
   in the skill's code other than a docstring, which covers the messages scripts print) names a
   repository path (`docs/`, `tests/`, `scripts/dev/`) or a backlog ID (`B-<n>`) (B-263).

Passing says the pages' links and the skill's texts point at things a reader can open; it does
not say that the prose is true (the case studies are checked against `docs/VALIDATION.md` by
review).
"""

import argparse
import ast
import importlib
import re
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
import readme_demo
import run_case

from tests.conftest import REPO_ROOT, SCRIPTS_DIR, SKILL_DIR, requires_tool

README = REPO_ROOT / "README.md"
CASE_STUDIES = REPO_ROOT / "docs" / "CASE-STUDIES.md"
LIMITATIONS_MD = REPO_ROOT / "docs" / "LIMITATIONS.md"
PAGES = [README, CASE_STUDIES, LIMITATIONS_MD]
ASSETS = REPO_ROOT / "docs" / "assets" / "readme"
URL_SOURCES = [REPO_ROOT / "docs" / "VALIDATION.md", REPO_ROOT / "docs" / "DATA-SOURCES.md"]
LINK_RE = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(([^)\s]+)\)")
AUTOLINK_RE = re.compile(r"<(https?://[^>\s]+)>")
URL_RE = re.compile(r"https?://[^\s<>()|`\"'\]]+")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section(text: str, title: str) -> str:
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert match is not None, f"no section {title!r}"
    return match.group(1)


def _slug(heading: str) -> str:
    """GitHub's anchor of a heading: lower case, punctuation but `-` and `_` dropped, spaces
    as `-`."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    """The anchors of the headings of `path`, outside fenced code (a `# comment` is none)."""
    prose = re.sub(r"^```.*?^```", "", _text(path), flags=re.M | re.S)
    return {_slug(h) for h in re.findall(r"^#+ (.+)$", prose, re.M)}


def _links(markdown: str) -> list[str]:
    """Every link target outside code: inline links, images and autolinks."""
    prose = re.sub(r"^```.*?^```", "", markdown, flags=re.M | re.S)
    prose = re.sub(r"`[^`\n]*`", "", prose)
    return LINK_RE.findall(prose) + AUTOLINK_RE.findall(prose)


def _known_urls() -> set[str]:
    return {u.rstrip(".,;:") for p in URL_SOURCES for u in URL_RE.findall(_text(p))}


def link_problems(markdown: str, page: Path, urls: set[str]) -> list[str]:
    """The links of `markdown`, the text of `page`, that resolve to nothing; empty when all do."""
    problems: list[str] = []
    for target in _links(markdown):
        if target.startswith(("http://", "https://")):
            if target not in urls:
                problems.append(f"{target}: not listed in VALIDATION.md or DATA-SOURCES.md")
            continue
        path_part, _, anchor = target.partition("#")
        path = (page.parent / path_part).resolve() if path_part else page
        if not path.is_relative_to(REPO_ROOT) or not path.is_file():
            problems.append(f"{target}: no such file in the repository")
        elif anchor and path.suffix == ".md" and anchor not in _anchors(path):
            problems.append(f"{target}: no heading #{anchor} in {path.name}")
    return problems


# --- 1. The demo ------------------------------------------------------------------------------

# A run ID, a temporary folder, an ISO time stamp.
NORMALISE = [
    (re.compile(r"\b\d{8}T\d{6}Z-[0-9a-f]{8}\b"), "<run-id>"),
    (re.compile(r"(?:/tmp|/var/folders|[A-Za-z]:\\[^\s]*?Temp)[^\s'\"]*"), "<tmp>"),
    (re.compile(r"\b\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z"), "<time>"),
]


def normalise(text: str) -> str:
    for pattern, value in NORMALISE:
        text = pattern.sub(value, text)
    return text


@pytest.fixture(scope="module")
def demo() -> readme_demo.Demo:
    return readme_demo.replay()


@pytest.mark.slow
@requires_tool("exiftool")
def test_the_demo_transcript_is_the_committed_one(demo: readme_demo.Demo) -> None:
    committed = _text(ASSETS / readme_demo.TRANSCRIPT)
    assert normalise(demo.transcript) == normalise(committed), (
        "the demo changed: run `uv run python scripts/dev/readme_demo.py` and commit the files"
    )


@pytest.mark.slow
@requires_tool("exiftool")
@pytest.mark.skipif(sys.platform != "linux", reason="JPEG bytes differ across platforms")
def test_the_demo_image_is_the_committed_one_on_linux(demo: readme_demo.Demo) -> None:
    assert demo.image == (ASSETS / readme_demo.IMAGE).read_bytes()


@pytest.mark.slow
def test_the_demo_replays_offline_and_writes_both_files(
    tmp_path: Path, no_real_network: None
) -> None:
    assert readme_demo.main(["--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [readme_demo.TRANSCRIPT, readme_demo.IMAGE]
    )
    assert (tmp_path / readme_demo.IMAGE).read_bytes()[:3] == b"\xff\xd8\xff"
    transcript = _text(tmp_path / readme_demo.TRANSCRIPT)
    assert "verdict: OUT_OF_CONTEXT" in transcript
    assert "/report/answer.md\n**OUT_OF_CONTEXT** (confidence: medium)" in transcript
    assert not _holds_path(transcript, REPO_ROOT)


def _holds_path(text: str, path: str | Path) -> bool:
    """Whether `text` names `path` (in its own or `/` spelling) as a whole path, not followed by
    a name character. `/repo` inside `/report` is not the path `/repo` (a container's repository
    root, M7-06). It says the text names the path, not that a path it names is this machine's."""
    forms = {str(path), Path(path).as_posix(), str(path).replace("\\", "/")}
    # Not followed by a name character: `/repo/x`, `/repo:`, `(/repo)` match; `/report`, `/repos`,
    # `/repo-x` and `/repo.git` do not.
    return any(re.search(re.escape(f) + r"(?![\w-]|\.\w)", text) for f in forms)


def test_holds_path_reads_whole_paths_only() -> None:
    assert _holds_path("see /repo/report/x.json", "/repo")
    assert _holds_path("run: /repo", "/repo")
    assert _holds_path("cd /repo && ls", "/repo")
    assert not _holds_path("/repos/x", "/repo")
    assert not _holds_path("irr-runs/20260101T000000Z-0000000a/report/verdict.json", "/repo")
    assert _holds_path("(/repo)", "/repo")
    assert _holds_path("cd /repo;ls", "/repo")
    assert _holds_path("'/repo'", "/repo")
    assert not _holds_path("/repo-x/a", "/repo")
    assert not _holds_path("/repo.git", "/repo")
    windows = r"C:\Users\u\repo"
    assert _holds_path(r"C:\Users\u\repo\cases\x.json", windows)
    assert _holds_path("C:/Users/u/repo/cases/x.json", windows)
    assert _holds_path(r"`C:\Users\u\repo`", windows)
    assert not _holds_path(r"C:\Users\u\repository", windows)


def test_the_committed_transcript_holds_no_local_path() -> None:
    committed = _text(ASSETS / readme_demo.TRANSCRIPT)
    assert not _holds_path(committed, tempfile.gettempdir())
    assert not _holds_path(committed, REPO_ROOT)


def test_normalising_hides_run_ids_temporary_paths_and_times() -> None:
    one = "run: /tmp/abc/main/20260101T000000Z-0000000a at 2026-12-01T21:04:16Z"
    two = "run: /tmp/xyz/main/20261201T101010Z-1a2b3c4d at 2026-12-02T08:00:00Z"
    assert normalise(one) == normalise(two)
    assert normalise("verdict: OUT_OF_CONTEXT") != normalise("verdict: UNVERIFIED")


@pytest.mark.slow
def test_a_demo_that_no_longer_reaches_its_verdict_is_not_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def other(run: Path, scenario: run_case.Scenario, report: dict[str, object]) -> str:
        return "verdict: expected 'OUT_OF_CONTEXT', found 'UNVERIFIED'"

    monkeypatch.setattr(run_case, "check", other)
    assert readme_demo.main(["--out", str(tmp_path / "out")]) == 1
    assert not (tmp_path / "out").exists()


def test_the_readme_excerpt_is_part_of_the_committed_transcript() -> None:
    demo_section = _section(_text(README), "Demo")
    block = re.search(r"```text\n(.*?)```", demo_section, re.S)
    assert block is not None
    excerpt = [line for line in block.group(1).splitlines() if line]
    transcript = _text(ASSETS / readme_demo.TRANSCRIPT).splitlines()
    position = 0
    for line in excerpt:
        assert line in transcript[position:], f"not in the transcript (in order): {line}"
        position = transcript.index(line, position) + 1
    assert "uv run python scripts/dev/readme_demo.py" in demo_section


def test_the_assets_folder_holds_only_the_demo() -> None:
    assert sorted(p.name for p in ASSETS.iterdir()) == sorted(
        [readme_demo.TRANSCRIPT, readme_demo.IMAGE]
    )


def test_the_readme_links_the_demo_files_without_showing_the_image() -> None:
    demo_section = _section(_text(README), "Demo")
    links = _links(demo_section)
    assert f"docs/assets/readme/{readme_demo.TRANSCRIPT}" in links
    assert f"docs/assets/readme/{readme_demo.IMAGE}" in links


# --- 2. Links ---------------------------------------------------------------------------------


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_link_of_the_readme_and_its_result_pages_resolves(page: Path) -> None:
    assert len(_links(_text(page))) >= 8
    assert link_problems(_text(page), page, _known_urls()) == []


def test_the_readme_starts_with_the_quick_start() -> None:
    headings = re.findall(r"^## (.+)$", _text(README), re.M)
    assert headings[0] == "Quick start"
    for gone in ("Case studies", "Limitations", "Install"):
        assert gone not in headings
    quick = _section(_text(README), "Quick start")
    assert "npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real" in quick
    assert "scripts/doctor.py" in quick


def test_the_results_section_links_the_four_result_pages() -> None:
    links = _links(_section(_text(README), "Results"))
    for page in ("docs/BENCHMARK.md", "docs/VALIDATION.md", "docs/CASE-STUDIES.md",
                 "docs/LIMITATIONS.md"):  # fmt: skip
        assert page in links, page


@pytest.mark.parametrize(
    ("markdown", "problem"),
    [
        ("[a](docs/NO-SUCH.md)", "no such file"),
        ("[a](docs/VALIDATION.md#no-such-heading)", "no heading"),
        ("[a](https://example.com/unlisted)", "not listed"),
        ("<https://example.com/unlisted>", "not listed"),
        ("[a](../outside.md)", "no such file"),
        ("[a](#no-such-heading)", "no heading"),
    ],
)
def test_a_broken_link_is_caught(markdown: str, problem: str) -> None:
    found = link_problems(markdown, README, _known_urls())
    assert len(found) == 1, found
    assert problem in found[0], found


def test_a_link_in_code_is_not_a_link() -> None:
    assert link_problems("`[a](nowhere.md)`\n```\n[b](nowhere.md)\n```\n", README, set()) == []


# --- 3. No third-party media, no accounts, reviews linked -----------------------------------

CASE_STUDY_REVIEWS = [
    "https://maldita.es/desinfo/20261028/imagen-muestra-un-el-tren-descarrilado-en-toledo-el-28-de-octubre-de-2026/",
    "https://leadstories.com/hoax-alert/2026/02/fact-check-plane-fire-picture-after-cartel-leader-killing-is-ai-generated.html",
    "https://leadstories.com/hoax-alert/2026/05/fact-check-its-an-edited-image-of-trump-not-original-ap-news-photo-showing-how-he-really-looked.html",
    "https://politifact.com/article/2026/mar/02/these-videos-dont-show-us-strikes-in-iran-and-coun/",
]  # fmt: skip


# The only pictures a page may embed: the README's status badges, which show the repository's
# state (CI, latest release, licence) and never media of a subject (the maintainer, 2026-12-13).
BADGES = {
    "https://github.com/mldll/is-it-really-real/actions/workflows/ci.yml/badge.svg?branch=main",
    "https://img.shields.io/github/v/release/mldll/is-it-really-real",
    "https://img.shields.io/github/license/mldll/is-it-really-real",
}
IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]*)\)")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_the_pages_show_no_picture_but_the_status_badges(page: Path) -> None:
    text = _text(page)
    allowed = BADGES if page == README else set()
    assert [image for image in IMAGE_RE.findall(text) if image not in allowed] == []
    assert re.findall(r"<(?:img|video)\b", text) == []


def test_the_readme_shows_each_status_badge_listed_in_data_sources() -> None:
    assert set(IMAGE_RE.findall(_text(README))) == BADGES
    assert sorted(BADGES - _known_urls()) == []


def test_a_picture_that_is_no_badge_is_caught() -> None:
    page = "[![CI](https://example.com/photo.jpg)](https://example.com/)\n![a](docs/x.png)\n"
    images = IMAGE_RE.findall(page)
    assert images == ["https://example.com/photo.jpg", "docs/x.png"]
    assert [image for image in images if image not in BADGES] == images


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_the_pages_name_no_account(page: Path) -> None:
    prose = re.sub(r"https?://\S+", "", _text(page))
    assert re.findall(r"(?<![\w.])@[A-Za-z0-9_]{2,}", prose) == []


def test_each_case_study_links_its_review() -> None:
    studies = re.split(r"^## \d+\. ", _text(CASE_STUDIES), flags=re.M)[1:]
    assert len(studies) == 4
    known = _known_urls()
    for study, review in zip(studies, CASE_STUDY_REVIEWS, strict=True):
        assert f"]({review})" in study
        assert review in known
        assert re.search(r"\*\*Verdict:\*\* `[A-Z_]+`", _flat(study)), study[:60]


# --- 4. Limitations ---------------------------------------------------------------------------

# Each limitation of the task spec: words its bullet holds, and the document its link names.
LIMITATIONS = {
    "detectors never decide": ("Detectors never decide", "docs/EVIDENCE-RULES.md"),
    "keyless browser path": ("Google Lens usually shows a picture puzzle", "docs/VALIDATION.md"),
    "video renditions (B-254)": ("Another rendition of a video", "docs/VALIDATION.md"),
    "colour-shifted originals (B-240)": ("colour-shifted originals", "docs/VALIDATION.md"),
    "review sites that refuse fetches": ("refuse fetches", "docs/BENCHMARK.md#known-limits"),
    "rating denials in English only": ("English only", "docs/DATA-SOURCES.md#web-services-media"),
    "no geolocation step": ("No geolocation step", "docs/EVIDENCE-RULES.md#4-evidence-kinds"),
    "one skill version per run": ("One skill version per run", "docs/INSTALL.md#7-updates"),
    "platforms": ("Windows and Linux, not macOS", "docs/VALIDATION.md"),
    "a public benchmark of 12 items": ("12 held-out items", "docs/BENCHMARK.md"),
}


def _bullets(section: str) -> list[str]:
    return [_flat(b) for b in re.split(r"^- ", section, flags=re.M)[1:]]


@pytest.mark.parametrize("item", sorted(LIMITATIONS))
def test_the_limitations_name_each_item_with_a_link(item: str) -> None:
    words, target = LIMITATIONS[item]
    bullets = [b for b in _bullets(_text(LIMITATIONS_MD)) if words in b]
    assert len(bullets) == 1, (item, words)
    targets = [
        (LIMITATIONS_MD.parent / link).resolve().relative_to(REPO_ROOT).as_posix()
        + ("#" + link.partition("#")[2] if "#" in link else "")
        for link in _links(bullets[0])
    ]
    assert any(t.startswith(target) for t in targets), (item, target, targets)


# --- 5. What the installed skill shows names nothing outside it (B-263) ----------------------

OUTSIDE_RE = re.compile(r"(?<![\w./-])(?:docs|tests|scripts/dev)/|\bB-\d+\b")
E2E_CASES = sorted(p.parent for p in (REPO_ROOT / "cases").glob("e2e-*/case.json"))
SCRIPT_NAMES = sorted(p.stem for p in SCRIPTS_DIR.glob("*.py"))


def outside_references(text: str) -> list[str]:
    """The repository paths and backlog IDs `text` names, one per hit with its line."""
    return [
        f"{m.group(0)!r} in: {line.strip()[:160]}"
        for line in text.splitlines()
        for m in OUTSIDE_RE.finditer(line)
    ]


def helps(parser: argparse.ArgumentParser, name: str) -> Iterator[tuple[str, str]]:
    """The `--help` text of a parser and of every subcommand under it."""
    yield name, parser.format_help()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for sub, subparser in action.choices.items():
                yield from helps(subparser, f"{name} {sub}")


@pytest.mark.parametrize(
    "text",
    ["see docs/EVIDENCE-RULES.md", "(tests/test_x.py)", "`scripts/dev/run_case.py`",
     "heading (B-100):", "B-7 and more"],
)  # fmt: skip
def test_an_outside_reference_is_caught(text: str) -> None:
    assert outside_references(text) != []


@pytest.mark.parametrize(
    "text",
    ["references/evidence-for-agents.md", "https://open-meteo.com/en/docs/historical-weather-api",
     "pages/docs/a.txt", "search/browser/bing-person.html", "AB-12", "B-tree"],
)  # fmt: skip
def test_a_path_inside_the_skill_or_a_url_is_not_caught(text: str) -> None:
    assert outside_references(text) == []


@pytest.mark.parametrize(
    "path",
    [SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))],
    ids=lambda p: p.name,
)
def test_the_skill_documents_name_nothing_outside_the_skill(path: Path) -> None:
    assert outside_references(_text(path)) == []


@pytest.mark.parametrize("script", SCRIPT_NAMES)
def test_no_help_text_names_anything_outside_the_skill(
    script: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COLUMNS", "200")
    parser: argparse.ArgumentParser = importlib.import_module(script).build_parser()
    found = [f"{name}: {hit}" for name, text in helps(parser, f"{script}.py")
             for hit in outside_references(text)]  # fmt: skip
    assert found == []


def test_the_help_walk_reaches_subcommands() -> None:
    names = [name for name, _ in helps(importlib.import_module("board").build_parser(), "board.py")]
    assert {"board.py", "board.py evidence", "board.py evidence add", "board.py verdict"} <= set(
        names
    )


@pytest.mark.slow
@pytest.mark.parametrize("case", E2E_CASES, ids=[p.name for p in E2E_CASES])
def test_the_report_of_each_e2e_case_names_nothing_outside_the_skill(
    case: Path, tmp_path: Path, no_real_network: None
) -> None:
    outcomes = run_case.run_case(case, keep=tmp_path / "runs")
    assert [o.problem for o in outcomes] == [None] * len(outcomes)
    reports = sorted((tmp_path / "runs").glob("*/*/report/report.md"))
    assert len(reports) == len(outcomes)
    for report in reports:
        assert outside_references(_text(report)) == [], report


def test_the_report_texts_name_the_skills_own_reference() -> None:
    from irr_common import report_text

    assert "references/evidence-for-agents.md" in report_text.LIMITS
    assert outside_references(report_text.LIMITS) == []


def _code_strings(path: Path) -> list[tuple[int, str]]:
    """Every string constant of a module other than a docstring, with its line."""
    tree = ast.parse(_text(path))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in docstrings
    ]  # fmt: skip


CODE_FILES = sorted(SCRIPTS_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", CODE_FILES, ids=lambda p: p.relative_to(SCRIPTS_DIR).as_posix())
def test_no_string_the_skill_can_print_names_anything_outside_it(path: Path) -> None:
    """Messages, hints and help texts are strings in the code; docstrings and comments may keep
    their references (the task spec)."""
    found = [f"line {line}: {hit}" for line, text in _code_strings(path)
             for hit in outside_references(text)]  # fmt: skip
    assert found == []


def test_a_message_string_is_caught_and_a_docstring_is_not(tmp_path: Path) -> None:
    module = tmp_path / "probe.py"
    module.write_text(
        '"""See docs/EVIDENCE-RULES.md (B-1)."""\n'
        "def f() -> str:\n"
        '    """A docstring naming tests/x.py."""\n'
        '    return "check docs/dev/DEV-SETUP.md"\n',
        encoding="utf-8",
    )
    hits = [hit for _, text in _code_strings(module) for hit in outside_references(text)]
    assert len(hits) == 1
    assert "DEV-SETUP" in hits[0]


# --- 6. Who can contribute, with which permission (M7-13) --------------------------------------

CONTRIBUTING = REPO_ROOT / "CONTRIBUTING.md"
ROLES = {
    "Outside contributors": "Read",
    "Helpers": "Triage",
    "Contributors (collaborators)": "Write",
    "The maintainer": "Admin",
}


@pytest.mark.parametrize("role", sorted(ROLES))
def test_contributing_names_each_role_with_its_permission(role: str) -> None:
    rows = [line for line in _text(CONTRIBUTING).splitlines() if line.startswith(f"| {role} |")]
    assert len(rows) == 1, role
    cells = [cell.strip() for cell in rows[0].strip("|").split("|")]
    assert cells[1] == ROLES[role], cells
    assert cells[2], f"{role}: what they do"
