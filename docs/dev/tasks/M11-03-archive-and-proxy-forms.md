# M11-03: More archive and proxy addresses

- Status: done
- Tags: none
- Depends on: none
- Read first: `docs/decisions/0039-claims-mode-extended.md` section 3, `docs/decisions/0025-rule-decisions-from-m4.md` section 4 and
  amendment A7, `irr_common/origin.py` (`_archive_host`, `_PATH_FORMS`, `_capture`, `archived_url`, `hides_archived_url`,
  `named_site`), `docs/DATA-SOURCES.md` (the archive rows), `tests/test_origin_archive_forms.py`,
  `tests/test_origin_proxy_forms.py`

## Goal

A page read through one of four more services is credited to the site it comes from, or to none, so that it never counts as a
second source beside the page itself.

## Deliverables

- `irr_common/origin.py`; `docs/EVIDENCE-RULES.md` section 5 where it lists the forms; four rows of `docs/DATA-SOURCES.md`.
- The tests above; the strict `xfail` cases `uk-national-archives`, `wikiwix` and `reader-proxy` of
  `tests/adversarial/test_board_m5_06_attacks.py` and the Arquivo.pt one of `tests/adversarial/test_board_m9_05_attacks.py`
  become ordinary tests; the evidence-auditor's attacks.

## Interface

| Service | Address | Origin |
|---|---|---|
| UK Government Web Archive | `webarchive.nationalarchives.gov.uk/ukgwa/<14 digits>[suffix]/<URL>` | the site of `<URL>` |
| | the same host's other pages, `/ukgwa/timeline/<URL>` among them | the archive's own, as now |
| Arquivo.pt | `arquivo.pt/textextracted?m=<URL>/<14 digits>`, plain or percent-encoded | the site of `<URL>` |
| Jina Reader | `r.jina.ai/<URL>`, with or without the scheme of `<URL>` | the site of `<URL>` |
| Wikiwix | `archive.wikiwix.com/cache/` with any path or query | none |

- `<URL>` is read by the existing code for captures: the same encodings, nested copies and refusals. An address of these forms whose
  inner address cannot be read, or that names two (`m=` repeated), gives no origin.
- `[suffix]` is what the existing forms accept.
- `rated_review`, `publisher_for` and every other reader of `archived_url` treat these pages as copies, with no change of theirs.

**DATA-SOURCES**, column "checked": open the page if the session can; else record it as "read as a search excerpt on 2026-12-26".

| Service | Page |
|---|---|
| UK Government Web Archive | <https://www.nationalarchives.gov.uk/webarchive/archive-a-website/how-to-link-to-an-archived-website/> |
| Arquivo.pt | <https://github.com/arquivo/pwa-technologies/wiki/Arquivo.pt-API> (`linkToExtractedText`) |
| Jina Reader | <https://github.com/jina-ai/reader> |
| Wikiwix | no documentation of the address form found |

## Acceptance criteria

1. Every address of the table, in upper-case host, with a trailing dot, with and without `www.` inside, gives the origin above.
2. A page and its copy on each service count as one origin (or the copy as none) for `SUPPORTED` in claims mode and for the
   independence rules of media mode; the four strict `xfail` cases pass as ordinary tests.
3. The text's own site read through each service does not support the text's claims.
4. Generated addresses of the four services give the documented site or no origin, never another site.
5. Every address of the existing corpus test keeps its origin.
6. The evidence-auditor finds no address by which one page gives two origins through these forms; `bash scripts/dev/verify.sh`
   passes.

## Out of scope

Google's AMP viewer on country domains or behind doubled and percent-encoded paths; exact-host entries in a network list;
fetching through any of these services.

## Decisions

- **A form is found however its path is spelled** (decoded, dot segments resolved, repeated slashes; `origin.py`,
  `_path_spellings`), so an address of one that cannot be read gives no origin and never the service's own.
- **Only a plainly written inner address is read** (audit, criteria 4 and 6; EVIDENCE-RULES section 5; decided by the
  maintainer on 2026-12-27): no user info, `\` or
  percent-encoding in the host and no scheme but `http(s)`, at every level inside; no `.` or `..` in any path; the same site in an
  address's parameters once decoded; and no other page on the host of a listed archive's copies or on `google.com` or
  `www.google.com` as the innermost address (a second audit: it can be a copy in another spelling, so such a page read through
  these services cannot be cited). The older forms read some of these as a site; here each could credit a page to another site.
- **Jina Reader has no pages of its own:** any path of `r.jina.ai` that is no address gives no origin (`/`, `/docs`, a
  percent-encoded address). `archive.wikiwix.com/cache` without the slash is a cache page too.
- **Arquivo.pt's parameter `m`** is decoded once and read as `M` too; both together count as a repetition; a space in the path
  (`+`) hides no site.
- **A copy that lost its origin still counts against a merge** (`hidden_service`, in the hub and the open-redirect check; decided by
  the maintainer on 2026-12-27): as
  the service's own site, which it was before. Without this the task would have allowed merges refused until now.
- **Documentation:** the README of Jina Reader was opened; the pages of the UK archive and Arquivo.pt were read as search
  excerpts (not reachable from the cloud session).
- **Criterion 5:** besides the corpus test (`tests/test_origin_names.py`), every address in the repository's files (3,210) was compared with the release
  before: only addresses of the four forms changed.

## Outcome

- `irr_common/origin.py` credits a page read through the UK Government Web Archive, Arquivo.pt's extracted text or Jina Reader to
  the site it copies; a Wikiwix cache page, and an address of these forms that is not plainly written, gives no origin.
- `irr_common/board_evidence.py`: a copy without an origin still counts in the open-redirect and hub checks.
- Tests: `tests/test_origin_more_copies.py`, `tests/adversarial/test_board_m11_03_attacks.py`; the four strict `xfail` cases pass
  as ordinary tests.
- Deviation: the inner address is read more strictly than in the older forms (Decisions).

## Follow-ups

- The older forms have gaps closed here for the four services only (audit): a dot segment (`web.archive.org/./web/2026/<URL>` is
  `domain:archive.org`), `..` inside the archived address, `\` typed or recorded as `%5C`, a host read as a scheme
  (`a.org://b.org`); the client records the address as typed, not as sent - by: M11-99
- An open redirect through an archive.today short link on archive.today's own host merges two sites (audit) - by: M11-99
- Addresses that stay a service's own by the spec, if they serve copies: the UK archive with a stamp of fewer than 14 digits,
  without `/ukgwa` or without a stamp; `wikiwix.com/cache/`; `eu.r.jina.ai` - by: M11-99
- `urlforms.ascii_url` raises instead of returning None for an internationalised host with an invalid port
  (`https://bücher.de:99999/x`) and for a lone surrogate character (audit; called by `fetch.py` and the board's `--url`) - by: M11-99
