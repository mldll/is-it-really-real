Set `v1` (frozen 2026-12-01, sha256 `86186c17cf27fdb299c7574931c51933810cff7ca476ad5711110cc69f197933`); skill commit(s): not recorded.

### Held-out set (`held`)

| Item | Kind | Expected | Also correct | Verdict | Confidence | Outcome | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|
| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | medium | pass | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0002 | ai_generated | AI_GENERATED | OUT_OF_CONTEXT | OUT_OF_CONTEXT | medium | pass_also | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0003 | edited | MANIPULATED | - | OUT_OF_CONTEXT | medium | wrong | EARLIER_COPY | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0004 | video | AI_GENERATED | - | UNVERIFIED | none | miss | - | video-no-clean-frame | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0005 | out_of_context | OUT_OF_CONTEXT | - | - | - | invalid | - | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0006 | out_of_context | OUT_OF_CONTEXT | - | - | - | not_run | - | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |
| bench-held-0007 | genuine | OUT_OF_CONTEXT | - | - | - | invalid | - | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |

| Group | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 7 | 1 | 1 | 1 | 1 | 2 | 1 | 3/4 = 75 % (30-95 %) | 2/4 = 50 % (15-85 %) | 1/4 = 25 % (5-70 %) |
| kind `out_of_context` | 3 | 1 | 0 | 0 | 0 | 1 | 1 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |
| kind `ai_generated` | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |
| kind `edited` | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) | 1/1 = 100 % (21-100 %) |
| kind `video` | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) |
| kind `genuine` | 1 | 0 | 0 | 0 | 0 | 1 | 0 | - | - | - |

| Known limit | Misses | Items |
|---|---|---|
| video-no-clean-frame | 1 | bench-held-0004 |

### Development set (`dev`)

| Item | Kind | Expected | Also correct | Verdict | Confidence | Outcome | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|
| bench-dev-0001 | out_of_context | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | - | [Example Fact Check](<https://factcheck.example.org/2026/03/valencia-flood-photo>) |

| Group | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) |
| kind `out_of_context` | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) |

| Known limit | Misses | Items |
|---|---|---|
| none | 1 | bench-dev-0001 |
