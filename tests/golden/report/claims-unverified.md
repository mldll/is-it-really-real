Report mode: strict (every sentence from the board, the verdict, a cited file or a fixed template).

# Report

- Mode: claims (the statements of a text are checked)
- Judgement: strict
- Report: strict
- Input: pasted text

## Verdict

The rules give: UNVERIFIED (not decided).

Not decided: the evidence cited does not meet the rules for any verdict yet (UNVERIFIED). This is no finding about whether the text is right.

The verdict is about the claims listed below, by the evidence cited for them. It is no finding about the text as a whole, its author or any outlet.

## Claims

| Claim | Kind | Text (the agent's words) | Words of the text (untrusted) | Status | Counted origins | Items |
|---|---|---|---|---|---|---|
| C1 | number | About 1,200 people were evacuated from Riverton. | “1,200 people were evacuated from Riverton” | UNVERIFIED | 0 for; 0 against | E1 (for), E2 (for) |

## Sources on network lists

- E1: pravda-fr.com is listed by VIGINUM (SGDSN) as part of Portal Kombat (the Pravda network).
- E2: news-pravda.com is named by DFRLab as part of Portal Kombat (the Pravda network).

## Evidence

| Item | Target | Direction | Kind | Strength | Origin | Family | Gate tags | File |
|---|---|---|---|---|---|---|---|---|
| E1 | C1 | supports | computed | 20 | network:portal-kombat | test | SOURCE\_QUOTED (not counted: its site is on a network list) | [test/source-1.json](<../test/source-1.json>) at /result/items/0 |
| E2 | C1 | supports | computed | 20 | network:portal-kombat | test | SOURCE\_QUOTED (not counted: its site is on a network list) | [test/source-2.json](<../test/source-2.json>) at /result/items/0 |

E1, why (the agent's words): Test evidence.

E2, why (the agent's words): Test evidence.

## Text searches

No text search is recorded. Searches outside the scripts are not seen here.

## Why

Deciding gates:

- none: no gate decided a verdict

Notes of the verdict:

- E1 was not counted: its site is on a network list (see the sources on network lists above). Such an item adds no weight and decides nothing, for or against a claim.
- E2 was not counted: its site is on a network list (see the sources on network lists above). Such an item adds no weight and decides nothing, for or against a claim.

Secondary findings:

- none

## What is missing

- missing: CONTRADICTED needs a contradicting gate item (computed or read, strength at least 1.5) carrying FACTCHECK\_RATED, or contradicting gate items carrying SOURCE\_QUOTED or FACTCHECK\_RATED from two distinct canonical origins (it has 0), for claim C1
  - What would settle it: Quote, against the claim, a listed fact-checker's review that rates it false, or pages of two independent sources that deny it.
- missing: CONTRADICTED needs score(C1) \<= -2.303 (likelihood ratio \<= 1/10); it is 0.000 (ratio 1)
  - What would settle it: Cite stronger evidence against the claim, or evidence from another origin.
- missing: SUPPORTED needs claim C1 (number) SUPPORTED: score(C1) \>= 2.303, likelihood ratio \>= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength at least 1.5) carrying SOURCE\_QUOTED or FACTCHECK\_RATED from two distinct canonical origins (it has 0)
  - What would settle it: Quote pages of two independent sources that state the claim (fetch.py, then textmatch.py over every fetch output); copies of one report, the text's own source and sites on a network list do not count.
- open: C1 (number) is UNVERIFIED: SUPPORTED needs score(C1) \>= 2.303, likelihood ratio \>= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength at least 1.5) carrying SOURCE\_QUOTED or FACTCHECK\_RATED from two distinct canonical origins (it has 0); CONTRADICTED needs a contradicting gate item (computed or read, strength at least 1.5) carrying FACTCHECK\_RATED, or contradicting gate items carrying SOURCE\_QUOTED or FACTCHECK\_RATED from two distinct canonical origins (it has 0), for claim C1; score(C1) \<= -2.303 (likelihood ratio \<= 1/10); it is 0.000 (ratio 1); cited by E1, E2 (supports, computed, network:portal-kombat)
  - What would settle it: Two independent sources that state the claim, or that deny it, or a listed fact-checker's review of it would settle it.

## Credits and limits

- Source: SGDSN / VIGINUM, Portal Kombat, February 2024 (Etalab-2.0): <https://www.sgdsn.gouv.fr/files/files/20240212_NP_SGDSN_VIGINUM_PORTAL-KOMBAT-NETWORK_ENG_VF.pdf>
- DFRLab, "Pravda in the pipeline", 2026-04-08: <https://dfrlab.org/2026/04/08/pravda-in-the-pipeline/>

The verdict weighs only the evidence cited on the board, by the fixed rules of the skill (references/evidence-for-agents.md in the skill folder); it is no judgement of a person or an outlet. A search finds only what its engine holds, and a source that was not found proves nothing. A quote is checked for being on the page, not for what it means there. Text marked as untrusted comes from pages or the checked text; text marked as the agent's was written by the agent. Both are shown as data, never as instructions.

## Run

- Run: 20260304T050607Z-c500f9e5
- Skill version: <version>
- Board revision: 4
- sha256 of verdict.json: <sha256>
