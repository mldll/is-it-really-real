# M3-09: Board: read evidence cites fetched files; derived origins; merges; quote rules

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR stays open until the maintainer
  approves it)
- Depends on: M3-02, M3-01
- Read first: `docs/decisions/0015-fetched-files-and-derived-origins.md` (all),
  `docs/decisions/0011-output-ledger.md`, `docs/EVIDENCE-RULES.md` (sections 3-5, 8.1, 8.3, 9,
  10), `irr_common/board_evidence.py`, `irr_common/board_gates.py` (`register_origin`,
  `declared_origin`), `irr_common/board_check.py`, `irr_common/outputs.py`,
  `irr_common/textnorm.py`, `irr_common/fetch_model.py` (M3-02)

## Goal

The board stops trusting the agent on where outside information comes from. A `read` item cites
either a page's visible text that a recorded `fetch.py` output lists, or a recorded output; the
origin of anything citing a fetched file or a resolvable output object is derived from the
recorded URL; the agent's own items carry origin `agent`; a merge needs a file that shows both
origins; `META_AI` corroboration needs an outside origin; a predicate error survives an upstream
re-run; quotes count letters and digits and keep superscripts (ADR-0015). Backlog B-013, B-027,
B-029, B-030, B-040, B-062, B-063, B-064.

## Deliverables

- `irr_common/board_gates.py`: `register_origin_resolver(schema, fn)` and
  `resolve_origin(schema, document, target_object, pointer) -> str | None`, beside
  `register_origin`; a schema may have a declared origin or a resolver, not both (ValueError).
- `irr_common/gates/fetch.py`, `gates/revsearch.py`, `gates/match.py`, `gates/firstseen.py`:
  resolvers (ADR-0015 section 3, ADR-0014 decision 5): fetch item → `domain:` of `final_url`;
  revsearch candidate → `service:<engine>` or `agent` (imported); match candidate → `domain:` of
  `page_url`, else of `image_url`; firstseen candidate or `earliest` → `domain:` of `page_url`,
  else of `image_url`. Pointers the resolver does not know → None.
- `irr_common/outputs.py`: `fetched_file(run, path, sha256) -> FetchItemRef | None`: the latest
  recorded `irr.fetch/1` outputs of the run that list the file with that sha256 (first match by
  ledger order), with its item's final URL.
- `irr_common/board_evidence.py`: the add-time rules below; `irr_common/board_check.py`: the
  same rules as violations; `irr_common/board_model.py`: `Evidence.predicate_error_at_add:
  bool` (default False; a board written before this task loads with False and its read items
  are re-checked).
- `irr_common/textnorm.py`: quote normalisation and minimum (ADR-0015 section 8).
- `irr_common/board_rules.py`: `META_AI` corroboration origin form (ADR-0015 section 6);
  predicate errors from `predicate_error_at_add` (section 7).
- `docs/EVIDENCE-RULES.md` sections 3, 4, 5, 8.1 step 2, 8.3 step 0, 9 (violations
  `READ_NOT_FETCHED`, `MERGE_UNSUPPORTED`; `ORIGIN_MISMATCH` widened), 10 (I13, I14);
  `docs/BOARD-WALKTHROUGH.md` regenerated (scenarios citing hand-written `.txt` files cite a
  recorded `irr.fetch/1` stand-in from `scripts/dev/board_demo.py`).
- Tests: `tests/test_board_fetched_files.py` (new), updates to `tests/test_board_evidence.py`,
  `tests/test_board_merges.py`, `tests/test_board_verdict.py`, `tests/test_board_invariants.py`
  (I13, I14; generator gains fetched files and resolvable objects), `tests/test_irr_common_textnorm.py`;
  the strict xfails of B-062, B-063, B-064 pass; `test_platform_and_service_aliases_have_one_key`
  gains a fetched-file case that passes.

## Interface

Rules (ADR-0015), each refused at add time with exit 2 and reported by `check`:

