# M4-00: [ARCH] Expand M4 specs (methods, families, calibration plan)

- Status: done
- Tags: [ARCH]
- Depends on: M3-99
- Read first: `docs/dev/tasks/README.md` ("Milestone kickoff tasks"), `docs/EVIDENCE-RULES.md`,
  `docs/DATA-SOURCES.md`, `docs/VALIDATION.md` (M2, M3), `docs/dev/PLAN.md` (backlog),
  `docs/dev/IDEAS.md`, `docs/research/verification-landscape.md`

## Goal

Every M4 task has a `ready` spec with exact interfaces and testable criteria; decisions that
change architecture, evidence rules, privacy or scope are written as ADRs for the maintainer to
approve; every backlog item targeted at M4-00 or an M4 task is placed in a task; the sources M4
uses are re-verified.

## Deliverables

- ADRs (`proposed`): 0021 forensic and AI-generation signals (three schemas, kinds, families,
  origins, no forensic gates, `WATERMARK_AI`, detector plugins in their own envelope, no re-run
  at verdict), 0022 intake source
  types and action templates (amends ADR-0017).
- Specs: M4-01 to M4-10 (M4-07, M4-08, M4-09, M4-10 new), this spec.
- `docs/dev/PLAN.md`: new tasks and their order, M4-04 renamed, 30 backlog items ticked with
  pointers, B-129 decided.
- `docs/dev/IDEAS.md`: I-003 noted (its M4-00 trigger), I-011 to I-013 new.
- `docs/DATA-SOURCES.md`: watermark sources, OpenCV use, detector plugins, "no web service in
  M4"; `docs/ARCHITECTURE.md`: inventory rows and run directory; `docs/decisions/README.md`.

## Decisions

### Task list and order

| Order | Task | Why there |
|---|---|---|
| 1 | M4-07 Board: detector families, declared origins, `WATERMARK_AI` rules | rules before predicates (as M3-10 before M3-06); `forensics.py` registers detector families; EVIDENCE-RULES PR |
| 2 | M4-01 `forensics.py`: ELA, noise | schema, picture list, regions, maps that M4-02 to M4-04 reuse |
| 3 | M4-02 JPEG double compression | adds a method to M4-01's record |
| 4 | M4-03 Copy-move | adds a method; independent of M4-02 |
| 5 | M4-04 `aigen.py`: open watermarks | needs M4-07's rule rows and M4-01's picture handling |
| 6 | M4-05 Detector plugins | adds the `irr.detectors/1` envelope to `aigen.py` |
| 7 | M4-08 Intake source types and templates | independent; EVIDENCE-RULES PR |
| 8 | M4-09 `fetch.py` replay and page pictures | independent; M3 follow-ups |
| 9 | M4-10 [ARCH] Provenance rule questions from M3 | decision task; creates M4-11 and M4-12; can run in parallel with 1-8 |
| 10 | M4-06 [MAINTAINER] validation | needs every M4 script and M4-08 (it measures the M4-08 tags on real files) |

M4-07 and M4-08 change `docs/EVIDENCE-RULES.md`, so their PRs wait for the maintainer.

### Backlog items placed

| Item | Decision | Task |
|---|---|---|
| B-039 forensic families as `computed` | `ela`, `noise`, `jpeg-dq`, `copy-move` are detector families (kind `detector` only); schemas declare detector families | M4-07 (ADR-0021 s2) |
| B-094 `read` of a schema without origin or resolver | every production schema declares one (repository test); such a `read` is refused | M4-07 (ADR-0021 s1) |
| ADR-0011 decision 7 for `forensics` | no re-run of `forensics.py` or `aigen.py` at `verdict` | ADR-0021 s8 |
| B-110 IPTC terms | `minorHumanEdits` leaves `capture_compatible`; `compositeSynthetic` is a generative edit; `composite`, `compositeCapture` block capture without an AI tag; source-type table hashed | M4-08 (ADR-0022) |
| B-153 malformed action template | refused (`dropped`), no default | M4-08 (ADR-0022 s3) |
| B-140 C2PA ingredient status | checked on real files in the validation | M4-06 |
| B-109 robots answers in replays | 4xx `robots.txt` answers cached; all-miss offline run keeps exit 3 | M4-09 |
| B-113 `srcset`, `data-src` | read after `<img src>`; `K` stays 4 | M4-09 |
| B-129 TinEye key | decided by the maintainer (2026-11-06): API mode stays unverified, no key is bought | none |
| B-088, B-089, B-090, B-091, B-093, B-096, B-098, B-099, B-100, B-105, B-106, B-107, B-112, B-127, B-130, B-133, B-134, B-135, B-136, B-137, B-138, B-139, B-151 | provenance and matching rule questions from M3: one decision task with leanings; implementation tasks M4-11, M4-12 follow from it | M4-10 |

