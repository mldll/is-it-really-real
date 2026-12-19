# M9-05: Claims-mode origins: influence-network lists and the input's own origin

- Status: ready
- Tags: none
- Depends on: M9-04
- Read first: `docs/decisions/0036-claims-mode.md` (section 4 rules 1-2), `docs/EVIDENCE-RULES.md` section 5 and the
  section "Claims mode" (M9-04), `irr_common/origin.py`, `irr_common/board_gates.py` (derived origins),
  `skills/is-it-really-real/data/README.md`, `scripts/dev/refresh_factcheckers.py` (the pattern of a refresh script),
  `docs/DATA-SOURCES.md` ("Claims mode")

## Goal

In claims mode, pages of a known influence network count as one origin per network and never as a gate, and the
input's own source cannot support its claims. Both are derived by the board, so the agent cannot change them. The
first list is VIGINUM's Portal Kombat domain list, bundled only under an open licence.

## Deliverables

- `data/influence-networks.json` (`irr.influence-networks/1`), its row in `data/README.md` (source, licence,
  retrieved date) and its pydantic model; `scripts/dev/refresh_networks.py` (not part of the skill) to rebuild it.
- `irr_common/origin.py`: the origin form `network:<id>`; a function giving the network of a domain.
- The board (claims mode only): derived `network:` origins; the two gate exclusions below; the report lines'
  data (`board.py verdict --json`: `network_sources`).
- `docs/EVIDENCE-RULES.md` (section "Claims mode": origins), `docs/DATA-SOURCES.md` (the claims table),
  `docs/LIMITATIONS.md` (a list is as current as its snapshot; only listed networks are known).
- Tests, and the evidence-auditor's attacks.

## Interface

**The source (checked 2026-12-18 in M9-00).** VIGINUM's technical report "Portal Kombat" (SGDSN, February 2024),
annex 1, "List of identified sites in the 'Portal Kombat' network": 193 domains with their creation date and whether
they were active, written defanged (`pravda-fr[.]com`). English PDF:
`https://www.sgdsn.gouv.fr/files/files/20240212_NP_SGDSN_VIGINUM_PORTAL-KOMBAT-NETWORK_ENG_VF.pdf`. The SGDSN site
states that its contents are under the Licence Ouverte / Etalab 2.0 unless a third party's rights are stated
(none are for the report): redistribution is allowed with attribution ("Source: SGDSN / VIGINUM, Portal Kombat,
February 2024"), recorded in `data/README.md`. `refresh_networks.py --from <text of the annex>` reads a saved text
of the annex (defanged names restored, each checked as a domain); the PDF is not committed. The list is a February
2024 snapshot: it does not hold the later `news-pravda.com` sites.

**A project-written list** (decided by the maintainer on 2026-12-18) covers the later domains: list `project`
("is-it-really-real, from public reports", licence MIT), whose every domain cites the public report that names it
(`"cited": [{"url", "title", "date"}]`) and is written by hand from that report, never copied from a dataset. Its
first entry: `news-pravda.com` (with its subdomains, by the registrable-domain rule), named as the domain of the
Pravda network by DFRLab, "Pravda in the pipeline" (2026-04-08,
`https://dfrlab.org/2026/04/08/pravda-in-the-pipeline/`), checked in M9-00. `refresh_networks.py` rebuilds the
VIGINUM list and keeps the project entries as they are. The report attributes a project entry to its report ("named
by DFRLab (2026-04-08) as part of the Pravda network"). Both lists name one network, `portal-kombat` ("Portal Kombat
(the Pravda network)"): VIGINUM's report places the `pravda-*` sites in it. The stated limit in
`docs/LIMITATIONS.md`: only listed domains are known, and the lists are as current as their sources.
CheckFirst's `pravda-network` repository had no licence on 2026-12-18: none of its data is bundled (M9-00, D7).

```json
{
  "schema": "irr.influence-networks/1",
  "version": 1,
  "networks": [
    {
      "id": "portal-kombat",
      "name": "Portal Kombat",
      "lists": [{"id": "viginum", "name": "VIGINUM (SGDSN)", "url": "...", "licence": "Etalab-2.0", "retrieved": "YYYY-MM-DD"},
                {"id": "project", "name": "is-it-really-real, from public reports", "licence": "MIT"}],
      "domains": [{"domain": "pravda-fr.com", "lists": ["viginum"]},
                  {"domain": "news-pravda.com", "lists": ["project"],
                   "cited": [{"url": "https://dfrlab.org/2026/04/08/pravda-in-the-pipeline/", "title": "Pravda in the pipeline", "date": "2026-04-08"}]}]
    }
  ]
}
```

- A domain is a registrable domain, or an exact host on a shared host (as `factcheckers.json`); sorted, unique,
  lowercase, IDNA (punycode) form. A test checks the shape, the order, that every domain names a known list, and
  that every `project` domain has at least one citation (and only `project` domains have one).
- **Network origin.** In claims mode, an item whose derived origin (section 5 steps 1-3) is `domain:<d>` with `<d>`
  (or the fetched final URL's host, for an exact-host entry) listed gets the origin `network:<id>` instead. A web
  archive copy reads the archived URL's domain (as today), so an archived page of a listed domain is listed too. An
  agent-given origin must equal it (`ORIGIN_MISMATCH`).
- **Never a gate.** An item with a `network:` origin carries its tags but is not a gate item in claims mode; the
  verdict lists them as `not counted: <list name> lists <domain> as part of <network name>`.
- **The input's origin.** An item whose canonical origin (after merges) equals the board's `input.origin` (or
  `network:<id>` when the input's domain is listed) is not a gate item for `SUPPORTED`: `not counted: the input's
  own origin <origin>`. It still counts for `CONTRADICTED`.
- `board.py verdict --json` gains `network_sources`: `[{"evidence": "E3", "domain": "...", "network": "...",
  "lists": ["VIGINUM (SGDSN)"]}]`, sorted by evidence ID, for the report (M9-08).

## Acceptance criteria

1. The source, licence (Etalab 2.0) and attribution of the bundled list are recorded in `data/README.md` with the
   report's URL and date; the project list's licence and its rule (hand-written from a cited public report) are
   recorded too; no CheckFirst data is in the repository.
2. `refresh_networks.py` rebuilds the file from a saved copy of the source list offline (`--from FILE`), and its
   output is byte-identical for the same input.
3. A claims-mode item citing a fetched page of a listed domain (`france.news-pravda.com` included) (also a subdomain of it, and its Wayback copy) gets
   `network:portal-kombat`; two such items from two listed domains are one origin; a given `--origin domain:...` for
   it is refused.
4. Two listed-domain pages and nothing else never give `SUPPORTED` or `CONTRADICTED`, at any strength; the verdict
   lists them as not counted, attributed to the list.
5. Items from the input's origin do not count for `SUPPORTED` and still count for `CONTRADICTED`; with a listed input
   domain the whole network is the input's origin.
6. Media mode is unchanged: the same listed page in a media run keeps its `domain:` origin (the case suite passes).
7. The evidence-auditor finds no way to count a listed domain or the input's origin as a supporting gate.

## Out of scope

Near-identical text (M9-06); the report's wording (M9-08); any other list (CheckFirst needs the maintainer's
permission); domain age and domain ratings (ideas I-034, I-035).

## Decisions

## Outcome

## Follow-ups
