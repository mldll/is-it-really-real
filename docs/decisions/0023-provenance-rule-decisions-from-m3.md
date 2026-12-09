# 0023. Provenance rules after M3: the agent's own items, archives, redirect hubs, pictures without a page, the earliest copy and matching

- Status: accepted
- Approved: maintainer, 2026-11-06 (M4-10, decided item by item in the maintainer's session;
  every item as recommended, B-134 with the measured option)
- Date: 2026-11-06
- Task: M4-10 (implemented by M4-11, M4-12 and M4-13)
- Amended: maintainer, 2026-11-10 (M4-13 audit; sections 3.1 and 3.8, "Amendment" below)
- Amended: maintainer, 2026-11-12 and 2026-11-13 (M4-06 results; sections 4.1 and 4.3,
  implemented by M4-14)
- Amended: maintainer, 2026-11-13 (ADR-0025 sections 3-7): echoes, other web archives, open
  redirects, credits on `same_domain`, every latest timeline in the conflict check
- Amended: maintainer, 2026-12-09 (M7-08; section 4.6, the 5 % margin approved in the task's
  session): a `change` or `fill` frame leaves the nearest sample only when the sharpest within
  0.5 s is sharper by more than 5 %
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md) section 11, 2026-11-26: in sections
  3.2 and 3.3 (B-138 a, b) an overlay row (`overlay: true`) withholds `ORIGIN_TRACED` as an
  `edited` row does
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md) sections 4-5, 2026-11-25
  (implemented by M6-19): in section 3.9 a frame `match.py` sampled near a keyframe counts as a
  keyframe match does; in section 4.3 the RANSAC transform is refined by least squares, and a
  small `edited` residual is near a limit
- Amends: ADR-0015 sections 3-5 (derived origins, merges), ADR-0016 sections 1-3 (classes, the
  earliest copy, the provenance tags), ADR-0018 decisions 1-4, ADR-0020 section 3 (the
  `LOCAL_EDIT` risk of page pictures)
- Backlog: B-088, B-089, B-090, B-091, B-093, B-096, B-098, B-099, B-100, B-105, B-106, B-107,
  B-112, B-127, B-130, B-133, B-134, B-135, B-136, B-137, B-138, B-139, B-151

## Context

M3 left 23 rule and measurement questions, most of them strict xfails of the adversarial suite,
for decision with the numbers of M3-08 and M3-16 (`docs/VALIDATION.md`, M3; the runbooks are at
`git show ed1fba2:docs/dev/validation/`). M4-00 placed them in M4-10 with first leanings; the
maintainer decided them on 2026-11-06 with one use case per item (today, proposed, alternative).
The common thread: the agent's choices (what it fetches, imports, passes to a script or cites)
must not create independence, an earliest copy or an edit that the files do not show, and a
missing lookup or a doubtful match must lower a verdict, never raise one.

## Decision

### 1. Origins and independence

1. **The agent's own items (B-088).** `observed` and `inferred` items always carry `agent`,
   whatever file they cite: the derived-origin step "a fetched file gives its domain" no longer
   applies to them. Three observations citing pages of three sites are one group of the agent's.
2. **A page that repeats the requester's words (B-089).** A `read` quote that occurs in the query
   string or fragment of the fetch item's requested or final URL (percent-decoded, `+` read as a
   space, compared after quote normalisation) is refused (exit 2; `check`: `READ_NOT_FETCHED`);
   so is a quote that contains one of the URL's query parameter values (after decoding), or its
   fragment, of at least 8 letters or digits (the echo quoted together with the page's own words
   around it).
   Paths are not checked: news URLs often repeat their headline, which may be quoted. Remaining
   gap, stated: a page that answers 200 for a missing path and repeats the path (a real 404
   keeps no text, outcome `http_error`).
3. **A fetched picture cited directly (B-133).** A fetched image file (`pages/images/...`)
   cited directly takes the origin and the group label (`irr.match/1` group) of the fetch image
   item that lists it, so one picture counts once (completing ADR-0018 decision 1).
4. **The same bytes fetched again (B-138 d).** An image fetch item whose body sha256 equals that
   of a candidate's picture with a page origin takes that candidate's origin and group, also
   when it was listed again without a page (a second imported candidate, `fetch.py --url`).
