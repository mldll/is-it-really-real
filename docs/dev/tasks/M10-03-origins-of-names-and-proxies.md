# M10-03: Origins: names with `ß`, and copies on Google's proxies

- Status: done
- Tags: none
- Depends on: none
- Read first: `docs/decisions/0038-rule-decisions-after-claims-mode.md` sections 4-5, `docs/decisions/0025-rule-decisions-from-m4.md`
  section 4 and amendment A7, `irr_common/origin.py` (docstring, `_registrable_domain`, `_archive_host`,
  `_translated_host`, `_capture`), `irr_common/urlforms.py` (`_ascii_host`, `_DEVIATIONS`),
  `tests/test_origin_proxy_forms.py`, `tests/test_origin_archive_forms.py`

## Goal

A page is credited to the site it comes from. Three spellings are not today: a name with `ß` is read as another site
(B-359), Google's `/AMP/` address is read as Google's own page (B-364), and a translated copy of some sites is read as a
site that does not exist. The address forms of five services are recorded as checked, or as not documented (B-377).

## Deliverables

- `irr_common/origin.py`; `docs/EVIDENCE-RULES.md` section 5 where it lists the forms; `docs/DATA-SOURCES.md` (five rows).
- `tests/test_origin_proxy_forms.py`, `tests/test_origin_archive_forms.py`, `tests/test_board_evidence.py` (the test that
  pins `strasse.de` changes with ADR-0038 section 4); the evidence-auditor's attacks.

## Interface

**Names.** `domain_origin` reads a label with `ß` or `ς`, written so or as its `xn--` form, as its own IDNA 2008 A-label,
the way `urlforms._ascii_host` does: `https://straße.de/x` and `https://xn--strae-oqa.de/x` give
`domain:xn--strae-oqa.de`. A typed origin `domain:straße.de` is normalised to the same. Every other name keeps its origin.

**AMP viewer.** `/amp/` and `/s/` are read in any letter case on `google.com` and `www.google.com`. The AMP cache's path
stays as it is: `/c/S/<host>` keeps giving no origin.

**Translate proxy.** Per <https://developers.google.com/search/docs/appearance/ad-network-and-translation> (read
2026-12-24):

| The copy | Origin |
|---|---|
| `_x_tr_hp` is present in the query (any value) | none |
| `_x_tr_enc` holds `0`, or the host begins with `0-` or `1-0-` | none (an internationalised name) |
| `_x_tr_enc` holds `1` and the host begins with `1-` | the prefix is removed, then decoded as now |
| otherwise | as now |

"None" is the existing result for a copy that names no site. The parameters are read from the query wherever they
stand, repeated or percent-encoded; any occurrence counts.

**DATA-SOURCES**, column "checked":

| Service | What to record |
|---|---|
| Google Translate proxy | the page above; the forms read and the ones that give no origin |
| Arquivo.pt | <https://github.com/arquivo/pwa-technologies/wiki/Arquivo.pt-API>: `/wayback/`, `/noFrame/replay/` and the suffix `id_` stand there as example values, not as a described form |
| AMP cache | <https://amp.dev/documentation/guides-and-tutorials/learn/amp-caches-and-cors/amp-cache-urls/>: `c`, `i`, `r` and `s` are documented; `v` was not found |
| Library of Congress | <https://www.loc.gov/programs/web-archiving/for-researchers/searching-the-web-archive/>: `/all/<timestamp>/<URL>` is documented; other collection names were not found |
| Google AMP viewer | no documentation of the address form found |

The AMP and Library of Congress pages were read on 2026-12-24 only as search excerpts, since their hosts are blocked in cloud
sessions: open them if the session can, else record it in those words. No form is removed because it is undocumented.

## Acceptance criteria

1. The names above, in upper case, with a trailing dot and with a subdomain, give the origins above; `strasse.de` keeps its
   own; `faß.de` and `fass.de` are two origins; names without `ß` or `ς` give the same origin as before (a corpus test).
2. An item typed with `domain:strasse.de` for a page of `xn--strae-oqa.de` is refused with `ORIGIN_MISMATCH`.
3. `https://www.google.com/AMP/s/a.org/x`, `/amp/S/a.org/x` and `/Amp/a.org/x` give `domain:a.org`; `google.com/ampersand`
   stays Google's.
