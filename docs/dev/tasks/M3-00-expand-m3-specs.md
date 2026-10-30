# M3-00: [ARCH] Expand M3 specs

- Status: done
- Tags: [ARCH]
- Depends on: M2-99
- Read first: `docs/dev/tasks/README.md` ("Milestone kickoff tasks"), `docs/EVIDENCE-RULES.md`,
  `docs/DATA-SOURCES.md`, `docs/VALIDATION.md` (M2 Intake), `docs/dev/PLAN.md` (backlog),
  `docs/dev/IDEAS.md`

## Goal

Every M3 task has a `ready` spec with exact interfaces and testable criteria; decisions that
change architecture, evidence rules, privacy or scope are written as ADRs for the maintainer to
approve; every backlog item targeted at M3-00 or an M3 task is placed in a task; the web
services M3 uses are re-verified.

## Deliverables

- ADRs (all `proposed`): 0014 reverse search engines and upload policy, 0015 fetched files and
  derived origins, 0016 match classes, first-seen times and the provenance tags, 0017 intake gate
  revisions (amends ADR-0013).
- Specs: M3-01 to M3-11 (M3-09, M3-10 and M3-11 are new tasks), this spec.
- `docs/dev/PLAN.md`: new tasks and their order, M3-05 renamed, backlog ticks with pointers,
  B-087.
- `docs/dev/IDEAS.md`: I-001 and I-002 stay parked (noted), I-006 to I-008 new.
- `docs/DATA-SOURCES.md`: web services re-verified on 2026-10-30; `docs/ARCHITECTURE.md`:
  `revsearch.py` row; `docs/decisions/README.md`: index.

## Decisions

### Task list and order

| Order | Task | Why there |
|---|---|---|
| 1 | M3-01 `revsearch.py` manual | candidate lists for `fetch.py --candidates`; no network |
| 2 | M3-02 `fetch.py` | every later task reads fetched files; carries the HTTP hardening (B-004 to B-006) |
| 3 | M3-11 Intake gate revisions | independent of the pipeline; EVIDENCE-RULES PR |
| 4 | M3-09 Board: fetched files, derived origins | needs `irr.fetch/1` and `irr.revsearch/1`; builds the resolver and merge-link API; EVIDENCE-RULES PR |
| 5 | M3-03 `match.py` | needs fetched images; registers its resolver and merge links (M3-09 API) |
| 6 | M3-04 `firstseen.py` | needs match results; registers its resolver in the match group |
| 7 | M3-10 Board rules for the provenance tags | rules before predicates, as M2-12 before M2-07; EVIDENCE-RULES PR |
| 8 | M3-06 Gate predicates | needs both schemas and the final rules |
| 9 | M3-05 API mode | optional; after the manual pipeline works end to end |
| 10 | M3-07 Regression case | needs the whole pipeline |
| 11 | M3-08 [MAINTAINER] validation | needs the case and API mode |

M3-09, M3-10 and M3-11 change `docs/EVIDENCE-RULES.md`, so their PRs wait for the maintainer;
with the ADRs approved at this review, that approval is a check that the text matches the ADRs.

### Backlog items placed

