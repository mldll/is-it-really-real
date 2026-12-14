# Board walkthrough

Six concrete cases show how `board.py` turns evidence into a verdict under
`docs/EVIDENCE-RULES.md`. Each case has a two-sentence story, the exact commands, their real
output, and one line on why the verdict follows, so the rules can be judged without reading the
code. The section "Rule questions and decisions" at the end lists each threshold, cap and gate
the cases exercise, with its trade-off and the maintainer's decision.

The walkthrough was prepared for the sign-off of the evidence board (task M1-08) and approved
by the maintainer on 2026-10-27: all current rules kept (Q1-Q11); Q10 was then decided in
ADR-0013 (task M2-12). A rule change updates this document together with
`docs/EVIDENCE-RULES.md` and its ADR; `tests/test_board_demo.py` keeps the outputs below in sync
with the code.

## How to reproduce

```bash
uv run python scripts/dev/board_demo.py               # all six scenarios, about 2 seconds
uv run python scripts/dev/board_demo.py --scenario 4  # one scenario
```

The demo runs offline. It builds each scenario in a fresh temporary run directory (printed as
`<run>`) with a fixed run ID, runs the real `board.py` commands in-process, and prints every
command, its output, and the non-zero exit codes. `tests/test_board_demo.py` fails when the
blocks below no longer match the demo output.

## How to read the output

- **Lines starting with `$`** are `board.py` commands; the lines below them are its output.
  **Lines starting with `# file`** show a file the demo wrote into the run before citing it.
- **Score** of a target (a claim `C<n>` or a hypothesis `H:...`): the sum of `ln(strength)` of
  the supporting groups minus that of the contradicting groups. `T = ln 10 = 2.303`: a status
  needs the evidence to be at least 10 times more likely under the target than against it.
- **Group:** items with the same target, direction, canonical origin and family (or kind).
  Only the strongest item of a group counts (`rank` lists the groups with their item IDs).
- **Strength caps per kind:** `computed` 20, `read` 10, `observed` 3, `inferred` 2,
  `detector` 3; all detector items together add at most `ln 5` to a target in each direction.
- **Gate tags** (`gates ...` after an item) are computed by the board from the cited file.
  The integrity statuses `AI_GENERATED`, `MANIPULATED` and `AUTHENTIC_CAPTURE` and the claim
  status `CONTRADICTED` need a tag on a gate item: a `computed` or `read` item of strength
  at least 1.5 for that target and direction (ADR-0030 section 7; above 1 until M6-20). `SUPPORTED` needs gate items from two origins but no
  tag (a `C2PA_CAPTURE` tag can replace the second origin for time and place claims, Q5),
  and the conflict check reads tags on every item, whatever its kind (Q10).
- **Confidence** `high` needs the deciding score at least `2T` and the items that carry the
  deciding tag from two origins (or a C2PA tag); otherwise a reached verdict is `medium`.
- **Demo predicates.** The production predicates arrive with their output schemas in M2
  (`C2PA_*`, `META_AI`) and M3 (`NEAR_DUP`, `EARLIER_COPY`, ...). The demo registers stand-ins
  for the test schemas `irr.test/1` and `irr.test/2` (which stands in for `irr.intake/1`:
  declared origin `subject`, scenarios 3 and 5) that follow the conditions of EVIDENCE-RULES section 7 in
  simplified form: a valid C2PA manifest with an AI source type gives `C2PA_AI`, one with a
  capture gives `C2PA_CAPTURE`; unsigned XMP with an AI source type gives `META_AI`; a
  near-duplicate copy gives `NEAR_DUP`, plus `EARLIER_COPY` when first seen more than 24 hours
  before the time claim's start. They show how the board uses tags, not how the real predicates
  read real files: the production intake predicate (M2-07) needs a `Trusted` manifest store and
  more, as EVIDENCE-RULES section 7 states.
- **Intake record.** Each scenario first records a plain `irr.intake/1` output of the subject
  (`intake/intake.json`: no C2PA store, no AI metadata), which the production intake predicate
  reads as showing no tags. Every subject file of a board must be measured by intake, or the
  verdict is `UNVERIFIED` (EVIDENCE-RULES 8.1, ADR-0028 Q3 (b) 1, M6-09).

All six cases share the same subject and claimed context: a photo shared as
"Flood in X: the old bridge under water on 1 March 2026".

## Scenario 1: Looks AI, nothing else

Two AI detectors score the photo as likely AI, and the agent notices six fingers on a hand.
There is no provenance: no C2PA manifest, no AI metadata, no earlier copy declared as AI.

