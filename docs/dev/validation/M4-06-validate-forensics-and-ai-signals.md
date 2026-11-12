# M4-06: False-positive rates of forensics and AI signals on a real mixed set

- Status: done
- Prepared by: Claude, 2026-11-11
- Run by: the maintainer with a local Claude session, 2026-11-12, `main` at `89c20c6` (Windows 11;
  Linux container Ubuntu 24.04); decisions by the maintainer on 2026-11-12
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
| original | 43 | VISION phones, 6 makes (24: Huawei, Apple iPhone 6, Xiaomi, OnePlus, Samsung, Sony); camera Nikon D7500 (2, Commons); night phone shots (2, Commons: Motorola, Samsung); maintainer's phones: Xiaomi (1), POCOPHONE F1 daylight (6) and indoor flash (5); Pixel 10 with C2PA (1); a screenshot (1); a scanned print (1) | All JPEG, no HEIC |
| reshared | 46 | VISION's own WhatsApp (12) and Facebook (12) copies; the maintainer's 11 photos sent through Telegram (11) and WhatsApp (11) | 34 messaging, 12 social |
| edited | 15 | 14 with an edit box: phone AI erase (1); scripted clone, splice and label on the maintainer's photos (4) and on VISION photos (6); hand clone-stamp retouches by Commons editors, boxes against the Commons originals (3); 1 Pixel 10 Pro generative edit (C2PA, no box) | E61 is 50 Mpx: `ela` and `jpeg_dq` not applicable (over 40 Mpx) |
| ai | 45 | SDXL base (2) and SDXL-Turbo (10) through Diffusers 0.32.2 with invisible-watermark 0.2.0, the Turbo ones also after WhatsApp (10); FLUX fine-tune through Forge (9, no watermark embedder) and the same 9 through the FLUX reference save path (watermark, JPEG q95); SD 1.5 through Forge (1); hosted: Google (C2PA), OpenAI (C2PA), a Google screenshot; Aura Flow PNG with its workflow (1) | FLUX reference model not run: its save path (model-independent) was applied to the Forge outputs |
| video | 6 | VISION phone 1080p (1) with its WhatsApp and YouTube copies (2); maintainer's phone 1080p (1); Sora (1), Runway Gen-3 (1) | 72 keyframes in all |
| lookalike | 15 | 6 neighbouring ISS frames (Commons), 9 phone photos of grey sea and sky, night fog, mist and a dark misty lamp (Commons), plus 6 flat VISION walls; 16 pairs | Used in step 8 |

Detector plugin (optional): name, version, licence, model sha256: - (none installed)

### Table 1: files with at least one region (provisional thresholds)

| Method | Platform | Originals | Re-shared | Edited: edit under a top-3 region | AI files | Videos | Main causes on real files (by eye) |
|---|---|---|---|---|---|---|---|
| `ela` (z 6, 4 blocks) | Windows | 1/43 (2 %) | 0/46 (0 %) | 1/14 (the label) | 0/20 JPEGs | - | The screenshot: logo, UI boxes and pasted thumbnails |
| `noise` (z 3, 4 blocks) | Windows | 36/43 (84 %) | 37/46 (80 %) | 4/14 (two of them by a region covering 46 % and 75 % of the picture) | 30/45 (67 %) | 5/6 (83 %) | The quantised sigma (row below); the regions lie on dark areas (a black TV screen, a bag), text, metal grilles and foliage |
| `copy_move` (any pair) | Windows | 6/43 (14 %) | 4/46 (9 %) | 6/14 | 1/45 (2 %) | 1/6 (17 %, Sora, unverified) | Repeated real patterns: printed wallpaper, repeated words on signs, a screenshot's text |
| `copy_move` (verified pair) | Windows | 3/43 (7 %) | 3/46 (7 %) | 6/15 with a verified pair; the hand clone E08 found inside its box (225 inliers) | 1/45 (2 %) | 0/6 | The same three scenes in the originals and their re-shares (wallpaper print, sign text, screenshot) |
| `noise` regions with `log_mad` 0 | Windows | 343/343 regions; 36 of the 38 pictures with `log_mad` 0 have a region | 234/248; 33 of 35 | 101/105; 12 of 12 | 167/167; 30 of 30 | 85/88; 11 of 14 keyframes | The median of integer residuals takes few values (sigma = 1.483 x 0, 0.5, 1, 1.5, 2), so most blocks share one sigma, `log_mad` is 0 and floored at 0.05: one step is \|z\| 8.1 (x1.5) or 13.9 (x2), and a block at the sigma floor is 35.6 (565 regions score exactly 35.6) |

