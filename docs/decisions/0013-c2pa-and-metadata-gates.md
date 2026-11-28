# 0013. C2PA tags need a trusted signer; intake tags are computed per subject file; the conflict check reads every kind

- Status: accepted
- Approved: maintainer, 2026-10-27, with the amendments in sections 2 and 3 (generative edits)
- Amended by: [ADR-0017](0017-intake-gate-revisions.md) (sections 1-4: capture-compatible types, clean stores, agreeing times, `C2PA_AI_EDIT`; `Invalid` also covers an expired certificate without a time stamp)
- Amended by: [ADR-0022](0022-intake-source-type-and-template-revisions.md), 2026-11-06 (section 2:
  source-type sets, malformed action templates)
- Date: 2026-10-27
- Amended by: [ADR-0029](0029-open-notes-and-two-origin-ai.md), 2026-11-23 (section 7: an
  unsigned AI signal needs supporting gate items from two distinct origins, one outside, instead
  of an outside origin that no AI-tag carrier has)
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md), 2026-11-25 (this ADR's section 4: the signature time
  of a capture manifest that signs no capture time matches a time claim as an upper bound,
  ADR-0030 section 6; an item citing an intake record on a time or place claim is clamped to
  strength 2 unless the record shows the claim's value in the item's direction, ADR-0030
  sections 7 and 12; implemented by M6-20 and M6-22)

## Context