### Ideas

- I-003: already taken up in M3-11; its M4-00 trigger adds nothing (ADR-0021 adds no forensic
  gate, ADR-0022 adds `compositeSynthetic`).
- No other idea names M4 or forensics as its trigger (I-001, I-002, I-004, I-005, I-007, I-008
  stay as they are).
- New: I-011 a forensic `MANIPULATED` gate (trigger: M4-06's false-positive rates), I-012 a
  bundled open AI detector, I-013 learned watermark decoders.

### Sources re-verified (2026-11-06)

- M4 uses no web service; every M4 script runs offline.
- `invisible-watermark` on PyPI: latest 0.2.0 (2023-07-06), MIT, requires `torch` and
  `opencv-python`; its `dwtDct` decoder read from the wheel (`imwatermark/maxDct.py`).
- Payloads read from the reference sources on GitHub: SD v1 `StableDiffusionV1`, SDXL
  (Diffusers) `0xb3ec907bb19e`, FLUX 46 bits (the 48-bit constant loses two leading zeros to
  `bin()`). The Stability-AI `stablediffusion` (SD 2.x) script was not found at its `main`
  path; SD 2.x is left out until its payload is read from the source.
- PyWavelets 1.10.0 requires Python >= 3.12, so the port uses its own Haar transform.
- IPTC Digital Source Type: `cv.iptc.org` and `iptc.org` first did not answer from the cloud
  session (not on the allow list). The maintainer added both to `irr-dev` on 2026-11-06; the
  page then confirmed every fact first taken from search snippets (`minorHumanEdits` retired
  2024-09-17, "Use humanEdits instead"; `compositeSynthetic`: "at least one of which is
  Generative AI"), quoted in ADR-0022's context table. `docs/dev/DEV-SETUP.md` lists the two
  hosts, and the session-start hook names any listed host the environment refuses.

### Review before the PR

The `reviewer` subagent found four blocking issues in the first draft; all were fixed:
the IPTC re-read was planned in M4-06, which runs after the M4-08 change it was to gate (then moved to
M4-08's review; once the maintainer allowed `cv.iptc.org`, read in this task instead, see
"Sources re-verified"); a plugin score could be cited as `computed`
under `irr.aigen/1`'s family `watermark` (cap 20, outside the detector cap), so plugin results
now go to their own envelope `irr.detectors/1` with no `computed` family, counted in the
`irr.aigen/1` group; the noise method's picture-wide gradient threshold dropped nearly every
pixel of a noisier area (now the gradient of a blurred copy against the block's own median);
copy-move's source and target had no defined orientation (now `scale >= 1`, else box order).
Non-blocking findings applied: the B-094 repository test covers every registered schema and the
scripts' schema constants; test registrations outside `irr.test/*` are cleaned up; the missing
EVIDENCE-RULES sections (3, 5, I13, I14) and the affected property tests are listed in M4-07; a
`detector` item citing the run's own subject files (subject, maps, plugin copies, keyframes,
thumbnails) derives origin `subject`; the recording script loads `maxDct.py` by path (the
package imports `torch`); the watermark encoder stays in `tests/`; a channel-order check for
older Diffusers releases; M4-09 resolves `srcset` as `fetch.py` resolves `src` (no `<base>`);
`known_other` aligned; the Windows timeout kill described as it is (B-072); a different-quality
ELA fixture.

A second pass found two more blocking issues, both fixed: a `read` item could still quote a
string of a forensic or plugin record (a plugin's label) and join its group as non-detector
evidence at strength 10, outside the detector cap; detector-only schemas
(`irr.forensics/1`, `irr.detectors/1`) can now be cited only by `detector` items, and the three
M4 schemas are refused as `read` sources (ADR-0021 section 2, M4-07). Copy-move's tie-break at
scale 1 compared sub-pixel box centres; it now follows the sign of the translation's larger
component. Non-blocking ones applied: side files about the subject take the group label of the
schema that wrote them (a map counts in its record's group; `search/upload/` added; stated as a
consistency rule, not a cap); the derived-origin step's place in section 5; the M4 schemas'
declared origins and shared group written into section 5 by M4-07; old boards'
`ORIGIN_MISMATCH`; M4-05's `--out`, summary line and schema-name exception; stale wording in
M4-05, M4-00 and ARCHITECTURE; copy-move's near-1 scale; a fallback in M4-08 for a
`minorHumanEdits` reading that differs; the ELA control on the same quality pair.

### Maintainer's answers (2026-11-06)

Approved in the maintainer's session after PR #90, question by question with use cases:

- 1-3 (forensics): option 2 of three: no forensic gate, detector only, one group per record,
  and forensic evidence only supports `H:manipulated` (ADR-0021 section 3 amended; M4-07).
- 4: thresholds provisional until M4-06 (kept).
- 5: `WATERMARK_AI` as proposed.
- 6: local detector plugins only (online services parked, I-014), and plugin evidence only
  supports `H:ai_generated` (ADR-0021 section 7 amended; M4-05, M4-07).
- 7-9: ADR-0022 as proposed.
- 10: the 23 provenance questions decided in M4-10 the same day (ADR-0023).
- 11: `K` stays 4.
- 12: B-129, API mode stays unverified.

ADR-0021 and ADR-0022 `accepted`.

### Questions for the maintainer (as asked)

1. **ADR-0021 s3:** no forensic gate in M4: forensic evidence is `detector` only (cap 3, ln 5
   together), so it can support a manipulation shown by `LOCAL_EDIT`/`C2PA_AI_EDIT` or withhold
   `AUTHENTIC_CAPTURE`, never decide (copy-move gate parked, I-011).
2. **ADR-0021 s2:** forensic families can only be `detector`; schemas declare detector families,
   and a production schema without them cannot be cited as `detector` (closes B-039).
3. **ADR-0021 s1:** the four forensic methods of one record count as one group (schema label,
   origin `subject`), not one group per method.
4. **ADR-0021 s5:** the methods and provisional thresholds of M4-01 to M4-03 (ELA quality 90,
   z 6; noise z 3; ghosts at 50-95, depth 0.1; copy-move g2NN 0.5, 8 inliers, correlation 0.8),
   all measured in M4-06.
5. **ADR-0021 s6:** `aigen.py` reads open generator watermarks (SD v1, SDXL, FLUX) and gives
   `WATERMARK_AI`, counted exactly as `META_AI` (outside corroboration, conflict pairs); the
   original "metadata/C2PA" part of `aigen.py` is dropped as intake's job. Alternative: matches
   as `detector` items without a tag.
6. **ADR-0021 s7:** detector plugins as local commands in a manifest the person writes,
   `network: true` behind `--allow-upload`, nothing bundled.
7. **ADR-0022 s1:** `minorHumanEdits` no longer keeps `C2PA_CAPTURE`.
8. **ADR-0022 s2:** `compositeSynthetic` gives `C2PA_AI_EDIT` (its IPTC definition requires a
   generative AI element); `composite`, `compositeCapture` block capture with no AI tag.
9. **ADR-0022 s3:** a malformed action template withholds tags (B-153).
10. **M4-10:** the 23 provenance questions from M3 are decided in a separate [ARCH] task, not
    in this kickoff (the leanings in its spec are a first reading).
11. **M4-09:** `K` stays 4; `srcset` and `data-src` pictures come after `<img src>`.
12. **B-129:** decided by the maintainer on 2026-11-06: API mode stays unverified, as
    `docs/DATA-SOURCES.md` states; no TinEye key is bought.

## Outcome

- ADRs 0021 and 0022 proposed; specs M4-01 to M4-10 `ready` (M4-07 to M4-10 new); PLAN order and
  M4-04 renamed; 31 backlog items placed or decided (B-129 by the maintainer); ideas I-011 to
  I-013; DATA-SOURCES, ARCHITECTURE and the ADR index updated.
- Two `reviewer` passes: six blocking findings in total, all fixed ("Review before the PR").
- Also in this PR, at the maintainer's request (2026-11-06): `cv.iptc.org` and `iptc.org` on the
  `irr-dev` allow list, the IPTC terms read from the source (ADR-0022 context); the host list of
  record `scripts/dev/allowed-hosts.txt` with `scripts/dev/check_network.sh`, run by the
  session-start hook in cloud sessions (tests `tests/test_check_network.py`), and DEV-SETUP
  section 1; `finish-task` no longer carries `disable-model-invocation`, so `/next-task` can run
  it again (`next-task` keeps it).
- The maintainer answered every question on 2026-11-06 ("Maintainer's answers"); recorded with ADR-0023 in M4-10's PR.

## Follow-ups

- `cdn-lfs.huggingface.co` (on the allow list) answers the proxy with 502 from the cloud session
  (upstream failure, not a refusal); check whether Hugging Face still serves files from it before
  M4 needs a model download (none planned: ADR-0021 bundles no model).
