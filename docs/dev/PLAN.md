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

## M2 Intake - done 2026-10-30

`intake.py` (`intake.json` + `intake.md`) with `irr_common` readers for hashes and thumbnails,
EXIF/XMP/IPTC metadata (exiftool, Pillow fallback), C2PA manifests validated offline against
bundled trust lists, JPEG fingerprints, and `keyframes.py` for video; every output is recorded
in the run's output ledger and the board accepts only traced outputs with declared families and
origins (ADR-0011). Gate predicates `C2PA_CAPTURE`, `C2PA_AI` and `META_AI` (ADR-0013), predicate
errors give `UNVERIFIED` (ADR-0012), exiftool and ffmpeg in CI (ADR-0010). Real-file results:
`docs/VALIDATION.md`; layout: `docs/ARCHITECTURE.md`; services: `docs/DATA-SOURCES.md`.
Task specs and runbooks: `git show 6b99bd6:docs/dev/tasks/` and
`git show 6b99bd6:docs/dev/validation/` (archived at milestone close).

- [x] M2-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M3 Provenance

Specs and decisions: `docs/dev/tasks/M3-00-expand-m3-specs.md`; ADR-0014 to ADR-0020. Tasks are
listed in the order they run (IDs stay stable).

- [x] M3-00 [ARCH] Expand M3 specs (engine strategy, upload policy, match thresholds, timeline rules)
- [x] M3-01 `revsearch.py` manual mode (search links, result import)
- [x] M3-02 `fetch.py` safe page fetching, visible-text extraction, date extraction
- [x] M3-11 Intake gate revisions: `C2PA_AI_EDIT`, clean capture stores, normalised source types (ADR-0017)
- [x] M3-09 Board: read evidence cites fetched files; derived origins; merges; quote rules (ADR-0015)
- [x] M3-03 `match.py` candidate ranking, classification, diff masks
- [x] M3-04 `firstseen.py` timeline from page metadata and web archive captures
- [x] M3-10 Board rules for the provenance tags: conflict pair, `ORIGIN_AI` corroboration (ADR-0016)
- [x] M3-06 Gate predicates `NEAR_DUP`, `LOCAL_EDIT`, `EARLIER_COPY`, `ORIGIN_TRACED`, `ORIGIN_AI`
- [x] M3-05 `revsearch.py` API mode (TinEye, Google Cloud Vision)
- [x] M3-07 First offline regression case (out of context) in `cases/`
- [x] M3-12 `match.py` aligns copies turned by a quarter turn or mirrored (ADR-0016 amendment)
- [x] M3-13 Provenance rule fixes B-097, B-100 (`LOCAL_EDIT` part), B-101, B-102 (ADR-0018)
- [x] M3-18 `match.py` compares copies after area resampling, with a tone-mapped fallback (ADR-0016 amendment)
- [x] M3-08 [MAINTAINER] Live validation on published out-of-context cases
- [x] M3-14 [ARCH] Reverse image search without manual steps (browser mode by default, API and agent-browser fallbacks)
- [x] M3-15 `browsersearch.py` core: browser layer, flow, outputs, `doctor.py` (ADR-0019; no engine parsers)
- [x] M3-19 [ARCH] Pictures for browser-mode hits that name only a page (found in M3-08)
- [x] M3-20 `fetch.py` downloads the pictures of page-only candidates; `match.py` lists pages without a picture (ADR-0020)
- [x] M3-17 Bing and Google Lens parsers on recorded result pages (local machine)
- [x] M3-16 [MAINTAINER] Browser-mode validation on the M3-08 cases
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