### Table 1b: thresholds (from the sweep)

| Method | Provisional | Smallest value with <= 10 % originals | Originals / re-shared / edit hits at that value | Decision (keep / change, why) |
|---|---|---|---|---|
| `ela` z_min (min_blocks 4) | 6 | 6 | 1/43 / 0/46 / 1/14 (the edit hit is gone from z_min 11) | keep: 2 % of originals at every value |
| `ela` z_min (min_blocks 8) | 6 | 6 | 1/43 / 0/46 / 1/14 (gone from z_min 9) | keep |
| `noise` z_min (min_blocks 4) | 3 | none in the grid (3-10) | 36/43 at every value; at 10: 36/43 / 33/46 / 3/14 | change the estimator, not the threshold: the quantised sigma (table 1) makes every grid value fail; a continuous estimator, re-measured on this set (task M4-15) |
| `noise` z_min (min_blocks 8) | 3 | none in the grid (3-10) | 35/43 at every value; at 10: 35/43 / 31/46 / 3/14 | as above |
| `copy_move` min inliers (verified) | 8 | 8 (7 % already); 0 % first at 32 | at 8: 3/43 / 3/46 / 5/14; at 32: 0/43 / 0/46 / 3/14 | keep 8: 7 % of originals, within 10 % |
| I-011 copy-move gate | parked | 32 inliers for 0 % of originals | finds 3 of the 7 clone edits there (2 scripted, 1 hand clone); the other two hand clones are not found at any floor | stay parked: near 0 % only where most clone edits are lost |

### Table 2: `jpeg_dq` and ghosts

| Reading | Platform | Originals | Re-shared (msg) | Re-shared (social) | Edited | Notes |
|---|---|---|---|---|---|---|
| `periodic` true | Windows | 5/43 (12 %): 3 of 4 iPhone 6, 1 of 4 OnePlus 3, the scan | 18/34 (53 %) | 10/12 (83 %) | 8/14 (57 %) | Median periodicity: originals 0.04, msg 0.18, social 0.28. The iPhone 6 and OnePlus originals score 0.165-0.21, just above the 0.15 threshold. AI JPEGs: 4/20. At 0.22: originals 1/43, msg 12/34, social 7/12. Decision: keep 0.15 (detector evidence only; re-sharing is expected), the iPhone 6 caveat goes to `docs/VALIDATION.md` |
| I-016: with a ghost | Windows | 1/43 (the scan, q* 80) | 11/34: Telegram 11/11, WhatsApp 0/23 | 12/12 | 1/15 (the phone AI erase, q* 80) | I-016 stays parked (false regions on 11 of 12 social re-shares) |
| I-016: with a region | Windows | 0/43 | 1/34 (Telegram) | 11/12 | 1/15, 28 regions | 611 regions on re-shares in all: false regions on 26 % of re-shares, 92 % of the social ones |
| I-016: edit under a top-3 region | Windows | - | - | - | 1/14 | |

### Table 3: watermarks

| Rule | Platform | Real files: matches (must be 0) | Real files: smallest bit errors / limit | AI outputs (PNG): matched / checked, bit errors | AI after re-share: matched / checked | Decision on `max_bit_errors` |
|---|---|---|---|---|---|---|
| `sdxl-diffusers` (48 bits, limit 2) | Windows | 0 (of 104 pictures and 72 keyframes) | 16 (a video keyframe); photos 20 | 2/12: SDXL base 1/2 (0 and 20 errors), SDXL-Turbo 1/10 (0 errors; next best 10, the rest at chance). The reference `imwatermark` decoder gives the same bit errors | 0/10 (WhatsApp) | keep 2: no genuine output misses within the 3-7 drift band (the near misses are 10 or more), and real files stay 16 or more away |
| `flux` (46 bits, limit 2) | Windows | 0 | 17 (a video keyframe); photos 18 | Reference save path (JPEG q95, not PNG): 7/9 with 0 errors, 2 at 18 and 20. Forge outputs: 0/9, as expected (Forge embeds nothing) | not measured | keep 2 |
| `sd-v1` (136 bits, limit 4) | Windows | 0 | 57 (an edited file) | no SD v1 reference output in the set (the Forge SD 1.5 picture carries no watermark) | - | keep 4 (not measured on outputs) |

Hosted generators (by kind; C2PA state, watermark result): Google image, C2PA `Trusted`, `trainedAlgorithmicMedia`, no watermark match; OpenAI image, C2PA `Invalid` with 1 ingredient manifest, no match (state checked in step 7); a Google screenshot, no store, no match; Sora and Runway Gen-3 videos, no match on any keyframe.

