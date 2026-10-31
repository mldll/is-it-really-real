# M3-09: Board: read evidence cites fetched files; derived origins; merges; quote rules

- Status: done (PR open for the maintainer: it changes `docs/EVIDENCE-RULES.md`)
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR stays open until the maintainer
  approves it)
- Depends on: M3-02, M3-01
- Read first: `docs/decisions/0015-fetched-files-and-derived-origins.md` (all),
  `docs/decisions/0011-output-ledger.md`, `docs/EVIDENCE-RULES.md` (sections 3-5, 8.1, 8.3, 9,
  10), `irr_common/board_evidence.py`, `irr_common/board_gates.py` (`register_origin`,
  `declared_origin`, `origin_group`), `irr_common/board_check.py`, `irr_common/board_rules.py`
  (merges, grouping), `irr_common/outputs.py`, `irr_common/textnorm.py`,
  `irr_common/fetch_model.py` (M3-02), `irr_common/revsearch_model.py` (M3-01)

## Goal

The board stops trusting the agent on where outside information comes from (ADR-0015). A `read`
item cites a page's visible text that a recorded `fetch.py` output lists, or a recorded output
that is not one of the M3 schemas; the origin of anything citing a fetched file or a resolvable
output object is derived from a recorded final URL and filled in by the board; items at
unresolvable pointers of those schemas are refused; the agent's own items carry `agent`; a merge
needs one object linking both origins and applies to supporting items only; `META_AI`
corroboration needs an outside origin; a predicate error survives an upstream re-run; quotes
count letters and digits and keep superscripts. Backlog B-013, B-027, B-029, B-030, B-040,
B-062, B-063, B-064.

`match.py` and `firstseen.py` (M3-03, M3-04) come later and register their resolvers and merge
links through the API built here; this task tests the API with `irr.fetch/1`, `irr.revsearch/1`
and test schemas.

## Deliverables

