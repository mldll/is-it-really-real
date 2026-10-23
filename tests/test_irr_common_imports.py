"""irr_common imports only the standard library and pydantic (M0-03 acceptance criterion 10)."""

import ast
import sys
from pathlib import Path

import pytest

IRR_COMMON = Path(__file__).resolve().parent.parent / "skills/is-it-really-real/scripts/irr_common"
ALLOWED_THIRD_PARTY = {"pydantic", "pydantic_core"}


def top_level_imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize("module", sorted(IRR_COMMON.glob("*.py")), ids=lambda p: p.name)
def test_irr_common_imports_only_stdlib_and_pydantic(module: Path) -> None:
    allowed = set(sys.stdlib_module_names) | ALLOWED_THIRD_PARTY | {"irr_common"}
    assert top_level_imports(module) - allowed == set()
