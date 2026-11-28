# M6-27: A review page named by its article slug (ADR-0031 section 2)

- Status: todo
- Tags: none. The rule was decided by the maintainer on 2026-11-28 (M6-12 F3; the maintainer chose the same
  article slug over the label-to-path equivalence). A maintainer-role session may merge when every EVIDENCE-RULES
  edit maps to ADR-0031 section 2 (`docs/dev/WORKFLOW.md`, "Merge policy").
- Depends on: M6-12 (results merged)
- Read first:
  - ADR-0031 section 2, ADR-0030 section 11 (3) and its wording R-10;
  - EVIDENCE-RULES section 7 (`FACTCHECK_MATCH`, `FACTCHECK_AI` and `FACTCHECK_EDIT` rows) and section 9 (I25);
  - `scripts/irr_common/gates/match.py` (`page_key`, `factcheck_review`), `scripts/irr_common/factcheck_rules.py`
    (`publisher_for`), `data/factcheckers.json`, `data/README.md`;
  - the M6-12 runbook, F3.

## Goal

A review page lends its rating to its body picture whichever host spelling a search engine returned.

Use case: keyless R5 in M6-12 tier A. The page `hoax-alert.leadstories.com/2026/02/<slug>.html` carries a review
whose own `url` is `leadstories.com/hoax-alert/2026/02/<slug>.html`, and the page's identical copy of the subject
gets no `FACTCHECK_AI`. After this task it does, and keyless R5 is `AI_GENERATED`, decided by `FACTCHECK_AI` as well as `ORIGIN_AI` (the
confidence as the board derives it: in keyless R5 the review copy and the earliest copy are one row, M6, so one
origin).

## Deliverables

- `gates/match.py`: the review's own URL and the page's final URL count as one page when either of these holds:
  - their `page_key`s are equal, as today;
  - all three conditions of ADR-0031 section 2 hold: both hosts fall under the same fact-checker table entry, the
    query is exact, and the same last non-empty path segment is an article slug.

  A generic last segment never counts. The list of generic segments is a versioned data file with its sha256 in
  the match record's `tools` (choose its name). Set the minimum slug length with tests; it can only narrow the
  rule. Record both under "Decisions", and the length in EVIDENCE-RULES. The slug path applies only to a record
  whose sha256 of the table equals the installed one; any other record keeps the exact `page_key` comparison
  (ADR-0031 section 2). Docstrings say what a match means and does not mean (one article, not the same bytes).
- EVIDENCE-RULES section 7 (the three rows) and section 9 (I25), mapped to ADR-0031 section 2 in the PR body.
  Claude writes the wording.
- `references/reading-results.md` (the review's own URL), `data/README.md` (the new table).

## Acceptance criteria

1. The Lead Stories pair above: the page's identical copy gets `FACTCHECK_AI`; the same with a `FACTCHECK_MATCH`
   rating class and a `FACTCHECK_EDIT` one.
2. A generic last segment (`index.html`, `amp`, an empty path), a slug under the minimum length, a different query,
   or hosts under two fact-checker entries or none: no tag, as today.
3. The same slug under the same entry but a different path (`/2025/<slug>` against `/2026/<slug>`): one page (the
   stated cost of ADR-0031 section 2, pinned by a test that names it).
4. A review of another article (a different slug) still lends its rating only to the pictures it names or to the
   page's lead pictures. The rating-class and denial rules are unchanged (the existing M6-18 suites pass).
5. A match record without the new table's sha256 (made before this task), or with another one, keeps every tag it
   gives today through the exact comparison and gets none through the slug path. The tier-A records made at
   `f4250cf` keep their `FACTCHECK_*` tags (R3, keyless R4, R6, keyed R5's M42), pinned on synthetic records of
   their shape.
6. The `evidence-auditor` subagent is run, and nothing blocking remains. Offline only, from the recorded R5 shapes
   and synthetic fixtures.

## Out of scope

Fetching the review's own URL in addition (not needed with this rule); review sites that refuse automated fetches
(I-024).

## Decisions

(Recorded during the task.)
