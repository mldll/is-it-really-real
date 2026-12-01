Report mode: strict (every sentence from the board, the verdict, a cited file or a fixed template).

# Report

## 1. Verdict

**Verdict: UNVERIFIED** (not decided). Not decided: the evidence points to AI generation (likelihood ratio 15), but it does not meet the rules for a verdict (UNVERIFIED). Missing: a supporting gate item (computed or read, strength at least 1.5) for H:ai_generated carrying C2PA_AI or FACTCHECK_AI, or carrying META_AI, ORIGIN_AI or WATERMARK_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outs…

UNVERIFIED does not mean that nothing was found: the evidence the run found and what it lacks are listed below.

- Integrity: UNKNOWN
- Claim C1 (event): UNVERIFIED

## 2. Claimed context

The context as it was given (untrusted text):

> Flood in X: the old bridge under water on 1 March 2026

| Claim | Kind | Text (the agent's words) | Value | Status |
|---|---|---|---|---|
| C1 | event | The photo shows the old bridge in X under flood water. | none | UNVERIFIED |

## 3. Why

Deciding gates:

- none: no gate decided a verdict

Notes of the verdict:

- none

Secondary findings:

- none

## 4. What is missing

- missing: AI\_GENERATED needs a supporting gate item (computed or read, strength at least 1.5) for H:ai\_generated carrying C2PA\_AI or FACTCHECK\_AI, or carrying META\_AI, ORIGIN\_AI or WATERMARK\_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outside (domain:, account: or service:), each carrying an AI tag or a read item with a checked quote
  - What would settle it: Cite, as computed evidence for H:ai_generated, a record that shows C2PA_AI or FACTCHECK_AI, or one that shows META_AI, ORIGIN_AI or WATERMARK_AI together with a second origin that says it is AI-generated (another AI tag, or a quote of a page that says so), at least one of them an outside source (a page, an account, a dataset).
- open: C1 (event) is UNVERIFIED: SUPPORTED needs score(C1) \>= 2.303, likelihood ratio \>= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength at least 1.5) from two distinct canonical origins (it has 0); CONTRADICTED needs a contradicting gate item (computed or read, strength at least 1.5) with EARLIER\_COPY, CONTEXT\_CONTRA or FACTCHECK\_MATCH for claim C1; score(C1) \<= -2.303 (likelihood ratio \<= 1/10); it is 0.000 (ratio 1); no evidence cites it
  - What would settle it: An earlier copy archived before the claimed time, an independent source for the claimed time, place or event, or a trusted signed capture would settle it; cite it for or against the claim.
- open: H:ai\_generated reaches the threshold (it is 2.708 (ratio 15)) but AI\_GENERATED needs a supporting gate item (computed or read, strength at least 1.5) for H:ai\_generated carrying C2PA\_AI or FACTCHECK\_AI, or carrying META\_AI, ORIGIN\_AI or WATERMARK\_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outside (domain:, account: or service:), each carrying an AI tag or a read item with a checked quote
  - What would settle it: The note names what AI_GENERATED lacks: an AI tag (C2PA_AI, or META_AI, ORIGIN_AI or WATERMARK_AI) on a supporting gate item, or a second origin that says it is AI-generated (another AI tag, or a quote of a page that says so), at least one of them an outside source.

## 5. Earliest copies

No timeline (firstseen.py record) is cited.

## 6. Evidence

| Item | Target | Direction | Kind | Strength | Origin | Family | Gate tags | File |
|---|---|---|---|---|---|---|---|---|
| E1 | H:ai_generated | supports | detector | 3 | subject | ai-detector:alpha | none | [outputs/detector-alpha.json](<../outputs/detector-alpha.json>) |
| E2 | H:ai_generated | supports | detector | 3 | subject | ai-detector:beta | none | [outputs/detector-beta.json](<../outputs/detector-beta.json>) |
| E3 | H:ai_generated | supports | observed | 3 | agent |   | none | [crops/hands.png](<../crops/hands.png>) |

E1, why (the agent's words): Detector alpha scores the image 0.97 AI.

E2, why (the agent's words): Detector beta scores the image 0.91 AI.

E3, why (the agent's words): Six fingers on the left hand.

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

- Run: 20260301T120000Z-00000001
- Skill version: <version>
- Board revision: 5
- sha256 of verdict.json: <sha256>
