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

## M1 Evidence board - done 2026-10-27

`board.py` and `irr_common/board*`: claims, evidence intake with file hashing, pointers and
quote checks, gate predicate registry, canonical origins and scoring, verdict derivation, and
`check`/`rank`/`verdict` (`report/verdict.json`), held by property tests for every invariant
and adversarial audits. Rules: `docs/EVIDENCE-RULES.md` (ADR-0007 to ADR-0009); worked cases
and the maintainer's rule decisions: `docs/BOARD-WALKTHROUGH.md`; layout: `docs/ARCHITECTURE.md`.
Task specs and runbooks: `git show f848765:docs/dev/tasks/` and
`git show f848765:docs/dev/validation/` (archived at milestone close).

- [x] M1-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M2 Intake

Specs and decisions: `docs/dev/tasks/M2-00-expand-m2-specs.md`; ADR-0010 to ADR-0013. Tasks are
listed in the order they run (IDs stay stable).

- [x] M2-00 [ARCH] Expand M2 specs (metadata fields, C2PA handling, gate predicates; bring exiftool/ffmpeg back into CI for the Linux and Windows jobs, see ADR-0005 and ADR-0006)
- [x] M2-09 exiftool and ffmpeg in the Linux and Windows CI jobs (ADR-0010)
- [x] M2-10 Output ledger, recording side (`RunDir.write_output`, ADR-0011)
- [x] M2-01 Hashes and thumbnails (sha256, pHash, dHash)
- [x] M2-02 Metadata extraction (EXIF/XMP/IPTC via exiftool, Pillow fallback)
- [x] M2-03 C2PA manifest reading and validation
- [x] M2-04 JPEG fingerprint (quantisation tables, estimated quality, recompression hints)
- [x] M2-05 `keyframes.py` for video
- [x] M2-06 `intake.py` orchestrator (`intake.json` + `intake.md`)
- [x] M2-11 Board accepts only traced outputs; one group per output; families and origins declared per schema (ADR-0011)
- [x] M2-12 Board rules for the first predicates: predicate errors, conflict scope, META_AI corroboration, pointers (ADR-0012, ADR-0013)
- [x] M2-07 Gate predicates `C2PA_CAPTURE`, `C2PA_AI`, `META_AI`
- [x] M2-08 [MAINTAINER] Validate intake on real photos, AI images and a video
- [ ] M2-13 C2PA summaries of real files: accept capitalised action names, stop counting manifest-less ingredients as refused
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
- [ ] B-003 (M0-03) `envelope.load_json` (was `_load_json`): add a size limit (recursion and digit-limit errors exit 2 since M1-01) - by: any
- [ ] B-004 (M0-04) `irr_common.http`: pin the checked address for the connection (DNS rebinding) before fetching URLs from untrusted pages at scale - by: M3-02
- [ ] B-005 (M0-04) `irr_common.http`: add an overall per-call deadline (`timeout_s` is per operation; `getaddrinfo` has none) if M3 fetching needs it - by: M3-00
- [ ] B-006 (M0-04) `irr_common.http`: refuse non-identity `content-encoding` or decode `iter_raw()` with a bound, so a compressed body cannot overshoot `max_bytes` - by: M3-02
- [ ] B-007 (M0-04) Extend `SECRET_PARAMS` (and header redaction) for each data source's key names, starting with the Fact Check Tools API key - by: M5-00
- [ ] B-008 (M0-06) `doctor.py`: probe answers refused by policy (oversized body, refused redirect) show as "unreachable"; reword as "answered, refused by policy" - by: any
- [ ] B-009 (M0-06) Design `firstseen.py` to prefer `archive.org` endpoints and treat `web.archive.org` as possibly unavailable (it resets cloud connections); live Wayback checks run locally - by: M3-00
- [ ] B-010 (M0-07) `check_inline_deps.py`: recognise namespace packages in the scripts directory if one is ever added - by: any
- [x] B-011 (M0-09) Bump `actions/checkout` and `astral-sh/setup-uv` in both workflows off Node.js 20 when new major versions are adopted - by: M2-00 (placed in M2-09)
- [x] B-012 (M0-09) Confirm the `doctor.py` winget install hints on a real Windows machine in the first Windows runbook - by: M2-08 (done in M2-08)
- [ ] B-013 (M1-02) [ARCH] Derive the origin of evidence citing a fetched file from the URL its envelope records (final URL after redirects, `domain:<registrable domain>` only, no alias list); an agent-typed origin must match it, so one source cannot be spelled as two. Per-account splits only by a rule checked against the file. Turn `test_platform_and_service_aliases_have_one_key` into a passing test; reconsider docs/dev/IDEAS.md I-001 - by: M3-00
- [x] B-014 (M1-03) [ARCH, direction approved 2026-10-26] Tie script outputs to script runs before the first production predicate: `write_envelope` records `(path, sha256, schema, tool)` in `<run>/.irr/outputs.jsonl`; `computed` intake and gate evaluation require a matching entry, and the output must trace to a subject file (its `inputs`, directly or through the outputs it read); `check` reports a violation otherwise. Write the ADR, stating that this catches accidental and injected forgery, not a determined agent. Each milestone's `-00` decides per output whether `verdict` re-runs offline deterministic outputs (`intake`, `match`, `forensics`) and compares results - by: M2-00 (placed in M2-10, M2-11 (ADR-0011))
- [ ] B-015 (M1-03) `ORIGIN_AI` needs a second item (read evidence citing the earliest copy's page text), which a single-item predicate cannot see (ADR-0007): put the page's extracted text into the `firstseen` output so the predicate checks it, or define `ORIGIN_AI` as a section-8 rule - by: M3-00
- [x] B-016 (M1-03) Limit tag-bearing pointers to `/result/...` (a pointer may aim at `/params` or `""`, the whole envelope), or have every real predicate validate `target_object`; decide with the first predicate - by: M2-00 (placed in M2-12, M2-07 (ADR-0013))
- [ ] B-017 (ADR-0008) `SKILL.md` tells the agent to turn the claimed context into time, place and event claims before asking for a verdict (without one, `AUTHENTIC` is impossible), and that an item of strength 1 is neither a gate nor an independent origin - by: M6-01
- [x] B-018 (ADR-0008) [ARCH] The conflict check (8.1 step 1) sees only `computed`/`read` items, so the agent-chosen kind decides whether a signed capture and AI metadata conflict (capture cited as `observed` → `AI_GENERATED`; `META_AI` cited as `detector` → `AUTHENTIC`). Decide whether conflict tags count on items of every kind (a conflict only stops a verdict). Strict xfail `test_signed_capture_and_ai_metadata_stop_the_verdict_whatever_kind_cites_them` - by: M2-00 (placed in M2-12 (ADR-0013))
- [ ] B-019 (ADR-0008) [ARCH] "Strength above 1" has no margin: `nextafter(1, 2)` adds 2e-16 yet makes an item a gate, an origin and a corroboration. Decide on a floor or the Q3 alternative "gate items alone reach T" with real data. Strict xfail `test_strength_just_above_one_adds_no_weight_and_decides_nothing` - by: M6-05
- [x] B-020 (M1-06) [ARCH, direction approved 2026-10-27: option 2C] A gate predicate that fails on a cited document drops all its tags (`PREDICATE_ERROR`, a warning), so a lost `ORIGIN_AI`/`META_AI`/`LOCAL_EDIT`/`EARLIER_COPY` can let a stronger verdict through (e.g. `AUTHENTIC` instead of a `CONFLICT`). Rule: while any cited document has a predicate error, the verdict is `UNVERIFIED` with a note naming the items whose tags are unknown; `check` still exits 0. Write the ADR, change EVIDENCE-RULES 8.3, carry the errors from `check_board` into `derive_verdict`, add a test - by: M2-00 (placed in M2-12 (ADR-0012))
- [ ] B-021 (M1-01) `save_board` checks the revision and writes without a lock, so two writers that read the same revision can both pass (last one wins); add an exclusive lock file if concurrent agents on one run become realistic - by: any
- [x] B-022 (M1-01) `board.py init` requires an empty run directory; if `intake.py` creates the run before the board, `init` must accept a run that has intake outputs but no board - by: M2-00 (placed in M2-06: `init` first, intake second, `init` unchanged)
- [ ] B-023 (M1-01) Claim text and `PlaceValue.name` accept control and format characters (`show` strips them on output); `report.py` must strip them too, or intake rejects Unicode Cc - by: M6-02
- [x] B-024 (M1-02, M1-04) Check the family of `computed` items against the cited output (families declared per schema, or derived from the envelope), so one output cannot count once per invented family; turn strict xfail `test_invented_families_do_not_multiply_one_computed_output` into a passing test - by: M2-00 (placed in M2-11 (ADR-0011))
- [ ] B-025 (M1-02) `Evidence.quote` is external text stored as a plain string; mark it untrusted in report outputs - by: M6-02
- [ ] B-026 (M1-02) `observed` evidence may cite any file; require an image (crop or zoom) - by: M6-00
- [ ] B-027 (M1-02) `read` evidence may cite a `.txt` the agent wrote itself; record fetch provenance so read files trace to a fetch (with B-013, B-014) - by: M3-02
- [ ] B-028 (M1-02) Junctions inside the run are not detected on Python 3.11 on Windows (`os.path.isjunction` is 3.12+); junctions leading out are still refused - by: any
- [ ] B-029 (M1-04) [ARCH] A merge's cited file is checked for existence, place and hash only, never content: an agent can merge two independent contradicting origins citing any file and so weaken a contradiction. Decide whether merges need a content rule (e.g. the file was fetched from one of the two origins, once B-013 records URLs) - by: M3-00
- [ ] B-030 (M1-04) Origins of `observed`/`inferred` items are agent-typed: the same weak evidence under invented origins forms several groups (bounded by the kind caps); cover with B-013 - by: M3-00
- [ ] B-031 (M1-04) `FAMILY_RE` could refuse kind names (`read`, `observed`, `inferred`) as families; today such a family joins that kind's group, which can only undercount - by: any
- [ ] B-032 (M1-04) `check` could report self-merges and duplicate merges in a hand-edited `board.json` (intake refuses them; scoring handles them harmlessly) - by: any
- [x] B-033 (M1-05) The `C2PA_CAPTURE` predicate must check the manifest's capture time or place against the claim's value, since 8.2 lets that tag alone make a time or place claim `SUPPORTED` - by: M2-00 (placed in M2-07 (ADR-0013))
- [ ] B-034 (M1-06) `report.py` must not render a `report/verdict.json` whose `inputs` hashes no longer match the run (a refused `verdict` leaves an older one in place), or must run `verdict` itself - by: M6-02
- [x] B-035 (M1-06) `GATES_CHANGED` fires on every existing board when predicates change between skill versions (remedy: a new run); document it or add a re-tag command with the first production predicates - by: M2-00 (placed in M2-12 (ADR-0013))
- [x] B-036 (M1-06) B-014 must exclude the board's own outputs (`irr.board/1`, `irr.verdict/1`, `irr.check/1`, `irr.rank/1`) as `computed` sources; today a `computed` item may cite an earlier `report/verdict.json` - by: M2-00 (placed in M2-10, M2-11 (ADR-0011))
- [ ] B-037 (M1-07) [ARCH] A `C2PA_AI` or `META_AI` gate item below T together with `ORIGIN_TRACED` gives `AUTHENTIC` with no conflict note or secondary finding (8.1 step 1 sets only `C2PA_CAPTURE` against the AI tags); decide whether AI tags conflict with `ORIGIN_TRACED` or at least yield a note - by: M3-00
- [x] B-038 (M1-07) [ARCH] `META_AI` is corroborated by its own file: a `read` item quoting the same intake output from the same origin is another group (label `read`); decide whether corroboration needs another cited file or origin - by: M2-00 (placed in M2-12 (ADR-0013))
- [ ] B-039 (M1-07) [ARCH] Forensic families (`ela`, `noise`, `jpeg-dq`, `copy-move`) can be filed as `computed` (cap 20, outside the detector cap); only `ai-detector:*` is forced to `detector`. Decide with the M4 family list - by: M4-00
- [ ] B-040 (M1-07) [ARCH] NFKC changes numbers in quotes ("10²" matches "102"), and an 8-character quote may consist only of punctuation or invisible characters; decide whether the quote minimum counts letters and digits and whether NFKC applies to digits - by: M3-00
- [ ] B-041 (M1-07) [ARCH] A time, place or event statement filed as a claim of kind `other` escapes the `AUTHENTIC` requirement (I10); only `SKILL.md` can steer this (with B-017) - by: M6-01
- [x] B-042 (M1-07, M1-08) [ARCH] Align `docs/EVIDENCE-RULES.md` with the code: section 4 quotes come from `.txt` or `.json` only (`.html` and `.md` are refused; `fetch.py` stores visible text as `.txt`; refusal kept by the maintainer 2026-10-27, walkthrough Q9); section 7 and ADR-0007 say predicates see the target claim's value (`GateContext.claim_value`), not the board's claims; optionally, the section 9 rationale states that evidence or merges deleted from `board.json` by hand are not detected (every such state is reachable through the CLI) - by: M2-00 (placed in M2-12)
- [ ] B-043 (M1-07) `EARLIER_COPY` can be computed only for items whose target is a time claim with a value (the predicate sees the value, not the claim's kind or text): the M3-00 predicate spec states this and `SKILL.md` tells the agent to give time claims a value - by: M3-00
- [x] B-044 (M1-07) `GateContext.target` still gives predicates the target's ID (section 7 allows it); review with the first production predicate whether any needs more than telling claims from hypotheses - by: M2-00 (placed in M2-07: kept (ADR-0013))
- [ ] B-045 (M1-08) `board.py rank` lists each detector group at its own strength but does not show that the detector cap reduced their total (two groups of 3 count as `ln 5`, not `ln 9`); show it in the summary (`detector_contribution` is already in `rank --json`) - by: any
- [ ] B-046 (M2-00, ADR-0011) Decide whether `report.py` re-runs `intake.py` and compares the gate-relevant fields (C2PA state and source types, AI declarations) with the cited `intake.json`; `verdict` does not re-run intake - by: M6-00
- [ ] B-047 (M2-00, ADR-0011) Thumbnails and keyframe PNGs are not envelopes and not in the output ledger; an M3 output that measures them (match, revsearch uploads) traces to the subject only if it lists the keyframes or intake envelope among its `inputs` - by: M3-00
- [ ] B-048 (M2-00 review) A time claim with a very long interval or a place claim with a very large radius is trivially `SUPPORTED` by one `C2PA_CAPTURE` item; consider a `check` warning or a `SKILL.md` rule on claim precision - by: M6-00
- [ ] B-049 (M2-00, ADR-0013 section 2) [ARCH, direction approved 2026-10-27] Gate tag `C2PA_AI_EDIT` from `irr.intake/1` for a trusted generative edit (`compositeWithTrainedAlgorithmicMedia`, or an edit action with `trainedAlgorithmicMedia`) on a valid provenance chain, accepted by EVIDENCE-RULES 8.1 step 3 as a `MANIPULATED` gate; decide region-of-interest or edit-size conditions and the conflict with `C2PA_CAPTURE` together with `LOCAL_EDIT` - by: M3-00

Parked options with no deadline (ideas that may never be built) are in `docs/dev/IDEAS.md`.
