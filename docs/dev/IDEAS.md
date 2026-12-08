# Ideas (parked options)

Options that were considered and deliberately **not** planned: they are not needed now, but a
concrete situation could make them worth building. Unlike the backlog in `docs/dev/PLAN.md`
(committed follow-ups, each with the milestone it must be done by), an idea has no deadline
and may never be built.

- Each idea states the problem with a concrete use case, the proposal, why it is parked, and
  the **trigger**: the observation that should bring it back (a validation result, a regression
  case, a decision in a milestone kickoff).
- Milestone kickoff tasks (`Mx-00`) read the ideas whose trigger names their milestone or
  their subject. An idea that is taken up becomes a task or backlog item; mark it
  `Status: taken up in <task>`. An idea that is rejected for good moves to "Rejected" at the
  end, marked `Status: rejected (<who>, <date>: <reason>)`, and is not deleted, so it is not
  proposed again without new facts.
- Adding an idea needs no approval; building one follows the normal task workflow (an `[ARCH]`
  decision if it changes architecture, rules or scope).

Format: `## I-<NNN> <title>` with the fields below (`### I-<NNN>` under "Rejected"). IDs
are never reused.

## I-001 Alias table for platform and service names

- Status: parked (M3-00: stays parked; ADR-0015 derives `domain:` origins from fetched URLs and
  counts one platform as one origin, which this table would refine)
- Origin: M1-02 evidence-auditor finding; discussed with the maintainer on 2026-10-26
- M6-00 (2026-11-20): stays parked; M6-05 records any account or service counted twice under alias names.
- Related: backlog B-013 (origins derived from cited files, M3-00);
  `tests/adversarial/test_board_evidence_attacks.py::test_platform_and_service_aliases_have_one_key`
- M6-05 (2026-11-25): no alias double count in 16 runs; a related case: a syndicated copy of a fact-check review on another domain (a news portal) counts as a second origin of the same review (the agent gave it strength 2 and said it repeats the source); no status changed.
- M6-18 (2026-11-26, review): two domains of one fact-checker (AP `ap.org` and `apnews.com`; Reuters) count as two origins, so two reviews of one publisher give `high` confidence (as for `FACTCHECK_MATCH` before); a publisher entry of the fact-checker table could serve as the alias here.

**Problem.** Origins are typed by the agent. Since the M1-02 follow-up fix, platform and
service names must be words joined by hyphens (`x`, `open-meteo`), which refuses domain and
underscore spellings (`x.com`, `open_meteo`). Aliases are still distinct keys:
`account:twitter/bbcnews` and `account:x/bbcnews` are one account but two origins, and so
are `service:openmeteo` and `service:open-meteo`. Items from them form two groups, so one
source counts twice (EVIDENCE-RULES section 5, invariant I3).

**Use case.** Claim C1 "the photo was taken on 1 March 2026". The only dating evidence is one
post by @BBCNews, found directly and again embedded in a quote-post. The agent records two
`read` items, strength 10 each, one as `account:x/bbcnews`, one as `account:twitter/bbcnews`.

| | Two keys (aliases unresolved) | One key |
|---|---|---|
| Groups for C1 | 2 | 1 |
| Score of C1 | ln 10 + ln 10 = 4.61 | ln 10 = 2.30 |
| Distinct `read` origins | 2 | 1 |
| C1 status (section 8.2) | SUPPORTED | UNVERIFIED |
| Final verdict, if integrity is `AUTHENTIC_CAPTURE` | AUTHENTIC, confidence high | UNVERIFIED |

One post is presented as two independent confirmations. Verdicts that need gate tags
(`OUT_OF_CONTEXT`, `AI_GENERATED`, `MANIPULATED`) still need their tag, which aliases cannot
create; but once the tag is present, a duplicated alias can push a score that was below T over
it (EVIDENCE-RULES sections 8.1 and 8.2), and it can raise any confidence.

**Proposal.** A closed table in `skills/is-it-really-real/data/` mapping aliases to one
canonical name, e.g. platforms `x` <- `twitter`; `youtube` <- `yt`; `telegram` <- `tg`, and
services `open-meteo` <- `openmeteo`. `normalize_origin` replaces an alias by its canonical
name; unknown names are either accepted with a `check` warning or rejected (to decide).

**Why parked.**

- It is world knowledge that must be maintained by hand (new platforms, renames), which the
  maintainer prefers to avoid.
