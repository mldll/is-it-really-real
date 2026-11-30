# M6-27: A review page named by its article slug (ADR-0031 section 2)

- Status: done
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

## Outcome

`gates/match.names_page` decides whether a review's own `url` names its page: either the same `page_key`, or
`same_article` for a record made with the installed slug table (`tools.factcheck_slugs_sha256`). It serves the
body-picture branch of `FACTCHECK_MATCH`, `FACTCHECK_AI` and `FACTCHECK_EDIT`, and `scripts/dev/factcheck_tables.py`
calls it too. `factcheck_rules.is_article_slug` reads `data/factcheck-generic-slugs.json`: 41 generic segments,
page extensions, `comment-page-` pagination, and a minimum of 12 characters on the percent-decoded segment.
Keyless R5's review copy now gets `FACTCHECK_AI` and decides `AI_GENERATED`. Deviation: narrowings beyond the
three conditions of ADR-0031 section 2 (decisions 3, 8, 9), all on the safe side.

## Decisions

1. **The table:** `data/factcheck-generic-slugs.json` (`irr.factcheck-generic-slugs/1`, version 1), with its
   sha256 as `tools.factcheck_slugs_sha256` in `irr.match/1` (`match.py tools()`). It lists 37 generic last
   segments, compared lower-cased: index and default pages, AMP and print renditions, feeds, embeds, and the
   section names of the recorded review pages and of M6-12 (`fact-check`, `hoax-alert`, `faktencheck`,
   `malditobulo`, `webqoof`, ...). The loader (`factcheck_rules._parse_generic_slugs`) treats as a broken install
   another schema, a missing key, a minimum that is not a positive integer, and an entry that is empty, not lower
   case, padded or holds a `/` (each pinned by a test).
2. **The minimum slug length: 12 characters**, counted on the percent-decoded segment since decision 8 (first
   counted as written, a percent-escape as three). It lives in the
   same table (`min_slug_chars`), so changing it changes the hash and takes the slug path from older records. The
   real review slugs of the recorded pages are 22 to 77 characters long. 12 refuses single words and bare dates (not a date with an extension: `2026-02-15.html` has 15 characters), and
   the generic table also refuses the longer generic names (`default.aspx`, `verification`, `index.amp.html`).
   Pinned by `test_the_minimum_length_is_the_first_that_counts`.
3. **Narrowings on the safe side, beyond the three conditions of ADR-0031 section 2** (the plain-host rule
   confirmed by the maintainer on 2026-11-30, PR #170). The slug path reads a URL
   only when, after `tie_url` with the fragment dropped, it is `https://` (an `http` URL counts, since `tie_url`
   reads it as https) and its authority is a plain lower-case host name. A port (other than the default one
   `tie_url` drops), userinfo, upper case or a trailing dot gives no slug path. The two last segments are
   compared with each other exactly as written, with no case-folding and no percent-decoding, so a differently
   cased slug is another one. The generic and length checks read the decoded segment (decision 8).
   "The query is exact" compares the query with its `?` as written, so an empty query (`?`) differs from none.
   These rules affect neither the use case nor any recorded shape. They keep the spelling tricks of the M6-18
   audit (`test_held_page_key_never_merges_what_section_11_does_not_name`) from getting tags.
4. **Where the rule applies:** only the body-picture branch of ADR-0030 section 2 (a picture the page shows,
   neither named by the review nor a lead picture). A named picture and a lead picture never read the review's own
   URL, as before. `same_article` checks the table entry itself (`publisher_for` of both URLs), besides the
   review's existing same-entry check.
5. **Changed tests.** The shared helper `tests/test_gates_factcheck_match.py::tools` now writes the slug table's
   hash, as `match.py` does. Two M6-18 audit cases, `dot-segment` and `dot-dot` (`/online/./<slug>/`,
   `/x/../online/<slug>/`), end in the page's own slug on the same entry with the same (empty) query. They now
   name the page by the slug path, as ADR-0031 section 2 says. They moved to
   `test_a_dot_segment_spelling_names_the_page_by_its_slug`. Every other case of that audit still gives no tag.
6. **Tier-A records at `f4250cf`:** the real records are on the maintainer's machine. AC5 pins synthetic
   records of their shape: R3 and R6 body copies, R4 lead and body copies, keyed R5's M42, each review's own
   `url` equal to the page's by `page_key`, with and without the slug hash. These records keep their tags through
   the exact comparison. M6-28 re-checks the real ones. The test runs each shape with no slug hash, a foreign one and the installed one, so a
   foreign hash is shown to take only the slug path.
7. **One page test for the gate and the developer tool.** `gates/match.names_page` holds the comparison (the same
   `page_key`, or `same_article` for a record with the installed slug table). `factcheck_review` and
   `scripts/dev/factcheck_tables.py` (`why_no_factcheck`) both call it, so the tool's table agrees with the
   gate on a slug-path row (from the review).
8. **From the `evidence-auditor` (one bug, two questions; all three closed by narrowing):**
   - Bug: a generic segment written with percent-escapes (`index%2Ehtml`, `%68%6F%6D%65` for `home`) passed the
     generic check and the minimum, so a review of another index page lent its rating to a body picture and could
     decide `AI_GENERATED`.
   - Question 1: a short word written escaped (a two-character CJK word, 18 characters as escapes) counted as a
     slug while the same word written raw did not.
   - Question 2: `comment-page-1`, `printer-friendly` and section names with an extension (`verification.html`)
     named no article yet counted.
   - Fix (`factcheck_rules.is_article_slug`): the generic and length checks read the percent-decoded segment
     (UTF-8). A segment that does not decode, or decodes to a slash, a backslash, whitespace or a control
     character, is no slug. The table gained `extensions` (`.asp`, `.aspx`, `.htm`, `.html`, `.php`, `.shtml`,
     removed before the generic comparison), `numbered_prefixes` (`comment-page-` followed by ASCII digits only,
     so a real slug starting with those words still counts) and four printer renditions (41 generic entries).
     Each change only narrows the rule, as ADR-0031 section 2 allows for the table and the minimum. The two
     segments are still compared with each other as written.
   - The auditor's strict xfails for the two questions became ordinary tests. Its 53 held attacks still hold.
   - Not closed, stated: the generic table holds Latin-script names only, so a section name of 12 or more
     decoded characters on a non-Latin site is not generic. Such a name ends both URLs only on an index page of
     that section.
9. **From the re-audit of decision 8 (no bug; one question, closed by narrowing):** the decode step never makes
   a segment count that the earlier rule refused (pinned by the auditor's corpus test). Six spellings still
   counted, though none names one article. Each now gives no slug:
   - stacked or mixed extensions (`verification.html.html`, `verification.php.html`): listed extensions are
     removed one after another;
   - a servlet path parameter (`verification.html;jsessionid=...`): the generic check also reads the part before
     the `;`;
   - the bare `comment-page-`: a numbered prefix followed by nothing is generic;
   - invisible characters (zero-width space, soft hyphen): a decoded format, separator, surrogate, private-use or
     unassigned character makes the segment no slug.
   The auditor's strict xfail became an ordinary test. Double encoding (`index%252Ehtml`) is decoded once and
   counts, as another path by RFC 3986; a test pins it.

## Follow-ups

- The generic table holds Latin-script names only (decision 8). A non-Latin section name of 12 or more decoded
  characters is no generic segment. Extend the table when a real run meets one.
- M6-28 re-checks keyless R5 and the tier-A records made at `f4250cf` on the maintainer's machine (AC5's real
  records).
