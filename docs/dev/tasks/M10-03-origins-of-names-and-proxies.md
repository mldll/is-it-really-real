# M10-03: Origins: names with `ß`, and copies on Google's proxies

- Status: ready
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
- A capital, lunate or mathematical sigma stays `σ`, as before: Python's `lower` writes `Σ` at the end of a word as `ς`,
  which would now name another site (`origin._plain_sigmas`).
- `url_names_domain` reads the Unicode form of a `ß` name too, and an open redirect onto a copy that hides its site is
  still found by the copy's host (`board_evidence._names_copy_host`): without both, ADR-0025 section 5 would have
  become weaker through this task's changes.
- Every occurrence of `_x_tr_enc` and `_x_tr_hp` counts; the parameter names are matched as documented (case included).

## Outcome

## Follow-ups
