# M9-06: `textmatch.py`: near-identical page text is one origin

- Status: done
- Tags: none
- Depends on: M9-05
- Read first: `docs/decisions/0036-claims-mode.md` (section 4 rule 3), `docs/SCRIPT-CONTRACT.md`,
  `docs/EVIDENCE-RULES.md` section 5 (merges) and 8.3 step 5 (Q6: "AUTHENTIC needs a recorded timeline of every copy
  the run matched", the pattern of the withholding rule here), `irr_common/textnorm.py` (`normalize_text`,
  `text_words`), `irr_common/fetch_model.py`, `irr_common/outputs.py`, the `new-script` skill

## Goal

Flooding and syndication make one text look like many sources. `textmatch.py` compares the visible text of the
pages a claims run fetched, and the input, and records clusters of near-identical text. The board merges each
cluster into one origin by itself, and withholds `SUPPORTED` until every page it counts has been compared, so
copies cannot pass as consensus whether or not the agent cites the comparison.

## Deliverables

- `scripts/textmatch.py` (PEP 723 header, `irr.textmatch/1` envelope, one job), `irr_common/textmatch_model.py`.
- The board (claims mode): automatic merges from latest `irr.textmatch/1` outputs; the withholding rule; the input
  rule.
- `docs/EVIDENCE-RULES.md` (section "Claims mode"), `docs/ARCHITECTURE.md` (script inventory, data flow),
  `docs/LIMITATIONS.md` (translated or rewritten copies are not found).
- Tests with synthetic page texts (a wire story in three outlets with different headers and footers, a rewritten
  story, an unrelated page, a page quoting the input), and the evidence-auditor's attacks.

## Interface

```text
textmatch.py --run DIR --fetch FETCH_RECORD [--fetch ...] [--out textmatch/textmatch-<sha8>.json]
```

- Reads every page item with a `text` file of the given recorded `irr.fetch/1` outputs of the run (refused, exit 2:
  an untraced record) and the board's `input/text.txt`.
- Each text: `textnorm.text_words` of the normalised text; shingles of 5 consecutive words. A text under 40 words is
  recorded with `too_short: true` and is in no pair.
