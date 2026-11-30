# 0016. Match classes, archive-backed first-seen times and the provenance tags

- Status: accepted
- Approved: maintainer, 2026-10-30 (M3-00 review, all decisions as proposed)
- Date: 2026-10-30
- Amended: 2026-11-02 (M3-12, approved by the maintainer in the M3-08 review): quarter turns and
  mirrored copies in section 1, step 1
- Amended: 2026-11-03 (M3-18, approved by the maintainer in the M3-08 re-check; the sub-pixel
  refinement, the trimmed tone fit, clipped pixels as bounds and the inlier spread rules approved
  by the maintainer during M3-18 after two evidence audits): area-reduced and
  tone-mapped comparisons in section 1, step 2
- Amended by: [ADR-0023](0023-provenance-rule-decisions-from-m3.md), 2026-11-06 (sections 1-3:
  unmatched reasons, the earliest copy, the edit tags)
- Amended: 2026-11-23 (M6-02, B-142, as ADR-0027 section 3 decided): section 4's reason for the
  `ORIGIN_TRACED` pair said more than the predicate checks; the conflict note now says "the
  earliest copy carries a credit, an AI tag says the media is AI-generated" (a credit can name
  the person who generated an AI work)
- Amended by: [ADR-0029](0029-open-notes-and-two-origin-ai.md), 2026-11-23 (section 3: an
  unsigned AI signal needs supporting gate items from two distinct origins, one outside, instead
  of an outside origin that no AI-tag carrier has)
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md) sections 1-3, 2026-11-25 (implemented
  in M6-18): section 1, a pair that would be `edited` whose one differing region touches the
  border of the overlap and covers at most 5 % of it is `near_duplicate` with `overlay: true`
  (counts for `NEAR_DUP` and `EARLIER_COPY`, never `LOCAL_EDIT`; a row near a limit is never
  re-classed); section 4, `FACTCHECK_AI` forms the pairs `ORIGIN_AI` forms and `FACTCHECK_EDIT`
  the pair `LOCAL_EDIT` forms
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md) section 11, 2026-11-26: an overlay row
  withholds `ORIGIN_TRACED` as an `edited` row does (archived no later than the earliest copy, or
  `unavailable`)
- Amended: 2026-11-25 (M6-14, noted at the M6 close): section 2's `archived_at` may come from
  the original name of a mod_pagespeed picture name (`x<name>.pagespeed.<..>.<hash>.<ext>`):
  `firstseen.py` looks up both names, takes the earlier capture with the candidate's own digest,
  and records the name it used in `archive_url_used`; a failed lookup of either name makes the
  row `unavailable`. The original name is not looked up when another candidate is the same copy
  under that name (every timeline field and the bytes equal; `firstseen.CopyKey`, B-243)

## Context

EVIDENCE-RULES section 7 lists five M3 tags whose conditions "are finalised in the milestone's
`-00` spec": `NEAR_DUP` and `LOCAL_EDIT` from `irr.match/1`, `EARLIER_COPY`, `ORIGIN_TRACED`
and `ORIGIN_AI` from `irr.firstseen/1`. They decide three verdicts: `OUT_OF_CONTEXT` (through
`EARLIER_COPY`), `MANIPULATED` (`LOCAL_EDIT`) and `AUTHENTIC` (`ORIGIN_TRACED`), and `ORIGIN_AI`
decides `AI_GENERATED`. Open items: B-015 (`ORIGIN_AI` needs page text a single-item predicate
cannot see), B-037 (`[ARCH]`: AI tags together with `ORIGIN_TRACED` give `AUTHENTIC` without a
conflict note), B-043 (`EARLIER_COPY` needs a time claim with a value), B-047 (outputs that
measure thumbnails or keyframes must list their envelope as an input), B-054 (pHash of a flat
picture is noise), the walkthrough's Q8 (tolerance 24 h, finalised here) and idea I-002 (a
signed capture time contradicting the claim).

Facts that shape the conditions:

- A page's own publication date is a statement by the page: it can be wrong, backdated, or
  refer to an article that was later edited to include the picture. A web archive capture is a
  third-party record of what a URL returned at a time.
- The Wayback Machine CDX API returns, per capture, the timestamp, status and `digest`, the
  base-32 SHA-1 of the captured payload (DATA-SOURCES, checked in M3-00). A capture of an image
  URL whose digest equals the SHA-1 of the bytes fetched now shows that those exact bytes were
  served at that time.
- A capture of a page URL shows that the page existed, not that the picture was on it then.
- Pictures are re-encoded by every platform: byte equality between copies is rare, so copies
  are compared by pixels.

## Decision