<!-- demo-output: scenario 1 -->
```text
=== Scenario 1: Looks AI, nothing else
$ board.py init --run <run> --subject photo.jpg \
    --context 'Flood in X: the old bridge under water on 1 March 2026'
run: <run>
board initialised: mode media, 1 subject file(s)
subject: input/photo.jpg sha256 daca5c46e931
setting: judgement open (default)
setting: report agent (default)
next: board.py claim add --run <run> --kind KIND --text TEXT [--start ISO-8601 --end ISO-8601 | --lat DEG --lon DEG --radius-m M] [--name NAME]
-> <run>/board.json
# file intake/intake.json (irr.intake/1): the subject measured, no C2PA store, no AI metadata
$ board.py claim add --run <run> --kind event \
    --text 'The photo shows the old bridge in X under flood water.'
C1 added (event)
board revision 2
-> <run>/board.json
# file outputs/detector-alpha.json (irr.test/1), result: {"detector": "alpha", "p_ai": 0.97}
# file outputs/detector-beta.json (irr.test/1), result: {"detector": "beta", "p_ai": 0.91}
# file crops/hands.png: (stand-in for a crop of the hands: six fingers on the left hand)
$ board.py evidence add --run <run> --target H:ai_generated --direction supports \
    --kind detector --strength 3 --family ai-detector:alpha --file outputs/detector-alpha.json \
    --origin subject --why 'Detector alpha scores the image 0.97 AI.'
E1 added
E1 supports H:ai_generated detector 3 subject outputs/detector-alpha.json family ai-detector:alpha
board revision 3
-> <run>/board.json
$ board.py evidence add --run <run> --target H:ai_generated --direction supports \
    --kind detector --strength 3 --family ai-detector:beta --file outputs/detector-beta.json \
    --origin subject --why 'Detector beta scores the image 0.91 AI.'
E2 added
E2 supports H:ai_generated detector 3 subject outputs/detector-beta.json family ai-detector:beta
board revision 4
-> <run>/board.json
$ board.py evidence add --run <run> --target H:ai_generated --direction supports \
    --kind observed --strength 3 --file crops/hands.png --origin agent \
    --why 'Six fingers on the left hand.'
E3 added
E3 supports H:ai_generated observed 3 agent crops/hands.png
board revision 5
-> <run>/board.json
$ board.py rank --run <run>
rank: 4 targets by |score| (T = 2.303; scores are not verdicts; cited files not checked, see board.py check)
H:ai_generated 2.708: supports agent/observed 3 [E3]; supports subject/ai-detector:alpha 3 [E1]; supports subject/ai-detector:beta 3 [E2]
C1 0.000: no evidence
H:authentic 0.000: no evidence
H:manipulated 0.000: no evidence
$ board.py verdict --run <run>
verdict: UNVERIFIED
confidence: none
integrity: UNKNOWN
claim C1 (event): UNVERIFIED
note: missing: AI_GENERATED needs a supporting gate item (computed or read, strength at least 1.5) for H:ai_generated carrying C2PA_AI or FACTCHECK_AI, or carrying META_AI, ORIGIN_AI or WATERMARK_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outside (domain:, account: or service:), each carrying an AI tag or a read...
note: open: C1 (event) is UNVERIFIED: SUPPORTED needs score(C1) >= 2.303, likelihood ratio >= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength at least 1.5) from two distinct canonical origins (it has 0); CONTRADICTED needs a contradicting gate item (computed or read, strength at least 1.5) with EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH for claim C1; score(C1) <= -2...
note: open: H:ai_generated reaches the threshold (it is 2.708 (ratio 15)) but AI_GENERATED needs a supporting gate item (computed or read, strength at least 1.5) for H:ai_generated carrying C2PA_AI or FACTCHECK_AI, or carrying META_AI, ORIGIN_AI or WATERMARK_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outside (do...
warning CLAIM_UNTESTED: C1 (event) has no evidence
warning WEAK_ONLY: H:ai_generated is supported only by weak evidence (E1, E2, E3): observed, inferred or detector items, or items of strength below 1.5, satisfy no gate (EVIDENCE-RULES 8.0)
-> <run>/report/verdict.json
```

**Why:** `H:ai_generated` scores 2.708 (above `T`: two detectors capped together at `ln 5`,
plus the observation at `ln 3`), but only `computed` or `read` items can carry a gate, so
the integrity status stays `UNKNOWN` and the note names the missing gate.

## Scenario 2: Old photo, new claim

Reverse search finds a near-duplicate of the photo on example.net, first seen on
14 February 2024, two years before the claimed date. The page itself also dates the photo
to 2024.

<!-- demo-output: scenario 2 -->
```text
=== Scenario 2: Old photo, new claim
$ board.py init --run <run> --subject photo.jpg \
    --context 'Flood in X: the old bridge under water on 1 March 2026'
run: <run>
board initialised: mode media, 1 subject file(s)
subject: input/photo.jpg sha256 daca5c46e931
setting: judgement open (default)
setting: report agent (default)
next: board.py claim add --run <run> --kind KIND --text TEXT [--start ISO-8601 --end ISO-8601 | --lat DEG --lon DEG --radius-m M] [--name NAME]
-> <run>/board.json
# file intake/intake.json (irr.intake/1): the subject measured, no C2PA store, no AI metadata
$ board.py claim add --run <run> --kind time --text 'The photo was taken on 1 March 2026.' \
    --value '{"start": "2026-03-01T00:00Z", "end": "2026-03-01T23:59Z"}'
C1 added (time)
board revision 2
-> <run>/board.json
# file outputs/firstseen.json (irr.test/1), result: {"earliest": {"archived_at": "2024-02-14T09:30:00+00:00", "match_class": "near_duplicate", "url": "https://example.net/2024/02/storm-damage"}}
# file pages/example-net-2024.txt: Storm damage in X. Photo taken on 14 February 2024 at the old bridge.
#   fetched from https://example.net/2024/02/storm-damage, listed by fetch/example-net-2024.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction contradicts --kind computed \
    --strength 20 --family firstseen --file outputs/firstseen.json --pointer /result/earliest \
    --origin domain:example.net --why 'A near-duplicate was online on 14 February 2024.'
E1 added
E1 contradicts C1 computed 20 domain:example.net outputs/firstseen.json family firstseen gates EARLIER_COPY,NEAR_DUP
board revision 3
-> <run>/board.json
$ board.py evidence add --run <run> --target C1 --direction contradicts --kind read \
    --strength 5 --file pages/example-net-2024.txt --quote 'Photo taken on 14 February 2024' \
    --why 'The earlier page dates the photo to 2024.'
E2 added
E2 contradicts C1 read 5 domain:example.net pages/example-net-2024.txt
board revision 4
-> <run>/board.json
$ board.py rank --run <run>
rank: 4 targets by |score| (T = 2.303; scores are not verdicts; cited files not checked, see board.py check)
C1 -4.605: contradicts domain:example.net/firstseen 20 [E1]; contradicts domain:example.net/read 5 [E2]
H:authentic 0.000: no evidence
H:manipulated 0.000: no evidence
H:ai_generated 0.000: no evidence
$ board.py verdict --run <run>
verdict: OUT_OF_CONTEXT
confidence: medium
integrity: UNKNOWN
claim C1 (time): CONTRADICTED
deciding: EARLIER_COPY for C1 (E1)
-> <run>/report/verdict.json
```

