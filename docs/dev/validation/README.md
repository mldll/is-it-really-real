# Real-data validation

Runbooks and results for `[MAINTAINER]` tasks. One file per task: `<task-id>-<slug>.md`.

Platforms ([ADR 0006](../../decisions/0006-windows-runtime-support.md)): from M2-08 on, every
runbook includes a run in Claude Code on native Windows and one on Linux, and its results table
has a `Platform` column. The Linux run uses Cowork or a cloud session when the inputs are public,
and a local container when they are private (see "Linux run with private inputs"). Each
runbook also carries the milestone's release checks (the template's "Release checks" section,
`docs/dev/WORKFLOW.md`, "Checks"): the maintainer runs them once per milestone, and the
milestone close only reads them. Claude does not start workflows.

## Local test media

Real inputs of a `[MAINTAINER]` task live in `validation-media/<task-id>/` at the repository
root, with names that start with the runbook's input IDs (for example
`validation-media/M2-08/P1.jpg`). The folder is git-ignored and is kept only on the maintainer's
machine.

- **Local only.** Nothing in it is committed or attached to an issue or PR, and private inputs are
  not copied into a cloud session. `irr-runs/` holds copies of the inputs, so the same applies
  there.
- **Claude sessions.** Whatever a session reads, images and tool output included, goes to the
  model provider, even when the session runs on the local machine (`CLAUDE.md`, rule 7). A session
  runs the tools on private inputs and reads only what the runbook needs. It opens a private
  picture or prints private values, such as coordinates or capture times, only on the maintainer's
  explicit instruction.
- **What goes in.** The maintainer's own media, which can hold GPS positions, dates and faces, and
  public samples downloaded for the task. Wikimedia Commons keeps uploads byte for byte, so
  signed originals there still carry their C2PA manifests (M2-08 took a Pixel 10 capture from
  it); an upload can also be an editor's export, so the signer is checked before a file stands
  in for a device.
- **What the results say.** The kind of file and its source, never personal data: no coordinates
  or dated file names of private inputs, and no names of people. A public sample is cited by its
  page and licence, or by its collection when the page title names a person.
- **Not a way into the repository.** Media that should be committed goes through
  `cases/README.md`, with its licence recorded.
- **Lifetime.** Inputs stay until the milestone is closed, because a later task may run them
  again; then the maintainer deletes what is no longer needed, with its copies under `irr-runs/`.
  Git holds no copy to fall back on.

## Linux run with private inputs

A cloud session does not have `validation-media/`, and private media is not uploaded to get it
there. A local container gives the same check: Ubuntu 24.04 with apt's exiftool and ffmpeg as in
CI, the committed code, no network, and the inputs mounted read-only. It needs Docker. From the
repository root, in Git Bash on Windows (elsewhere replace `$(pwd -W)` with `$PWD`):

```bash
mkdir -p irr-runs/linux
ctx=$(mktemp -d)
git archive --format=tar -o "$ctx/repo.tar" HEAD skills pyproject.toml uv.lock
cat > "$ctx/Dockerfile" <<'EOF'
FROM ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && apt-get install -y libimage-exiftool-perl \
 && apt-get install -y --no-install-recommends ffmpeg
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH=/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /work
COPY repo.tar /tmp/repo.tar
RUN tar -xf /tmp/repo.tar && rm /tmp/repo.tar
# Fill uv's cache, because the run itself has no network.
RUN uv run skills/is-it-really-real/scripts/doctor.py \
 && uv run skills/is-it-really-real/scripts/intake.py --help \
 && uv run skills/is-it-really-real/scripts/board.py --help
ENV UV_OFFLINE=1
EOF
docker build -t irr-validate:local "$ctx"
MSYS_NO_PATHCONV=1 docker run --rm -it --network none \
  --mount "type=bind,src=$(pwd -W)/validation-media,dst=/work/validation-media,readonly" \
  --mount "type=bind,src=$(pwd -W)/irr-runs/linux,dst=/work/irr-runs" \
  irr-validate:local bash
```

Inside the container, run the runbook's bash commands from `/work`, with
`validation-media/<task-id>/<name>` as the file. The runs land in `irr-runs/linux/` on the host.
In a mintty window, start `docker run` through `winpty`.

- exiftool and ffmpeg share `/usr/bin`, so hiding exiftool for a Pillow fallback step hides ffmpeg
  too: pass `--no-keyframes` for videos.
- Times measured in a container are indicative only. Envelopes record when a call ended, not
  how long it took, so runbooks time the commands outside the scripts (`Measure-Command` in
  PowerShell, `time` in bash; M3-16).

