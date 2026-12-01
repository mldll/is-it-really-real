# M7-03: Installation via `npx skills add` and the installed-folder contract

- Status: done
- Tags: none
- Depends on: M7-00 (ADR-0033 section 5)
- Read first: `docs/decisions/0033-benchmark-and-release.md` (section 5), `docs/decisions/0001-agent-skill-packaging.md`,
  `skills/is-it-really-real/SKILL.md` (frontmatter and the `${CLAUDE_SKILL_DIR}` paragraph), `docs/DATA-SOURCES.md`
  ("Installation tooling"), the `skills` CLI docs (`github.com/vercel-labs/skills`: `docs/commands.md`,
  `docs/agents.md`, `docs/creating-skills.md`, `docs/troubleshooting.md`), the Agent Skills specification
  (`agentskills.io/specification`; the host did not resolve from the cloud session on 2026-11-30, so read its
  source in the `agentskills/agentskills` GitHub repository)

## Goal

A person installs the skill into their agent with one documented command and gets a folder that works wherever the
agent keeps skills. The repository's development skills stay out of that install. Paths typed in Git Bash on Windows
give the same exit code as on Linux (B-227), because the installed skill is used from many shells.

## Deliverables

- `.claude/skills/*/SKILL.md` (the five development skills): `metadata:` with `internal: true` in the frontmatter.
- `docs/INSTALL.md`, covering:
  - the prerequisites (`uv`, exiftool, ffmpeg, a Chromium-based browser, Node.js for the CLI) with install commands
    per OS;
  - `npx skills add mldll/is-it-really-real --skill is-it-really-real`, its `-g`, `-a <agent>` and `@v0.1.0`
    forms, and that the CLI symlinks by default and copies with `--copy`;
  - a table of the agents that M7-06 checks (Claude Code, Codex, Gemini CLI at least), with their project and global
    folders from the CLI's agent table, read 2026-11-30;
  - manual install by copying `skills/is-it-really-real/`;
  - how agents other than Claude Code resolve `${CLAUDE_SKILL_DIR}`;
  - running `doctor.py` after install;
  - updates (`npx skills check`, `update`) and that runs do not span an update (ADR-0031 section 1);
  - removal;
  - the CLI's anonymous telemetry and `DISABLE_TELEMETRY=1`.
- `docs/DATA-SOURCES.md`: an "Installation tooling" row for the `skills` CLI (not called by any script; Node.js
  22.20 or later; telemetry; the version checked).
- `tests/test_skill_package.py`: the installed-folder contract (criteria 1-4).
- B-227: one shared helper in `irr_common` for the caller's spelling of a path's first part inside the run (from
  `evidence.py`'s `spelled_first`), used by `report.py --out` and `evidence.py`. MSYS mappings (`/tmp/...`,
  `/c/...`) are either refused with the same exit code on every platform or mapped; the implementer chooses, and
  the choice goes under "Decisions" and in `references/evidence-for-agents.md`.
- `skills/is-it-really-real/SKILL.md`: the frontmatter is checked against the specification. The
  `${CLAUDE_SKILL_DIR}` paragraph is reworded only if criterion 3 shows a gap.

## Interface

No new CLI in the skill. `tests/test_skill_package.py` copies `skills/is-it-really-real/` into a temporary
directory, such as `<tmp>/.agents/skills/is-it-really-real/`, from a temporary working directory outside the
repository, and with a symlinked variant where the platform allows it.

## Acceptance criteria

1. The skill's frontmatter meets the specification:
   - `name` matches the folder name and the specification's pattern and length;
   - `description` and `compatibility` are within the specification's lengths;
   - only fields the specification lists are present.

   The development skills carry `metadata.internal: true`.
2. In the copied folder (and the symlinked one where the platform allows it), every script's `--help` exits 0
   (`uv run --script` style, as `SKILL.md` runs them, offline with the uv cache warm), and `doctor.py` runs. No
   script imports or reads a path outside its folder; an import of a project module from outside fails the test.
