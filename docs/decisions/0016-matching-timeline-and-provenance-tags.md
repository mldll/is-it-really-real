# 0016. Match classes, archive-backed first-seen times and the provenance tags

- Status: proposed
- Date: 2026-10-30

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
image and assigns exactly one class, first rule that applies:

| Class | Condition (subject S, candidate K, both decoded through `irr_common.media`) |
|---|---|
| `identical` | same sha256 |
| `recompressed` | same pixel size; PSNR(S, K) on luminance >= 30 dB; no local difference (below) |
| `resized` | aspect ratios within 1 %; after resampling the larger to the smaller size, PSNR >= 30 dB; no local difference |
| `crop` | a similarity transform (scale, rotation <= 2°, translation) found by ORB features and RANSAC maps K into S or S into K, the smaller covers 20-95 % of the larger's area, aligned PSNR >= 28 dB over the overlap; no local difference |
| `edited` | S and K align (one of the three geometric relations above) but a **local difference** exists |
| `near_duplicate` | no alignment established, pHash distance <= 8 and dHash distance <= 10 (neither picture flat) |
| `different` | anything else |

**Local difference:** after alignment both pictures are reduced to 512 px on the longer side,
luminance is compared per 16x16 block, and a block counts when its mean absolute difference
exceeds 3 times the median block difference plus 8 (of 255), so global recompression noise is
discounted. A local difference exists when the flagged blocks form a connected region (8
neighbours) covering at least 0.5 % and at most 50 % of the overlap. Above 50 % the pair is not
aligned (`different` unless the hashes say `near_duplicate`). The region's bounding box and a
mask PNG are part of the output.

**Flat pictures** (B-054): a picture whose 32x32 DCT has AC energy below 1e-6 of its DC energy
has no pHash (`phash: null`, `flat: true`); flat pictures can be `identical`, `recompressed` or
`resized` by pixels, never `near_duplicate` by hashes.

Thresholds are provisional (from common practice for PSNR of re-encoded copies and for 64-bit
perceptual hashes) and are measured on real copies in M3-08; a change is a rules change.

### 2. First-seen times (`firstseen.py`, `irr.firstseen/1`)

For each candidate whose class is `identical`, `recompressed`, `resized`, `crop`,
`near_duplicate` or `edited`, `firstseen.py` records:

- `archived_at`: the earliest Wayback capture (status 200) of the candidate **image URL** whose
  digest equals the SHA-1 of the fetched candidate bytes; None if there is none. This is the
  only time the gates use.
- `page_first_archived_at`: the earliest capture of the page URL (shown, not a gate input:
  the page may have changed).
- `declared_published_at`: the page's own publication time from `fetch.py`'s date extraction
  (meta `article:published_time`, JSON-LD `datePublished`, `<time datetime>`), with its source;
  shown and citable as `read` evidence, not a gate input.

The **earliest copy** is the candidate with the smallest `archived_at` among those of a
`NEAR_DUP` class (`identical`, `near_duplicate`, `resized`, `recompressed`, `crop`); ties broken
by candidate ID.

### 3. Tags

- **`NEAR_DUP`** (`irr.match/1` and `irr.firstseen/1`, pointer `/result/candidates/<i>`): the
  candidate's class is `identical`, `near_duplicate`, `resized`, `recompressed` or `crop`
  (unchanged; a firstseen candidate carries its match class).
- **`LOCAL_EDIT`** moves to `irr.firstseen/1` (pointer `/result/candidates/<i>`): the candidate
  is `edited`, has an `archived_at`, and no candidate of a `NEAR_DUP` class has an earlier
  `archived_at`. A local difference alone does not say which picture was changed; an edited
  variant archived before any unedited copy of the subject says the subject is the later one.
  `irr.match/1` keeps reporting the difference without a tag.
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

The conflict check (8.1 step 1) gains a second pair: `ORIGIN_TRACED` together with any of
`C2PA_AI`, `ORIGIN_AI`, `META_AI` on any items → `CONFLICT`, as for `C2PA_CAPTURE`. An
attributed earliest copy says "a person's capture"; an AI tag says the opposite; neither
overrides the other.

### 5. Inputs and tracing (B-047, B-065)

- `irr.match/1` lists among its `inputs` the subject files, the `intake/intake.json` envelope
  (and each `keyframes.json` it used), and every `irr.fetch/1` envelope that lists a candidate
  image, so it traces to the subject and its candidates trace to their fetch. Thumbnails are
  never compared.
- `irr.firstseen/1` lists the `irr.match/1` envelope and the `irr.fetch/1` envelopes it read.
- Neither schema declares an origin; each declares one family (`match`, `firstseen`) and an
  origin resolver (ADR-0015 section 3): the candidate's page URL, or the earliest copy's.

### 6. I-002 stays parked

A signed capture time outside the claim's interval is not made a contradicting gate in M3: no
real recycled file with a trusted capture manifest has been seen (M2-08), and camera clocks
need a tolerance that only real data can set. Trigger unchanged (M3-08).

## Consequences

- EVIDENCE-RULES section 7 states the final conditions of the five tags (the `LOCAL_EDIT` row
  moves to `irr.firstseen/1`, the `ORIGIN_AI` row loses "+ linked `read`"), 8.1 steps 1 and 2
  change (sections 3 and 4 above), and the walkthrough's Q8 is closed at 24 hours. Implemented
  by M3-06 (predicates) and M3-10 (8.1 changes).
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
