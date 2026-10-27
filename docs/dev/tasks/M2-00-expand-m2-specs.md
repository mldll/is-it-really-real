# M2-00: [ARCH] Expand M2 specs

- Status: done
- Tags: [ARCH]
- Depends on: M1-99
- Read first: `docs/dev/tasks/README.md` ("Milestone kickoff tasks"), `docs/EVIDENCE-RULES.md`,
  `docs/decisions/0005-ci-system-tools.md`, `docs/decisions/0006-windows-runtime-support.md`,
  `docs/DATA-SOURCES.md`, `docs/dev/PLAN.md` (backlog)

## Goal

Every M2 task has a `ready` spec with exact interfaces and testable criteria; decisions that
change architecture, evidence rules or CI are written as ADRs for the maintainer to approve;
every backlog item targeted at M2-00 or an M2 task is placed in a task.

## Deliverables

- ADRs (all `proposed`): 0010 CI system tools, 0011 output ledger, 0012 predicate errors make
  the verdict `UNVERIFIED`, 0013 C2PA and metadata gates.
- Specs: M2-01 to M2-12 (M2-09 to M2-12 are new tasks), this spec.
- `docs/dev/PLAN.md`: new tasks and their order, backlog ticks with pointers, B-046.
- `docs/dev/IDEAS.md`: I-002, I-003.
- `docs/DATA-SOURCES.md`: re-verified local tools and libraries for M2.

## Decisions

### Task list and order

New tasks keep the existing IDs stable (durable docs and ADRs name M2-01 and M2-08):

| Order | Task | Why there |
|---|---|---|
| 1 | M2-09 CI system tools | before any M2 test needs a tool (ADR-0010) |
| 2 | M2-10 Output ledger, recording side | scripts write through it from the start; no rule change |
| 3-8 | M2-01 to M2-06 | hashes, metadata, C2PA, JPEG fingerprint, keyframes, intake |
| 9 | M2-11 Board accepts only traced outputs | ADR-0011; EVIDENCE-RULES PR |
| 10 | M2-12 Board rules for the first predicates | ADR-0012, ADR-0013 sections 5-8; EVIDENCE-RULES PR |
| 11 | M2-07 Intake gate predicates | needs intake and both board changes; finalises section 7 of the rules (PR waits for the maintainer) |
| 12 | M2-08 [MAINTAINER] validation | needs the predicates |

M2-11 and M2-12 change `docs/EVIDENCE-RULES.md`, so their PRs wait for the maintainer; with the
ADRs approved at this review, that approval is a check that the text matches the ADRs.

### Backlog items placed

| Item | Decision | Task |
|---|---|---|
| B-011 Node 24 actions | `checkout@v7`, `setup-uv@v10` | M2-09 |
| B-012 winget hints on real Windows | first step of the runbook | M2-08 |
| B-014 outputs tied to script runs | ledger + subject tracing; no re-run at verdict for intake/keyframes (ADR-0011 decision 7) | M2-10, M2-11 |
| B-016 tag-bearing pointers | only inside `/result`; intake tags only at `/result/files/<i>` | M2-12, M2-07 |
| B-018 conflict check and kinds | conflict tags count on items of every kind | M2-12 |
| B-020 predicate errors | verdict `UNVERIFIED` with a note (ADR-0012) | M2-12 |
| B-022 `init` vs intake order | `board.py init` first, `intake.py` second; `init` unchanged | M2-06 |
| B-024 invented families | `computed` items citing one output form one group; families declared per schema | M2-11 |
| B-033 capture time/place vs claim | signed values must match the claim value | M2-07 |
| B-035 `GATES_CHANGED` across versions | no re-tag command; message names the cause | M2-12 |
| B-036 board outputs as `computed` | board schemas are never recorded outputs for evidence | M2-10, M2-11 |
| B-038 `META_AI` self-corroboration | corroboration from another canonical origin; evidence citing `intake.json` must carry origin `subject` | M2-11, M2-12 |
| B-042 rules text vs code | section 4 quotes, section 7 `claim_value`, section 9 note | M2-12 |
| B-044 `GateContext.target` | kept: claims and hypotheses are matched differently | M2-07 (ADR-0013 section 4) |

New backlog items: B-046 (M6-00) whether `report.py` re-runs intake and compares the
gate-relevant fields (ADR-0011 decision 7); B-047 (M3-00) outputs that measure thumbnails or
keyframe PNGs must list the keyframes or intake envelope as an input to trace; B-048 (M6-00)
a very wide time interval or place radius makes `C2PA_CAPTURE` support a claim trivially.

### Reviewer findings applied before the PR

