# M11-03: More archive and proxy addresses

- Status: ready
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

- **The forms are found on the decoded path** (`origin.py`, `_archive_host`), with repeated slashes too, so an address of
  one that cannot be read gives no origin and never the service's own. Only plain addresses are read as the site.
- **Jina Reader has no pages of its own:** any path of `r.jina.ai` that is no address gives no origin (`/`, `/docs`, a
  percent-encoded address). `archive.wikiwix.com/cache` without the slash is a cache page too.
- **Arquivo.pt's parameter `m`** is decoded once; `M` beside it counts as a repetition; a space in the path (`+`) hides no site.
- **A copy that lost its origin still counts as a site in the redirect-hub check** (`named_site`): as the service's own, which
  is what these addresses were before. Without this the task would have weakened ADR-0023 section 1.7.
- **Documentation:** the README of Jina Reader was opened; the pages of the UK archive and Arquivo.pt were read as search
  excerpts (not reachable from the cloud session).
- **Criterion 5:** besides the corpus test, every address in the repository's files (3,210) was compared with the release
  before: only addresses of the four forms changed.

## Outcome

## Follow-ups
