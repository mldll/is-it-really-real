# M4-11: Board: origins and merges after M3 (ADR-0023 sections 1-2)

- Status: ready
- Tags: none
- Depends on: M4-10
- Read first: `docs/decisions/0023-provenance-rule-decisions-from-m3.md` (sections 1, 2),
  `docs/decisions/0015-fetched-files-and-derived-origins.md`, `docs/decisions/0018-provenance-rule-fixes.md`,
  `docs/EVIDENCE-RULES.md` (sections 3-5, 7, 9, 10), `irr_common/board_evidence.py` (derived
  origins, read sources, merges), `irr_common/board_gates.py`, `irr_common/origin.py`,
  `irr_common/gates/fetch.py`, `irr_common/gates/match.py`, `irr_common/gates/firstseen.py`,
  `irr_common/fetch_model.py`, `irr_common/match_model.py`, `fetch.py`, `match.py`, the strict
  xfails named below

## Goal

The board derives origins and accepts merges as ADR-0023 sections 1-2 decide: the agent's own
items stay the agent's, a page cannot lend its domain to the agent's query or to a picture it
does not show, an archive copy counts as its publisher, redirect hubs merge nothing, frames and
areas that differ are not linked, one picture counts once however it was fetched, and a picture
whose page could not be fetched still has an origin. Ten strict xfails of the M3 audits pass.

## Deliverables

- `irr_common/board_evidence.py`:
  - **B-088:** `observed` and `inferred` items always derive `agent` (the fetched-file step no
    longer applies to them).
  - **B-089:** a `read` quote that occurs in the query string or fragment of the citing fetch
    item's requested or final URL is refused (`READ_NOT_FETCHED`, message "the quote is part of
    the URL that was requested"); the URL part is percent-decoded, `+` read as a space, then
    normalised as quotes are (`textnorm`).
  - **B-133, B-138 d:** a fetched image file cited directly (`pages/images/...`) takes the
    origin and group label of the fetch image item that lists it; an image fetch item (and its
    file) whose body sha256 equals that of a candidate's picture with a page origin, in any
    recorded fetch output of the run, takes that candidate's origin and the `irr.match/1` group.
  - **B-091:** merge intake and `check` refuse a fetch redirect as a merge link when its
    requested registrable domain has more than one final registrable domain across the run's
    recorded `irr.fetch/1` outputs (`MERGE_UNSUPPORTED`, message names the hub and its final
    domains).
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
- `match.py`, `match_model.py`: each row records `page_origin_basis: "engine" | "listed" |
  "same_domain" | null` (**B-096**: why the row may carry its page's origin; null when none
  applies or there is no fetched page) and `image_final_url` (the picture's final URL, for
  **B-112**).
- `irr_common/gates/match.py`, `irr_common/gates/firstseen.py`, `irr_common/gates/fetch.py`
  resolvers: a row (or image item) carries the page's origin only with a non-null
  `page_origin_basis`; otherwise, and for a candidate without a fetched page, `domain:` of
  `image_final_url` (**B-096, B-112**). **B-098:** `irr.match/1` merge links join only
  candidates of the same `keyframe`, and two `crop` candidates only when their overlap boxes
  intersect.
- `docs/EVIDENCE-RULES.md` sections 4 (B-089), 5 (derived origins: B-088, B-090, B-096, B-112,
  B-133; merges: B-091, B-098), 7 (B-093), 9, 10 (I14 extended; the invariants named by the
  xfails); `docs/ARCHITECTURE.md` (resolver notes). The PR stays open for the maintainer.
- Tests: the strict xfails below become passing tests; new unit tests per bullet.

## Interface

Schema changes are additive (`irr.fetch/1`, `irr.match/1` stay major 1); an old record without
the new fields is read as `requested_as: null`, `page_origin_basis: null` and
`image_final_url` from the row's fetch item where it exists. `page_origin_basis` order of
checks: `engine` (the candidate's `irr.revsearch/1` record is in API or browser mode), then
`listed` (the page item's `image_urls` contains the image item's requested or final URL), then
`same_domain` (registrable domains of the image's final URL and the page's final URL equal).

## Acceptance criteria

1. Strict xfails pass: `test_observed_items_on_pages_of_many_sites_count_once_per_site` (B-088),
   `test_a_search_page_echoing_the_agents_query_corroborates_meta_ai` (B-089),
   `test_a_page_and_its_archive_copy_are_two_independent_origins` (B-090),
   `test_a_redirect_hub_merges_two_independent_sites` (B-091),
   `test_adding_after_the_upstream_rerun_hides_the_predicate_error` (B-093),
   `test_an_image_not_on_its_page_gets_no_page_origin` (B-096),
   `test_near_dups_of_different_keyframes_do_not_link` (B-098),
   `test_one_picture_counts_once_however_it_was_fetched` (both parameters; B-133, B-138 d).
2. B-089: a quote found only in the page path (a headline slug) is accepted; one found in the
   query (`?q=`, also percent-encoded and with `+`) or the fragment is refused.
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
   match and firstseen rows, and an `EARLIER_COPY` item on it is accepted.
7. B-151: an image URL that answers HTML is not the candidate's page.
8. B-098: two `crop` candidates whose overlap boxes do not intersect are not linked; two that
   do are.
9. Boards written before this task: items whose derived origin changes get `ORIGIN_MISMATCH`
   in `check` (stated in the PR; the remedy is a new run).
10. `cases/ooc-0001` still replays to its expected verdict.
11. `evidence-auditor` run; successful attacks become tests or backlog items.

## Out of scope

The earliest-copy and edit tags (M4-13), matching and keyframes (M4-12), B-092.

## Decisions

## Outcome

## Follow-ups
