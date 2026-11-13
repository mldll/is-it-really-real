# M5-06: Search echoes over every URL part and hop, other web archives, open redirects, credits on shared hosts

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR waits for the maintainer)
- Depends on: M5-00
- Read first: `docs/decisions/0025-rule-decisions-from-m4.md` sections 3-6;
  `docs/decisions/0023-provenance-rule-decisions-from-m3.md` sections 1.2, 1.5, 1.7 and 2.1;
  `docs/EVIDENCE-RULES.md` sections 4, 5 and 7 (`ORIGIN_TRACED`);
  `skills/is-it-really-real/scripts/irr_common/textnorm.py` (`quote_echoes_url`),
  `irr_common/http.py` (redirect handling), `fetch.py` and `irr_common/fetch_model.py`,
  `irr_common/origin.py` (`archived_url`), `irr_common/board_evidence.py` (`redirect_finals`,
  `check_merge_source`), `firstseen.py` (credits, B-096); `tests/adversarial/test_board_m4_11_attacks.py`

## Goal

Four provenance rules decided in ADR-0025: a quote that repeats the agent's own search words in
any URL part or redirect hop is not the site's statement (B-159, B-160); a copy on another web
archive is the archived site, not a second source (B-161); an open redirect merges nothing
(B-162); a page on the same registrable domain lends its origin but not its credits (B-163).

## Deliverables

- `irr_common/http.py` and `fetch.py`: the redirect chain of each item (`irr.fetch/1`, additive
  field, e.g. `redirects: list[str]`, every hop in order, secrets redacted as for `final_url`).
- `irr_common/textnorm.py`: `quote_echoes_url` with the 4-word-run rule over query values,
  fragment, `;` values and parameters, and path segments after a search-like route segment from
  this closed list (a module constant; case-insensitive, whole segment): `search`, `s`, `find`,
  `q`, `query`, `results`, `tag`, `tags`, `buscar`, `busca`, `recherche`, `suche`, `cerca`,
  `ricerca`, `szukaj`, `zoeken`, `poisk`, `poshuk`, `sok`, `haku`; `board_evidence.py` passes every hop.
- `irr_common/origin.py`: the closed list of archive URL forms (ADR-0025 section 4).
- `irr_common/board_evidence.py`: the open-redirect test in `check_merge_source`
  (`MERGE_UNSUPPORTED`, message naming the redirect).
- `firstseen.py` and `irr_common/gates/firstseen.py`: page credits and `ORIGIN_TRACED` only with
  basis `engine` or `listed`.
- `docs/EVIDENCE-RULES.md`, `docs/ARCHITECTURE.md` (the `irr.fetch/1` field), `docs/DATA-SOURCES.md`
  (archive forms, with links to each archive's URL documentation read on the day).

## Interface

- Echo rule (ADR-0025 section 3): a quote is refused when its normalised word sequence shares
  4 or more consecutive words with a decoded part listed there, of the requested URL, any
  recorded hop or the final URL. Records without `redirects` are read as today.
- Archive forms: a function `archived_url(url) -> str | None` extended, plus a way to say "an
  archive whose original URL is hidden" (no origin).
- "Names the target" (ADR-0025 section 5): the target's registrable domain occurs as a whole
  host label sequence (bounded by `.`, `/`, `?`, `#`, `=`, `&`, `;` or the string's ends, after
  percent-decoding) in the requested URL's query, fragment or path, or in an earlier hop's.
- Archive URLs of the listed archives that match no listed form (another archive.today path)
  get no origin (`ORIGIN_UNRESOLVED`), as hidden-URL forms do.
- Merge refusal text: `<requested domain> forwarded to an address its request named (an open
  redirect); redirects of that kind merge nothing (ADR-0025 section 5)`.

## Acceptance criteria

1. The strict xfails `test_a_quote_around_a_partial_echo_corroborates_meta_ai` (both cases),
   `test_a_search_echo_outside_the_recorded_query_corroborates_meta_ai` (three cases),
   `test_another_web_archive_copy_is_a_second_origin` (three cases),
   `test_one_open_redirect_merges_two_independent_sites` and
   `test_an_unrelated_page_on_a_shared_host_lends_its_credit` (three cases) pass without `xfail`.
   Two of them are rewritten to the decided expectation (as M4-10 did for its xfails):
   `test_an_unrelated_page_on_a_shared_host_lends_its_credit` asserts no stored credit and no
   `ORIGIN_TRACED` (the basis stays `same_domain`, ADR-0025 section 6), not `page_origin_basis is
   None`; the `query-only-in-an-intermediate-redirect` case records the hop in `redirects`.
2. The 4-word-run rule is added to B-089's two existing tests, which stay: a quote that occurs
   inside a URL part is refused whatever its length (test: `q=AI+generated+image` quoted as "AI
   generated image"), and a quote containing a part of 8 or more letters is refused. A word is a
   maximal run of letters and digits (Unicode categories L* and Nd) after normalisation, so
   hyphens, `+`, `%20` and `_` separate words. A quote of an article fetched at its own URL whose
   slug repeats the headline is still accepted (the stated gap of ADR-0025 section 3); a quote
   sharing only 3 consecutive words with a part longer than the quote is accepted.
3. `irr.fetch/1` records written before this task validate and are read with the requested and
   final URL only; `fetch.py` writes the chain for every redirected item (test with a recorded
   two-hop redirect).
4. Each archive form of ADR-0025 section 4 maps to the archived site; a hidden-URL form gives
   `ORIGIN_UNRESOLVED`; Wayback behaviour is unchanged (existing tests).
5. A domain move (`old.com/story` to `new.com/story`) still gives a merge link; a redirect whose
   request names the target (query, fragment or path, also on an earlier hop) does not, at merge
   time and in `check`.
6. With basis `same_domain`, `firstseen.py` stores no page credit and the predicate gives no
   `ORIGIN_TRACED`; with `engine` or `listed` both are unchanged; `same_domain` still lends the
   origin (existing counting tests unchanged).
7. The `evidence-auditor` runs on the change; its successful attacks become tests.

## Out of scope

The public suffix list's private section (ADR-0025 section 6, not taken); headline-slug echoes
(stated gap).

## Decisions

## Outcome

## Follow-ups
