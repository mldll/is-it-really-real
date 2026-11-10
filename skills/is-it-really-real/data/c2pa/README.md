# C2PA trust data

Trust anchors and source-type sets used to read C2PA manifests
([ADR 0013](../../../../docs/decisions/0013-c2pa-and-metadata-gates.md)). Bundled with the skill
and never fetched at run time: a refresh is a skill release, and it changes the
`trust_list_sha256` that intake records (ADR-0013 section 8). Only
`scripts/irr_common/c2pa_trust.py` reads the PEM files.

| File | sha256 | Source |
|---|---|---|
| `C2PA-TRUST-LIST.pem` | `b3949271a07b007e92ef1d18050b55388f5e0d2686a16fd864176c48421af8ae` | C2PA Trust List, <https://github.com/c2pa-org/conformance-public/blob/295f13bf4d8f483046f13a32a808a7ca3b1742f9/trust-list/C2PA-TRUST-LIST.pem> (32 certificates) |
| `C2PA-TSA-TRUST-LIST.pem` | `7182cb227c02701be0eebd67ab635fca7f85431c32796fb53b267c657cd2c675` | C2PA TSA Trust List, <https://github.com/c2pa-org/conformance-public/blob/295f13bf4d8f483046f13a32a808a7ca3b1742f9/trust-list/C2PA-TSA-TRUST-LIST.pem> (23 certificates) |
| `source-types.json` | (project data, hashed as `source_types_sha256`) | The source-type sets of ADR-0013 section 2, ADR-0017 section 1 and ADR-0022, as IPTC Digital Source Type URIs (<http://cv.iptc.org/newscodes/digitalsourcetype/>), with the IPTC meaning of the `known_other` terms |

Snapshot: commit `295f13bf4d8f483046f13a32a808a7ca3b1742f9` of `c2pa-org/conformance-public`
(committed 2026-10-28), downloaded 2026-10-28. The files are unchanged byte for byte.

## Licence and attribution

The C2PA Trust List and the C2PA TSA Trust List are published by the Coalition for Content
Provenance and Authenticity (C2PA) in `c2pa-org/conformance-public` under the Creative Commons
Attribution 4.0 International licence (CC BY 4.0,
<https://creativecommons.org/licenses/by/4.0/>). They are redistributed here unmodified.
`source-types.json` is project data (MIT); the IPTC NewsCodes URIs are used as identifiers, and
its `notes` quote the IPTC definitions of the `known_other` terms (IPTC Digital Source Type
vocabulary, CC BY 4.0, <http://cv.iptc.org/newscodes/digitalsourcetype/>, © IPTC).

## How the lists are used

- `C2PA-TRUST-LIST.pem` is passed to the C2PA SDK as the manifest (claim signer) anchors and
  `C2PA-TSA-TRUST-LIST.pem` as the time-stamping anchors. The accepted extended key usages are
  `id-kp-emailProtection` (1.3.6.1.5.5.7.3.4) and `id-kp-documentSigning` (1.3.6.1.5.5.7.3.36);
  the C2PA Certificate Policy requires one of them in every claim signing certificate.
- c2pa-rs 0.91.0 checks a certificate against every configured anchor set, whatever its kind,
  and always accepts the time-stamping key purpose. A certificate issued under a TSA-list CA
  can therefore sign a manifest that reads `Trusted`. 16 of the 23 TSA-list entries are roots
  that are on the C2PA Trust List as well; the others are time-stamping intermediates of the
  same CAs and NETLOCK's TSA CA. `tests/test_irr_common_c2pa.py` records this SDK behaviour.
  Accepted by the maintainer on 2026-10-28; an own check of the signer certificate is the
  option if a strict separation is needed later. A check of the list named in the SDK's
  explanation text was rejected: 16 of the 23 TSA entries are also on the C2PA list, and the
  SDK keeps anchor sets in hash-set order, so the named list would vary between runs.
- OCSP is off: a listed signer whose certificate was revoked after this snapshot stays trusted
  until the lists are refreshed.

## Source-type sets

`source-types.json` (version 2, ADR-0022) holds five sets of full IPTC URIs:

- `ai_generated`: `trainedAlgorithmicMedia` (a `c2pa.created` with it can give `C2PA_AI`);
- `ai_involved`: that plus the generative edits `compositeWithTrainedAlgorithmicMedia` and
  `compositeSynthetic` (on the provenance chain they give `C2PA_AI_EDIT`, never `C2PA_AI`);
- `capture` and `capture_compatible`: `digitalCapture`, `computationalCapture` (every source
  type of a store must be capture-compatible for `C2PA_CAPTURE`);
- `known_other`: `composite`, `compositeCapture`, `humanEdits` and the retired
  `minorHumanEdits` (retired by IPTC on 2024-09-17 in favour of `humanEdits`), informational.
  They block `C2PA_CAPTURE` and give no AI tag, as every unlisted type does; `notes` gives each
  one's IPTC definition, which `intake.md` shows. No gate reads the set or the notes.

Intake records the sha256 of the file's bytes as `tools.source_types_sha256`; the intake
predicate gives no tags from a record whose value is missing or differs from the installed
file, so a change to the sets under a run is `GATES_CHANGED`. The IPTC definitions were read on
2026-11-06 (ADR-0022) and re-read on 2026-11-10 (M4-08, unchanged); a refresh re-reads the
vocabulary and is a skill release.

## Interim trust list: not bundled

Decided in task M2-03 and approved by the maintainer on 2026-10-28; kept by ADR-0017 section 7
(M3-00) after the M2-08 real-file results (`docs/VALIDATION.md`): the ITL would not change the
expired OpenAI sample, and only one real file (an Adobe export) read `Valid`. Revisited with
the M6-05 counts (backlog B-087).

The C2PA interim trust list (ITL, the "known certificate" lists used by the Content
Credentials Verify site) was frozen on 1 January 2026 and superseded by the lists above
(<https://github.com/contentauth/opensource.contentauth.org/blob/11028e12fe5bd15e093b1eae5121c9f7f243ad3b/docs/conformance/trust-lists.mdx>).
Its files are published in `contentauth/verify-site` (`static/trust/anchors.pem`,
`allowed.pem`, `store.cfg`, last changed 2026-06-23) under that repository's Apache-2.0
licence, which would allow redistribution. They are not bundled, for three reasons:

1. C2PA asks validators that still consult the ITL to distinguish credentials signed under it
   from those of conforming products. One merged anchor set cannot, and the intake result has
   no field for it.
2. `allowed.pem` is a list of end-entity certificates, many of them issued to named
   individuals; bundling it would put personal data into the repository.
3. The ITL anchors mix time-stamping CAs and general-purpose roots admitted by
   self-assertion (for example "Microsoft Identity Verification Root Certificate Authority
   2020"), which under the SDK behaviour above would widen trust further.

Consequence: media signed before the conformance programme (earlier cameras, editors and
generators on the ITL) reads `Valid` with `signingCredential.untrusted` and gets no C2PA gate
tag. In M2-08, three signed sources read `Trusted` (all Google's) and one only `Valid` (an
Adobe Photoshop export), so this cost is real but was not measured on ITL-signed media.
