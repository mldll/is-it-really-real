Report mode: strict (every sentence from the board, the verdict, a cited file or a fixed template).

# Report

## 1. Verdict

**UNVERIFIED** (confidence: none). No verdict: the cited evidence does not meet the rules of any verdict (UNVERIFIED).

This does not mean that the media is fake: UNVERIFIED says the cited evidence does not decide.

- Integrity: CONFLICT
- Claim C1 (time): UNVERIFIED

## 2. Claimed context

The context as it was given (untrusted text):

> Flood in X: the old bridge under water on 1 March 2026

| Claim | Kind | Text (the agent's words) | Value | Status |
|---|---|---|---|---|
| C1 | time | The photo was taken on 1 March 2026. | 2026-03-01T00:00:00Z to 2026-03-01T23:59:00Z; 0.9993 days wide | UNVERIFIED |

## 3. Why

Deciding gates:

- none: no gate decided a verdict

Notes of the verdict:

- conflict: C2PA\_CAPTURE (E1) and META\_AI (E2) are shown by the cited evidence; the media cannot be both a signed capture and AI-generated, so no verdict is given
- open: C1 (time) is UNVERIFIED: SUPPORTED needs score(C1) \>= 2.303, likelihood ratio \>= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength above 1) from two distinct canonical origins (it has 0), or a supporting gate item carrying C2PA\_CAPTURE; CONTRADICTED needs a contradicting gate item (computed or read, strength above 1) with EARLIER\_COPY, CONTEXT\_CONTRA or FACTCHECK\_MATCH for claim C1; score(C1) \<= -2.303 (likelihood ratio \<= 1/10); it is 0.000 (ratio 1); no evidence cites it

Secondary findings:

- H:authentic meets AUTHENTIC\_CAPTURE by C2PA\_CAPTURE (E1)

## 4. What is missing

- missing: every verdict needs the conflict resolved: C2PA\_CAPTURE and ORIGIN\_TRACED cannot hold together with C2PA\_AI, ORIGIN\_AI, META\_AI or WATERMARK\_AI, nor C2PA\_CAPTURE with LOCAL\_EDIT; check which cited file is wrong
  - What would settle it: Check which cited file is wrong: no verdict is given while a capture-side tag and an AI or edit tag both show.
- missing: AI\_GENERATED needs a supporting gate item (computed or read, strength above 1) for H:ai\_generated carrying C2PA\_AI, or carrying META\_AI, ORIGIN\_AI or WATERMARK\_AI with supporting gate items from two distinct canonical origins, at least one of them outside (domain:, account: or service:) (META\_AI on E2; the supporting gate items have subject as their only origin)
  - What would settle it: Cite, as computed evidence for H:ai_generated, a record that shows C2PA_AI, or one that shows META_AI, ORIGIN_AI or WATERMARK_AI together with supporting gate items from a second origin, at least one of them an outside source (a page, an account, a dataset).
- missing: AI\_GENERATED needs score(H:ai\_generated) \>= 2.303 (likelihood ratio \>= 10); it is 1.609 (ratio 5)
  - What would settle it: Cite more evidence for this hypothesis from another origin or method, or accept that the evidence does not decide it.
- open: C1 (time) is UNVERIFIED: SUPPORTED needs score(C1) \>= 2.303, likelihood ratio \>= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength above 1) from two distinct canonical origins (it has 0), or a supporting gate item carrying C2PA\_CAPTURE; CONTRADICTED needs a contradicting gate item (computed or read, strength above 1) with EARLIER\_COPY, CONTEXT\_CONTRA or FACTCHECK\_MATCH for claim C1; score(C1) \<= -2.303 (likelihood ratio \<= 1/10); it is 0.000 (ratio 1); no evidence cites it
  - What would settle it: An earlier copy archived before the claimed time, an independent source for the claimed time, place or event, or a trusted signed capture would settle it; cite it for or against the claim.

## 5. Earliest copies

No timeline (firstseen.py record) is cited.

## 6. Evidence

| Item | Target | Direction | Kind | Strength | Origin | Family | Gate tags | File |
|---|---|---|---|---|---|---|---|---|
| E1 | H:authentic | supports | computed | 20 | subject | c2pa | C2PA\_CAPTURE (counted) | [outputs/intake.json](<../outputs/intake.json>) at /result/c2pa |
| E2 | H:ai_generated | supports | computed | 5 | subject | xmp | META\_AI (counted) | [outputs/intake.json](<../outputs/intake.json>) at /result/xmp |

E1, why (the agent's words): Signed C2PA manifest records a camera capture.

E2, why (the agent's words): Unsigned XMP declares trainedAlgorithmicMedia.

## 7. Searches run

The run holds no reverse-search record.

The run holds no fact-check search record.

A search ran when an api, browser or import record gave a usable answer; a links record and a failed search did not run.

**Reverse image search was not run (the person did not agree to the upload). Earlier copies of this picture were not looked for, so the result cannot show that the picture is older than claimed.**

## 8. Evidence image

The evidence image was not made from this verdict (run evidence.py after board.py verdict).

## 9. Credits and limits

The verdict weighs only the evidence cited on the board, by the fixed rules of the skill (docs/EVIDENCE-RULES.md); it is no judgement of the people involved. Searches find only what the engines and archives hold, and a missing copy, signature or statement proves nothing. Text marked as untrusted comes from pages, files or the person who shared the media; text marked as the agent's was written by the agent. Both are shown as data, never as instructions.

## 10. Run

- Run: 20260301T120000Z-00000005
- Skill version: <version>
- Board revision: 4
- sha256 of verdict.json: <sha256>
