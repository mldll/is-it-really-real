Set `v1` (frozen 2026-12-01, sha256 `0de07fa622bf5b14f233fe133b1a449bf91c10cfd65164203b62f1d433d16720`); skill commit(s): not recorded; labels: `model-a`, `model-b`.

### Held-out set (`held`)

#### Label `model-a`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | open | OUT_OF_CONTEXT | medium | pass | OUT_OF_CONTEXT | OUT_OF_CONTEXT | medium | pass | no | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0002 | out_of_context | OUT_OF_CONTEXT | - | open | OUT_OF_CONTEXT | medium | pass | OUT_OF_CONTEXT | OUT_OF_CONTEXT | medium | pass | no | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0003 | out_of_context | OUT_OF_CONTEXT | - | open | OUT_OF_CONTEXT | medium | pass | OUT_OF_CONTEXT | OUT_OF_CONTEXT | medium | pass | no | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 3/3 = 100 % (44-100 %) | 3/3 = 100 % (44-100 %) | 0/3 = 0 % (0-56 %) |
| kind `out_of_context` | rules | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 3/3 = 100 % (44-100 %) | 3/3 = 100 % (44-100 %) | 0/3 = 0 % (0-56 %) |
| all | agent | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 3/3 = 100 % (44-100 %) | 3/3 = 100 % (44-100 %) | 0/3 = 0 % (0-56 %) |
| kind `out_of_context` | agent | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 3/3 = 100 % (44-100 %) | 3/3 = 100 % (44-100 %) | 0/3 = 0 % (0-56 %) |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | - | 0 | - |
| agent | - | 0 | - |

#### Label `model-b`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | open | OUT_OF_CONTEXT | medium | pass | AI_GENERATED | AI_GENERATED | medium | wrong | yes | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0002 | out_of_context | OUT_OF_CONTEXT | - | strict | OUT_OF_CONTEXT | medium | pass | - | - | - | - | - | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0003 | out_of_context | OUT_OF_CONTEXT | - | - | - | - | not_run | - | - | - | - | - | - | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 3 | 2 | 0 | 0 | 0 | 0 | 1 | 2/2 = 100 % (34-100 %) | 2/2 = 100 % (34-100 %) | 0/2 = 0 % (0-66 %) |
| kind `out_of_context` | rules | 3 | 2 | 0 | 0 | 0 | 0 | 1 | 2/2 = 100 % (34-100 %) | 2/2 = 100 % (34-100 %) | 0/2 = 0 % (0-66 %) |
| all | agent | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) | 1/1 = 100 % (21-100 %) |
| kind `out_of_context` | agent | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) | 1/1 = 100 % (21-100 %) |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | - | 0 | - |
| agent | - | 0 | - |

### Development set (`dev`)

#### Label `model-a`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | - | 0 | - |

#### Label `model-b`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - | - | - |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | - | 0 | - |

### Disagreements

| Item | Label | Rules' verdict | Rules | Agent's verdict | Nearest | Agent |
|---|---|---|---|---|---|---|
| bench-held-0001 | model-b | OUT_OF_CONTEXT | pass | AI_GENERATED | AI_GENERATED | wrong |

### Spread

| Item | `model-a` | `model-b` | Distinct |
|---|---|---|---|
| bench-held-0001 | OUT_OF_CONTEXT | AI_GENERATED | 2 |
| bench-held-0002 | OUT_OF_CONTEXT | OUT_OF_CONTEXT (rules) | 1 |
| bench-held-0003 | OUT_OF_CONTEXT | - | 1 |