5. **An archived page (B-090).** A fetched page whose final URL is a Wayback Machine capture
   (`https://web.archive.org/web/<timestamp>[suffix]/<original URL>`) derives `domain:` of the
   original URL: the archive recorded the publisher's page, it did not publish it. The
   archive's own pages (help, search, calendars) stay `domain:archive.org`.
6. **Copies on two sites dated by one archive (B-130).** Unchanged: two origins. The sites
   published the picture; the archive only dates it.
7. **Redirect hubs (B-091).** A fetch item's redirect (requested URL on one registrable domain,
   final URL on another) is not a merge link when the requested domain redirects to more than
   one other final domain among all `irr.fetch/1` outputs recorded in the run (fetch items
   whose final URL stays on the requested domain do not count) (a link shortener, an
   aggregator, an open redirect). Checked at merge time and by `check`; a merge that becomes a
   hub merge after a later fetch is `MERGE_UNSUPPORTED`, and the remedy is a new run (there is
   no command that removes a merge).
8. **Merges between different frames or areas (B-098).** `irr.match/1` merge links join only
   candidates of the same keyframe, and two `crop` candidates only when their overlap boxes on
   the subject intersect.

### 2. Pictures and their pages

1. **Which page lends its origin to a picture (B-096).** A candidate's picture takes the origin of
   the candidate's fetched page only when at least one holds: the candidate came from a search
   engine (an `irr.revsearch/1` candidate of API mode, or of browser mode from a live search,
   `browser.browser` not null and `params.from_page` null; a record parsed from a saved page with
   `--from-page`, which any file in the run can feed, counts as an import), the page's `image_urls`
   lists the picture's URL (requested or final, after redirects), or the picture's final URL has the
   page's registrable domain. `fetch.py`, which reads the candidate records, writes the basis on
   each image item (`page_origin_basis`: `engine`, `listed`, `same_domain` or null), and `match.py`
   and `firstseen.py` copy it to their rows, because a resolver or predicate sees only the cited
   file. Otherwise the row takes the origin of the picture's own host (decision 2.3), `firstseen.py`
   reads no page credit for it, and it gives no `ORIGIN_TRACED`. Remaining gap, stated: `ORIGIN_AI`
   is still read from such a page's statements (it needs outside corroboration and only lowers to
   `CONFLICT` against a capture). M3-08 measured the cost of a plain "the page must list it" rule: 2
   to 7 genuine copies per case (among them C1's named copy, whose page lists only resized variants)
   and no unrelated picture; engine candidates keep their page origin.
2. **Request role (B-151).** Each `irr.fetch/1` item records whether it was requested as the
   candidate's page or as its image (`requested_as`, additive); only an item requested as the
   page is the candidate's page, in `match.py` and in the resolvers.
3. **A picture whose page was not fetched (B-112).** `irr.match/1` and `irr.firstseen/1` rows of
   a candidate without a fetched page (page refused by `robots.txt`, answered 4xx, not named)
   take `domain:` of the picture's final URL, as `irr.fetch/1` already does (ADR-0018). Such a
   row may give `NEAR_DUP` and `EARLIER_COPY`; as the earliest copy it never gives
   `ORIGIN_TRACED`, whatever the picture's own metadata credits. M3-08 C5 (a 2010 capture of the
   exact bytes behind a page answering 403) becomes citable.

### 3. The earliest copy and the edit tags

