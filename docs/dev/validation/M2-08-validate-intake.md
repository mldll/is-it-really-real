# M2-08: Validate intake on real photos, AI images and a video

- Status: ready
- Prepared by: Claude, 2026-10-29
- Run by: Maintainer, <date>
- Windows check: `windows` workflow on `main` at `239070e`:
  [run 17](https://github.com/mldll/is-it-really-real/actions/runs/40921845282), green. The
  first run on `main` at `3746d50`
  ([run 15](https://github.com/mldll/is-it-really-real/actions/runs/40917869391)) was red
  (ffmpeg `-autorotate 1`, a `|` in a test file name) and was fixed by PR #49 before this
  runbook. The squash merge of #51 reverted #49 and this runbook; PR #52 restored them, and the
  `windows` workflow on its branch (the tree merged to `main`) is green:
  [run 18](https://github.com/mldll/is-it-really-real/actions/runs/40959551819).

## Purpose

Show that intake measures real media the way the synthetic fixtures say, on native Windows and
on Linux:

- metadata (capture time, GPS, camera, software), AI declarations, the JPEG fingerprint, the
  C2PA state and keyframes come out right on real files;
- the gate tags the board computes from them (M2-07) are the ones ADR-0013 expects;
- how many genuine signed files are **not** `Trusted` against the bundled trust lists (the
  false-negative cost of ADR-0013 section 1), and how many C2PA summaries are incomplete
  (`truncated` or values refused), which now costs the C2PA tags (M2-07 decision);
- what the Pillow fallback loses when exiftool is missing, and how long intake takes per file.

Verdicts on real cases are out of scope (M3 and M6 validations).

## Prerequisites

- The repository checked out on both machines, `uv sync` run once.
  - **Windows:** native Windows with Claude Code, Windows Python and `uv`.
  - **Linux:** a Cowork session or a cloud session with exiftool and ffmpeg.
- A fresh Windows machine (or a Windows user account) **without** exiftool and ffmpeg, for
  step 1.
- Input files. Use your own media, or files published by the generators' providers. Do not
  commit any of them, and in the results name only the kind of file and its source, never
  personal data.

  | ID | Input | How to obtain |
  |---|---|---|
  | P1 | Phone photo without C2PA, with location on | Your own phone camera (JPEG, not HEIC; on iPhone set Settings > Camera > Formats > Most Compatible) |
  | P2 | Photo with a C2PA capture manifest | A camera or phone that signs captures (Leica M11-P/SL3, Sony with C2PA licence, Nikon Z6III with C2PA firmware, Google Pixel 10 camera), or a sample file published by the maker. Skip if none is available |
  | A1, A2, ... | AI images with C2PA from at least two generators that sign their output | For example OpenAI (ChatGPT/DALL-E images), Adobe Firefly, Google (Gemini/Imagen, also SynthID), Microsoft Designer/Bing Image Creator: download the original file the service offers, not a screenshot |
  | D1 | PNG from a local diffusion front-end | AUTOMATIC1111/Forge (`parameters` chunk) or ComfyUI (`prompt` and `workflow` chunks); save the PNG as written |
  | D2 | Picture with IPTC `DigitalSourceType` written by an editing tool | For example a picture exported from Photoshop after a generative fill, or one tagged with `exiftool -XMP-iptcExt:DigitalSourceType=http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia file.jpg` |
  | S1 | Screenshot or re-saved copy of a signed image (A1 or P2) | Screenshot of A1 on screen, or A1 opened and saved again in an image viewer |
  | V1 | Phone video of at least 20 s with scene changes | Your own phone video (MP4 or MOV), panning across a few distinct scenes |

## Steps

The commands are given for PowerShell on Windows and for bash on Linux. `<run>` stands for the
run directory that `board.py init` prints on its `run:` line. Runs go under `irr-runs/`, which
git ignores.

### 1. `doctor.py` on a fresh Windows machine (backlog B-012)

```powershell
uv run skills\is-it-really-real\scripts\doctor.py
```

Follow the `winget install ...` hints it prints for exiftool and ffmpeg. Then open a **new**
terminal (PATH is read at start) and run it again:

```powershell
uv run skills\is-it-really-real\scripts\doctor.py
```

### 2. Intake of each input, on both platforms

Run these for each input file (`<file>` is its path, `<ID>` its ID from the table):

```powershell
uv run skills\is-it-really-real\scripts\board.py init --run irr-runs --subject <file> --context "<ID> validation"
Measure-Command { uv run skills\is-it-really-real\scripts\intake.py --run <run> | Out-Default }
```

```bash
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject <file> --context "<ID> validation"
time uv run skills/is-it-really-real/scripts/intake.py --run <run>
```

Then open `<run>/intake/intake.md`. For the gate tags, also add one evidence item and read the
`gates ...` the board prints after it:

```bash
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target H:authentic --direction supports --kind computed --strength 20 --family c2pa --file intake/intake.json --pointer /result/files/0 --origin subject --why "Intake record of the subject."
```

(Same command on Windows with `\` in the script path.) The line ends with `gates C2PA_CAPTURE`,
`gates C2PA_AI`, `gates META_AI` (several are possible), or nothing when the record shows none.

### 3. The same files without exiftool (Pillow fallback)

Hide exiftool for the current terminal only, check that it is gone, then write a second intake
output into the same runs:

```powershell
$env:PATH = ($env:PATH -split ';' | Where-Object { -not (Test-Path (Join-Path $_ 'exiftool.exe')) }) -join ';'
Get-Command exiftool   # must fail
uv run skills\is-it-really-real\scripts\intake.py --run <run> --out intake/intake-pillow.json
```

```bash
export PATH=$(printf '%s' "$PATH" | tr ':' '\n' | while read -r d; do [ -x "$d/exiftool" ] || printf '%s:' "$d"; done | sed 's/:$//')
command -v exiftool   # must print nothing
uv run skills/is-it-really-real/scripts/intake.py --run <run> --out intake/intake-pillow.json
```

If ffmpeg lives in the same directory as exiftool (winget's `Links` folder), it is hidden too.
In that case add `--no-keyframes` for the video, or skip V1 in this step. Compare
`intake/intake-pillow.md` with `intake/intake.md`.

### 4. Time per file

Note the time of each step-2 intake run (`Measure-Command` gives `TotalSeconds`; `time` gives
`real`). The first run after `uv sync` includes the package setup, so run the first file twice
and note the second time.

## What to check

In `<run>/intake/intake.md` (one table per file) and `<run>/intake/intake.json`
(`result.files[0]`):

- **P1 (phone photo):**
  - `capture time (metadata)` is the time the photo was taken (with its offset when the phone
    writes `OffsetTimeOriginal`);
  - `GPS (metadata)` is within a few metres of where it was taken;
  - `camera (metadata)` names the phone;
  - `JPEG` shows a plausible quality (phones write 80-97; the estimate is the nearest IJG
    quality, not the encoder's setting);
  - `C2PA` reads "no manifest store";
  - no gate tags.
- **P2 (signed capture):**
  - `C2PA state` and `C2PA signer (certificate text)`;
  - `capture time (signed)` and `GPS (signed)` when the device signs them;
  - `C2PA source types` holds `digitalCapture` or `computationalCapture`;
  - `C2PA summary` must not say "incomplete";
  - with `Trusted`, the gate is `C2PA_CAPTURE`; with `Valid`, no gate (the signer is not on the
    bundled lists).
- **A1, A2, ... (signed AI images):**
  - record for each generator its `C2PA state` (`Trusted` or only `Valid`), the signer, and the
    source types (expect `trainedAlgorithmicMedia`);
  - note whether `C2PA generative edit` appears;
  - check `C2PA failure codes` and `C2PA summary`;
  - the gate is `C2PA_AI` when `Trusted` with a complete summary, `META_AI` when only `Valid`.
- **D1 (diffusion PNG):** `AI declarations (metadata)` names `png-parameters` or
  `png-prompt-workflow`; gate `META_AI`.
- **D2 (IPTC source type):**
  - `XMP digital source types` lists the URI;
  - `AI declarations (metadata)` names `xmp-digital-source-type` when the type is
    `trainedAlgorithmicMedia`;
  - gate `META_AI` (none for `compositeWithTrainedAlgorithmicMedia`, which is an edit).
- **S1 (screenshot or re-save):** `C2PA` reads "no manifest store" (or the state changes); no
  C2PA gate. Note anything the copy kept.
- **V1 (video):**
  - `keyframes` gives a count and the path of `keyframes.json`;
  - open the PNGs under `<run>/intake/keyframes/`: one per distinct scene, no near-duplicates;
  - in `keyframes.json`, `pts_s` values are spread over the video;
  - `capped` is false for a 20-60 s video.
- **Both platforms:** the same file gives the same `intake.json` results apart from
  `created_at`, the run ID, `tools.exiftool` and `tools.ffmpeg` versions, and the keyframe
  bytes and hashes (ffmpeg builds differ). Any other difference is a finding.
- **Step 3:** list the fields that are missing or different in `intake-pillow.md`. Expected:
  - fewer metadata tags;
  - no XMP-only fields;
  - AI declarations from PNG chunks still found, XMP ones possibly not.
- **Step 1:** the first run prints the winget hints and exits 1; after installing, it exits 0.

## Results (filled in by the maintainer)

| Input | Platform | Expected | Observed | Pass? | Notes |
|---|---|---|---|---|---|
| doctor before install | Windows | winget hints for exiftool and ffmpeg, exit 1 | | | |
| doctor after install | Windows | all required checks OK, exit 0 | | | |
| P1 phone photo (<phone model>) | Windows | time, GPS, camera, quality plausible; no C2PA; no gates | | | |
| P1 phone photo | Linux | same as Windows | | | |
| P2 signed capture (<device>) | Windows | state, signer; `C2PA_CAPTURE` if `Trusted` | | | |
| P2 signed capture | Linux | same as Windows | | | |
| A1 AI image (<generator>) | Windows | `Trusted` → `C2PA_AI`, `Valid` → `META_AI`; record which | | | |
| A1 AI image | Linux | same as Windows | | | |
| A2 AI image (<generator>) | Windows | as A1 | | | |
| A2 AI image | Linux | same as Windows | | | |
| D1 diffusion PNG (<front-end>) | Windows | `png-parameters` or `png-prompt-workflow`; `META_AI` | | | |
| D1 diffusion PNG | Linux | same as Windows | | | |
| D2 IPTC source type (<tool>) | Windows | XMP type listed; `META_AI` for `trainedAlgorithmicMedia` | | | |
| D2 IPTC source type | Linux | same as Windows | | | |
| S1 screenshot / re-save of <A1 or P2> | Windows | no manifest store; no C2PA gate | | | |
| S1 screenshot / re-save | Linux | same as Windows | | | |
| V1 phone video (<length> s) | Windows | keyframes one per scene, spread, not capped | | | |
| V1 phone video | Linux | same as Windows | | | |
| Pillow fallback, all files | Windows | fields lost: <list> | | | |
| Pillow fallback, all files | Linux | fields lost: <list> | | | |
| Intake time per file (photo / video) | Windows | <seconds> | | | |
| Intake time per file (photo / video) | Linux | <seconds> | | | |

Signed files, summarised (the ADR-0013 section 1 false-negative count):

| Source (generator or device) | Platform | C2PA state | Signer (issuer) | Summary complete? | Gate |
|---|---|---|---|---|---|

## Follow-ups

Issues found and the tasks created for them. Questions already open for M2-08:

- B-012 (winget hints, step 1).
- M2-03 decision 1: the C2PA interim trust list. If several real signers are only `Valid`,
  bundling the ITL is reconsidered.
- M2-03 follow-up: `ACTION_RE` is lowercase-only. Custom actions with capitals in real
  manifests raise `dropped`, which now costs the C2PA tags (M2-07). Note any
  `C2PA summary: incomplete`.
