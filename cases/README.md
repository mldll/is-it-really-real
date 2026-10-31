# Regression cases

End-to-end cases used to check that the skill still reaches the right outcome. Introduced in M3;
expanded into the public benchmark in M7.

## Layout

```
cases/<case-id>/
  case.json         # required
  recorded/         # optional: recorded HTTP responses and page texts for offline replay
  media/            # optional, git-ignored: local copies fetched by the maintainer
```

## `case.json`

```json
{
  "id": "ooc-0001",
  "title": "Short neutral description",
  "media": [{"url": "https://...", "sha256": "...", "license": "unknown"}],
  "claimed_context": "Neutral statement of the claim that accompanied the media",
  "expected": {"verdict": "OUT_OF_CONTEXT", "key_gates": ["EARLIER_COPY"]},
  "checkpoints": ["match.py ranks the earlier copy in the top 5"],
  "sources": ["https://link-to-published-fact-check"],
  "offline": true
}
```

## Offline cases (`"offline": true`, M3-07)

An offline case is replayed by `scripts/dev/run_case.py` (`docs/TESTING.md`, "Regression
cases") from its `recorded/` directory alone, and needs these fields as well:

| Field | Meaning |
|---|---|
| `media` | exactly one entry `{"fixture": "<name>", "license": "..."}`: the subject is that file of `tests/fixtures/make_fixtures.py` (`camera`, `recompressed`, ...), generated at run time |
| `claims` | the claims, in order (`C1`, `C2`, ...), each `{"kind", "text", "value"}` as passed to `board.py claim add` (`value` is the JSON object, omitted for none) |
| `pipeline` | the commands after `board.py init` and the claims, in order, each a list: the script name (`intake.py`, `revsearch.py`, `fetch.py`, `match.py`, `firstseen.py`, `board.py`) and its arguments. `{run}`, `{case}` and `{recorded}` are replaced by the run directory, the case directory and its `recorded/`. Pass `--out` so later commands and the evidence can name the files |
| `evidence` | the items to add, each `{"target", "direction", "kind", "strength", "file", "why"}` and optionally `"pointer"`, `"family"`, `"quote"`, `"origin"` (omit `origin` where the board derives it) |
| `expected` | `{"verdict", "confidence" (optional), "key_gates"}`: `key_gates` is the list of deciding gate tags of `board.py verdict --json`, in order (`[]` for none) |
| `checkpoints` | a sentence for a person, or a machine check `{"file", "pointer", "equals"}`: the JSON value at `pointer` (RFC 6901) in the run file `file` must equal `equals` |
| `variants` | optional scenarios on the same recordings, each `{"id", "title", "expected"}` and optionally `"claims"`, `"evidence"` (replacing the case's) and `"checkpoints"` (its own) |

`recorded/` holds the HTTP answers in the replay format of `tests/fixtures/http/README.md` and
any input files the pipeline reads (for example an imported result list, `results.txt`).
Synthetic cases serve their pages and images under RFC 2606 domains (`example.org`,
`example.net`) and are under the project licence; their recordings are generated
(`tests/fixtures/case_<id>.py`). A request without a recording fails the scenario (offline miss).

| Case | What it checks |
|---|---|
| `ooc-0001` | a picture shared as new was archived on another site nine years earlier: `OUT_OF_CONTEXT` through `EARLIER_COPY` (medium); variant `claim-after-capture`: a claimed time 12 hours after the capture is `UNVERIFIED` |

## Rules

- Media is referenced by URL and sha256; it is committed only when its licence allows it, with
  the licence recorded.
- Prefer cases with a published, sourced fact-check so the expected outcome is not our own opinion.
- No private individuals as subjects; no minors; no graphic content.
- A change to core scripts or evidence rules must not regress any offline case.