- It only fixes honest spelling variants. An agent can still name one source in two
  unrelated ways (`account:x/bbcnews` and `account:x/bbc-mirror` for the same post); no
  table catches that. B-013 (origins derived from the cited file's recorded URL, domain only)
  addresses both and needs no list: redirects already map `twitter.com` to `x.com`.
- Until then the agent can declare such copies with `board.py origins merge` (M1-04), and a
  wrong merge only lowers independence.

**Trigger.** Reconsider if, after B-013 (M3-00 onwards), regression cases or `[MAINTAINER]`
validation runs (M3-08, M6-05) show the same account or service counted twice under alias
names, or if per-account origins on one platform (`account:` instead of `domain:x.com`) are
needed and cannot be derived from the cited file alone.

## I-002 A trusted capture time or place that differs from the claim contradicts it

- Status: parked (M3-00: stays parked, ADR-0016 section 6; no real recycled file with a trusted
  capture manifest yet)
- Origin: M2-00 (ADR-0013, section 4)
- Related: EVIDENCE-RULES 8.2 (`CONTRADICTED` gates)

**Problem.** A trusted C2PA capture manifest whose signed capture time is 2019 says the photo
was not taken in 2026, but under ADR-0013 it only withholds `C2PA_CAPTURE` from the 2026 time
claim. `CONTRADICTED` needs `EARLIER_COPY`, `CONTEXT_CONTRA` or `FACTCHECK_MATCH`, so the claim
stays `UNVERIFIED` unless an earlier copy is found online.

**Use case.** A recycled photo from a newsroom camera with signed capture, reposted as "taken
today"; no earlier copy is indexed. The signed time alone settles the claim.

**Proposal.** A tag `C2PA_TIME_CONTRA` (and a place counterpart) from `irr.intake/1`: a trusted
capture with a signed, zoned capture time outside the claim's interval by more than a tolerance;
accepted by 8.2 as a `CONTRADICTED` gate.

**Why parked.** A new gate tag is a rules change; M2 first needs real data on how many real
files reach `Trusted` at all (M2-08), and camera clocks are often wrong (the tolerance needs
data).

**Trigger.** M2-08 or M3-08 validation finds trusted capture manifests on recycled media, or
M3-00 designs `EARLIER_COPY` and its tolerance.

M5-00 (2026-11-13): stays parked; M2-08, M3-08 and M4-06 found no recycled file with a trusted
capture manifest, and ADR-0026 adds no intake-based context gate.

## I-003 A composite with AI elements as a manipulation signal

- Status: taken up in M3-11, placed by M3-00 (backlog B-049; direction approved by the maintainer on
  2026-10-27: tag `C2PA_AI_EDIT`, a `MANIPULATED` gate, ADR-0013 section 2); M2-08 found a
  real signed composite (B-049). M4-00 (its other trigger): nothing further; ADR-0021 adds no
  forensic manipulation gate (I-011), and ADR-0022 adds `compositeSynthetic` to the generative
  edits
- Origin: M2-00 (ADR-0013, section 2)

**Problem.** A trusted C2PA manifest declaring `compositeWithTrainedAlgorithmicMedia` (for
example a photo with a generative fill) gets no gate tag: it is neither a capture nor wholly
AI-generated. The signed declaration is strong evidence that the picture was altered.

**Use case.** A press photo edited with a generative fill tool that signs its edits; the report
should say it was altered, while `MANIPULATED` today needs `LOCAL_EDIT` from `match.py`.

**Proposal.** A tag (for example `C2PA_EDIT_AI`) accepted by 8.1 step 3 as a `MANIPULATED`
gate, or a `LOCAL_EDIT`-like reading of the manifest's region-of-interest assertions.

**Why parked.** Needs a rules change and the M3 definition of `LOCAL_EDIT`, and real signed
composites to look at.

**Trigger.** M3-00 (`LOCAL_EDIT`) or M4-00 (manipulation signals), or M2-08 finds such files.

## I-004 `write_output` checks the envelope's run ID

- Status: parked
- Origin: M2-10 (optional follow-up)

**Problem.** `RunDir.write_output` records any envelope it is given, also one whose `run_id`
names another run.

**Use case.** A script that builds its envelope from another run's data would record an output
the board then refuses as an envelope of another run, with a less direct message.

**Proposal.** Refuse an envelope whose `run_id` differs from the run's in `write_output`.

**Why parked.** The board already refuses envelopes of another run, so nothing wrong can be
counted; no script builds envelopes that way.

**Trigger.** A script writes envelopes built from another run's data.

## I-005 Shorter error text for a malformed ledger line

- Status: parked
- Origin: M2-10 (optional follow-up)

**Problem.** A malformed line of `.irr/outputs.jsonl` is reported with pydantic's validation
text on stderr, as invalid envelopes are; the ledger is untrusted, so that text can echo
whatever the line holds.

**Use case.** An agent reads stderr of a run whose ledger someone edited.

**Proposal.** Report the line number and the failing field names only.

**Why parked.** The text is bounded and goes to stderr, not into outputs; no case of harm.

**Trigger.** Ledger or envelope errors reach an agent from untrusted runs.

## I-007 Engine crawl dates or declared page dates as gate times

- Status: parked
- Origin: M3-00 (ADR-0016 section 2, "Alternatives")

**Problem.** `EARLIER_COPY` uses only a Wayback capture of the image URL whose digest matches
the fetched bytes. TinEye's `crawl_date` and a page's declared publication date are ignored by
the gates, so an earlier copy that the Wayback Machine never stored cannot decide
`OUT_OF_CONTEXT`.

**Use case.** A news photo from 2019, on a regional site never archived as an image, found by
TinEye with a 2019 crawl date, reposted in 2026 as new.

**Proposal.** Accept a TinEye crawl date (a third party's record, but of a page that may have
changed) or a declared date older than the claim by a larger tolerance (for example 30 days) as
a weaker `EARLIER_COPY` source, possibly needing two of them from distinct origins.

**Why parked.** Both can be wrong in ways the board cannot check (a page edited later, a
backdated article), and M3 has no real data on how often archive captures are missing.

**Trigger.** M3-08's archive-cost table shows that many genuine earlier copies have no
digest-matched capture.

## I-008 Save Page Now for pages the skill relies on

- Status: parked
- Origin: M3-00 (ADR-0014 decision 6)
- M6-00 (2026-11-20): stays parked (ADR-0027, "Alternatives considered"): the report links the run's own copies and the original URLs; nothing in the verdict needs durable links.

**Problem.** A page cited as `read` evidence can change or disappear after the run; the run keeps
its own copy, but no third party does.

**Use case.** A report shared with others cites a page that is edited the next day; an archive
capture made during the run would let readers check it.

**Proposal.** An opt-in `fetch.py --archive` that asks the Wayback Machine's Save Page Now 2 to
capture each fetched page (account keys from the environment), and records the capture URL.

**Why parked.** It publishes the URL to a public archive (a privacy decision for the person),
needs an account, and is rate limited; nothing in the verdict needs it.

**Trigger.** M6 report design asks for durable links, or users ask for it.

## I-011 A forensic gate for `MANIPULATED` (copy-move, JPEG ghosts)

- Status: parked
- Origin: M4-00 (ADR-0021 section 3)

**Problem.** `MANIPULATED` needs `LOCAL_EDIT` (an archived unedited original) or
`C2PA_AI_EDIT` (a signed generative edit). A clone-stamped or spliced photo with no earlier copy
online and no manifest stays `UNVERIFIED`, whatever `forensics.py` shows, because forensic
evidence is `detector` kind (cap 3, aggregate ln 5) and never a gate.

**Use case.** A protest photo with a crowd duplicated by clone-stamping; `copy_move` finds a
verified pair (80 inliers, correlation 0.97) and no original exists anywhere.

**Proposal.** A tag `COPY_MOVE` from `irr.forensics/1` for a verified pair above measured
limits (inliers, correlation, area, a distance that excludes repeated textures), accepted by
8.1 step 3 like `LOCAL_EDIT`, possibly only together with a second, independent forensic
reading of the same area; and block-based matching for textureless clones, which keypoints miss.

**Why parked.** No false-positive rate on real photos yet: repeated objects (windows, tiles,
crowds, text) give verified pairs on genuine photos, and a false `MANIPULATED` is a strong,
public claim.

**Trigger.** M4-06 measures copy-move regions on real originals (JPEG ghost regions are
switched off, I-016); a false-positive rate near zero at a useful detection rate on the
maintainer's edited set brings this back.

**Measured (M4-06).** Verified pairs at 8 inliers on 3 of 43 real originals (a wallpaper print,
sign text, a screenshot) and 3 of 46 re-shares; 0 % of originals first at 32 inliers, where 3 of
the 7 clone edits are still found (two hand clone-stamp retouches are missed at every floor). The
maintainer kept it parked (2026-11-12). One unverified pair at 9 inliers appeared on Windows and
not on Linux with the same OpenCV (RANSAC at the inlier floor), so a gate would need a margin
above its floor, as rows near a limit have in `match.py` (B-106). New trigger: a rule that
excludes repeated real patterns, measured on a set with more clone edits.

## I-012 A bundled open AI-image detector

- Status: parked
- Origin: M4-00 (ADR-0021 section 7)

**Problem.** The detector plugin interface (M4-05) runs only detectors the person installs, so
most runs have no AI-detector evidence at all.

**Use case.** A person without any detector checks a viral picture with no metadata, no
watermark and no earlier copy.

**Proposal.** Bundle (or download on first use) one open-weights detector with a published
false-positive rate, run on CPU, as a default plugin.

**Why parked.** Model downloads and `torch`-class dependencies in an otherwise small skill;
detectors are unreliable on real news photos (13-40 % false positives, research section 1) and
their evidence is capped at 3 anyway; choosing one would read as an endorsement.

**Trigger.** M4-06 (or later validation) measures an open detector with a false-positive rate
under 5 % on the maintainer's real set, or users ask for one. (M4-06 ran without a plugin.)

**Before building.** `cdn-lfs.huggingface.co` (on the cloud allow list) answered the proxy with
502 from a cloud session in M4-00 (an upstream failure, not a refusal): check where Hugging Face
serves model files from before a task depends on a download.

## I-013 Learned watermark decoders (TrustMark, Stable Signature, Video Seal)

- Status: parked
- Origin: M4-00 (ADR-0021 section 6)

**Problem.** `aigen.py` reads only the `dwtDct` watermark of open reference code. Generators
increasingly embed learned watermarks that survive recompression, and some publish decoders
(Adobe TrustMark, MIT; Meta's Stable Signature and Video Seal research code). SynthID has no
public offline decoder.

**Use case.** An image from a service that embeds TrustMark next to a C2PA manifest that a
platform stripped.

**Proposal.** One `aigen.py` rule per open decoder, with a model file of recorded sha256, giving
`WATERMARK_AI` like the `dwtDct` rules.

**Why parked.** Each needs a model download and an inference runtime (ONNX or `torch`), and the
false-positive behaviour of each decoder on real photos is unknown.

**Trigger.** A real case where a learned watermark would have been the only AI signal, or a
decoder that runs without a model download.

## I-014 Online AI-image detection services as detector plugins

- Status: parked (maintainer, 2026-11-06, M4-00 review: local plugins only in M4)
- Origin: M4-00 (ADR-0021 section 7)

**Problem.** `aigen.py --detector` runs only local plugins (`network: false`). A person who pays
for a commercial detection service cannot record its opinion through the skill.

**Use case.** A newsroom with a subscription to a detection API wants its score next to the
skill's own evidence for a viral picture.

**Proposal.** Allow a manifest with `network: true`, behind `aigen.py --allow-upload`, sending
only a metadata-free copy, with the service's host on the cloud allow list and its key as a
network secret, as reverse-search API mode does (ADR-0014).

**Why parked.** The evidence would be `detector` kind supporting only `H:ai_generated` (cap 3,
never a gate), so its value is a hint; the costs are an upload to a third party, traffic outside
`irr_common.http` (no cache, no request log, no offline replay), per-image fees and keys, and
detectors' measured false positives on real news photos (13-40 %, research section 1).

**Trigger.** A detection service measured on the M4-06 set (or later validation) with a
false-positive rate under 5 % on real photos, or users asking for it.

## I-015 Looser match safeguards: detail-only grid cells, a non-linear tone curve

- Status: parked; measured in M4-06 and M4-14 (ADR-0023 section 4.1 as amended on 2026-11-12)
- Origin: M4-10 (B-134)

**Problem.** `match.py` rejected genuine copies in M3-08: NASA's copy of C3 reached `crop` at
31.2 dB through the tone map but its matching points lay in 3 of the 4 required grid cells
(black space has no detail); NASA's other rendering uses a non-linear tone curve with 8.8 %
clipped pixels, which a linear map cannot fit (12.5 dB).

**Use case.** A recycled space or night photo whose only archived copy is a re-rendering by its
publisher.

**Proposal.** (a) Count only grid cells where the subject's overlap has detail in the spread
rule; (b) fit a monotone non-linear tone curve instead of the linear map.

**Why parked.** Both loosenings also help look-alikes: neighbouring frames of one ISS time-lapse
reached about 22.5 dB in M3-08, and M3-16 C3's doubtful `crop` (31.2 dB, tone-mapped) may be one.
A false `EARLIER_COPY` gives a false `OUT_OF_CONTEXT`; a missed copy gives `UNVERIFIED`.

**Trigger.** M4-06's measurement (`scripts/dev/match_variants.py`, M4-12): a loosening is taken
up only if no look-alike or neighbouring frame reaches a pixel class with it.

**Measured (M4-06, M4-14).** (a) changed no row of 86 pairs. (b) recovered two fact-check copies
(C1's Getty preview at 28.9 dB, C3's Earth Observatory picture at 33.8 dB) and no look-alike of
16 passed, but it hides local changes the linear map keeps (M3-18's dodge, faint-paste and
blown-sky attacks become whole classes) and decides the Earth Observatory copy differently on
Windows and Linux (ORB support over 6 against 3 grid cells). Since M4-14 every row the tone map
decides gives no gate tag (ADR-0023 section 4.3 as amended on 2026-11-12), so (b) could not
support a verdict either. New trigger: a curve that keeps the M3-18 safeguards and a
build-independent support check.

## I-016 JPEG ghost regions, redesigned

- Status: parked (maintainer, 2026-11-09: ghost regions switched off after M4-02;
  ADR-0021, amendment of 2026-11-09)
- Origin: M4-02 (the local reading of `jpeg_dq`)

**Problem.** A splice saved once more keeps the background's earlier compression in its JPEG
"ghost" (Farid 2009: re-saving at the earlier quality changes those blocks least), while the
pasted area lacks it. `jpeg_dq` no longer points at such areas: the specified per-block rule
marked areas of most untouched pictures and found the pasted area in about half the cases.

**Use case.** A photo shared as a high-quality JPEG with an object pasted in, whose background
had been saved at a low quality before, and no original anywhere: a ghost map would show the
agent where to crop and look.

**Proposal.** The candidate measured in the amendment (`scripts/dev/ghost_variants.py`, which
documents each step): per 16 px block the relative dip of the re-save difference at each
quality 55-85; the picture's ghost quality is the one with the largest median dip; no region
at all when that median is at most 0.1; flagged blocks are those whose 3x3-smoothed dip is
below half the median, in components of at least 4 blocks.

**Why parked.** On 16 public real test photos it gave almost no false region on originals and
re-shares, but in the case ghosts are meant for (saved at 60, then 90) it still flagged other
areas on 12 of 16 photos and found the pasted area on 7-8 of 16; resizing, which social
platforms apply, removes the signal entirely. The test photos are small (0.1-0.8 Mpx) and of
unknown history, so real phone photos may behave differently.

**Trigger.** M4-06 runs `scripts/dev/ghost_variants.py` on the maintainer's set: ghost regions
come back (as this candidate, never the M4-02 rule) only with false regions on at most 10 % of
real originals and re-shares and the edit inside a top-3 region on most edited photos that were
not resized.

**Measured (M4-06).** On the maintainer's set the candidate found a ghost on 1 of 43 originals
(the scanned print) but on 11 of 11 Telegram and 12 of 12 social re-shares, with false regions
on 11 of 12 social re-shares (611 regions on re-shares in all), and the edit under a top-3
region in 1 of 14 edited files. The maintainer kept it parked (2026-11-12).

## I-017 Faster `copy_move` on videos

- Status: parked (maintainer, 2026-11-09: worker processes and reuse of earlier results were
  built instead, `fix/forensics-parallel-reuse`)
- Origin: M4-03 (run time of `copy_move` on a video's keyframes)
- M6-00 (2026-11-20): step 1's trigger is decided without it: the agent looks at every keyframe intake made and `forensics.py` runs on all of them (M6-01); stays parked, and M6-05 records video run times.
- M6-05 (2026-11-25): one video in the set, 42.7 s with 13 keyframes: `forensics.py` about 38 s (keyless run) and 14 s (keyed run): under a minute; no video over a minute was met, so the trigger did not fire.

**Problem.** `copy_move` costs about 3.5 s per 1920x1080 keyframe on one thread: SIFT keeps
8000 keypoints (1.6 s) and matches them all against each other (1.9 s; the matching grows
with the square of the keypoint count, the picture size matters little: a 960x540 frame still
took 2 s). With at most 40 keyframes from intake that is about 2.5 minutes per video on one
core; worker processes (`--jobs`, at most 4 by default) bring it to well under a minute
(measured: 8 frames, 20.7 s with one worker, 5.7 s with four), and a second run of the same
run reuses every result.

**Use case.** A long video with many scene changes on a laptop with two cores, or an agent that
runs `forensics.py` once per keyframe it looks at, for whom one minute per run is still too
slow.

**Proposal.** Three further steps, in order of how little they change:

1. **Pick the keyframes.** A `--keyframe N` option (repeatable), and `SKILL.md` telling the
   agent to run `copy_move` on the frames it looks at; copy-move evidence about an area is only
   useful together with an `observed` item on that area. Results stay the same; fewer pictures
   are measured.
2. **Exact matching in numpy.** Chunked squared distances with a partial sort instead of
   OpenCV's brute-force matcher (measured at 8000 keypoints: 0.5 s instead of 1.9 s), or only
   the upper triangle of the self-match. The neighbours are the same in principle, but equal
   distances can come out in another order and BLAS builds round differently, so a few pairs
   can change at the margin (the class of B-106); the tests' tolerances need checking.
3. **Fewer keypoints on keyframes** (for example 4000: about 1.1 s per 1080p frame instead of
   3.5 s). Decoded video frames have less fine detail than photos. This is a threshold change:
   fewer inliers per copy, so small copies can fall under the 8-inlier minimum.

**Why parked.** Worker processes and reuse remove most of the waiting without changing any
result; the remaining steps change what the method sees (2, 3) or what the agent is told (1),
and the real cost on the maintainer's videos is not measured yet.

**Trigger.** M4-06 or M6-05 measures `forensics.py` on real videos taking more than about a
minute with the default workers, or M6-01 decides how the agent chooses frames to look at
(step 1). Step 3 needs the M4-06 measurement of copy-move on real keyframes first.

**Measured (M4-06 and its fix PR).** A 1080p video with 16 keyframes took 26 s with 4 workers
and 27 s with one (repeated calls 18-94 s): per keyframe about 1 s SIFT and 2-4.7 s for the
brute-force 10-NN match of 8,000 descriptors, which the workers barely parallelise. Step 2 as
an exact float64 matrix product gave the same g2NN pairs on 20 of 20 pictures but was not faster
on the maintainer's machine (86 s against 72 s), so nothing changed. The remaining options change
results: fewer features per keyframe (step 3) or an approximate (FLANN) match; either needs a
decision with numbers.

## I-018 Shadow direction as a decisive sun rule

- Status: parked (maintainer, 2026-11-13, as recommended in M5-00 Q2: shadow direction is
  recorded as information only; ADR-0026 section 2)
- Origin: M5-00 (Q2, the row "Shadow direction": not decisive)
- M6-00 (2026-11-20): stays parked; M6-05 records any case a geolocation step or a shadow direction could settle.
- M6-05 (2026-11-25): met in two items where the place, not the time, was in question: a railway cutting (two crash sites about 200 km apart) and a city skyline seen from hills (a capital vs a flat port); neither was settled; the agents tried only an `observed` item and a night `sun` check. Also M6-11's G10.

**Problem.** A photo whose shadows fall to the north-west at the claimed time, when the sun stood
in the south-west, has the wrong time or place, but `context.py sun` records `--shadow-azimuth`
for information only.

**Use case.** A street photo claimed as "Kyiv, 9:00": shadows point east, so the sun was in the
west, which is afternoon.

**Proposal.** A decisive rule when the agent also gives the camera's compass bearing from a map
match (a recorded `irr.*` geolocation step) and the shadow azimuth differs from the sun's
opposite azimuth by more than 30 degrees over the whole claimed interval and circle.

**Why parked.** The agent rarely knows the camera's bearing reliably; a wrong bearing gives a false
`OUT_OF_CONTEXT`.

**Trigger.** M6-05 finds real cases a geolocation step could settle, or a deterministic
bearing source (a map-matching script) exists. (M5-07: no case used a shadow direction.)

## I-019 Weather rules that decide

- Status: parked (maintainer, 2026-11-13, as recommended in M5-00 Q2: weather is information
  only; ADR-0026 section 2)
- Origin: M5-00 (Q2, the rows "Lying snow" and "Rain, clouds, a flood": not decisive)
- M6-00 (2026-11-20): stays parked; M6-05 records any case where the weather contradicts a false claim.
- M6-05 (2026-11-25): weakly met once: frost on a hillside in a photo claimed for late October fits its true January date better; no weather call was made. Elsewhere the weather record was consistent and information only.

**Problem.** A photo showing lying snow claimed for a day that the reanalysis shows warm and
snow-free has the wrong context, but weather never gives a gate tag.

**Use case.** A snowy street photo claimed as "Odesa, 20 May"; Open-Meteo shows 18-25 degrees and no
snow for two weeks.

**Proposal.** `snow-lying` decides when the grid point shows no snowfall and zero snow depth for
the 14 days before and a daily minimum above +5 degrees, for a claimed circle no wider than the
grid cell.

**Why parked.** Hail looks like snow, mountain snow is local, and the grid is 9-25 km; rain, cloud
and floods are local or come from upstream, so a weather rule gives false `OUT_OF_CONTEXT`.

**Trigger.** Real cases (M6-05 or later) show weather contradicting a false claim under the
proposed margins with no false contradiction. M5-07 found evidence against: both weather cases
(a flood, snow) were recycled photos of the same kind of event, and the weather fit the false
claim in both.

## I-020 Open-Meteo subscription for commercial users

- Status: parked (maintainer, 2026-11-13: paid-only services without a free way to test them are
  skipped; ADR-0026 amendment)
- Origin: M5-00 review

**Problem.** Open-Meteo's free service is for non-commercial use only; a newsroom whose site
shows ads must use its paid Professional plan for historical data, which `context.py weather` does
not support.

**Use case.** A commercial fact-checking desk adopts the skill and holds an Open-Meteo
subscription.

**Proposal.** `IRR_OPEN_METEO_API_KEY` sends requests to the subscription host
(`customer-archive-api.open-meteo.com`, inferred from the pricing page, which names
`customer-api.open-meteo.com` for forecasts) with the key in `apikey`, already redacted by
`SECRET_PARAMS`.

**Why parked.** No trial: the path cannot be tested without paying.

**Trigger.** A user with a subscription asks for it and can run the live check.

## I-021 Page dates in trimmed review-page fixtures

- Status: parked
- Origin: M5-09 (follow-up)
- Related: `scripts/dev/trim_factcheck_fixture.py` (`PAGE_METAS`)

**Problem.** The fixture trimmer keeps no `article:published_time` or `article:modified_time`
meta, so a trimmed review page states fewer dates than the live page did (`fetch.py` lists them
among the page's dates).

**Use case.** A test of the dates a fact-check page states, read from a real recording.

**Proposal.** Add both names to `PAGE_METAS`. They name no person.

**Why parked.** No fact-check test reads page dates; the JSON-LD `datePublished` the reviews use
is kept.

**Trigger.** A test needs a recorded page's meta dates.

## I-022 Long opaque file names in the key-shape check

- Status: parked
- Origin: M5-10 (review)
- Related: `scripts/dev/trim_factcheck_fixture.py` (`BASE64_RUN_RE`, `KEY_WORD_RE`)

**Problem.** Picture addresses on some publishers' CDNs end in long opaque IDs (Aos Fatos'
editor uploads: about 100 characters). The privacy check flags a base64-like run only within 40
characters of the word `key`, so such names pass. They are public file names, but a token in a
URL path would look the same.

**Use case.** A recording whose picture address carries a signed token in its path rather than
in a `key=` or `token=` parameter.

**Proposal.** Flag long mixed-case runs in a URL path from hosts outside the page's publisher,
or list known token path forms.

**Why parked.** No recording so far held a token in a path, and a broader rule would refuse
genuine CDN names.

**Trigger.** A recording or a review finds a token in a path segment.

## I-023 A signed capture time outside the claim contradicts it

- Status: parked
- Origin: M6-20 (after the merge; ADR-0030 section 12.1, option (c))
- Related: EVIDENCE-RULES section 7 (`C2PA_CAPTURE`, "Claim-value match"), section 8.2

**Problem.** A `Trusted` capture whose signed time lies outside a time claim (or whose signed GPS
lies outside a place claim) is strong evidence against the claim, but no gate tag reads it: since
ADR-0030 section 12 it keeps its strength against the claim and withholds `SUPPORTED`, yet alone it
never makes the claim `CONTRADICTED`, so the verdict is `UNVERIFIED`, not `OUT_OF_CONTEXT`.

**Use case.** A genuine signed photo taken on 21 November is shared as "20 November"; the signature
answers the question, and the user gets "not decided".

**Proposal.** A contradiction tag (for example `C2PA_CONTRA`) for a claim whose signed values all
lie outside it, under the `C2PA_CAPTURE` conditions for `H:authentic`, counted by 8.2 as
`EARLIER_COPY` is; a margin for clocks set wrong (a camera clock is the signer's, not a time
server's) and for the signature time, which is only an upper bound.

**Why parked.** A new rule with its own margins; section 12 already stops the wrong `AUTHENTIC`.

**Trigger.** A validation or a user case where a signed time outside the claim ends `UNVERIFIED`
and the fact-check says out of context.

## I-024 A web archive's copy of a review page that refuses automated fetches

- Status: parked (M6-12, 2026-11-28)
- Origin: M6-12 tier B, R7 (follow-up F4)
- Related: ADR-0031 "Consequences"; backlog B-254
- M7-00 (2026-11-30): stays parked; M7-06 records each benchmark item whose review refused the fetch (known limit `review-refuses-fetch`, ADR-0033 section 2).

**Problem.** A fact-checker's review page can refuse `fetch.py` (HTTP 403 to automated clients). Its picture then
has no match row, and the review lends no rating, even when the Fact Check API lists it as the review of the very
post being checked.

**Use case.** R7 (M6-12 tier B): the API listed AFP's review "Video shows explosion following strikes in Tel Aviv"
(claim date 2026-03-01), but `factcheck.afp.com` answered 403. The run ended `UNVERIFIED`, while the review decides
OUT_OF_CONTEXT.

**Proposal.** When a listed review page refuses the fetch, `fetch.py` asks a web archive for its latest copy (the
Wayback Machine's availability API, already used by `firstseen.py`), records the archive URL as the page's address,
and lets `match.py` read its pictures and ClaimReview markup as for a live page.

**Why parked.** The site refuses automated clients. Reading its pages through an archive is a policy question (the
project does not get around refusals), the archived copy may lack the picture, and a new page basis needs its own
origin rules.

**Trigger.** Validation runs where a refusing review site decides several items, or a fact-checker that publishes
an explicit policy for archive reads.

## I-025 A skill-content hash in every output record

- Status: parked (M6-12, 2026-11-28)
- Origin: M6-12, the scope of ADR-0031 section 1 after a skill update
- M7-00 (2026-11-30): the trigger's "release process that updates installed skills automatically" is not met: `npx skills update` runs only when the person starts it (ADR-0033 section 5). Stays parked; the install guide of M7-03 says a run does not span an update.
- Related: ADR-0013 section 8, ADR-0031 section 1 ("the re-run instruction", stated costs)

**Problem.** "One skill version per run" is an instruction, not a check. Every output envelope carries
`tool_version` 0.0.1 whatever the build, so `check` cannot tell that a cited record was written by an older skill
build. A script whose algorithm changed while the old record's tags did not goes unnoticed, and a re-added item
after `GATES_CHANGED` may read an old record with new gate code when the agent skips the re-run instruction.

**Use case.** An alignment change (as in M6-19) would now give `crop` where the old record says `edited`. A board
that cites the old record is checked against the new skill without any notice.

**Proposal.** Each script writes a hash of the installed skill's code and data into its envelope's `tools`.
`check` then reports a cited record whose hash differs from the installed one, with the re-run instruction as the
remedy.

**Why parked.** It touches every script's envelope and every recorded fixture. A skill update under a run is rare,
and the re-run instruction covers the cases seen so far.

**Trigger.** A validation or user case where a run spans a skill update and a cited old record gives a wrong
verdict, or a release process that updates installed skills automatically.

## I-026 A platform's AI label in the container metadata

- Status: parked
- Use case: a video downloaded from TikTok carries the container tag `aigc_info={"aigc_label_type":N}`, the
  platform's own AI-content label (B-257's file: `0`). A set label would be an explicit declaration, like the
  metadata statements behind `META_AI`.
- Proposal: `intake.py` records the tag; a value the platform documents as AI-labelled becomes a declaration item.
- Why parked: the values are undocumented, one sample is all there is, and an absent or zero label is not evidence of
  a real capture (ADR-0021 section 6 applies the same way).
- Trigger: an M7-06 benchmark item whose file carries a non-zero value, or published documentation of the field.
- M7-00 (2026-11-30): stays parked; M7-06 records the value of every TikTok file in the benchmark (the trigger moved from M7-01, which no longer runs items).
- M7-06 (2026-12-08): the one TikTok file of the benchmark (bench-dev-0009, B-257's file) carries `aigc_label_type` 0: trigger not met.

## I-027 Rating denials in the ratings table's other languages

- Status: parked (decided by the maintainer on 2026-11-26, M6-18 follow-up 13: English only for now, a stated cost)
- Use case: the `denials` list of `data/factcheck-ratings.json` holds English words, while the `ai_generated` class
  reads five more languages. "Faussement présenté comme généré par IA" and "Fälschlicherweise als KI-generiert
  bezeichnet" give `FACTCHECK_AI`, which can decide `AI_GENERATED` alone (pinned by
  `test_a_denial_in_another_language_still_gives_factcheck_ai`).
- Proposal: add the plain equivalents (fr faussement, à tort; de fälschlicherweise, irrtümlich; es falsamente,
  erróneamente; pt falsamente, erroneamente), read only for AI and edit ratings like the English words.
- Why parked: no real review with such a rating was met; each word needs checking against real ratings of the
  other classes.
- Trigger: an M7-06 benchmark item (or any real run) whose non-English rating denies an AI or edit claim.
- M7-00 (2026-11-30): stays parked; M7-06 records any such rating among the benchmark's reviews (the trigger moved from M7-01).
- M7-06 (2026-12-08): no denial word met. Related: bench-held-0012's German review rates the claim that a genuine photo is AI-manipulated "Falsch", which the table classes `false_context`; with ClaimReview markup and a near-duplicate picture it would tag `FACTCHECK_MATCH` on a genuine photo (the page had no markup). Raised as a rule question in M7-06's follow-ups.

## Rejected

Ideas the maintainer decided against, with the reason and the data behind it. They are not
proposed again unless the facts in "Why rejected" change.

### I-006 Yandex Cloud Search API for reverse image search

- Status: rejected (maintainer, 2026-11-05: Yandex is out of scope for the foreseeable future)
- Origin: M3-00 (ADR-0014 decision 3)

**Problem.** API mode offers TinEye and Google Cloud Vision. Yandex finds copies on Russian- and
Ukrainian-language sites that the two others index poorly.

**Proposal.** A third engine adapter for the official `searchByImage` method of the Yandex Cloud
Search API (service account, API key, billing account; about USD 7.50 per 1,000 searches),
behind `--allow-upload` like the others.

**Why rejected.** Out of scope. 
It also needs a billing account in a jurisdiction Yandex Cloud serves, returns no dates, and `yandex.com` did not answer
from the maintainer's network (M3-08, 2026-11-02). Manual Yandex links stay available in
`revsearch.py links`.

### I-009 Baidu in browser mode

- Status: rejected (maintainer, 2026-11-05, after a test in the M3-16 session: no
  verification checks, but no evidence)
- Origin: M3-14 (ADR-0019 section 2)

**Problem.** Browser mode searches Bing and Google Lens. Baidu indexes Chinese-language pages that
both cover poorly, and Google Lens shows a verification puzzle in most automated searches
(M3-16: 5 of 5).

**Proposal.** A third adapter and parser (`irr_common/engines/baidu_web.py`) for Baidu's image
search (`graph.baidu.com/pcpage`), built like the Bing and Google Lens ones, possibly headless.

**What was tested** (2026-11-05, three M3-08 cases, seven uploads of the metadata-free copy):
- The browser was unchanged, as `browsersearch.py` uses it: installed Chrome, temporary profile,
  nothing that hides the automation.
- Baidu showed no verification check in 7 of 7 uploads, with a window or headless, and
  answered within 2-3 s.
- On two cases its results visibly hold the same photo; on the third it found nothing.

**Why rejected: no evidence comes out of it.** None of Baidu's results reached `match.py` as a
comparable copy:
- Every picture address it gives is its own proxy (`graph.baidu.com`), which ADR-0020 section 4
  drops as an engine thumbnail.
- Its result pages are on Baidu's own domains, rejected by `robots.txt` (zhihu.com, 163.com),
  gone (404), or load their pictures by script.

In the order of ADR-0019 section 9, an engine that always answers but yields no copy would also
end the search before an engine that finds copies.

Other costs:
- uploads go to a service under Chinese law whose terms claim rights in what users provide;
- its results arrive in background requests, which the saved-page replay does not cover.

**Would change if** the earlier copy of a real case is only on Chinese-language pages, and a
rule is accepted that lets engine-hosted thumbnails lead to the pages that carry a picture
(an exception to ADR-0020 section 4).

### I-010 The agent's own browser tool as the default reverse-search provider

- Status: accepted in part (maintainer, 2026-11-25, M6-11: for Google Lens; ADR-0030 section 9); rejected for
  the other engines (maintainer, 2026-11-05, M3-16 session)
- Origin: M3-16 (Lens puzzles in every visible search; browser mode found far fewer earlier
  copies than M3-08's searches)
- M6-11 (maintainer, 2026-11-25): accepted for Google Lens: when the person allows the agent's own browser, Lens
  runs there (no Google check in the person's signed-in browser, against 13 of 13 checks in the `browsersearch.py`
  window in M6-05); the window stays the fallback; Bing keeps `browsersearch.py`. Implemented by M6-17.

**Problem.** `browsersearch.py` reads the engines' default views, which hold mostly similar
pictures (M3-16: Bing 83 of 88 fetched candidates `different`). Google Lens shows a picture
puzzle in most searches.

**Proposal.** Where the agent has a browser tool of its own (for example Claude in Chrome, in
the user's real Chrome), it would search the engines before `browsersearch.py`, which would
become the fallback for agents without such a tool. The agent copies the result pages' links
into a results file for `revsearch.py import`, and `fetch.py`'s page pictures (ADR-0020) spare
it from picking pictures by hand.

**What is known.**
- M3-08 was searched this way, with Claude in Chrome in the maintainer's Chrome. It reached
  `OUT_OF_CONTEXT` in 5 of 6 cases, against one clear earlier copy in 5 cases for browser mode
  alone (M3-16).
- In the user's real browser the agent can use the exact-match views that an automated
  browser cannot read (Bing "Pages with this image", Lens "Exact matches").
- No verification puzzle was recorded in M3-08, but nobody counted them. The user's real
  profile lowers the engines' suspicion but does not rule out a check, and the agent must not
  solve one.

**The costs:**

| | Agent browser | `browsersearch.py` |
|---|---|---|
| Puzzles | likely rare (the user's real profile) | Lens almost always |
| Result quality | high (exact-match views, the agent follows links) | low (similar-picture views) |
| Speed | slow: each step is a screenshot and a model turn, minutes per engine | 15-115 s per engine |
| Tokens | high (screenshots of result pages) | about none |
| Prompt injection | the agent reads third-party pages directly (untrusted text in its context, `CLAUDE.md` rule 6) | the parser reads them; the agent sees only the envelope |
| Privacy | the search is tied to the user's Google account and history | a temporary profile; no linking between searches |
| Reproducibility | the results file is imported, but nothing saves the result page for replay | the saved page replays to the same candidates |
| Availability | only with a connected browser tool that can upload a local file (Claude in Chrome yes; many agents no) | any machine with Chrome, Edge or Chromium |

**Why rejected.** The costs above (speed, tokens, prompt injection, linking searches to the
user's account, no replay, availability limited to some agents) outweigh the better results for a
default.

**Would change if** a measured run (puzzles, minutes, tokens, copies, `EARLIER_COPY` rows on
the M3-08 cases) shows the agent browser far ahead while those costs stay contained, for example
with the agent reading only links and never page text.