- [ ] B-003 (M0-03) `envelope.load_json` (was `_load_json`): add a size limit (recursion and digit-limit errors exit 2 since M1-01) - by: any
- [x] B-004 (M0-04) `irr_common.http`: pin the checked address for the connection (DNS rebinding) before fetching URLs from untrusted pages at scale - by: M3-02 (placed in M3-02)
- [x] B-005 (M0-04) `irr_common.http`: add an overall per-call deadline (`timeout_s` is per operation; `getaddrinfo` has none) if M3 fetching needs it - by: M3-00 (placed in M3-02)
- [x] B-006 (M0-04) `irr_common.http`: refuse non-identity `content-encoding` or decode `iter_raw()` with a bound, so a compressed body cannot overshoot `max_bytes` - by: M3-02 (placed in M3-02)
- [ ] B-007 (M0-04) Extend `SECRET_PARAMS` (and header redaction) for each data source's key names, starting with the Fact Check Tools API key - by: M5-00
- [ ] B-008 (M0-06) `doctor.py`: probe answers refused by policy (oversized body, refused redirect) show as "unreachable"; reword as "answered, refused by policy" - by: any
- [x] B-009 (M0-06) Design `firstseen.py` to prefer `archive.org` endpoints and treat `web.archive.org` as possibly unavailable (it resets cloud connections); live Wayback checks run locally - by: M3-00 (placed in M3-04)
- [ ] B-010 (M0-07) `check_inline_deps.py`: recognise namespace packages in the scripts directory if one is ever added - by: any
- [x] B-011 (M0-09) Bump `actions/checkout` and `astral-sh/setup-uv` in both workflows off Node.js 20 when new major versions are adopted - by: M2-00 (placed in M2-09)
- [x] B-012 (M0-09) Confirm the `doctor.py` winget install hints on a real Windows machine in the first Windows runbook - by: M2-08 (done in M2-08)
- [x] B-013 (M1-02) [ARCH] Derive the origin of evidence citing a fetched file from the URL its envelope records (final URL after redirects, `domain:<registrable domain>` only, no alias list); an agent-typed origin must match it, so one source cannot be spelled as two. Per-account splits only by a rule checked against the file. Turn `test_platform_and_service_aliases_have_one_key` into a passing test; reconsider docs/dev/IDEAS.md I-001 - by: M3-00 (placed in M3-09 (ADR-0015))
- [x] B-014 (M1-03) [ARCH, direction approved 2026-10-26] Tie script outputs to script runs before the first production predicate: `write_envelope` records `(path, sha256, schema, tool)` in `<run>/.irr/outputs.jsonl`; `computed` intake and gate evaluation require a matching entry, and the output must trace to a subject file (its `inputs`, directly or through the outputs it read); `check` reports a violation otherwise. Write the ADR, stating that this catches accidental and injected forgery, not a determined agent. Each milestone's `-00` decides per output whether `verdict` re-runs offline deterministic outputs (`intake`, `match`, `forensics`) and compares results - by: M2-00 (placed in M2-10, M2-11 (ADR-0011))
- [x] B-015 (M1-03) `ORIGIN_AI` needs a second item (read evidence citing the earliest copy's page text), which a single-item predicate cannot see (ADR-0007): put the page's extracted text into the `firstseen` output so the predicate checks it, or define `ORIGIN_AI` as a section-8 rule - by: M3-00 (placed in M3-04, M3-06 (ADR-0016))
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
- [x] B-027 (M1-02) `read` evidence may cite a `.txt` the agent wrote itself; record fetch provenance so read files trace to a fetch (with B-013, B-014) - by: M3-02 (placed in M3-02, M3-09 (ADR-0015))
- [ ] B-028 (M1-02) Junctions inside the run are not detected on Python 3.11 on Windows (`os.path.isjunction` is 3.12+); junctions leading out are still refused - by: any
- [x] B-029 (M1-04) [ARCH] A merge's cited file is checked for existence, place and hash only, never content: an agent can merge two independent contradicting origins citing any file and so weaken a contradiction. Decide whether merges need a content rule (e.g. the file was fetched from one of the two origins, once B-013 records URLs) - by: M3-00 (placed in M3-09 (ADR-0015))
- [x] B-030 (M1-04) Origins of `observed`/`inferred` items are agent-typed: the same weak evidence under invented origins forms several groups (bounded by the kind caps); cover with B-013 - by: M3-00 (placed in M3-09 (ADR-0015))
- [ ] B-031 (M1-04) `FAMILY_RE` could refuse kind names (`read`, `observed`, `inferred`) as families; today such a family joins that kind's group, which can only undercount - by: any
- [ ] B-032 (M1-04) `check` could report self-merges and duplicate merges in a hand-edited `board.json` (intake refuses them; scoring handles them harmlessly) - by: any
- [x] B-033 (M1-05) The `C2PA_CAPTURE` predicate must check the manifest's capture time or place against the claim's value, since 8.2 lets that tag alone make a time or place claim `SUPPORTED` - by: M2-00 (placed in M2-07 (ADR-0013))
- [ ] B-034 (M1-06) `report.py` must not render a `report/verdict.json` whose `inputs` hashes no longer match the run (a refused `verdict` leaves an older one in place), or must run `verdict` itself - by: M6-02
- [x] B-035 (M1-06) `GATES_CHANGED` fires on every existing board when predicates change between skill versions (remedy: a new run); document it or add a re-tag command with the first production predicates - by: M2-00 (placed in M2-12 (ADR-0013))
- [x] B-036 (M1-06) B-014 must exclude the board's own outputs (`irr.board/1`, `irr.verdict/1`, `irr.check/1`, `irr.rank/1`) as `computed` sources; today a `computed` item may cite an earlier `report/verdict.json` - by: M2-00 (placed in M2-10, M2-11 (ADR-0011))
- [x] B-037 (M1-07) [ARCH] A `C2PA_AI` or `META_AI` gate item below T together with `ORIGIN_TRACED` gives `AUTHENTIC` with no conflict note or secondary finding (8.1 step 1 sets only `C2PA_CAPTURE` against the AI tags); decide whether AI tags conflict with `ORIGIN_TRACED` or at least yield a note - by: M3-00 (placed in M3-10 (ADR-0016))
- [x] B-038 (M1-07) [ARCH] `META_AI` is corroborated by its own file: a `read` item quoting the same intake output from the same origin is another group (label `read`); decide whether corroboration needs another cited file or origin - by: M2-00 (placed in M2-12 (ADR-0013))
- [ ] B-039 (M1-07) [ARCH] Forensic families (`ela`, `noise`, `jpeg-dq`, `copy-move`) can be filed as `computed` (cap 20, outside the detector cap); only `ai-detector:*` is forced to `detector`. Decide with the M4 family list - by: M4-00
- [x] B-040 (M1-07) [ARCH] NFKC changes numbers in quotes ("10²" matches "102"), and an 8-character quote may consist only of punctuation or invisible characters; decide whether the quote minimum counts letters and digits and whether NFKC applies to digits - by: M3-00 (placed in M3-09 (ADR-0015))
- [ ] B-041 (M1-07) [ARCH] A time, place or event statement filed as a claim of kind `other` escapes the `AUTHENTIC` requirement (I10); only `SKILL.md` can steer this (with B-017) - by: M6-01
- [x] B-042 (M1-07, M1-08) [ARCH] Align `docs/EVIDENCE-RULES.md` with the code: section 4 quotes come from `.txt` or `.json` only (`.html` and `.md` are refused; `fetch.py` stores visible text as `.txt`; refusal kept by the maintainer 2026-10-27, walkthrough Q9); section 7 and ADR-0007 say predicates see the target claim's value (`GateContext.claim_value`), not the board's claims; optionally, the section 9 rationale states that evidence or merges deleted from `board.json` by hand are not detected (every such state is reachable through the CLI) - by: M2-00 (placed in M2-12)
- [x] B-043 (M1-07) `EARLIER_COPY` can be computed only for items whose target is a time claim with a value (the predicate sees the value, not the claim's kind or text): the M3-00 predicate spec states this and `SKILL.md` tells the agent to give time claims a value - by: M3-00 (placed in M3-06; the `SKILL.md` half with B-017, M6-01)
- [x] B-044 (M1-07) `GateContext.target` still gives predicates the target's ID (section 7 allows it); review with the first production predicate whether any needs more than telling claims from hypotheses - by: M2-00 (placed in M2-07: kept (ADR-0013))
- [ ] B-045 (M1-08) `board.py rank` lists each detector group at its own strength but does not show that the detector cap reduced their total (two groups of 3 count as `ln 5`, not `ln 9`); show it in the summary (`detector_contribution` is already in `rank --json`) - by: any
- [ ] B-046 (M2-00, ADR-0011) Decide whether `report.py` re-runs `intake.py` and compares the gate-relevant fields (C2PA state and source types, AI declarations) with the cited `intake.json`; `verdict` does not re-run intake - by: M6-00
- [x] B-047 (M2-00, ADR-0011) Thumbnails and keyframe PNGs are not envelopes and not in the output ledger; an M3 output that measures them (match, revsearch uploads) traces to the subject only if it lists the keyframes or intake envelope among its `inputs` - by: M3-00 (placed in M3-03)
- [ ] B-048 (M2-00 review) A time claim with a very long interval or a place claim with a very large radius is trivially `SUPPORTED` by one `C2PA_CAPTURE` item; consider a `check` warning or a `SKILL.md` rule on claim precision - by: M6-00
- [x] B-049 (M2-00, ADR-0013 section 2) [ARCH, direction approved 2026-10-27] Gate tag `C2PA_AI_EDIT` from `irr.intake/1` for a trusted generative edit (`compositeWithTrainedAlgorithmicMedia`, or an edit action with `trainedAlgorithmicMedia`) on a valid provenance chain, accepted by EVIDENCE-RULES 8.1 step 3 as a `MANIPULATED` gate; decide region-of-interest or edit-size conditions and the conflict with `C2PA_CAPTURE` together with `LOCAL_EDIT`; a real sample (M2-08): a Pixel 10 Pro photo re-signed by Google Photos (Wikimedia Commons category `Taken with Google Pixel 10 Pro`, CC BY 4.0), `Trusted`, `compositeWithTrainedAlgorithmicMedia`, action `c2pa.deleted` - by: M3-00 (placed in M3-11 (ADR-0017))
- [x] B-050 (M2-03, M2-08) [ARCH] Revisit bundling the C2PA interim trust list (not at all, or as a separate weaker tier; `data/c2pa/README.md`): in M2-08 every `Trusted` source was Google's, an Adobe export read `Valid` and OpenAI's `Invalid`; first check whether Adobe's and Truepic's signers are on the ITL (it would not change an expired certificate without a time stamp) - by: M3-00 (placed in M3-11 (ADR-0017; revisited by B-087))
- [x] B-051 (M2-08) [ARCH] A C2PA manifest without a time stamp is validated against the reading date, so a genuine file turns `Invalid` when its certificate ends (OpenAI sample: `signingCredential.expired` while signature and hashes verify); this sits badly with `docs/SCRIPT-CONTRACT.md` section 7 and with ADR-0013's "`Invalid` = broken signature or binding"; decide how to treat it - by: M3-00 (placed in M3-11 (ADR-0017))
- [x] B-052 (M2-08) [ARCH] A `Trusted` AI picture whose C2PA summary is incomplete (`dropped`, `truncated`) gets no AI tag at all: `C2PA_AI` needs a whole summary and `META_AI` does not cover a `Trusted` store without failure codes (M2-13 removed the two causes seen on real files); decide whether such a record yields `META_AI` - by: M3-00 (placed in M3-11 (ADR-0017))
- [x] B-053 (M2-08) `capture` reads `ExifIFD:DateTimeOriginal` only, so a phone video shows no capture time although `QuickTime:CreateDate` is in `tags` and `creation_time` in `keyframes.json`; decide whether and how to read the QuickTime time - by: M3-00 (placed in M3-11)
- [x] B-054 (M2-01, M2-08) pHash of a flat (solid-colour) picture is DCT rounding noise: it differs across platforms and grey levels (M2-08); `match.py` must not read it as a hash (e.g. report no pHash for near-zero AC energy) - by: M3-00 (placed in M3-03)
- [x] B-055 (M2-06) `ToolVersions` records no Pillow or numpy version, though `ImageInfo` hashes are reproducible only with the same Pillow build; add them if M3 matching compares hashes across runs - by: M3-00 (placed in M3-03 (closed: match.py recomputes hashes in one run and records its tool versions))
- [x] B-056 (M2-06) `intake.clean_text` removes Cc, Cf, Zl and Zp only; other invisible characters (U+3164 Hangul filler, variation selectors, unassigned code points) pass; widen it with the M3 page-text rules - by: M3-00 (placed in M3-02)
- [x] B-057 (M2-00, M2-02) Check `data/ai-metadata.json` and `data/c2pa/source-types.json` against the IPTC Digital Source Type vocabulary (`cv.iptc.org`) from a machine that can reach it (unreachable from cloud sessions on 2026-10-27/28) - by: M3-00 (placed in M3-11)
- [x] B-058 (M2-07) [ARCH] `C2PA_CAPTURE` compares source types as exact URIs: an `https` or trailing-slash spelling of `compositeWithTrainedAlgorithmicMedia` on a trusted edit keeps the capture tag (`AUTHENTIC`); normalise IPTC URIs in the reader or the predicate, or let an unknown source type block the tag (with B-049). Strict xfail `test_capture_with_a_generative_edit_in_another_spelling_is_not_authentic` - by: M3-00 (placed in M3-11 (ADR-0017))
- [x] B-059 (M2-07) [ARCH] Only AI-involved source types block `C2PA_CAPTURE`: a declared `compositeSynthetic` or `algorithmicMedia` edit of a trusted capture still reaches `AUTHENTIC`; decide with `LOCAL_EDIT` and `C2PA_AI_EDIT` (B-049) what a signed non-capture source type in a capture's store means. Strict xfail `test_capture_with_a_declared_synthetic_edit_is_not_authentic` - by: M3-00 (placed in M3-11 (ADR-0017))
- [x] B-060 (M2-07) [ARCH] `C2PA_CAPTURE` ignores the health of the store's other manifests: a trusted capture listing a self-signed `parentOf` parent or `componentOf` part still reaches `AUTHENTIC` (a capture with any `parentOf` ingredient is itself odd); option: no capture tag when the active manifest has a `parentOf` ingredient or any ingredient has failures. Strict xfail `test_capture_listing_a_self_signed_parent_or_part_is_not_authentic` - by: M3-00 (placed in M3-11 (ADR-0017))
- [x] B-061 (M2-07) [ARCH] A signed `DateTimeOriginal` with its own zone wins over a disagreeing `OffsetTimeOriginal` (`signed_capture_spans`); option: drop both, or require them to agree. Strict xfail `test_signed_exif_time_whose_offset_field_disagrees_does_not_match` - by: M3-00 (placed in M3-11 (ADR-0017))
- [x] B-062 (M2-11) [ARCH] `cited_schema` comes from exact envelope parsing: a copy of a subject output with an edit that keeps its text (a header line, an extra key, a wrapper, a trailing NUL) is not recognised, so a `read` item quoting it escapes the declared origin and schema group (`META_AI` alone reached `AI_GENERATED`, `high`); needs a rule, e.g. a quote matching text of a recorded subject output inherits its origin; decide with B-064. Strict xfail `test_an_edited_copy_of_a_subject_output_cannot_corroborate_the_subject` - by: M3-00 (placed in M3-09 (ADR-0015))
- [x] B-063 (M2-12) [ARCH] An upstream re-run can turn a predicate error into `UNTRACED_ENVELOPE`: a `read` item quoting an output traced through an intermediate output re-traces as "known none" (stored and recomputed tags both empty, so no `GATES_CHANGED`) and the verdict is released; option: an error or untraced note on an item whose output traced when it was added stays blocking until a new run. Strict xfail `test_upstream_rerun_turns_a_predicate_error_into_an_untraced_note` - by: M3-00 (placed in M3-09 (ADR-0015))
- [x] B-064 (M2-12) [ARCH] `META_AI` corroboration accepts any other canonical origin, also `agent` (a `read` item quoting the agent's own note) and an origin typed on a copy of the intake envelope wrapped in another `.json`, while ADR-0013 section 7 names "a page, account or service"; option: corroboration needs an attributable source (a traced fetch output) or excludes `agent`; decide with B-013, B-027 and B-062. Strict xfails `test_meta_ai_corroborated_by_the_agents_own_note`, `test_meta_ai_corroborated_by_a_wrapped_copy_of_the_intake_envelope` - by: M3-00 (placed in M3-09, M3-10 (ADR-0015))
- [x] B-065 (M2-11) "One output, one family" covers `computed` items with identical bytes only: two recorded runs of a multi-family schema without a declared origin cited under two families, plus a `detector` and a `read` item, reached a ratio of 1200 from one measurement of one origin; each new schema measuring the subject declares origin `subject` (its schema group covers every kind), one measuring outside sources declares one family - by: M3-00, M4-00 (placed in M3-01, M3-03, M3-04 (each new schema declares its families and an origin resolver))
- [x] B-066 (M2-13) `c2pa_read`: decide whether a recorded validation failure (`validation_status`, `validation_results`) of an ingredient without a manifest reaches `failure_codes` or `dropped`; today it is never read - by: M3-00 (placed in M3-11 (ADR-0017))
- [ ] B-067 (M2-07) [ARCH] An agent can cite an intake record made without exiftool (Pillow fallback, fewer fields, possibly no XMP declaration) and so avoid the `META_AI` that would conflict with a signed capture; option: no `C2PA_CAPTURE` from a record with `metadata.extractor != "exiftool"`, or `verdict`/`report.py` re-runs intake (B-046). Strict xfail `test_conflict_escaped_by_citing_the_measurement_without_exiftool` - by: M6-00
- [ ] B-068 (M2-07) [ARCH] A board with several subject files: citing one file's capture record gives `AUTHENTIC` while another file's record declares AI (EVIDENCE-RULES section 1 defines one image or one video); decide whether `init` refuses several images or the conflict check reads every subject file's record. Strict xfail `test_conflict_escaped_in_a_two_file_subject` - by: M6-00
- [ ] B-069 (M2-08) `SKILL.md` sets time expectations for intake from M2-08 (about 2-3 s per photo, 5-6 s for a 30 s 1080p video; `docs/VALIDATION.md`, M2 Intake) - by: M6-01
- [x] B-070 (M2-08) Repeat the keyframes check on a real phone video panning across distinct scenes (M2-08 had one continuous shot; one keyframe per scene is shown only on a synthetic file with hard cuts) - by: M3-08 (placed in M3-08)
- [ ] B-071 (M2-08) `intake.md` "metadata summary" reads "incomplete: 0 value(s) refused or cut" when a value was only cut (`truncated`, `dropped` 0); word it from both fields - by: any
- [ ] B-072 (M2-02, M2-08) `run_tool` on Windows kills only the direct child on timeout (with a Chocolatey shim, exiftool's launcher and perl an inner process may survive), and the kill path has not run on a real tool on native Windows; use a Job object or `taskkill /T /F` if leftovers are seen, and exercise it in a Windows runbook or test - by: any
- [ ] B-073 (M2-08) `test_generated_boards_reach_every_verdict[OUT_OF_CONTEXT]` failed once in a full local Windows run (message not kept), then passed in full runs, 3 reruns and 40 `PYTHONHASHSEED` values; keep the output if it recurs and find the cause - by: any
- [ ] B-074 (M2-01) `media`: `ImageOps.exif_transpose` copies the decoded frame (a 200 Mpx RGB image peaks at about 1.2 GB); transpose in place if memory matters for intake or keyframes - by: any
- [ ] B-075 (M2-02) `irr_common.tools`: the output-limit kill runs on the reader thread and could, in a very small window, signal a reaped and reused process group; move it to the main thread if the limit is ever hit routinely - by: any
- [ ] B-076 (M2-02) The Pillow fallback misses the text chunks of an animated PNG after the pixel data (exiftool reads them) - by: any
- [ ] B-077 (M2-05, M2-06) `keyframes.py --out` into a directory holding another video's `irr.keyframes/1` envelope overwrites its `kf-NNNN.png` (intake always uses `intake/keyframes/<sha8>/` and refuses sha8 collisions, so only a direct call can), and a failure after frames were moved into an existing directory leaves them there; refuse such an `--out` and clean up on failure - by: any
- [ ] B-078 (M2-05) `doctor.py` reports ffmpeg as OK whatever its release; report one older than 5.1 (`keyframes.ffmpeg_version` refuses it with exit 3) - by: any
- [ ] B-079 (M2-06) A failure while measuring a later subject file (an undecodable image, exit 2) leaves the earlier files' thumbnails and keyframes in `intake/` with no envelope naming them (not outputs; a rerun replaces them); consider removing them on failure - by: any
- [ ] B-080 (M2-06) `board_store.subject_file` error messages echo the `--file` argument uncleaned (the caller's own argument, not file text); clean it like `intake._shown` if such messages ever carry untrusted text - by: any
- [ ] B-081 (M2-10) `RunDir.output_path` does not refuse `board.json` (only `board.py verdict` and `intake.py` guard it), so a script without its own guard given `--out board.json` replaces the board through `write_output`; refuse it in `output_path`, case-insensitively - by: any
- [ ] B-082 (M2-10) On case-insensitive or normalising file systems (macOS, Windows) one file can have two ledger keys (`resolve()` keeps the given case on macOS), and Windows names such as `.irr.` or an 8.3 short name may reach `.irr/` past `output_path`'s case-folded check; a stale line only re-accepts bytes a script really wrote; not reproducible on Linux (related: B-028) - by: any
- [ ] B-083 (M2-11) `untraced_reason` reads the ledger twice per item and `check` calls it up to twice per `computed` item (O(items x ledger), ledger capped at 16 MiB); cache the latest records per `check` if boards grow - by: any
- [ ] B-084 (M2-11) `declared_families` accepts any family for `irr.test/*` in production too (harmless without a forged ledger line); a production guard could refuse test schemas outright - by: any
- [ ] B-085 (M2-12) An envelope with a UTF-8 BOM or under a non-`.json` name yields no tags and no `UNTRACED_ENVELOPE` note (warnings only; the verdict is unaffected); add the note - by: any
- [ ] B-086 (M2-13) `c2pa_read._status_lists` reads a malformed status list as empty for a delta taken by an ingredient with a manifest and for `activeManifest.failure`; count it as refused (`dropped`) - by: any
- [ ] B-087 (M3-00, ADR-0017 section 7) [ARCH] Revisit bundling the C2PA interim trust list with the M6-05 counts of real signed files that read `Valid` only - by: M6-05
- [ ] B-088 (M3-09 audit) [ARCH] ADR-0015 section 4 makes the agent's own items one group per kind, but a derived origin wins: `observed` items citing fetched pages of three sites form three groups (agent-chosen weak evidence counted per site). Decide whether `observed`/`inferred` items always carry `agent`. Strict xfail `test_observed_items_on_pages_of_many_sites_count_once_per_site` - by: M3-10
- [ ] B-089 (M3-09 audit) [ARCH] A fetched page that reflects the requested URL (search or 404 page) gives an agent-chosen string the page's domain, which can corroborate `META_AI`; option: refuse quotes found in the fetch item's requested or final URL. Strict xfail `test_a_search_page_echoing_the_agents_query_corroborates_meta_ai` - by: M3-10
- [ ] B-090 (M3-09 audit) [ARCH] A page and its Wayback copy are two origins (`domain:<publisher>`, `domain:archive.org`) and no object links them, so a merge is refused and one statement counts twice; options: derive the archived URL's domain for archive copies, or let `irr.firstseen/1` link them. Strict xfail `test_a_page_and_its_archive_copy_are_two_independent_origins` - by: M3-04
- [ ] B-091 (M3-09 audit) [ARCH] Merges are transitive, so a redirect hub (a link shortener, an open redirect) linking to two sites joins two independent sites (support from them counts once, can release AUTHENTIC elsewhere); options: non-transitive merge links, or no links from hubs that redirect to several sites. Strict xfail `test_a_redirect_hub_merges_two_independent_sites` - by: M3-10
- [ ] B-092 (M3-09 audit) [ARCH] Only category `No` is exempt from NFKC in quotes; superscript letters (`Lm`, e.g. U+207F) still fold, so "2ⁿ" matches "2n"; decide whether to exempt superscript and subscript letters too. Strict xfail `test_a_superscript_letter_exponent_matches_a_plain_letter` - by: any
- [ ] B-093 (M3-09 audit) [ARCH] `predicate_error_at_add` records only what the add saw: an item added after an upstream re-run never sees the predicate error, so B-063 still holds in that order (only `UNTRACED_ENVELOPE`, verdict released). Decide whether an untraced envelope of a schema whose predicate fails on it is a predicate error. Strict xfail `test_adding_after_the_upstream_rerun_hides_the_predicate_error` - by: M3-10
- [ ] B-094 (M3-09 audit) A `read` item quoting a recorded output of a schema with neither a declared origin nor a resolver takes any typed origin (also `domain:`), which can corroborate `META_AI`; no production schema is affected today. Option: production schemas must declare an origin or a resolver before `read` may quote them - by: M4-00 (M3-06: no production schema is affected yet; the next new schemas arrive with M4, whose kickoff decides the rule)
- [ ] B-095 (M3-09 review) `outputs.fetched_file` re-reads and validates every recorded fetch output for each cited item at add and `check` time; cache it per `check` if runs hold many fetches (with B-083) - by: any
- [ ] B-096 (M3-03 audit) [ARCH] An image and a page are joined by the candidate key alone, and both URLs of an imported candidate are typed by the agent: any image (e.g. the subject re-uploaded elsewhere) takes the origin of any fetched page as an `identical` copy, even when the page's `image_urls` does not list it; option: join only when the page lists the image URL (after redirects). Strict xfail `test_an_image_not_on_its_page_gets_no_page_origin` - by: M4-00 (measured in M3-08 step 2.9; decided with those numbers, M3-08 review 2026-11-02)
- [x] B-097 (M3-03 audit) [ARCH] One candidate's picture counts in two groups: a `computed` item on its match record (`schema:irr.match/1`, the page's domain) and an `observed` item on its fetch item (`schema:irr.fetch/1`, the page's or the image host's domain); decide whether fetch items of a matched candidate join the `irr.match/1` group (B-065). Strict xfail `test_one_candidate_counts_in_one_group_only` - by: M3-08 (direction approved 2026-11-02, M3-08 review; placed in M3-13)
- [ ] B-098 (M3-03 audit) [ARCH] `irr.match/1` merge links ignore `keyframe`: two sites carrying different keyframes of one video (or two crops that do not overlap) are linked although they do not carry the same picture; option: link only candidates of one keyframe whose overlaps intersect. Strict xfail `test_near_dups_of_different_keyframes_do_not_link` - by: M4-00 (measured in M3-08 step 2.9; decided with those numbers, M3-08 review 2026-11-02)
- [ ] B-099 (M3-04 audit) [ARCH] The earliest copy is the earliest among the candidates of the one match record the agent passes, and `match.py` accepts any subset of the run's fetch outputs: a record built from site A alone makes A the earliest copy (with A's credit) although the run holds an earlier copy on B with an AI label, which steers `ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT`; options: date every fetched candidate image of the run, or have the predicates read every recorded firstseen record. Strict xfail `test_the_earliest_copy_does_not_depend_on_which_fetch_outputs_the_agent_passes` (B-096 and B-097 gain firstseen xfails too) - by: M4-00 (measured in M3-08 step 2.9; decided with those numbers, M3-08 review 2026-11-02)
- [ ] B-100 (M3-06 audit) [ARCH] Citing only `/result/earliest` of a firstseen record (`ORIGIN_TRACED`) leaves out what its candidates show: the same record can show `LOCAL_EDIT` (an edited variant archived before the credited earliest copy) or an `EARLIER_COPY` before the claimed time, and the board still reaches `AUTHENTIC`; options: withhold `ORIGIN_TRACED` when the record shows `LOCAL_EDIT`, add `ORIGIN_TRACED` + `LOCAL_EDIT` as a conflict pair, or tag the record as a whole (ADR-0013 section 5). Strict xfail `test_citing_the_earliest_copy_cannot_leave_out_what_its_record_shows` - by: M4-00 (M3-08 review 2026-11-02: the `LOCAL_EDIT` part placed in M3-13; the `EARLIER_COPY` part needs the board's time claims, which predicates do not see by invariant I9)
- [x] B-101 (M3-06 audit) [ARCH] A tie on `archived_at` for the earliest copy is broken by candidate ID, which follows the agent's import order: two copies archived in the same second (one credited, one AI-labelled) give `ORIGIN_TRACED` or `ORIGIN_AI` by order; options: no earliest copy (or both tags, hence a conflict) on a tie. Strict xfail `test_a_tie_for_the_earliest_copy_does_not_follow_the_import_order` - by: M3-08 (direction approved 2026-11-02, M3-08 review; placed in M3-13)
- [x] B-102 (M3-06 audit) [ARCH] `LOCAL_EDIT` is given while a `NEAR_DUP` candidate's archive lookup failed (`unavailable`, which is not "no capture"): an unedited copy archived earlier would have withheld it; options: no `LOCAL_EDIT` while any `NEAR_DUP` candidate is `unavailable`, or while `wayback` is not `cdx`. Strict xfail `test_local_edit_waits_for_every_copy_to_be_looked_up` - by: M3-08 (direction approved 2026-11-02, M3-08 review; placed in M3-13)
- [ ] B-103 (M3-14, amended after M3-17 and M3-16) `SKILL.md` runs reverse search in the order of ADR-0019 section 9 as amended on 2026-11-06: API mode for each key present; then, while no copy has been found (`fetch.py` for the provider, then `match.py` over every fetch output so far; a copy is a row above `different`), Bing in the browser, then Google Lens in the browser (the person at the screen warned that a Google check may appear and must be solved within 2 minutes), then the agent's own browser tool (only if the person agreed); `firstseen.py` once at the end; else the fixed skip notice. It asks one question per subject, before any search: consent to the upload, whether the person is at the screen for a Google check, and whether the agent may search in the person's own browser - by: M6-01
- [ ] B-104 (M3-14) The report says which reverse-search providers ran and, when none could, gives the skip notice of ADR-0019 section 9 - by: M6-02
- [ ] B-105 (M3-08) [ARCH] Keyframes miss scenes joined by pans: a 35.6 s phone video across five scenes gets 4 keyframes (first and three `fill` frames 8.9 s apart), covering 2 scenes, one of them twice, plus a blurred mid-pan wall; the highest scene score is 0.20, under the 0.3 threshold (B-070 failed). Options: a cumulative-change trigger, a lower threshold for pans, or denser fill frames bounded by `max_frames` - by: M4-00
- [ ] B-106 (M3-08) [ARCH] `match.py`'s ORB and RANSAC results differ between the Windows and Linux builds of OpenCV 4.14.0: inliers, residual rotation and PSNR (up to 1.3 dB) drift on `similarity` copies, and one cited copy changed class (`crop` through the tone fallback on Windows, `different` on Linux); with M3-12's Linux margin (0.59 % region). Options: a deterministic feature path (single thread, fixed detector parameters), margins around the class thresholds, or documented variance - by: M4-00
- [ ] B-107 (M3-08) [ARCH] B-101 treats one picture under its http and https addresses as two copies that tie, so the record has no earliest copy (M3-08 C2); option: compare page and image URLs after normalising the scheme (and default ports) - by: M4-00
- [ ] B-108 (M3-08) `firstseen.py`'s summary says "earliest copy: none archived" when archived copies exist but none covers the whole subject; say which - by: any
- [ ] B-109 (M3-08) Offline replay: a `robots.txt` answer of 400/401/403 counts as no rules live but is not cached, so a replay misses every URL of that host (one M3-08 verdict differed on Linux); and `fetch.py` stops with an error when every URL is an offline miss instead of writing `unavailable` items. Options: cache those `robots.txt` answers; write the items and exit 0 - by: M4-00
- [ ] B-110 (M3-08, B-057) [ARCH] IPTC: `minorHumanEdits` was retired on 2024-09-17 and is still `capture_compatible` in `data/c2pa/source-types.json`; the active `composite` ("any of which may or may not be generative AI") is not handled. Decide both (ADR-0017 amendment) - by: M4-00
- [ ] B-111 (M3-08, M3-01) `data/search-engines.json`: `https://www.bing.com/visualsearch` now redirects to a Microsoft product page; the upload form is at `https://www.bing.com/images` (camera icon). Update the address and its test - by: M3-16
- [ ] B-112 (M3-08) [ARCH] An archived copy whose page `fetch.py` could not fetch has no origin, so it cannot be cited (`ORIGIN_UNRESOLVED`, "no derivable origin": EVIDENCE-RULES section 5, a candidate without a fetched page), although `fetch.py` downloaded its picture and the archive matched those bytes: M3-08 C5 stayed `UNVERIFIED` with a digest-matched capture from 2010 (the page answers 403), and C3's earliest copy (2015) could not be cited. The `irr.fetch/1` resolver already falls back to the picture host's domain for an image without a fetched page (ADR-0018). Option: the `irr.match/1` and `irr.firstseen/1` resolvers give such a row the `domain:` of the picture's final URL; decide with B-096 (an unverified page URL must still not lend its site), B-097 (one picture counts once) and the effect on `ORIGIN_TRACED` (credits are read from the page, which is missing) - by: M4-00
- [ ] B-114 (M3-17) `SKILL.md` explains how to get a Google Cloud Vision key (first 1,000 searches a month free, billing account needed; `IRR_GOOGLE_VISION_API_KEY`) and, optionally, a TinEye key (`IRR_TINEYE_API_KEY`), and points to `doctor.py`'s `api keys` line: with a key, reverse search runs without a window or a challenge (ADR-0019 section 9) - by: M6-01
- [ ] B-115 (M3-17) A saved result page in a run (`search/browser/<engine>-<sha8>.html`) holds Google's footer with the person's approximate location from their IP address, and session tokens; whatever the agent reads from it goes to the model provider (`CLAUDE.md` rule 7). Options: drop the footer when saving (as `scripts/dev/trim_result_page.py` does for fixtures), and have `SKILL.md` tell the agent to read the candidate list rather than the saved page, and only the top of the screenshot - by: M6-01
- [ ] B-113 (M3-19) `fetch.py`'s `image_urls` reads only `og:image`, `twitter:image` and `<img src>`: pictures named only in `srcset`, `<picture><source>` or `data-src` (lazy loading), and pictures loaded by script, are never page pictures (ADR-0020) and are missing from B-096's measure. Option: read `srcset` (largest candidate) and `data-src` into `image_urls` after `<img src>`; decide with M3-16's count of hand-picked pictures missed that way - by: M4-00
- [ ] B-116 (ADR-0019 section 9, amended 2026-11-06) `match.py`'s summary prints the number of copies (rows above `different`, per class), so the agent reads the fallback trigger from the summary instead of the JSON - by: M6-01

Parked options with no deadline (ideas that may never be built) are in `docs/dev/IDEAS.md`.
