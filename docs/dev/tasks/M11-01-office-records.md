# M11-01: A statistics office's record of its own figure

- Status: done
- Tags: none
- Depends on: none
- Read first: `docs/decisions/0039-claims-mode-extended.md` section 1, `docs/EVIDENCE-RULES.md` sections 7, 10, 11.5 and 11.6,
  `irr_common/board_rules_claims.py` (`_supported`, `_origin_rules`, `_weightless`, `_gate_items`, `_confidence`,
  `claims_counts`), `irr_common/board_gates.py` (`_source_quoted`), `irr_common/factcheck_rules.py` (`publisher_for`),
  `irr_common/gates/fetch.py` (`rated_review`), `references/claims-method.md` steps 4-6

## Goal

A figure that only one statistics office produces can be `SUPPORTED` by that office's own page. Every other claim keeps
needing two independent sources.

## Deliverables

- `data/statistics-offices.json` with its loader and lookup; the tag `OFFICE_RECORD`; the path in the claims rules.
- `docs/EVIDENCE-RULES.md` (tag table, 11.5, 11.6, invariant I33), `docs/DATA-SOURCES.md` (the list's source),
  `docs/LIMITATIONS.md`, `references/claims-method.md` (steps 4-6), the report's line for one office.
- Tests, and the evidence-auditor's attacks.

## Interface

**The list.** `irr.statistics-offices/1`: `schema`, `version`, `source`, `retrieved`, and `offices[]` with `name`, `state`
(ISO 3166-1 alpha-2, or `EU`) and `sites[]`, each `{"host": "...", "path": "/..."}` with `path` optional. It holds Eurostat and
the national statistical offices of the EU, EFTA and other OECD member states; for the United States the Census Bureau, the
Bureau of Labor Statistics and the Bureau of Economic Analysis.

- Each address is taken from the address book of Destatis
  (<https://www.destatis.de/EN/Service/Address-Book/_node.html>), and the four offices it lacks (Destatis itself and the three
  of the United States) from their own sites; `source` says so. The UN Statistics Division's list is not used (decided by the
  maintainer on 2026-12-26). If a source cannot be opened, stop and ask the maintainer; do not write the list from memory.
- The terms of the page used are read and recorded in `docs/DATA-SOURCES.md` before anything is taken from it.

**The lookup.** `office_for(url) -> Office | None`, modelled on `publisher_for`: `http(s)` only, the host read as the origin
reads it. An entry whose host is a registrable domain lists every host under it; any other entry lists that host alone, with or
without `www.`. With a `path`, the URL's path must be that path or go on after it with `/` (`/eurostat` lists
`/eurostat/web/x`, not `/eurostatistics`). A path with `.` or `..` segments or percent-encoded separators gives None.

**The tag.** `OFFICE_RECORD` is derived for a claims-mode `read` item that carries `SOURCE_QUOTED`, when

1. `office_for` finds the recorded `final_url` of the fetched page, and that address is no archived or proxied copy;
2. the item's target is a claim of kind `number`;
3. the quote holds every figure of the claim's `span` (first "a figure"; see "Decisions").

*Figures* are the runs of digits of a text, in any script's decimal digits, with single separators between digits removed (`.`,
`,`, `'`, `’`, space, no-break and thin space): `3.7` and `3,7` are both `37`; `389,200` and `389 200` are both `389200`. A run of
exactly four digits from 1900 to 2099 is a year and never enough alone (see "Decisions"). A span with no figure left ("two million") gives no tag. The
comparison can only withhold the tag; that two figures are equal does not say that they mean the same.

**The rule (11.6).** `SUPPORTED` also holds for a claim `C` of kind `number` when `score(C) >= T`, a supporting gate item for `C`
carries `OFFICE_RECORD`, no gate item contradicts `C`, and no text comparison is missing (as now).

- 11.5's rule on the text's own origin does not take weight or gate from an item with `OFFICE_RECORD` on this claim. Such an
  item is not one of the two origins of the ordinary path.
- Confidence through this path is `medium`. When the ordinary path holds too, the confidence is the ordinary one.
- An item of a listed influence network keeps no weight, whatever else it carries.
- The verdict's deciding gate names `OFFICE_RECORD` and the item. The report adds one fixed line: the figure rests on one source,
  the office that publishes it, and nobody else confirmed it. `ONE_OFFICE_LINE` stays for claims that still lack a second
  origin.

**I33.** `OFFICE_RECORD` is given on a claims-mode board only, only from an `irr.fetch/1` output that this run recorded, only for
a page of `data/statistics-offices.json` and a `number` claim. It never counts for `CONTRADICTED` and never raises the number of
origins of a claim.

**The method.** For a figure of a listed office, one quote of the office's page at its strength is enough. Before citing it, check
that the period, the unit, the place and the definition are the claim's. A figure a post credits to an office but the office's
page does not hold is not supported; look for a second source against it as usual.

## Acceptance criteria

1. On a synthetic run, one quote (strength 10) from a listed office's page supports a `number` claim: `SUPPORTED`, `medium`. The
   same with the text's `--url` on the office's site, and with the page that holds the text itself.
