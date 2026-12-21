# M9-06: `textmatch.py`: near-identical page text is one origin

- Status: ready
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

## Outcome

## Follow-ups