| Item | Decision | Task |
|---|---|---|
| B-004, B-005, B-006 HTTP hardening | DNS pinning, an overall deadline, bounded decoding | M3-02 |
| B-009 Wayback endpoints | CDX on `web.archive.org`, availability fallback on `archive.org`, "unavailable" distinct from "none" | M3-04 |
| B-013 derived origins | `domain:` of the recorded final URL; one platform = one origin | M3-09 (ADR-0015 s3) |
| B-015 `ORIGIN_AI` single item | rule matches stored in the firstseen record | M3-04, M3-06 (ADR-0016 s3) |
| B-027 read files traced to a fetch | `irr.fetch/1` lists its files; read items cite fetched files | M3-02, M3-09 (ADR-0015 s1-2) |
| B-029 merges | need one object linking both origins (a cross-site redirect, or near-duplicates in one match record); reduce supporting items only | M3-09 (ADR-0015 s5) |
| B-030 agent-typed origins | `observed`/`inferred` carry `agent` | M3-09 (ADR-0015 s4) |
| B-037 AI tags with `ORIGIN_TRACED` | second conflict pair | M3-10 (ADR-0016 s4) |
| B-040 quotes | 8 letters or digits; NFKC except `No` | M3-09 (ADR-0015 s8) |
| B-043 `EARLIER_COPY` targets | time claims with a value only; the `SKILL.md` half goes with B-017 (M6-01) | M3-06 |
| B-047 tracing of measured keyframes | `match.py` lists intake, keyframes and fetch envelopes | M3-03 |
| ADR-0011 decision 7 (re-run of `match` at verdict) | no re-run of `match.py` or `firstseen.py` at `verdict`; `report.py` left to M6-00 | ADR-0016 section 5 |
| B-049 `C2PA_AI_EDIT` | trusted generative edit on the chain; `MANIPULATED` gate; no size condition; `C2PA_CAPTURE` with `LOCAL_EDIT` is a conflict pair | M3-11 (ADR-0017 s4), M3-10 (ADR-0016 s4) |
| B-050 interim trust list | stays out; revisited with M6-05 counts (B-087) | M3-11 (ADR-0017 s7) |
| B-051 expiry without time stamp | documents corrected; no gate change | M3-11 (ADR-0017 s6) |
| B-052 trusted incomplete AI summary | `META_AI` | M3-11 (ADR-0017 s5) |
| B-053 QuickTime creation time | unsigned capture field, display only | M3-11 |
| B-054 flat pHash | `is_flat` separate; `match.py` ignores pHash for flat pictures (`phash_distance: null`); `phash` unchanged | M3-03 (ADR-0016 s1) |
| B-055 Pillow/numpy versions | closed: `match.py` recomputes hashes in one run and records its tool versions | M3-03 |
| B-056 invisible characters | `untrusted.strip_invisible`, shared | M3-02 |
| B-057 IPTC terms | checked in M3-11, else in M3-08 from a local machine | M3-11 |
| B-058 to B-061 capture gaps | normalised types, `capture_compatible` allowlist, clean store, agreeing times | M3-11 (ADR-0017 s1-3) |
| B-062, B-064 copies of outputs and agent notes | refused as `read` sources; outside origin for corroboration | M3-09, M3-10 (ADR-0015 s2, s6) |
| B-063 predicate error after a re-run | stays blocking until a new run | M3-09 (ADR-0015 s7) |
| B-065 schema declarations | each new schema declares its families and an origin resolver; `irr.firstseen/1` counts in the `irr.match/1` group; unresolvable pointers refused | M3-09, M3-03, M3-04 |
| B-066 manifest-less ingredient failures | `ingredient_failure_codes`; blocks capture | M3-11 (ADR-0017 s2) |
| B-070 keyframes on a real pan | in the M3-08 runbook | M3-08 |

New backlog item: B-087 (M6-05) revisit the interim trust list with the M6-05 counts.

### Ideas

- I-001 (alias table): stays parked; ADR-0015 derives `domain:` origins and counts one platform
  as one origin, which the table would refine. Trigger kept.
- I-002 (trusted capture time contradicting the claim): stays parked (ADR-0016 section 6).
- I-003: taken up in M3-11 (`C2PA_AI_EDIT`).
- New: I-006 Yandex Cloud Search API, I-007 engine crawl dates or declared dates as gate times,
  I-008 Save Page Now.

### Service re-verification (2026-10-30)

Recorded in `docs/DATA-SOURCES.md`. Main changes: Bing Search APIs retired (2025-08-11); Google
sued SerpApi (2025-12-19); Google Cloud Vision `WEB_DETECTION` and Yandex Cloud `searchByImage`
exist as official paid APIs, neither gives dates; TinEye's API gives `crawl_date` per backlink;
the CDX API is not served on `archive.org` and cannot be reached from cloud sessions; the
Internet Archive throttles automated traffic with HTTP 429 since September 2026. Several primary
pages (Google, Microsoft, TinEye, ogp.me, rfc-editor.org) do not resolve from the cloud session;
facts from search snippets are marked and re-checked in M3-08.

### Review before the PR