M2 adds the first production gate predicates: `C2PA_CAPTURE`, `C2PA_AI` and `META_AI` from
`irr.intake/1` (EVIDENCE-RULES section 7, whose conditions "are finalised in the milestone's
`-00` spec"). These tags carry the most weight on the board: `C2PA_AI` alone satisfies the
`AI_GENERATED` gate, `C2PA_CAPTURE` satisfies `AUTHENTIC_CAPTURE` and replaces the second origin
for a `SUPPORTED` time or place claim (8.2), and any of them takes part in the conflict check.
Several backlog items are due with the first predicate: B-016 (pointers), B-018 (conflict check
and evidence kinds), B-033 (capture time and place against the claim), B-035 (`GATES_CHANGED`
between skill versions), B-038 (`META_AI` corroborated by its own file), B-044
(`GateContext.target`).

Facts checked on 2026-10-27 with c2pa-python 0.38.0 (c2pa-rs SDK 0.91.0), offline:

- A manifest signed with a certificate from a CA generated on the spot (about 40 lines of
  Python with `cryptography`) reads as `validation_state: "Valid"` with the failure code
  `signingCredential.untrusted`. With that CA configured as a trust anchor
  (`trust.trust_anchors`, `trust.trust_config` with the email-protection and document-signing
  key purposes) the same file reads as `"Trusted"`. A third state, `"Invalid"`, marks a broken
  signature or binding. Anyone can therefore produce a `Valid` manifest that declares a camera
  capture or an AI source.
- Reading fetches remote manifests by default (`verify.remote_manifest_fetch: true`); OCSP
  fetching is off by default (`verify.ocsp_fetch: false`).
- The C2PA conformance program publishes a C2PA Trust List and a separate TSA Trust List
  (`github.com/c2pa-org/conformance-public`, `trust-list/`, CC BY 4.0).
- The SDK knows 18 digital source types (IPTC vocabulary), among them `digitalCapture`,
  `computationalCapture`, `trainedAlgorithmicMedia`, `compositeWithTrainedAlgorithmicMedia`,
  `algorithmicMedia` and `compositeSynthetic`.

## Decision

### 1. C2PA tags only for a trusted signer

`C2PA_CAPTURE` and `C2PA_AI` need `validation_state == "Trusted"` against trust lists bundled
with the skill (`skills/is-it-really-real/data/c2pa/`, C2PA Trust List and TSA Trust List, with
source URL, snapshot date, sha256 and licence), never fetched at run time. Reading runs with
`remote_manifest_fetch` and `ocsp_fetch` off, so intake never uses the network. A `Valid` but
untrusted or an `Invalid` manifest yields no C2PA tag; what it declares is treated like unsigned
metadata (section 3). Whether the older C2PA interim trust list must be bundled too (signers
from before the conformance program, for example earlier cameras and generators) is decided in
task M2-03 after checking its status and licence; task M2-08 records which real files reach
`Trusted`.

### 2. Conditions of the C2PA tags

Source-type sets, kept in `data/c2pa/source-types.json` with the IPTC URIs:

- *AI-generated:* `trainedAlgorithmicMedia`.
- *AI-involved:* AI-generated plus `compositeWithTrainedAlgorithmicMedia`.
- *Capture:* `digitalCapture`, `computationalCapture`.

The *provenance chain* of a file is the active manifest, then its `parentOf` ingredient's
manifest, then that manifest's `parentOf` ingredient, and so on (at most 16 links), as long as
each manifest on it has no validation failure. Its *root* is the last manifest reached.
`componentOf` and `inputTo` ingredients are not on the chain: they are parts placed into the
picture or inputs to a process, not earlier versions of it.

`C2PA_AI`: trusted manifest store whose chain is complete (every link valid, ending in a
manifest without a `parentOf` ingredient) and whose root has a `c2pa.created` action with an
AI-generated source type. A generated picture that was later edited by a trusted editor keeps
the tag; a real photo into which an AI component was placed, or that lists an ingredient whose
own manifest fails validation (for example a self-signed one), does not.

`C2PA_CAPTURE`: trusted manifest store whose active manifest has a `c2pa.created` action with a
capture source type, and no AI-involved source type in any action of the active manifest or of
any ingredient manifest (whatever its relationship); for a claim target also the value match
of section 4. An AI-involved type in a `componentOf` ingredient therefore blocks the capture
tag without giving `C2PA_AI`.

**Generative edits of an existing picture** get neither tag in M2: they are not a camera
capture, and calling the whole picture AI-generated would overstate it. Signing tools record
such an edit in two ways, and both count as a generative edit: (a) any action with the source
type `compositeWithTrainedAlgorithmicMedia` (IPTC label "Edited using Generative AI"), and (b) an
action other than `c2pa.created` (for example `c2pa.edited`) with the source type
`trainedAlgorithmicMedia`. Intake reports them in `intake.json` and `intake.md` as "edited
using generative AI (signed)".

This follows current practice: IPTC, Google and Meta label "created with AI" and "edited with
AI" separately, TikTok labels only significant AI edits, and the EU AI Act code of practice
reserves its "fully AI-generated" mark for content without human-created elements. In this
project's verdict model a real capture that was altered is `MANIPULATED`, not
`AI_GENERATED`.

**Direction for M3-00 (approved by the maintainer on 2026-10-27):** a trusted generative edit
becomes a gate tag of its own, `C2PA_AI_EDIT`, produced from `irr.intake/1` and accepted by
EVIDENCE-RULES 8.1 step 3 as a `MANIPULATED` gate next to `LOCAL_EDIT`. Its condition: a
`Trusted` store in which an action on the provenance chain records a generative edit, (a) or
(b) above, and no failure on the chain. M3-00 decides the remaining details together with
`LOCAL_EDIT`: whether a recorded region of interest or the size of the edit matters, and how
`C2PA_AI_EDIT` interacts with `C2PA_CAPTURE` in the conflict check. Until then the edit only
blocks `C2PA_CAPTURE` (backlog B-049, `docs/dev/IDEAS.md` I-003).

### 3. `META_AI`

`META_AI` when the file's own metadata declares AI generation, by one of a closed list of rules
kept in `data/ai-metadata.json`:

- XMP `Iptc4xmpExt:DigitalSourceType` with an AI-generated source type (full IPTC URI or bare
  term);
- PNG text chunk `parameters` containing both `Steps:` and `Sampler:` (the format of common
  diffusion front-ends);
- PNG text chunks `prompt` and `workflow` that both parse as JSON objects (node-based
  front-ends);
- a C2PA manifest store that is not `Trusted` (section 1) in which a `c2pa.created` action has
  an AI-generated source type;
- a manifest in a `Trusted` store (an ingredient) that has its own validation failures and a
  `c2pa.created` action with an AI-generated source type: for example a picture made by a generator whose
  certificate is not on the bundled lists, then edited by a trusted editor. The failed link
  keeps `C2PA_AI` away; its declaration still counts like unsigned metadata.

Only creation actions count for manifests (amendment approved by the maintainer on
2026-10-27): a generative **edit** recorded in an untrusted or failed manifest is not `META_AI`.
Otherwise an untrusted AI edit could lead towards `AI_GENERATED` while the same edit with a
trusted signature (section 2) cannot.

Not rules: software names (`Software`, `CreatorTool`), file names, missing camera metadata, or
any list of generator products. They are reported as data, not tagged: a product list would
need upkeep and editing tools write the same fields.

### 4. A capture tag on a claim matches the claim's value (B-033)

For a claim target the `C2PA_CAPTURE` predicate also compares signed values with the claim's
value (`GateContext.claim_value`):

- **Time claim** (`TimeValue`): every signed capture time in the active manifest (the `when`
  of the `c2pa.created` action, and the EXIF assertion's `DateTimeOriginal` with
  `OffsetTimeOriginal`) lies in `[start, end]`; at least one must exist, and a time without a
  time zone does not count. No tolerance: the claim's interval states the imprecision.
- **Place claim** (`PlaceValue` with coordinates): the signed GPS position of the EXIF assertion
  lies within `radius_m` of the claimed point (haversine on a sphere of radius 6 371 008.8 m).
  A place given only by name gets no tag (names are not geocoded).
- **Any other claim** (no value, or kind `event`, `source`, `other`): no tag.

For a hypothesis target (`H:...`) there is no comparison. `GateContext.target` stays in the
predicate context because this rule needs to tell claims from hypotheses (B-044).

### 5. Intake tags are computed per subject file (B-016)

The `irr.intake/1` predicate tags only the object at a pointer `/result/files/<i>`, the whole
record of one subject file, and computes all three tags from it together; any other pointer,
or none, yields no tags and no warning. So a citation cannot select the C2PA part of a file and
leave out the AI metadata that conflicts with it. Generally (all schemas), a pointer outside
`/result` (for example `/params` or `""`) yields no tags. The predicate validates the record
with the intake result model and raises on a malformed record (a predicate error, ADR-0012).
The record must also name a subject file: its `sha256` must appear in the envelope's `inputs`
under `input/`.

### 6. The conflict check reads items of every kind (B-018)

The exception of section 8.0 is widened: the conflict check (8.1 step 1) considers the tags of
every evidence item, whatever its kind, target, direction and strength. A conflict only stops a
verdict, so letting weak items report one costs nothing, while the current rule let the
agent's choice of kind decide whether a signed capture and AI metadata conflict. The strict
xfail `test_signed_capture_and_ai_metadata_stop_the_verdict_whatever_kind_cites_them` becomes a
passing test.

### 7. `META_AI` is corroborated from another origin (B-038)

The corroborating supporting gate item for `H:ai_generated` (8.1 step 2) must have a canonical
origin different from that of every `META_AI` item, not merely another group. All intake
evidence has origin `subject`, so a second reading of the same file (a `read` item quoting
`intake.json`, a `computed` item of family `c2pa`, or an M4 metadata signal) cannot corroborate
it; a page, account or service can. Origins are typed by the agent, so the rule holds only
together with ADR-0011 decision 6: evidence citing `irr.intake/1` must carry origin `subject`.

### 8. Tags change only with the skill version (B-035)

No command re-tags existing evidence. Predicates, source-type tables, AI-metadata rules and
trust lists are part of the installed skill version; a run uses one version. Intake applies
the trust lists and the AI-metadata rules when it runs and records their sha256 in
`intake.json` (`tools.trust_list_sha256`, `tools.ai_rules_sha256`); the predicate yields no
tags from a record made with other lists or rules than the installed ones. So a skill update
under a run changes the recomputed tags, and `check` reports `GATES_CHANGED` with a message
naming that cause and the remedy (start a new run). The same check refuses tags from an intake
run against other trust anchors.

*Amended by ADR-0031 section 1 (2026-11-28):* a second remedy is to run the script that wrote the
cited file again onto a new path, withdraw the item and add it again citing the new record; a
withdrawn item raises no `GATES_CHANGED`. The one version then holds for each active item.

### Where the rules change

Sections 1-5 and 8 are implemented by tasks M2-02 (`data/ai-metadata.json`), M2-03 (trust
lists, `data/c2pa/source-types.json`, the chain data) and M2-07 (predicates, final conditions
in section 7 of the rules).
Sections 5 (generic pointer rule), 6, 7 and 8 change `docs/EVIDENCE-RULES.md` (sections 7, 8.0,
8.1 and 9) and are implemented by task M2-12. Both PRs stay open until the maintainer approves.

## Consequences

- A self-signed manifest gains nothing: it cannot give `AUTHENTIC_CAPTURE` to an AI picture or
  `AI_GENERATED` to a real photo (neither as the active manifest nor as an ingredient), and its
  AI declaration counts like unsigned metadata.
- Media signed under a certificate that is not on the bundled lists gets no C2PA tag even when
  genuine. This false negative is the price of section 1; M2-08 measures it on real files.
- A trusted capture whose signed time or place differs from the claim gives no tag for that
  claim. It is not yet evidence against the claim either (`CONTRADICTED` needs `EARLIER_COPY`,
  `CONTEXT_CONTRA` or `FACTCHECK_MATCH`); `docs/dev/IDEAS.md` I-002 keeps that option.
- AI-generated media with only unsigned metadata reaches `AI_GENERATED` only with a source
  outside the file (section 7), for example the generator's or creator's page.
- The bundled trust lists age; a refresh is a skill release, and listed signers whose
  certificates are later revoked stay trusted until then (OCSP is off).

## Alternatives considered

- **Accept `Valid` manifests (cryptographically intact, any signer).** Rejected: section
  "Context" shows how cheap such a manifest is.
- **Fetch the trust lists or OCSP at run time.** Rejected: intake must run offline and
  deterministically; a list that changes under a run would change tags.
- **Tag `compositeWithTrainedAlgorithmicMedia` as `C2PA_AI`.** Simple, but a news photo with a
  small generative fill would be reported `AI_GENERATED`, the strongest verdict, against the
  "created" versus "edited" split that IPTC, Google, Meta and the EU code of practice make.
- **Add `C2PA_AI_EDIT` as a `MANIPULATED` gate already in M2.** Chosen as the direction, but
  deferred to M3-00, where `LOCAL_EDIT` and the meaning of a manipulation gate are defined.
- **Leave the conflict check on `computed` and `read` items.** Keeps the gap of B-018.
- **Corroborate `META_AI` from any other file.** Blocks the self-quote of B-038 but not a
  second script reading the same metadata (M4 `aigen.py`).
- **`C2PA_AI` from any AI source type in the store.** Simple, but an AI component placed into
  a real photo, or an invalid ingredient manifest, would make the photo `AI_GENERATED`.
- **A re-tag command.** It would let tags change under a board without a new run.
