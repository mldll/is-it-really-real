# M5-06: Search echoes over every URL part and hop, other web archives, open redirects, credits on shared hosts

- Status: awaiting-maintainer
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

- **`redirects` holds the URLs redirected to, in order, and the last one is the final URL.**
  It is empty when the server did not redirect. The hops are redacted (`http.redact_url`) and
  encoded like `final_url` (`fetch.safe_url`). An overlong hop is written as `(URL too long)`,
  just as an overlong requested URL is. At most 10 hops per item (`MAX_REDIRECT_HOPS`; the
  client follows 5). Cache and recorded entries (`irr.http-entry/1`) now store the chain as
  well (an additive field), so a replayed response keeps its hops. Older entries replay
  without hops.
- **After a search-route segment, the rest of the path is read as one part.** Each segment is
  not read on its own, because otherwise `/search/made/by/an/ai` would split the agent's
  words into runs shorter than 4. The route name is the segment before any `;` parameter, so
  `/buscar;q=1/<words>` counts.
- **Both B-089 tests now apply to every listed part.** These tests are "the quote is inside a
  part" and "the quote contains a part of 8 or more letters". The listed parts are query
  values split on `&` and `;`, the fragment, `;` path parameters and the rest of the path
  after a search route. Until now the tests applied only to query values and the fragment.
- **Words.** `text_words` removes invisible characters before splitting into words, on the
  quote as well as on the URL part. Invisible characters are already stripped from page text,
  so a quote has none to keep.
- **"Names the target" adds `:`, `@` and `\` to the boundaries in the spec.** The spec lists
  `.`, `/`, `?`, `#`, `=`, `&`, `;` and the ends of the string. Without the extra three,
  `?u=b-site.com:443/ai` and `?u=user@b-site.com` would not match. Percent-decoding repeats
  until the text stops changing (at most 4 times), so a target that is percent-encoded twice
  is still found. The haystack is NFKC-normalised and casefolded. The Unicode form of an IDN
  target is checked too. The target is the final URL's `domain_origin`, so a Wayback capture
  of the target is named by the target's own domain. Only the hops before the final URL are
  read; the final URL itself is not.
- **Archive hosts.** Every host under an archive.today domain counts (by its last two labels),
  so `www.archive.ph/<id>` cannot pass as a plain site. On Archive-It only
  `wayback.archive-it.org` counts. Every `ghostarchive.org` URL gives no origin, its
  `/varchive/` video pages included. A listed non-Wayback archive URL that matches none of the
  forms in ADR-0025 also gives no origin (`hides_archived_url`). Captures of captures are
  unwrapped across archives. `/newest/<URL>` and `/oldest/<URL>` on archive.today are not in
  the closed list, so they give no origin.
- **`archived_url` now returns the inner URL with `https://` added when the scheme is
  missing.** Only `domain_origin` calls it, so origins are unchanged.
- **Credits** are decided by one shared predicate, `fetch_model.lends_credit` (`CREDIT_BASES`:
  `engine`, `listed`), used by both `firstseen.py` and the `ORIGIN_TRACED` predicate.
- **Changes to the xfail tests.** Two of them were rewritten as AC1 asks. The B-163 test now
  runs `fetch.page_origin_bases`, `match.py` and `firstseen.py`, and asserts no credit and no
  `ORIGIN_TRACED`, with a listed control. The intermediate-hop case now records its hop in
  `redirects`. Two other tests now assert the refusal that ADR-0025 decided, in the way M4-10
  handled its xfails. In the archive test, the Ghostarchive copy is `ORIGIN_UNRESOLVED`
  (`pytest.raises`). In the open-redirect test, the merge raises `MergeSourceError`. Both
  tests still assert the verdict.
- **Open redirects are judged one step at a time (reviewer finding).** The first version
  looked only for the final URL's domain, anywhere in the requested URL or an earlier hop.
  That missed a shortener in between (`a-site.com/out?u=https://bit.ly/x`, then `bit.ly/x`,
  then `b-site.com`) and an archive short link in between. It also refused genuine moves
  whose later hops on the target name the target (a consent page `?return=`, `?src=`), and a
  move seen through the Wayback Machine. The rule now reads each step of the chain onto
  another site: the step is an open redirect when the URL before it names the site it steps
  onto. That site is the next URL's `domain_origin` or its own host's registrable domain
  (`origin.host_domain`), excluding the stepping URL's own. This is ADR-0025 section 5
  ("forwards to an address the request named") applied to each hop. It closes both bypasses
  and keeps AC5's domain move, so the maintainer may want to look at this reading when
  reviewing the PR.