3. Every command that `SKILL.md` and `references/` tell the agent to run names its script as
   `${CLAUDE_SKILL_DIR}/scripts/<name>.py`, and no command names `skills/is-it-really-real/` or a repository path.
   A test parses the fenced commands. Repository paths in prose are M7-02's criterion 5.
4. The skill folder's tracked files (`git ls-files`) include none that the `skills` CLI leaves out when copying
   (`.git`, `__pycache__`, `__pypackages__`, `metadata.json`, a symlink), and none over 10 MiB.
5. B-227: `report.py --out REPORT/r.json` and the MSYS forms give one exit code on Linux and in the Windows tests;
   `evidence.py` keeps its behaviour through the shared helper.
6. `docs/INSTALL.md` states every item listed under Deliverables. A docs test checks that its commands name
   `--skill is-it-really-real`.
7. Whether `metadata.internal` hides the development skills from `npx skills add --list` is checked against the
   CLI's source at a named commit or version and recorded under "Decisions". The live listing is checked in M7-06.
   Claude Code's documentation is checked to confirm that a `metadata` field leaves a project skill loadable, and
   this is recorded too; the development skills are run once after the change (`/verify` in the task's own
   session).

## Out of scope

- Installing into other agents and starting them (M7-06: the agents run on the maintainer's machine). A session
  may run `npx skills add <local path> --list` where Node.js and the registry are reachable, and records the result.
- Publishing to a registry or listing on skills.sh.
- README text (M7-02 links `docs/INSTALL.md`).

## Decisions

- **`metadata.internal` hides the development skills (AC7).** Read in the `skills` CLI's source at 1.9.1 (commit
  `6de9f49`, 2026-12-01): `parseSkillMd` drops a skill whose `isInternalSkill(metadata)` is true unless
  `INSTALL_INTERNAL_SKILLS` is `1`/`true` or a skill is named with `--skill` (`src/skills/discovery.ts`,
  `src/commands/add/add.ts` `includesNamedInternalSkills`); `update --discover` skips internal skills too. Run in this
  session: `npx -y skills@1.9.1 add <checkout> --list` (Node.js 22.23, `DISABLE_TELEMETRY=1`) listed only
  `is-it-really-real` ("Found 1 skill"); with `INSTALL_INTERNAL_SKILLS=1` it listed all six. `npx skills add <checkout>
  --skill is-it-really-real -a codex -y --copy` installed only the product into `.agents/skills/`. The live listing
  from GitHub stays with M7-06.
- **The flag is the string `"true"`, not the boolean.** The specification types `metadata` as a map of strings; the
  CLI accepts `true`, `"true"` and `"1"` and its docs name the string form "for metadata that must stay
  string-valued". AC1's "`metadata.internal: true`" is met in that form; the test asserts `{"internal": "true"}`.
- **Claude Code still loads the development skills (AC7).** Claude Code's skills page
  (`code.claude.com/docs/en/skills`, read 2026-12-01 through a fetch summary) lists `metadata` among the frontmatter
  fields it reads, says it does not act on its contents (a value that is not a map is dropped), and that unknown fields
  are ignored without an error. `/verify` was run in this session after the change (the full tier, through
  `verify.sh`).
- **Frontmatter parsing with PyYAML (dev only).** AC1 asks for the specification's rules on YAML; a hand-written
  `key: value` reader cannot read the nested `metadata` map. `pyyaml` and `types-pyyaml` are dev dependencies; the
  skill does not use them.