**Why:** the time claim scores -4.605 (`ln 20 + ln 5`, exactly `-2T`: the computed item and
the quote are different groups) and a contradicting gate item carries `EARLIER_COPY`, so `C1`
is `CONTRADICTED` and the verdict is `OUT_OF_CONTEXT`; confidence is `medium`, not `high`,
because only E1 carries the deciding tag, so the deciding items come from one origin (the
quote would not count for `high` even from another site).

**The report** (`report.py`, M6-02; the run was made in report mode `strict`, and no reverse
search ran, so `--search-skipped declined` gives the skip notice). Every sentence comes from the
board, the verdict, a cited file or a fixed template; text from outside is escaped and quoted.
`tests/test_report.py` keeps this block equal to `tests/golden/report/walkthrough-2.md`:

<!-- report: scenario 2 -->
````markdown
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
````

## Scenario 3: Signed AI provenance

The photo carries a C2PA manifest with a valid signature whose digital source type is
`trainedAlgorithmicMedia`. Nothing else is known about it.

<!-- demo-output: scenario 3 -->
```text
=== Scenario 3: Signed AI provenance
$ board.py init --run <run> --subject photo.jpg \
    --context 'Flood in X: the old bridge under water on 1 March 2026'
run: <run>
board initialised: mode media, 1 subject file(s)
subject: input/photo.jpg sha256 daca5c46e931
setting: judgement open (default)
setting: report agent (default)
next: board.py claim add --run <run> --kind KIND --text TEXT [--start ISO-8601 --end ISO-8601 | --lat DEG --lon DEG --radius-m M] [--name NAME]
-> <run>/board.json
# file intake/intake.json (irr.intake/1): the subject measured, no C2PA store, no AI metadata
$ board.py claim add --run <run> --kind event \
    --text 'The photo shows the old bridge in X under flood water.'
C1 added (event)
board revision 2
-> <run>/board.json
# file outputs/intake.json (irr.test/2), result: {"c2pa": {"actions": ["c2pa.created"], "claim_generator": "ExampleImageGen/2.1", "digital_source_type": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia", "manifest": "c2pa", "signature": "valid"}}
$ board.py evidence add --run <run> --target H:ai_generated --direction supports \
    --kind computed --strength 20 --family c2pa --file outputs/intake.json \
    --pointer /result/c2pa --origin subject \
    --why 'Signed C2PA manifest declares trainedAlgorithmicMedia.'
E1 added
E1 supports H:ai_generated computed 20 subject outputs/intake.json family c2pa gates C2PA_AI
board revision 3
-> <run>/board.json
$ board.py verdict --run <run>
verdict: AI_GENERATED
confidence: medium
integrity: AI_GENERATED
claim C1 (event): UNVERIFIED
deciding: C2PA_AI for H:ai_generated (E1)
note: open: C1 (event) is UNVERIFIED: SUPPORTED needs score(C1) >= 2.303, likelihood ratio >= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength at least 1.5) from two distinct canonical origins (it has 0); CONTRADICTED needs a contradicting gate item (computed or read, strength at least 1.5) with EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH for claim C1; score(C1) <= -2...
warning CLAIM_UNTESTED: C1 (event) has no evidence
-> <run>/report/verdict.json
```

**Why:** `H:ai_generated` scores `ln 20 = 2.996 >= T` and the gate item carries `C2PA_AI`, so
the verdict is `AI_GENERATED`; confidence is `medium` because one computed item cannot reach
`2T` (cap 20 < 100), even with a C2PA tag.

## Scenario 4: Ten copies, one source

Ten pages on example.com and its subdomains repeat the claim, and example.org reposts the same
article. Every page is quoted from its fetched text (the demo records an `irr.fetch/1`
stand-in for each), so the board derives each origin from the final URL and the agent types
none (ADR-0015). Before the repost is declared a copy, the claim looks supported by two sites;
`origins merge` then cites a fetch item that shows example.org redirecting to example.com, and
the claim rests on one.

