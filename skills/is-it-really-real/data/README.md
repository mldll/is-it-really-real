# Data

Small static tables used by the scripts. Every file listed here must name its source and licence.

| File | Source | Licence | Used by |
|---|---|---|---|
| `ai-metadata.json` | Closed rule list of ADR-0013 section 3 (project data). The AI-generated digital source type term and its URI form follow the IPTC Digital Source Type vocabulary, <http://cv.iptc.org/newscodes/digitalsourcetype/> (terms checked on 2026-10-27 against the 18 types the C2PA SDK knows, ADR-0013 "Context"; the IPTC site could not be reached from the cloud session on 2026-10-28). Changing it changes `ai_rules_sha256` and therefore tags (ADR-0013 section 8) | project (MIT); IPTC NewsCodes vocabulary terms used as identifiers | `irr_common/metadata.py` (`intake.py`) |
