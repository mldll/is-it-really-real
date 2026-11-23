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
| `media` | exactly one entry `{"fixture": "<name>", "license": "..."}`: the subject is that file of `tests/fixtures/make_fixtures.py` (`camera`, `recompressed`, ...), generated at run time, or a committed file under `tests/fixtures/` named by its path (`watermarks/sdxl-diffusers.png`, M6-04) |
| `settings` | optional `{"report": "agent" \| "noted" \| "strict"}` (default `agent`): the run's report mode, passed to `board.py init --report`; mode `agent` reads the draft `report-draft.md` and mode `noted` the note `report-note.txt` from the case directory, which must then exist |
| `claims` | the claims, in order (`C1`, `C2`, ...), each `{"kind", "text", "value"}` as passed to `board.py claim add` (`value` is the JSON object, omitted for none) |
| `files` | optional, each `{"from": "<file of recorded/>", "to": "<run-relative path>"}`: copied into the run after the claims, before the pipeline (a result page the person saved and the agent put in the run for `browsersearch.py --from-page`); never under `input/`, `report/`, `.irr/` or onto `board.json` |
| `pipeline` | the commands after `board.py init`, the claims and the placed files, in order, each a list: the script name (any skill script that takes `--run`: `intake.py`, `revsearch.py`, `browsersearch.py`, `fetch.py`, `match.py`, `firstseen.py`, `factcheck.py`, `forensics.py`, `aigen.py`, `crop.py`, `context.py`, `board.py`) and its arguments. `{run}`, `{case}` and `{recorded}` are replaced by the run directory, the case directory and its `recorded/`. Pass `--out` so later commands and the evidence can name the files |
| `evidence` | the items to add, each `{"target", "direction", "kind", "strength", "file", "why"}` and optionally `"pointer"`, `"family"`, `"quote"`, `"origin"` (omit `origin` where the board derives it) |
| `search_skipped` | optional `declined`, `no-provider` or `failed`: passed to `report.py --search-skipped` when no reverse search ran |
| `expected` | `{"verdict", "confidence" (optional), "key_gates", "image" (optional)}`: `key_gates` is the list of deciding gate tags of `board.py verdict --json`, in order (`[]` for none); `image` (`report/evidence.jpg`) runs `evidence.py` after the verdict and requires the image |
| `checkpoints` | a sentence for a person, or a machine check `{"file", "pointer", "equals"}`: the JSON value at `pointer` (RFC 6901) in the run file `file` must equal `equals`; `report/report.json` is written by `report.py` after the verdict, so its sections can be checked (a recorded case checks `/result/mode`, `/result/verdict/sentence`, `/result/searches` and `/result/copies`) |
| `variants` | optional scenarios on the same recordings, each `{"id", "title", "expected"}` and optionally `"claims"`, `"evidence"` (replacing the case's) and `"checkpoints"` (its own) |

`recorded/` holds the HTTP answers in the replay format of `tests/fixtures/http/README.md` and
any input files the pipeline reads (for example an imported result list, `results.txt`).
Synthetic cases serve their pages and images under RFC 2606 domains (`example.org`,
`example.net`) and are under the project licence; their recordings are generated
(`tests/fixtures/case_<id>.py`). A request without a recording fails the scenario (offline miss).

## Recorded dogfooding cases (M6-04)

A case named `e2e-<NNNN>` was made by a Claude Code session that followed `SKILL.md` alone
(`docs/dev/DEV-SETUP.md`, "Dogfooding"), offline against the case's recordings, with
`IRR_COMMAND_LOG` set; `scripts/dev/record_case.py` turned its run and command log into
`case.json` (`docs/TESTING.md`, "Regression cases"). Its `pipeline` is the session's commands,
its `evidence` the session's items, `report-draft.md` or `report-note.txt` the session's text,
and `answer.md` the session's answer to the person (for a person to read; not checked). A
replay checks that this build still reaches the same verdict and the same report sections from
those commands; it does not check that an agent would run the same commands again.

## Cases

| Case | What it checks |
|---|---|
| `ooc-0001` | a picture shared as new was archived on another site nine years earlier: `OUT_OF_CONTEXT` through `EARLIER_COPY` (medium); variant `claim-after-capture`: a claimed time 12 hours after the capture is `UNVERIFIED` |
| `e2e-0001` | dogfooding, mode `agent`: a picture shared as yesterday's flood in Lausanne; the person's saved Bing page (placed in the run, `--from-page`) leads to a copy on `example.org` archived in 2016: `OUT_OF_CONTEXT` through `EARLIER_COPY` (medium) |
| `e2e-0002` | dogfooding, mode `noted`: the SDXL-watermarked fixture shared as last night's storm in Sète; the person's Google Lens links lead to the gallery page that states it was generated with Stable Diffusion XL (archived 2023) and a repost whose page carries its creator's statement: `AI_GENERATED` through `WATERMARK_AI` and `ORIGIN_AI` (high); four variants (M6-10, ADR-0029) show the two-origin rule: the watermark alone is `OUT_OF_CONTEXT` (the earlier copy), with the gallery's `ORIGIN_AI`, a quote of the gallery page, or both, `AI_GENERATED` |
| `e2e-0003` | dogfooding, mode `strict`: the camera fixture shared as "Geneva this afternoon"; the person declines the upload: `UNVERIFIED`, the skip notice (`declined`), metadata that agrees but decides nothing, weather recorded |

## Rules

- Media is referenced by URL and sha256; it is committed only when its licence allows it, with
  the licence recorded.
- Prefer cases with a published, sourced fact-check so the expected outcome is not our own opinion.
- No private individuals as subjects; no minors; no graphic content.
- A change to core scripts or evidence rules must not regress any offline case.