<!-- demo-output: scenario 4 -->
```text
=== Scenario 4: Ten copies, one source
$ board.py init --run <run> --subject photo.jpg \
    --context 'Flood in X: the old bridge under water on 1 March 2026'
run: <run>
board initialised: mode media, 1 subject file(s)
subject: input/photo.jpg sha256 daca5c46e931
setting: judgement open (default)
setting: report agent (default)
next: board.py claim add --run <run> --kind KIND --text TEXT [--start ISO-8601 --end ISO-8601 | --lat DEG --lon DEG --radius-m M] [--name NAME]
-> <run>/board.json
# file intake/intake.json (irr.intake/1): the subject measured, no C2PA store, no AI metadata
$ board.py claim add --run <run> --kind event \
    --text 'The photo shows the old bridge in X under flood water on 1 March 2026.'
C1 added (event)
board revision 2
-> <run>/board.json
# file pages/copy-01.txt: Update 1: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://example.com/flood, listed by fetch/copy-01.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-01.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 1 of the story states it.'
E1 added
E1 supports C1 read 4 domain:example.com pages/copy-01.txt
board revision 3
-> <run>/board.json
# file pages/copy-02.txt: Update 2: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://www.example.com/flood?page=2, listed by fetch/copy-02.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-02.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 2 of the story states it.'
E2 added
E2 supports C1 read 4 domain:example.com pages/copy-02.txt
board revision 4
-> <run>/board.json
# file pages/copy-03.txt: Update 3: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://news.example.com/flood, listed by fetch/copy-03.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-03.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 3 of the story states it.'
E3 added
E3 supports C1 read 4 domain:example.com pages/copy-03.txt
board revision 5
-> <run>/board.json
# file pages/copy-04.txt: Update 4: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://m.example.com/flood, listed by fetch/copy-04.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-04.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 4 of the story states it.'
E4 added
E4 supports C1 read 4 domain:example.com pages/copy-04.txt
board revision 6
-> <run>/board.json
# file pages/copy-05.txt: Update 5: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://example.com/live/flood, listed by fetch/copy-05.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-05.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 5 of the story states it.'
E5 added
E5 supports C1 read 4 domain:example.com pages/copy-05.txt
board revision 7
-> <run>/board.json
# file pages/copy-06.txt: Update 6: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://amp.example.com/flood, listed by fetch/copy-06.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-06.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 6 of the story states it.'
E6 added
E6 supports C1 read 4 domain:example.com pages/copy-06.txt
board revision 8
-> <run>/board.json
# file pages/copy-07.txt: Update 7: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://example.com/flood/update-7, listed by fetch/copy-07.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-07.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 7 of the story states it.'
E7 added
E7 supports C1 read 4 domain:example.com pages/copy-07.txt
board revision 9
-> <run>/board.json
# file pages/copy-08.txt: Update 8: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://www.example.com/flood/update-8, listed by fetch/copy-08.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-08.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 8 of the story states it.'
E8 added
E8 supports C1 read 4 domain:example.com pages/copy-08.txt
board revision 10
-> <run>/board.json
# file pages/copy-09.txt: Update 9: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://news.example.com/flood/update-9, listed by fetch/copy-09.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-09.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 9 of the story states it.'
E9 added
E9 supports C1 read 4 domain:example.com pages/copy-09.txt
board revision 11
-> <run>/board.json
# file pages/copy-10.txt: Update 10: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://m.example.com/flood/update-10, listed by fetch/copy-10.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/copy-10.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'Page 10 of the story states it.'
E10 added
E10 supports C1 read 4 domain:example.com pages/copy-10.txt
board revision 12
-> <run>/board.json
# file pages/mirror.txt: Reposted from example.com: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://example.org/repost/flood, listed by fetch/mirror.json (irr.fetch/1)
$ board.py evidence add --run <run> --target C1 --direction supports --kind read --strength 4 \
    --file pages/mirror.txt --quote 'flood water covered the old bridge in X on 1 March 2026' \
    --why 'A second site states it.'
E11 added
E11 supports C1 read 4 domain:example.org pages/mirror.txt
board revision 13
-> <run>/board.json
# file pages/redirect.txt: Update 1: Flood water covered the old bridge in X on 1 March 2026.
#   fetched from https://example.com/flood (requested https://example.org/flood), listed by fetch/redirect.json (irr.fetch/1)
# before the merge: example.org looks like a second, independent origin
$ board.py rank --run <run>
rank: 4 targets by |score| (T = 2.303; scores are not verdicts; cited files not checked, see board.py check)
C1 2.773: supports domain:example.com/read 4 [E1,E2,E3,E4,E5,E6,E7,E8,E9,E10]; supports domain:example.org/read 4 [E11]
H:authentic 0.000: no evidence
H:manipulated 0.000: no evidence
H:ai_generated 0.000: no evidence
$ board.py verdict --run <run> --out report/verdict-before-merge.json
verdict: UNVERIFIED
confidence: none
integrity: UNKNOWN
claim C1 (event): SUPPORTED
note: missing: AI_GENERATED needs a supporting gate item (computed or read, strength at least 1.5) for H:ai_generated carrying C2PA_AI or FACTCHECK_AI, or carrying META_AI, ORIGIN_AI or WATERMARK_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outside (domain:, account: or service:), each carrying an AI tag or a read...
note: missing: AI_GENERATED needs score(H:ai_generated) >= 2.303 (likelihood ratio >= 10); it is 0.000 (ratio 1)
note: missing: MANIPULATED needs a supporting gate item (computed or read, strength at least 1.5) for H:manipulated carrying LOCAL_EDIT, C2PA_AI_EDIT or FACTCHECK_EDIT
note: missing: MANIPULATED needs score(H:manipulated) >= 2.303 (likelihood ratio >= 10); it is 0.000 (ratio 1)
note: missing: AUTHENTIC needs a supporting gate item (computed or read, strength at least 1.5) for H:authentic carrying C2PA_CAPTURE or ORIGIN_TRACED
note: missing: AUTHENTIC needs score(H:authentic) >= 2.303 (likelihood ratio >= 10); it is 0.000 (ratio 1)
-> <run>/report/verdict-before-merge.json
$ board.py origins merge --run <run> --into domain:example.com --from domain:example.org \
    --file fetch/redirect.json --pointer /result/items/0 \
    --why 'example.org redirects its flood page to example.com.'
merge added: domain:example.org copies domain:example.com (fetch/redirect.json /result/items/0)
one origin now: domain:example.com (2 origins)
board revision 14
-> <run>/board.json
# after the merge: one origin
$ board.py rank --run <run>
rank: 4 targets by |score| (T = 2.303; scores are not verdicts; cited files not checked, see board.py check)
C1 1.386: supports domain:example.com/read 4 [E1,E2,E3,E4,E5,E6,E7,E8,E9,E10,E11]
H:authentic 0.000: no evidence
H:manipulated 0.000: no evidence
H:ai_generated 0.000: no evidence
$ board.py verdict --run <run>
verdict: UNVERIFIED
confidence: none
integrity: UNKNOWN
claim C1 (event): UNVERIFIED
note: missing: AI_GENERATED needs a supporting gate item (computed or read, strength at least 1.5) for H:ai_generated carrying C2PA_AI or FACTCHECK_AI, or carrying META_AI, ORIGIN_AI or WATERMARK_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outside (domain:, account: or service:), each carrying an AI tag or a read...
note: missing: AI_GENERATED needs score(H:ai_generated) >= 2.303 (likelihood ratio >= 10); it is 0.000 (ratio 1)
note: missing: MANIPULATED needs a supporting gate item (computed or read, strength at least 1.5) for H:manipulated carrying LOCAL_EDIT, C2PA_AI_EDIT or FACTCHECK_EDIT
note: missing: MANIPULATED needs score(H:manipulated) >= 2.303 (likelihood ratio >= 10); it is 0.000 (ratio 1)
note: missing: AUTHENTIC needs a supporting gate item (computed or read, strength at least 1.5) for H:authentic carrying C2PA_CAPTURE or ORIGIN_TRACED
note: missing: AUTHENTIC needs score(H:authentic) >= 2.303 (likelihood ratio >= 10); it is 0.000 (ratio 1)
note: missing: AUTHENTIC needs claim C1 (event) SUPPORTED: score(C1) >= 2.303, likelihood ratio >= 10 (it is 1.386 (ratio 4)); supporting gate items (computed or read, strength at least 1.5) from two distinct canonical origins (it has 1)
note: open: C1 (event) is UNVERIFIED: SUPPORTED needs score(C1) >= 2.303, likelihood ratio >= 10 (it is 1.386 (ratio 4)); supporting gate items (computed or read, strength at least 1.5) from two distinct canonical origins (it has 1); CONTRADICTED needs a contradicting gate item (computed or read, strength at least 1.5) with EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH for claim C1; score(C1) <= -2...
-> <run>/report/verdict.json
```

