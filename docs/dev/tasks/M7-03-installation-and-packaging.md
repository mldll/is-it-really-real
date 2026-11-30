# M7-03: Installation via `npx skills add` and the installed-folder contract

- Status: ready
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

## Outcome

## Follow-ups
