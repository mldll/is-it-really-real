# 0015. Read evidence cites fetched files; origins of outside sources come from recorded URLs

- Status: accepted
- Approved: maintainer, 2026-10-30 (M3-00 review, all decisions as proposed)
- Date: 2026-10-30
- Amended by: [ADR-0018](0018-provenance-rule-fixes.md), 2026-11-02 (M3-13; section 3: an image
  fetch item of a candidate whose page was fetched takes the page's origin; `irr.fetch/1` counts
  in the `irr.match/1` group)
- Amended by: [ADR-0023](0023-provenance-rule-decisions-from-m3.md), 2026-11-06 (sections 3-5: the
  agent's own items, archived pages, redirect hubs, pictures and their pages)
- Amended by: [ADR-0029](0029-open-notes-and-two-origin-ai.md), 2026-11-23 (section 6: an
  unsigned AI signal needs supporting gate items from two distinct origins, one outside, instead
  of an outside origin that no AI-tag carrier has)

## Context

From M3 the board receives evidence about the outside world: pages and images fetched from the
web, candidates found by reverse image search, matches and timelines built from them. Until
now the agent types the origin of every such item, and a `read` item may quote any `.txt` file
in the run, including one the agent wrote itself. Eight backlog items describe what that
allows:

- **B-013** (`[ARCH]`): one source spelled two ways (`account:twitter/x` and `account:x/x`,
  `domain:a.example` typed for a page of `b.example`) counts twice. Proposal: derive the origin
  of evidence citing a fetched file from the URL its envelope records.
- **B-027:** a `read` item may cite a `.txt` the agent wrote; read files should trace to a
  fetch.
- **B-029** (`[ARCH]`): a merge's cited file is checked for existence and hash only, so an
  agent can merge two independent contradicting origins citing any file.
- **B-030:** origins of `observed` and `inferred` items are agent-typed, so the same weak
  evidence under invented origins forms several groups.
- **B-062** (`[ARCH]`): an edited copy of a subject output (an extra key, a header line) is not
  recognised as that output, so a `read` item quoting it escapes the declared origin `subject`.
  Strict xfail `test_an_edited_copy_of_a_subject_output_cannot_corroborate_the_subject`.
- **B-064** (`[ARCH]`): `META_AI` corroboration accepts origin `agent` (a quoted note of the
  agent) and a typed origin on a wrapped copy of the intake envelope. Strict xfails
  `test_meta_ai_corroborated_by_the_agents_own_note`,
  `test_meta_ai_corroborated_by_a_wrapped_copy_of_the_intake_envelope`.
- **B-063** (`[ARCH]`): a predicate error present since an item was added disappears when an
  upstream output is re-run and the cited envelope stops tracing (`UNTRACED_ENVELOPE`, "tags
  known to be none"), which releases the verdict. Strict xfail
  `test_upstream_rerun_turns_a_predicate_error_into_an_untraced_note`.
- **B-040** (`[ARCH]`): NFKC turns "10²" into "102", so a quote can match digits the page does
  not show, and the 8-character minimum can be met by punctuation or invisible characters.

ADR-0011 already ties `computed` evidence to recorded outputs that trace to the subject. A
fetched page does not trace to the subject (it was found through it, not measured on it), so
ADR-0011's tracing alone cannot cover `read` evidence.

## Decision

### 1. Fetched files are listed by a recorded fetch output

`fetch.py` (M3-02) writes, for each URL, the raw body, and for an HTML page also its visible text
(`.txt`), and records them in one `irr.fetch/1` envelope written through
`RunDir.write_output`. The envelope lists every file it wrote with path and sha256
(`result.items[*].files`), the requested URL, the final URL after redirects, the HTTP status and
the retrieval details. A file is a **fetched file** when a recorded `irr.fetch/1` output of this
run (latest ledger line for its path, current sha256) lists it with its current sha256.

A fetched file is not a traced output in the sense of ADR-0011 (it does not trace to the
subject); the board needs no such tracing for `read` items.

### 2. What a `read` item may cite

A `read` item must cite one of:

- a **fetched file** with a `.txt` suffix (a page's visible text), or
- a **recorded output** (`.json`) of this run, quoted inside one string value, as today, except
  the board's own schemas and the four M3 schemas `irr.revsearch/1`, `irr.fetch/1`,
  `irr.match/1` and `irr.firstseen/1`: their strings are URLs the agent chose, engine reports or
  excerpts of pages, so a quote of them would give an agent-chosen string an outside origin. What
  a page states is quoted from its fetched `.txt`; what a script measured is cited as `computed`.

Anything else is refused at add time (exit 2) and reported by `check` as `READ_NOT_FETCHED`: a
`.txt` the agent wrote, an edited or wrapped copy of an output (B-062, B-064), a page saved by
hand. A text the agent wants to rely on without a fetch can be cited as `inferred` (cap 2).

### 3. Derived origins for outside sources

An item citing a fetched file, or an object of an output schema that records a source URL,
**must carry the derived origin**, and `check` reports a mismatch as `ORIGIN_MISMATCH` (as for
declared origins, ADR-0011 decision 6):

- for a fetched file: `domain:<registrable domain>` of the final URL of the fetch item that lists
  it (`irr_common.origin.normalize_origin`, the same Public Suffix List snapshot). File names
  include the final URL (`pages/<sha256 of body>-<sha8 of final URL>.txt`), so identical bodies
  from two sites are two files with two origins. A page fetched from the Wayback Machine derives
  `domain:archive.org`: the archive, not the original publisher, is the source of that copy;
- for an output object: the schema registers an origin resolver
  (`register_origin_resolver(schema, fn)`: the object at the item's pointer → an origin, or
  None), applied to the cited object: `irr.match/1` and `irr.firstseen/1` derive
  `domain:<…>` from the candidate's page URL (M3-03, M3-04); `irr.revsearch/1` derives the
  engine that reported the candidate, `service:<engine>`, or `agent` for an imported list
  (ADR-0014 decision 5). The page URL a resolver uses is the **final URL of the page's own fetch
  item** (joined by the candidate's key: the `irr.revsearch/1` envelope's sha256 and the
  candidate ID, within one `irr.fetch/1` envelope), never a URL typed in an import list and never the image's
  host (a CDN such as `twimg.com` is not the publisher); a candidate whose page was not fetched
  resolves to None. (Amended by ADR-0018: an image fetch item of a candidate takes the origin of
  the candidate's own fetched page, and `irr.fetch/1` counts in the `irr.match/1` group.)
- An item citing a schema with a resolver at a pointer where it returns None (the whole result,
  a field inside a candidate, a candidate without a fetched page) is **refused**, whatever its
  kind: an agent-typed origin there would count as an independent source.
- `board.py evidence add` fills a derived origin when `--origin` is omitted; a given origin
  must equal it.
- **One group per measurement** (B-065): schemas with a resolver declare a group, as declared
  origins do (`register_origin(..., group=...)`): `irr.firstseen/1` counts in the
  `irr.match/1` group, so a `computed` item on a candidate's match record and one on its
  firstseen record form one group (label `schema:irr.match/1`) per target, direction and
  derived origin.

Social platforms count as one origin per registrable domain (`domain:x.com`), not per account:
deriving `account:` keys from URL paths needs a hand-kept table of platform URL forms, which
the maintainer declined for I-001. This undercounts independence (two accounts on one platform
are one origin) and never overcounts it. `account:` origins stay valid for typed items without
a fetched file. An alias table stays parked as ideas, with this as its trigger.

### 4. Origins of the agent's own items

`observed` and `inferred` items must carry origin `agent` (EVIDENCE-RULES section 5 already
defines `agent` as "the agent's own observations and inferences"); another origin is refused at
add time and reported as `ORIGIN_MISMATCH` (B-030). Where the cited file has a declared or
derived origin, that origin wins (an `observed` item citing `intake.json` carries `subject`, as
today). All of the agent's own evidence on one
target and direction therefore forms one group per kind.

### 5. Merges need a file that shows both origins

`board.py origins merge --into A --from B --file F --pointer P` requires one object of a
recorded output that links the two origins (B-029):

- an `irr.fetch/1` item whose requested URL is on one origin and whose final URL, after the
  server's redirects, is on the other (one site serves the other's page), or
- two candidates of one `irr.match/1` record (cited at `/result`), one per origin, both of a
  `NEAR_DUP` class: both sites carry copies of the same picture.

Other files are refused (exit 2) and reported by `check` as `MERGE_UNSUPPORTED`; `subject` and
`agent` cannot be merged with anything. **Merges apply only to supporting items:** contradicting
items keep their own origins. A copy of the same picture does not show that two sites copied
each other's statement, so merging cannot be allowed to weaken a contradiction; it can still
reduce support that rests on copies.

### 6. `META_AI` corroboration needs an outside source

The corroborating item of EVIDENCE-RULES 8.1 step 2 must, in addition, have an origin of the form
`domain:`, `account:` or `service:` (never `agent` or `subject`). With sections 2 and 3 this
means a fetched page or an output about an outside source (B-064).

### 7. A predicate error stays until a new run

The board stores, per item, whether it had a predicate error when it was added
(`Evidence.predicate_error_at_add`). If the item's cited file later stops being a traced output
(`UNTRACED_ENVELOPE`), an item that had a predicate error keeps blocking the verdict
(8.3 step 0, note "predicate error when added; the cited output no longer traces: start a new
run") instead of turning into "tags known to be none" (B-063).

### 8. Quotes count letters and digits, and keep superscripts

The quote minimum becomes **8 letters or digits** (Unicode categories `L*` and `Nd`) after
normalisation; punctuation, symbols, spaces and invisible characters do not count. NFKC is
applied to every character except those of category `No` (superscripts, subscripts, vulgar
fractions, circled digits), which are kept as they are, so "10²" no longer matches "102"
(B-040). Both sides (quote and file text) are normalised the same way.

## Consequences

- EVIDENCE-RULES sections 3, 4, 5, 8.1 (step 2), 8.3 (step 0), 9 and 10 change; new violation
  codes `READ_NOT_FETCHED`, `ORIGIN_UNRESOLVED` and `MERGE_UNSUPPORTED`; I13 (a `read` item cites a fetched file or
  a recorded output) and I14 (an item citing a fetched file or a resolvable object carries the
  derived origin) are added. Implemented by M3-09 after `fetch.py` exists (M3-02).
- The strict xfails of B-062, B-063 and B-064 become passing tests;
  `test_platform_and_service_aliases_have_one_key` passes for fetched files (derived keys) and
  stays as written for typed `account:` items.
- Existing boards are not migrated: `read` items in boards written before M3-09 that cite agent
  files fail `check` after the update (one skill version per run, ADR-0013 section 8).
- Every scenario of `docs/BOARD-WALKTHROUGH.md` that quotes a hand-written `.txt` is rewritten
  to cite a fetched file (the demo records an `irr.fetch/1` stand-in).
- Fact-check pages, archive captures and news pages all reach the board through `fetch.py`; a
  page the person supplies offline cannot be `read` evidence until a fetch exists for it.
- One platform is one origin: corroboration from two accounts of one platform does not count as
  two origins.

## Alternatives considered

- **Agent-typed origins with an alias table** (I-001): world knowledge kept by hand, and it does
  not stop one source being named two unrelated ways.
- **`account:` keys derived from URL paths** (`x.com/<handle>/status/<id>`): more precise
  independence for social media, at the cost of a per-platform URL table; left for I-001's
  trigger (M3-08 or M6-05 showing undercounting that matters).
- **Tracing read files to the subject:** pages are found through the subject but are not
  measurements of it; tying them to the fetch output is the provenance that exists.
- **Merges unrestricted, with a warning:** the B-029 attack weakens a contradiction, which a
  warning does not undo.
- **Excluding only origin `agent` from `META_AI` corroboration** (B-064 option): leaves the
  wrapped-copy attack open; section 2 closes both.
- **NFC instead of NFKC for quotes:** would stop matching full-width and ligature forms that
  pages use; keeping NFKC and exempting `No` changes only the characters that alter numbers.