- **Both B-089 tests also compare word sequences (reviewer finding).** In a path, `+`, `-`,
  `_` and a trailing `/` stay in the part, so a substring test alone missed a search term of
  3 words or fewer under `/search/` or `/tag/`, where the 4-word run cannot apply. A quote
  whose words occur consecutively in a part is refused, and so is a quote containing the
  words of a part with 8 or more letters.
- **A capture nested more than 8 levels deep gives no origin (reviewer finding).** Before, it
  fell back to the archive's own domain, a second origin.
- **Fixture change in `tests/test_provenance_end_to_end.py`.** The credited original in
  `test_an_attributed_earliest_copy_with_supported_context_is_authentic` came from a manual
  import, and its page did not show the picture. That gave the basis `same_domain`, which
  ADR-0025 section 6 decided lends no credit. The page now shows the picture with `<img>`, so
  the basis is `listed`; the test's expectation (`AUTHENTIC`) is unchanged.
- **Cache entries without a chain are written without `redirects`.** This keeps the recorded
  HTTP fixtures byte for byte unchanged (`test_the_recordings_are_current`).
- **Archive documentation.** It could not be read on the day. The proxy refused `archive.ph`,
  and `support.archive-it.org` and `ghostarchive.org` did not resolve, through both the shell
  and the fetch tool. `DATA-SOURCES.md` therefore lists the forms ADR-0025 decided and marks
  them as not yet checked (see Follow-ups).

## Outcome

ADR-0025 sections 3-6 are implemented:
- `irr.fetch/1` items record their redirect chain (`redirects`).
- `quote_echoes_url` reads every listed part of every URL the fetch passed through.
- `origin.py` holds the closed list of web-archive forms; hidden forms and deep nesting give
  no origin.
- An open redirect, judged at each step of the chain onto another site, merges nothing.
- Page credits and `ORIGIN_TRACED` need the basis `engine` or `listed`.

All seven acceptance criteria have tests. The five M4-11 xfails pass; two were rewritten as
AC1 asks.

The reviewer found three blocking bugs and the evidence auditor (AC7) found one more; all
four are fixed:
- an open redirect through a shortener in between;
- false refusals of domain moves;
- short search terms in a path;
- line breaks or tabs between the search words.

The auditor's other findings are strict `[ARCH]` xfails, listed under Follow-ups.

## Follow-ups

- [ARCH] Strict xfails left by the evidence audit in
  `tests/adversarial/test_board_m5_06_attacks.py`. Each is a way the rules as ADR-0025 wrote
  them still allow a wrong verdict:
  - Search words in a parameter redacted as a secret (`?key=<words>`, also on a hop).
    Recorded as `REDACTED`, so the echo is unseen (`AI_GENERATED`); stated as a gap in
    EVIDENCE-RULES.
  - Search routes off the closed list (`/search.php/`, `/search-results/`, `/busqueda/`,
    `/поиск/`, `/sök/`, `search%2F`).
  - A sentence split over several query values (advanced-search forms).
  - A results page fetched again at its own URL: the ADR's `/results/77` case, which the
    rule does not cover once the search URL is gone.
  - Query values encoded twice, or in base64.
  - A copy on an unlisted archive or proxy (Arquivo.pt, the UK National Archives, Wikiwix,
    `translate.goog`, the AMP cache, `r.jina.ai`) counts as a second origin, so `SUPPORTED`
    from one publisher.
  - An open redirect whose target is base64-encoded, so `AUTHENTIC`.

  Decide with real cases (M5-07, M6-05). A backlog item per question at milestone close.
- Stated cost, named in EVIDENCE-RULES: route words that are not searches
  (`t.me/s/<channel>`, `/r/x/s/<id>`, `/results/<slug>`) refuse some genuine quotes.

- [MAINTAINER] Check the archive URL forms against each archive's own documentation from a
  local machine (`archive.ph/faq`, Archive-It's Wayback URL help, Ghostarchive), add the links
  to `docs/DATA-SOURCES.md`, and open a fix if a form differs. Candidate for the M5-07 runbook.
