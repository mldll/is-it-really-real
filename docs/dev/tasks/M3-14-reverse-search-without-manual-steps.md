# M3-14: [ARCH] Reverse image search without manual steps, within the engines' terms

- Status: ready
- Tags: [ARCH]
- Depends on: M3-05
- Read first: ADR-0014, `docs/DATA-SOURCES.md` (reverse search rows), `docs/dev/IDEAS.md`
  I-006, `skills/is-it-really-real/SKILL.md`

## Goal

Manual mode (the person uploads the picture to four engines and copies up to 25 result lines
per engine) takes 10-20 minutes per subject. That is acceptable for validation but not for the
finished skill. After this task, an ADR fixes how the skill runs reverse image search with no
manual steps wherever that can be done without breaking any engine's terms, and what it does
otherwise (skip with a clear warning). The implementation tasks follow from the ADR.

## Facts gathered in the M3-08 review (2026-11-02)

- robots.txt for `User-agent: *` disallows the engines' image-search result pages: Bing
  `/images/search?`, `/images/searchbyimage`, `/search`; Yandex `/images/*` (only the
  `/images/` start page allowed; read through the Wayback Machine, yandex.com did not answer
  from the maintainer's network); Baidu `graph.baidu.com` everything except `/pcpage`; Google
  `/search`; TinEye its internal `/api/v1/...` search endpoints.
- Terms: Google forbids "automated means to access content ... in violation of the
  machine-readable instructions on our web pages (for example, robots.txt files ...)"; Microsoft
  forbids circumventing access restrictions, "impermissible scraping" among them. The Yandex and
  TinEye terms texts could not be loaded and must be read before the ADR.
- Official APIs: Google Cloud Vision `WEB_DETECTION` (first 1,000 a month free), TinEye
  (prepaid), Yandex Cloud `searchByImage` (paid, parked as I-006). Bing has none since 2025.
- geo-sleuth (MIT, `Oldcircle/geo-sleuth`) drives the Baidu and Yandex web pages with headless
  Playwright: it requests pages those robots.txt files disallow, launches Chrome with
  `--disable-blink-features=AutomationControlled` (hides the automation flag), downloads Baidu
  thumbnails with a desktop Chrome user agent and a Baidu `Referer`, and stops at CAPTCHAs.

## Questions for the maintainer (before the ADR)

1. Engine-page automation (Playwright or similar) is ruled out for every engine whose robots.txt
   disallows the pages it would drive. Agreed?
2. ADR-0014 decision 2 already allows an agent with its own browser tool to use the engines
   by hand, with the person's consent to the upload. Keep that (and document it in `SKILL.md`
   as the fallback, one search per engine, the person present), or revise it, given that the
   engines' robots.txt disallow automated access to those pages? The opt-in for script uploads
   is `--allow-upload` (ADR-0014 decision 3); the browser path's consent is the person's.
3. Yandex Cloud `searchByImage` as a third API (I-006): take up, or stay parked?

## Interface

An ADR in `docs/decisions/` and `ready` specs for the implementation tasks it names; no code.

## Deliverables

ADR-0019 (proposed): the order of providers (APIs with keys, then the fallback of question 2 if
allowed, then skip with a warning), the warning text and where it appears (summary, report,
verdict notes), what `doctor.py` reports, and the follow-up implementation tasks with specs.
`docs/DATA-SOURCES.md` rows re-verified.

## Acceptance criteria

1. The ADR answers the three questions and cites the robots.txt and terms texts it relies on,
   with dates.
2. Each provider in the ADR has an implementation task with a `ready` spec.

## Out of scope

Implementation.

## Decisions

## Outcome

## Follow-ups
