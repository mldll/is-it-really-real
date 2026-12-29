# Architecture

## Purpose and non-goals

**Purpose.** Give any coding agent a reliable way to answer "is this image/video what it claims
to be?" with a verdict that is backed by files produced during the run, and that falls back to
`UNVERIFIED` when evidence is insufficient.

**Non-goals.**
- No trained "truth model" and no single fake/real score.
- No calls to model or LLM APIs from project code (ADR-0001). The agent running the skill is the
  only model in the loop.
- No face recognition, people search, or account deanonymisation.
- No hosted service. Everything runs on the machine of the person using the agent.

## Layers

| Layer | Responsibility | Implemented by |
|---|---|---|
| **Decide** | Holds claims, hypotheses and evidence; enforces caps, independence and gates; derives the verdict | `scripts/board.py` + `irr_common/board*` |
| **Perceive and rank** | Measures and ranks: metadata, provenance records, candidates, matches, timelines, forensic and context signals | single-purpose scripts in `scripts/` |
| **Judge** | Breaks the claim into parts, reads top-ranked results, records observations and evidence, writes the report; in the open judgement mode (ADR-0035) also chooses steps 3-7 and states its own verdict beside the board's | the agent, following `SKILL.md` and `references/` (`references/open-mode.md` in an open run) |

The agent may never bypass the board: the report is generated from the board, and the board
accepts only evidence that cites existing files in the run directory. `docs/BOARD-WALKTHROUGH.md`
shows the decide layer on six worked cases.

## Modes

One skill, two modes (ADR-0002):

| Mode | Input | Milestones |
|---|---|---|
| `media` | image or video + the claim that came with it | M0-M7 |
| `claims` | text of a post or article (claims decomposed into atomic statements) | M9 |

Both modes share `irr_common` (envelope, run directory, HTTP client, board core, origin
clustering, report rendering). Mode-specific scripts and references are added alongside.

A run holds one mode (`board.json` `mode`). A claims run (ADR-0036, M9-04) has an input text in
place of a subject: `board.py init --mode claims --text FILE` (or `--url URL`, then `fetch.py`
and `board.py input set`) copies it, cleaned, to `input/text.txt`; claims cite their words of it
(spans), statements not checked are listed, targets are claims only, and the verdict is
`SUPPORTED`, `CONTRADICTED` or `UNVERIFIED` (`EVIDENCE-RULES.md` section 11). `textmatch.py`
(M9-06) compares the visible texts of the run's fetched pages and the input; `board.py check`
reads every latest comparison, cited or not, so the verdict merges near-identical pages into
one origin and withholds `SUPPORTED` and `CONTRADICTED` until one comparison holds every page a
claim's items of that direction count.
Media runs refuse it and ignore its records. Scripts that measure
a picture (`intake.py`, `match.py`, `forensics.py`, the reverse searches, ...) refuse a claims
run, and so does `evidence.py`: it draws a picture's evidence. `report.py` writes a claims run's
own report (M9-08: `irr_common/report_claims.py`, `report_claims_model.py`): the settings and
input, the verdict, each claim with its words of the text, status and counted origins, what was
not checked and why (a statement about a private person by its ID only, M10-05), who lists a cited
site as part of a network (attributed to the list, never said of the site by the template; an item
that shares an origin with a listed site names the site its own page is joined with, or its group),
then evidence (each item with the address of the page it cites, M11-05), the recorded text searches
(`search.py`, `factcheck.py`), why and what is missing. A strict run's `answer.md` says in a fixed line
which condition keeps an undecided claim so (`claims_counts`, `undecided`).
`report.json` keeps the
schema `irr.report/1` with another `result`, marked `board_mode: "claims"`. The counted origins and
the reasons an item was left out come from `board_rules_claims.claims_counts`, the code the verdict
runs, which `board.py show` and `rank` use for a claims run's scores too.

## Verdict model (media mode)

Two independent axes, combined deterministically (full rules in `EVIDENCE-RULES.md`):

- **Integrity** of the pixels: `AUTHENTIC_CAPTURE`, `MANIPULATED`, `AI_GENERATED`, or `UNKNOWN`.
- **Context** claims (time, place, event, source): each `SUPPORTED`, `CONTRADICTED`, or
  `UNVERIFIED`.

Final verdict precedence: `AI_GENERATED` > `MANIPULATED` > `OUT_OF_CONTEXT` > `AUTHENTIC` >
`UNVERIFIED`.

## Data flow

```mermaid
flowchart LR
  A[media + claimed context] --> C[board.py init<br/>run, subject copies, claims C1..Cn]
  C --> B[intake.py<br/>hashes, metadata, C2PA, keyframes]
  B --> D[revsearch.py, browsersearch.py<br/>candidates from search engines]
  D --> E[fetch.py<br/>pages, dates, archives]
  D --> F[match.py<br/>near-duplicates, crops, edits]
  E --> G[firstseen.py<br/>timeline, earliest copy]
  F --> G
  B --> H[forensics.py / aigen.py<br/>capped signals]
  C --> I[context.py / factcheck.py<br/>weather, sun, existing fact-checks]
  G --> J[board.py evidence add / check / verdict]
  H --> J
  I --> J
  J --> K[report.py + evidence.py<br/>report.md, report.json, evidence image]
```

