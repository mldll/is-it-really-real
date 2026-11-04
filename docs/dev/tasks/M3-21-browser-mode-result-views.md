# M3-21: [ARCH] Which result views browser mode reads when the exact-match views are unreachable

- Status: ready
- Tags: [ARCH]
- Depends on: M3-15, M3-20
- Read first: M3-17 "Findings of the first recording attempt", ADR-0019 sections 2-5 and 9,
  ADR-0020, ADR-0014 decisions 5-6, `match.py` (classes, `candidate_sources`), `fetch.py`
  (candidate images, robots.txt handling), `docs/DATA-SOURCES.md` (Bing, Google Lens), the
  saved pages in `validation-media/M3-17/` (the maintainer's machine only)

## Goal

Question: what does `browsersearch.py` read from Bing and Google Lens, now that the views
ADR-0019 section 2 names cannot be read by an automated browser?

ADR-0019 reads only "the same picture on a page": Bing's "pages including this image" and Lens's
"exact matches". M3-17's first recording attempt (2026-11-04) found:

- **Bing:** "Pages with this image" always shows a verification page to the automated browser,
  and once a person solves it Bing shows a text web search for its caption of the picture, not
  the pages. The default "Overview" view loads without a challenge. Its tiles are visual matches,
  each with the page, the title and the picture's own address.
- **Lens:** "Exact matches" gives only `google.com/goto?url=<token>` links (no page address in the
  HTML; robots.txt disallows `/goto?`). The default "All" view mixes visually similar pictures,
  and each tile carries the picture's own address and its page (`data-im`).

This task decides what each engine's parser reads, and amends ADR-0019 (sections 2, 4, 5 and,
if needed, 3) and the M3-17 spec. It then stops for the maintainer.

## Options to weigh

1. **Read the default views** (Bing Overview tiles, Lens "All" tiles), with each tile's own
   picture address. `match.py` then decides which candidates are copies, as it does for every
   lead (ADR-0014 decision 5). Weigh: more candidates that are not copies (fetch time, the
   25-result limit); the picture address comes with every hit, so no page-picture step
   (ADR-0020) is needed for these; Bing's tiles are "visual matches" by name.
2. **Resolve Lens `/goto` tokens** with one request each (the 302 gives the page). Weigh:
   robots.txt `Disallow: /goto?`, up to 25 more automated requests to Google, ADR-0019's "one
   search" framing.
3. **Read a person's view instead:** whether a person's own browser profile (signed in, or
   simply used before) gets direct links in Lens "Exact matches" and no challenge on Bing's tab
   (M3-08 reported page addresses there). Weigh: ADR-0019 section 3 (the browser keeps its own
   profile in `.irr-cache/`, not the person's).
4. **Drop an engine from browser mode** and rely on API mode (ADR-0019 section 9) or the agent's
   own browser tool for it.

## Also to settle (from the same findings)

- **Bing and the persistent profile:** a second upload from a used profile ended on the Images
  home page in 3 of 3 runs; a fresh profile worked in 6 of 6. Keep the persistent profile
  (ADR-0019 section 3), make Bing use a fresh one, or find the cause first.
- **File input per engine:** Lens's upload input is not the page's first `input[type=file]`
  (ADR-0019 section 4, step 2).
- **View state in the flow:** `run_search` clicks `MATCHES_VIEW` only on state `results`; reading
  a non-default view needs a state for "a results page in another view".
- **Page size:** Lens "All" was 4.1 MB, close to the 5 MiB `MAX_PAGE_BYTES`.
- **Verification fixtures:** Google's page shows the machine's IP address; fixtures of it are
  synthetic or stripped.

## Deliverables

1. An amendment to ADR-0019 (or a new ADR) with the decision on each point above, status
   `proposed`.
2. The M3-17 spec revised to match (interface, acceptance criteria, fixtures), status `ready`
   once the decision is approved.
3. `docs/DATA-SOURCES.md` rows for what is read, if they change.

## Out of scope

Writing the parsers (M3-17); `SKILL.md` (M6-01).

## Decisions

## Outcome

## Follow-ups