- For each pair: `containment = |A ∩ B| / min(|A|, |B|)` and `jaccard`. A pair is **near-identical** when
  `containment >= 0.6`. The threshold is a starting value: the task measures it on the fixtures (a syndicated story
  with its outlets' chrome must pair; two independent reports of one event must not) and records the measurement in
  the script's docstring and the task's Decisions.
- Clusters: connected components of near-identical pairs (union-find), sorted.

```json
{"schema": "irr.textmatch/1", "result": {
  "texts": [{"id": "T1", "file": "pages/<...>.txt", "fetch": "fetch/<...>.json", "pointer": "/result/items/3",
             "url": "...", "origin": "domain:example.com", "words": 812, "too_short": false},
            {"id": "INPUT", "file": "input/text.txt", "origin": "<input.origin or null>", "words": 95, "too_short": false}],
  "pairs": [{"a": "T1", "b": "T4", "containment": 0.83, "jaccard": 0.61}],
  "clusters": [["T1", "T4", "T7"]],
  "threshold": {"shingle_words": 5, "min_words": 40, "containment": 0.6}
}}
```

Only near-identical pairs are listed. Results are deterministic (sorted keys and lists, no clock in `result`).

**The board (claims mode).**

- **Merges.** For every latest `irr.textmatch/1` output of the run (cited or not), the origins of the texts of each
  cluster are merged (union-find with the existing merges; the canonical key is the smallest). A cluster holding
  `INPUT` merges into the input's origin, so a page that holds the input text is the input's origin (M9-05 rule).
- **Withholding.** `SUPPORTED` is withheld from a claim while a page a supporting gate item for it counts (a fetched
  `.txt` it quotes, or the page of a `FACTCHECK_RATED` item) is not a text of a latest `irr.textmatch/1` output:
  `missing: SUPPORTED needs a text comparison of every page it counts: <file> is in none; run textmatch.py`. A latest
  textmatch output that cannot be read as recorded withholds it too (`... cannot be read as recorded; start a new
  run`).
- `CONTRADICTED` is not withheld (merges can only lower a count of origins).

## Acceptance criteria

1. The syndicated fixture (one story, three outlets, different chrome) forms one cluster; the two independent
   reports do not pair; the threshold measurement is recorded.
2. Three supporting `SOURCE_QUOTED` items from the three syndicated outlets give one origin: the claim stays
   `UNVERIFIED` (test predicates stand in for `SOURCE_QUOTED` until M9-07 merges).
3. A supporting item whose page was not compared withholds `SUPPORTED` with the `missing:` note; after
   `textmatch.py` covers it the note goes; an edited textmatch output withholds it.
4. A page holding the input text takes the input's origin and does not count for `SUPPORTED`.
5. `textmatch.py` follows the script contract (envelope, summary line, exit codes 0/2/3/4, `--help` with an example);
   the same inputs give the same `result`.
6. Media mode ignores `irr.textmatch/1` (no merge, no withholding); a media-mode run refuses `textmatch.py` (exit 2).
7. The evidence-auditor finds no way to count two members of one cluster as two origins.

## Out of scope

Translated copies (a stated limit); clustering pictures (media mode's `match.py`); agent-declared merges (unchanged).

## Decisions

- **D1 Threshold.** Measured on the synthetic fixtures (`tests/textmatch_fixtures.py`): one wire story (about
  235 words) under three outlets' headers and footers pairs at containment 0.80-0.81, the story with a paragraph cut
  at 0.98; an independent report of the same event, a rewrite and an unrelated page stay at 0.00-0.01, a post
  sharing one sentence's facts at 0.05; a page quoting the input in full reaches 1.0 against it. 0.6 is kept
  (recorded in `textmatch.py`'s docstring).
- **D2 Which pages wait for a comparison.** Every active supporting `computed` or `read` item of the claim that
  counts a page (the fetched `.txt` it quotes, or the text of the `irr.fetch/1` item its pointer is inside), whatever
  its strength or tags, not only gate items: an item below the gate floor still adds weight, and an excluded item's
  page can still join others to a listed or the input's origin. Stricter than the spec's "supporting gate item";
  approved by the maintainer on 2026-12-21.
- **D3 One comparison holds every page of a claim.** A page compared in one record and another page in a second
  record were never compared with each other, so they could be two copies counted as two origins; `SUPPORTED` waits
  until one latest record holds all of a claim's pages (by path and sha256). Stricter than the spec's "is not a text
  of a latest output"; approved by the maintainer on 2026-12-21.
- **D4 An unreadable latest comparison** withholds `SUPPORTED` from every claim, not only from claims with pages:
  what it merged is unknown. A ledger that cannot be read counts as one.
- **D5 Origins are derived again by the board** for every compared page, as for a `read` item quoting its `.txt`
  (`required_origin`), never taken from the record's `origin` field (which the script writes for people). A listed
  site's page merges both its `domain:` key and the network's `network:<id>`, so a supporting item joined to it is
  attributed to its list in the note and `network_sources` (11.5), as a redirect merge is (evidence-auditor finding).
- **D6 A pasted input** (no URL): the pages clustered with `INPUT` are still the input's own origin (ADR-0036
  section 4 rule 2, "or of a page that holds the input text").
- **D7 Merges are applied when the verdict is derived**, never stored on the board; `show` and `rank` do not apply
  them (their claims-mode weights are M9-08's).
- **D8 Exit codes** 0, 2 and 4: `textmatch.py` uses no tool or service, so exit 3 does not occur.
- **D9 The default path** `textmatch/textmatch-<sha8>.json`, `<sha8>` of the compared fetch outputs (path and sha256,
  sorted): a re-run on the same outputs replaces its own record; other outputs get another record.
- **D10** The fetch outputs are read in path order whatever order `--fetch` gives them (the same outputs give the
  same `result`, review finding); a fetch output given twice, or a text file listed by two items, is read once; at
  most 500 page texts per call (exit 2 beyond).
- **D14 Shingles are kept as 8-byte BLAKE2b keys** (deterministic across processes), not word tuples, so 500 long
  texts fit in memory; a collision of two distinct shingles is negligible and could only add a pair.
- **D11 `SKILL.md`** is not changed (the claims procedure is M9-09): `textmatch` is in the docs test's
  `NOT_IN_CHECKLIST` until then.
- **D12 Tests stand in for `SOURCE_QUOTED`** (M9-07) with a fixture that adds it to claims-mode `read` items on a
  `.txt` at add and check time (`tests/test_board_claims_textmatch.py`).
- **D13 The M9-05 attack** `test_a_page_holding_the_input_text_does_not_support_it` stays a strict xfail, now as the
  stated limit of short texts: its input has 27 words, so `textmatch.py` does not compare it.
- **D15 Merges join contradicting origins in claims mode** (the M9-04 open question, decided by the maintainer
  on 2026-12-21): `board_rules.counted_origin` counts a contradicting item under its canonical origin in claims mode,
  in the score and the gates, so copies of one denial (a redirect, a near-identical text) are one origin against a
  claim. Media mode is unchanged. EVIDENCE-RULES section 5, 11.5 and I29 say so; the M9-04 strict xfail
  `test_a_merge_joins_contradicting_origins_in_claims_mode` now passes.
- **D16 Texts under 40 words stay uncompared** (a stated limit, decided by the maintainer on 2026-12-21); exact
  containment for short texts is a follow-up.
- **D17 Kept as written** (decided by the maintainer on 2026-12-21): the network rule applies through a text cluster
  although a cluster does not say who copied whom
  (`test_a_networks_copy_of_an_outlets_story_makes_the_outlet_a_network_item`); the `docs/LIMITATIONS.md` bullet
  "Copies are found by shared wording only" is approved as worded, without homoglyph or buried copies.
- **D18 `CONTRADICTED` waits for a comparison too** (decided by the maintainer on 2026-12-21, after D15): the
  pages of a claim's active contradicting `computed` and `read` items must be in one readable latest comparison,
  and an unreadable one withholds `CONTRADICTED` from every claim, as D2-D4 do for `SUPPORTED`. Replaces the spec's
  "`CONTRADICTED` is not withheld", whose reason (merges apply to supporting items only) D15 removed.
- **D19 D15 narrowed for text merges** (decided by the maintainer on 2026-12-21, after the evidence-auditor found that
  D15 let a listed site give or lower `CONTRADICTED`, against I28): contradicting items count over
  `TextFacts.contradicting`, the parts of each cluster that stay connected by its pairs without the input text and
  without a listed site's pages (`board_textmatch._parts`; `board_rules.counted_origin`'s `contra` map). A
  contradicting item merged with a listed site by a redirect or a declared merge is a network item, as a supporting
  one is. Two long debunks that each quote the post stay two origins.
- **D21 D19 completed after the re-audit** (decided by the maintainer on 2026-12-21): the contradicting parts also
  leave out every page that pairs with the input text (the input's own page, a repost), every page whose origin a
  redirect or declared merge joins to a listed site, and every page whose origin no longer derives; and
  `CONTRADICTED` does not wait for the pages of network items (`comparison_gap`'s `skip`). Two short debunks that are
  mostly the post stay two origins against the claim (the shared words are the post's).
- **D22 Pages that hold the input are compared outside it** (decided by the maintainer on 2026-12-21, after the final
  audit found D21 split two copies of one debunk that quotes the post): instead of leaving out every page that pairs
  with the input, a pair touching such a page joins contradicting items only when the two texts still match with
  the input's shingles removed from both, each keeping at least 36 (`irr_common/textshingles.py`, `match_outside`;
  `board_textmatch._pairs_outside_input` reads those texts again as recorded, and a changed one makes the comparison
  unreadable). Shingles moved from `textmatch.py` to `textshingles.py`.
- **D23 After the D22 audit** (decided by the maintainer on 2026-12-21): a page holds the input when it pairs with
  it or carries at least 0.6 of the input's own shingles (`textshingles.holds`), so a repost of a post under 40
  words joins no two debunks; every text in a pair is read again as recorded. Two copies of a text that is mostly
  the post (a statement the post quotes, a short debunk) counting as separate sources is a stated limit in 11.5
  and `docs/LIMITATIONS.md` (sentence approved), pinned by two strict xfails.
- **D24 After the D23 audit** (decided by the maintainer on 2026-12-21): two more stated limits in 11.5 and
  `docs/LIMITATIONS.md` (wording approved), each pinned by a strict xfail: copies of a text that is partly the
  post's own words (a 40-word denial using all of a 5-word input) count separately, and a copy of the post with a
  few words changed is not recognised as holding it, so a repost can join two denials (`UNVERIFIED`, fails safe).
- **D20 Aggregators** joining independent reports into one origin are a stated limit in `docs/LIMITATIONS.md` and
  11.5 (sentence approved by the maintainer on 2026-12-21).

## Outcome

- `scripts/textmatch.py` and `irr_common/textmatch_model.py` compare a run's fetched page texts and the input text by
  5-word shingle containment (>= 0.6, measured in D1) and record clusters as `irr.textmatch/1`.
- The claims board (`irr_common/board_textmatch.py`, `board_rules_claims.py`) merges each cluster's origins at verdict
  time, makes pages clustered with the input the input's origin, and withholds `SUPPORTED` while a counted page is in
  no comparison, the pages are split across records, or a comparison cannot be read (D2-D4); `CONTRADICTED` the
  same (D18).
- `docs/EVIDENCE-RULES.md` 11.5 and invariant I29, `docs/ARCHITECTURE.md` and `docs/LIMITATIONS.md` describe it.
- Deviations: D2 and D3 are stricter than the spec (approved); D15 changes how contradicting items count in
  claims mode (narrowed in D19) and D18 withholds `CONTRADICTED` too (all decided on 2026-12-21).

## Follow-ups

- M9-07: test a supporting item citing an `irr.fetch/1` pointer (a ClaimReview) waits for its page's comparison
  (`board_textmatch._fetch_item_page`, unreachable before M9-07, since `read` refuses an `irr.fetch/1` pointer
  today); decide whether an item counting a page through another file (its `.html` body) should wait too.
- `check` and `verdict` derive each compared page's origin with `required_origin`, which re-reads every fetch output:
  cost pages x fetch outputs; cache the run's fetch results per `check` if runs grow (with B-083, B-095).
- A flood of about 500 near-identical copies writes a record of about 14 MiB, close to the 16 MiB a recorded output
  is read up to; beyond it the board reads the record as unreadable and withholds `SUPPORTED` from every claim (fails
  closed). Consider a smaller record (pairs within a cluster are not all needed) if real runs approach it.
- By M9 close (rule question raised by the re-audit, untested): two unlisted pages that each quote a listed site's
  denial at length and add their own text stay two origins against the claim, so the listed site's words help give
  `CONTRADICTED`.
- The unreadable-ledger branch of `board_textmatch.text_facts` is not reachable through the CLI (`verdict` exits 2
  on a bad ledger first) and is untested.
- By M9-07: an item citing a fetch item without a `text` counts that page's origin, but no comparison can hold it, so
  nothing waits for it; decide whether `SUPPORTED` should wait (evidence-auditor rule question).
- Backlog: exact containment (word sequences) for texts under 40 words, so a page reposting a short input is found
  to be its origin (D16; the M9-05 strict xfail `test_a_page_holding_the_input_text_does_not_support_it`).
- By M9 close: `irr.textmatch/1` (like `irr.crop/1`) declares no origin or resolver, which section 5 says every
  production schema does; the repository check `schemas_without_origin` (`tests/test_board_detectors.py`) scans only
  `SCHEMA` constants defined in `scripts/*.py`, so it misses a schema imported from `irr_common`.