4. Every example of Google's page is a test: `example-com`, `foo-example-com` and `foo--example-com` decode as documented;
   `1-en--us-example-com` with flag `1` reads `en-us.example.com`; those with flag `0` or `_x_tr_hp` give no origin.
5. Every `translate.goog` address gives the origin of the documented decoding or none, never another (a test over generated
   hosts and parameters).
6. The five rows no longer say "not yet checked".
7. The evidence-auditor finds no address by which one page gives two origins through these forms; `bash
   scripts/dev/verify.sh` passes.

## Out of scope

Google's country domains; new archives; Arquivo.pt's `/screenshot?url=` pictures (they stay `domain:arquivo.pt`);
look-alike letters in general.

## Decisions

- One function writes a host's ASCII form, `urlforms.ascii_host`: `fetch.py`'s recorded URL, the origin and the listed
  fact-checker lookup (`factcheck_rules._host`) use it, so a look-alike with `ß` is another site in all three
  (ADR-0038 section 4: shown under its own name). It can only take a listing away.
- A capital, lunate or mathematical sigma stays `σ`, as before and as in browsers. Python's `lower` writes `Σ` at the end
  of a word as `ς`, which would now name another site, so `urlforms.plain_host` is applied before a host is lower-cased:
  in the origin, the recorded URL, the listed search results, `robots.txt` and the HTTP client, which until now connected
  to the `ς` name (found by the audit: the input's own page counted as a second source).
- A translated copy without an origin still counts against a merge as the site its host spells
  (`origin.named_site`, used by the open-redirect and hub checks only), as it did before; otherwise ADR-0025
  section 5 and ADR-0023 section 1.7 would have become weaker through this task. One exception: a copy whose documented
  host is a bare public suffix (`1-co-uk` with flag `1`, that is `co.uk`) names no site there any more.
- `url_names_domain` finds a `ß` target in every spelling, its `ss` one included (casefolding, as before). Cost: a move
  from `strasse.de` to `straße.de` whose address also names `strasse.de` in its path or query is refused as an open
  redirect; one owner with both names already counts as two origins (ADR-0038 section 4).
- Every occurrence of `_x_tr_enc` and `_x_tr_hp` counts, also behind a percent-encoded `?`; the parameter names are matched
  as documented (case included).
- The AMP viewer's letter case (B-364) is part of this milestone's scope, decided by the maintainer on 2026-12-24; it
  extends ADR-0025 amendment A7. `/amp/` and `/s/` match ASCII letters only, and a host with a dot as IDNA reads it (`google。com`) is read as `fetch.py`
  records it.
- The AMP page could be opened (the maintainer allowed its host on 2026-12-24) and says something else than the search
  excerpts: `v` is documented and `r` is not listed. `docs/DATA-SOURCES.md` records the page. The Library of Congress
  page answers automated requests with a browser check, so its row keeps the excerpts' result.

## Outcome

- `origin.py` and `urlforms.py`: `ß` and `ς` names are their own sites, the AMP viewer is read in any letter case, and the
  Translate proxy's parameters are read as Google documents them; a copy that hides its site gives no origin.
- `http.py`, `robots.py`, `revsearch_common.py`, `factcheck_rules.py` and `board_evidence.py` follow, so the page
  requested, recorded, credited and listed is one (see "Decisions").
- `docs/EVIDENCE-RULES.md` section 5, the five rows of `docs/DATA-SOURCES.md` and `docs/ARCHITECTURE.md` are current.
- Tests: `tests/test_origin_names.py` (new, with the corpus of unchanged names), `tests/test_origin_proxy_forms.py`,
  `tests/adversarial/test_board_m10_03_attacks.py`. `tests/test_origin_archive_forms.py` needed no change.

## Follow-ups

- Google's AMP viewer behind a percent-encoded or doubled path (`/%61mp/s/`, `//amp/s/`, `/amp//s/`) stays
  `domain:google.com`, as before; whether Google serves such an address was not checked. By: M10-99 (plan).
- An open redirect through an archive short link that names no site (`archive.ph/<id>` in the middle of the chain, the
  request naming the final site) is not found, as before: compare the step with the next hop that has an origin. By:
  M10-99 (plan).
- An internationalised host inside a capture path gives the site when typed and no origin once recorded (percent-encoded),
  as before; the recorded result is the safe one. By: M10-99 (plan).