Detector plugin scores (median, share >= 0.5 per group): -

### Table 4: run times (seconds, Windows)

| Picture | ela | noise | jpeg_dq | copy_move | aigen | intake (index) | Notes (CPU count) |
|---|---|---|---|---|---|---|---|
| 12 Mpx photo | 1.75 | 1.84 | 1.58 | 1.66 | 1.46 | 1.72 | Phone photo 4608x2592; each a whole `uv run` call, about 1 s of it start-up; 12 CPUs |
| 1080p video (keyframes: 16) | - (2.92, start-up only) | 3.37 (4 workers); 4.09 with `--jobs 1`, so at most 0.26 per keyframe | - (2.61) | 25.88 (4 workers); 27.27 with `--jobs 1`, so at most 1.7 per keyframe | 3.01 | 9.63 | 12 CPUs, default 4 workers. `copy_move` gains almost nothing from 4 workers, and repeated calls on the same machine took 18-94 s (16 keyframes of 8,000 keypoints each, no matches) |

### Table 5, 6: source types and C2PA ingredients

| File (kind) | Platform | Source types (C2PA / XMP) | State | Gate tags printed | Expected (ADR-0022) | Ingredients: `validation_status` codes | Pass? |
|---|---|---|---|---|---|---|---|
| Phone photo, Pixel 10 (signed) | Windows | `computationalCapture` / - | Trusted | `C2PA_CAPTURE` | `C2PA_CAPTURE` | no ingredients | yes |
| Phone generative edit, Pixel 10 Pro | Windows | `algorithmicallyEnhanced`, `compositeWithTrainedAlgorithmicMedia`, `computationalCapture` / `compositeWithTrainedAlgorithmicMedia` | Trusted | `C2PA_AI_EDIT` | `C2PA_AI_EDIT`; no `C2PA_CAPTURE` (a generative edit blocks it), never `C2PA_AI` | 1 `parentOf`: `validation_results` present, `validation_status` none | yes |
| Hosted AI image (Google) | Windows | `trainedAlgorithmicMedia` / - | Trusted | `C2PA_AI` | `C2PA_AI` | no ingredients | yes |
| Hosted AI image (OpenAI) | Windows | `trainedAlgorithmicMedia` / - | Invalid (`signingCredential.expired`, `signingCredential.untrusted`) | `META_AI` | `META_AI` (an AI-created action in a store that is not Trusted) | 1 `parentOf`: `validation_results` present, `validation_status` none | yes |
| Generated pictures with a matching watermark (SDXL base 1, SDXL-Turbo 1, FLUX reference save 7) | Windows | - | - | `WATERMARK_AI` on all 9 | `WATERMARK_AI` | - | yes |
| Controls: SDXL-Turbo at 10/48, FLUX reference save at 18/46 | Windows | - | - | none | none | - | yes |

No file in the set declares `composite`, `compositeCapture`, `compositeSynthetic`, `humanEdits` or
`minorHumanEdits`: those rows of measurement 5 are "not available" (no real signed file with them
was found). B-140: no `SUCCESS CODES` mark on either ingredient.

### Table 7: Linux comparison