**Why:** the ten final URLs are hosts of `example.com`, so their derived origins are one key and
the ten items form one group (strength 4); example.org first counts as a second origin (score `ln 16 = 2.773`, two origins:
`SUPPORTED`); after the merge, which cites the redirecting fetch item (a merge needs one object that links
both origins, and joins supporting items only), both are one origin, the score drops to
`ln 4 = 1.386` and the claim is `UNVERIFIED`. The verdict is `UNVERIFIED` throughout: no integrity gate is shown.

## Scenario 5: Conflict

The photo carries a validly signed C2PA manifest recording a camera capture, while its unsigned
XMP metadata declares it AI-generated. The two cannot both be true.

<!-- demo-output: scenario 5 -->
```text
=== Scenario 5: Conflict
$ board.py init --run <run> --subject photo.jpg \
    --context 'Flood in X: the old bridge under water on 1 March 2026'
run: <run>
board initialised: mode media, 1 subject file(s)
subject: input/photo.jpg sha256 daca5c46e931
setting: judgement open (default)
setting: report agent (default)
next: board.py claim add --run <run> --kind KIND --text TEXT [--start ISO-8601 --end ISO-8601 | --lat DEG --lon DEG --radius-m M] [--name NAME]
-> <run>/board.json
# file intake/intake.json (irr.intake/1): the subject measured, no C2PA store, no AI metadata
$ board.py claim add --run <run> --kind time --text 'The photo was taken on 1 March 2026.' \
    --value '{"start": "2026-03-01T00:00Z", "end": "2026-03-01T23:59Z"}'
C1 added (time)
board revision 2
-> <run>/board.json
# file outputs/intake.json (irr.test/2), result: {"c2pa": {"actions": ["c2pa.created"], "claim_generator": "ExampleCam/1.0", "digital_source_type": "http://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture", "manifest": "c2pa", "signature": "valid"}, "xmp": {"digital_source_type": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia", "metadata": "xmp"}}
$ board.py evidence add --run <run> --target H:authentic --direction supports --kind computed \
    --strength 20 --family c2pa --file outputs/intake.json --pointer /result/c2pa \
    --origin subject --why 'Signed C2PA manifest records a camera capture.'
E1 added
E1 supports H:authentic computed 20 subject outputs/intake.json family c2pa gates C2PA_CAPTURE
board revision 3
-> <run>/board.json
$ board.py evidence add --run <run> --target H:ai_generated --direction supports \
    --kind computed --strength 5 --family xmp --file outputs/intake.json --pointer /result/xmp \
    --origin subject --why 'Unsigned XMP declares trainedAlgorithmicMedia.'
E2 added
E2 supports H:ai_generated computed 5 subject outputs/intake.json family xmp gates META_AI
board revision 4
-> <run>/board.json
$ board.py verdict --run <run>
verdict: UNVERIFIED
confidence: none
integrity: CONFLICT
claim C1 (time): UNVERIFIED
secondary: H:authentic meets AUTHENTIC_CAPTURE by C2PA_CAPTURE (E1)
note: conflict: C2PA_CAPTURE (E1) and META_AI (E2) are shown by the cited evidence; the media cannot be both a signed capture and AI-generated, so no verdict is given
note: missing: every verdict needs the conflict resolved: C2PA_CAPTURE and ORIGIN_TRACED cannot hold together with C2PA_AI, ORIGIN_AI, META_AI, WATERMARK_AI or FACTCHECK_AI, nor C2PA_CAPTURE with LOCAL_EDIT or FACTCHECK_EDIT; check which cited file is wrong
note: missing: AI_GENERATED needs a supporting gate item (computed or read, strength at least 1.5) for H:ai_generated carrying C2PA_AI or FACTCHECK_AI, or carrying META_AI, ORIGIN_AI or WATERMARK_AI and a second origin that says it is AI-generated: supporting gate items from two distinct canonical origins, at least one of them outside (domain:, account: or service:), each carrying an AI tag or a read...
note: missing: AI_GENERATED needs score(H:ai_generated) >= 2.303 (likelihood ratio >= 10); it is 1.609 (ratio 5)
note: open: C1 (time) is UNVERIFIED: SUPPORTED needs score(C1) >= 2.303, likelihood ratio >= 10 (it is 0.000 (ratio 1)); supporting gate items (computed or read, strength at least 1.5) from two distinct canonical origins (it has 0), or a supporting gate item carrying C2PA_CAPTURE; CONTRADICTED needs a contradicting gate item (computed or read, strength at least 1.5) with EARLIER_COPY, CONTEXT_CONTRA ...
warning CLAIM_UNTESTED: C1 (time) has no evidence
warning INTEGRITY_CONFLICT: conflict: C2PA_CAPTURE (E1) and META_AI (E2) are shown by the cited evidence; the media cannot be both a signed capture and AI-generated, so no verdict is given
-> <run>/report/verdict.json
```