1. **The record covers the whole run (B-099).** `ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT`
   from an `irr.firstseen/1` record satisfy a gate only when its `irr.match/1` record lists among
   its inputs every `irr.fetch/1` output recorded in the run (latest ledger line per path) that
   holds at least one fetched image item (`kind: image`, outcome `fetched`), since `match.py`
   compares every such item, also one fetched with `fetch.py --url`; an output with page items
   only (a claim's news page, say) does not count; else
   the item keeps its tags for the conflict check, the verdict lists them as not counting, and
   `check` warns `PARTIAL_TIMELINE`. This is a board rule over the run's ledger, outside the
   predicates (which see only the cited file, I9), applied by `check` and `verdict`, which have
   the run. `match.py` without `--fetch` uses every
   recorded fetch output. `EARLIER_COPY` and `NEAR_DUP` are unaffected: a subset can hide an
   earlier copy, never invent one. M3-08: leaving one fetch output out removed the earliest copy
   in C1, C3 and C4 and replaced it with a 2026 copy in C6.
2. **No earliest copy from a failed lookup (B-138 a).** No `ORIGIN_TRACED` while any `edited`
   or whole-subject candidate of the record is `unavailable` (its lookup failed), as `LOCAL_EDIT`
   already waits (ADR-0018 decision 4).
3. **The later-edit guard (B-138 b).** No `ORIGIN_TRACED` when an `edited` candidate was
   archived no later than the earliest copy, whatever other candidates show (replaces "no
   `NEAR_DUP` candidate archived earlier" in ADR-0018 decision 2 for `ORIGIN_TRACED`).
4. **Same-second ties (B-138 c).** A `NEAR_DUP`-class candidate archived no later than (`<=`)
   the edited variant withholds `LOCAL_EDIT`.
5. **Ties for the earliest copy.** Unchanged: copies that differ and tie give no earliest copy
   (ADR-0018 decision 3; alternative "AI wins" not taken).
6. **http and https (B-107).** Page and image URLs are compared for ties after normalising the
   scheme (`http` = `https`) and dropping default ports; M3-08 C2's tie disappears.
7. **Page pictures give no `LOCAL_EDIT` (B-139).** A row with a `page_image_index` (a picture
   `fetch.py` took from a page's own list, often an `og:image` social card with a logo or a
   "Fake" stamp, M3-16 C2) never gives `LOCAL_EDIT`. Cost: a real edit found only as a page
   picture gives no tag. Remaining risk, stated: a stamped copy named directly by an engine or an
   import.
8. **A cited timeline that shows an earlier copy (B-100, `EARLIER_COPY` part).** The final
   verdict `AUTHENTIC` is withheld (verdict `UNVERIFIED`, integrity reported as a secondary
   finding) when any `irr.firstseen/1` record cited by an item of the board holds a
   `NEAR_DUP`-class candidate with an `archived_at` more than 24 hours before the `start` of a
   time claim of the board; the note names the record, the candidate and the claim ("cite it
   against C<n>"). A verdict-time board check: it adds no evidence and only lowers a verdict.
9. **Video subjects (B-127).** A candidate matching one keyframe may give `EARLIER_COPY` (that
   footage existed earlier). For a video subject no earliest copy gives `ORIGIN_TRACED` (a still's
   credit names who published the still, not the video); `ORIGIN_AI` is kept. A video made later
   from an old still is then reported `OUT_OF_CONTEXT`, not `MANIPULATED`.
   *Amended by ADR-0030 section 4 (M6-19):* a candidate that matches no keyframe is compared
   with frames sampled every 0.25 s within 2 s of the keyframe nearest to it by perceptual hash
   (at most 17); a match to such a frame (`keyframe: null`, `sampled_from`, `frame_time_s`)
   counts as a keyframe match does: it may give `EARLIER_COPY`, and its record is a video's
   (no `ORIGIN_TRACED`).
10. **Mirrored copies (B-137, first part).** A candidate with `mirrored: true` is never the
    earliest copy for `ORIGIN_TRACED`; it still gives `NEAR_DUP` and `EARLIER_COPY`.

### 4. Matching and keyframes

1. **Rows without a pixel class say why (B-134).** The limits and the safeguards of ADR-0016
   section 1 and M3-18 stay. Every row classed `different` gets `unmatched_reason`:
   `not_aligned` (no allowed transform), `pixels_differ` (aligned, PSNR under the limits),
   `region_too_large` (aligned, the difference covers more than 50 %), `safeguard_rejected` (a
   fallback reached a class but the spread rule or the tone fit refused it) or
   `no_keyframe_near` (video: no keyframe close to the candidate). `different` means "not
   confirmed as the same photo", and the report says so. Two loosenings are measured in M4-06
   on the M3-08 and M3-16 files plus look-alike pairs (neighbouring ISS frames, similar skies,
   fog): (a) a spread rule that counts only grid cells where the subject has detail (M3-08 C3's
   nasa.gov copy failed by one cell over black space), (b) a monotone non-linear tone curve
   instead of the linear map (C3's other NASA rendering). Each is adopted only if no look-alike
   or neighbouring frame passes it; otherwise it stays parked (`docs/dev/IDEAS.md` I-015).
2. **A pure reduction is not an edit (B-135).** For a candidate reduced below scale 0.75, a
   whole class from the area-reduced comparison is preferred over a plain `edited`.
3. **Near a limit (B-106).** A row whose class was decided within 1.5 dB of its PSNR limit, or
   within 0.2 percentage points of the 0.5 % region minimum, gets `near_threshold: true`; the
   board does not read it, the report shows it (as amended on 2026-11-12: also every row the
   tone map decided or refused, and such a row gives no gate tag; "Amendment (2026-11-12, M4-14)"). Windows and Linux OpenCV builds differ by up to
   1.3 dB (M3-08), documented in `docs/DATA-SOURCES.md`. M4-12 counts how many rows cited in
   M3-08 would carry the flag; "no gate tags from such rows" is the alternative kept for that
   count. *Amended by ADR-0030 section 5 (M6-19):* RANSAC's transform is refined by a
   deterministic least-squares fit on its inliers, repeated until the inlier set is stable, and
   the classes are decided on the refined transform; an `edited` row that is no border overlay,
   whose differing blocks cover at most 1.5 % of the overlap while the PSNR outside them meets
   its copy class's limit, is also near a limit (the Linux replay of M6-05 R1: `crop` on
   Windows, `edited` on Linux).
4. **Accepted limits (B-136).** Clustered inliers on tone-changed copies, edits hidden in clipped
   highlights, the contrast-1.3 margin, a centre watermark with corner logos, a wide patterned
   border: accepted and listed in `docs/VALIDATION.md`; revisited with M6-05.
5. **Mirror and low-contrast questions (B-137, other parts).** A symmetric picture's mirror
   classed `edited`, and low-contrast pictures of different scenes reaching 30 dB, stay strict
   xfails; trigger: a real case.
6. **Keyframes across pans (B-105).** `keyframes.py` adds maximum-gap fill: while two
   consecutive keyframes (scene, first or fill) lie more than 5 s apart, a frame at the middle
   of the gap is added, up to `--max-frames`; the perceptual-hash deduplication runs after. The
   M3-08 pan video (35.6 s, 5 scenes, 4 keyframes covering 2) would get about 8 frames.
   As amended on 2026-11-13: a `change` frame when the view has drifted by 0.7 of the
   frame ("Amendment (2026-11-13, M4-15)"); as amended on 2026-12-09, a `change` or `fill`
   frame leaves the nearest sample only for one sharper by more than 5 % ("Amendment
   (2026-12-09, M7-08)").

### Amendment (2026-11-10, M4-13)

The M4-13 adversarial audit found two ways around sections 3.1 and 3.8 that the text allowed;
the maintainer decided both (Fix A of each, as recommended) and kept the three smaller readings
of section 3.1 below.

1. **A recorded fetch output is never replaced (section 3.1).** Use case: the agent retries
   `fetch.py` with the same candidate list after some downloads failed; meanwhile the older copy
   answers 404. The default output name follows the URL list, so the retry overwrote the first
   output, the older copy's item became `http_error`, and every timeline, also one made honestly
   without `--fetch`, lost it while its picture stayed in `pages/images/` (`AUTHENTIC` instead of
   `UNVERIFIED`). Decision: `fetch.py` writes a repeated call to `pages/fetch-<sha8>-2.json`
   (then `-3`, ...) and refuses an `--out` naming a path the ledger records as a fetch output
   (exit 4), so the earlier output stays recorded and required. Alternatives not taken: require
   every fetched picture file to be compared (one dead link makes a run `UNVERIFIED` for good);
   read every ledger line ever written (the old bytes are gone, so any overwrite poisons the
   run).
2. **A failed lookup of a near-duplicate holds `AUTHENTIC` (section 3.8).** Use case: the
   credited copy is archived after the claimed time; a blurred repost (`near_duplicate`)
   archived years earlier gets `unavailable` (CDX outage, rate limit, offline cache miss). B-138
   a waits only for candidates that could be the earliest copy or an edit, and B-100 read only
   dated copies, so a network failure gave `AUTHENTIC`. Decision: `AUTHENTIC` is also withheld
   while a cited `irr.firstseen/1` record holds a `NEAR_DUP`-class candidate whose lookup failed
   and the board has a time claim with a value (a note names the record and the candidate: run
   `firstseen.py` again). `none` and `digest_mismatch` are answers and do not hold it. Alternative
   not taken: widen B-138 a to every `NEAR_DUP` class (also blocks event-only boards, and lets a
   cited timeline with a failed lookup pass beside a signed capture).
3. **Readings of section 3.1 kept.** An image item must be `fetched` with a body to need
   covering (what `match.py` compares); a recorded fetch output that cannot be read as recorded
   (missing, changed, reached through a link, malformed) must be covered (fails closed); an
   intact output of another run need not be. `firstseen.py` compares the statement-rules hash
   only across the fetch outputs its candidates come from, since page-only outputs are now
   `match.py` inputs.

### Amendment (2026-11-11, M4-12)

Implementing section 4 and its adversarial audit raised three questions; the maintainer decided
each as recommended.

1. **B-135 replaces only an aliasing-sized `edited` (section 4.2).** Use case: a small viral
   copy against its much larger archived original. A pure reduction can leave one aliasing
   region of about 0.54 %, so the plain comparison gave a false `edited` (a false `LOCAL_EDIT`
   risk). The audit found the opposite case: a change of only the finest detail (a zero-mean
   pattern of period 4 subject pixels: smoothing, sharpening, grain or halftone in one area)
   is one plain region of 2.7-4.8 % and vanishes after area reduction, so replacing every plain
   `edited` made an edited copy `crop`, giving `NEAR_DUP` and `EARLIER_COPY` instead of
   `LOCAL_EDIT`. Decision: the area-reduced whole class replaces a plain `edited` only when its
   one region is at most `MIN_REGION + NEAR_REGION` (0.7 %, the band `near_threshold` marks); a
   larger region stays `edited`. Alternatives not taken: require the area-reduced comparison to
   show a trace where the plain region lay (a new, unmeasured threshold); accept the case as a
   limit. Flip side: an aliasing region above 0.7 % stays `edited`, as before M4-12 (M4-06
   measures how often).
2. **`no_keyframe_near` only when no keyframe lies over the candidate (section 4.1).** A
   keyframe within the near-duplicate hash limits already makes a row `near_duplicate`, so
   "no keyframe within the hash limits" was true of every `different` row of a video and hid
   the other reasons. Use case: a thumbnail between keyframes needs more keyframes
   (`no_keyframe_near`); a recoloured frame that lies over keyframe 3 but is refused by a
   safeguard is the same frame in another rendering (`safeguard_rejected`, keyframe 3).
   Decision: a video row is `no_keyframe_near` when every keyframe is `not_aligned` (and none is
   within the hash limits); otherwise it carries the reason and keyframe of the keyframe whose
   comparison came closest.
3. **No `region_too_large` reason (section 4.1).** A block is flagged only above 3 x the median
   block difference + 8, so it lies above the median and at most half the blocks can be
   flagged: "more than 50 % flagged" never occurs (nor does section 1's "above 50 % the pair
   counts as not aligned" of ADR-0016, which no class depended on). Decision: the reason is
   dropped (no record ever held it); a large overlay reads `pixels_differ` (several regions) or
   `edited` (one region). The reasons are `no_keyframe_near`, `not_aligned`,
   `safeguard_rejected`, `pixels_differ`, in that order. Alternatives not taken: a bounding-box
   or "more than half the blocks differ by 8 levels" definition (neither separates large
   overlays from separate pastes or heavy recolours).

### Amendment (2026-11-12, M4-14)

M4-06 measured section 4 on real files on Windows and in the Linux container; the maintainer
decided on 2026-11-12, and M4-14's measurements refined two points.

1. **Rows near a limit give no gate tag (section 4.3, B-106).** The alternative kept for M4-12's
   count is taken. M4-06 found C1's BBC copy (M3-08's B-106 row) still `crop` on Windows and
   `different` on Linux with `near_threshold` false on both: the tone-mapped comparison had no
   flagged region at 29.69 dB on Windows and two regions over 0.521 % of the overlap on Linux,
   and the flag was computed on the returned comparison only. With the tone curve the C3 Earth
   Observatory copy had ORB support over 6 grid cells on Windows and 3 on Linux. So the
   tone-mapped fallback depends on the build beyond any margin: `near_threshold` is also true
   for every row the tone map decided, refused (`safeguard_rejected`) or nearly reached (PSNR
   within 1.5 dB of the floor and flagged blocks no more than 0.7 %), with or without a class.
   A row or earliest copy with `near_threshold: true` gives none of `NEAR_DUP`, `EARLIER_COPY`,
   `LOCAL_EDIT`, `ORIGIN_TRACED` and `ORIGIN_AI`; it still withholds every tag it withheld before
   (B-138 conditions), and merge links are unchanged. A hash-only `near_duplicate` is flagged
   only when the tone map refused or nearly reached the pair (another build can give it a pixel
   class). Cost: a genuine copy found only through the tone map supports no verdict; the
   report still shows it, marked "near a limit". A flagged row also withholds on every build
   (maintainer, 2026-11-13, after the evidence-auditor found the BBC copy withholding as `crop`
   on Windows and not at all as `different` on Linux): a flagged `different` row is dated by
   `firstseen.py` and counts as a copy wherever copies withhold: it can be the earliest copy
   (then no `ORIGIN_TRACED` or `ORIGIN_AI`), an earlier copy withholds `LOCAL_EDIT`, an
   unavailable one withholds `LOCAL_EDIT` and `ORIGIN_TRACED`, and a cited timeline showing it
   before a time claim withholds `AUTHENTIC` (section 3.8). Cost: a picture the tone map nearly
   matched but that is another photo can withhold a correct tag.
   A flagged row never lifts a conflict (maintainer, 2026-11-13, after the evidence-auditor
   showed it withholding `ORIGIN_AI` or `LOCAL_EDIT` against `C2PA_CAPTURE`): where it is the
   reason one of them may be withheld, the item shows `NEAR_LIMIT_HOLD`, which the conflict
   check reads as that tag and which never corroborates an AI declaration; it decides no
   verdict and satisfies no gate. The hold is deliberately broad (any flagged row in the
   record, at an `edited` candidate, or at the earliest copy when a candidate carries an AI
   statement): a second audit found that "what if" readings of one build miss cases.
2. **The monotone tone curve stays a measurement switch (section 4.1, B-134 (b)).** The
   maintainer adopted it on the M4-06 numbers (two fact-check copies recovered, no look-alike
   passing), conditional on the B-106 rule above and on look-alike tests. M4-14 found, before
   switching it on: (a) it hides local changes the linear map keeps: M3-18's adversarial cases
   (a dodge over more than half the frame, a faint paste under it, a bright object in a sky
   blown out in a brighter copy) become whole classes, which would give `NEAR_DUP` and
   `EARLIER_COPY` instead of no class or `edited`; (b) it decides the C3 Earth Observatory copy
   differently on Windows and Linux; (c) under item 1 every row it decides is flagged, so it
   could not support a verdict anyway. It stays measured, not used (`docs/dev/IDEAS.md`
   I-015), until a curve that keeps the M3-18 safeguards is found; confirmed by the maintainer
   on 2026-11-13.

### Amendment (2026-11-13, M4-15): a keyframe per scene of a pan

M4-06 measured section 4.6 on the M3-08 pan video (35.6 s, five scenes): 8 keyframes, all but
the first `fill` frames 4.4 s apart, covered four scenes; a short scene between two fill frames
(a wardrobe, 14-16 s) was missed and one frame was blurred mid-pan. The maintainer decided
(2026-11-12) the alternative this ADR had kept: a cumulative-change trigger. `keyframes.py` now
follows the view's drift on small grey frames (128 px square, 4 per second, at most 2,000 per
video): the shift between consecutive samples (phase correlation) is summed, and a `change`
frame is planned when it reaches 0.7 of the frame since the last planned frame (first, scene,
change). A drift of a sum of jitter cannot reach it on a still shot; a scene cut restarts it.
Fill frames still close gaps over 5 s. A `change` or `fill` frame then moves to the sharpest
sample within 0.5 s (variance of the Laplacian), so a gap can reach 5.5 s; the shift across a
scene cut does not count as drift. On the pan video: 11 keyframes (2 duplicates
dropped), the five scenes each covered, the frames on the fastest part of the pan the sharpest
within 0.5 s. `irr.keyframes/1` frames gain the reason `change`.

### Amendment (2026-12-09, M7-08): the same keyframe times across ffmpeg builds

M7-06 replayed two held-out videos on Linux (Ubuntu 24.04's ffmpeg 6.1.1) after their Windows
runs (ffmpeg 9.0.2): the first and scene frames were the same, the `change` and `fill` frames
were not (33 against 34 frames on one video, 16 against 14 on the other). M7-08 found two
causes:

- **The small grey frames differed.** Both builds decode the videos to the same luma, but the
  conversion to gray expands TV-range luma to full range, and the two builds do it by
  different formulas (up to 8 grey levels on a bt709 AV1 video). The motion pass now names
  every choice ffmpeg would make for itself and stays in YUV:
  `fps=fps=<rate>:round=near,scale=128:128:flags=area+accurate_rnd+bitexact:in_range=pc:out_range=pc,format=yuv420p,extractplanes=y`.
  Its frames were byte-identical on the two builds for both videos and for synthetic H.264
  (full and TV range, 10-bit) and VP9 videos. An RGB video is converted to YUV by the build's
  own coefficients (one grey level apart on 0.2 % of pixels in M7-08).
- **Near-ties in sharpness.** The sharpest sample within 0.5 s won by 0.2 % and 0.1 %, so a
  tiny difference between builds moved a fill frame by 0.5 s. A `change` or `fill` frame now
  keeps the sample nearest to its planned time unless the sharpest sample within 0.5 s is
  sharper by more than 5 % (`SHARP_MARGIN`); then it moves to the nearest sample within 5 % of
  the sharpest (the earlier on a tie of distance). Basis: before the filter was pinned, one
  sample's sharpness differed by up to 2.3 % between the builds; 5 % is about twice that. On
  the two videos the margin kept 9 of 35 frames at the nearest sample (sharpest 0.5-4.8 %
  sharper); the moves it still makes are 5-52 % sharper on one video and 1.3-26 times on the
  other (motion blur).

The thresholds stay (0.7 of the frame, 5 s gaps, 0.5 s window). With both changes the two
videos give the same keyframe times, reasons and perceptual hashes on both builds (36 and 13
frames); PNG bytes still differ, as the frames are converted to RGB by each build. What can
still differ is listed in `docs/dev/validation/README.md`, "Comparing the platforms".

## Consequences

- Imported result lists lose the page origin for pictures their pages do not list; engine
  candidates are unaffected. Some genuine copies of M3-08 (imported by hand) would carry their
  host's origin: `EARLIER_COPY` stays, `ORIGIN_TRACED` from them is lost.
- Archived copies whose page could not be fetched become citable for `EARLIER_COPY` (M3-08 C5
  would reach `OUT_OF_CONTEXT`).
- The provenance tags that rest on "the earliest copy" need a timeline built from the whole run
  and every lookup answered; a partial or flaky run gives `UNVERIFIED` until `match.py` and
  `firstseen.py` are re-run.
- `AUTHENTIC` for a video subject needs a signed capture.
- Schemas, all additive (major versions unchanged): `irr.fetch/1` items gain `requested_as` and
  (image items) `page_origin_basis`; `irr.match/1` rows gain `page_origin_basis`,
  `image_final_url`, `unmatched_reason` and `near_threshold`; `irr.firstseen/1` candidates and
  the earliest copy gain `keyframe`, `mirrored`, `page_image_index`, `page_origin_basis` and
  `image_final_url`, copied from the match rows, so that the predicates and resolvers, which see
  only the cited record, can apply sections 2 and 3. `keyframes.py` gives more frames for
  long shots without cuts.
- `docs/EVIDENCE-RULES.md` sections 3, 4, 5, 7, 8, 9 and 10 change in M4-11 and M4-13 (PRs wait
  for the maintainer's check that the text matches this ADR); the strict xfails named in those
  specs become passing tests.

## Alternatives considered

Each was shown to the maintainer with its use case:

- B-089: also refuse quotes found in the URL path (blocks quoting headlines).
- B-091: one-step merges, each origin mapped to at most one other (arbitrary for aggregators).
- B-096: "the page must list the picture" for every candidate (loses about a third of genuine
  copies in M3-08).
- B-099: `match.py` always reads every fetch output, without a board rule (a record made before
  a later fetch would still count).
- B-100: only document the limit and rely on `SKILL.md`.
- B-105: a cumulative-change trigger (better targeted; needs every frame's scene score and a new
  threshold); adopted on 2026-11-13 as the view's drift ("Amendment (2026-11-13, M4-15)").
- B-106: no gate tags from rows near a limit (kept for M4-12's count; adopted on 2026-11-12,
  "Amendment (2026-11-12, M4-14)").
- B-134: keep the limits without a reason field; or loosen the spread rule and the tone map now
  (risks a neighbouring frame giving a false `EARLIER_COPY`, as M3-16 C3's doubtful match).
- B-138: "AI wins" a tie for the earliest copy.
