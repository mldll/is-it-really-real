# Data

Small static tables used by the scripts. Every file listed here must name its source and licence.

| File | Source | Licence | Used by |
|---|---|---|---|
| `ai-metadata.json` | Closed rule list of ADR-0013 section 3 (project data). The AI-generated digital source type term and its URI form follow the IPTC Digital Source Type vocabulary, <http://cv.iptc.org/newscodes/digitalsourcetype/> (terms checked on 2026-10-27 against the 18 types the C2PA SDK knows, ADR-0013 "Context"; the IPTC site could not be reached from the cloud session on 2026-10-28). Changing it changes `ai_rules_sha256` and therefore tags (ADR-0013 section 8) | project (MIT); IPTC NewsCodes vocabulary terms used as identifiers | `irr_common/metadata.py` (`intake.py`) |
| `c2pa/C2PA-TRUST-LIST.pem`, `c2pa/C2PA-TSA-TRUST-LIST.pem` | C2PA Trust List and C2PA TSA Trust List, <https://github.com/c2pa-org/conformance-public/tree/main/trust-list>; snapshot commit, date and sha256 in `c2pa/README.md`. Changing them changes `trust_list_sha256` and therefore tags (ADR-0013 section 8) | CC BY 4.0, C2PA (attribution in `c2pa/README.md`) | `irr_common/c2pa_trust.py` (`irr_common/c2pa_read.py`, intake, M2-07 predicates) |
| `c2pa/source-types.json` | The digital source-type sets of ADR-0013 section 2 (project data), as IPTC Digital Source Type URIs | project (MIT); IPTC NewsCodes URIs used as identifiers | M2-07 gate predicates |
| `search-engines.json` | Search-by-URL templates and upload pages of Google Lens, Bing, Yandex and TinEye as the engines' own pages use them (project data; checked 2026-10-31 from published usage, the engines are not reachable from cloud sessions; re-checked in M3-08). Links only: the skill never automates these pages (ADR-0014) | project (MIT); URLs of the engines' public pages | `revsearch.py links` |