A claims run (a text; `references/claims-method.md` is the agent's procedure):

```mermaid
flowchart LR
  A[text or URL] --> B[board.py init --mode claims<br/>input/text.txt; a URL: fetch.py, input set]
  B --> C[board.py claim add / skip add<br/>claims C1..Cn with spans, N1..Nn not checked]
  C --> D[factcheck.py<br/>review pages of the claim]
  C --> E[the agent's web search<br/>search.py import: result addresses]
  D --> F[fetch.py<br/>page texts, ClaimReview markup]
  E --> F
  F --> G[textmatch.py<br/>copies of one text, compared with the input]
  F --> H[board.py evidence add<br/>read quotes for or against a claim]
  G --> I[board.py check / verdict<br/>origins merged, status per claim]
  H --> I
  I --> J[report.py<br/>report.md, report.json, answer.md]
```

## Run directory

Every run writes into one directory; nothing is written elsewhere except the cache, the
temporary browser profile of `browsersearch.py` (deleted when the browser closes) and, only
while the variable `IRR_COMMAND_LOG` names a file (a development aid, unset by default), one
line per script call appended to that file (`irr_common.cli.log_command`, M6-04; never an
output of the run, never read by the board).

```
irr-runs/<run-id>/
  board.json                 # the evidence board (decide layer): irr.board/1 envelope, revision per save
  board/                     # board.py's ledger records: init.json (irr.board-init/1, the settings init recorded; B-226), withdraw-E<n>.json (irr.board-withdraw/1, one per withdrawn item; ADR-0030 section 8); board schemas, never evidence; no other schema is written under board/ (M6-15)
  .irr/outputs.jsonl         # output ledger: one line per output written (path, sha256, schema, tool)
  input/                     # read-only copies of the subject media; in a claims run text.txt, the cleaned input text (M9-04)
  intake/                    # intake.json, intake.md (written by intake.py after board.py init)
    thumbs/<sha8>.jpg        # per subject: thumbnail for people to look at (not an output envelope)
    keyframes/<sha8>/        # per video subject (first 8 hex of its sha256): keyframes.json, kf-NNNN.png
  search/                    # revsearch-<engine|links>-<sha8>.json and browsersearch-<engine>-<sha8>.json (irr.revsearch/1), upload/<sha8>.jpg (metadata-free copy), search-<sha8>.json (irr.search/1: text-search links or imported result URLs, discovery only; claims runs only, M9-07), imported/<sha256>.txt (result lists, also of `search.py import`), browser/<engine>-<sha8>.html and .png (saved result page, without its footer and known session-token attributes since M6-01, and screenshot; untrusted, never read by the agent; M3-15)
  pages/                     # fetch-<sha8>.json (irr.fetch/1), <sha256>-<url8>.html (raw), .txt (visible text), images/<sha256>-<url8>.<ext>
  match/                     # match-<sha8>.json (irr.match/1), diffs/<subject sha8>-<image sha8>.png (masks of edited candidates; by subject since M6-06, ADR-0028 Q3, older runs `diffs/<image sha8>.png`)
  timeline/                  # firstseen-<sha8>.json, a re-run -2, -3, ... (irr.firstseen/1)
  forensics/                 # forensics-<sha8>.json (irr.forensics/1), maps/<sha8>/<picture sha8>-<method>.png (one pixel per block, M4-01; `copy_move`: a mask at analysed scale, M4-03)
  aigen/                     # aigen-<sha8>.json (irr.aigen/1, M4-04), detectors-<sha8>.json (irr.detectors/1, only with --detector, M4-05), plugin-input/ (side files of detector plugins: <picture sha8>.png metadata-free copies the plugins read, manifest-<sha8>.json copies of the manifests) (M4-05)
  context/                   # weather-<sha8>.json (irr.weather/1, M5-01), sun-<sha8>.json (irr.context/1, M5-02); ADR-0026
  factcheck/                 # factcheck-<sha8>.json (irr.factcheck/1: search links, Fact Check Tools results or imported review URLs, discovery only; <sha8> of the request, which never holds the key; M5-03, import M8-07), imported/<sha256>.txt (copies of imported results files, side files; M8-07)
  textmatch/                 # textmatch-<sha8>.json (irr.textmatch/1: the page texts and input compared, near-identical pairs, clusters; <sha8> of the fetch outputs compared; claims runs only, M9-06)
  crops/                     # crop-<sha8>.json (irr.crop/1; <sha8> of the PNG's file name), <source sha8>-<x>-<y>-<w>-<h>[-z<N>].png (metadata-free crops, side files; M6-07)
  report/                    # verdict.json (board.py verdict), report.json (irr.report/1), report.md and answer.md (report.py; answer.md since M6-15; in an open run the agent's verdict beside the rules', M8-03), evidence.json (irr.evidence/1) and evidence.jpg (evidence.py, M6-03); board outputs, never cited; no other schema is written under report/ (B-225)
```

- `<run-id>` = UTC timestamp + first 8 hex chars of the subject's sha256 (in a claims run, of the cleaned input
  text, or of the URL while the input is pending).
- Only `board.py init` creates a run; every other script opens an existing one
  (`docs/SCRIPT-CONTRACT.md` section 3).
- The board writes two files: `board.json` (`irr.board/1`) and `report/verdict.json`
  (`irr.verdict/1`; `--out` may name another new path in the run; written only when `check` finds no violation; a refused `verdict` leaves an
  earlier file in place, whose `inputs` hashes name the board and files it came from). The
  verdict is recorded in the output ledger like any output; its schema keeps it out of evidence.
  `board.py check --json` and `rank --json` print `irr.check/1` and `irr.rank/1` envelopes and
  write nothing. `board.py init` also records the run's mode and settings in
  `board/init.json` and `board.py evidence withdraw` each withdrawal in
  `board/withdraw-E<n>.json` (both recorded outputs of board schemas; M6-15). A withdrawn item
  stays on the board (`Evidence.withdrawn`): scores, gates, origins and corroborations read
  `board_model.active_evidence`, the conflict check, `NEAR_LIMIT_HOLD`, a shown `C2PA_AI_EDIT`
  and the cited timelines every item (ADR-0030 section 8). `check` compares the withdrawals with
  their records through `board_store.withdrawal_mismatches`, the helper `report.py` uses
  (`WITHDRAWAL_UNRECORDED`, ADR-0032 Q11).
- `evidence.py` writes `report/evidence.json` (`irr.evidence/1`) and its side file
  `report/evidence.jpg` (same stem) only from a current verdict (`report_inputs.current_verdict`:
  missing, stale or different is exit 1, nothing written) and only under `report/` (exit 4
  otherwise). The record is in the output ledger like the verdict; its schema keeps it out of
  evidence, and no item may cite a file under `report/` (`BOARD_OUTPUT_CITED`).
- `report.py` writes `report/report.json` (`irr.report/1`, the template report, the same in
  every mode) and its side file `report/report.md` (same stem) from a current verdict, the
  board, the cited files and the run's recorded searches, weather records and evidence image
  (`irr_common/report_build.py`), in the report mode the run recorded (`agent`, `noted`,
  `strict`; ADR-0027 section 3). Every fixed sentence is in `irr_common/report_text.py`;
  `irr_common/report_render.py` renders the Markdown from the record only, escaping every
  string that is not a template. In mode `agent` the agent's draft sits under the board's
  header and is refused (exit 1) when it names another verdict than the board's
  (`data/report-verdict-terms.json`; stderr names each phrase, its line and the rule, M6-15).
  It also writes `report/answer.md` (`render_answer`, its sha256 in the record's params): the
  verdict and sentence, at most 3 evidence and 2 missing lines, the earliest copy (else the earliest dated
  copy a cited item shows, named as of no earliest class, M6-26), the files
  and the skip notice, which the agent relays (SKILL.md, "Answer"; M6-15). It refuses (exit 1)
  a `board.json` whose settings differ from `board/init.json` or whose withdrawals differ from
  the withdraw records (B-226). An `UNVERIFIED` verdict reads "Not decided", with the
  direction of an `open:` note at the threshold when there is one (`unverified_sentence`).
  **Open runs** (judgement `open`, ADR-0035 sections 2 and 5, M8-03): `report.py` takes the
  agent's own verdict (`--verdict`, one of the five or a new label with `--nearest` and
  `--why-new`; `--confidence`; `--verdict-sentence`), refused in a strict run. A decided agent
  verdict must name at least one active item (`E<n>`) in the draft. The record adds `judgement`
  and `agent_verdict` (`AgentVerdict`: value, nearest, new label, confidence, sentence, the
  items named in order, whether it differs from the rules'); its sections stay the rules'
  template report, and a strict record omits both fields, so it is byte-for-byte as before. The
  header of `report.md` and the first two lines of `answer.md` show the agent's verdict, then
  the rules' and whether they differ (`report_render._open_header`, `_open_answer_lines`; fixed
  sentences in `report_text.py`). The wording check allows the agent's nearest verdict and the
  rules' (`wording_violations(..., also=, label=)`), passes the new label and does not check
  claim-status names. Since M10-05 it refuses in both modes a stated confidence other than the
  recorded one (`StatedLevels`), in an open run another verdict given to the rules, and a new
  label that holds a verdict's name other than its nearest (`label_conflict`, ADR-0038 section 6). An open run may state a reverse search it left out by choice
  (`--search-skipped chosen` with `--search-skipped-why`, M9-01): the record's `searches` adds
  `skip_why` (the agent's reason, cleaned as the other open texts and checked by the wording
  check), shown after the skip notice in `report.md` and `answer.md`; a strict run refuses
  `chosen`, and a record without it has no `skip_why` key.
