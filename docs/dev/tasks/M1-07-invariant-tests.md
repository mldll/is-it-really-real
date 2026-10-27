# M1-07: Invariant and adversarial test suite

- Status: done
- Tags: none
- Depends on: M1-06
- Read first: `docs/EVIDENCE-RULES.md` (section 10), `.claude/agents/evidence-auditor.md`

## Goal

Every invariant of the evidence rules is protected by property-based tests, and an adversarial
review has tried to break the board.

## Deliverables

- `tests/test_board_invariants.py`: one Hypothesis property test per invariant I1-I11, using
  generated boards (claims, evidence of all kinds, origins, merges, test-schema files with and
  without gate tags; weak-kind items carrying tags included, ADR-0007; items of strength 1
  carrying tags and boards without time, place or event claims included, ADR-0008)
- `tests/adversarial/` populated by the `evidence-auditor` subagent
- Fixes to board code for any broken invariant (rules themselves unchanged)

## Acceptance criteria

1. Each invariant I1-I11 has a named property test (`test_I1_...` to `test_I11_...`) with at least
   200 examples (`@settings(max_examples=200)`), deterministic via a fixed database/seed in CI.
2. The `evidence-auditor` subagent has run; its report is summarised under "Outcome" with the
   list of attacks tried; all its tests pass after fixes.
3. Line coverage of `irr_common/board*` and `scripts/board.py` is at least 95%.
4. The full suite still runs in under 60 seconds.

## Out of scope

Changing `docs/EVIDENCE-RULES.md`. If an invariant seems wrong, stop and raise it with the maintainer
as an `[ARCH]` question.

## Decisions

- **I9 was broken in code; fixed.** Predicates received every claim on the board
  (`GateContext.claims`), so another claim's value, and the target claim's own text and kind
  (both written by the agent), could change an item's tags, contrary to I9 ("only the cited
  file, the pointer and the target claim's value"). Found by `test_I9_...` (other claims) and
  the auditor (target claim wording). `GateContext.claims` is replaced by `claim_value`: the
  target claim's frozen value, None for hypotheses and claims without one (a `TimeValue` or
  `PlaceValue` gives the kind where a value exists). This narrows ADR-0007's "the board's
  claims" to what section 7 says they are for ("for the target claim's value"); the rules are
  unchanged. No production predicate exists yet, so nothing else depends on the old field.
- **I6 edges fixed in `textnorm` (auditor, two rounds):** a quote must not start or end next
  to a character that joins a word without a visible gap: besides letters and digits, format
  characters (soft hyphen, zero-width space, word joiner) and combining marks (variation
  selectors, combining grapheme joiner); this also applies at the quote's own edges, so a quote
  cannot bring its own invisible edge. "authentic" no longer matches in "in\u00adauthentic".
  Conservative: a quote next to a zero-width character is refused. Whitespace collapse uses
  Unicode White_Space, so U+001C-U+001F no longer count as spaces (section 4 collapses only
  whitespace).
- **Markdown is no longer quotable (decision, flagged for the maintainer):** the first audit
  showed hidden Markdown backing quotes; patching constructs (raw HTML, `&shy;`, link reference
  definitions) was bypassed again in the re-audit (definitions in block quotes and lists, code
  spans and links inside a word, link titles and alt text). Markdown source is not the text a
  reader sees, as with HTML, so `.md`/`.markdown` are refused like `.html`, with the hint to
  cite the extracted visible text (`.txt`, M3-02). Section 4 names only `.html` and `.json`;
  quoting `.md` was an M1-02 implementation choice, and refusing it weakens no rule. This
  reverses M1-02 AC7 ("accepts `.txt`, `.md`, `.json`"); if a producer ever emits Markdown
  for citation, M3-02's visible-text extraction must cover it. No planned script does.
- **Strict JSON (auditor):** `envelope.parse_json_bytes` refuses numbers beyond the float range
  (`1e400`), which `json.loads` turned into infinity without the NaN guard; a board with one
  made `board.py show --json` exit 70.
- **Determinism:** a Hypothesis profile `ci` (derandomised, no example database) is loaded in
  `tests/conftest.py` when `CI` is set, for every property test in the suite. Locally the
  default profile keeps exploring new examples. Documented in `docs/TESTING.md`.
- **One generator for all invariants:** a board starts from a template that meets one verdict
  (or none) and gets up to six random items; `test_generated_boards_reach_every_verdict`
  (Hypothesis `find`) proves every verdict is reached, so no property holds vacuously. Expected
  outcomes are written from the rules in the test (gate places, conflict tags, the 8.2
  conditions), not imported from `board_rules`.
- **Test-local readings of invariants:**
  - I3: copies of an existing item (same kind and family, an origin in the same merged set) at
    strengths up to the group's maximum change no score or ratio; above it they count as one
    item at their maximum; every group's contribution is at most ln of its maximum. Copies keep
    the base item's kind: a `computed` item joining a `detector` group of the same family moves
    weight out of the detector aggregate cap by design (`_split`), which can raise the score
    without the group exceeding its maximum.
  - I4: two ways. Reordering the board's lists (evidence, merges, claims, merges declared from
    the other side) gives a byte-identical report; adding the same items in another order (other
    IDs) gives the same verdict, statuses, scores and gates once IDs are renamed back.
  - I5: mutations are delete, append, flip one byte, truncate, replace by a directory, grow past
    the size limit (lowered to 64 KiB in the test so the file stays small), and replace by a
    symlink to an identical copy outside the run (skipped where symlinks cannot be created);
    each on any cited file of an item or an origin merge, after a clean `check`.
  - I6: random documents (`.txt`, `.md`, `.json` envelopes) with Unicode variants (fullwidth
    digits, curly quotes, dashes); quotes absent after normalisation are refused, including
    quotes found only in `params` or across two string values; quotes cut from the file as whole
    words are accepted (control).
  - I11: removing every tag that cannot satisfy a gate where it is (weak kind, strength 1, wrong
    target or direction), but keeping conflict tags on `computed`/`read` items, leaves verdict,
    confidence, integrity, statuses, scores, deciding gates and secondary findings unchanged.