- **B-227: Git Bash forms are refused, not mapped.** `RunDir.spelled_first` (moved from `evidence.py`, now on
  `_resolve` as `RunDir` resolves, a reviewer note of the original fix) is used by both `report.py` and `evidence.py`
  `out_paths`, so `REPORT/r.json` is exit 4 on every platform. A Git Bash spelling that reaches a script unconverted
  (`MSYS_NO_PATHCONV=1`: `/c/...`, `/tmp/...`) is read as a path of the platform: on Windows `\c\...` or
  `\tmp\...` on the run's drive, outside the run, exit 4 as a path outside the run is on Linux. Mapping was
  rejected: it would apply to `--out` only while `--run` and the inputs stay unmapped, `/c/` can be a real folder,
  and without `MSYS_NO_PATHCONV=1` Git Bash already converts both forms correctly. A `/tmp/...` that names the run on
  Linux is a real path there and is accepted. For `--pointer`, only the install-folder rewrite is read back (M6-13); no
  record has a top-level key that Git Bash maps another way (`tmp`, one letter). Written in
  `references/evidence-for-agents.md` ("Paths on Windows Git Bash").
- **AC2 runs the scripts with `uv run --offline --script`** from a project folder outside the repository, the copy made
  from the tracked files the CLI would copy; the link variant is a symlink, or on Windows a directory junction as the
  CLI makes there (`installer.ts`). The environment drops `VIRTUAL_ENV`, `PYTHONPATH` and the repository's entries on
  `PATH`, and sends bytecode to `PYTHONPYCACHEPREFIX` so no repository `__pycache__` is read. Reading outside the folder is detected by an audit hook
  (`sitecustomize.py` on `PYTHONPATH`) that records `open`, `os.listdir` and `os.scandir` under the repository; a
  planted script that imports `scripts/dev/check_inline_deps.py` and reads `pyproject.toml` is caught (test). Paths
  outside the repository (the uv cache, the standard library, `/etc`) are not counted: the scripts legitimately read
  them.
- **Warm uv cache.** The offline runs need each script's dependencies in the uv cache. `verify.sh` (full tier) and the
  `windows` workflow run `uv sync --quiet --script` for every script first (about 1 s warm); the release-check
  template says the same for a local Windows run. Offline with a cold cache the tests skip, or fail with
  `IRR_REQUIRE_TOOLS=1`, naming the command, as a missing system tool does.
- **Criterion 3 found no gap**, so the `${CLAUDE_SKILL_DIR}` paragraph of `SKILL.md` is unchanged. The test also
  refuses a new kind of code block in the agent's documents (only `bash`, `text`, `json`).
- **INSTALL.md agent table:** Claude Code, Codex and Gemini CLI, as the spec's minimum; re-read at 1.9.1 the same as
  on 2026-11-30.

## Outcome

- Development skills marked internal; the CLI offers only `is-it-really-real` (local `--list` at 1.9.1).
- `docs/INSTALL.md`; `docs/DATA-SOURCES.md` "Installation tooling"; `CLAUDE.md`, `docs/ARCHITECTURE.md` and
  `docs/TESTING.md` point to it.
- `tests/test_skill_package.py`: criteria 1-4 and 6 (93 tests; the 35 script runs are `slow`).
- B-227: `RunDir.spelled_first`, used by `report.py` and `evidence.py`; tests in `tests/test_report.py` (including a
  `REPORT -> report` link that reproduces the Windows behaviour on Linux and failed before the change) and
  `tests/test_evidence_image.py`.
- `verify.sh` full tier and `.github/workflows/windows.yml` warm the script cache; the `windows` workflow change needs
  a run by the maintainer (M7-06 release checks).

## Follow-ups

- Reviewer round 1 (all fixed in this task): the audit test failed in the full run because another test had compiled
  `check_inline_deps` (the import opened its `.pyc`); also a missing audit log now fails, the cold-cache pattern no
  longer matches `--offline` in a usage line, command and repository-path patterns tightened, `PATH` cleaned, Windows
  junction variant, `normcase` in the hook, INSTALL.md wording on links and telemetry, "the run's drive", the warm
  loop stops at its first failure, a direct `RunDir.spelled_first` test file section (loop link included).
- (reviewer, non-blocking, accepted) The Git Bash `--out` tests guard against regressions but would have passed
  before the change; the one cross-platform divergence (`/tmp/<run>` accepted on Linux, exit 4 on Windows) is
  recorded under Decisions, not tested. AC5's Windows half runs in the maintainer's `windows` run (M7-06).