- Every script output is written with `RunDir.write_output`, which records it in
  `.irr/outputs.jsonl` (ADR-0011): path, sha256, schema, tool and tool version, one canonical
  JSON line per write; the latest line for a path counts. A file whose bytes or schema differ
  from that line is not a recorded output; the board's own schemas never are. A recorded output
  *traces to the subject* when its `inputs` list a subject file, directly or through other
  recorded outputs (at most 16 levels). `--out` may not name anything under `.irr/`, and
  `write_output` refuses (exit 4, before anything is written) `board.json` at the run's top level
  and any path whose latest ledger line names another schema (`RunDir.check_replace`, ADR-0028
  Q5, SCRIPT-CONTRACT section 9): no script replaces the board or another script's recorded
  output; a re-run onto an output of its own schema is allowed (`fetch.py` still refuses it)
  unless it drops a subject file the replaced output listed; no write replaces an intake or
  watermark record that cannot be read as recorded (`RunDir.check_rerun`, M6-17); a recorded
  timeline is never replaced (ADR-0032 Q7: every timeline of a run is kept, and `firstseen.py`
  writes a re-run to the first free path), nor an exiftool reading of a subject file by a reading
  without exiftool (ADR-0032 Q2).
  The checks some scripts make earlier (`intake.py`, `context.py`, `factcheck.py`, `board.py
  verdict` refuse `board.json`; `factcheck.py` another schema's output) are kept: they refuse
  before any network or pixel work. The board
  accepts `computed` evidence and takes gate tags only from such traced outputs (M2-11,
  EVIDENCE-RULES sections 4 and 7): a hand-written or edited envelope counts for nothing.
- Paths inside JSON outputs are relative to the run directory. Board evidence must point inside it.
- Side files are not outputs: the upload copy (`search/upload/`), imported result lists
  (`search/imported/`), imported review URL lists (`factcheck/imported/`, M8-07), saved result
  pages and screenshots (`search/browser/`), fetched bodies
  and visible text (`pages/`), thumbnails, keyframe PNGs, difference masks, video frames sampled by
  `match.py` (`match/frames/`), forensic maps and
  detector plugin copies and manifests (`aigen/plugin-input/`) and crops (`crops/*.png`) are named in the
  envelope that wrote them (with their sha256 where its schema records one), not in the output
  ledger. Each script refuses an `--out` into its own side-file folders: `revsearch.py` and
  `browsersearch.py` and `search.py` the three `search/` folders, `factcheck.py` `factcheck/imported/` (M8-07), `match.py` `match/diffs/` and `match/frames/`, `forensics.py`
  `forensics/maps/`, `aigen.py` `aigen/plugin-input/`, `intake.py`
  `intake/thumbs/` and `intake/keyframes/`, `crop.py` `crops/*.png` and its source picture (not
  yet a `RunDir.output_path` rule, B-154).
- The HTTP cache lives in `.irr-cache/` (shared across runs, safe to delete). Cache entries and
  recorded fixtures (`IRR_HTTP_FIXTURES`, read offline) are trusted like live answers: an online
  cache hit records `wayback: cdx`, a replay `offline`, and no gate reads that field, so both
  give tags as a live answer would; forging them is outside the threat model, as forging ledger
  lines is (ADR-0011). `browsersearch.py`
  runs each search in a temporary browser profile that is deleted when the browser closes
  (ADR-0019 section 3, as amended in M3-17); no profile is kept.

## Code layout

```
skills/is-it-really-real/
  SKILL.md                   # agent-facing method (judge layer): the checklist, the questions at the start, settings, evidence, answer (M6-01, ADR-0027 section 1; M8-04)
  references/                # method docs one level below SKILL.md, loaded on demand: media-method, search-strategy, open-mode, reading-results, evidence-for-agents, observation-checklist, detector-plugins; claims-method for a claims run (tests/test_skill_docs.py keeps links, contents and every command valid; tests/test_claims_procedure.py runs the claims commands)
  data/                      # small static tables (with sources and licences)
  scripts/
    <name>.py                # one CLI per job, PEP 723 header, runnable with `uv run`
    irr_common/              # shared library (inside the skill: self-contained install)
      jsonio.py              # canonical JSON and atomic file writes            (M0-03)
      envelope.py            # output envelope model, read/write, utc_now()     (M0-03); JSON nested deeper than MAX_JSON_DEPTH (128) refused before parsing, the same on every interpreter (M5-08), while writing `params` stops earlier on Windows, by pydantic's limit (99 levels; 255 on Linux; M11-08); a fetch output's bytes parsed once per process, each caller given its own copy (M11-04)
      rundir.py              # run directory creation, path guards, write_output (M0-03, M2-10); `spelled_first`, the typed first part of an `--out` inside the run (B-227, M7-03)
      outputs.py             # output ledger: records, lookup, tracing to the subject (M2-10); fetched files (M3-09); every recorded fetch output (M4-11); fetch outputs a timeline does not cover (M4-13); the checked text of a claims run (M11-01); the ledger and each fetch output parsed once per process, their files still read and hashed at every use (M11-04)
      parse_memory.py        # parsed forms remembered within one process, keyed by the sha256 of the bytes, bounded, stdlib only (M11-04); derived origins are not remembered, since they depend on every fetch output of the run
      hashing.py             # sha256 of files and bytes                        (M0-03)
      perceptual.py          # pHash, dHash, Hamming distance, is_flat (numpy, Pillow) (M2-01, M3-03)
      video_frames.py        # ffmpeg guards (forced demuxer, file protocol only) and single-frame decoding; keyframes.py and match.py (M6-19)
      align.py               # ORB/RANSAC alignment, block differences, PSNR, masks (OpenCV, numpy; match.py only) (M3-03); the border overlay test (M6-18, ADR-0030 section 1); the least-squares refinement of the RANSAC transform and the small-residual flag (M6-19, ADR-0030 section 5)
      forensics.py           # ELA and noise residual (M4-01), DCT histogram periodicity (M4-02), copy-move by SIFT, g2NN and RANSAC (M4-03) on arrays, ranked regions, map and mask PNGs (OpenCV, numpy, Pillow; forensics.py only)
      forensics_model.py     # forensics result models, pydantic only (M4-01; copy-move pairs M4-03)
      pictures.py            # the subject's pictures (the image or its recorded keyframes) from intake's record, for aigen.py (M4-04)
      watermark.py           # dwtDct decoder, a port of invisible-watermark 0.2.0 (OpenCV, numpy; aigen.py only) (M4-04)
      aigen_model.py         # aigen result models and the watermark rule table loader (M4-04), detector plugin manifest and irr.detectors/1 models (M4-05), pydantic only
      detectors.py           # detector plugins: manifest loading, metadata-free PNG copies, bounded runs, output parsing (aigen.py only) (M4-05)
      match_model.py         # match result models, pydantic only (board loads them) (M3-03); page_origin_basis, image_final_url, alignment.overlap_box (M4-11)
      firstseen_model.py     # firstseen result models, pydantic only (board loads them) (M3-04)
      wayback.py             # Wayback CDX and availability queries through http.py (M3-04)
      openmeteo.py           # Open-Meteo archive request (rounded place, UTC dates, 72 h before), answer parsing and summary through http.py (context.py only) (M5-01)
      context_model.py       # irr.weather/1 result models and the coordinate rounding (M5-01); irr.context/1 sun models and the two decisive rules (M5-02); pydantic only (board loads them via gates)
      sun.py                 # NOAA solar position (subsolar point, geometric elevation and azimuth), exact extremes over a place circle, sunrise and sunset; standard library only (M5-02)
      media.py               # media type sniffing, guarded image decoding (oriented or stored; a JPEG's luminance plane without colour conversion), thumbnails, metadata-free copies (M2-01, M3-01, M4-01, M4-02)
      revsearch_model.py     # reverse search links, candidates and the browser-mode record, pydantic only (M3-01, M3-15)
      revsearch_common.py    # subject choice, metadata-free upload copy, URL normalising, candidates from hits (M3-15)
      result_page.py         # a saved result page without its footer containers and known session-token attributes, the rest byte for byte (browsersearch.py; the fixture trimmer shares its container list); stdlib only (M6-01, B-115)
      factcheck_model.py     # irr.factcheck/1 result models (search links, review rows), pydantic only (fetch.py and the board load them) (M5-03)
      search_model.py        # irr.search/1 result model (query, links, imported URLs), pydantic only (M9-07)
      search_inputs.py       # what search.py and factcheck.py read from the caller: the query cleaned, the language code, the bounded results file (M9-07)
      factcheck_rules.py     # the fact-checker table (`publisher_for(url)`: registrable domain, or exact host on a shared host; `publisher_domains()`: the entries with several domains, M10-01), the rating classes (`classify_rating`), the words of a claim that a picture is fake (`claims_fakery`, ADR-0038 section 3, M10-02) and the generic last path segments with the minimum article-slug length (`generic_slugs`, ADR-0031 section 2, M6-27), with the data files' sha256; stdlib, tldextract through origin.py (M5-03; the `FACTCHECK_MATCH` predicate decides with them, M5-04)
      browser_find.py        # finds Chrome, Edge or Playwright's Chromium without starting it; stdlib and tools.py (M3-15)
      browser.py             # BrowserSession protocol and its Playwright implementation; the only Playwright import (M3-15)
      engines/               # reverse search adapters: tineye.py, vision.py through http.py (M3-05); factchecktools.py, the Fact Check Tools API adapter (key header only, paging; factcheck.py only) (M5-03); web_common.py, bing_web.py, lens_web.py for browser mode (M3-15; parsers on recorded pages M3-17)
      intake_model.py        # intake result models, pydantic only (board loads them via gates) (M2)
      untrusted.py           # strict patterns and bounded untrusted text for file strings (M2-02)
      tools.py               # bounded subprocesses (timeout, output limit, tree kill), install hints (M2-02)
      metadata.py            # EXIF/XMP/IPTC/PNG/QuickTime via exiftool or Pillow; AI declarations (M2-02)
      c2pa_trust.py          # bundled C2PA trust anchors and their sha256, source-type sets, their notes and sha256; stdlib only (M2-03, M2-06, M4-08)
      c2pa_read.py           # C2PA manifest store read and validated offline (c2pa-python) (M2-03)
      jpegfp.py              # JPEG segments, quantisation tables, IJG quality, hints; stdlib only (M2-04)
      cli.py                 # argument helpers, exit codes, summaries          (M0-03)
      http.py                # cached HTTP client with offline replay, deadline, address pinning, bounded decoding, per-host pacing, multipart uploads (M0-04, M3-02, M3-04, M3-05); the redirect chain in cache entries (M5-06); record_url, the requested URL as a record names it (M5-08)
      robots.py              # robots.txt rules (RFC 9309) for fetched URLs      (M3-02)
      visible_text.py        # visible text and page facts of HTML, stdlib parser (M3-02); the ClaimReview objects of a page's JSON-LD (top level, list, `@graph`) (M5-03)
      pdf_text.py            # the visible text of a PDF for fetch.py in a claims run: the caller and the child process that alone loads pypdfium2; hidden text dropped, limits (M11-02); letters that a font does not name stored as `�`, pages made mostly of them left out (M11-10)
      fetch_model.py         # fetch result models, pydantic only (board loads them) (M3-02); requested_as, page_origin_basis (M4-11); claim_reviews, lead_image_urls (M5-03)
      textmatch_model.py     # text comparison models, pydantic only (irr.textmatch/1 result; the text facts the claims verdict reads) (M9-06)
      board_model.py         # board data model: subject, claims, evidence, merges (M1-01); recorded settings (M6-08); claims mode: input, spans, not-checked list, claims kinds (M9-04)
      board_input.py         # claims-mode input: the text cleaned (size, UTF-8, invisible characters), the URL's origin, the input taken from a recorded fetch (`input set`) (M9-04)
      board_store.py         # board.json load/save with revision check; subject file lookup (M1-01, M2-05); `run_setting`, a run's recorded setting (M6-08)
      settings.py            # user settings: the table (name, values, default, variable, doc line), file lookup, validation, resolution with sources (M6-08); stdlib and cli.py only
      board_evidence.py      # evidence and merge intake: cited files, caps, pointers, quotes, traced outputs, read sources, derived origins (the agent's own items, URL echoes, a fetched picture counted once), merge links, redirect hubs (M1-02, M1-04, M2-11, M3-09, M4-11); item rules of the cited record's schema, `CONTEXT_RULE` (M5-01); no detector item on H:authentic, nor on a claim without an item rule, `DETECTOR_TARGET` (M5-05); a `--pointer` that Git Bash rewrote into its install path is read back at the CLI edge when it resolves (`recover_rewritten_pointer`, M6-13); in claims mode a derived `domain:` of a listed influence-network site is `network:<id>` (`required_origin(claims=...)`, `derived_network`, M9-05); no claim over the words of a `private` entry, nor the reverse (`check_private_overlap`, M11-05)
      origin.py              # canonical origin keys (offline tldextract); domain_origin of recorded URLs, a capture of a listed web archive or proxy (AMP cache, Google's AMP viewer, translate.goog, M9-05; Jina Reader, the UK Government Web Archive, Arquivo.pt's extracted text, M11-03) as its archived site, hidden-URL forms and nesting past 8 levels giving none, a name with `ß` or `ς` as its own site (M1-02, M3-09, M4-11, M5-06, M5-08, M9-05, M10-03); the `network:<id>` form and the influence-network lookup (`network_of_url`, `network_origin`, from `data/influence-networks.json`, M9-05)
      urlforms.py            # the forms a URL takes in a record, stdlib only: visible ASCII, secrets, a host's `xn--` form as fetch.py, origin.py and the lists of sites read it, `web_host` (M9-04, M10-03, M11-01)
      offices.py             # irr.statistics-offices/1 (the list of statistics offices), `office_for(url)`, `readings(figure)`, `same_figure(...)` and `holds_figures(...)`, for OFFICE_RECORD (M11-01, M11-07)
      networks_model.py      # irr.influence-networks/1 (the network lists, their sources, domains and citations) and `NetworkSource`, pydantic only (M9-05)
      textnorm.py            # quote normalisation and quote-in-file checks     (M1-02, M3-09); URL echoes of a quote over every listed part of every URL the fetch passed through (M4-11, M5-06, M5-08); where a quote stands in a text (M11-01), whether two quotes share a place (`spans_overlap`, M11-05)
      jsonpointer.py         # RFC 6901 JSON pointer resolution (M1-02); Git Bash rewrite candidates, `msys_rewrite_candidates` (M6-13)
      board_gates.py         # gate predicates, families, origins, origin resolvers and merge links per schema; tags from traced outputs, predicates also run on untraced ones to detect failures (M1-03, M2-11, M3-09, M4-11); per-schema item rules, `register_item_rule` (M5-01); gate notes per schema and tag (`register_gate_note`, `gate_notes`: what CONTEXT_CONTRA and FACTCHECK_MATCH rest on, M5-04); `evaluate_uncited`: the tags of a record no item cites, for a board rule that only lowers (M5-05); M6-24: `GateContext.subject_files`, the signed-value function reads every latest output of its schema (`_latest_documents`), `register_origin_hint` / `origin_hint` for a refused citation (ADR-0030 sections 13-14)
      gates/                 # production gate predicates and schema declarations, one module per schema: intake.py, keyframes.py (M2-07), revsearch.py (M3-01), fetch.py (M3-02; FACTCHECK_RATED M9-07), search.py (M9-07), match.py (M3-03, NEAR_DUP M3-06), firstseen.py (M3-04; NEAR_DUP, EARLIER_COPY, LOCAL_EDIT, ORIGIN_TRACED, ORIGIN_AI M3-06; M4-13: the later-edit, failed-lookup, video and mirror guards, page pictures give no LOCAL_EDIT; M5-05: a tie for the earliest copy with an AI statement, or an AI copy whose lookup failed, shows NEAR_LIMIT_HOLD; M6-21: no ORIGIN_AI while a whole-subject candidate's lookup failed, NEAR_LIMIT_HOLD instead, ADR-0030 section 10; M6-23: TRACED_HOLD where a failed lookup withholds or may withhold ORIGIN_TRACED, read on the capture side of the conflict check, ADR-0030 section 13; M6-24: intake tags only for the board's subject files (`GateContext.subject_files`), a signed value withheld by an AI side in any latest reading of the file, and a refused `/result/earliest` citation names the failed credited rows, `register_origin_hint`, ADR-0030 sections 13-14); origin resolvers and merge links (M3-09; M4-11: match and firstseen rows carry their page's origin only with a `page_origin_basis`, else the picture's host, `gates.match.row_origin`; merge links by keyframe and intersecting crops); forensics.py (M4-01: origin and detector families only, no predicate); aigen.py (M4-04: WATERMARK_AI, family watermark); detectors.py (M4-05: origin subject in the irr.aigen/1 group, detector families ai-detector:*, no predicate); context.py (M5-01: `irr.weather/1`, origin domain:open-meteo.com, detector family weather, the item rule that lets it only contradict its own time or place claim, no predicate; M5-02: `irr.context/1`, origin subject, computed family sun, the item rule that accepts only a `computed` sun item contradicting the check's time or place claim at a rule with a mismatch, not quotable); factcheck.py (M5-03: `irr.factcheck/1`, an origin resolver by review URL domain in the irr.match/1 group, no families, no predicate, not quotable); M5-04: `CONTEXT_CONTRA` in context.py (the sun's position recomputed from the record's claim values; the sun item rule reads the item's computed tag) and `FACTCHECK_MATCH` in match.py (a listed fact-checker's own false-context reviewed picture), each with a verdict note (`register_gate_note`); M6-18: `FACTCHECK_AI` and `FACTCHECK_EDIT` in match.py (an AI or edit rating under the same conditions), a review naming no picture also covers any picture its page shows when the page has one review or one rating class, and an `overlay` row (a border overlay, `near_duplicate`) never gives `LOCAL_EDIT` in firstseen.py (ADR-0030 sections 1-3); section 11: an overlay row withholds `ORIGIN_TRACED` as an `edited` row does, and only the page's own review (its `url` the page's final URL) covers a body picture
      board_rules.py         # canonical origins, grouping, scoring (M1-04); statuses, verdict (M1-05); predicate errors give UNVERIFIED (M2-12); merges for supporting items only (M3-09); a detector item on a fetched picture counts in the irr.match/1 group (M4-11); run facts: partial timelines count for the conflict check only, a cited timeline's older copy withholds AUTHENTIC (M4-13); FACTCHECK_MATCH contradicts only time, place and event claims, and the verdict shows the tag notes of deciding contradictions (M5-04); uncited conflict tags of the run's latest timelines in the conflict check, timeline errors give UNVERIFIED, AUTHENTIC_CAPTURE blocked by the supporting evidence of the other hypotheses alone (`supporting_ratios`) (M5-05); M6-24: the conflict note gives a pair against NEAR_LIMIT_HOLD the hold's reason and says why a spared contradiction counts as C2PA_CAPTURE (ADR-0030 sections 13-14)
      board_rules_claims.py  # claims mode: claim statuses, verdict and confidence with the SOURCE_QUOTED and FACTCHECK_RATED gates; media-mode tags not counted (M9-04); items of a listed network never gate items, supporting items of the input's own origin not gate items for SUPPORTED, their `not counted:` notes and `network_sources` (M9-05); the clusters of the run's latest text comparisons merged before counting, pages clustered with the input the input's own origin, SUPPORTED withheld until one readable comparison holds every page a claim counts (M9-06); the domains of one fact-checker entry merged into one origin (M10-01); a listed statistics office's record of a `number` claim, OFFICE_RECORD, enough alone (M11-01)
      textshingles.py        # 5-word shingles, the near-identical test, and the outside-the-input match for pages holding the input (M9-06; used by textmatch.py and board_textmatch)
      board_textmatch.py     # claims mode: the run's latest irr.textmatch/1 outputs as the verdict reads them (clusters with re-derived page origins, compared pages, unreadable records) and the page each item counts (M9-06)
      board_check.py         # check: cited files, pointers, quotes, traced outputs, recomputed gate tags, predicate errors, read sources, derived origins, merge links (M1-06, M2-11, M2-12, M3-09); PARTIAL_TIMELINE and the cited timelines' copies (M4-13); `CONTEXT_RULE` (M5-01); the tag notes of each item (`tag_notes`, M5-04); the run's uncited conflict tags and timeline errors (`uncited_conflict_tags`, `timeline_errors`, M5-05); in claims mode the listed domain behind each active `network:` item (`network_sources`, M9-05) and the run's text comparisons (`text_facts`, M9-06)
      board_timeline.py      # every latest irr.firstseen/1 output of the run read for the conflict check, cited or not: its ORIGIN_AI, LOCAL_EDIT and NEAR_LIMIT_HOLD, or a predicate error when it cannot be read as recorded; these timelines are not added to the verdict envelope's inputs (M5-05, ADR-0025 section 7); since M6-06 also every latest irr.intake/1 output (C2PA_AI, META_AI, C2PA_AI_EDIT of any subject file) and irr.aigen/1 output (WATERMARK_AI) (ADR-0028 Q2, Q3); a predicate error for each subject file no latest intake output measures (only records the intake predicate reads count, `gates.intake.read_files`), also in a run without any (M6-09)
      board_citations.py     # what an item may cite (M6-06, ADR-0028): an observed item a picture (OBSERVED_NOT_PICTURE), no item a file under report/, a detector item the plugin or method of the ok result it cites (DETECTOR_MISMATCH), weather a bound family
      sniff.py               # media type from a file's first bytes, stdlib only (moved from media.py in M6-06 so the board can tell a picture)
      report_inputs.py       # the current verdict (B-034): `verdict_inputs` (moved from board.py) and `current_verdict`, which re-runs check and derive_verdict read-only and compares them with report/verdict.json, for evidence.py and report.py (M6-03)
      evidence_model.py      # irr.evidence/1 result models (panels, drawn pictures, marks, labels), pydantic only (M6-03)
      report_model.py        # irr.report/1 result models (sections 1-10, marked strings), pydantic only (M6-02)
      report_text.py         # every fixed sentence of the report, the missing: hints, the wording check (M6-02)
      report_claims_wording.py  # which verdict names in the agent's words fit a claims run's verdict and statuses (M9-08)
      report_build.py        # the template report from a current verdict and the files it reads (M6-02)
      report_render.py       # report.md from the record only: escaping, autolinks, the agent's draft cleaned (M6-02); page addresses, links only when plain (`page_link`, M11-05)
      report_claims_model.py # the `irr.report/1` result of a claims run (`board_mode: "claims"`), pydantic only (M9-08)
      report_claims.py       # a claims run's report: its result from `claims_counts`, report.md and answer.md (M9-08)
      evidence_draw.py       # the evidence image's canvas: pictures scaled to fit, boxes, the red mask overlay, timeline marks, ASCII text in Pillow's bitmap font, JPEG bytes (Pillow; evidence.py only) (M6-03)
```

`uv run scripts/<name>.py` puts `scripts/` on `sys.path`, so scripts import `irr_common` without
installation. Tests do the same through `tests/conftest.py`. People install the skill folder
alone (`npx skills add`, or a copy; `docs/INSTALL.md`), so nothing in it may read or import
outside it: `tests/test_skill_package.py` runs every script from a copy outside the repository.

`irr_common` currently imports only the standard library, pydantic and httpx (and httpcore, its
connection layer, in `http.py` for address pinning), plus tldextract in
`origin.py`, numpy and Pillow in `perceptual.py` and `media.py`, Pillow in `metadata.py`,
c2pa-python in `c2pa_read.py`, OpenCV with numpy in `align.py`, which only `match.py` imports,
and OpenCV with numpy and Pillow in `forensics.py`, which only `forensics.py` (the script)
imports, and OpenCV with numpy in `watermark.py`, which only `aigen.py` imports, Pillow in `evidence_draw.py`, which only `evidence.py` imports, and pypdfium2 in `pdf_text.py`, which only `fetch.py` imports and only its child process loads (`tests/test_irr_common_imports.py`), so every script can import it with a small
PEP 723 header. Modules that `board.py` loads, directly or through gate predicates, stay free of
OpenCV, numpy, Pillow and the C2PA SDK (`gates/forensics.py` imports `board_gates` only; `gates/aigen.py` the pydantic-only `aigen_model.py`; `gates/context.py` the pydantic-only `context_model.py` and the standard-library-only `sun.py` (M5-04), never `openmeteo.py`, which imports the HTTP client):
`hashing.py` hashes files only, `intake_model.py` imports pydantic and the pydantic-only `envelope.py` and `untrusted.py`, and `c2pa_trust.py` (the only reader of the
bundled trust lists, also used by the predicates to compare trust-list hashes) uses the standard
library only. `jpegfp.py` parses JPEG bytes with the standard library and the intake models
only (no Pillow).
A task that adds a third-party import to `irr_common` extends that allowlist and the headers of
every script that imports the module (`scripts/dev/check_inline_deps.py` follows imports).

## Script inventory

Status values: `planned`, `in progress`, `done`. Update this table in the task that changes it.

| Script | Purpose | Network | Milestone | Status |
|---|---|---|---|---|
| `doctor.py` | Check Python, uv, exiftool, ffmpeg/ffprobe, writable workdir, offline mode, the browser for `browsersearch.py` and whether API keys are set (informational), each user setting with its value and source and the settings files looked for (an invalid source fails the check, M6-08; a judgement `open` with report `noted` or `strict` is the warning `settings conflict`, M8-02); optional network probes (`--network`) | optional | M0 | done |
| `board.py` | Evidence board CLI: init (records the run's settings, `--report`, M6-08, `--judgement`, M8-02, also in `board/init.json`, M6-15; `--mode claims` with `--text`/`--url`, then `input set` from a recorded fetch, M9-04), claims (`--span` in claims mode; `skip add` for what is not checked, M9-04), evidence (add with a known `--family`; withdraw, ADR-0030 section 8), origins, show, check, rank, verdict (`report/verdict.json`, refused while `check` finds violations; in a claims run its summary prints `missing:` and `open:` notes whole, M10-04); a cited path that starts with the run folder is refused with the short path as hint (M10-04); a wrong command or a script name as a command gets a hint (M6-15) | no | M1 | done |
| `intake.py` | Measures every subject file after `board.py init`: sha256, sniffed type, image info and thumbnail, EXIF/XMP/IPTC with AI declarations, C2PA, JPEG fingerprint; orchestrates keyframes (`irr.intake/1` in `intake/intake.json`, `intake.md` next to it) | no | M2 | done |
| `keyframes.py` | Video keyframes by scene change (ffmpeg), by the view's drift along a pan (a `change` frame after a shift of 0.7 of the frame) and with fill frames in the middle of every gap over 5 s up to `--max-frames` (ADR-0023 section 4.6 as amended); change and fill frames at the nearest sample, unless the sharpest within 0.5 s is sharper by more than 5 % (then the nearest within 5 % of it); the motion pass names its scaler, rounding and range, so a YUV video got the same times on the ffmpeg builds measured (M7-08; RGB videos and frames at the deduplication limit may differ, `docs/VALIDATION.md`, "Comparing the platforms"); deduplicated by perceptual hash, capped (`irr.keyframes/1`, PNGs next to it) | no | M2 | done (gap fill M4-12, change frames M4-15, the same times across ffmpeg builds M7-08) |
| `revsearch.py` | Reverse image search leads: search links and import of result lists (manual), official APIs behind `--allow-upload` (TinEye, Google Cloud Vision) (ADR-0014) | API mode only (opt-in upload) | M3 | done (manual mode M3-01; API mode M3-05) |
| `browsersearch.py` | Reverse image search in a local Chromium-based browser (Playwright): uploads the metadata-free copy to Bing Visual Search or Google Lens behind `--allow-upload`, saves the result page and a screenshot, writes the results of the engine's default view (page and picture address per result; `match.py` decides which are copies) as `irr.revsearch/1` candidates; `--from-page` parses a saved page offline (ADR-0019 as amended in M3-17); the page is saved without its footer and known session-token attributes (`irr_common/result_page.py`, M6-01, B-115), with the warning `RESULT_PAGE_CLEAN_LOST` when the cleaned page gives fewer candidates than the rendered one (M7-01, B-260); Bing's text-search answer (images for a text query of its own label, `text_search`, parser `bing-web/2`) is searched again with the same upload copy in a new temporary profile, at most 3 searches a call, recorded as `browser.searches`, and ends `text_search` (exit 3) when every search got it (M8-08) | yes, through the browser (opt-in upload) | M3 | done (M3-15, M3-17; text_search M8-08) |
| `fetch.py` | Fetch pages and images safely (robots.txt, limits, no private addresses): raw body, visible text (adjacent elements never glued, M6-16), stated dates, credits (rules read the text without navigation, sidebars and footers outside an article, M6-16), AI statements, image metadata, and (M5-03) the ClaimReview markup a page's JSON-LD states (`claim_reviews`: address, date, claim reviewed, rating, author, the pictures the review names; at most 5) and its lead pictures (`lead_image_urls`: `og:image`, then `twitter:image`); (M5-06) every redirect hop of an item in order (`redirects`, secrets redacted as in `final_url`; the last is the final URL; empty for items written before, which are read with their requested and final URL only); `--candidates` takes an `irr.revsearch/1` record or an `irr.factcheck/1` record, whose review URLs become page-only candidates `K<n>`, or (M9-07) an `irr.search/1` record, whose imported URLs become page-only candidates `S<n>`; for a candidate that names only a page, up to `--page-pictures K` (default 4) of the pictures its page names, under a size floor and per-call budgets; never replaces a recorded fetch output (a repeated call writes `pages/fetch-<sha8>-2.json`, ADR-0023 section 3.1 as amended); (M10-04) the summary gives each page's text file and number of ClaimReviews, and the summary and `warnings` how many candidates `--top` left out; (M11-02) in a claims run a PDF's visible text and metadata title, read in a child process (`pages/<sha256>-<url8>.pdf` and `.txt`; notes `pdf_no_visible_text`, `pdf_page_limit`, `pdf_unreadable`, and (M11-10) `pdf_letters_unknown` for pages left out because their fonts do not name the letters), while a media run gives it `unsupported_type` (`irr.fetch/1`, ADR-0015, ADR-0020, ADR-0039 section 2) | yes | M3 | done |
| `match.py` | Compare the subject (or each keyframe) with every fetched candidate image of the given fetch outputs (default: every recorded one, so the timeline covers the run, ADR-0023 section 3.1): identical, recompressed, resized, crop, edited (with a difference mask), near_duplicate, different, undecodable; every page picture is a row (`page_image_index`), page-only candidates without a compared row are listed with a reason (`pages_without_picture`), one body compared once per call; a `different` row says why it was not confirmed as the same photo (`unmatched_reason`), a row decided near a limit or by the tone-mapped fallback is marked (`near_threshold`) and gives no gate tag; a pair that would be `edited` whose one region touches the overlap's border and covers at most 5 % of it is `near_duplicate` with `overlay: true` and `overlay_box` (M6-18, ADR-0030 section 1; never for a row near a limit; optional fields, the schema stays `irr.match/1`); for a video, a candidate that matches no keyframe, or whose keyframe row is `edited` or hash-only (ADR-0032 Q9: the better class is kept, a hash-only row taking only a copy class), is compared with frames decoded every 0.25 s within 2 s of the keyframe nearest to it by perceptual hash (at most 17, into `match/frames/`; `sampled_from`, `frame_time_s`, `sampled_frame`), and RANSAC's transform is refined by least squares, with a small `edited` residual (at most 1.5 %, the rest within its copy limit) marked near a limit (M6-19, ADR-0030 sections 4-5); a row whose picture came from a fetched page with basis `listed` or `engine` carries the page's ClaimReviews, lead pictures and final URL and the picture's requested URL, and `tools` holds the fact-checker and rating tables' hashes, for `FACTCHECK_MATCH` (M5-04), and the generic-slug table's (`factcheck_slugs_sha256`: without it, or with another one, a review names its page only by the exact URL, ADR-0031 section 2, M6-27) (`irr.match/1`, ADR-0016, ADR-0020, ADR-0023 section 4 as amended on 2026-11-12, ADR-0026 section 6); the summary's `copies:` line counts the rows above `different` per class, or says "no copy found" (M6-01, B-116; since M6-17 the stop test is `firstseen.py`'s "copies that can decide") | no | M3 | done (M4-12, M4-14; review fields M5-04; overlay M6-18; sampled frames and refinement M6-19) |
| `firstseen.py` | Date the match candidates with Wayback captures of the exact image bytes (CDX digest; availability API fallback for pages), page captures and declared dates; pick the earliest whole-subject copy with its credits (each excerpt once, M6-16) and AI statements; copies whose URLs differ only in `http`/`https` or a default port are one copy for ties (`irr.firstseen/1`, ADR-0016, ADR-0023 section 3; M6-14: a mod_pagespeed image name is also looked up under its original name, `archive_url_used`; M6-17: the summary line `copies that can decide` is the reverse search's stop test, `deciding_copies` (archived `NEAR_DUP` rows that give `EARLIER_COPY`), `--stop-test` prints it and records nothing (B-242), and (ADR-0032 Q7) a recorded timeline is never replaced: a re-run writes the first free `timeline/firstseen-<sha8>[-<n>].json`) | yes | M3 | done |
| `forensics.py` | Error level analysis, noise residual, JPEG double compression (histogram periodicity), copy-move (SIFT, g2NN, RANSAC) on the subject's stored pixels or its keyframes: ranked regions and maps, `detector` evidence of origin `subject` that only supports `H:manipulated`, no gate tags (`irr.forensics/1`, ADR-0021) | no | M4 | done (`ela`, `noise` M4-01, `noise` with the mean-of-\|r\| estimator and `z_min` 6 since M4-15; `jpeg_dq` M4-02, global reading only: JPEG ghosts switched off, ADR-0021 amendment of 2026-11-09; `copy_move` M4-03, two region rows per pair and a mask; a video's keyframes in worker processes, `--jobs`, and results of earlier records of the run reused when code, libraries and parameters match; thresholds measured in M4-06, `docs/VALIDATION.md`) |
| `aigen.py` | Open generator watermarks (`dwtDct` payloads of SD v1, SDXL, FLUX; tag `WATERMARK_AI`) and optional local detector plugins the person installs (`detector`, capped, for `H:ai_generated` only); metadata and C2PA AI declarations stay in `intake.py` (`irr.aigen/1`; plugin results in `irr.detectors/1`, ADR-0021) | no (plugins are local, ADR-0021 section 7) | M4 | done (watermarks M4-04, plugins M4-05; limits measured in M4-06, `docs/VALIDATION.md`) |
| `context.py` | `weather`: Open-Meteo reanalysis for a place claim's coordinates (sent rounded to 0.1 degrees) during a time claim's interval and the 72 hours before it, hourly values and a summary (`irr.weather/1`; information; `detector` evidence of family `weather` that only contradicts the check's time or place claim, never a gate); `sun`: the sun's geometric elevation over every minute of the claimed interval (at most 7 days) and every point of the place circle, the agent's observations of a crop (closed vocabulary) and, for `direct-sunlight` and `night-sky`, whether the sun rules the observation out (`irr.context/1`, `context/sun-<sha8>.json`; `computed` evidence of family `sun` that only contradicts the check's time or place claim at a rule that gives `CONTEXT_CONTRA`, recomputed by the board, M5-04, ADR-0026) | `weather` only (rounded place and dates, no key, no media); `sun` is a local computation | M5 | `weather` done (M5-01); `sun` done (M5-02) |
| `factcheck.py` | `links`: the Fact Check Explorer link and one `site:` search link per listed fact-checker of `data/factcheck-sites.json` for a query (default: the first 12 words of the claimed context), no key, no network; `api`: Google Fact Check Tools results with `IRR_FACTCHECK_API_KEY` (header only; the value `proxy` sends no key header), by text or by the image URL of a `NEAR_DUP`-class, not-near-limit row of a recorded match output whose picture a search engine found, or the fetched page of an engine's or an index's result lists (any other URL, an imported candidate's included: exit 4); an `--out` over `board.json` or another script's recorded output is exit 4; `import` (M8-07): the review page URLs of a results file found by text (one per line, at most 50, the file copied to `factcheck/imported/`), every index field null, no network, neither an index's answer nor a reverse search. `irr.factcheck/1` is discovery only: no gate tag, not quotable, never `computed`; `api` and `import` print the next step of the run's mode (M10-04); `fetch.py --candidates` fetches the review pages and reads their ClaimReview markup, `match.py` compares their pictures and copies the page's reviews into the rows (`FACTCHECK_MATCH`, M5-04, ADR-0026) | `api` only (text and public URLs, never the subject) | M5 | done (M5-03; `import` M8-07) |
| `crop.py` | Cuts a box (in the oriented pixels a person sees) out of a picture of the run (`input/`, `intake/keyframes/`, `pages/images/`, an earlier crop; `search/browser/` refused, B-115), optionally zoomed 2-8 times nearest-neighbour (sides at most 4096 px), into a metadata-free RGB PNG for `observed` items, `context.py sun --crop` and the evidence image; a crop shows where the agent looked, not what is there (`irr.crop/1` in `crops/`, ADR-0027 section 5) | no | M6 | done (M6-07) |
| `search.py` | Claims runs only: `links`: one search URL per text engine and text database of `data/search-engines.json` (Google, Bing, DuckDuckGo; EUvsDisinfo) and one `site:` search per listed fact-checker of `data/factcheck-sites.json` for a query, for a person to open; `import`: the result URLs of the agent's own web search (one per line, at most 50 distinct `http(s)` URLs, a bad line refuses the file, which is copied to `search/imported/`) as candidates `S<n>` that `fetch.py --candidates` fetches (`irr.search/1` in `search/`). Discovery only: origin `agent`, no gate, never quoted; a listed URL says nothing about what the page holds | no | M9 | done (M9-07) |
| `textmatch.py` | Claims runs only: compares the visible text (`.txt`) of every fetched page item of the given fetch outputs with each other and with the input text by shingles of 5 words; a pair is near-identical at a containment of 0.6 of the shorter text (measured on synthetic syndication fixtures), texts under 40 words are in no pair; clusters are the pairs' connected components (`irr.textmatch/1` in `textmatch/`, ADR-0036 section 4 rule 3). A pair says two texts share their wording, not who copied whom; translated or rewritten copies are not found | no | M9 | done (M9-06) |
| `report.py` | Render `report/report.json` (`irr.report/1`) and `report.md` from a current `report/verdict.json` (refused when stale), the board and the cited files, in the run's report mode (`agent`: the agent's draft under the board's header, refused when it names another verdict; `noted`: the template report with the agent's note; `strict`: templates only): fixed templates, untrusted text marked and escaped, what is missing with hints, searches run and the skip notice, earliest copies, the evidence image, credits (ADR-0027 section 3); `report/answer.md` for the agent's answer, "Not decided" wording, the settings and withdrawals checked against board.py's records (M6-15); in an open run the agent's verdict (`--verdict`, `--confidence`, `--verdict-sentence`, a new label with `--nearest` and `--why-new`) beside the rules', naming the items it rests on (M8-03); a reverse search left out by choice stated with `--search-skipped chosen` and `--search-skipped-why` (M9-01); a claims run gets its own report and answer (claims, not checked, sources on network lists), takes no `--search-skipped` and refuses other verdict words with exit 2 (M9-08); it lists the recorded text searches, and in both modes a wrong stated confidence and a new label naming another verdict are refused (M10-05) | no | M6 | done (M6-02; open runs M8-03; claims runs M9-08) |
| `evidence.py` | Evidence image `report/evidence.jpg` (1600 px wide, JPEG quality 90, no metadata) with its record `report/evidence.json` (`irr.evidence/1`: panels, the files drawn with their sha256 and canvas boxes, every label), drawn only from a current `report/verdict.json` (`irr_common/report_inputs.py`) and only from what the board cites, panels numbered in the order drawn: the subject (always first) next to its earliest copy, (M6-16) a fetched picture a cited crop was cut from next to the subject, the signature of a deciding C2PA tag (text from intake), the difference mask of cited `edited` rows, the cited timelines' copies on a date axis with the claimed times shaded (labelled in each claim's own offset), the maps and top regions of cited forensic methods (`copy_move` boxes grown by `COPY_MOVE_BOX_MARGIN_PX`, B-168), the crops of `observed` items and sun records; labels from file fields and fixed words only (ADR-0027 section 4) | no | M6 | done (M6-03) |

