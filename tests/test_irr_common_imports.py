"""irr_common imports only the stdlib, pydantic, httpx, tldextract, numpy, Pillow and c2pa.

M0-03 acceptance criterion 10 (stdlib + pydantic); httpx added by M0-04 for `irr_common.http`,
which also imports httpcore directly since M3-02 (address pinning);
tldextract added by M1-02 for registrable domains, in `irr_common.origin` only; numpy and Pillow
added by M2-01 for pixel work, in `irr_common.perceptual` and `irr_common.media` only, and
Pillow in `irr_common.metadata` (M2-02); c2pa-python added by M2-03, in `irr_common.c2pa_read`
only. The result models in `irr_common.intake_model` import pydantic and the pydantic-only
modules `envelope` and `untrusted` (M2-01 criterion 9, M2-02), so the board can load them
through gate predicates without Pillow. The JPEG fingerprint parser `irr_common.jpegfp` (M2-04)
imports the standard library and the intake models only. Playwright added by M3-15, in
`irr_common.browser` only (ADR-0019 section 3). OpenCV, numpy and Pillow in `irr_common.forensics`
(M4-01), whose models `irr_common.forensics_model` import pydantic only. The weather and sun
models `irr_common.context_model` (M5-01, M5-02) import pydantic only and `irr_common.sun`
(M5-02) the standard library only; `irr_common.openmeteo` imports the
HTTP client and is loaded by `context.py` only, never by the board. The crop model
`irr_common.crop_model` (M6-07) and the text comparison model `irr_common.textmatch_model`
(M9-06) import pydantic only. pypdfium2 added by M11-02, in `irr_common.pdf_text` only, whose
child process alone loads it.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

IRR_COMMON = Path(__file__).resolve().parent.parent / "skills/is-it-really-real/scripts/irr_common"
ALLOWED_THIRD_PARTY = {"pydantic", "pydantic_core", "httpx"}
ALLOWED_IN_MODULE = {  # keyed by path below irr_common
    "origin.py": {"tldextract"},
    "perceptual.py": {"numpy", "PIL"},
    "media.py": {"PIL"},
    "metadata.py": {"PIL"},
    "c2pa_read.py": {"c2pa"},
    "http.py": {"httpcore"},
    "align.py": {"cv2", "numpy"},  # match.py only; board.py never loads it
    "forensics.py": {"cv2", "numpy", "PIL"},  # forensics.py only; board.py never loads it
    "watermark.py": {"cv2", "numpy"},  # aigen.py only; board.py never loads it
    "browser.py": {"playwright"},  # browsersearch.py only, imported inside launch (M3-15)
    "pdf_text.py": {"pypdfium2"},  # fetch.py only, imported in its child process (M11-02)
    "evidence_draw.py": {"PIL"},  # evidence.py only; board.py never loads it (M6-03)
}
PYDANTIC_ONLY = (
    "intake_model.py",
    "untrusted.py",
    "match_model.py",
    "firstseen_model.py",
    "forensics_model.py",
    "context_model.py",
    "crop_model.py",
    "evidence_model.py",
    "textmatch_model.py",
)
STDLIB_ONLY = ("jpegfp.py", "sun.py")  # besides irr_common itself (its models)


def top_level_imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize(
    "module", sorted(IRR_COMMON.rglob("*.py")), ids=lambda p: p.relative_to(IRR_COMMON).as_posix()
)
def test_irr_common_imports_only_allowed_packages(module: Path) -> None:
    allowed = set(sys.stdlib_module_names) | ALLOWED_THIRD_PARTY | {"irr_common"}
    allowed |= ALLOWED_IN_MODULE.get(module.relative_to(IRR_COMMON).as_posix(), set())
    assert top_level_imports(module) - allowed == set()


@pytest.mark.parametrize("name", PYDANTIC_ONLY)
def test_result_models_import_only_pydantic(name: str) -> None:
    allowed = set(sys.stdlib_module_names) | {"pydantic", "irr_common"}
    assert top_level_imports(IRR_COMMON / name) - allowed == set()


@pytest.mark.parametrize("name", STDLIB_ONLY)
def test_byte_parsers_import_only_the_standard_library(name: str) -> None:
    allowed = set(sys.stdlib_module_names) | {"irr_common"}
    assert top_level_imports(IRR_COMMON / name) - allowed == set()


def test_result_models_load_without_pillow_or_numpy() -> None:
    code = (
        "import sys; import irr_common.intake_model, irr_common.untrusted; "
        "print(sorted(m for m in ('PIL', 'numpy') if m in sys.modules))"
    )
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-c", code],
        cwd=IRR_COMMON.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == "[]"