- **Coverage tests** for intake refusals not reached before: an unreadable cited file
  (`os.open` failing) and a symlink loop (`tests/test_board_evidence.py`).
- The auditor's attacks are kept in `tests/adversarial/test_board_invariant_attacks.py`: the
  first round's 19 and the re-audit's 16 successful attacks (all passing since the fixes) and
  the "holds" regression tests of both rounds.

## Outcome

- `tests/test_board_invariants.py`: `test_I1_...` to `test_I11_...`, 200 examples each, on one
  generator (verdict templates plus random items, every verdict reached); deterministic in CI
  through the Hypothesis profile `ci` (`tests/conftest.py`). Full suite about 42 s; coverage of
  `irr_common/board*` and `scripts/board.py` 96-100 % per file.
- Broken invariants fixed in code (rules unchanged): I9 (predicates saw every claim and the
  target claim's wording; now only `GateContext.claim_value`), I6 (quote boundaries next to
  invisible joiners and at the quote's own edges; Markdown refused as markup; Unicode-only
  whitespace), strict JSON (`1e400` refused).
- `evidence-auditor`, two rounds, all its tests pass (`tests/adversarial/test_board_invariant_attacks.py`).
  Broken and fixed: invisible format characters and combining marks inside a word (soft hyphen,
  ZWSP, word joiner, CGJ, variation selectors, Khmer vowels), quotes with their own invisible
  edge, Markdown hidden constructs (`<?`, `<!X`, CDATA, `&shy;`, link reference definitions
  anywhere, intraword emphasis, code spans and links, link titles and alt text), U+001C-U+001F
  as whitespace, target claim text or kind reaching predicates, overflowing numbers in
  `board.json`. Held: quotes via pointer `""`/`/params`/`/warnings`, hand-edited pointers and
  claim values (`GATES_CHANGED`), a symlinked directory of cited files, `verdict --out` through
  a symlink, huge integer strengths, `META_AI` corroboration from a merged origin, invisible
  letters and tag characters, JSON number edges, and the attacks the existing suite covers
  (claim order and gaps, unknown targets, hard links, detector cap across kinds, confidence
  with merged origins, strengths at float edges, evidence order).
- Deviation: Markdown files no longer back quotes (Decisions); the maintainer may reverse it.

## Follow-ups

Rule gaps the auditor found that the rules as written allow (no code fix possible without an
[ARCH] decision; no tests written):

- [ARCH] `ORIGIN_TRACED` with AI tags: a `C2PA_AI` or `META_AI` gate item below T together with
  `ORIGIN_TRACED` gives `AUTHENTIC` with no conflict note or secondary finding; 8.1 step 1 only
  sets `C2PA_CAPTURE` against the AI tags. Decide whether AI tags conflict with `ORIGIN_TRACED`
  too, or at least yield a note - by: M3-00 (with `ORIGIN_TRACED`).
- [ARCH] `META_AI` corroborated by its own file: a `read` item quoting the same intake output
  from the same origin is another group (label `read`), so it corroborates `META_AI` (8.1 step
  2). Decide whether corroboration needs another cited file or origin - by: M2-00.
- [ARCH] Forensic families cited as `computed`: `ela`, `noise`, `jpeg-dq`, `copy-move` can be
  filed as `computed` (cap 20, outside the detector cap); only `ai-detector:*` is forced to
  `detector`. Decide with the M4 family list - by: M4-00.
- [ARCH] NFKC changes numbers in quotes ("10\u00b2" matches "102"); an 8-character quote may
  consist only of punctuation or invisible characters. Decide whether the quote minimum counts
  letters and digits, and whether NFKC is applied to digits - by: M3-00.
- [ARCH] A time, place or event statement filed as a claim of kind `other` escapes the
  `AUTHENTIC` requirement (I10); only `SKILL.md` can steer this - by: M6-01 (with B-017).
- Evidence or merges deleted from `board.json` by hand are not detected (every such state is
  also reachable through the CLI, so this is not a violation of section 9) - by: any (note in
  `docs/EVIDENCE-RULES.md` section 9 rationale if the maintainer wants it stated).
- [ARCH] Align wording with `GateContext.claim_value`: ADR-0007 ("the target and the board's
  claims") and EVIDENCE-RULES section 7 ("the board's claims (for the target claim's value)")
  describe the old input; section 7 could say "the target claim's value" - by: M1-08.
- `EARLIER_COPY` ("first seen before the claim's `time.start`") can be computed only for items
  whose target is a time claim with a value: the predicate sees the value, not the claim's
  kind or text. M3-00 states this in the predicate spec and `SKILL.md` tells the agent to give
  time claims a value - by: M3-00.
- `GateContext.target` still gives predicates the target's ID, which section 7 allows; no
  planned predicate needs it beyond telling claims from hypotheses - by: M2-00 (first
  production predicate).