### Replaying a run that used the network (M3-08, M3-16)

The Linux run of a networked validation replays the Windows run's HTTP cache instead of going
online again, so both platforms see the same web answers (a second live run would compare two
moments of changing pages and archives): copy `irr-runs/.irr-cache/` next to the container's
runs and set `IRR_OFFLINE=1` and `IRR_HTTP_FIXTURES` to it. Saved browser result pages are
replayed with `browsersearch.py --from-page`.

- The image must warm up every script the runbook runs, not only the three above (`match.py`
  needs OpenCV): add a `--help` line per script to the `RUN uv run ...` step.
- `revsearch.py api --offline` still asks for a key: set a dummy one.
- Expected offline misses: answers the cache does not keep (4xx other than 404 and 410, 429,
  5xx), and every URL of a host whose `robots.txt` answered such an uncached 4xx live (counted as
  no rules there; B-109). A replay difference explained by one of these is not a
  finding; anything else is.

## Comparing the platforms

The same file must give the same results on both platforms: compare the two `intake.json`
records, and `keyframes.json` for a video. These differences are expected:

- `created_at`, the run ID, and the versions in `tools.exiftool`, `tools.ffmpeg` and
  `metadata.exiftool_version`;
- keyframe bytes and hashes, and the `keyframes.json` hash in `inputs` (ffmpeg builds differ);
- keyframe times and counts only where one of these applies (M7-08):
  - the video is stored as RGB: its small motion frames are converted to YUV by each build's own
    coefficients, so a `change` frame, and the `fill` frames planned around it, may differ;
  - a planned frame other than the first lies at the `--dedupe` distance from an earlier kept
    frame: deduplication reads the extracted PNGs, which each build converts to RGB itself, so
    the frame (of any reason, `scene` included) may be dropped on one build only
    (`dropped_duplicates` differs by as much).

  Otherwise the planned times must not differ: `first` and `scene` frames come from the decoded
  video, and the motion pass gave the same small frames of a YUV video on ffmpeg 6.1 and 9.0
  (`keyframes.motion_filter`). Any other difference is a finding;
- raw `metadata.tags` that only one exiftool version reads or names (seen on Pixel files in M2-08);
- for `match.py`, inliers, residual rotation and PSNR of `similarity` copies (OpenCV's Windows and
  Linux builds differ, B-106); a class change is still recorded as a finding for B-106.

Anything else is a finding. A difference in a field a gate reads is always a finding.

**Pillow fallback.** exiftool is hidden from PATH for one terminal (nothing is uninstalled) and
intake writes a second output into the same run: `intake.py --run <run> --out
intake/intake-pillow.json`. When ffmpeg shares exiftool's folder (winget's `Links`, `/usr/bin`),
videos take `--no-keyframes`.

## End-to-end runs with a live agent (M6-05)

An end-to-end validation measures an agent that has only the skill folder, as a user installs
it:

- **Work folders outside the repository** hold a `git archive` of `skills/is-it-really-real` at
  the commit. A session in the repository would load `CLAUDE.md` and could read the docs and
  tests. The maintainer's user-level settings and skills still load; using another skill is a
  departure.
- **One work folder per key set** (for example `nokeys` and `keys`), each with its own HTTP
  cache, so each run is live and the keyless cache stays the fixture set of the Linux replay.
- **One session and one `IRR_COMMAND_LOG` file per run**: the log gives the call order and exit
  codes (departures, refused calls). It holds no times; step times come from the outputs'
  `created_at` and include the agent's own reading, so they are indicative only.
- **Neutral item IDs** (`R1`, ...) and file names (`items/<ID>.<ext>`), so a file name tells the
  agent nothing.
- **The Linux replay works on a copy** of each run: it derives the verdict again from the copied
  board, recomputes the scripts' outputs into new paths of the copy, and compares them. A video's
  intake runs with `--no-keyframes`, and `keyframes.py` writes to its own folder, so the
  keyframes the evidence cites stay as they are.
- **The answer check** counts the reply's lines against the eight-line limit of `SKILL.md`,
  "Answer" (a bullet or sentence line each, the skip notice included; the verdict line, the paths
  and the one "Outside this check" line are outside it), and reads it for the two person rules:
  nothing about a private person beyond the claim or post, and nothing about a person beyond the
  picture.

## Re-checking fixes on recorded runs (M6-12, M6-28)

After fix tasks, the recorded runs of a validation show whether each fix does what it promises,
without new live sessions ("tier A"; live sessions, "tier B", only where a fix changes what the
agent does):

- Work on copies of the runs, with the skill at the new commit extracted into a new folder. New
  records go to new paths (`*-<task>.json`); the recorded ones stay.
