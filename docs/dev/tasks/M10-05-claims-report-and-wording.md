# M10-05: The claims report and the wording check

- Status: done
- Tags: none
- Depends on: none
- Read first: `docs/decisions/0038-rule-decisions-after-claims-mode.md` section 6, `docs/decisions/0035-open-judgement-mode.md`
  sections 2 and 5, `docs/decisions/0036-claims-mode.md` (the report), `irr_common/report_claims.py`,
  `irr_common/report_claims_wording.py`, `irr_common/report_text.py` (`wording_violations`, `_tied_claim`,
  `without_label`, `CLAIMS_MISSING_HINTS`), `irr_common/report_render.py` (`_searches_lines`),
  `tests/adversarial/test_m8_04_open_doc_attacks.py`

## Goal

The report names the right sites, lists the searches that were run, does not repeat words about a private person, and
does not ask for a second source that cannot exist. The wording check refuses what names another verdict and lets harmless
words pass.

## Deliverables

`irr_common/{report_claims,report_claims_model,report_claims_wording,report_text,report_model,report_inputs}.py`,
`scripts/report.py`, `scripts/board.py` (one hint line), `irr_common/board_rules.py` (`_cited_text`), the sentences on new
labels in `references/open-mode.md` and `references/claims-method.md` ("Open mode"), and their tests.

## Interface

1. **Private words** (B-358). A not-checked entry with the reason `private` is shown as `N<n> (private): a statement about
   a private person; its words are not repeated here` in `report.md`, and with `"span": null` in `report.json`
   (`NotCheckedRow.span: str | None`). `board.json` keeps the span. The
   agent's own text stays under the rule of `SKILL.md`, "Answer"; no code reads it for this.
2. **The site an item resembles** (B-360). A line that ties an item to a listed network names the listed site the item's
   own page is directly joined with. When it is joined only through other pages, the line says `through other pages of its
   group` and names the group, not one site. A note of the verdict that cites an item gives the item's own origin, and
   `counted as <origin>` when they differ.
3. **Text searches** (B-361). A section `Text searches` lists the searches of the run's latest `irr.search/1` and text
   `irr.factcheck/1` records: tool and mode, engine where there is one, the query (untrusted, quoted and cut like other
   untrusted text), language, number of results, record path. In `report.json`: `text_searches: [{record, tool, mode,
   engine, query, language, results}]`, sorted by record and query. A run without one says `no text search is recorded`,
   and that searches outside the scripts are not seen.
4. **One office's figure** (B-371). The rule notes stay. Where a claim lacks its second origin and has one, the report's
   hint and one line of `board.py verdict` add: `If only one office can have this figure, no second source exists, and
   UNVERIFIED is the right status under the rules.`
5. **Harmless "true of"** (B-363). A phrase or status word `true` followed by `of` is not a status, except in `true of
   course`. The same for `is true of` and `holds true of`.
6. **Media wording check** (B-362). Refused as well: a denial of the board's own verdict name (`not OUT_OF_CONTEXT`, `isn't`,
   `never`); a verdict word after an en or em dash where one after `:` is refused; a status that differs from **any** claim ID
   it is tied to in the sentence, not only the nearest. `* ` opens a list item, as `- ` does.
7. **Stated confidence, both modes** (B-362). `low`, `medium` or `high` tied to a verdict name or to the word "confidence"
   (`AUTHENTIC (high)`, `with high confidence`, `confidence: high`) must be the board's; in an open run the agent's or the
   rules', each beside its own verdict.
8. **New labels** (B-348, B-362), ADR-0038 section 6, checked when the label is given, in both modes. The words of a label
   are its parts between separators; a name of several words (`OUT_OF_CONTEXT`) is matched as a run of parts. The refusal
   names the part and says to choose a label without it.
9. **The rules' line** (B-348). In an open run the agent's text cannot say `the rules give`, `the rules' verdict` or `the
   board's verdict` with a verdict that is not the rules'.

## Acceptance criteria

1. A distinctive word of a private span is in none of the parts `report.py` writes itself (`report.md`, `report.json`,
   `answer.md`); entries with other reasons are unchanged.
2. Three pages, A joined with B and B with a listed site C: A's line does not name C as resembled; B's does.
3. The section for a run with links, an import and an API record; for a run with none; a query with Markdown and a hidden
   character is shown as other untrusted text is. The order is stable.
4. Every note form of the claims verdict still has exactly one hint row (the existing enumeration test); the line of item 4
   appears with one origin, not with none or two.
5. "This is true of all registered voters" passes; "C1 is true of course" and "C1 is true" are refused on an `UNVERIFIED`
   claim.
6. Each form of items 6 and 7 has a refused and an allowed example; `not OUT_OF_CONTEXT` is refused on an `OUT_OF_CONTEXT`
   board; "a high wall" passes.
7. `AI_GENERATED_IMAGE` nearest `UNVERIFIED`, `SUPPORTED_`, `PARTLY_SUPPORTED` nearest `UNVERIFIED` and `NOT` are refused;
   `STAGED`, `MISLEADING`, `MISSING_CONTEXT`, `SATIRE` and `AUTHENTIC_BUT_CROPPED` nearest `AUTHENTIC` are accepted.
8. The two strict `xfail` tests of `test_m8_04_open_doc_attacks.py` that name B-348 pass and lose their marks.
9. Every draft that the existing tests accept is still accepted, or is named in Decisions with its reason.
10. No verdict, score or gate changes; `bash scripts/dev/verify.sh` passes.

