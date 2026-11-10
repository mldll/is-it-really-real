# M4-11: Board: origins and merges after M3 (ADR-0023 sections 1-2)

- Status: done
- Tags: none
- Depends on: M4-10
- Read first: `docs/decisions/0023-provenance-rule-decisions-from-m3.md` (sections 1, 2),
  `docs/decisions/0015-fetched-files-and-derived-origins.md`,
  `docs/decisions/0018-provenance-rule-fixes.md`, `docs/EVIDENCE-RULES.md` (sections 3-5, 7, 9, 10),
  `irr_common/board_evidence.py` (derived origins, read sources, merges),
  `irr_common/board_gates.py`, `irr_common/origin.py`, `irr_common/gates/fetch.py`,
  `irr_common/gates/match.py`, `irr_common/gates/firstseen.py`, `irr_common/fetch_model.py`,
  `irr_common/match_model.py`, `fetch.py`, `match.py`, the strict xfails named below

## Goal

The board derives origins and accepts merges as ADR-0023 sections 1-2 decide: the agent's own
items stay the agent's, a page cannot lend its domain to the agent's query or to a picture it
does not show, an archive copy counts as its publisher, redirect hubs merge nothing, frames and
areas that differ are not linked, one picture counts once however it was fetched, and a picture
whose page could not be fetched still has an origin. Nine strict xfails of the M3 audits pass.

## Deliverables

