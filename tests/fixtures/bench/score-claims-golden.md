Set `v1` (frozen 2026-12-01, sha256 `3d9dae9a4d5d7f4631d123fd7b39d6fb364e70b5341ae88f6a56d546f2b705de`); skill commit(s): not recorded; labels: `model-a`, `model-b`.

### Held-out set (`held`): pictures and videos

#### Label `model-a`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check or source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | strict | OUT_OF_CONTEXT | medium | pass | - | - | - | - | - | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |
| kind `out_of_context` | rules | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | - | 0 | - |

#### Label `model-b`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check or source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | - | - | - | not_run | - | - | - | - | - | - | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 1 | 0 | 0 | 0 | 0 | 0 | 1 | - | - | - |
| kind `out_of_context` | rules | 1 | 0 | 0 | 0 | 0 | 0 | 1 | - | - | - |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | - | 0 | - |

### Held-out set (`held`): texts (claims mode)

#### Label `model-a`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check or source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bench-held-0101 | fact_checked | CONTRADICTED | - | strict | CONTRADICTED | medium | pass | - | - | - | - | - | FACTCHECK_RATED | - | [Example Fact Check](<https://factcheck.example.org/2026/06/marlow-bay-tap-water>) |
| bench-held-0102 | primary_source | SUPPORTED | - | strict | SUPPORTED | medium | pass | - | - | - | - | - | SOURCE_QUOTED | - | [Example Roads Office](<https://roads.example.org/riverton-bridge>) |
| bench-held-0103 | primary_source | SUPPORTED | - | strict | UNVERIFIED | none | miss | - | - | - | - | - | - | single-primary-source | [Example Roads Office](<https://roads.example.org/riverton-bridge>) |
| bench-held-0104 | fact_checked | CONTRADICTED | - | strict | SUPPORTED | medium | wrong | - | - | - | - | - | SOURCE_QUOTED | - | [Example Fact Check](<https://factcheck.example.org/2026/06/marlow-bay-tap-water>) |

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 4 | 2 | 0 | 1 | 1 | 0 | 0 | 3/4 = 75 % (30-95 %) | 2/4 = 50 % (15-85 %) | 1/4 = 25 % (5-70 %) |
| kind `fact_checked` | rules | 2 | 1 | 0 | 0 | 1 | 0 | 0 | 2/2 = 100 % (34-100 %) | 1/2 = 50 % (9-91 %) | 1/2 = 50 % (9-91 %) |
| kind `primary_source` | rules | 2 | 1 | 0 | 1 | 0 | 0 | 0 | 1/2 = 50 % (9-91 %) | 1/2 = 50 % (9-91 %) | 0/2 = 0 % (0-66 %) |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | single-primary-source | 1 | bench-held-0103 |

#### Label `model-b`

| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence | Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs | Deciding gates | Known limits | Fact-check or source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bench-held-0101 | fact_checked | CONTRADICTED | - | - | - | - | not_run | - | - | - | - | - | - | - | [Example Fact Check](<https://factcheck.example.org/2026/06/marlow-bay-tap-water>) |
| bench-held-0102 | primary_source | SUPPORTED | - | open | SUPPORTED | medium | pass | SUPPORTED | SUPPORTED | medium | pass | no | SOURCE_QUOTED | - | [Example Roads Office](<https://roads.example.org/riverton-bridge>) |
| bench-held-0103 | primary_source | SUPPORTED | - | - | - | - | not_run | - | - | - | - | - | - | single-primary-source | [Example Roads Office](<https://roads.example.org/riverton-bridge>) |
| bench-held-0104 | fact_checked | CONTRADICTED | - | open | SUPPORTED | medium | wrong | MISLEADING | CONTRADICTED | low | pass | yes | SOURCE_QUOTED | - | [Example Fact Check](<https://factcheck.example.org/2026/06/marlow-bay-tap-water>) |

| Group | Scored by | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | rules | 4 | 1 | 0 | 0 | 1 | 0 | 2 | 2/2 = 100 % (34-100 %) | 1/2 = 50 % (9-91 %) | 1/2 = 50 % (9-91 %) |
| kind `fact_checked` | rules | 2 | 0 | 0 | 0 | 1 | 0 | 1 | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) | 1/1 = 100 % (21-100 %) |
| kind `primary_source` | rules | 2 | 1 | 0 | 0 | 0 | 0 | 1 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |
| all | agent | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 2/2 = 100 % (34-100 %) | 2/2 = 100 % (34-100 %) | 0/2 = 0 % (0-66 %) |
| kind `fact_checked` | agent | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |
| kind `primary_source` | agent | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |

| Scored by | Known limit | Misses | Items |
|---|---|---|---|
| rules | - | 0 | - |
| agent | - | 0 | - |

### Disagreements

| Item | Label | Rules' verdict | Rules | Agent's verdict | Nearest | Agent |
|---|---|---|---|---|---|---|
| bench-held-0104 | model-b | SUPPORTED | wrong | MISLEADING | CONTRADICTED | pass |

### Spread

| Item | `model-a` | `model-b` | Distinct |
|---|---|---|---|
| bench-held-0001 | OUT_OF_CONTEXT (rules) | - | 1 |
| bench-held-0101 | CONTRADICTED (rules) | - | 1 |
| bench-held-0102 | SUPPORTED (rules) | SUPPORTED | 1 |
| bench-held-0103 | UNVERIFIED (rules) | - | 1 |
| bench-held-0104 | SUPPORTED (rules) | CONTRADICTED | 2 |