- Scripts run again offline from each copy's HTTP cache (`firstseen.py --offline`); only a
  timeline whose lookups the cache lacks runs again live, and asks only the Wayback Machine about
  public image addresses. Since M7-05 (ADR-0032 Q7) a recorded timeline is never replaced: the
  re-run writes a new path (`timeline/firstseen-<sha8>-2.json`), and both count in the conflict
  check. Copies of runs whose ledger already holds superseded timeline lines (two
  `irr.firstseen/1` lines at one path, as M6 re-checks wrote) cannot be re-measured: the board
  reads them as a predicate error, so such a run is re-checked from a fresh run.
- A fix that changes a table a gate pins by its hash (the rating table and fact-checker list of
  the `FACTCHECK_*` gates, for example) takes the tag from every item made on an older record:
  `check` finds `GATES_CHANGED`, and withdrawing does not help, since a withdrawn item that lost
  a tag keeps `GATES_CHANGED` (ADR-0031 section 1). Such a run cannot be re-measured. It is recorded apart,
  with its earlier outcome and the reason, and a new record of its row shows whether the row
  still gives the tag under the new table (M7-11).
- The board derives gate tags only for cited rows, so the old items are withdrawn and added again
  on the new records with the same target, direction, kind, strength and pointer kind
  (`/result/earliest` stays there; fact-check tags come from match rows only). An item that
  `check` now flags is re-added with the same requested strength, so the board clamps it. An item
  is added only where a fix needs one that no old item covers, and is recorded as added.
- "Unchanged" means an equal verdict `result` (every key); a changed note wording alone is
  recorded, not a failure.
- A run whose deciding row depends on the platform is re-measured in the Linux container too,
  and passes only with the same class on both builds.

## Runbook template

```markdown
# <task-id>: <title>

- Status: ready | done
- Prepared by: Claude, <date>
- Run by: Maintainer, <date>

## Purpose
What this validation must show.

## Prerequisites
Local tools, keys, inputs (with how to obtain them; real inputs go to
`validation-media/<task-id>/`).

## Steps
1. Exact command.
2. Exact command.

## What to check
- Observable outcome 1 (where to look, what counts as pass).

## Results (filled in by the maintainer)
| Input | Platform | Expected | Observed | Pass? | Notes |
|---|---|---|---|---|---|

## Release checks (filled in by the maintainer)
Once per milestone, on one commit of `main` (`git switch main && git pull`), after the code
tasks of the milestone are merged. The milestone close reads this table and re-runs nothing
(`docs/dev/WORKFLOW.md`, "Checks").

1. Linux, full suite, in WSL2 (or the container of "Linux run with private inputs", or Run
   workflow `ci` with `tier=full` on `main`): `IRR_REQUIRE_TOOLS=1 bash scripts/dev/verify.sh`
2. Native Windows, offline suite with the pinned tools, in Git Bash (or Run workflow `windows`
   on `main`, about 200 included minutes):
   `IRR_REQUIRE_TOOLS=1 uv run --frozen --python 3.11 pytest -q` and the same with `--python 3.14`,
   after warming the uv cache for the skill's scripts for each Python version (the installed-folder
   tests run them offline with whichever Python uv picks there, which may be the suite's or uv's
   default; `verify.sh` and the `windows` workflow do this themselves; a cache warmed for one
   version only failed 34 tests on Python 3.11 in M7-06):
   `for v in 3.11 3.14; do for s in skills/is-it-really-real/scripts/*.py; do uv sync --quiet --python $v --script "$s"; done; done`

Run the checks one after another on an otherwise idle machine. Under load, two timing tests
fail: `test_detector_clamp_loop_terminates` (a 20 s subprocess timeout) and
`test_results_that_never_settle_are_read_at_the_deadline` (reads counted before a deadline);
both pass alone (M5-09, M5-11). For the Linux full suite, the container needs a `git archive` of
the whole commit (the "Linux run with private inputs" image holds only `skills/`,
`pyproject.toml` and `uv.lock`, so no tests), and `git init` in the extracted tree, because
`test_gitattributes_keep_lf_and_binary_fixtures` runs `git check-attr`.
To run the Windows suite on a commit other than the checkout, use a git worktree of it, with
`UV_PROJECT_ENVIRONMENT` set to a separate folder for each Python version.

| Check | Commit of `main` | Where (local / run link) | Result | Notes |
|---|---|---|---|---|
| Linux full suite | | | | |
| Windows, Python 3.11 | | | | |
| Windows, Python 3.14 | | | | |

## Follow-ups
Issues found and the tasks created for them.
```