**Why:** `C2PA_CAPTURE` and `META_AI` on `computed` items are a conflict (EVIDENCE-RULES 8.1
step 1), which stops every verdict whatever the scores; the capture is still reported as a
secondary finding. An open generator watermark (`WATERMARK_AI`, M4-07, ADR-0021 section 6)
counts the same as `META_AI`: the same conflict pairs and the same outside corroboration.

## Scenario 6: Tampering

The earlier-copy evidence of scenario 2 is cited and `check` passes. Then the cited output file
is rewritten so the copy appears to date from 2026.

<!-- demo-output: scenario 6 -->
```text
=== Scenario 6: Tampering
$ board.py init --run <run> --subject photo.jpg \
    --context 'Flood in X: the old bridge under water on 1 March 2026'
run: <run>
board initialised: mode media, 1 subject file(s)
subject: input/photo.jpg sha256 daca5c46e931
setting: judgement open (default)
setting: report agent (default)
next: board.py claim add --run <run> --kind KIND --text TEXT [--start ISO-8601 --end ISO-8601 | --lat DEG --lon DEG --radius-m M] [--name NAME]
-> <run>/board.json
# file intake/intake.json (irr.intake/1): the subject measured, no C2PA store, no AI metadata
$ board.py claim add --run <run> --kind time --text 'The photo was taken on 1 March 2026.' \
    --value '{"start": "2026-03-01T00:00Z", "end": "2026-03-01T23:59Z"}'
C1 added (time)
board revision 2
-> <run>/board.json
# file outputs/firstseen.json (irr.test/1), result: {"earliest": {"archived_at": "2024-02-14T09:30:00+00:00", "match_class": "near_duplicate", "url": "https://example.net/2024/02/storm-damage"}}
$ board.py evidence add --run <run> --target C1 --direction contradicts --kind computed \
    --strength 20 --family firstseen --file outputs/firstseen.json --pointer /result/earliest \
    --origin domain:example.net --why 'A near-duplicate was online on 14 February 2024.'
E1 added
E1 contradicts C1 computed 20 domain:example.net outputs/firstseen.json family firstseen gates EARLIER_COPY,NEAR_DUP
board revision 3
-> <run>/board.json
$ board.py check --run <run>
board: <run>/board.json (revision 3)
0 violation(s), 0 warning(s); check passed: cited files are unchanged and meet the intake rules
# the cited file is rewritten after the evidence was added: copy now dated 2026
# file outputs/firstseen.json (irr.test/1), result: {"earliest": {"archived_at": "2026-03-01T10:00:00+00:00", "match_class": "near_duplicate", "url": "https://example.net/2024/02/storm-damage"}}
$ board.py check --run <run>
board: <run>/board.json (revision 3)
1 violation(s), 0 warning(s); check failed: board.py verdict refuses until every violation is fixed
violation FILE_CHANGED E1: outputs/firstseen.json changed since it was cited (sha256 8eeea9e354ea, recorded f151953c4b56)
[exit 1]
$ board.py verdict --run <run>
verdict refused: 1 violation(s), 0 warning(s); nothing written
violation FILE_CHANGED E1: outputs/firstseen.json changed since it was cited (sha256 8eeea9e354ea, recorded f151953c4b56)
[exit 1]
```

**Why:** the board recorded the file's sha256 when the evidence was added; `check` finds the
changed file (`FILE_CHANGED`, exit 1) and `verdict` refuses to write anything until the
violation is fixed.

## Summary

| # | Case | Verdict | Confidence | Deciding rule |
|---|---|---|---|---|
| 1 | Detectors and an observation only | `UNVERIFIED` | none | No gate item: weak kinds cannot carry a gate (8.0) |
| 2 | Near-duplicate first seen two years earlier | `OUT_OF_CONTEXT` | medium | `EARLIER_COPY` on a contradicting gate item (8.2) |
| 3 | Signed C2PA AI declaration | `AI_GENERATED` | medium | `C2PA_AI` (8.1 step 2) |
| 4 | Ten copies from one origin plus a merged mirror | `UNVERIFIED` | none | Grouping and merges (section 5); two origins needed for `SUPPORTED` (8.2) |
| 5 | Signed capture and AI metadata | `UNVERIFIED` (conflict) | none | Conflict (8.1 step 1) |
| 6 | Cited file edited after citing | refused | - | `check` violation `FILE_CHANGED` (section 9) |