2. The same quote gives `UNVERIFIED` when the claim is of another kind, the page is not listed, the page is an archive's or
   proxy's copy, the quote lacks the figure or shares only a year with the claim, the score is below `T`, or a gate item
   contradicts the claim.
3. One office's contradicting quote alone gives `UNVERIFIED`; no existing condition of `CONTRADICTED` changes.
4. An office item and one independent origin give `high` only where the ordinary rule gives it without the exception.
5. Lookup tests: a registrable domain, an exact host, a path, `/eurostatistics`, `ec.europa.eu` outside `/eurostat`, upper case,
   a trailing dot, user info, a look-alike with `ß`, `..` and `%2f` in the path.
6. Figure tests: the separators above, Arabic-Indic digits, `2026` alone, "two million", `1,234` against `12,34` (equal by design:
   stated in the docstring).
7. Every recorded claims run in `tests/` without an office item keeps its verdict and confidence.
8. The evidence-auditor finds no way to a verdict through a page that is not a listed office's own; `bash scripts/dev/verify.sh`
   passes.

## Out of scope

Ministries, central banks, health agencies, courts; `quote` claims; contradiction by one office; media mode; reading tables or
data files.

## Decisions

- **The source of the list** (decided by the maintainer on 2026-12-26, after this spec was published): Destatis' address book,
  and for the four offices it lacks their own sites; the UN list is not used. The spec named both lists, and Destatis' address
  has moved; "The list" above is corrected.
- **A host the book gives is kept as it is given**, less `www.`: `dzs.gov.hr`, `csu.gov.cz` or `slovak.statistics.sk` are no registrable
  domains, so they list themselves alone. `www.llv.li` (with the office's path) keeps its `www.`, since `llv.li` would list
  every host of Liechtenstein's administration.
- **`bls.gov` answered 403** ("Access Denied", the page names the bureau and its rules for automated requests). That page is
  the bureau's own, so it confirms the name and the address; nothing else was requested there.
- **A path is checked on every URL**, not only for entries with a `path`: the spec's sentence names no exception, and the
  check can only withhold the tag. A backslash anywhere in the URL gives None too (browsers read it as `/`).
- **A narrow no-break space** (U+202F) separates digits like the thin space: several offices write it.
- **The year test runs after the separators are removed**, as the spec defines a run, so `2,026` is read as a year too.
- **What a figure of the quote is** (decided by the maintainer on 2026-12-26, after the audit; ADR-0039 section 1 and
  EVIDENCE-RULES 11.5): the quote holds every figure of the span, years too, and one that is no year; only whole figures
  count, read where the words stand in the page and in the checked text; a figure in the search words or parameters of the
  page's addresses does not count, except a plain year (`2026`; a span's `1,950` is a number).
- **Gaps inside a line are a stated limit** (decided by the maintainer on 2026-12-26): `fetch.py` stores each as one space,
  so "Week 1" and "200" in one line of a `<pre>` table read as 1200; four strict xfails hold the cases.
- **A line for a claim with other support:** "nobody else confirmed it" stands only where no other item with weight supports
  the claim. Else the line says that the evidence is not enough without the office's record, and names every such record.
- **An open office path needs no second origin**, so `ONE_OFFICE_LINE` and the hint for two sources stay away from it; its
  `missing:` note names the record.
- **The exception for the text's own office holds only while the path is open** (no gate item contradicts the claim). The spec
  gives the item its weight "on this claim"; with a contradicting gate item that weight could keep a false rating from
  deciding, against criterion 3 ("no existing condition of `CONTRADICTED` changes"). EVIDENCE-RULES 11.5 and I33 say so.
- **The ordinary path is read without that weight**, score and confidence, so `high` is given exactly where it was (criterion 4).
- **No `not counted:` note for `OFFICE_RECORD`:** it always stands beside `SOURCE_QUOTED`, whose note covers the item. When a
  contradicting item closes the path, the `missing:` note names both.
- **The template sentence of a `SUPPORTED` verdict** has a form for a claim that rests on one office: the old one says that
  each claim has two origins.

## Outcome

- `data/statistics-offices.json` (47 offices) and `irr_common/offices.py`: `office_for`, `figures`, `holds_figures`.
- `OFFICE_RECORD` in `board_gates.py`; the office path in `board_rules_claims.py`, with the text's own office kept while no gate
  item contradicts the claim; its lines in `verdict`, `report.md` and `answer.md`.
- EVIDENCE-RULES 7, 11.5, 11.6, I9, I28 and I33; the method, `SKILL.md` and the limitations.
- Beyond the spec: the comparison of figures is stricter (see "Decisions"), after the audit found three ways round the first one.

## Follow-ups

- Moved or missing addresses: the list keeps the hosts of the address book, some of which list one host only (`statbel.fgov.be`,
  `bfs.admin.ch`, `nso.gov.mt` and others). Look at the list again at each release (ADR-0039) - by: M11-98.
- `fetch.py` can be refused by `bls.gov` (403 for automated requests). See in the pilot whether its figures can be read - by:
  M11-90.
- Nothing says why a quote of an office's page got no tag (a figure of the span it lacks, a figure of the request): a note that
  names the figure would tell the agent to quote more or to shorten the span - by: M11-06.
- A sentence with a year right before a number ("2026 389,200") gets no record. Count such cases in the pilot - by: M11-90.

