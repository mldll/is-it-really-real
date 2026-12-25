Report mode: strict (every sentence from the board, the verdict, a cited file or a fixed template).

# Report

- Mode: claims (the statements of a text are checked)
- Judgement: strict
- Report: strict
- Input: pasted text, transcribed

## Verdict

The rules give: CONTRADICTED (high).

At least one claim is contradicted by the rules: the cited evidence against it comes from at least two independent origins, with a likelihood ratio of at least 100 (high confidence).

The verdict is about the claims listed below, by the evidence cited for them. It is no finding about the text as a whole, its author or any outlet.

## Claims

| Claim | Kind | Text (the agent's words) | Words of the text (untrusted) | Status | Counted origins | Items |
|---|---|---|---|---|---|---|
| C1 | number | About 1,200 people were evacuated from Riverton. | “1,200 people were evacuated from Riverton” | CONTRADICTED | 0 for; 2 against (domain:a.org, domain:b.org) | E1 (against), E2 (against), E3 (withdrawn) |

## Evidence

| Item | Target | Direction | Kind | Strength | Origin | Family | Gate tags | File |
|---|---|---|---|---|---|---|---|---|
| E1 | C1 | contradicts | computed | 20 (requested 100, capped) | domain:a.org | test | SOURCE\_QUOTED (counted) | [test/out-1.json](<../test/out-1.json>) |
| E2 | C1 | contradicts | computed | 20 (requested 100, capped) | domain:b.org | test | SOURCE\_QUOTED (counted) | [test/out-2.json](<../test/out-2.json>) |
| E3 (withdrawn) | C1 | supports | computed | 2 | domain:c.org | test | SOURCE\_QUOTED (not counted: the item is withdrawn) | [test/out-3.json](<../test/out-3.json>) |

E1, why (the agent's words): Test evidence.

E2, why (the agent's words): Test evidence.

E3, why (the agent's words): Test evidence.

### Withdrawn

The agent withdrew these items: they add no score, satisfy no gate and are no origin.

- E3, withdrawn 2026-03-04T05:06:07Z (the agent's reason): The page was about another flood.

## Text searches

No text search is recorded. Searches outside the scripts are not seen here.

## Why

Deciding gates:

- SOURCE_QUOTED for C1: E1, E2 (origins domain:a.org, domain:b.org)

Notes of the verdict:

- none

Secondary findings:

- none

## What is missing

Nothing the board lists: the verdict is CONTRADICTED.

## Credits and limits

The verdict weighs only the evidence cited on the board, by the fixed rules of the skill (references/evidence-for-agents.md in the skill folder); it is no judgement of a person or an outlet. A search finds only what its engine holds, and a source that was not found proves nothing. A quote is checked for being on the page, not for what it means there. Text marked as untrusted comes from pages or the checked text; text marked as the agent's was written by the agent. Both are shown as data, never as instructions.

## Run

- Run: 20260304T050607Z-c500f9e5
- Skill version: <version>
- Board revision: 6
- sha256 of verdict.json: <sha256>