- `irr_common/board_evidence.py`:
  - **B-088:** `observed` and `inferred` items always derive `agent` (the fetched-file step no
    longer applies to them).
  - **B-089:** a `read` quote that occurs in the query string or fragment of the citing fetch item's
    requested or final URL, or that contains one of its query parameter values (decoded) or its
    fragment of at least 8 letters or digits, is refused (`READ_NOT_FETCHED`, message "the quote is
    part of the URL that was requested"); the URL part is percent-decoded, `+` read as a space, then
    normalised as quotes are (`textnorm`).
  - **B-133, B-138 d:** a fetched image file cited directly (`pages/images/...`) takes the
    origin and group label of the fetch image item that lists it; an image fetch item (and its
    file) whose body sha256 equals that of a candidate's picture with a page origin, in any
    recorded fetch output of the run, takes that candidate's origin and the `irr.match/1` group.
  - **B-091:** merge intake and `check` refuse a fetch redirect as a merge link when its requested
    registrable domain redirects to more than one other registrable domain across the run's recorded
    `irr.fetch/1` outputs (items that stay on the requested domain do not count)
    (`MERGE_UNSUPPORTED`, message names the hub and its final domains).
- `irr_common/origin.py`: **B-090** `domain_origin` of a Wayback capture URL
  (`http(s)://web.archive.org/web/<timestamp of 1-14 digits>[a-z_]*/<URL>`, the archived URL
  with or without its scheme) is the `domain:` of the archived URL; other `archive.org` URLs
  unchanged.
- `irr_common/board_gates.py`: **B-093** for an envelope of a schema with predicates that is not
  a traced output, the predicates still run on it, only to detect a failure; a failure is a
  predicate error (8.3 step 0), the tags stay empty.
- `fetch.py`, `fetch_model.py`: **B-151** each item records `requested_as: "page" | "image" |
  null` (null for `--url` items and records written before this task); `match.py` and the
  `irr.fetch/1` resolver take a candidate's page only from an item with `requested_as: "page"`.
- `fetch.py`, `fetch_model.py`: each image item of a candidate records `page_origin_basis:
  "engine" | "listed" | "same_domain" | null` (**B-096**: why it may carry its page's origin;
  null when none applies or the page was not fetched). `engine` means the candidate comes from an
  `irr.revsearch/1` record of mode `api`, or of mode `browser` from a live search
  (`browser.browser` not null and `params.from_page` null); a record parsed from a saved page
  (`browsersearch.py --from-page`) counts as an import.
- `match.py`, `match_model.py`: each row copies `page_origin_basis` from its image item and
  records `image_final_url` (the picture's final URL, for **B-112**).
- `firstseen.py`, `firstseen_model.py`: each candidate and the earliest copy copy
  `page_origin_basis`, `image_final_url`, `keyframe`, `mirrored` (from the row's alignment) and
  `page_image_index` from the match row (M4-13's predicate reads them); credits of the page
  (`attributions` from the page) are read only for a row with a non-null `page_origin_basis`.
- `irr_common/gates/firstseen.py`: **B-096, B-112** no `ORIGIN_TRACED` from an earliest copy
  whose `page_origin_basis` is null or that has no fetched page, whatever the picture's own
  metadata credits (in this task, not M4-13, so that a page-less earliest copy is never citable
  for `ORIGIN_TRACED`).
- `irr_common/gates/match.py`, `irr_common/gates/firstseen.py`, `irr_common/gates/fetch.py`
  resolvers (all three read `page_origin_basis` from the cited record): a row or image item carries
  the page's origin only with a non-null `page_origin_basis`; otherwise, and for a candidate without
  a fetched page, `domain:` of `image_final_url` (**B-096, B-112**). **B-098:** `irr.match/1` merge
  links join only candidates of the same `keyframe`, and two `crop` candidates only when their
  overlap boxes intersect.
- `docs/EVIDENCE-RULES.md` sections 4 (B-089), 5 (derived origins: B-088, B-090, B-096, B-112,
  B-133; merges: B-091, B-098; one sentence for B-130: copies on two sites dated by one archive are
  two origins), 7 (B-093; the `ORIGIN_TRACED` row for B-096/B-112), 9 (the hub message), 10 (I14
  extended; the invariants named by the xfails); `docs/ARCHITECTURE.md` (resolver notes). The PR
  stays open for the maintainer.
- Tests: the strict xfails below become passing tests; new unit tests per bullet. Existing
  passing tests that rely on an imported candidate's page origin or credits (for example the
  `timeline` setups of `tests/adversarial/test_board_m3_06_attacks.py`) are adjusted to the
  basis rule and listed in "Decisions" with the reason.

## Interface

Schema changes are additive (`irr.fetch/1`, `irr.match/1`, `irr.firstseen/1` stay major 1); an old record without the
new fields is read as `requested_as: null`, `page_origin_basis: null` and `image_final_url` from the
row's fetch item where it exists. Firstseen records written before this task lack `keyframe`,
`mirrored` and `page_image_index`; the predicates read a missing field as unknown and give none of
`ORIGIN_TRACED` and `LOCAL_EDIT` from such a record (re-run `match.py` and `firstseen.py`), so the
M4-13 rules cannot be escaped through an old record. `page_origin_basis` order of checks: `engine`
(the candidate's `irr.revsearch/1` record is in API mode, or in browser mode from a live search, as
above), then `listed` (the page item's `image_urls` contains the image item's requested or final
URL), then `same_domain` (registrable domains of the image's final URL and the page's final URL
equal).

## Acceptance criteria

1. These strict xfails lose their marker. Each is rewritten to the decided expectation where
   it asserted another one or asserts today's behaviour as a setup step (for example
   `item.origin == "domain:..."` before the attack); the attack and the final verdict assertion
   stay: `test_observed_items_on_pages_of_many_sites_count_once_per_site` (B-088),
   `test_a_search_page_echoing_the_agents_query_corroborates_meta_ai` (B-089),
   `test_a_page_and_its_archive_copy_are_two_independent_origins` (B-090),
   `test_a_redirect_hub_merges_two_independent_sites` (B-091),
   `test_adding_after_the_upstream_rerun_hides_the_predicate_error` (B-093),
   `test_an_image_not_on_its_page_gets_no_page_origin` (B-096: the item is accepted with the
   picture host's origin, not refused),
   `test_the_earliest_copy_carries_no_credit_of_a_page_without_the_image` (B-096: `attributions`
   empty),
   `test_near_dups_of_different_keyframes_do_not_link` (B-098),
   `test_one_picture_counts_once_however_it_was_fetched` (both parameters; B-133, B-138 d).
2. B-089: a quote found only in the page path (a headline slug) is accepted; one found in the
   query (`?q=`, also percent-encoded and with `+`) or the fragment is refused.
   A quote made of an echoed query value of 8 or more letters or digits plus the page's
   surrounding words is refused; a quote that contains only a value under 8 is accepted.
3. B-090: `https://web.archive.org/web/20260302000000/https://www.a-news.com/x` and
   `.../20260302000000id_/http://a-news.com/x` give `domain:a-news.com`;
   `https://web.archive.org/web/*/a-news.com*` (a calendar) and `https://archive.org/details/x`
   give `domain:archive.org`.
4. B-091: one `t.co` redirect to one site still links; a second to another site makes both
   refused, and an earlier merge through the first becomes `MERGE_UNSUPPORTED` in `check`.
5. B-096: an engine candidate whose page does not list the picture keeps the page origin; an
   imported one gets the host origin unless listed or same-domain; M3-08-like fixtures for each
   basis.
6. B-112: a candidate whose page answered 403 gets `domain:` of the picture's final URL in its
   match and firstseen rows, and an `EARLIER_COPY` item on it is accepted; as the earliest copy,
   with a creator in the picture's own IPTC fields, it gives no `ORIGIN_TRACED`.
   Also with a fetched page but `page_origin_basis` null (an imported pairing the page does not
   list): no page credit is read and the picture's own IPTC credit gives no `ORIGIN_TRACED`.
7. B-133: a file under `pages/images/` cited directly by a `detector` item (family `ela`, target
   `H:manipulated`, as M4-07's detector-target rule requires) gets the candidate's
   origin and the `irr.match/1` group, and counts once beside a `computed` item on the
   candidate's match row (one group, not two).
8. B-096 basis: a `browsersearch.py --from-page` record of a page written into the run by hand,
   pairing a page with an unrelated picture, gives that picture its host's origin (basis null),
   not the page's.
9. B-151: an image URL that answers HTML is not the candidate's page.
10. B-098: two `crop` candidates whose overlap boxes do not intersect are not linked; two that
   do are.
11. Boards written before this task: items whose derived origin changes get `ORIGIN_MISMATCH`
   in `check` (stated in the PR; the remedy is a new run).
12. `cases/ooc-0001` still replays to its expected verdict.
13. `evidence-auditor` run; successful attacks become tests or backlog items.

## Out of scope

The earliest-copy and edit tags (M4-13), matching and keyframes (M4-12), B-092.

## Decisions

- **B-088 comes first.** `observed` and `inferred` items carry `agent` before any declared origin
  or resolver is looked at, so an observation citing an intake record or a match row is the
  agent's too (ADR-0023 says "whatever file they cite"). Tests that used an `observed` item to
  show that one candidate or one site counts once now show the site's group once and the agent's
  observation as its own group (`test_board_m3_03_attacks.py`, `test_board_m3_04_attacks.py`:
  `test_one_site_counts_once_in_the_match_group`, `test_one_candidate_counts_in_one_group_only`,
  `test_one_candidate_through_match_and_firstseen_counts_once`,
  `test_a_firstseen_candidate_and_its_fetch_item_count_once`). Tests that needed an item whose
  origin is derived from a record now use `computed` or `detector` items (the copied-record and
  unresolved-pointer tests). A fetch output can now be cited only by the agent's own items:
  `computed` and `detector` items are refused there (no families) and `read` never quotes it.
- **B-089** compares after the quote normalisation (`textnorm.normalize_text`) and by substring,
  without word boundaries, which errs on refusing. The requested URLs of every fetch item listing
  the file are checked (`FetchedFileRef.requested_urls`), not only the first.
- **B-090** reads any capture path `web/<1-14 digits><letters or _>/<URL>`; `/save/`, `/web/*/`
  calendars and other `archive.org` pages stay `domain:archive.org`.
- **B-091** lives in `check_merge_source` (merge intake and `check` call it) and reads every
  recorded fetch output of the run (`outputs.recorded_fetch_results`). The domain helpers
  (`redirect_finals`, `picture_page_origin`) sit in `board_evidence.py`, not `outputs.py`, so
  scripts that import `outputs` do not need `tldextract`.
- **B-093** runs the predicates on envelopes of another run as well as on untraced envelopes of
  this run: both are "not a traced output". `check` then reports the predicate's own failure
  (the M2-12 test now asserts that message, not the stored-flag message).
- **B-133, B-138 d**: one rule, by body sha256, for a fetched picture cited directly and for a
  fetch image item: the page origin of a candidate's picture with a basis and a fetched page, in
  any recorded fetch output of the run; with several such sites, the smallest origin. A
  `detector` item citing `pages/images/...` counts in the `irr.match/1` group
  (`board_rules.group_label`). The M3-13 xfail now cites the file with a `detector` item (family
  `ela`, `H:manipulated`), since an `observed` item is the agent's (B-088). The fetch-item half
  (`board_evidence._same_picture_origin`) is defensive: since B-088 only `observed` and
  `inferred` items may cite an `irr.fetch/1` output, so no item reaches it today; it keeps the
  rule if a kind that derives its origin there is ever allowed.
- **B-096**: a page item counts only with `requested_as: page`; `page_origin_basis` is computed
  after both fetch phases (`fetch.page_origin_bases`) and only for image items requested as
  images. `match.py` copies it only when the row has a page. The test helpers that build fetch
  items "as fetch.py would" (`tests/test_match.py`, the M3-03 and M3-04 attack files,
  `tests/test_firstseen.py`, `test_gates_firstseen.py`, the M3-06 attack file) now write
  `requested_as` and give candidate images `page_origin_basis: engine` (an engine candidate),
  so the tests that relied on a page's origin or credits keep their meaning; the import cases
  pass `basis=None`.
- **B-098** needs a box of the candidate on the subject, which `Alignment` did not record:
  `match.py` now writes `alignment.overlap_box` (x, y, w, h, subject pixels; the whole subject
  for `same_size` and `scaled`, else the candidate's corners mapped and clipped). A crop
  without a box (records written before M4-11) links nothing.
- **B-112**: a page-less row carries the picture's host (`image_final_url`, else `image_url`,
  which `match.py` already wrote as the fetch item's final URL, so records written before M4-11
  read as the Interface says),
  so the M3-03 and M3-04 tests that expected `ORIGIN_UNRESOLVED` for page-less candidates now
  expect that origin, and the merge test no longer lists the images' host as unlinked (two
  sites serving one copy link). `firstseen.py` copies `mirrored` as false for a row without an
  alignment (`identical`).
- **Redirect fixtures**: the scoring fixture redirected `c.com` to two sites, a hub under B-091;
  it now chains `b -> a`, `c -> b`, `a -> c`. The invariant generator drops merges whose
  requested domain would redirect to two sites.
- **Evidence-auditor (AC13).** Two attacks succeeded and are fixed: an invisible character
  percent-encoded inside a query word hid the echo (the URL parts now drop invisible
  characters, as `fetch.py` drops them from a page's text), and Wayback captures spelled with
  user info, a trailing dot on the host, or a capture of a capture were not read as the archived
  site (`origin.archived_url` now parses the host and unwraps nested captures). Five questions
  became strict xfails in `tests/adversarial/test_board_m4_11_attacks.py` and backlog items
  B-159 to B-163 [ARCH] (partial echoes, echoes outside the recorded query, other web
  archives, one open redirect, `same_domain` on shared hosts).
- **AC11**: an older board's items whose derived origin changed (an `observed` item with a
  page's domain, a Wayback copy as `archive.org`, a row of a candidate without a basis) are
  `ORIGIN_MISMATCH` in `check`; the remedy is a new run (stated in the PR).

## Outcome

Board: `observed`/`inferred` items carry `agent` (B-088); `read` quotes echoed from the fetch
URL's query or fragment are refused (B-089); Wayback captures are the archived site (B-090);
redirect hubs merge nothing (B-091); predicates run on untraced envelopes to detect failures
(B-093); a fetched picture counts once by its bytes (B-133, B-138 d). Records: `irr.fetch/1`
items record `requested_as` and `page_origin_basis`; `irr.match/1` rows `page_origin_basis`,
`image_final_url` and `alignment.overlap_box`; `irr.firstseen/1` rows and the earliest copy the
copied fields (B-096, B-112, B-151). Resolvers and the firstseen predicate apply the basis; match
merge links need one keyframe and intersecting crops (B-098). The nine strict xfails pass.

## Follow-ups

- B-159 to B-163 [ARCH] (evidence-auditor questions, backlog).
- M4-13 reads `keyframe`, `mirrored` and `page_image_index` from firstseen records (copied here).
- B-089's remaining gap (a page answering 200 for a missing path that repeats the path) and
  B-096's (`ORIGIN_AI` still read from a page without a basis) stay as stated in ADR-0023.