The `reviewer` subagent found eleven blocking issues in the first draft; all were fixed:
two tasks depended on tasks scheduled after them (M3-01 now runs first; `match` and
`firstseen` register their resolvers through M3-09's API); the ADR-0011 decision 7 question for
`match` was unanswered (ADR-0016 section 5); a candidate cited through `match` and `firstseen`
counted as two groups (one resolver group now, B-065); typed origins at unresolvable pointers
counted as independent sources (now refused); a `read` quote of a URL the agent chose got an
outside origin (`read` may not cite the four M3 schemas); merges could join any two origins in
one file (now one linking object, and merges reduce supporting items only); one page could get
two origins through redirects or a CDN host (the page fetch item's final URL only); returning no
pHash for flat pictures would have broken keyframe deduplication (`is_flat` is separate); a
regression criterion was inverted; `edited` could not be reached because alignment required a
PSNR that a local edit breaks (alignment is geometric, PSNR outside the flagged blocks); the
`C2PA_CAPTURE`/`LOCAL_EDIT` half of B-049 was lost (a conflict pair). Non-blocking findings
applied: the earliest copy must show the whole subject; a digest-filtered CDX query; file names
that keep two sites' identical bodies apart; per-HTTP-call deadline; rule-file format;
re-encoding function; Interface sections for M3-07, M3-08 and M3-10.

### Questions for the maintainer

1. **ADR-0014 decisions 2-3:** no browser automation; PLAN M3-05 becomes API mode with TinEye
   and Google Cloud Vision only; Yandex Cloud parked (I-006).
2. **ADR-0014 decision 4:** API mode sends a metadata-free re-encoded copy, never the subject
   file, and needs `--allow-upload` also for a URL-only request.
3. **ADR-0015 section 2:** a `read` item may cite only a fetched page's `.txt` or a recorded
   output; texts the agent writes can be `inferred` (cap 2) at most.
4. **ADR-0015 section 3:** origins of fetched files are `domain:` of the final URL; one social
   platform counts as one origin (undercounts accounts; no URL table, I-001 parked).
5. **ADR-0015 sections 2-6:** `read` items may not quote the four M3 schemas (their strings are
   URLs and excerpts); items at pointers no resolver handles are refused; `observed`/`inferred`
   carry `agent`; a merge needs one object linking both origins (a cross-site redirect, or
   near-duplicates in one match record) and reduces only supporting items, never a
   contradiction; `META_AI` corroboration needs a `domain:`, `account:` or `service:` origin.
6. **ADR-0016 section 2:** only a digest-matched Wayback capture of the image URL dates a copy for
   the gates; declared page dates and page captures are shown and citable as `read` evidence but
   cannot decide `OUT_OF_CONTEXT` (alternative: I-007).
7. **ADR-0016 section 3:** `LOCAL_EDIT` moves to `irr.firstseen/1` and needs an edited variant
   archived before any unedited copy (known risk: an unarchived original subject is tagged by an
   archived edit; measured in M3-08); `ORIGIN_AI` needs corroboration like `META_AI`; the
   earliest copy behind `ORIGIN_TRACED` and `ORIGIN_AI` must show the whole subject.
8. **ADR-0016 section 4:** `ORIGIN_TRACED` together with an AI tag, and `C2PA_CAPTURE` together
   with `LOCAL_EDIT`, are `CONFLICT` (B-037, B-049).
9. **ADR-0016 section 1:** the provisional match thresholds (PSNR 30/28 dB, pHash <= 8,
   dHash <= 10, local region 0.5-50 %), measured in M3-08.
10. **ADR-0017 sections 1-2:** `C2PA_CAPTURE` only with source types in {`digitalCapture`,
    `computationalCapture`, `minorHumanEdits`} (`humanEdits` blocks it), no `parentOf`
    ingredient and no failures anywhere in the store.
11. **ADR-0017 section 4:** `C2PA_AI_EDIT` as a `MANIPULATED` gate without a size or region
    condition.
12. **ADR-0016 section 5:** no re-run of `match.py` or `firstseen.py` at `verdict` (ADR-0011
    decision 7).
13. **ADR-0017 sections 6-7:** no gate change for expired certificates without a time stamp
    (documents and SCRIPT-CONTRACT section 7 corrected); the interim trust list stays out until
    M6-05.

### Maintainer decisions (2026-10-30)

- ADR-0014, ADR-0015, ADR-0016 and ADR-0017 accepted as proposed.
- Questions 1-13 approved as proposed: no browser automation and API mode with TinEye and
  Google Cloud Vision only; metadata-free uploads behind `--allow-upload`; `read` evidence from
  fetched pages and allowed recorded outputs only; derived `domain:` origins (one platform, one
  origin); merges by one linking object, supporting items only; archive-digest-only
  `EARLIER_COPY`; `LOCAL_EDIT` from `irr.firstseen/1` with its known risk; `ORIGIN_AI`
  corroboration; the two new conflict pairs; provisional match thresholds; the stricter
  `C2PA_CAPTURE` and `C2PA_AI_EDIT`; no re-run of `match`/`firstseen` at `verdict`; documents
  corrected for expired certificates; the interim trust list stays out until M6-05.

## Outcome

- ADRs 0014-0017 proposed; specs M3-01 to M3-11 `ready` (M3-09, M3-10, M3-11 new); PLAN order,
  M3-05 renamed to API mode, 32 backlog items placed, B-087 new; ideas I-006 to I-008;
  DATA-SOURCES web services re-verified on 2026-10-30.
- Two `reviewer` passes: eleven blocking findings in the first draft and two in the second, all
  fixed (see "Review before the PR"; the second pass added a unique candidate key across imports
  and corrected two rows of the backlog table).
- Waiting for the maintainer to answer the questions above and approve the ADRs; no M3
  implementation starts before that.

## Follow-ups