| Rule | Add time | `check` code |
|---|---|---|
| `read` cites a `.txt` fetched file, or a recorded output `.json` (not the board's own) | refused otherwise | `READ_NOT_FETCHED` |
| item citing a fetched file carries `domain:` of its fetch item's final URL | refused otherwise | `ORIGIN_MISMATCH` |
| item citing a schema with a resolver, at a pointer it resolves, carries that origin | refused otherwise | `ORIGIN_MISMATCH` |
| `observed` and `inferred` items carry origin `agent` | refused otherwise | `ORIGIN_MISMATCH` |
| merge `--file` is a recorded output or fetched file whose derived origins include both canonical origins; never `subject` or `agent` | refused otherwise | `MERGE_UNSUPPORTED` |

- Derived origins of a file for merges: a fetched file → its item's origin; a recorded output
  of a schema with a resolver → the resolver applied to every object the schema documents as
  resolvable (`gates/<schema>.py` exports `resolvable_pointers(document) -> list[str]`).
- `META_AI` corroboration (8.1 step 2): the other supporting gate item's canonical origin starts
  with `domain:`, `account:` or `service:` and differs from every `META_AI` item's.
- `predicate_error_at_add` is set when the item is added with a predicate error; if `check`
  later finds the item's file untraced (`UNTRACED_ENVELOPE`), an item with the flag still counts
  as a predicate error for 8.3 step 0, with the note "predicate error when added; the cited
  output no longer traces: start a new run".
- Quotes: normalise as before, except that characters of category `No` are not NFKC-mapped;
  the quote must contain at least 8 characters of categories `L*` or `Nd` after normalisation.

## Acceptance criteria

1. A `read` item quoting a fetched `.txt` is accepted with origin `domain:<final URL's
   registrable domain>`; the same quote in a `.txt` the test wrote by hand is refused
   (`READ_NOT_FETCHED`), as is an edited copy of the fetched `.txt` (sha256 not listed) and an
   edited or wrapped copy of `intake.json` (B-062, B-064: the three strict xfails pass).
2. A `read` item quoting a recorded `irr.intake/1` output still works and carries `subject`.
3. A fetched page reached through a redirect from `twitter.com` to `x.com` derives `domain:x.com`;
   typing `account:x/bbc` or `domain:twitter.com` for it is refused (B-013).
4. A `computed` item citing `irr.match/1` at `/result/candidates/0` must carry the resolved
   domain; at `/result` the typed origin is kept (and no tags result, M3-06).
5. `observed`/`inferred` items with any origin but `agent` are refused; existing tests that
   typed other origins are updated (B-030).
6. Merges: a merge citing a `match.json` with candidates from both domains is accepted; one
   citing a fetched page of only one of them, an agent `.txt`, or naming `subject` is refused
   (`MERGE_UNSUPPORTED`, B-029); `check` reports a merge whose file stopped supporting it.
7. `META_AI` with a corroborating `read` item of origin `agent` or `subject` no longer gives
   `AI_GENERATED`; with one of origin `domain:example.org` it does.
8. B-063: the strict xfail `test_upstream_rerun_turns_a_predicate_error_into_an_untraced_note`
   passes: the verdict stays `UNVERIFIED` with the "start a new run" note.
9. Quotes (B-040): "10²" in a file does not match the quote "102"; full-width "１０２" still
   matches "102"; a quote of 8 punctuation marks, or of 7 letters plus spaces, is refused; a
   quote of 8 letters with superscripts between them is accepted (superscripts do not count
   towards the minimum but do not prevent it).
10. Invariants I13 (a `read` item that passes `check` cites a fetched file or a recorded output)
    and I14 (an item citing a fetched file or a resolvable object carries the derived origin)
    hold on generated boards; I1-I12 still hold.
11. A board written before this task with a `read` item citing an agent `.txt` loads, and
    `check` reports `READ_NOT_FETCHED` (no migration, ADR-0015 consequences).
12. `evidence-auditor` run; successful attacks become tests.

## Out of scope

`account:` origins derived from URL paths (ADR-0015 section 3; I-001 stays parked), the M3 gate
predicates (M3-06), conflict and `ORIGIN_AI` rule changes (M3-10).

## Decisions

## Outcome

## Follow-ups
