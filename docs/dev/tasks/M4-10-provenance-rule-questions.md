# M4-10: [ARCH] Provenance rule questions carried over from M3

- Status: done
- Tags: [ARCH]
- Depends on: M4-00 (independent of the M4 forensic tasks)
- Read first: `docs/decisions/0015-fetched-files-and-derived-origins.md`,
  `docs/decisions/0016-matching-timeline-and-provenance-tags.md`,
  `docs/decisions/0018-provenance-rule-fixes.md`,
  `docs/decisions/0020-pictures-of-page-only-candidates.md`, `docs/EVIDENCE-RULES.md` (sections
  4, 5, 7, 8), `docs/VALIDATION.md` (M3), the M3-08 and M3-16 runbooks
  (`git show ed1fba2:docs/dev/validation/M3-08-validate-provenance.md`, `...M3-16-...`), the
  strict xfails named below (`tests/adversarial/`)

## Goal

M3 closed with 23 open rule and measurement questions about origins, merges, the earliest copy
and matching, all targeted at M4-00 (M3-99). They are not part of M4's subject (pixel forensics
and AI signals) and several need the M3-08 and M3-16 numbers read side by side, so M4-00 places
them here as one decision task: one ADR that decides every item (or parks it in
`docs/dev/IDEAS.md` with a trigger), and ready specs for the implementation tasks it creates.
The leanings below are M4-00's first reading, not decisions.

## Deliverables

- ADR-0023 (`proposed`): one section per group below, each item decided with the data behind
  it, or parked.
- Specs (ready) of the implementation tasks, expected: **M4-11** board and resolver rule fixes
  (groups A and B; an EVIDENCE-RULES PR), **M4-12** `match.py` and `keyframes.py` changes
  (group C), each listing the strict xfails it turns into passing tests; `docs/dev/PLAN.md`
  updated with them before M4-06.
- Backlog ticks with pointers to M4-11, M4-12 or the ideas they became.

## The questions

### A. Origins, merges and independence

| Item | Question | Leaning (M4-00) |
|---|---|---|
| B-088 | `observed`/`inferred` items citing fetched pages of several sites form one group per site | always `agent` for those kinds (ADR-0015 section 4's intent); xfail `test_observed_items_on_pages_of_many_sites_count_once_per_site` |
| B-089 | a page that echoes the requested URL (search or 404 page) gives an agent-chosen string the page's domain | refuse a `read` quote that occurs in the fetch item's requested or final URL (after percent-decoding); xfail `test_a_search_page_echoing_the_agents_query_corroborates_meta_ai` |
| B-090, B-130 | a page and its Wayback copy are two origins; two archived copies on two sites from one record count twice although one archive dates both | B-090: an archive page's origin is the archived URL's domain; B-130: keep two origins (the sites published, the archive only recorded) and document it; xfail `test_a_page_and_its_archive_copy_are_two_independent_origins` |
| B-091 | transitive merges let a redirect hub join two independent sites | no merge link from a fetch item whose requested domain links to more than one final domain in the run; xfail `test_a_redirect_hub_merges_two_independent_sites` |
| B-093 | an item added after an upstream re-run never sees the predicate error | an untraced envelope of a schema whose predicate fails on it is a predicate error (verdict held); xfail `test_adding_after_the_upstream_rerun_hides_the_predicate_error` |
| B-096, B-151 | an image and a page are joined by the candidate key alone (typed URLs); an image URL answering HTML counts as a page | join only when the page's `image_urls` lists the image URL (after redirects), with M3-08 step 2.9's numbers; tag the request role in `irr.fetch/1`; xfail `test_an_image_not_on_its_page_gets_no_page_origin` |
| B-112 | an archived copy whose page was not fetched has no origin (M3-08 C5, C3; M3-16 C6) | the `irr.match/1` and `irr.firstseen/1` resolvers give such a row the `domain:` of the picture's final URL (as `irr.fetch/1` does, ADR-0018); it can give `EARLIER_COPY`, never `ORIGIN_TRACED` (no page credits); decided with B-096 |
| B-133 | a fetched image cited directly as a file counts apart from its candidate's rows | it counts in the `irr.match/1` group with the candidate's origin |

### B. The earliest copy and the provenance tags

| Item | Question | Leaning (M4-00) |
|---|---|---|
| B-099 | the earliest copy depends on which fetch outputs the agent passes to `match.py` | `match.py` reads every recorded `irr.fetch/1` output of the run (no subset), and the predicate checks that the record lists them all; xfail `test_the_earliest_copy_does_not_depend_on_which_fetch_outputs_the_agent_passes` |
| B-100 | citing only `/result/earliest` leaves out an `EARLIER_COPY` the record shows | stays a documented limit (predicates do not see time claims, I9); `SKILL.md` (M6-01) has the agent cite every candidate row against the time claim; park the rule part |
| B-107 | one picture under http and https ties with itself (M3-08 C2) | compare page and image URLs after normalising scheme and default port |
| B-138 | `ORIGIN_TRACED` while a lookup that could withhold it failed; a partial crop or `near_duplicate` archived before an edited variant switches off the later-edit guard; an edit archived in the same second as the only unedited copy; an image fetched again without its page counts beside its row; the tie rule | withhold `ORIGIN_TRACED` while such a lookup failed; only whole-subject classes switch off the guard; same second: no `LOCAL_EDIT`; one picture counts once (extend ADR-0018); keep "no earliest copy on a tie" (M3-08 saw one tie, B-107 removes it) |
| B-139 | an overlaid or stamped page picture (M3-16 C2: a fact-checker's copy stamped "Fake", `edited`, 8 %) archived first would give `LOCAL_EDIT` and a false `MANIPULATED` | no `LOCAL_EDIT` from a row with a `page_image_index` (ADR-0020's interim option); measure on synthetic stamped copies; a real case stays wanted |
| B-098, B-127 | match merge links ignore the keyframe; a still of one keyframe dates the whole video | link only candidates of one keyframe whose overlaps intersect; a keyframe still may give `EARLIER_COPY` (the frame existed earlier) but not `ORIGIN_TRACED` for the video |

### C. Matching and keyframes on real copies

| Item | Question | Leaning (M4-00) |
|---|---|---|
| B-134 | the spread rule and the linear tone map rejected genuine copies (M3-08 C3 NASA renderings, engine copies of C1, C3, C6); M3-16 C3's doubtful `crop` | keep the safeguards (no unrelated picture reached a pixel class); park a non-linear tone map as an idea until a case is lost only to it |
| B-135 | a pure reduction is a false `edited` in the plain comparison | prefer a whole class from the area-reduced comparison over a plain `edited` (measured option, non-strict xfail in `test_match_m3_18_attacks.py`) |
| B-136 | accepted limits of M3-18 (clustered inliers, clipped highlights, contrast margin, centre watermark with corner logos, wide patterned border) | stay accepted limits, documented in `docs/VALIDATION.md`; revisit with M6-05 cases |
| B-137 | a symmetric picture's mirror can be `edited`; a mirrored copy can be the earliest copy and give `ORIGIN_TRACED`; low-contrast different scenes reach 30 dB | a mirrored earliest copy gives no `ORIGIN_TRACED`; the other two stay xfails until a real case (M3-08, M3-16 saw none) |
| B-106 | ORB/RANSAC results differ between the Windows and Linux OpenCV builds (PSNR up to 1.3 dB, one class change) | documented variance plus a margin rule: a class decided within 1.5 dB of its threshold is reported with `near_threshold: true`, which the board does not read; measure whether it would have flagged M3-08 C1 |
| B-105 | keyframes miss scenes joined by pans (B-070 failed) | a cumulative-change trigger (sum of frame differences since the last keyframe) bounded by `max_frames`, measured on the M3-08 pan video replayed offline |

### D. Not placed here

- B-129 (TinEye key) is a budget question for the maintainer, asked in M4-00 directly.
- B-109 and B-113 are implemented in M4-09.

## Acceptance criteria

1. ADR-0023 decides or parks each of the 23 items above: B-088, B-089, B-090, B-091, B-093,
   B-096, B-098, B-099, B-100, B-105, B-106, B-107, B-112, B-127, B-130, B-133, B-134, B-135,
   B-136, B-137, B-138, B-139, B-151, with the numbers it rests on.
2. Every decided item is in a ready spec (M4-11, M4-12) with acceptance criteria and the xfail it
   turns green; every parked one is an idea with a trigger.
3. `/verify` green; the PR is merged with the ADR `proposed` and this spec
   `awaiting-maintainer`.

## Out of scope

Implementing any of it.

## Decisions

- Decided by the maintainer on 2026-11-06 in the maintainer's session, in six rounds (origins;
  archives and merges; pictures and pages; the earliest copy and edits; video; matching), each
  item shown with a use case (today, proposed, alternative). Every item as recommended; B-134
  with the measured option (a reason field now, two loosenings measured in M4-06). Recorded in
  ADR-0023 (`accepted`), which supersedes the leanings above.
