# M5-08: Fixes from the M5-07 validation (ratings, picture join, trackers, nesting limit, archive forms, helper)

- Status: done
- Tags: none. It changes `docs/EVIDENCE-RULES.md` section 5 (archive forms), so the PR stays open
  until the maintainer approves it (merge policy), even though the maintainer placed the item
  on 2026-11-19.
- Depends on: M5-07
- Read first: `docs/dev/validation/M5-07-validate-context-and-factchecks.md` ("Follow-ups" N-1,
  N-3, N-4, N-5, N-7, A-1 to A-3, and the result rows they come from); `docs/EVIDENCE-RULES.md`
  section 5 (archive forms) and the `FACTCHECK_MATCH` row; `docs/decisions/0025-rule-decisions-from-m4.md`
  section 4; `skills/is-it-really-real/scripts/fetch.py` (`page_picture_plan`, the
  `requested_url` of a request, the `listed` check), `irr_common/http.py` (`redact_url`,
  `SECRET_PARAMS`), `match.py` and `irr_common/gates/match.py` (`factcheck_review`),
  `irr_common/envelope.py` (`parse_json_bytes`) and its callers, `irr_common/origin.py`,
  `data/factcheck-ratings.json`, `scripts/dev/factcheck_tables.py`; the deep-record tests in
  `tests/adversarial/test_board_m5_01_attacks.py` and `test_board_m5_02_attacks.py`

## Goal

The M5-07 validation found seven small defects. None gave a wrong tag. Each one either withholds
a tag or an origin the rules allow, or (N-5) sends a request to a tracker for the user. This task
fixes them so that M5 closes with the validated behaviour. The real review pages come later, as
fixtures in M5-10; this task uses written test inputs.

## Deliverables

1. **N-1, ratings.** `data/factcheck-ratings.json`: add `bulo` (es) and `distorcido` (pt) to
   `false_context`, as the English `false` is, and update `checked` (M5-08, from the M5-07
   pages). Tests in `tests/test_factcheck_rules.py`.
2. **N-3, the page/picture join.** Today `fetch.py` records a request's `requested_url` as
   `redact_url(url)` (`fetch.py`, the request record). That form sorts and re-encodes the query,
   so `...opengraph-image?<token>`, as Aos Fatos' page names it, is recorded as
   `...opengraph-image?<token>=`.
   - The effect: the URL equals none of the page's `image_urls`, the `listed` check misses it,
     the basis becomes `same_domain`, and `match.py` writes no `page_*` fields on the row.
   - The fix: record `requested_url` as the URL was requested when **no query name is in
     `SECRET_PARAMS` (case-insensitive) and the netloc has no `@`**. Otherwise record it as today.
   - `final_url` and `redirects` keep coming from the HTTP layer (redacted and sorted, as cached),
     and cache keys keep `redact_url`, so recorded runs still replay.
   - The predicate (`tie_url` comparison, the `FACTCHECK_MATCH` rule text) does not change. If the
     fix turns out to need a rule-text change, stop and ask the maintainer.
3. **N-5, trackers.** `page_picture_plan` (`fetch.py`) leaves out of the picture queue every URL
   of `FetchItem.image_urls` that matches the closed module constants below. `image_urls` and
   `page_image_index` stay as they are (the plan only skips).
   - `TRACKER_PATH_NAMES` matches the last path segment: `matomo.php`, `piwik.php`, `pixel.gif`,
     `__utm.gif`.
   - `TRACKER_HOSTS` matches the host or any subdomain: `google-analytics.com`,
     `stats.g.doubleclick.net`, `pixel.wp.com`, `sb.scorecardresearch.com`.
   - `TRACKER_HOST_PATHS` matches a host and a path prefix: `www.facebook.com` + `/tr`.

   A page item gains one note, `skipped <n> tracker picture(s): <hosts>` (host names only, never
   full URLs). A 1x1 test by declared size is out of scope, because `PageFacts` has no
   attributes. Update the `docs/DATA-SOURCES.md` "Web pages and images" row.
4. **N-7, one nesting limit.** `irr_common/envelope.py` adds `MAX_JSON_DEPTH`, a module constant
   with a stated reason. `parse_json_bytes` scans the bytes, outside strings, for nesting deeper
   than the constant. If there is any, it raises `BadInputError("...: not valid JSON: nested too
   deeply")` before `json.loads` runs.
   - The constant: well below CPython 3.11's limit (about 995 levels by `json.loads` alone, and
     fewer for the board's own walk: `_freeze` in `board_gates.py` uses two frames per level) and
     above every real envelope, script input and fixture. 128 is a candidate; measure the deepest
     JSON the test suite and the fixtures hold, and record it.
   - The limit applies to every caller of `parse_json_bytes`: the evidence board, and the JSON
     of exiftool, c2patool, Open-Meteo and the detectors (`metadata.py`, `c2pa_read.py`,
     `openmeteo.py`, `detectors.py`). Check their fixtures against it.
   - Stated move: on 3.12 to 3.14, the M5-01 depth-600 case and the M5-02 200 (with a limit
     below 200), 300, 600 and 3000 cases now read as no envelope everywhere. An `observed` item citing such a file becomes an agent
     note under cap 3, instead of a refused envelope. Relate the constant to pydantic's own limit
     (`params` nested 300 deep already fails the model).
   - The deep-record tests are rewritten so that each depth is an envelope or not by the
     constant, on every interpreter. #123's probe-and-skip goes away.