## Rule questions and decisions

Each question names the current rule, what the scenarios show, the trade-off and the
maintainer's decision. Changing a rule is an `[ARCH]` ADR and an `EVIDENCE-RULES.md` PR.

### Q1. Threshold `T` for a status

**Current:** `T = ln 10`: a status needs a likelihood ratio of at least 10 for (or against) the
target; confidence `high` needs `2T` (ratio 100). The scenarios sit close to these lines:
2.708, 2.996 and 2.773 just above `T`, 1.386 below it, and -4.605 exactly at `-2T`
(scenario 2: the comparison is exact, so a ratio of exactly 1/100 counts).

**Trade-off:** a higher `T` (e.g. `ln 20`) gives fewer wrong verdicts but more `UNVERIFIED`
results, and a single `read` item (cap 10) could no longer meet it alone; a lower `T` lets
two weak sources decide. `T` only matters together with a gate, so it mostly decides how much
corroboration a gate item needs, not whether weak evidence can decide (it cannot).

**Decision (2026-10-27):** keep `T = ln 10` and `2T` for `high`.

### Q2. Strength caps per kind

**Current:** `computed` 20, `read` 10, `observed` 3, `inferred` 2, `detector` 3.

**Trade-off:** caps bound how much one item can move a score. With a cap of 20, no single item
reaches `2T` (100), so `high` confidence always needs a second group (scenario 3). Raising
`computed` to 100 would let one signed C2PA result be `high` on its own (the C2PA tag replaces
the second origin). For other tags `high` still needs a second tagged item from another
origin, but that item could then be as weak as strength 1.01, and any one computed item could
outweigh much more contradicting evidence. Lowering `read` would make quotes from one page
count less against a measured result.

**Decision (2026-10-27):** keep the caps.

### Q3. Confidence of a lone C2PA result

**Current:** `high` needs the items that satisfy the gate (those carrying the deciding tag)
from two canonical origins **or a C2PA tag**, and the deciding score at least `2T`. A lone valid C2PA AI manifest (scenario 3) scores `ln 20` and is
`medium`, so the C2PA exception for origins never applies without more evidence.

**Trade-off:** options are (a) keep: a signed manifest proves who signed it, not that the
signer is honest, so `medium` is cautious; (b) a C2PA tag makes confidence `high` whenever the
gate holds, whatever the score; (c) raise the `computed` cap for the `c2pa` family only.
(b) and (c) trust signing certificates more; (a) under-reports the strongest evidence the skill
can find.

**Decision (2026-10-27):** keep (a): a lone signed manifest stays `medium`.

### Q4. One origin, several methods

**Current:** the group key includes the method (family or kind), so one origin counts once per
method. In scenario 2 the earlier copy on example.net counts as `computed/firstseen` (20) and
again as `read` (5): one site gives a ratio of 100 against the time claim. Since ADR-0011,
everything cited from an output that measures the subject (`intake.json`, schemas with a
declared origin `subject`) is one group per target and direction, however and wherever it is
cited, and `computed` items citing one output must name one family (EVIDENCE-RULES section 5).

**Trade-off:** counting per method rewards checking a source in more than one way (the date
in the page text and the archive date are separate facts); counting each origin once per target
and direction (largest item only) is stricter about "one source, one vote" but discards real
corroboration within a source. Confidence `high` already requires two origins among the
items carrying the deciding tag, which limits the effect on confidence but not on the status.