## Out of scope

A gate for a single primary source; judging the agent's text beyond closed word forms; translations of the lists;
rendering old reports again.

## Decisions

Wording check:

- **"Any claim ID it is tied to"** is read as: the list of IDs right before the word when the tail is a direct tie in
  the singular (`C1 is`, `C1:`), else every ID of the same line or list item since the last status name; ranges are
  expanded. Stated cost: "C1 rests on two papers and C2 is SUPPORTED" is read of C2 only, but "with C1 and C2 read, the
  rules give UNVERIFIED" is read of both and is refused when one has another status. A claim after "unlike" is not read.
  "C1 is", "C1 alone is", "C1, which is" and "for C1 the status is" are read of C1 only; "while C1 is fine, C2, on
  place, is CONTRADICTED" is still refused.
- **Denials** of the board's own verdict are refused in strict runs only, as the claims check does: an open run's text
  may deny the rules' verdict, which is where the two differ. The everyday words of the name ("isn't out of context") are
  refused with it. A denial is read inside its own block: a heading "What I could not check" denies nothing below it.
- **Confidence:** the level beside "confidence" is read whoever's it is, so "the OCR confidence is low" is refused on a
  `medium` board (stated cost), and so is "confidence medium to high would need E3"; "high confidence would need two
  origins" passes. After "the rules give" the level must be
  the rules' own, also when the agent gives the same verdict at another level. "My confidence" is the agent's. An
  undecided verdict has no level.
- **The rules' line** in claims mode also reads "true" and "false". A status given for one claim ("the rules give
  SUPPORTED for C1") is not read as the verdict. Stated cost: prose that uses a verdict's everyday words of the rules
  ("the board says that a manipulated picture needs an edit tag" passes, "the rules found that the photo was manipulated"
  does not) is read as the rules' line, and so is "I go against the rules' verdict: MANIPULATED": write "I say
  MANIPULATED, against the rules".
- **Labels:** parts are matched also when written without a separator (`AIGENERATED_IMAGE`) or with a digit
  (`MANIPULATED1`). An integrity name with other separators (`CONFLICT_`) is refused as the name itself is.
- **`* ` as a list marker** (item 6) also means that "The picture is", a line break and "* authentic" pass, as with `- `.
- **AC9.** About 2,100 strings of the existing tests, the golden reports and three documents were run through the old
  and the new functions, with every verdict, status pair and agent verdict. None became accepted. The newly refused ones
  are the forms of items 6 to 9. One draft that an existing test accepted changed:
  `test_ac5_the_label_and_a_claim_status_pass` used the label `STAGED_AUTHENTIC_SCENE`, refused by ADR-0038 section 6;
  it uses `STAGED_REAL_SCENE`.

Report:

- **Private words:** `NotCheckedRow.span` is `UntrustedText | None`, as the field was `UntrustedText`, not `str`.
- **Direct joins** (item 2): for a supporting item the pairs of the recorded text comparisons and the merges of its own
  origin; for a contradicting one only the merges (11.5 lets no listed page join a denial). A publisher join counts as
  "through other pages". Where several listed sites are joined directly, the one the verdict names is kept. An indirect
  row has `through` (the unlisted origins of its group) and keeps `domain` as the listed site of the group.
- **Text searches:** `results` is null for `links` (it holds search addresses, no result). An import whose record names no
  query is listed with a null query. A `factcheck.py` search by picture is not a text search.
- **Private words in a query** (found in the review): a query with a word of a private span that no claim holds, common
  English words aside, is withheld: `query` is null and the row has `"withheld": true`, a key left out
  otherwise. Another language or a paraphrase is not recognised.
- **One office:** the line is added to the hint of the claim's `open:` note only, whatever the claim's kind, when
  exactly one origin counts for and against it together. A claim that only a fact-check rating contradicts gets none: it
  lacks weight, not an origin (EVIDENCE-RULES 11.6). `board.py verdict` prints one line for all such claims
  before the notes, so the 25-line summary keeps it.
- **Files beyond the deliverables:** `board_textmatch.py` (`paired_origins`), `board_rules_claims.py`
  (`ClaimsCounts.groups`, `rated`, `one_origin`), `report_build.py` (`SEARCH_SCHEMA`); none changes a verdict, score or gate.
  `docs/EVIDENCE-RULES.md` 8.3 describes the new form of the note's citation.

## Outcome

The claims report shows a private statement by its ID only, names the listed site an item's own page is joined with (or
its group), lists the recorded text searches and says when a second source may not exist. The wording check of both modes
refuses a denied verdict, a wrong confidence, a status that is not that of every claim it is tied to, and a verdict given
to the rules that is not theirs; a new label may not name another verdict. No verdict, score or gate changed. The two
B-348 tests lost their xfail marks. The review and the audit found further forms, now covered by tests.

## Follow-ups

- The `not counted:` notes of `verdict.json` still name the group's first listed domain for an item joined through other
  pages; only the report names the site its page is joined with.
- A label such as `NOT_SUPPORTED` with `--nearest SUPPORTED` is accepted: ADR-0038 section 6 allows the nearest's own name
  as a part, and `NOT` alone is refused only as a whole label. The same holds for `RULES_GIVE_SUPPORTED`.
- The board accepts one span as a claim and as a `private` entry; the claims table then prints its words.
