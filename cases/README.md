# Regression cases

End-to-end cases used to check that the skill still reaches the right outcome. Introduced in M3;
the public benchmark's items (M7) are described under "Benchmark items".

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

## Benchmark items (M7-01)

The public benchmark (`docs/BENCHMARK.md`, ADR-0033) uses its own items:
`cases/bench-<split>-<NNNN>/case.json`, split `held` (held-out) or `dev` (development). An item
is held by reference only: its directory holds `case.json` and optionally a `README.md`, nothing
else. No media, page or recording of an item is ever committed; the runs stay on the
maintainer's machine. The example below is the synthetic `tests/fixtures/bench/example-case.json`
(RFC 2606 domains, not an item).

```json
{
  "id": "bench-held-0001",
  "split": "held",
  "kind": "out_of_context",
  "media": [{"url": "https://media.example.org/flood-photo.jpg", "sha256": "0b5d...7a8b",
             "license": "unknown", "type": "image"}],
  "post": {"platform": "social.example.net", "date": "2026-03-14", "language": "es",
           "region": "ES", "text": "[account] Así está ahora mismo el centro de Valencia ..."},
  "prompt": "¿Es real esta foto? Dicen que es el centro de Valencia esta mañana ...",
  "factchecks": [{"url": "https://factcheck.example.org/2026/03/valencia-flood-photo",
                  "publisher": "Example Fact Check", "published": "2026-03-15",
                  "rating": "Falso: la foto es de 2019"}],
  "expected": {"verdict": "OUT_OF_CONTEXT", "also_correct": [],
               "rationale": "The review traces the photo to a 2019 flood in another city."},
  "known_limits": [],
  "notes": ""
}
```

Every field is required (`scripts/dev/bench_case.py`, model `BenchItem`):

| Field | Meaning |
|---|---|
| `id` | `bench-<split>-<NNNN>`, the directory's name; it names the item's split |
| `split` | `held` or `dev` |
| `kind` | the selection quota it fills: `out_of_context`, `ai_generated`, `edited`, `video` (needs a media entry of type `video`) or `genuine` |
| `media` | the circulating file(s) as the fact-check links them: `url`, `sha256` (64 lowercase hex), `license`, `type` (`image` or `video`) |
| `post` | the public post: `platform`, `date`, `language` (`es`, `pt-BR`), `region` (`ES`), `text` verbatim with account handles and names of private people replaced by `[account]` |
| `prompt` | the prompt a run starts from, in the post's language (conventions below) |
| `factchecks` | at least one review: `url`, `publisher`, `published`, `rating` as the review shows it |
| `expected` | `verdict`: the verdict the rating gives (`AUTHENTIC`, `OUT_OF_CONTEXT`, `MANIPULATED` or `AI_GENERATED`, never `UNVERIFIED`); `also_correct`: other decided verdicts the review supports, never the expected one; `rationale`: one sentence from the review |
| `known_limits` | declared before the run, from the scorer's closed list: `video-no-clean-frame`, `review-refuses-fetch`, `rendition-mismatch`, `colour-shifted-original`, `no-earlier-copy-online`, `review-in-other-language` (meanings: `docs/BENCHMARK.md`) |
| `notes` | free text for a person (may be empty) |

The post's text and the prompt may hold no account handle (`@name`). The `media.url` and the
post's address are stored as the fact-check links them, since a reader needs them to fetch the
same file; an item whose only public address is a private individual's account is not eligible.

Conventions of the items (set `v1`, decided while it was drafted):

- **The prompt** names a neutral file (`items/H01.jpg`, `items/D01.png`), then says where and when
  the media was posted and quotes `post.text` ("Is this real? items/H01.jpg" / "It was posted on
  <platform> on <date> with this text: ..."). For an outlet's gallery or a file page, its title and
  caption stand for the post; a date known only to the month stays so. It holds no fact-check,
  rating or conclusion, no address and no `@`.
- **Nothing the post does not say**, with one exception: for a genuine item, the claimed time and
  place may come from the source the post names (bench-held-0012: the press agency's caption),
  since without them `AUTHENTIC` is almost out of reach (decided by the maintainer on 2026-12-03).
- **Development items** keep the prompt of the earlier validation they come from, with the file
  name changed.
- **`post.text` is verbatim**, except: an `@` inside a word is written `[@]` (the handle check); a
  long post is quoted from its opening, where the claim is, with the cut marked `[…]`; a label
  added to the caption after the rating (such as "FAKE NEWS") is left out, since it gives the
  answer away. The item's `notes` state each such change.

`cases/bench-set.json` freezes the set before any run, in the PR that adds its items:

```json
{"set": "v1", "frozen_at": "YYYY-MM-DD", "items": [{"id": "bench-held-0001", "sha256": "<sha256 of case.json bytes>"}]}
```

`uv run python scripts/dev/bench_case.py check [--set cases/bench-set.json]` validates every
`cases/bench-*` directory and the set: exit 1 for an invalid item, a file other than `case.json`
or `README.md` in an item's directory, or an item whose `case.json` bytes differ from the set's
hash ("an item is never edited after its run; add a new item"); exit 0 also when no set file
exists yet. An item missing from the set is noted, not refused (a later set version may add it).
`scripts/dev/score_benchmark.py` scores a directory of runs against the set (`docs/BENCHMARK.md`,
"Reproducing a score"). Benchmark items are not offline cases: `run_case.py` does not replay them.

## Rules

- Media is referenced by URL and sha256; it is committed only when its licence allows it, with
  the licence recorded.
- Prefer cases with a published, sourced fact-check so the expected outcome is not our own opinion.
- No private individuals as subjects; no minors; no graphic content.
- A change to core scripts or evidence rules must not regress any offline case.
