# Plan

Single source of progress. Tick a task only when its spec says `Status: done`.

- Tags: `[ARCH]` = the maintainer approves the deliverable; `[MAINTAINER]` = the maintainer
  performs it (runbook in `docs/dev/validation/`). Untagged tasks are implemented and merged by
  Claude per `docs/dev/WORKFLOW.md`.
- Specs: `docs/dev/tasks/<ID>-<slug>.md`. Specs marked `Status: outline` are expanded by the
  milestone's `-00` task before implementation. Dependencies are listed in each spec under
  "Depends on".
- Every milestone ends with `Mx-99 Close milestone` (`/close-milestone`): decisions and follow-ups
  are harvested into durable docs and the backlog below, then the milestone's specs and runbooks
  are deleted (`docs/dev/WORKFLOW.md`, "Document lifecycle").

## M0 Foundation - done 2026-10-26

Shared library `irr_common` (envelope, run directory, hashing, CLI helpers, cached HTTP client
with offline replay), synthetic media fixtures, `doctor.py`, the inline-dependency check, and
native Windows support ([ADR 0006](../decisions/0006-windows-runtime-support.md)). Rules and
layout: `docs/ARCHITECTURE.md`, `docs/SCRIPT-CONTRACT.md`, `docs/TESTING.md`; validation:
`docs/VALIDATION.md`.
Task specs and runbooks: `git show 9d5783a:docs/dev/tasks/` and
`git show 9d5783a:docs/dev/validation/` (archived at milestone close).

- [x] M0-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M1 Evidence board

- [x] M1-01 Board data model, persistence, claims
- [x] M1-02 Evidence intake: kinds, caps, file hashing, pointers, quote verification
- [x] M1-03 Gate predicate registry
- [x] M1-04 Origins, independence and scoring
- [x] M1-05 Status and verdict derivation
- [x] M1-06 `board.py` check, rank and verdict commands
- [x] M1-07 Invariant and adversarial test suite
- [x] M1-08 [ARCH] Board walkthrough for maintainer sign-off
- [ ] M1-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M2 Intake

- [ ] M2-00 [ARCH] Expand M2 specs (metadata fields, C2PA handling, gate predicates; bring exiftool/ffmpeg back into CI for the Linux and Windows jobs, see ADR-0005 and ADR-0006)
- [ ] M2-01 Hashes and thumbnails (sha256, pHash, dHash)
- [ ] M2-02 Metadata extraction (EXIF/XMP/IPTC via exiftool, Pillow fallback)
- [ ] M2-03 C2PA manifest reading and validation
- [ ] M2-04 JPEG fingerprint (quantisation tables, estimated quality, recompression hints)
- [ ] M2-05 `keyframes.py` for video
- [ ] M2-06 `intake.py` orchestrator (`intake.json` + `intake.md`)
- [ ] M2-07 Gate predicates `C2PA_CAPTURE`, `C2PA_AI`, `META_AI`
- [ ] M2-08 [MAINTAINER] Validate intake on real photos, AI images and a video
- [ ] M2-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M3 Provenance

- [ ] M3-00 [ARCH] Expand M3 specs (engine strategy, upload policy, match thresholds, timeline rules)
- [ ] M3-01 `revsearch.py` manual mode (search links, result import)
- [ ] M3-02 `fetch.py` safe page fetching, visible-text extraction, date extraction
- [ ] M3-03 `match.py` candidate ranking, classification, diff masks
- [ ] M3-04 `firstseen.py` timeline from page metadata and web archive captures
- [ ] M3-05 `revsearch.py` browser mode and optional API mode
- [ ] M3-06 Gate predicates `NEAR_DUP`, `LOCAL_EDIT`, `EARLIER_COPY`, `ORIGIN_TRACED`, `ORIGIN_AI`
- [ ] M3-07 First offline regression case (out of context) in `cases/`
- [ ] M3-08 [MAINTAINER] Live validation on published out-of-context cases
- [ ] M3-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M4 Forensics and AI-generation signals