5. **A-1 to A-3, archive forms** (placed by the maintainer on 2026-11-19). `irr_common/origin.py`
   reads three more documented capture forms:
   - archive.today dates with `:` (`/2013.04.17-12:08:20/<URL>`);
   - archive.today `/newest/<URL>` and `/oldest/<URL>` (each resolves to a capture of that URL,
     so the archived site is the URL's domain; M5-06 had left them out of the list);
   - Archive-It `/org-<number>/<timestamp>/<URL>`.

   Lists and calendars still give no origin. The closed list is rule text, so this item changes:
   - `docs/EVIDENCE-RULES.md` section 5 (the forms named there);
   - ADR-0025 section 4, by an amendment line (date, the three forms, "placed by the maintainer
     after M5-07");
   - `docs/DATA-SOURCES.md` (the three archive rows).

   The PR then waits for the maintainer's approval.
6. **N-4, the helper.** `scripts/dev/factcheck_tables.py`:
   - The "FACTCHECK_MATCH" cell reads `yes: <publisher>` only on a row that would give the tag
     (the predicate and a `NEAR_DUP` class not near a limit). Otherwise it gives the first
     failing condition, the class included.
   - The weather table puts the "before" window's hours in each row's cell (one header for 71 h
     and 72 h rows), not in the header.

## Interface

- `fetch.py`: `TRACKER_PATH_NAMES`, `TRACKER_HOSTS` and `TRACKER_HOST_PATHS` (frozensets), and
  `is_tracker_picture(url: str) -> bool`; no new field in `irr.fetch/1`.
- `irr_common/envelope.py`: `MAX_JSON_DEPTH: int`, and `json_depth_exceeds(data: bytes, limit: int)
  -> bool`, a byte scan that skips string contents and escapes.
- `irr_common/origin.py`: the two path patterns extended; `archived_url` and `hides_archived_url`
  keep their signatures.

## Acceptance criteria

1. `Bulo`, `BULO`, `bulo`, `distorcido` and `DISTORCIDO` classify as `false_context`. A negated
   form stays `ambiguous`.
2. A page naming a picture with a bare query key (`?tok`), and that picture fetched from it, give
   a `listed` row carrying the page's reviews. End to end on fixtures, through `fetch.py` and
   `match.py`, a `false_context` rating and a near-duplicate class give `FACTCHECK_MATCH`. A URL
   with a `SECRET_PARAMS` name or user info is still recorded redacted.
3. No request is made for a URL matching the tracker constants. The page item's note gives the
   count and the hosts. `image_urls` and `page_image_index` are unchanged.
4. JSON nested deeper than `MAX_JSON_DEPTH` is refused with the same message on Python 3.11 and
   3.14. JSON at the limit parses, and an item citing a file at the limit gives the same board
   outcome (`evidence add` and `check`) on 3.11 and 3.14. No skip remains in the deep-record
   tests. Every fixture of the callers named above still parses.
5. Every documented archive.today and Archive-It capture example of the M5-07 table gives its
   archived URL. Every list or calendar example gives none (`hides_archived_url` true).
6. The helper shows `yes` only on rows that give the tag, and the weather "before" hours in each
   row.
7. `verify.sh` (full) passes. The `reviewer` reports nothing blocking. The `evidence-auditor`
   finds no new route to a forbidden verdict through items 2, 4 and 5. In particular it checks
   the raw-form `requested_url` against the echo rule and B-162's redirect merges. It also checks
   that a `/newest/` or `/oldest/` URL with no capture (archive.today then serves its own page,
   with no redirect) is never read as the archived site's words.

## Out of scope

- The real review pages and API answers as fixtures (M5-09, M5-10).
- Agent guidance on blocked review pages and Explorer queries (B-197, M6-01).
- Fetching a ClaimReview's own `image` when the page does not show it (B-198).

## Decisions

- The maintainer approved the PR as proposed on 2026-11-19 (EVIDENCE-RULES sections 4 and 5,
  ADR-0025 A6, A-2 kept out, the tracker note without hosts or a count).
- N-3: `irr_common.http.record_url` (beside `redact_url`) decides how a record names a request;
  `fetch.py` uses it for `requested_url`. `final_url` and `redirects` keep the HTTP layer's
  redacted, sorted form, so a row's `image_url` (the final URL) can still differ from the page's
  name. The join now succeeds on `image_requested_url`. Docstring at `record_url`.
- N-5: the tracker note is one fixed `FetchNote` ("page pictures skipped: analytics beacons are
  not requested") with no count and no host names. Deviation from the spec: `irr.fetch/1` notes
  never carry text from the page (`fetch_model.FetchNote`). A 1x1 test by declared size stays
  out, as the spec allowed. The lists are module constants in `fetch.py`, with a comment.
- N-7: `MAX_JSON_DEPTH = 128` (reason at the constant). The byte scan `json_depth_exceeds` runs
  in `parse_json_bytes` before `json.loads`. The deep-record tests now use depths 100 and
  `MAX_JSON_DEPTH - 2` (the record's own two levels), which are envelopes and refused as
  invalid. `MAX_JSON_DEPTH - 1`, 3000 and 100,000 are no envelope, in the sibling test. #123's
  probe-and-skip is gone, and the depth tests pass on Python 3.11 and 3.14 with no skip. The
  RecursionError route in `_gate_context` that the M5-01 test pinned can no longer be reached
  by a parsed record.
- N-3, echo rule (reviewer and evidence-auditor): with the raw `requested_url`, a `;` inside a
  search value was no longer `%3B`, so `textnorm._url_parts` split it into short pieces. Behind a
  redirect, where the redacted final URL is not in the chain, an agent's quoted search words then
  passed as the site's (`AI_GENERATED` in the auditor's case). `_url_parts` now also reads each
  `&` value whole. A 20,000-case fuzz of raw against redacted forms found no miss after the fix.
  This was rejected: putting the redacted form into the chain in `outputs.py`, because it would
  import the HTTP layer (httpx) into the board.
- A-1 and A-3 are done; **A-2 is kept out** (reviewer and evidence-auditor). archive.today
  serves `/newest/<URL>` or `/oldest/<URL>` with no redirect when it has no capture, so its own
  "no results" page would have counted as the archived site. The auditor minted two invented
  publishers this way, and C1 became `SUPPORTED`. A fetch that is redirected ends at a capture
  whose own address is read anyway. EVIDENCE-RULES section 5 names the two forms that are read,
  and ADR-0025 amendment A6 records all three decisions. `tests/test_origin_archive_forms.py`
  runs every documented example of the two archives' pages.
- N-7: exiftool's JSON (`metadata.py`), the JSON-LD of pages (`fetch.py`) and engine answers are
  parsed by `json.loads` directly and keep the interpreter's own limit. Only what goes through
  `parse_json_bytes` (everything the board reads) has `MAX_JSON_DEPTH`.
- The evidence audit's tests are `tests/adversarial/test_board_m5_08_attacks.py`.
- N-4: `factcheck_tables.tag_cell`; the column is renamed "FACTCHECK_MATCH (tag)", and the weather
  "before" cell reads `<hours> h: <mm>, <cm>`.

## Outcome

- **N-1:** `bulo` (es) and `distorcido` (pt) are `false_context`.
- **N-3:** a picture named with a bare query key (`?tok`) now joins its page, end to end to
  `FACTCHECK_MATCH`.
- **N-5:** analytics beacons named as page pictures are never requested.
- **N-7:** JSON deeper than 128 levels is refused before parsing, the same on every interpreter.
- **A-1, A-3:** archive.today `:` dates and Archive-It `/org-<n>/` give the archived site.
  A-2 (`/newest/`, `/oldest/`) is kept out: unredirected, the page can be archive.today's own
  (EVIDENCE-RULES section 5, ADR-0025 A6).
- **Echo rule:** each `&` query value is also read whole, so the raw requested URL keeps every
  echo the redacted form caught.
- **N-4:** the M5-07 helper shows `yes` only where the tag holds.
- **Deviations:** the tracker note carries no host names; A-2 is not done.

## Follow-ups

- (B-199, by M6-00) [ARCH] A URL longer than `MAX_URL_CHARS` (2048) is recorded as `(URL too
  long)`, and the echo rule reads nothing in it. A padded search URL that redirects therefore
  hides the agent's words (strict xfail `test_a_url_too_long_to_record_hides_the_echo` in
  `tests/adversarial/test_board_m5_08_attacks.py`). This predates M5-08.
- (B-200, by M6-00) Query parameter names are not read as values by the echo rule, only the
  whole query string as text. Words placed in a name (`?made+by+an+ai+generated+image=1`) that
  the page repeats with a small change are not caught. Make it a stated gap in EVIDENCE-RULES
  section 4, or read names too.