The `reviewer` subagent found six blocking issues in the first draft; all were fixed:
one intake record cited under two families doubled its weight and reached `high` confidence
alone (now one group per cited output, ADR-0011 decision 5); `META_AI` corroboration relied on
agent-typed origins (now a declared origin per schema, decision 6; the second review also closed a `read` item
next to a `computed` one and a second intake run: items citing a subject-only schema form one
group per schema); `C2PA_AI` from any
ingredient would tag a real photo with an AI component (now the `parentOf` provenance chain,
ADR-0013 section 2); ffmpeg could follow playlists to the network and write unbounded frames
(now forced demuxer, `-protocol_whitelist file`, two passes with bounded output, M2-05); a
no-network test patched Python sockets although c2pa-rs is native (now a local HTTP server
that must see no request, M2-03); strings from files and manifests were stored as plain `str`
(now strict patterns or `UntrustedText`, hidden characters stripped in `intake.md`). Most
non-blocking findings were applied too (rules and trust-list hashes checked by the predicate,
the `GATES_CHANGED` interaction in ADR-0012, Chocolatey fallback, ImageHash marker, explicit
pixel check, per-Reader c2pa settings).

### Ideas

- I-001 (alias table): stays parked; its trigger is M3-00 onwards.
- I-002 (trusted capture time contradicts a claim) and I-003 (signed AI composite as a
  manipulation signal): new, parked, triggers in M2-08, M3-00, M4-00.

### Judgement calls in the specs

- Own pHash/dHash with numpy, parity-tested against ImageHash (dev only): ImageHash pulls in
  scipy and PyWavelets, whose current releases need Python >= 3.12 (M2-01).
- c2pa-python pinned exactly, to the newest release with Windows and Linux wheels: 0.38.1 and
  0.38.2 (October 2026) ship no Windows wheel and no sdist (M2-03).
- Verified offline with c2pa-python 0.38.0 on 2026-10-27: a test CA generated with
  `cryptography` signs fixtures; without it as an anchor they read `Valid` +
  `signingCredential.untrusted`, with it `Trusted`. So C2PA tests need no committed media or
  certificates, and the trust seam is a function parameter only (M2-03).
- exiftool minimum version 12.38 (file-name pipe fix); the fixed versions of the two CVEs
  could not be re-checked from the cloud session (exiftool.org and NVD do not resolve) and are
  verified in M2-02.
- `intake.md` renders every external string in a single-line code span (M2-06).
- The IPTC vocabulary pages (`cv.iptc.org`) and the C2PA specification site did not resolve
  from the cloud session; the source-type sets come from the c2pa SDK's enum and are verified
  against IPTC in M2-03.

### Questions for the maintainer

1. ADR-0010: approve the CI approach, and the Chocolatey packages `exiftool` and `ffmpeg` as the
   Windows source (versions to be named in M2-09's PR).
2. ADR-0013 section 2: a signed composite with AI elements gets no tag (neither AI-generated
   nor capture). Alternative: count it as `C2PA_AI`.
3. ADR-0013 section 4: no tolerance around the claimed interval for signed capture times.
4. ADR-0013 section 7: `META_AI` corroboration must come from outside the file (a page,
   account or service); today another group from the same origin is enough.
5. ADR-0011 decision 5: everything measured on the subject by one schema (all of `intake.json`,
   however it is cited) counts once per target and direction, and other `computed` items count
   once per cited output. This narrows Q4 of the walkthrough (one origin counts once per method)
   for measurements of the subject; for outside sources Q4 is unchanged.

### Maintainer decisions (2026-10-27)

- ADRs 0010, 0011, 0012 and 0013 accepted.
- Q1 approved: Chocolatey `exiftool` and `ffmpeg` for Windows CI (versions approved in M2-09).
- Q2: a signed generative edit gets no tag in M2 (option 1). Direction for M3-00: a gate tag
  `C2PA_AI_EDIT` that satisfies the `MANIPULATED` gate (option 2), recorded in ADR-0013
  section 2, backlog B-049 and idea I-003 (taken up). Background: IPTC, Google and Meta
  separate "created with AI" from "edited with AI"; TikTok labels only significant AI edits;
  the EU AI Act code of practice reserves "fully AI-generated" for content without human
  elements.
- Amendment approved: `META_AI` from a manifest counts only an AI source type on a
  `c2pa.created` action; a generative edit in an untrusted or failed manifest is not `META_AI`
  (ADR-0013 section 3, M2-07 table and criterion 2).
- Q3 approved: no tolerance around the claimed interval for signed capture times.
- Q4 approved: `META_AI` corroboration from another canonical origin.
- Q5 approved: subject measurements count once per schema (narrows walkthrough Q4 for them).

## Outcome

Four proposed ADRs (0010-0013), `ready` specs for M2-01 to M2-12 (four new tasks: M2-09 CI
tools, M2-10 ledger recording, M2-11 traced outputs, M2-12 board rules), PLAN order and
backlog placement (14 items ticked, B-046 to B-048 added), ideas I-002 and I-003, re-verified
DATA-SOURCES rows. Three reviewer rounds; all blocking findings fixed (see above). No code.

## Follow-ups