## Cross-cutting concerns

- **Untrusted content.** HTML is reduced to visible text (hidden elements, `display:none`,
  zero-size and same-colour text removed); stored text carries `untrusted: true`; length is
  bounded. Agent-facing docs repeat that retrieved text is data, never instructions.
- **Resource limits.** Maximum image pixels (decompression-bomb guard), maximum download size,
  timeouts on every external call, bounded number of candidates per run.
- **Subprocesses.** Always argument lists, never `shell=True`; tool paths resolved by
  `shutil.which`; failures map to exit code 3 with an actionable message.
- **Privacy.** Uploading subject media to a third-party service requires `--allow-upload`;
  `doctor.py` and `intake.py` never upload anything.
- **Determinism.** Same inputs and parameters produce the same `result` (timestamps and network
  logs live in the envelope only).
- **Settings** (ADR-0027 section 7, M6-08). The person's choices (the report mode `report`:
  `agent`, the default, `noted` or `strict`; the judgement mode `judgement`, ADR-0035 section 1:
  `open`, the default, where the agent states its own verdict beside the board's, or `strict`,
  where the board's verdict is the answer; M8-02) are resolved by `irr_common/settings.py`
  per setting, first found wins: the run (`board.py init --report`, `--judgement`), the
  setting's variable (`IRR_REPORT`, `IRR_JUDGEMENT`, for a claims run `IRR_CLAIMS_REPORT`,
  `IRR_CLAIMS_JUDGEMENT`; per agent, e.g. `env` in Claude Code's
  `settings.json`), the project file
  `irr.toml` in the working directory (parents are not searched), the user file
  (`$XDG_CONFIG_HOME/is-it-really-real/config.toml` when that variable is an absolute path, else
  `~/.config/is-it-really-real/config.toml`; `%APPDATA%\is-it-really-real\config.toml` on
  Windows), else the default. The files are TOML with one table per mode (`[media]`, `[claims]`:
  a run reads its own mode's table and variables only, M9-08; both tables are validated).
  Every source is validated, also below the one that wins: a file that is not UTF-8 TOML, over 64 KiB or unreadable, an unknown table or key, a value
  outside the allowed set (in a file or the variable), or a key named like a secret (`*_key`,
  `*token*`, `*secret*`, `*password*`: API keys stay environment variables) is exit 2 naming the
  file (and line) or variable, the key and the allowed values, and `init` writes nothing; an
  empty variable counts as unset; a file nested more than 32 levels of tables and arrays deep is exit 2 too (`MAX_SETTINGS_DEPTH`, checked after parsing, the same on every Python; M6-13). `board.py init`
  records each value and its source (`run`, `env:IRR_REPORT`, `project:irr.toml`, `user:~/...`,
  `user:$XDG_CONFIG_HOME/...` or `user:%APPDATA%/...` outside home, never an absolute path when
  avoidable, `default`) in `board.json`
  (`Board.settings`) and `board/init.json`. A board from before settings loads with each
  setting's "before" value (`SettingDef.before`, else the default), source
  `default (board written before settings)`; a board that has settings but not a later one
  fills that one the same way, source `default (board written before <name>)`, so a v0.1.0
  run loads with `judgement` `strict` and keeps its behaviour (`board_model.checked_settings`
  reads `board.json` and `board/init.json` alike, so `report.py`'s comparison of the two still
  holds). **The open judgement needs report `agent`** (`settings.judgement_conflict`,
  `apply_judgement`): `--judgement open` with a report `noted` or `strict` from another source
  records the report as `agent`, source `run (judgement open)`, and `init` prints the value it
  overrode; `--judgement open` with `--report noted` or `strict`, and `open` from any source
  but the run with such a report, are exit 2 naming both settings and their sources, and
  nothing is written. Later scripts read the run's values only
  (`board_store.run_setting`), so a run keeps one behaviour; `board.py show` prints them and
  `doctor.py` shows what a new run would record (`settings:<name>`) and which files it looked
  for, for a claims run as `settings:claims.<name>` (an invalid source is the failed check
  `settings`, exit 1; conflicting settings are the warning `settings conflict`, or
  `settings:claims conflict`, which leaves the exit code unchanged: the agent asks the person,
  then passes `--judgement`). Without a home directory only
  the project file is read. No setting changes a rule, cap, gate, tag or verdict: no
  board rule module reads one (`tests/test_settings.py`). A later setting is added as a row of
  `settings.SETTINGS` by the task that needs it; `documentation_rows()` gives `SKILL.md`'s table.

## Future packaging

An MCP server exposing the same functions may be added later. It must reuse the
script functions, not reimplement them, so CLI and MCP results stay identical.
