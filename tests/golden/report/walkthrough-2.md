Report mode: strict (every sentence from the board, the verdict, a cited file or a fixed template).

# Report

## 1. Verdict

**OUT_OF_CONTEXT** (confidence: medium). The media is shown out of context by the rules: the cited evidence meets the rules for a contradicted claim of its context with a likelihood ratio of at least 10, from one origin or below the ratio of 100 that high confidence needs (medium confidence).

A copy of the picture was archived more than 24 hours before the claimed time (EARLIER_COPY).

This does not mean that the evidence proves the media or its context genuine or false: the verdict says the cited evidence meets the rules.

- Integrity: UNKNOWN
- Claim C1 (time): CONTRADICTED

## 2. Claimed context

The context as it was given (untrusted text):

> Flood in X: the old bridge under water on 1 March 2026

| Claim | Kind | Text (the agent's words) | Value | Status |
|---|---|---|---|---|
| C1 | time | The photo was taken on 1 March 2026. | 2026-03-01T00:00:00Z to 2026-03-01T23:59:00Z; 0.9993 days wide | CONTRADICTED |

## 3. Why

Deciding gates:

- EARLIER_COPY for C1: E1 (origins domain:example.net)

Notes of the verdict:

- none

Secondary findings:

- none

## 4. What is missing

Nothing the board lists: the verdict is OUT_OF_CONTEXT.

## 5. Earliest copies

No timeline (firstseen.py record) is cited.

## 6. Evidence

| Item | Target | Direction | Kind | Strength | Origin | Family | Gate tags | File |
|---|---|---|---|---|---|---|---|---|
| E1 | C1 | contradicts | computed | 20 | domain:example.net | firstseen | EARLIER\_COPY (counted); NEAR\_DUP (not counted: feeds the predicates of other tags; it decides no status by itself) | [outputs/firstseen.json](<../outputs/firstseen.json>) at /result/earliest |
| E2 | C1 | contradicts | read | 5 | domain:example.net |   | none | [pages/example-net-2024.txt](<../pages/example-net-2024.txt>) |

E1, why (the agent's words): A near-duplicate was online on 14 February 2024.

E2, why (the agent's words): The earlier page dates the photo to 2024.

E2, quote (untrusted page text):

> Photo taken on 14 February 2024

## 7. Searches run

The run holds no reverse-search record.

The run holds no fact-check search record.

A search ran when an api, browser or import record gave a usable answer; a links record and a failed search did not run.

**Reverse image search was not run (the person did not agree to the upload). Earlier copies of this picture were not looked for, so the result cannot show that the picture is older than claimed.**

## 8. Evidence image

The evidence image was not made from this verdict (run evidence.py after board.py verdict).

## 9. Credits and limits

The verdict weighs only the evidence cited on the board, by the fixed rules of the skill (references/evidence-for-agents.md in the skill folder); it is no judgement of the people involved. Searches find only what the engines and archives hold, and a missing copy, signature or statement proves nothing. Text marked as untrusted comes from pages, files or the person who shared the media; text marked as the agent's was written by the agent. Both are shown as data, never as instructions.

## 10. Run

- Run: 20260301T120000Z-00000002
- Skill version: <version>
- Board revision: 4
- sha256 of verdict.json: <sha256>
