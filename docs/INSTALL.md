# Installing the skill

The product is one folder, `skills/is-it-really-real/`. An agent that reads Agent Skills
(`SKILL.md` with YAML frontmatter) loads it from its skills folder; the scripts run with `uv`.
Nothing else from this repository is needed: no script imports or reads anything from the rest
of the repository (`tests/test_skill_package.py`).

## Contents

- [1. Prerequisites](#1-prerequisites)
- [2. Install with `npx skills add`](#2-install-with-npx-skills-add)
- [3. Where each agent keeps skills](#3-where-each-agent-keeps-skills)
- [4. Manual install](#4-manual-install)
- [5. `${CLAUDE_SKILL_DIR}` in agents other than Claude Code](#5-claude_skill_dir-in-agents-other-than-claude-code)
- [6. Check the machine with `doctor.py`](#6-check-the-machine-with-doctorpy)
- [7. Updates](#7-updates)
- [8. Removal](#8-removal)
- [9. Telemetry of the `skills` CLI](#9-telemetry-of-the-skills-cli)

## 1. Prerequisites

| Tool | Needed for | Linux (Debian, Ubuntu) | macOS (Homebrew) | Windows (winget) |
|---|---|---|---|---|
| [uv](https://docs.astral.sh/uv/) | every script (`uv run`; it fetches Python 3.14 when it is not installed) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `brew install uv` | `winget install --id astral-sh.uv -e` |
| exiftool 12.38+ | metadata and C2PA capture checks | `sudo apt-get install libimage-exiftool-perl` | `brew install exiftool` | `winget install --id OliverBetz.ExifTool -e` |
| ffmpeg 5.1+ (with ffprobe) | video subjects, keyframes | `sudo apt-get install ffmpeg` | `brew install ffmpeg` | `winget install --id Gyan.FFmpeg -e` |
| A Chromium-based browser | browser-mode reverse search (`browsersearch.py`, optional) | Google Chrome, or `uvx playwright==1.64.0 install chromium` | Google Chrome or Microsoft Edge, or the same `uvx` command | Microsoft Edge (preinstalled) or Google Chrome |
| Node.js 22.20+ | the `skills` CLI only (`npx`), not the skill | [nodejs.org](https://nodejs.org/) or the distribution's package | `brew install node` | `winget install --id OpenJS.NodeJS.LTS -e` |

The Playwright version in the `uvx` command is the one `browsersearch.py` pins: each Playwright
version expects its own Chromium build. Without any browser and without API keys, reverse search
falls back to the agent's own browser tool or the skip notice (`SKILL.md`, step 3). The first run
of each script downloads its Python packages into the uv cache (about a minute in total); later
runs start in seconds. On Windows that first run can fail with uv's message `Access is denied.
(os error 5)`: uv could not remove a file it had just written, probably because a virus scanner
was still reading it (seen in this repository's tests, M10-90). Run the command again.

## 2. Install with `npx skills add`

The [`skills` CLI](https://github.com/vercel-labs/skills) copies a skill from a repository into
the folders of the agents it finds. Always name the skill: the repository also holds development
skills, which are marked internal and not offered for installation.

```bash
npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real
```

`#stable` names the branch `stable`, which points at the latest release (`v0.3.0` now) and moves
only when a release is made. The quotes keep a shell from reading `#` as the start of a comment.

| Form | What it does |
|---|---|
| `npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real` | installs the latest release into the current project (`./<agent folder>/skills/`) |
| `npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real -g` | installs for the user (`~/<agent folder>/skills/`), for every project |
| `npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real -a claude-code -a codex` | installs only for the named agents (names in section 3) |
| `npx skills add mldll/is-it-really-real@v0.3.0 --skill is-it-really-real` | installs the release `v0.3.0` exactly, for a reproducible setup |
| `npx skills add mldll/is-it-really-real --skill is-it-really-real` | installs the latest commit of `main`: unreleased work, for testing it |
| `npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real --copy` | copies the folder into each agent's folder instead of linking it |
| `npx skills add mldll/is-it-really-real --list` | lists the skills offered, without installing |

By default the CLI keeps one copy in `.agents/skills/is-it-really-real/` (`~/.agents/skills/`
with `-g`) and links each agent's folder to it (a symlink; on Windows a directory junction, which
needs no special rights; where a link fails, the CLI copies instead). `--copy` gives each agent
its own copy. The skill works either way. The flags combine, for example
`npx skills add mldll/is-it-really-real@v0.3.0 --skill is-it-really-real -g -a codex --copy`.

**Ratings of third-party scanners.** Before it installs, the CLI shows security ratings from
scanners run by other companies (seen on 2026-12-24 with CLI version 1.12.2). They read the
skill's text automatically; a rating is not a review by this project, and it can change without a
change here. Two things a rating can point to are true of this skill:

- it runs local scripts through `uv`, which downloads their Python packages on first use;
- it reads web pages other people wrote. Their text is treated as data, never as instructions
  (`SKILL.md`, "Hard rules").

What you can check yourself: the skill is one folder of readable text (`SKILL.md`, `references/`,
`data/`, and the Python scripts in `scripts/`). Each script's packages are listed at the top of
its file, and the services the scripts contact are in [DATA-SOURCES.md](DATA-SOURCES.md). To install
exactly the version you read, name its release (`@v0.3.0` in the table above).

## 3. Where each agent keeps skills

From the agent table of the CLI's documentation (`vercel-labs/skills`, page "agents", read 2026-11-30 and again
at version 1.9.1 on 2026-12-01). The agents in this table are the ones the release checks
install into (M7-06); the CLI lists many more.

| Agent | `-a` name | Project folder | Global folder (`-g`) |
|---|---|---|---|
| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` |
| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` |
| Gemini CLI | `gemini-cli` | `.agents/skills/` | `~/.gemini/skills/` |

## 4. Manual install

For an agent the CLI does not list, or without Node.js: copy the folder `skills/is-it-really-real/`
of a checkout or a release archive into the agent's skills folder, keeping its name.

```bash
git clone --depth 1 --branch v0.3.0 https://github.com/mldll/is-it-really-real.git
mkdir -p ~/.claude/skills
cp -R is-it-really-real/skills/is-it-really-real ~/.claude/skills/
```

Copy the whole folder (`SKILL.md`, `scripts/`, `references/`, `data/`): the scripts read their
tables from `data/` next to them. The rest of the repository is not needed.

## 5. `${CLAUDE_SKILL_DIR}` in agents other than Claude Code

`SKILL.md` writes every command as `uv run ${CLAUDE_SKILL_DIR}/scripts/<name>.py`. Claude Code
replaces `${CLAUDE_SKILL_DIR}` with the folder that holds `SKILL.md` before the agent reads it.
Other agents leave the text as it is; `SKILL.md` tells the agent to put the folder's absolute
path in its place, and these agents tell the model where the `SKILL.md` they loaded lies.

If an agent runs a command with the variable unreplaced, a POSIX shell expands it to nothing
(`uv run /scripts/doctor.py`: file not found). Setting the variable in the shell that starts the
agent makes the commands work as written:

```bash
export CLAUDE_SKILL_DIR="$HOME/.agents/skills/is-it-really-real"
```

(the folder the skill was installed into; in PowerShell, `${CLAUDE_SKILL_DIR}` names a PowerShell
variable, so there the agent must put the path in itself). How each agent behaves is checked in
the release checks (M7-06), not by the offline tests.

**What the agent's sandbox must allow.** The scripts run through `uv`, which downloads each
script's packages on first use, and the searches and page fetches use the network. An agent whose
sandbox blocks new processes or network access cannot run the skill. In the release checks
(M7-06, Windows, December 2026):

- **Claude Code** ran every benchmark run; the skill started by itself.
- **Codex** (codex-cli 0.174.0) refused every command in its default Windows sandbox. Started as
  `codex --sandbox danger-full-access --ask-for-approval on-request`, it found the skill by itself
  and ran it to a verdict and a report. That mode runs commands without asking: start it in the
  folder the runs should go into.
- **Gemini CLI** installed the skill and started; its "Sign in with Google" for individuals is
  withdrawn, so it needs an API key, and its free tier ran out before a run finished.

**Name the file's path; do not paste the picture.** In Codex a picture pasted into the prompt was
answered from its pixels, without the skill. Claude Code passes a pasted file's path, so the skill
started on that file there. Naming the path (`Is this real? photos/post.jpg`) works in every agent.

## 6. Check the machine with `doctor.py`

Run it once after installing, from the folder the runs should go into (it checks that
`irr-runs/` can be created there):

```bash
uv run ~/.agents/skills/is-it-really-real/scripts/doctor.py
```

(with the path of the installed folder; inside an agent, the agent runs it as `SKILL.md` says).
A failed required line (Python, uv, exiftool, ffmpeg, a writable folder, `settings`) must be
fixed before a run; `browser` and `api keys` only say which search providers are available.
`--network` also checks that the external services answer.

## 7. Updates

```bash
npx skills check
npx skills update
```

`check` lists installed skills that have changed upstream (and exits 1 when one has); `update`
installs the new version (`-g` for global installs, `-p` for project installs, or a skill name).
What "new" means depends on how the skill was added:

| Installed from | `update` brings |
|---|---|
| `#stable` | the latest release |
| no ref (`mldll/is-it-really-real`) | the latest commit of `main`, released or not |
| a tag (`@v0.3.0`) | nothing: the install stays on that tag; install a later release with `add` and its tag |

**Do not update in the middle of a run.** A run belongs to one skill version: the board's checks
and tables come from the installed folder, and an update under a run makes `board.py check`
report `GATES_CHANGED` for items whose tags now differ (ADR-0031 section 1,
`docs/EVIDENCE-RULES.md` section 9). Finish the run, or start a new run after the update.

## 8. Removal

```bash
npx skills remove is-it-really-real
```

Add `-g` for a global install and `-a <agent>` to remove it from one agent only. A manual install
is removed by deleting its folder. Runs (`irr-runs/`), the cache (`.irr-cache/`) and settings
(`irr.toml`, the user's `config.toml`) are not part of the skill folder and stay until deleted.

## 9. Telemetry of the `skills` CLI

The CLI (not the skill) sends anonymous usage data on `add`, `update`, `remove` and `find`; for
public GitHub repositories this includes the repository and skill names, and `add` and `update`
ask skills.sh for security-audit results. Set `DISABLE_TELEMETRY=1` (or `DO_NOT_TRACK=1`) to turn both off:

```bash
DISABLE_TELEMETRY=1 npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real
```

The skill itself sends nothing about its use; which services its scripts contact, and when, is
in [DATA-SOURCES.md](DATA-SOURCES.md).
