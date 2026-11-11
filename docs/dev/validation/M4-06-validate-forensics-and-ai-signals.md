# M4-06: False-positive rates of forensics and AI signals on a real mixed set

- Status: ready
- Prepared by: Claude, 2026-11-11
- Run by: (maintainer, date, `main` at <commit>)
- Windows check: `windows` workflow on `main` at `1e1b170` (#105 and #107 merged):
  [run 32](https://github.com/mldll/is-it-really-real/actions/runs/43072778910), green, 2026-11-11.
  Before it: [run 28](https://github.com/mldll/is-it-really-real/actions/runs/43042973432) at
  `9dbfd31` failed only in `test_a_script_error_in_a_worker_keeps_its_exit_code_and_hint` (a
  path separator in the assertion, fixed by #105); at `e7d7316`,
  [run 29](https://github.com/mldll/is-it-really-real/actions/runs/43053299399) failed once on the
  timing test `test_real_repository_passes_quickly` (2.41 s against 2.0 s), and its re-run and
  [run 30](https://github.com/mldll/is-it-really-real/actions/runs/43062836692) were cancelled at
  the 25-minute job timeout, which #107 raised to 40 minutes (the jobs take 26-27 minutes).

## Purpose

Measure every provisional threshold of M4 on the maintainer's real material, on native Windows
and in the Linux container, so that M4-99 closes with numbers instead of guesses:

1. per forensic method (`ela`, `noise`, `copy_move`), the share of real originals and re-shared
   photos with at least one region (the false-positive rate of today's thresholds); whether an
   edit lies under a top-3 region; the threshold that keeps false positives on originals at or
   below 10 %, and what that threshold does to the edited set;
2. `jpeg_dq`: how often `periodic` is true on re-shared photos and on camera originals;
   2a. the parked JPEG-ghost candidate (I-016) on the same photos;
3. watermarks: no match on any real file (a match is blocking); matches and bit errors on SDXL
   and FLUX outputs before and after a re-share; the margin between the smallest bit errors on
   real photos and each rule's `max_bit_errors`;
4. run times per method for a 12 Mpx photo and a 1080p video;
5. which gate tag a real file declaring a composite or retired IPTC source type gets (B-110);
6. whether the C2PA SDK puts success codes in an ingredient's `validation_status` next to
   `validation_results` (B-140);
7. that Linux gives the same statuses, regions and matches as Windows;
8. B-134: whether either `match.py` loosening of ADR-0023 section 4.1 (I-015) lets a
   look-alike or a neighbouring frame reach a pixel class;
9. B-105: keyframes of the M3-08 pan video with M4-12's gap fill;
10. B-106: how many cited rows of the M3-08 cases carry `near_threshold`, and whether an
    unflagged row changes class between Windows and Linux.

The runbook measures. Changing a threshold, adopting a loosening, or taking up I-011 (a
copy-move gate) or I-016 (ghost regions) is decided by the maintainer with these numbers and
becomes a task with a spec before M4-99 (the spec's acceptance criterion 3).

## Prerequisites

- The repository at `main` with this runbook's PR merged (it adds
  `scripts/dev/forensics_batch.sh` and `scripts/dev/forensics_rates.py`), `uv sync` run once,
  exiftool and ffmpeg as in M2-08: `uv run skills/is-it-really-real/scripts/doctor.py` exits 0.
- Git Bash on Windows (every command below is bash). Docker Desktop running, for the Linux
  steps.
- Time: about 10 s per photo and 30 s per video on Windows (intake, forensics, aigen), so
  roughly 20 minutes for the set, plus the same in the container; the sweep (step 4) recomputes
  ELA and noise on every photo once (about the same again); about an hour for steps 8 to 10.
- Optional: one AI-image detector plugin the maintainer installed, with its manifest
  (`skills/is-it-really-real/references/detector-plugins.md`). Record its name, version and
  licence. Never let a Claude session write the manifest.

### Inputs

All under the git-ignored `validation-media/M4-06/` (`docs/dev/validation/README.md`, "Local
test media"), **one folder per group**, files renamed to the IDs below (no dates or names in
file names; the tables print file names).

| Folder | ID pattern | Count | What |
|---|---|---|---|
| `original/` | `R01.jpg` ... | >= 30 | Camera originals as the device wrote them (copied by cable or a file share, never through an app that recompresses): photos from two phone makes, one camera, night and indoor shots, plus `R..-screenshot.png` (a screenshot) and `R..-scan.jpg` (a scanned print). Keep the original extension (`.heic` is fine: intake decodes it if Pillow can; otherwise leave it out and note it) |
| `reshared/` | `S01-R03-msg.jpg`, `S02-R03-social.jpg` ... | >= 15 | The same photos after **one** messaging app (sent as a photo, not as a file, then saved from the receiving phone) and after **one** social platform (uploaded, then the served copy downloaded). The name says which original and which route |
| `edited/` | `E01-clone.jpg` ... | >= 10 | The maintainer's own edits of originals: clone stamp, a splice from another photo, a generative fill, a pasted text label; each saved as JPEG as the editor exports it. Next to each, `E01-clone.edit.txt` (below) |
| `ai/` | `A01-sdxl.png`, `A01-sdxl-msg.jpg` ... | >= 20 | SDXL (Hugging Face Diffusers, with `invisible-watermark` installed so the pipeline embeds its watermark) and FLUX (the `black-forest-labs/flux` reference code with its watermark embedder) run locally, saved as PNG; plus whatever hosted generators the maintainer uses (as downloaded, C2PA or not); each also after one re-share (`-msg` or `-social`). Note the Diffusers version (0.19-0.27 embed SDXL's payload in RGB order, 0.28 and later in BGR; both are read) and the FLUX commit |
| `video/` | `V01-phone.mp4` ... | >= 3 | One phone video (1080p), the same video re-shared once, one generated video |
| `lookalike/` | `L01-a.jpg`, `L01-b.jpg` ... | as found | B-134 (step 8): pairs that are **not** the same photo: neighbouring frames of one ISS time-lapse, two photos of similar skies, fog or dusk scenes of different places |

**Edit boxes.** `<file stem>.edit.txt` holds one line per edited area, `x y width height` in
pixels of the saved file (the editor's selection, rounded outward; `#` starts a comment):

```text
1210 640 380 290   # cloned crowd
```

Coordinates are stored pixels: export edits upright (orientation 1), which editors do by
default; the helper notes any edited file whose EXIF orientation is not 1.

**From earlier validations** (kept on the maintainer's machine since M3; if a part is gone, note
it in the results and skip the step that needs it):

- the M3-08 runs of the six cases in `irr-runs/` (find them with
  `grep -l '"M3-08 C1:' irr-runs/2026*/board.json`), their Linux replays in `irr-runs/linux/`,
  and the M3-16 visible runs (`grep -l '"M3-16 C1' irr-runs/2026*/board.json`);
- the pan video `validation-media/M3-08/V2.mp4` (or `.mov`).

## Conventions

- Run everything from the repository root in **Git Bash**. `S` stands for
  `skills/is-it-really-real/scripts` and is spelled out in full below.
- **Git Bash rewrites arguments that start with `/`** (a JSON pointer `/result/...` becomes
  `C:/Program Files/Git/result/...`): commands with `--pointer` start with `MSYS_NO_PATHCONV=1`.
  Inside the Linux container this is harmless.
- `<run>` is a run directory as listed in `irr-runs/m4-06/index.tsv` (third column) or printed
  by `board.py init` (`run:` line); `<sha8>` the first 8 hex digits of the subject's SHA-256,
  the suffix of the run ID.
- The helpers print file names and numbers only. Private inputs: a Claude session may run the
  commands and read the tables, but opens no picture, map or keyframe unless the maintainer asks
  for it (`docs/dev/validation/README.md`, "Claude sessions"). The maintainer looks at maps,
  regions and keyframes where a step says "by eye".
- The results describe inputs by kind (`phone A, night`), never by personal data. Tables written
  by the helpers stay under `validation-media/M4-06/` and are not committed; the results tables
  below receive the counts.
- Times are wall-clock seconds of each `uv run` call, uv's start-up included (`index.tsv`).

## Steps

### 1. Smoke test (Windows)

```bash
uv run skills/is-it-really-real/scripts/doctor.py
uv run skills/is-it-really-real/scripts/forensics.py --help > /dev/null
uv run skills/is-it-really-real/scripts/aigen.py --help > /dev/null
uv run pytest tests/test_forensics_rates.py tests/test_ghost_variants.py tests/test_match_variants.py -q
```

`doctor.py` exits 0; the tests pass. The `--help` calls fill the scripts' environments, so the
timed calls below do not include an install.

### 2. Batch run (Windows)

One call per group; each file gets its own run under `irr-runs/m4-06/` and a row in
`irr-runs/m4-06/index.tsv`:

```bash
for g in original reshared edited ai video; do
  bash scripts/dev/forensics_batch.sh irr-runs/m4-06 "$g" validation-media/M4-06/"$g"/*.*
done
```

The script skips the `.edit.txt` sidecars. Each file prints
`<group> <name>: run <id>, exits intake 0 forensics 0 aigen 0`. A non-zero exit is recorded in
the index and listed by the tables (step 3); the log of each step is `<run>/<step>.log`.

With a detector plugin, set its manifest for the whole loop:
`DETECTOR=path/to/manifest.json bash scripts/dev/forensics_batch.sh ...`.

### 3. Tables (Windows)

```bash
uv run python scripts/dev/forensics_rates.py tables irr-runs/m4-06/index.tsv --out validation-media/M4-06/tables-windows.md
```

The file has one section per measurement (1, 2, 3, the detector, 4, exit codes, 5 and 6). Copy
the counts into the results tables below. By eye, for **every real file with a region** of a
method in the provisional table (or a sample of 10 per method if there are many): open
`<run>/forensics/maps/` and the subject, and note what the top region lies on (edge, text,
sky, sensor noise in the dark, repeated windows, ...). This sorts false positives by cause.

### 4. Threshold sweep (Windows)

```bash
uv run python scripts/dev/forensics_rates.py sweep irr-runs/m4-06/index.tsv --out validation-media/M4-06/sweep-windows.md
```

For `ela` (z_min 6-20) and `noise` (z_min 3-10), each with `min_blocks` 4 and 8, it recomputes
the regions on each subject file and gives the share of originals and re-shared photos with a
region and the edited files with an edit box under a top-3 region; it names the smallest
`z_min` that leaves at most 10 % of originals flagged. For `copy_move` it filters the recorded
verified pairs by minimum inliers (8-64). Its "Consistency" section must say "Recomputed regions
equal the records."; anything else is a finding of the helper, not of the skill.

### 5. JPEG ghosts, I-016 candidate (Windows)

```bash
for g in original reshared edited; do
  uv run python scripts/dev/ghost_variants.py validation-media/M4-06/"$g"/*.[jJ][pP]*[gG] --json validation-media/M4-06/ghosts-"$g".json > /dev/null
done
uv run python scripts/dev/forensics_rates.py ghosts original=validation-media/M4-06/ghosts-original.json reshared=validation-media/M4-06/ghosts-reshared.json edited=validation-media/M4-06/ghosts-edited.json --out validation-media/M4-06/ghosts-windows.md
```

The pattern takes `.jpg`, `.jpeg` and `.JPG` alike (bash globs are case-sensitive); the
ghost reading applies to JPEG files only.

### 6. Run times per method (Windows)

Section "4. Files for the per-method timing" of `tables-windows.md` names, per group, the file
closest to 12 Mpx with its run, and each video with its frame size, keyframe count and run.
Take the original closest to 12 Mpx and the 1080p phone video. For each of the two:

```bash
for m in ela noise jpeg_dq copy_move; do
  echo "$m"; time uv run skills/is-it-really-real/scripts/forensics.py --run <run> --method "$m" --no-reuse --out forensics/time-"$m".json > /dev/null
done
echo aigen; time uv run skills/is-it-really-real/scripts/aigen.py --run <run> --out aigen/time-aigen.json > /dev/null
```

Note the `real` line of each. For the video, `ela` and `jpeg_dq` are `not_applicable` (the
time is start-up only), and `noise` and `copy_move` run on every keyframe (`--jobs` default:
the CPUs, at most 4; note the CPU count). The spec asks for a 1080p keyframe: run the video's
two methods once more with `--jobs 1` and divide by the keyframe count (start-up included, so
it is an upper bound).

### 7. Source types and C2PA ingredients (Windows; measurements 5, 6)

Section "5, 6" of `tables-windows.md` lists every file with a C2PA store, XMP source types or
AI declarations. For each file whose C2PA or XMP source types include `composite`,
`compositeCapture`, `compositeSynthetic`, `humanEdits` or `minorHumanEdits` (and for every
file with a `Trusted` or `Valid` store), see which gate tags intake's record gives:

```bash
MSYS_NO_PATHCONV=1 uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target H:authentic --direction supports --kind computed --strength 20 --family c2pa --file intake/intake.json --pointer /result/files/0 --why "Intake record of the subject."
```

The line ends with `gates ...` (for example `gates C2PA_CAPTURE`) or with no `gates` part. For
each file with ingredient manifests (the column "Ingredient manifests" above 0):

```bash
uv run python scripts/dev/forensics_rates.py c2pa irr-runs/m4-06/<run>/input/<name>
```

It reads the store as intake does and prints, per ingredient, whether `validation_results` is
present and the codes in `validation_status`, with `SUCCESS CODES [...]` when any code is a
success code.

For an AI file whose watermark matched, the same check for `WATERMARK_AI` (the pointer's last
number is the index of the matched rule in the picture's `watermarks`: 0 `flux`, 1 `sd-v1`,
2 `sdxl-diffusers`):

```bash
MSYS_NO_PATHCONV=1 uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target H:ai_generated --direction supports --kind computed --strength 20 --family watermark --file aigen/aigen-<sha8>.json --pointer /result/pictures/0/watermarks/<j> --why "Open generator watermark check."
```

prints `gates WATERMARK_AI`.

### 8. B-134, the two match loosenings (Windows)

List the comparable rows of each M3-08 case run and each M3-16 visible run:

```bash
uv run python scripts/dev/forensics_rates.py pairs irr-runs/<M3-08 run> >> validation-media/M4-06/b134-pairs.txt
```

Each row is a comment line (`# M<n> <class> <image URL>`) and a `--pair SUBJECT CANDIDATE`
line. Edit `b134-pairs.txt`: keep the copies the fact-check names (the case's `factcheck.txt`)
and the engine copies of a class above `different`, delete the rest; then add one line per
look-alike pair:

```text
--pair "validation-media/M4-06/lookalike/L01-a.jpg" "validation-media/M4-06/lookalike/L01-b.jpg"
```

Run all pairs (comment lines dropped):

```bash
grep -v '^#' validation-media/M4-06/b134-pairs.txt | xargs uv run python scripts/dev/match_variants.py > validation-media/M4-06/b134-windows.md
```

One row per pair: the class today, with (a) and with (b), today's PSNR and the grid cells. Fill
in table 8, with the fact-check's answer (same photo or not) for case rows and "not the same"
for look-alikes.

### 9. B-105, keyframes of the pan video (Windows)

```bash
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject validation-media/M3-08/V2.mp4 --context "M4-06 B-105 keyframes"
uv run skills/is-it-really-real/scripts/intake.py --run <run>
uv run python scripts/dev/forensics_rates.py keyframes <run>
```

It prints the number of keyframes, their times and reasons. By eye: open
`<run>/intake/keyframes/<sha8>/` and count the scenes of the five that have a keyframe, and
keyframes that are motion-blurred mid-pan.

### 10. B-106, `near_threshold` on the M3-08 cited rows (Windows)

For each M3-08 case run, compare the subject again with the same fetch outputs (the M3-08 match
record predates the `near_threshold` field):

```bash
uv run python scripts/dev/forensics_rates.py rematch irr-runs/<M3-08 run>
```

It prints a `match.py` call with that record's `--fetch` list and `--out match/match-m4-06.json`;
run it, then:

```bash
uv run python scripts/dev/forensics_rates.py near irr-runs/<M3-08 run> --out validation-media/M4-06/near-C<n>-windows.md
```

It lists every match or first-seen row the board's evidence cites, with the class in the cited
record and the class, PSNR and `near_threshold` in the new one. Rows are paired by candidate
id, which holds because the same `--fetch` list is compared in the same order; a "Cited
class" that differs from "Class now" on Windows means that pairing broke (or the code changed
the class since M3-08): note it.

### 11. Linux (local container, no network)

Build the image of `docs/dev/validation/README.md` ("Linux run with private inputs") with two
changes: the batch script is added to the archive, and the warm-up fills every script this
runbook runs.

```bash
git archive --format=tar -o "$ctx/repo.tar" HEAD skills pyproject.toml uv.lock scripts/dev/forensics_batch.sh
```

```dockerfile
RUN uv run skills/is-it-really-real/scripts/doctor.py \
 && for s in intake board forensics aigen keyframes match; do \
      uv run skills/is-it-really-real/scripts/$s.py --help > /dev/null || exit 1; done
```

Start it as the README says (inputs read-only, `irr-runs/linux` as `/work/irr-runs`). Inside:

```bash
for g in original reshared edited ai video; do
  bash scripts/dev/forensics_batch.sh irr-runs/m4-06 "$g" validation-media/M4-06/"$g"/*.*
done
```

then step 9's two commands for the pan video (`board.py init --run irr-runs --subject
validation-media/M3-08/V2.mp4 ...` and `intake.py --run <run>`; its keyframes are read on the
host with `keyframes irr-runs/linux/<run>`), and, for step 10's Linux half, in each M3-08 replay run (`/work/irr-runs/<run>`): the
`match.py` call that `rematch` prints on the host for `irr-runs/linux/<run>`, with
`irr-runs/linux/` replaced by `irr-runs/`. Then, on the host:

```bash
uv run python scripts/dev/forensics_rates.py compare irr-runs/m4-06/index.tsv irr-runs/linux/m4-06/index.tsv --out validation-media/M4-06/compare.md
uv run python scripts/dev/forensics_rates.py tables irr-runs/linux/m4-06/index.tsv --out validation-media/M4-06/tables-linux.md
uv run python scripts/dev/forensics_rates.py near irr-runs/linux/<M3-08 replay run> --out validation-media/M4-06/near-C<n>-linux.md
```

`compare` pairs inputs by group and file name, and pictures by sha256 (a video's keyframes by
position, since ffmpeg builds give other keyframe bytes). Its "Statuses, regions, matches"
column says `equal` or names what differs; "Numbers only" lists rounded summary or score
differences and bit-error changes that kept the match.

## What to check

- **1, false positives.** No pass or fail: the rates are the result. For each method the
  maintainer decides **keep** (rate on originals at most 10 %, or no grid value reaches 10 %
  without losing most edits) or **change** (the sweep's value, when it keeps at least half the
  edit hits of today's threshold), with the numbers of tables 1 and 1b. A change is a task with
  a spec before M4-99. **I-011:** a copy-move gate stays parked unless verified pairs on real
  originals are near 0 % at an inlier floor that still finds most clone-stamp edits.
  **M4-01 follow-up:** table 1's `log_mad 0` rows show how many `noise` regions come from the
  quantised sigma; many such regions argue for the finer estimator (a task, or a follow-up for
  M4-99).
- **2, `jpeg_dq`.** Expected: re-shared photos mostly `periodic` when the platform saved at a
  higher quality than the camera, few when it saved lower or resized; camera originals few. A
  high rate on originals is a finding (the 0.15 threshold).
- **2a, ghosts.** I-016 comes back only with false regions on at most 10 % of originals and
  re-shares and the edit found under a top-3 region in most edited files saved twice; otherwise
  it stays parked with the numbers.
- **3, watermarks.** **Any match on a real file (original, re-shared, edited, a real video) is a
  blocking finding.** SDXL and FLUX PNG outputs should match; a genuine output that misses with
  bit errors just above the limit (3-7, the float32 drift of the M4-04 spec) argues for a larger
  `max_bit_errors`, if the smallest bit errors on real files stay far above it (margin, table 3).
  Re-shared AI files are expected not to match (recompression removes the payload).
- **4, times.** Recorded; a method slower than about 10 s on a 12 Mpx photo is a follow-up.
- **5, source types.** Per ADR-0022: `composite`, `compositeCapture`, `humanEdits` and
  `minorHumanEdits` give no `C2PA_CAPTURE` and no AI tag; `compositeSynthetic` gives
  `C2PA_AI_EDIT` on a trusted provenance chain and never `C2PA_AI`. Anything else is a finding.
- **6, B-140.** A `SUCCESS CODES` mark is a finding (safe direction: intake counts them as
  failures, so a tag is only withheld). No real C2PA file with ingredients: record "not
  available".
- **7, Linux.** Every photo row `equal`. Number-only differences are expected and recorded;
  a different status, region box, rank, `periodic`, pair, or watermark match on a photo is a
  finding (ADR-0021, "Consequences": tool versions are recorded, tests assert statuses, ranks
  and rounded values). Video rows may differ because keyframe bytes differ; note what differs.
- **8, B-134.** A loosening is adopted (a task with a spec before M4-99) only if **no**
  look-alike or neighbouring frame reaches a pixel class (`recompressed`, `resized`, `crop`,
  `edited`) with it, and it moves at least one genuine copy (by the fact-check) from
  `different` to a pixel class. Otherwise I-015 stays parked with the numbers.
- **9, B-105.** Expected about 8 keyframes covering all five scenes (M3-08: 4 frames over 2
  scenes); fewer scenes covered is a finding for `keyframes.py`.
- **10, B-106.** M4-12 expected 1 flagged row of 5 (C1's third copy, which changed class on
  Linux in M3-08). A class that differs between Windows and Linux on a row with
  `near_threshold: false` is a finding for B-106.

## Results (filled in by the maintainer)

Inputs (by kind, no names):

| Group | Count | Kinds and sources | Notes |
|---|---|---|---|
| original | | | |
| reshared | | | |
| edited | | | |
| ai | | | |
| video | | | |
| lookalike | | | |

Detector plugin (optional): name, version, licence, model sha256: -

### Table 1: files with at least one region (provisional thresholds)

| Method | Platform | Originals | Re-shared | Edited: edit under a top-3 region | AI files | Videos | Main causes on real files (by eye) |
|---|---|---|---|---|---|---|---|
| `ela` (z 6, 4 blocks) | Windows | | | | | - | |
| `noise` (z 3, 4 blocks) | Windows | | | | | | |
| `copy_move` (any pair) | Windows | | | | | | |
| `copy_move` (verified pair) | Windows | | | | | | |
| `noise` regions with `log_mad` 0 | Windows | | | | | | |

### Table 1b: thresholds (from the sweep)

| Method | Provisional | Smallest value with <= 10 % originals | Originals / re-shared / edit hits at that value | Decision (keep / change, why) |
|---|---|---|---|---|
| `ela` z_min (min_blocks 4) | 6 | | | |
| `ela` z_min (min_blocks 8) | 6 | | | |
| `noise` z_min (min_blocks 4) | 3 | | | |
| `noise` z_min (min_blocks 8) | 3 | | | |
| `copy_move` min inliers (verified) | 8 | | | |
| I-011 copy-move gate | parked | | | stay parked / take up / reject |

### Table 2: `jpeg_dq` and ghosts

| Reading | Platform | Originals | Re-shared (msg) | Re-shared (social) | Edited | Notes |
|---|---|---|---|---|---|---|
| `periodic` true | Windows | | | | | |
| I-016: with a ghost | Windows | | | | | |
| I-016: with a region | Windows | | | | | |
| I-016: edit under a top-3 region | Windows | - | - | - | | |

### Table 3: watermarks

| Rule | Platform | Real files: matches (must be 0) | Real files: smallest bit errors / limit | AI outputs (PNG): matched / checked, bit errors | AI after re-share: matched / checked | Decision on `max_bit_errors` |
|---|---|---|---|---|---|---|
| `sdxl-diffusers` (48 bits, limit 2) | Windows | | | | | |
| `flux` (46 bits, limit 2) | Windows | | | | | |
| `sd-v1` (136 bits, limit 4) | Windows | | | | | |

Hosted generators (by kind; C2PA state, watermark result): -

Detector plugin scores (median, share >= 0.5 per group): -

### Table 4: run times (seconds, Windows)

| Picture | ela | noise | jpeg_dq | copy_move | aigen | intake (index) | Notes (CPU count) |
|---|---|---|---|---|---|---|---|
| 12 Mpx photo | | | | | | | |
| 1080p video (keyframes: n) | - | | - | | | | |

### Table 5, 6: source types and C2PA ingredients

| File (kind) | Platform | Source types (C2PA / XMP) | State | Gate tags printed | Expected (ADR-0022) | Ingredients: `validation_status` codes | Pass? |
|---|---|---|---|---|---|---|---|
| | Windows | | | | | | |

### Table 7: Linux comparison

| Group | Files | `equal` | Number-only differences | Findings (what differs) |
|---|---|---|---|---|
| original | | | | |
| reshared | | | | |
| edited | | | | |
| ai | | | | |
| video | | | | |

### Table 8: B-134 loosenings

| Pair | Same photo? (fact-check / by eye) | Today | With (a) | With (b) | PSNR today | Cells |
|---|---|---|---|---|---|---|
| | | | | | | |

Decision: (a) adopt / stay parked; (b) adopt / stay parked, with the rows that decide it.

### Table 9: B-105 keyframes

| Input | Platform | Keyframes | `pts_s` | Reasons | Scenes covered (of 5) | Blurred mid-pan | Pass? |
|---|---|---|---|---|---|---|---|
| V2 phone video | Windows | | | | | | |
| V2 phone video | Linux | | | | | | |

### Table 10: B-106 `near_threshold`

| Case | Cited rows | Flagged (Windows / Linux) | Rows whose class differs between platforms | Of them unflagged | Notes |
|---|---|---|---|---|---|
| C1 | | | | | |
| C2 | | | | | |
| C3 | | | | | |
| C4 | | | | | |
| C5 | | | | | |
| C6 | | | | | |

## Follow-ups

Issues found and the tasks or backlog items created for them.