- [ ] M4-00 [ARCH] Expand M4 specs (methods, families, calibration plan)
- [ ] M4-01 `forensics.py`: error level analysis and noise residual
- [ ] M4-02 JPEG double-compression analysis
- [ ] M4-03 Copy-move detection
- [ ] M4-04 `aigen.py`: metadata and provenance-based AI signals
- [ ] M4-05 Optional detector plugin interface (capped, off by default)
- [ ] M4-06 [MAINTAINER] Measure false-positive rates on a mixed real/AI set
- [ ] M4-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M5 Context and existing fact-checks

- [ ] M5-00 [ARCH] Expand M5 specs
- [ ] M5-01 `context.py` historical weather check
- [ ] M5-02 `context.py` sun-position check
- [ ] M5-03 `factcheck.py` (Fact Check Tools API, fact-checker search links)
- [ ] M5-04 Gate predicates `CONTEXT_CONTRA`, `FACTCHECK_MATCH`
- [ ] M5-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M6 Agent integration

- [ ] M6-00 [ARCH] Expand M6 specs (SKILL.md structure, report format)
- [ ] M6-01 `SKILL.md` media procedure and references
- [ ] M6-02 `report.py` (report.md, report.json from the board)
- [ ] M6-03 `evidence.py` evidence image
- [ ] M6-04 Dogfooding setup and three recorded end-to-end runs
- [ ] M6-05 [MAINTAINER] Real end-to-end runs on fresh items; collect failures
- [ ] M6-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M7 Launch

- [ ] M7-00 [ARCH] Expand M7 specs (benchmark design, release checklist)
- [ ] M7-01 Benchmark set from published fact-checks + scorer
- [ ] M7-02 README with demo, case studies, limitations
- [ ] M7-03 Installation via `npx skills add` and multi-agent compatibility check
- [ ] M7-99 Close milestone (harvest decisions and follow-ups, archive specs)
- [ ] M7-04 [MAINTAINER] Audit the full history, make the repository public, release v0.1.0 (runs after M7-99, on a clean tree)

## M8 Claims mode (text fact-checking)

- [ ] M8-00 [ARCH] Design claims mode from `docs/research/verification-landscape.md`

## M9 Optional MCP server

- [ ] M9-00 [ARCH] Decide whether to add an MCP interface over the same functions

## Backlog

Open follow-ups moved here at milestone close (and decisions taken between tasks). One line
each, with the task or milestone they must be done by; milestone kickoff tasks (`-00`) read
the items targeted at their milestone.

Format: `- [ ] B-<NNN> (<origin task>) <description> - by: <milestone, task ID, or "any">`