### 1. Match classes (`match.py`, `irr.match/1`)

`match.py` compares the subject (a still image, or each keyframe of a video) with each candidate
image in three steps, all on both pictures decoded through `irr_common.media`.

**Step 1, geometry.** The relation is established without looking at differences: `same_size`
(equal pixel size), `scaled` (aspect ratios within 1 %, compared after resampling the larger to
the smaller), or `similarity` (a similarity transform, rotation at most 2°, found by ORB features
and RANSAC with at least 25 inliers, mapping one picture into the other; the smaller covers at
least 20 % of the larger's area). The output records whether the candidate covers the whole
subject (`covers_subject`: the subject lies inside the candidate) or only part of it.

**Turned and mirrored copies** (amendment, M3-12). Recycled pictures are often republished
turned by a quarter turn or mirrored: two of the five copies that fact-checks named, found while
preparing M3-08, were turned by 90 or 180 degrees. When step 1 does not lay the candidate over
the subject (no relation, or more than 50 % flagged, or a PSNR of the unflagged blocks below
28 dB), the candidate is tried again: turned upright when the ORB transform shows it turned by a
quarter turn (within the same 2°), then mirrored left to right (and turned upright if needed).
An attempt is used only when it lays the pictures over each other. Steps 2 and 3 then measure
the candidate as turned and mirrored back, so a turned whole copy is `recompressed` or `resized`
like an upright one. The output records `quarter_turns` (0-3, counter-clockwise) and `mirrored`.
An orientation change is not a local difference: it never gives `edited` by itself. Other angles
stay unaligned.

**Step 2, local difference.** On the aligned overlap, reduced to 512 px on the longer side,
luminance is compared per 16x16 block; a block is flagged when its mean absolute difference
exceeds 3 times the median block difference plus 8 (of 255), so global recompression noise is
discounted. A **local difference** exists when the flagged blocks form one connected region (8
neighbours) covering at least 0.5 % and at most 50 % of the overlap; its bounding box and a mask
PNG are part of the output. Above 50 % the pair counts as not aligned. Two or more separate
regions are not a local difference: such a pair falls to `different` unless the hashes say
`near_duplicate` (a known limit: two separate pastes are never `edited`; M3-08 measures it).

**Resampled and tone-changed copies** (amendment, M3-18). The M3-08 re-check (2026-11-03,
`main` at 080ea40) found genuine copies that fact-checks name under the PSNR floors for two
reasons in step 2, not in the thresholds. A candidate several times larger than the subject is
warped with linear interpolation, which skips pixels and aliases: a 918 px screenshot against
its 6616 px original scored 26.4 dB and a 373 px copy against a 2048 px original 25.6 dB
(`different`), and 32.7 and 35.7 dB (`crop`) with the candidate first reduced by area averaging.
The same photograph is also published in renderings with other tones: fitted maps had gains of
0.61 (12.5 dB) and 1.02 with offset -8.9 (27.8 dB, under the 28 dB floor even for laying a
turned copy over), and 30.3 and 30.6 dB (`crop`) after a global linear tone map. So:

1. **Pixel class in one place.** The pixel rows of the step 3 table (`recompressed`, `resized`,
   `crop`, `edited`) are one function (`align.pixel_class`), used by the comparison and by the
   class; the PSNR floors (30 and 28 dB) live with it. `identical` and the hash rows stay in
   `match.py`.
2. **Today's comparison first.** The comparison above ("plain") is computed first. When it
   reaches a pixel class, or has no valid block, it is the result: no fallback is tried, so
   every pair that had a pixel class keeps it and its numbers.
3. **Area-reduced fallback.** For a `similarity` with a scale below 0.75, the candidate is
   first reduced with area averaging to its scale in the subject (`max(1, round(side *
   scale))` per side), and the transform is mapped onto the reduced candidate's pixel centres
   (linear part divided by the reduction per axis, translation corrected by the half pixel the
   reduction moves). ORB's transform is accurate to a few pixels, which on a much larger
   candidate is enough to flag sharp edges (on the synthetic pairs: errors of 0.2 to 6 subject
   pixels; the half-pixel term alone made results worse). So the transform is then refined to
   sub-pixel accuracy by an affine ECC alignment of the warped candidate onto the subject (both
   smoothed as for the warp, reduced to 1024 px, coarse to fine over three levels); a refinement
   that does not converge, moves a corner of the subject by more than 2 % of its longer side, or
   changes the proportions (the candidate-to-subject map stretched by more than the 1 % aspect
   tolerance in one direction, which would lay a squeezed copy over its original) is dropped and
   the unrefined transform used. Then the candidate is smoothed, warped and
   compared as above. On 27 synthetic reductions (factor 3 to 5.2, blur 0 and 3, quality 75 and
   90) the refined comparison gave `crop` with no flagged region (50 to 54 dB) in 26, the
   unrefined one in 1. It is used only when it reaches a whole class (`recompressed`, `resized`,
   `crop`); its `edited` is never used, since a pure resampled copy can show one small aliasing
   region.
4. **Tone-mapped fallback.** Tried when neither gave a class to use, on the area-reduced pixels
   when step 3 applied, else on the plain ones. Over the pixels of the valid blocks of the
   reduced overlap that are not clipped in the candidate (luminance above 2 and below 253),
   `gain = std(subject) / std(candidate)` and `offset = mean(subject) - gain *
   mean(candidate)`, refitted twice without the pixels whose residual lies beyond 3 robust
   standard deviations (median absolute deviation) of the median residual, and at most 8 levels
   from it (so an edit over most of the frame cannot widen the window to keep itself): a local
   edit must
   not pull the map, or after mapping every block differs a little, the median-based block
   threshold rises and the edit is no longer flagged (M3-18 audit). The candidate's pixels
   become `clip(gain * value + offset, 0, 255)`, except that a clipped candidate pixel counts as
   equal when the subject lies beyond the mapped clip level (a blown-out pixel says only that
   the original was at least that bright), and the blocks, regions and PSNRs are computed
   again. It is skipped for a flat candidate and for a gain outside [0.5, 2.0] (the genuine
   pairs measured 0.61 to 1.02); the gain is positive, so an inverted picture is never mapped
   over. It is used only when it reaches a whole class **and** ORB supports the geometry: an
   ORB transform with at least 25 inliers, spread over at least 4 cells (3 inliers each) of a
   3x3 grid of the overlap, so one shared watermark or logo is not enough, and over at least 2
   cells of a 3x3 grid of the overlap without its outer 15 % band, so an overlay a publisher
   puts along the edges of every picture (corner logos, a news ticker) is not enough either; for `same_size` and
   `scaled`, which lay pictures over by size alone, that transform must also have a rotation
   within 2°, and a scale and translation within 2 % of the geometry's (of the scale, and of
   the subject's width and height). This keeps different low-contrast scenes (fog, dusk),
   which a tone map lays over by their gradient alone, out.
5. Otherwise the plain comparison is the result. The fallbacks change the pixels compared, never
   the geometry (relation, scale, rotation, overlap, `covers_subject`, inliers). The output
   records the map used (`tone_gain`, `tone_offset`; 1 and 0 without it) and the PSNR of the
   comparison used.

A pixel class does not say the copies have the same size or tones. Accepted flip sides: an
edited copy that is also much larger, or whose tones also changed, stays as before (mostly
unaligned), so its edit gives no `LOCAL_EDIT`; a pure resampled copy that the plain comparison
already calls `edited` (one aliasing region just above 0.5 %) stays `edited`, a question for
M4-00; a tone-changed copy whose ORB inliers cluster in fewer than 4 cells of the overlap (seen
for a much larger, darker copy of the synthetic scene) stays unmatched, so a shared watermark
cannot lay different scenes over; a clipped copy cannot show what lies beyond its clip, so an
edit hidden there (a bright object in a sky blown out in a brighter copy) is not seen, as the
clipped highlights of a genuine high-contrast copy are not; a copy matched through a fallback is a whole copy like any other and can be the earliest
copy behind `ORIGIN_TRACED` or `ORIGIN_AI`, since a tone or size change does not change what a
picture shows (no gate reads `tone_gain`). Not covered: `edited` through a fallback, non-linear
tone curves, per-channel colour and local tone changes, and reducing the subject when it is the
larger picture.

**Step 3, class** (first row that applies):

| Class | Condition |
|---|---|
| `identical` | same sha256 |
| `recompressed` | `same_size`; no local difference; PSNR over the overlap >= 30 dB |
| `resized` | `scaled`; no local difference; PSNR >= 30 dB |
| `crop` | `similarity`; no local difference; PSNR >= 28 dB |
| `edited` | aligned (any relation) with a local difference; PSNR over the **unflagged** blocks >= 28 dB |
| `near_duplicate` | not aligned, pHash distance <= 8 and dHash distance <= 10, neither picture flat |
| `different` | anything else |

PSNR is luminance PSNR. For a video subject, each candidate keeps the first class of this table
that any keyframe reaches.

**Flat pictures** (B-054): a picture whose 32x32 DCT has AC energy below 1e-6 of its DC energy
is flat; `match.py` ignores pHash for it (`phash_distance: null`), so flat pictures can be
`identical`, `recompressed` or `resized` by pixels but never `near_duplicate` by hashes.
`irr_common.perceptual.phash` itself is unchanged (keyframe deduplication and the intake and
keyframes records keep a hash for every picture); `is_flat` is a separate function.

Thresholds are provisional (from common practice for PSNR of re-encoded copies and for 64-bit
perceptual hashes) and are measured on real copies in M3-08; a change is a rules change.

### 2. First-seen times (`firstseen.py`, `irr.firstseen/1`)

For each candidate whose class is `identical`, `recompressed`, `resized`, `crop`,
`near_duplicate` or `edited`, `firstseen.py` records:

- `archived_at`: the earliest Wayback capture (status 200) of the candidate **image URL** whose
  digest equals the SHA-1 of the fetched candidate bytes (one CDX query filtered by that digest,
  so later matching captures are never missed); None if there is none. This is the only time the
  gates use.
- `page_first_archived_at`: the earliest capture of the page URL (shown, not a gate input:
  the page may have changed).
- `declared_published_at`: the page's own publication time from `fetch.py`'s date extraction
  (meta `article:published_time`, JSON-LD `datePublished`, `<time datetime>`), with its source;
  shown and citable as `read` evidence, not a gate input.

The **earliest copy** is the candidate with the smallest `archived_at` among those that show the
whole subject: `identical`, `recompressed`, `resized`, or `crop` with `covers_subject` (the
subject lies inside it); a tie between copies that differ leaves no earliest copy, and one copy
listed twice keeps its lowest candidate ID (ADR-0018, which replaced "ties broken by candidate
ID"). A `near_duplicate` (hash-only, edits
undetectable) or a crop smaller than the subject (the subject has content the copy lacks, for
example an outpainted border) can give `EARLIER_COPY` but is never the earliest copy that
`ORIGIN_TRACED` or `ORIGIN_AI` speak about.

### 3. Tags

(Amended by ADR-0018: no `LOCAL_EDIT` while a near-duplicate copy is `unavailable`; no
`ORIGIN_TRACED` from a record that shows a later edit.)

- **`NEAR_DUP`** (`irr.match/1` and `irr.firstseen/1`, pointer `/result/candidates/<i>`): the
  candidate's class is `identical`, `near_duplicate`, `resized`, `recompressed` or `crop`
  (unchanged; a firstseen candidate carries its match class).
- **`LOCAL_EDIT`** moves to `irr.firstseen/1` (pointer `/result/candidates/<i>`): the candidate
  is `edited`, has an `archived_at`, and no candidate of a `NEAR_DUP` class has an earlier
  `archived_at`. A local difference alone does not say which picture was changed; an edited
  variant archived before any unedited copy of the subject says the subject is the later one.
  `irr.match/1` keeps reporting the difference without a tag. Known risk: when the subject is
  the original and was never archived as an image, an archived edited variant still tags it;
  the conflict pair of section 4 (`LOCAL_EDIT` with `C2PA_CAPTURE`) covers signed originals, and
  M3-08 measures how often this happens.
- **`EARLIER_COPY`** (`irr.firstseen/1`, pointer `/result/candidates/<i>`): the candidate is of
  a `NEAR_DUP` class, and its `archived_at` is before the target time claim's `start` minus
  24 hours (Q8). Only for a target that is a time claim with a value (B-043): the predicate sees
  the claim value, so a claim without a value, another claim kind, or a hypothesis gets no tag.
- **`ORIGIN_TRACED`** (`irr.firstseen/1`, pointer `/result/earliest`): the earliest copy exists
  and names a creator or credit, read by fixed rules from its page (meta `author`, JSON-LD
  `author`/`creator`/`copyrightHolder`, a credit line matched by
  `data/attribution-rules.json`) or from the candidate image's own IPTC/XMP
  creator or credit fields; and no `ORIGIN_AI` rule matched on it.
- **`ORIGIN_AI`** (`irr.firstseen/1`, pointer `/result/earliest`; B-015): the earliest copy's
  visible page text or image metadata matches a rule of `data/ai-statements.json` (explicit
  statements such as "AI-generated", "created with Midjourney", a platform's AI label).
  `firstseen.py` stores the matched rule and an excerpt of at most 300 characters (untrusted)
  in the record, so the predicate needs no second item. Like `META_AI`, `ORIGIN_AI` decides
  `AI_GENERATED` only with corroboration from another canonical origin (EVIDENCE-RULES 8.1 step
  2 gains `ORIGIN_AI` in the `META_AI` bullet): a phrase on a page can be negated or quoted,
  and rules cannot read context.

### 4. Conflicts (B-037)

The conflict check (8.1 step 1) gains two pairs:

- `ORIGIN_TRACED` together with any of `C2PA_AI`, `ORIGIN_AI`, `META_AI` on any items →
  `CONFLICT`, as for `C2PA_CAPTURE`. The earliest copy carries a credit; an AI tag says the
  media is AI-generated; neither overrides the other. (Amended in M6-02, B-142: the sentence
  read "an attributed earliest copy says 'a person's capture'", which the predicate does not
  check.)
- `C2PA_CAPTURE` together with `LOCAL_EDIT` → `CONFLICT` (the rest of B-049): a trusted signed
  capture says the subject is an unaltered capture, an archived edited variant says it is the
  later, edited one. Without this pair, 8.1's order would let `MANIPULATED` win silently.

### 5. Inputs and tracing (B-047, B-065)

- `irr.match/1` lists among its `inputs` the subject files, the `intake/intake.json` envelope
  (and each `keyframes.json` it used), and every `irr.fetch/1` envelope that lists a candidate
  image, so it traces to the subject and its candidates trace to their fetch. Thumbnails are
  never compared.
- `irr.firstseen/1` lists the `irr.match/1` envelope and the `irr.fetch/1` envelopes it read.
- Neither schema declares an origin; each declares one family (`match`, `firstseen`) and an
  origin resolver (ADR-0015 section 3): the final URL of the candidate's (or the earliest
  copy's) fetched page. `irr.firstseen/1` counts in the `irr.match/1` group, so one candidate
  cited through both schemas counts once (B-065).
- **No re-run at verdict** (ADR-0011 decision 7 asks M3-00 to decide for `match`): `verdict`
  does not re-run `match.py` or `firstseen.py`. `firstseen.py` depends on the network and on the
  archive's state, and `match.py` on the OpenCV build; the ledger, tracing and the sha256 of
  every cited file already stop edited outputs. Whether `report.py` re-runs `match.py` offline
  and compares classes is left to M6-00 (as B-046 for intake).

### 6. I-002 stays parked

A signed capture time outside the claim's interval is not made a contradicting gate in M3: no
real recycled file with a trusted capture manifest has been seen (M2-08), and camera clocks
need a tolerance that only real data can set. Trigger unchanged (M3-08).

## Consequences

- EVIDENCE-RULES section 7 states the final conditions of the five tags (the `LOCAL_EDIT` row
  moves to `irr.firstseen/1`, the `ORIGIN_AI` row loses "+ linked `read`"), 8.1 steps 1 and 2
  change (sections 3 and 4 above), and the walkthrough's Q8 is closed at 24 hours. Implemented
  by M3-06 (predicates) and M3-10 (8.1 changes).
- A candidate whose page was not fetched (an image URL given directly, a page refused by
  `robots.txt`, an API hit without a page) has no derived origin, so it cannot be cited: its
  `EARLIER_COPY`, and an `ORIGIN_TRACED` resting on the image's own credit fields, are lost. M3-08
  counts these.
- `OUT_OF_CONTEXT` needs an archived copy of the image itself. Many genuine earlier copies are
  on pages the Wayback Machine never captured as images; those stay `read` evidence (a declared
  date, strength up to 10) and cannot decide the verdict alone. This trades recall for
  resistance to backdated pages, and M3-08 measures the cost.
- `MANIPULATED` from matching needs an archived edited variant; a local difference against a
  copy of unknown age shows only that two versions exist.
- New data files `data/attribution-rules.json` and `data/ai-statements.json` are part of the
  skill version (their sha256 is recorded in `irr.firstseen/1`, like `ai_rules_sha256`, and a
  change under a run is `GATES_CHANGED`).
- `match.py` adds OpenCV (`opencv-python-headless`) to the skill's dependencies.

## Alternatives considered

- **Declared page dates as gate inputs** (with a larger tolerance): more `OUT_OF_CONTEXT`
  verdicts, but a backdated or later-edited page would decide the verdict alone.
- **Page captures as gate inputs:** a page captured in 2019 may have received the picture in
  2026.
- **`LOCAL_EDIT` from `irr.match/1`** (the current table): tags the subject as manipulated even
  when the subject is the original and the candidate the edited copy.
- **`ORIGIN_AI` alone sufficient** (the current 8.1 step 2): one matched phrase would decide
  `AI_GENERATED`; phrases are negated ("not AI-generated") or quoted in reporting about fakes.
- **A learned similarity model** (CLIP, DINOv2) for matching: better recall on heavy edits,
  but a large download and non-deterministic thresholds; it stays optional re-ranking, never a
  gate input (DATA-SOURCES).