- Changes against the leanings: B-100 is closed by a verdict-time board check (not only
  documented); B-099 by a board rule over the run's ledger plus `match.py`'s default; B-134 adds
  `unmatched_reason` and a measurement instead of "unchanged"; B-137's mirrored earliest copy
  gives no `ORIGIN_TRACED` but keeps `EARLIER_COPY`.
- Three implementation tasks instead of two: M4-11 (origins and merges), M4-13 (earliest copy
  and edit tags, after M4-11, whose row fields it reads), M4-12 (matching and keyframes).

- Refinements from the two `reviewer` passes on this PR, within the decisions' intent (stated
  in ADR-0023 and the specs): the B-096 `engine` basis holds only for API mode and live browser
  searches (`browser.browser` set; a `browsersearch.py --from-page` record, which any file in
  the run can feed, counts as an import) and is written by `fetch.py`, which reads the candidate
  records, then copied into match and firstseen rows (resolvers and predicates see only the
  cited record); the page-less `ORIGIN_TRACED` guard (B-096, B-112) lands in M4-11 with the
  origins, so that no task leaves it open; B-099 counts the fetch outputs that hold a fetched
  image (a `fetch.py --url` fetch of a claim's page does not make every timeline partial, one of
  an image does); B-089 also refuses a quote that contains an echoed query value; B-091 counts
  only cross-domain redirects; firstseen records written before M4-11 give no `ORIGIN_TRACED`
  or `LOCAL_EDIT`; the strict xfails are rewritten to the decided expectation where they
  asserted another one. Stated remaining gap: `ORIGIN_AI` is still read from a page that does
  not list the picture (B-096 withholds only credits).

## Outcome

- ADR-0023 accepted; specs M4-11, M4-12 and M4-13 `ready`; 23 backlog items pointed at them
  (B-130 and B-136 are documentation only, inside M4-11/ADR-0023 and M4-12).
- M4-06 gains the B-134 measurement, the B-105 pan-video re-check and the B-106 count.
- No implementation in this task.

## Follow-ups