- [x] B-001 (M0-03) Refuse `--out` paths under the run's `input/` (new files can still be written there) - by: M1-06 (done in M1-06: `RunDir.output_path`)
- [x] B-002 (M0-03) Reconcile `docs/SCRIPT-CONTRACT.md` section 3 (`--run DIR` "created if missing") with `RunDir.open` (requires an existing run) - by: M1-06 (done in M1-06: only `board.py init` creates a run)
- [ ] B-003 (M0-03) `envelope.load_json` (was `_load_json`): add a size limit and map `RecursionError` (deeply nested JSON) to exit 2 - by: any
- [ ] B-004 (M0-04) `irr_common.http`: pin the checked address for the connection (DNS rebinding) before fetching URLs from untrusted pages at scale - by: M3-02
- [ ] B-005 (M0-04) `irr_common.http`: add an overall per-call deadline (`timeout_s` is per operation; `getaddrinfo` has none) if M3 fetching needs it - by: M3-00
- [ ] B-006 (M0-04) `irr_common.http`: refuse non-identity `content-encoding` or decode `iter_raw()` with a bound, so a compressed body cannot overshoot `max_bytes` - by: M3-02
- [ ] B-007 (M0-04) Extend `SECRET_PARAMS` (and header redaction) for each data source's key names, starting with the Fact Check Tools API key - by: M5-00
- [ ] B-008 (M0-06) `doctor.py`: probe answers refused by policy (oversized body, refused redirect) show as "unreachable"; reword as "answered, refused by policy" - by: any
- [ ] B-009 (M0-06) Design `firstseen.py` to prefer `archive.org` endpoints and treat `web.archive.org` as possibly unavailable (it resets cloud connections); live Wayback checks run locally - by: M3-00
- [ ] B-010 (M0-07) `check_inline_deps.py`: recognise namespace packages in the scripts directory if one is ever added - by: any
- [ ] B-011 (M0-09) Bump `actions/checkout` and `astral-sh/setup-uv` in both workflows off Node.js 20 when new major versions are adopted - by: M2-00
- [ ] B-012 (M0-09) Confirm the `doctor.py` winget install hints on a real Windows machine in the first Windows runbook - by: M2-08
- [ ] B-013 (M1-02) [ARCH] Derive the origin of evidence citing a fetched file from the URL its envelope records (final URL after redirects, `domain:<registrable domain>` only, no alias list); an agent-typed origin must match it, so one source cannot be spelled as two. Per-account splits only by a rule checked against the file. Turn `test_platform_and_service_aliases_have_one_key` into a passing test; reconsider docs/dev/IDEAS.md I-001 - by: M3-00
- [ ] B-014 (M1-03) [ARCH, direction approved 2026-10-26] Tie script outputs to script runs before the first production predicate: `write_envelope` records `(path, sha256, schema, tool)` in `<run>/.irr/outputs.jsonl`; `computed` intake and gate evaluation require a matching entry, and the output must trace to a subject file (its `inputs`, directly or through the outputs it read); `check` reports a violation otherwise. Write the ADR, stating that this catches accidental and injected forgery, not a determined agent. Each milestone's `-00` decides per output whether `verdict` re-runs offline deterministic outputs (`intake`, `match`, `forensics`) and compares results - by: M2-00
- [ ] B-015 (M1-03) `ORIGIN_AI` needs a second item (read evidence citing the earliest copy's page text), which a single-item predicate cannot see (ADR-0007): put the page's extracted text into the `firstseen` output so the predicate checks it, or define `ORIGIN_AI` as a section-8 rule - by: M3-00
- [ ] B-016 (M1-03) Limit tag-bearing pointers to `/result/...` (a pointer may aim at `/params` or `""`, the whole envelope), or have every real predicate validate `target_object`; decide with the first predicate - by: M2-00
- [ ] B-017 (ADR-0008) `SKILL.md` tells the agent to turn the claimed context into time, place and event claims before asking for a verdict (without one, `AUTHENTIC` is impossible), and that an item of strength 1 is neither a gate nor an independent origin - by: M6-01
- [ ] B-018 (ADR-0008) [ARCH] The conflict check (8.1 step 1) sees only `computed`/`read` items, so the agent-chosen kind decides whether a signed capture and AI metadata conflict (capture cited as `observed` → `AI_GENERATED`; `META_AI` cited as `detector` → `AUTHENTIC`). Decide whether conflict tags count on items of every kind (a conflict only stops a verdict). Strict xfail `test_signed_capture_and_ai_metadata_stop_the_verdict_whatever_kind_cites_them` - by: M2-00
- [ ] B-019 (ADR-0008) [ARCH] "Strength above 1" has no margin: `nextafter(1, 2)` adds 2e-16 yet makes an item a gate, an origin and a corroboration. Decide on a floor or the Q3 alternative "gate items alone reach T" with real data. Strict xfail `test_strength_just_above_one_adds_no_weight_and_decides_nothing` - by: M6-05
- [ ] B-020 (M1-06) [ARCH, direction approved 2026-10-27: option 2C] A gate predicate that fails on a cited document drops all its tags (`PREDICATE_ERROR`, a warning), so a lost `ORIGIN_AI`/`META_AI`/`LOCAL_EDIT`/`EARLIER_COPY` can let a stronger verdict through (e.g. `AUTHENTIC` instead of a `CONFLICT`). Rule: while any cited document has a predicate error, the verdict is `UNVERIFIED` with a note naming the items whose tags are unknown; `check` still exits 0. Write the ADR, change EVIDENCE-RULES 8.3, carry the errors from `check_board` into `derive_verdict`, add a test - by: M2-00

Parked options with no deadline (ideas that may never be built) are in `docs/dev/IDEAS.md`.