| Group | Files | `equal` | Number-only differences | Findings (what differs) |
|---|---|---|---|---|
| original | 43 | 42 | 0 | The signed Pixel 10 photo: `copy_move` finds one unverified pair (9 inliers, floor 8; correlation 0.11) on Windows and none on Linux, with the same OpenCV 4.14.0 and the same 31 matches (RANSAC at the inlier floor). Table 1 moves from 6/43 to 5/43 files with a pair; verified pairs 3/43 on both |
| reshared | 46 | 46 | 0 | - |
| edited | 15 | 15 | 0 | - |
| ai | 45 | 45 | 0 | - (the Linux tables list the `.png` and `-msg.jpg` rows in another order, the shell's sort; values equal) |
| video | 6 | 6 (keyframes paired by position) | 0 | Windows' `forensics` exit 4 on the Runway video (the `\\?\` path race, Follow-ups) does not occur on Linux: every step exits 0 |

Linux container: Ubuntu 24.04, exiftool 12.76, ffmpeg 6.1.1, 12 CPUs, no network, image from
`main` 89c20c6. Times (indicative only): forensics median 3.6 s on originals, as on Windows.

### Table 8: B-134 loosenings

| Pair | Same photo? (fact-check / by eye) | Today | With (a) | With (b) | PSNR today | Cells |
|---|---|---|---|---|---|---|
| 63 accepted copies of C1-C6 (crop, resized, near_duplicate, edited; M3-08 and M3-16 runs, repeats dropped) | yes (engine copies the matcher accepts) | unchanged | unchanged (all 63) | unchanged (all 63) | - | - |
| C1, Getty preview (fact-check copy) | yes | `different` (pixels_differ) | `different` | **`crop`** | 18.79 | 9/9 (detail 9) |
| C3, Earth Observatory picture (fact-check copy; the two EO addresses serve the same bytes) | yes | `different` (pixels_differ) | `different` | **`crop`** | 12.48 | 6/9 (detail 6) |
| C3, nasa.gov copy (fact-check copy, stored turned 180 degrees) | yes | `different` (not_aligned) | `different` | `different` | - | - |
| C4, four fact-check copies (YouTube thumbnail, the Guardian, kidok, khmernews) against the video's keyframes | yes (by the fact-check; the pre-screen doubted the Guardian and khmernews pictures) | `different` (3 not_aligned, 1 pixels_differ at 11.03 dB) | `different` | `different` | - | - |
| C2, AutoWeek picture (fact-check copy) | yes | not available (`robots_disallowed` in the M3-08 fetch) | - | - | - | - |
| 6 neighbouring ISS frames of Maysak, 3 pairs | no | `different` (2 not_aligned, 1 pixels_differ at 12.54 dB) | `different` | `different` | - | - |
| C3 subject against 3 ISS frames, and against frame 4 (a close-up of the eye from the same pass) | no | `different` (not_aligned) | `different` | `different` | - | - |
| Flat grey walls, two phones, 3 pairs | no | `different` (not_aligned) | `different` | `different` | - | - |
| Grey sea and sky, three phones and places, 3 pairs | no | `different` (2 not_aligned, 1 pixels_differ at 15.29 dB) | `different` | `different` | - | - |
| Night fog with street lights, two places | no | `different` (not_aligned) | `different` | `different` | - | - |
| Mist over the River Wye, two places | no | `different` (not_aligned) | `different` | `different` | - | - |
| Two dark misty shots of one street lamp | no | `different` (pixels_differ) | `different` | `different` | 25.06 | 2/9 (detail 6) |

16 look-alike pairs, 63 accepted copies, 8 fact-check copies compared (C2's not available). No
look-alike reaches a pixel class with either variant; no accepted copy changes class.

Decision: (a) stay parked: it moves no copy. (b) meets the adoption rule: no look-alike passes it,
and it moves two fact-check copies (C1 Getty at 18.8 dB, 9/9 cells; C3 Earth Observatory at
12.5 dB, 6/9 cells) from `different` to `crop`. Maintainer's decision (2026-11-12): (a) stays
parked (I-015); (b) adopted, after the B-106 fix and with about 50 look-alike test pairs that must
all stay `different` (task M4-14).

### Table 9: B-105 keyframes

| Input | Platform | Keyframes | `pts_s` | Reasons | Scenes covered (of 5) | Blurred mid-pan | Pass? |
|---|---|---|---|---|---|---|---|
| V2 phone video | Windows | 8 (M3-08: 4) | 0.0, 4.444, 8.889, 13.333, 17.777, 22.221, 26.666, 31.11 | `first` + 7 `fill` (no `scene` trigger) | 4 of 5: window and desk (x3), TV corner wall, doorway (x2), door with sticker; missed: the mirrored wardrobe (14-16 s) | 1 (17.8 s, between the wardrobe and the doorway); 13.3 s slightly blurred | no: 4 of 5 (M3-08: 2 of 5) |
| V2 phone video | Linux | 8 | the same 8 times | the same | the same 4 of 5 (frames at the same times) | the same | no: as on Windows |

### Table 10: B-106 `near_threshold`

| Case | Cited rows | Flagged (Windows / Linux) | Rows whose class differs between platforms | Of them unflagged | Notes |
|---|---|---|---|---|---|
| C1 | 3 (Linux replay board: 3, its third another copy) | 0 / 1 (Linux: lis-isl.org `crop` 29.12 dB, flagged) | 1: the BBC copy, cited on Windows: `crop` 29.69 dB with the tone map (gain 1.17, offset 15.6) on Windows, `different` (pixels_differ) 19.12 dB without it on Linux | **1 (flagged on neither)** | The M3-08 B-106 row: it still changes class, and `near_threshold` misses it. The flag checks PSNR and region margins, not whether the tone-mapped fallback is admitted, which decides this pair (Windows: 9/9 grid cells, step 8) |
| C2 | 2 | 0 / 0 | 0 | - | `crop` 39.34 dB on both |
| C3 | 2 | 1 / 1 | 0 | - | cameralabs.org `crop` 28.11 / 28.09 dB, flagged on both |
| C4 | 1 | 0 / 0 | 0 | - | imgur `resized` 35.57 dB on both |
| C5 | 0 | 0 / 0 | 0 | - | The boards cite no match row |
| C6 | 1 (Linux: 1, another copy) | 0 / 0 | 0 | - | Windows cites glbimg.com `crop` 31.51 dB, Linux theasian.asia `crop` 36.16 dB |

All candidates of both re-matches, paired by image URL: 61 shared, 1 class differs (the BBC copy
above), 5 flagged on each platform. Every cited row keeps its cited class on its own platform.

## Follow-ups

Issues found and the tasks or backlog items created for them.

Where they go (maintainer's decisions, 2026-11-12): the path race, the tables display, the
edit-hit rule and the video `copy_move` time in one fix PR (`fix/m4-06-findings`); B-106 and
B-134 (b) in task M4-14; the noise estimator and the keyframe trigger in task M4-15; both before
M4-99. The other items are recorded for `docs/VALIDATION.md` at the milestone close.

- **`forensics.py` exit 4 on a video keyframe (Windows, intermittent).** Step 2, the Runway
  video: `path is outside the run directory: forensics/maps/5abcaaa9/05d30d2f-noise.png`; three
  keyframe maps were written, the first was refused. Eight reruns on copies of the run all exit 0,
  and the forensics record was then made with one rerun in the same run (the index keeps the exit
  4). Cause, reproduced outside the skill: on Python 3.14.6 on Windows, `Path.resolve()` of a
  path whose folder another process is creating at that moment can return a `\\?\C:\...` path,
  which `RunDir.resolve_inside` does not see as inside the run (`is_relative_to`); 12 of 3,200
  calls in a 4-process stress test. Hits any parallel writer into a new folder (keyframe workers).
  Fix candidate: strip the `\\?\` prefix (or create the folder before resolving) in
  `resolve_inside`, with a test.
- **`forensics_rates.py tables` shows XMP source types as a Python dict.** Intake records them
  as `{text, untrusted}`; `_short` expects a string. Display only (the value for E61 is
  `compositeWithTrainedAlgorithmicMedia`).
- **`noise`: quantised sigma** (table 1, last row): every region on originals comes from a
  picture with `log_mad` 0. Argues for the finer estimator of the M4-01 follow-up before any
  threshold change.
- **Edit hits by very large regions.** Table "edit box under a top-3 region" counts a hit when
  a region covers most of the picture (`noise` on E01: 46 %, E08: 75 %). A hit rule with a
  maximum region share would keep the rate honest.
- **`copy_move` on video keyframes is slow and unstable.** 1080p video, 16 keyframes: 26 s with
  4 workers, 27 s with 1; repeated calls 18-94 s. Each keyframe has 8,000 keypoints and no match,
  so the time is feature extraction and matching, and the workers do not parallelise it. Worth a
  profile before videos get longer.
- **B-106 not closed: a class still flips between platforms unflagged** (table 10). C1's BBC
  copy is `crop` on Windows (tone map applied, 29.69 dB) and `different` on Linux (no tone map,
  19.12 dB), `near_threshold` false on both. The flag covers PSNR and region margins, not the
  admission of the tone-mapped fallback. Diagnosis (same files, Windows and the container): ORB
  supports the geometry on both; the tone fit is alike (gain 1.169 / 1.172); the toned comparison
  reaches 29.69 dB with no region on Windows (`crop`, 1.69 dB above the 28 dB floor, outside the
  1.5 dB band) and 30.38 dB with 2 regions over 0.521 % on Linux (0.02 points above the 0.5 %
  region minimum, so `edited`, which a fallback may not give: the plain `different` is returned).
  `near_threshold` is computed on the returned comparison only, so neither platform flags it.
  Decided fix (M4-14): margins also on the fallback's comparison, a wider PSNR band for
  fallback classes, and no gate tags from flagged rows.
- **B-105 improved, not solved** (table 9): 8 keyframes cover 4 of the 5 scenes (M3-08: 2); all
  but the first are `fill` frames 4.4 s apart, the mirrored wardrobe (14-16 s) falls between two
  of them and the frame at 17.8 s is blurred mid-pan. A cumulative-change trigger (an option of
  B-105) would place a frame per scene.
- **`copy_move` at its inlier floor differs between platforms** (table 7): one unverified pair
  at 9 inliers on Windows only. Harmless today (unverified, and detector evidence only), but it
  argues for a margin, like B-106, if I-011 is ever taken up.