- `irr_common/board_gates.py`:
  - `register_origin_resolver(schema, fn, *, group=None)`: `fn(document, target_object, pointer)
    -> str | None`; a schema has a declared origin or a resolver, not both (ValueError); items
    citing it at a resolved pointer count in the group `schema:<group or schema>` whatever their
    kind (B-065, ADR-0015 section 3);
  - `register_merge_links(schema, fn)`: `fn(document, target_object, pointer) -> frozenset[
    frozenset[str]]`, the origin pairs one object links (ADR-0015 section 5);
  - `resolve_origin(...)`, `merge_links(...)`, and the set of schemas `read` may not cite
    (`irr.revsearch/1`, `irr.fetch/1`, `irr.match/1`, `irr.firstseen/1`, the board's own).
- `irr_common/gates/fetch.py`: resolver (an item at `/result/items/<i>` → `domain:` of its
  `final_url`), merge links (an item whose requested and final URLs have different registrable
  domains links those two `domain:` origins). `irr_common/gates/revsearch.py`: resolver (a
  candidate → `service:<engine>`, or `agent` when `imported`).
- `irr_common/outputs.py`: `fetched_file(run, path, sha256) -> FetchedFileRef | None`: among the
  recorded `irr.fetch/1` outputs of the run (latest ledger line per path, current sha256), the
  item listing the file with that sha256; file names include the final URL (M3-02), so at most
  one item can list a given path and sha256 (two would be a malformed fetch output: exit 2).
- `irr_common/board_evidence.py` and `irr_common/board_check.py`: the rules of the table below;
  `board.py evidence add` fills a derived origin when `--origin` is omitted.
  `irr_common/board_model.py`: `Evidence.predicate_error_at_add: bool` (default False; boards
  written before this task load with False and their items are re-checked).
- `irr_common/board_rules.py`: merges reduce only supporting groups; `META_AI` corroboration
  needs an outside origin (ADR-0015 section 6); predicate errors from `predicate_error_at_add`
  (section 7).
- `irr_common/textnorm.py`: quote normalisation and minimum (ADR-0015 section 8).
- `docs/EVIDENCE-RULES.md` sections 3, 4, 5 (derived origins, resolver groups, merges on
  supporting items only), 8.1 step 2, 8.3 step 0, 9 (`READ_NOT_FETCHED`, `MERGE_UNSUPPORTED`,
  `ORIGIN_UNRESOLVED`; `ORIGIN_MISMATCH` widened), 10 (I13, I14);
  `docs/BOARD-WALKTHROUGH.md` regenerated (`scripts/dev/board_demo.py` records an `irr.fetch/1`
  stand-in and its `.txt` for the scenarios that quote pages).
- Tests:
  - `tests/conftest.py`: a shared helper `record_fetched_text(run, url, text) -> str` that
    writes a `.txt` and a recorded `irr.fetch/1` envelope listing it, for the many existing tests
    whose `read` items quote hand-written files (about 19 files, mostly `tests/adversarial/`);
  - `tests/test_board_fetched_files.py` (new), updates to the evidence, merge, verdict and
    invariant tests (I13, I14; the generator gains fetched files, resolver schemas and merges),
    `tests/test_irr_common_textnorm.py`;
  - the strict xfails of B-062, B-063 and B-064 pass;
    `test_platform_and_service_aliases_have_one_key` gains a passing fetched-file case and its
    remaining strict xfail reason points at `docs/dev/IDEAS.md` I-001 (typed `account:` and
    `service:` keys).

## Interface

Rules (ADR-0015), each refused at add time with exit 2 and reported by `check`:

| Rule | `check` code |
|---|---|
| `read` cites a `.txt` fetched file, or a recorded `.json` output whose schema is not one of the board's own nor `irr.revsearch/1`, `irr.fetch/1`, `irr.match/1`, `irr.firstseen/1` | `READ_NOT_FETCHED` |
| an item citing a fetched file carries `domain:` of its fetch item's final URL | `ORIGIN_MISMATCH` |
| an item citing a schema with a resolver is at a pointer the resolver resolves | `ORIGIN_UNRESOLVED` |
| ... and carries the resolved origin | `ORIGIN_MISMATCH` |
| `observed` and `inferred` items carry `agent`, unless the cited file has a declared or derived origin (which wins) | `ORIGIN_MISMATCH` |
| a merge cites `--file` and `--pointer` of a recorded output whose merge links at that pointer include the pair `{A, B}`; never `subject` or `agent` | `MERGE_UNSUPPORTED` |

- Merges apply when grouping **supporting** items only; contradicting items keep their own
  canonical origins.
- `META_AI` corroboration (8.1 step 2): the other supporting gate item's canonical origin starts
  with `domain:`, `account:` or `service:` and differs from every `META_AI` item's.
- `predicate_error_at_add`: set when the item is added with a predicate error; if `check` later
  finds the item's file untraced (`UNTRACED_ENVELOPE`), an item with the flag still counts as a
  predicate error for 8.3 step 0, with the note "predicate error when added; the cited output
  no longer traces: start a new run".
- Quotes: normalise as before, except that characters of category `No` are not NFKC-mapped; the
  quote must contain at least 8 characters of categories `L*` or `Nd` after normalisation.

## Acceptance criteria

1. A `read` item quoting a fetched `.txt` is accepted, its origin filled in as `domain:<final
   URL's registrable domain>`; the same quote in a `.txt` the test wrote by hand is refused
   (`READ_NOT_FETCHED`), as is an edited copy of the fetched `.txt` (sha256 not listed) and an
   edited or wrapped copy of `intake.json` (B-062, B-064: the three strict xfails pass).
2. A `read` item quoting a recorded `irr.intake/1` output still works and carries `subject`; a
   `read` item quoting a recorded `irr.fetch/1` or `irr.revsearch/1` output (for example a URL
   string the agent chose) is refused.
3. A fetched page reached through a redirect from `twitter.com` to `x.com` derives
   `domain:x.com`; typing `account:x/bbc` or `domain:twitter.com` for it is refused (B-013).
4. With a test schema that registers a resolver: an item at a resolved pointer gets the derived
   origin; at `/result` or at a field pointer it is refused (`ORIGIN_UNRESOLVED`), whatever its
   kind; two `computed` items of two schemas sharing a resolver group, about one object, form one
   group (B-065).
5. `observed`/`inferred` items with any origin but `agent` are refused, except when citing a
   file with a declared or derived origin; existing tests are updated (B-030).
6. Merges (B-029): a merge citing an `irr.fetch/1` item that redirected from `a.example` to
   `b.example` merges those two; a merge citing a fetch output that only lists pages of both, an
   agent `.txt`, or naming `subject` or `agent` is refused (`MERGE_UNSUPPORTED`); two
   contradicting items of merged origins still count as two groups; two supporting ones count as
   one; `check` reports a merge whose cited object no longer links the pair.
7. `META_AI` with a corroborating item of origin `agent` or `subject` no longer gives
   `AI_GENERATED`; with one of origin `domain:example.org` it does.
8. B-063: the strict xfail `test_upstream_rerun_turns_a_predicate_error_into_an_untraced_note`
   passes: the verdict stays `UNVERIFIED` with the "start a new run" note.
9. Quotes (B-040): "10²" in a file does not match the quote "102"; full-width "１０２" still
   matches "102"; a quote of 8 punctuation marks, or of 7 letters plus spaces, is refused; a
   quote of 8 letters with superscripts between them is accepted.
10. Invariants I13 (a `read` item that passes `check` cites a fetched file or an allowed recorded
    output) and I14 (an item citing a fetched file or a resolver schema carries the derived
    origin) hold on generated boards; I1-I12 still hold.
11. A board written before this task with a `read` item citing an agent `.txt` loads, and `check`
    reports `READ_NOT_FETCHED` (no migration, ADR-0015 consequences).
12. `evidence-auditor` run; successful attacks become tests.

## Out of scope

Resolvers and merge links of `irr.match/1` and `irr.firstseen/1` (M3-03, M3-04 register them),
`account:` origins derived from URL paths (I-001 stays parked), the M3 gate predicates (M3-06),
conflict and `ORIGIN_AI` rule changes (M3-10).

## Decisions

- **Resolvers apply to recorded outputs only.** An envelope of a schema with an origin resolver
  that is not a recorded output of this run (latest ledger line, current bytes, this run's ID)
  resolves nothing, so an item citing it is `ORIGIN_UNRESOLVED`. Otherwise a hand-written
  `irr.revsearch/1` file would give an `observed` item `service:<engine>` instead of `agent`.
  A resolver or merge linker that raises or returns something that is not a valid origin key
  resolves to None or links nothing; this fails closed.
- **Duplicate listings.** `fetched_file` accepts several fetch items listing one file (path and
  sha256), for example the same URL fetched twice, as long as they share one final URL.
  Different final URLs mean malformed fetch outputs: exit 2 at add time, `ORIGIN_UNRESOLVED` in
  `check`. File names include the final URL, so this does not happen with `fetch.py`.
- **Fetched files without a registrable domain.** A fetched file whose final URL has no
  registrable domain (an IP address, a local name) is `ORIGIN_UNRESOLVED`. `fetch.py` refuses
  private addresses, so this is defensive.
- **Precedence.** The order is: declared origin, then resolver, then fetched file, then `agent`.
  The `read` rule is checked first, so a `read` item quoting a recorded `irr.intake/1` output
  carries `subject` (AC2).
- **`observed` items citing the fetch output itself.** These follow the resolver
  (`/result/items/<i>` gives the final domain). `read` items never cite it.
- **Merges.** `origins merge` now requires `--pointer`. `OriginMerge.pointer` defaults to None,
  so boards from before this task load, and `check` reports their merges as `MERGE_UNSUPPORTED`
  (no migration, as for `read` items). The merge summary shows the file and the pointer.
- **Contradicting items keep their own origins** in gate uses (`GateUse.origins`) as well as in
  grouping (`board_rules.counted_origin`). The test that expected one canonical origin for two
  merged contradicting items now expects two.
- **`META_AI` corroboration** checks the outside prefix on the counted (canonical) origin.
- **`predicate_error_at_add`** turns a later `UNTRACED_ENVELOPE` into a `PREDICATE_ERROR`
  warning (note "predicate error when added; the cited output no longer traces: start a new
  run"). `check` then names the item in `predicate_errors`, and `derive_verdict` answers
  `UNVERIFIED` through 8.3 step 0 with no further change.
- **Tests:**
  - The quote tests are added to the existing `tests/test_textnorm.py`; the spec's
    `tests/test_irr_common_textnorm.py` does not exist.
  - The shared helpers are in `tests/conftest.py`: `record_fetch` (returns the `.txt` and
    fetch-output paths), `record_fetched_text` (the `.txt` path) and `write_page` (writes a
    page and records it as fetched).
  - The `accepted` helpers of the adversarial quote tests re-raise `OriginRuleError`, so a test
    cannot pass because its page was not fetched.
  - `test_board_check_attacks` and the I6/I8 invariants record their pages as fetched.
  - The invariant generator gives fetched pages a `domain:` origin, gives the agent's own items
    `agent`, and builds merges between `domain:` origins that cite a redirecting fetch item.
- **Existing tests whose expectations changed:**
  - a `read` item on an unrecorded envelope is refused (was accepted without tags); the
    `UNTRACED_ENVELOPE` check moved to an `observed` item;
  - a merge into `subject` is refused (the corroboration test that used it);
  - an `inferred` item citing a fetched page carries the page's domain;
  - copied, renamed or edited intake envelopes are refused as `read` evidence;
  - the B-062, B-063 and B-064 strict xfails now pass;
  - the B-013 alias test keeps its strict xfail for typed aliases, now pointing at I-001, and
    gains the passing fetched-file case `test_a_fetched_alias_has_the_final_sites_key`.

- **Audit fix:** `quote_letters` does not count the invisible letters of
  `untrusted.INVISIBLE_CHARS` (Hangul fillers, category `Lo`).
- **Reviewer fixes:**
  - `evidence add --help` states the new rules;
  - `check` reports an unreadable ledger as `ORIGIN_UNRESOLVED` instead of exiting 4;
  - the B-063 test asserts the stored flag and the note.
- **B-057, B-065:** B-065 (one group per measurement) is implemented through resolver groups;
  `irr.match/1` and `irr.firstseen/1` register theirs in M3-03 and M3-04.

## Outcome

- **Read sources:** `read` items cite fetched `.txt` files (`outputs.fetched_file`) or allowed
  recorded outputs (`READ_NOT_FETCHED`).
- **Derived origins:** declared, resolved, from a fetched file, or `agent`, filled in by
  `evidence add` (`ORIGIN_MISMATCH`, `ORIGIN_UNRESOLVED`).
- **Registries:** resolvers and merge links per schema, with resolvers for `irr.fetch/1` and
  `irr.revsearch/1`.
- **Merges:** cite a linking object with `--pointer` and apply to supporting items only
  (`MERGE_UNSUPPORTED`).
- **`META_AI`:** corroboration needs an outside origin.
- **Predicate errors:** `predicate_error_at_add` keeps a predicate error through a later
  `UNTRACED_ENVELOPE`.
- **Quotes:** NFKC except category `No`; at least 8 letters or digits.
- **Expected failures:** the B-062, B-063 and B-064 strict xfails pass; the B-013 alias test
  has a passing fetched-file case.
- **Tests:** I13 and I14 are covered by property tests.
- **Audit:** the evidence-auditor wrote `tests/adversarial/test_board_m3_09_attacks.py`: 1 real
  gap (fixed), 6 rule questions as strict xfails (B-088 to B-093), 18 attacks that hold.
- **Docs:** EVIDENCE-RULES, BOARD-WALKTHROUGH (regenerated with an `irr.fetch/1` stand-in) and
  ARCHITECTURE are updated.

## Follow-ups

- B-088 to B-093: rule questions from the audit, all [ARCH] for the maintainer.
- B-094: production schemas without a declared origin or a resolver fail open for `read`.
- B-095: cache `fetched_file` per `check`.
