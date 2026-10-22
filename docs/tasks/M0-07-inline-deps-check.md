# M0-07: Inline-dependency consistency check

- Status: ready
- Tags: none
- Depends on: M0-06
- Read first: `docs/SCRIPT-CONTRACT.md` (PEP 723 header)

## Goal

Scripts run with `uv run` on users' machines use only their PEP 723 headers, while development
uses `pyproject.toml`. A check prevents the two from drifting, so a script never fails for users
with a missing import that tests did not catch.

## Deliverables

- `scripts/dev/check_inline_deps.py` (already wired into `scripts/dev/verify.sh` when present)
- `tests/test_check_inline_deps.py`
- Add `"scripts/dev"` to `[tool.mypy].files` in `pyproject.toml`

## Interface

```
uv run python scripts/dev/check_inline_deps.py [--scripts-dir DIR] [--pyproject FILE]
```

Exit 0 when consistent; exit 1 with one line per problem otherwise.

Checks for every `*.py` directly in the skill's `scripts/` directory:

1. A PEP 723 `script` block exists (parse with the reference regex from PEP 723 and `tomllib`).
2. `requires-python` is exactly `>=3.11`.
3. Every third-party top-level import used by the script **and by the `irr_common` modules it
   imports, transitively** (found with `ast`, ignoring `sys.stdlib_module_names` and `irr_common`
   itself) maps to a dependency listed in the header. Import-to-distribution mapping:
   `PIL`→`pillow`, `cv2`→`opencv-python-headless`, `yaml`→`pyyaml`, `imagehash`→`imagehash`,
   `c2pa`→`c2pa-python`; otherwise the import name with `_` → `-`. Keep the mapping in one dict.
4. Every dependency in the header is listed in `pyproject.toml` `[project].dependencies`
   (names compared after PEP 503 normalisation).

## Acceptance criteria

1. A consistent temporary scripts directory passes (exit 0).
2. Each of these produces exit 1 and a message naming the script and the problem: missing header;
   wrong `requires-python`; import of `numpy` without `numpy` in the header; `irr_common` module
   importing `httpx` that the script's header lacks; header dependency absent from `pyproject.toml`.
3. The real repository passes after this task.
4. Runs in under 2 seconds on the repository.

## Out of scope

Version-range compatibility between header and lock file.

## Decisions

## Outcome

## Follow-ups