**Decision (2026-10-27):** keep counting one origin once per method (family or kind).
Tightened by ADR-0011 decision 5 (approved 2026-10-27): measurements of the subject count once
per schema; one output takes one family (maintainer decision in the M2-11 review, in place of
ADR-0011's per-file key, which would have counted two outputs of one method twice).

### Q5. Gates for `SUPPORTED` claims

**Current:** a claim is `SUPPORTED` with score at least `T` and gate items (any `computed` or
`read` item of strength at least 1.5) from two canonical origins; no gate **tag** is needed, except
that a `C2PA_CAPTURE` tag can replace the second origin for time and place claims. Scenario 4
shows two `read` sources making an event claim `SUPPORTED` before the merge.

**Trade-off:** requiring a tag for `SUPPORTED` (as `CONTRADICTED` does) would make `AUTHENTIC`
nearly unreachable until M5 context checks exist, since most support for a context is what
pages say; not requiring one means independence rests on origins, and copies across domains
are only caught when the agent declares a merge citing an object that links them (scenario 4;
since M3-09 origins are derived from fetched URLs, which cannot detect a cross-domain repost
by itself).

**Decision (2026-10-27):** keep: `SUPPORTED` needs gate items from two origins, no tag
(`C2PA_CAPTURE` can replace the second origin for time and place claims).

### Q6. `META_AI` and the conflict rule

**Current:** unsigned AI metadata (`META_AI`) yields `AI_GENERATED` only with a second
supporting gate item from another canonical origin (since M2-12, ADR-0013 section 7: another
group of the same origin, such as a second reading of the same file, is not enough), which
since M3-09 must be an outside origin (`domain:`, `account:` or `service:`, never `agent` or
`subject`; ADR-0015 section 6), and since M6-10 (ADR-0029) needs supporting gate items from
two distinct canonical origins, at least one outside (the file's metadata and a page saying the
picture was made with AI are two); together with a signed `C2PA_CAPTURE` it is a conflict that
stops every verdict (ADR-0008).
Scenario 5 shows the conflict.

**Trade-off:** metadata can be added by anyone, so letting it override a signed capture would
let a forger block an authentic verdict, while ignoring it would hide a real contradiction.
The current rule reports both and decides nothing; the alternative "signed beats unsigned"
gives `AUTHENTIC_CAPTURE` with a secondary finding.

**Decision (2026-10-27):** keep: unsigned AI metadata against a signed capture is a conflict
(ADR-0008).

### Q7. Detector influence

**Current:** detector items never satisfy a gate (a tag on them is listed as not counted),
each is capped at 3, and all of them together
add at most `ln 5` per direction. Scenario 1 shows two detectors and an observation scoring
above `T` without any verdict.

**Trade-off:** detectors produce frequent false positives on real photos (ADR-0004), so they
can only add weight to a gated case. They can already lift a weak gate item over `T`: a
`LOCAL_EDIT` item of strength 2 plus detectors at `ln 5` reaches `ln 10`, enough for
`MANIPULATED`. A lower aggregate cap (e.g. `ln 3`) would prevent that and make detectors
almost decorative; a higher one would let them carry even weaker gate items.

**Decision (2026-10-27):** keep the detector cap of 3 per item and `ln 5` per direction.

### Q8. Earlier-copy tolerance

**Current:** `EARLIER_COPY` needs a near-duplicate whose image Wayback capture of the same
bytes (`archived_at`) is more than 24 hours before the time claim's start, for a time claim
with a value only (EVIDENCE-RULES section 7, ADR-0016 section 3; the demo predicate uses the
same value).

**Trade-off:** a short tolerance catches recycled photos quickly but risks time zone and
crawl-date errors on genuine same-day posts; a longer one (e.g. 72 hours) avoids those but
misses media recycled from a few days before.

**Decision (2026-10-27):** keep 24 hours. Closed in M3-00 (ADR-0016 section 3, approved
2026-10-30): 24 hours is the final value, recorded in the section 7 row since M3-10; M3-08
measures it on real cases.

### Q9. Markdown pages as quote sources

**Current:** since M1-07, `.md` files are refused for `read` quotes like `.html`, because
Markdown source holds text a reader does not see (hidden links, comments, soft hyphens);
quotes need `.txt` or `.json`.

**Trade-off:** keeping the refusal closes a class of hidden-text attacks at the cost of making
`fetch.py` (M3) convert pages to visible text first; reversing it needs a Markdown renderer to
extract visible text.

Related mismatch (resolved in M2-12, backlog B-042): EVIDENCE-RULES section 4 said a quote from
an `.html` file is matched against the visible text extracted by `irr_common`, while the code
refuses `.html` (since M1-02) and `.md` (since M1-07) for quotes. Section 4 now says quotes come
from `.txt` or `.json` files only.

**Decision (2026-10-27):** keep the refusal of `.html` and `.md` for quotes; section 4 was
aligned with it in M2-12 (backlog B-042).

### Q10. Which items the conflict check reads

**Current:** since M2-12 the conflict check (8.1 step 1) reads `C2PA_CAPTURE` and the AI tags
on items of every kind. Before, it read them only on `computed` or `read` items: if the agent
cited the signed manifest, or the AI metadata, as an `observed` or `detector` item, scenario 5
gave no conflict (strict xfail
`test_signed_capture_and_ai_metadata_stop_the_verdict_whatever_kind_cites_them`, now a passing
test).

**Trade-off:** reading tags on items of every kind closes the gap and costs nothing, since a
conflict only stops a verdict. The conflict check already ignores target, direction and
strength (the 8.0 exception); the change would widen that exception to every kind, so an
`observed` or `detector` item citing a manifest could also stop a verdict.

**Decision (2026-10-27):** decided in ADR-0013 section 6 (backlog B-018): the conflict check
reads the tags of every item, whatever its kind, target, direction and strength. Implemented by
task M2-12. Extended in M3-10 (ADR-0016 section 4) to the second capture side and the edit pair:
`ORIGIN_TRACED` against `C2PA_AI`, `ORIGIN_AI` and `META_AI`, and `C2PA_CAPTURE` against
`LOCAL_EDIT`, read on items of every kind in the same way.

### Q11. The margin of "strength above 1"

**Current:** any strength above 1 makes an item a gate item, an independent origin and a
`META_AI` corroboration, even 1.0000000000000002, which adds nothing to the score. Recorded as
a strict xfail (`test_strength_just_above_one_adds_no_weight_and_decides_nothing`), to be
revisited with the M6-05 real-data validation (ADR-0008).

**Trade-off:** a minimum such as 1.5 per gate item stops near-worthless items from counting
as gates or as a second origin; any fixed minimum is arbitrary, and items just below it lose
their role entirely.

**Decision (2026-10-27):** keep for now; revisited with real data in M6-05 (backlog B-019).

**Decision (2026-11-25, ADR-0030 section 7, implemented by M6-20):** a gate item, an
independent origin and a corroboration need strength at least 1.5. M6-05 found no strength
strictly between 1 and 1.5 in 16 runs (B-228), so the floor removes no item the agents used;
the strict xfail now passes. The same decision clamps to 2 a `match` or `firstseen` item on a
time claim whose row carries neither `EARLIER_COPY` nor `FACTCHECK_MATCH`, and a `c2pa` item on
a time or place claim without `C2PA_CAPTURE` (strengths of 10-20 on rows that showed nothing
about the claim in R3, R6 and R8).

**Decision (2026-11-27, ADR-0030 section 12, implemented by M6-22):** a clamp spares an item only
when its record shows the claim's value in the item's own direction. An earlier copy or a review
spares only a contradiction; every item citing an intake record is clamped (not only family
`c2pa`), unless it supports with `C2PA_CAPTURE` or contradicts with a signed value outside the
claim, which keeps its weight against the claim (B-244 to B-246).
