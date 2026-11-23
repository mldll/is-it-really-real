# 0021. Forensic signals are capped detector evidence of the subject; open generator watermarks are an unsigned AI declaration

- Status: accepted
- Approved: maintainer, 2026-11-06 (M4-00 review, in the maintainer's session): sections 1, 2,
  4-6 and 8 as proposed; section 3 with forensic evidence for `H:manipulated` only (option 2 of
  three); section 7 with local plugins only and their evidence for `H:ai_generated` only (both
  amended below)
- Amended: maintainer, 2026-11-09 (after M4-02): section 5, `jpeg-dq` keeps its global reading
  only; its local reading, JPEG ghosts, is switched off (see "Amendment of 2026-11-09" below)
- Amended: maintainer, 2026-11-12 (M4-06 results): section 5, the `noise` estimator and its
  threshold (see "Amendment (2026-11-13, M4-15)" below)
- Amended: maintainer, 2026-11-13 (ADR-0025 sections 1 and 2): no `detector` item has target
  `H:authentic`; section 7's plugin target binds `detector` items
- Amended: maintainer, 2026-11-12 (M4-06 results): sections 4-6, the other thresholds measured
  and kept (see "Amendment (2026-11-12, M4-06)" below)
- Date: 2026-11-06
- Task: M4-00 (implemented by M4-01 to M4-05 and M4-07)
- Stand: ADR-0004 (gated verdicts), ADR-0007 (gate items), ADR-0011 (declared families and
  origins, decision 7), ADR-0013 sections 7-8 (`META_AI` corroboration, one skill version per
  run), EVIDENCE-RULES sections 3-8
- Backlog: B-039, B-094; ADR-0011 decision 7 for `forensics`
- Amended by: [ADR-0029](0029-open-notes-and-two-origin-ai.md), 2026-11-23 (section 6: an
  unsigned AI signal needs supporting gate items from two distinct origins, one outside, instead
  of an outside origin that no AI-tag carrier has)

## Context

M4 adds pixel forensics (`forensics.py`: error level analysis, noise residual, JPEG double
compression, copy-move) and AI-generation signals (`aigen.py`), plus an optional interface for
third-party AI-image detectors. Three facts frame the design:

- **Forensic methods have high false-positive rates on ordinary photos.** Error level analysis
  lights up edges, text and saturated areas; noise levels change with exposure and denoising;
  every re-shared photo is double-compressed; repeated structures (windows, tiles, crowds) look
  like copy-move. Their value is pointing at regions worth a closer look, not deciding.
- **AI-image detectors are unreliable on real news photos.** NewsGuard (May 2026) found five
  leading tools labelled authentic conflict photos as AI-generated 13.33 % of the time, one tool
  40 % (`docs/research/verification-landscape.md`, section 1). EVIDENCE-RULES section 4 already
  caps `detector` items at 3 each and ln 5 together per target and direction, and invariant I2
  says detector-only evidence never gives `AI_GENERATED` or `MANIPULATED`.
- **Intake already reads every AI declaration in the file's metadata and C2PA store**
  (`C2PA_AI`, `C2PA_AI_EDIT`, `META_AI`, M2 and M3). The `aigen.py` line of the original plan
  ("AI signals from metadata/C2PA") predates that; a second script reading the same metadata
  would add nothing and, by ADR-0013 section 7, could not corroborate it.

What the file itself can still say, deterministically and offline, beyond intake: an invisible
watermark that a public generator's reference code embeds with an open algorithm. The
`invisible-watermark` package (MIT, <https://github.com/ShieldMnt/invisible-watermark>, method
`dwtDct`) is used with fixed payloads by the Stable Diffusion v1 reference script (the bytes
`StableDiffusionV1`, <https://github.com/CompVis/stable-diffusion/blob/main/scripts/txt2img.py>),
by Hugging Face Diffusers for SDXL (a 48-bit message,
<https://github.com/huggingface/diffusers/blob/main/src/diffusers/pipelines/stable_diffusion_xl/watermark.py>)
and by the FLUX reference code (a 48-bit constant whose two leading zeros `bin()` drops, so 46
bits are embedded, <https://github.com/black-forest-labs/flux/blob/main/src/flux/util.py>), all
read on 2026-11-06. The decoder needs only a colour conversion, a one-level Haar transform and
a per-block maximum, so it ports to numpy and OpenCV without the package (which requires `torch`
and `opencv-python`, which clashes with `opencv-python-headless`). Anyone can embed the same
payload in a real photo with the open encoder, as anyone can write AI metadata; and
recompression, resizing or cropping usually destroy it, so its absence means nothing.

## Decision

### 1. Three schemas that measure only the subject

- `forensics.py` writes `irr.forensics/1`; `aigen.py` writes `irr.aigen/1` (watermark checks)
  and, only when a detector plugin is named, `irr.detectors/1` (plugin results, a separate
  envelope so no plugin score can be cited under the `computed` family `watermark`). All three
  measure the subject (or a video subject's keyframes) and nothing outside it, so all **declare
  origin `subject`** (`register_origin`); `irr.forensics/1` counts in its own group,
  `irr.detectors/1` in the group of `irr.aigen/1` (`group="irr.aigen/1"`). Everything one group
  measures counts once per target and direction (EVIDENCE-RULES section 5): the four forensic
  methods of one record are one group, the watermark checks and detector plugins of one subject
  another. The detector cap applies across both.
- **B-094 closed by rule:** every production schema declares an origin or registers an origin
  resolver (a repository test over every schema with any registration, predicates, families,
  origins or resolvers, and over the `SCHEMA` constants of the skill's scripts), and a `read` item quoting a recorded output of
  a production schema with neither is refused (`READ_NOT_FETCHED`). No schema is affected
  today; the rule stops a future one from lending a typed `domain:` origin to a quote.

### 2. Forensic families are detector families (B-039)

- The families `ela`, `noise`, `jpeg-dq` and `copy-move`, like `ai-detector:<name>` already,
  require kind `detector` wherever they are used (also on `irr.test/*` schemas): refused at add
  time as another kind (exit 2).
- New registration `register_detector_families(schema, families)`. A `detector` item citing an
  envelope of a production schema must name one of the detector families that schema declares
  (refused at add time, `FAMILY_UNDECLARED` in `check`); a production schema without detector
  families cannot be cited as `detector`. `irr.forensics/1` declares `ela`, `noise`, `jpeg-dq`,
  `copy-move` and no `computed` families; `irr.aigen/1` declares `computed` family `watermark`
  and no detector families; `irr.detectors/1` declares detector families `ai-detector:<name>`
  (any name) and no `computed` families, so a plugin score can only be `detector` evidence.
- **Detector-only schemas.** A production schema that declares detector families and no
  `computed` families (`irr.forensics/1`, `irr.detectors/1`) can be cited only by `detector`
  items: `computed`, `read`, `observed` and `inferred` items citing it are refused at add time
  (exit 2) and reported by `check` (`DETECTOR_ONLY`). Otherwise a `read` item quoting a string of
  such a record (a plugin's untrusted label, a status) would join the record's group as
  non-detector evidence at strength 10, which the detector cap does not reduce (invariant I3).
  `irr.forensics/1`, `irr.aigen/1` and `irr.detectors/1` are also added to the schemas whose
  recorded outputs a `read` item may not quote (EVIDENCE-RULES section 4, I13): their strings are
  statuses, rule names and plugin text, not facts stated by a source.
- **Side files about the subject.** A `detector` item citing a file that is not a production
  envelope (a tool the agent ran itself) keeps an agent-typed origin and its family label,
  except for files the run holds about the subject itself, which carry the derived origin
  `subject` and the group label of the schema that wrote them (EVIDENCE-RULES section 5, a new
  derived-origin step 4 for `detector` items only, before the `agent` step):

  | Path | Group label |
  |---|---|
  | `input/` (subject files), `intake/thumbs/`, `intake/keyframes/`, `search/upload/` | `schema:irr.intake/1` |
  | `forensics/maps/` | `schema:irr.forensics/1` |
  | `aigen/plugin-input/` | `schema:irr.aigen/1` |

  So a map counts in its record's group, not as a second measurement, and the agent cannot add
  one group per typed origin from these files. This is a consistency rule, not a cap: a copy of
  such a file placed elsewhere in the run escapes it, and is still bounded by the detector cap
  (ln 5). `observed` and `inferred` items keep `agent`.
- Consequence: no forensic measurement can be filed as `computed` (cap 20, outside the detector
  cap), closing B-039.

### 3. No gate tags from forensics

`irr.forensics/1` registers no predicate. Forensic evidence adds at most ln 3 per group and ln 5
together to one target and direction and never satisfies a gate.

**Forensic evidence only supports `H:manipulated`.** An item of family `ela`, `noise`,
`jpeg-dq` or `copy-move`, or a `detector` item citing `irr.forensics/1` or a map under
`forensics/maps/`, must have target `H:manipulated` and direction `supports`; any other target
or direction is refused at add time (exit 2; `check`: `DETECTOR_TARGET`). So forensics can:

- support `H:manipulated` next to a gate item (`LOCAL_EDIT`, `C2PA_AI_EDIT`), never alone;
- point the agent at regions to crop and look at (`observed` items, cap 3) and feed the evidence
  image of M6-03;

and it cannot contradict `H:authentic`. A false positive of a method with high false-positive
rates (ELA on a high-contrast edge of a genuine signed photo) therefore cannot take a correct
`AUTHENTIC` away. Considered and not taken: forensics in any direction (a weak false positive
withholds `AUTHENTIC` from signed or traced evidence), and a copy-move gate now (a photo of
identical windows would become `MANIPULATED`).

A copy-move gate is parked (`docs/dev/IDEAS.md` I-011) until M4-06 has measured false
positives on real photos.

### 4. Results rank regions; they do not judge

Each method reports `status` (`ok`, `not_applicable` with a reason, `failed` with a message),
whole-picture statistics, at most 10 **ranked regions** (bounding box in subject pixels, score,
area fraction) and a map or mask PNG next to the envelope (`jpeg_dq` has neither since the
amendment of 2026-11-09 below). No result field says "manipulated",
"fake" or "AI". `--help` and the stdout summary say what a high score does not mean. Thresholds
that select regions were provisional, written in the task specs with their rationale (archived
at milestone close: `git show 54f5813:docs/dev/tasks/`), and measured in M4-06 (amendments
below; `docs/VALIDATION.md`).

### 5. Methods (M4-01 to M4-03)

| Method | Applies to | Measures | Known false positives |
|---|---|---|---|
| `ela` | JPEG subject files | difference to one re-save at a fixed quality, per 16 px block, robust z-score against the picture | edges, text, saturated areas; uniform on pictures re-saved many times |
| `noise` | every picture, also keyframes | local noise level of a high-pass residual on low-gradient pixels, per 32 px block, robust z-score of its logarithm | exposure and focus changes, denoised or smooth areas (sky) |
| `jpeg-dq` | JPEG subject files with a luminance quantisation table | periodicity of the quantised DCT coefficient histograms (double compression with a different first quality); no regions. The local reading, JPEG ghosts (Farid 2009), is switched off (amendment of 2026-11-09) | every re-shared photo (it points at no area); misses a second save at a lower quality and resized copies, so "not periodic" does not mean saved once |
| `copy-move` | every picture, also keyframes | SIFT keypoints matched within the picture (g2NN, Amerini et al. 2011), clustered by RANSAC similarity transforms (`estimateAffinePartial2D`), verified by correlation | repeated objects and textures, symmetric scenes; misses textureless clones |

A video subject is analysed through its keyframes with `noise` and `copy-move`; `ela` and
`jpeg-dq` are `not_applicable` there (keyframes are decoded frames stored as PNG).

### 6. Open generator watermarks give `WATERMARK_AI` (M4-04, M4-07)

- `aigen.py` decodes the `dwtDct` watermark of the U channel with the parameters of
  `invisible-watermark` 0.2.0 and compares the decoded bits with each payload of
  `data/ai-watermarks.json` (SD v1 136 bits, SDXL 48 bits, FLUX 46 bits; each rule names its
  source and the maximum bit errors, provisionally 2 for the 46- and 48-bit payloads and 4 for
  the 136-bit one). The table's sha256 is recorded (`tools.watermark_rules_sha256`); a record
  made with another table gives no tags (ADR-0013 section 8).
- A match gives the tag **`WATERMARK_AI`** on a `computed` item of family `watermark` citing
  `/result/pictures/<i>/watermarks/<j>`. It counts exactly like `META_AI`, an unsigned declaration
  in the file:
  - it decides `AI_GENERATED` only with a supporting gate item of an outside origin that differs
    from every item carrying `META_AI`, `ORIGIN_AI` or `WATERMARK_AI` (8.1 step 2; its origin
    is `subject`, so intake cannot corroborate it, nor it intake);
  - it forms conflict pairs with `C2PA_CAPTURE` and `ORIGIN_TRACED` (8.1 step 1);
  - a predicate error on it holds the verdict (8.3 step 0), and invariant I15 names it.
- A missing match is reported as checked, with the decoded bits and their bit errors; the
  summary says that an absent watermark is not evidence of a real photo.

### 7. Detector plugins: off by default, local only, capped (M4-05)

- No detector is bundled or downloaded by the skill. `aigen.py --detector MANIFEST` runs a
  plugin the person installed and described in a manifest file (`irr.detector-plugin/1`: name,
  version, argument list with an `{image}` placeholder, timeout, `network` flag, optional model
  sha256). It runs through `irr_common.tools` (argument list, no shell, timeout, output limit)
  on a metadata-free PNG copy of the picture, and must print one JSON object with a `score` in
  [0, 1] and an optional `label`. Anything else is that detector's `failed` status.
- **Local plugins only.** The manifest's `network` field must be `false`; `true` is refused
  (exit 2), and `aigen.py` has no `--allow-upload`. The plugin guide states that a plugin must
  not use the network; the skill cannot see what a command does, so this is the person's
  declaration. `SKILL.md` (M6-01) tells the agent never to write a manifest. Online detection
  services (an upload to a third party, traffic outside `irr_common.http` that cannot be
  replayed, per-image fees and keys) are parked as `docs/dev/IDEAS.md` I-014.
- **Plugin evidence only supports `H:ai_generated`.** An item of family `ai-detector:*`, or a
  `detector` item citing `irr.detectors/1` or a copy under `aigen/plugin-input/` (ADR-0025
  section 2: an `observed` item on the plugin's copy of the subject is an observation of the
  subject), must have target
  `H:ai_generated` and direction `supports` (exit 2 otherwise; `check`: `DETECTOR_TARGET`). A
  detector's false "real" can then never help a false `AUTHENTIC`, and its false "AI" adds at
  most ln 3 toward a verdict that needs a gate.
- Results are written to `irr.detectors/1` (`aigen/detectors-<sha8>.json`), `detector`
  evidence of family `ai-detector:<name>` (cap 3, aggregate ln 5), never a gate. The manifest's
  sha256 and the plugin's reported version are recorded.

### 8. No re-run at verdict time (ADR-0011 decision 7)

`board.py verdict` re-runs neither `forensics.py` nor `aigen.py`. Forensics gives no tags; the
watermark predicate reads the recorded result like every other predicate. `report.py` may show
the maps (M6-00 decides, with B-046).

### Amendment of 2026-11-09: JPEG ghosts switched off

**Decision (maintainer, after M4-02).** `jpeg_dq` reports only its global reading
(`periodic`, per-position periods and scores). It gives no regions and no map. The JPEG-ghost
code of M4-02 is removed; its candidate redesign is parked as `docs/dev/IDEAS.md` I-016, with
`scripts/dev/ghost_variants.py` to measure it in M4-06.

**Schema: a deliberate exception to SCRIPT-CONTRACT section 4.** The change breaks `result`:
`JpegDqSummary` loses `dominant_ghost`, `ghost_defined_fraction` and `ghost_flagged_fraction`,
`jpeg_dq` loses its regions, its map and its ghost `params`, and the region direction
`differs` is gone, so an `irr.forensics/1` record written between M4-02 and this amendment no
longer validates. The schema nevertheless stays `irr.forensics/1`: such records existed for one
day, before any release (skill version 0.0.1), in test runs only; no regression case holds
one, and nothing reads them through the model (the board only declares the schema). A bump
would change the board's declarations and `docs/EVIDENCE-RULES.md` for no reader.

**Why.** Ghost regions pointed the agent at the wrong areas far more often than at edited ones,
so they defeated their only purpose (section 4: places to look at, and the evidence image of
M6-03). Measured after M4-02 merged:

- 13 synthetic backgrounds, saved at 60 then 90 (the case ghosts are designed for): with the
  specified rule (local minimum of the normalised curve, depth 0.1, 16 px blocks) the plain
  picture had 20-94 false regions on 11 of 13, and the pasted 128 px patch was found on 2 of
  13. On 6 of 13 the background blocks showed no ghost at all after the second save, and on
  2 more barely any (strong textures, clipped pixels, sharp shapes).
- 16 public real test photos (from the scikit-image, SciPy and OpenCV test sets, 0.1-0.8 Mpx;
  not committed), each as a camera-like original, re-shared at 75, saved at 60 then 90, spliced
  between 60 and 90 (a 96 px patch from itself or from another photo), and spliced then
  resized to 75 % and saved at 85:

  | Case (16 photos each) | Specified rule | Redesign (I-016) |
  |---|---|---|
  | original: photos with a false region | 11 (122 regions) | 1 (4 regions) |
  | re-shared at 75: photos with a false region | 15 (224 regions) | 1 (1 region) |
  | saved at 60 then 90: photos with a false region | 14 (112 regions) | 12 (58 regions) |
  | spliced between 60 and 90: patch found (IoU >= 0.5) | 9 | 7-8 |
  | spliced: photos with other regions too | 14 (97-99 regions) | 12 (48 regions) |
  | spliced, then resized and saved at 85: patch found | 0 | 0 (no region at all) |

The redesign removes most false regions where no ghost is readable, but in the case ghosts
exist for it still flags other areas on 12 of 16 photos (about one region in seven is the
pasted area), and resizing, which social platforms apply, removes the signal entirely. The
global reading kept its value: periodic for all 16 photos saved at 60 then 90, for 2 of 16
camera-like originals (test JPEGs of unknown history), for 9 of 16 re-shares at a lower
quality and 1 of 16 resized copies.

**Consequences.** `jpeg-dq` evidence can still support `H:manipulated` like any forensic family
(sections 2-3); it says only that the file was compressed at least twice. Ghost regions come
back only through I-016, if M4-06 measures a tolerable false-region rate on the maintainer's
real set; until then copy-move, ELA and noise are the methods that point at areas.

### Amendment (2026-11-12, M4-06): the other thresholds measured and kept

M4-06 measured every method on the maintainer's real set (43 camera originals, 46 re-shares,
15 edited files, 45 AI files, 6 videos; `docs/VALIDATION.md`, M4). The maintainer kept: `ela`
`z_min` 6 (a region on 1 of 43 originals); `copy_move` at 8 inliers (a verified pair on 3 of 43
originals, all repeated real patterns); `jpeg_dq` `periodic` at 0.15 (5 of 43 originals; three
iPhone 6 photos and a OnePlus 3 photo score 0.165-0.21; most re-shares, as expected of detector evidence);
the watermark limits 2, 2 and 4 bit errors (no match on 104 real pictures and 72 keyframes, the
closest 16 of 48 bits; every output carrying a payload decoded with 0 errors). The copy-move
gate (I-011, 0 % of originals first at 32 inliers, where most clone edits are lost) and JPEG
ghost regions (I-016, false regions on 11 of 12 social re-shares) stay parked. With this
amendment and the one below, the thresholds of sections 4 to 6 are measured, not provisional
(the SD v1 limit on real files only: no SD v1 reference output was in the set).

### Amendment (2026-11-13, M4-15): the noise estimator and its threshold

M4-06 found `noise` regions on 36 of 43 real camera originals, every one from the quantised
sigma: the median of the integer residual moves in steps of 0.5, so most blocks of a phone photo
shared one sigma, the spread of ln sigma was 0 (floored at 0.05) and one step scored |z| 8 to 36;
no `z_min` from 3 to 10 brought the rate under 81 %. The maintainer decided a continuous
estimator (2026-11-12): the block sigma is now `sqrt(pi / 2) * mean |r|` over the same
low-gradient unclipped pixels. Re-measured on the M4-06 set (sweep, M4-15): at `z_min` 6 with
`min_blocks` 4, 4 of 43 originals (9 %) and 10 of 46 re-shares (22 %) have a region (z 3: 65 %
and 57 %); the edit boxes of the edited set lie under a top-3 region in 0 of 14 at z 6 (1 of 14
at z 5 or below). `NOISE_Z_MIN` is 6. A patch whose noise differs by 2.5 times or more is still a
region; one by 2 times is not. The `not_applicable` fallback the maintainer kept for a missed
target was not needed.

## Consequences

- Forensics cannot move a verdict on its own, by construction; a run that only has forensic and
  detector evidence stays `UNVERIFIED` (I1, I2).
- The four forensic methods of one record count once per target and direction; a second
  `forensics.py` record of the same subject is the same group (`schema:` label, origin
  `subject`).
- An SD, SDXL or FLUX picture saved without recompression can reach `AI_GENERATED` with one
  outside source (the generator's page, a fact-check), like a PNG with generation parameters.
  A real photo with a forged payload gives `WATERMARK_AI`, which a signed capture or a traced
  origin turns into `CONFLICT`, never into `AI_GENERATED` alone.
- Pixel results depend on decoder and encoder builds (libjpeg in Pillow, OpenCV): tool versions
  are recorded; tests assert statuses, region ranks and rounded values, never bytes (as for
  `match.py`, B-106).
- The rules change in sections 3, 4, 5, 7, 8.1, 8.3, 9 and 10 of `docs/EVIDENCE-RULES.md`
  (M4-07; the PR waits for the maintainer).

## Alternatives considered

- **File forensics as `computed`.** Rejected: cap 20 for methods whose false positives are the
  norm; B-039.
- **One group per forensic method** (label = family, not schema). More weight for agreeing
  methods, but they read the same compression history and are not independent; the schema rule
  of ADR-0011 decision 5 is kept.
- **A copy-move or local-ghost gate for `MANIPULATED`.** Parked (I-011): no measured
  false-positive rate yet.
- **`aigen.py` re-reading intake's metadata and C2PA.** Rejected: duplicates intake and, by
  ADR-0013 section 7, corroborates nothing.
- **Watermark matches as `detector` items without a tag.** Possible and smaller, but an exact
  48-bit payload is a declaration like metadata, not a statistical guess; treating it as
  `META_AI` keeps one rule for unsigned declarations.
- **Reuse `META_AI` for watermarks** (as `NEAR_DUP` comes from two schemas). Fewer rule edits,
  but the report would call a watermark "metadata".
- **The `invisible-watermark` package as a dependency.** Rejected: `torch` and `opencv-python`;
  parity is tested on reference images it produced (M4-04).
- **Learned watermark decoders** (TrustMark, Stable Signature, Video Seal) and bundled open
  detectors: need model downloads; parked (I-012, I-013).
