# M9-05: Claims-mode origins: influence-network lists and the input's own origin

- Status: done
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

- A domain is a registrable domain, or an exact host on a shared host (as `factcheckers.json`; exact hosts refused
  since the maintainer's decision of 2026-12-19, see Decisions); sorted, unique,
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
   (The maintainer's decision of 2026-12-19 adds two archives and three proxies to section 5 in both modes: a copy
   there is read as its site in media mode too; see Decisions.)
7. The evidence-auditor finds no way to count a listed domain or the input's origin as a supporting gate.

## Out of scope

Near-identical text (M9-06); the report's wording (M9-08); any other list (CheckFirst needs the maintainer's
permission); domain age and domain ratings (ideas I-034, I-035).

## Decisions

- **Source re-read (2026-12-19).** The English PDF was downloaded in this session and its text taken with
  `pdftotext -layout`: annex 1 gives 193 rows (one name, `dneprodzerzhinsk-news[.]ru`, cut at its hyphen onto the
  next line). The SGDSN legal notice (`/mentions-legales`) still reads "les contenus de ce site sont proposés sous
  licence etalab-2.0" unless a third party's rights are stated. `retrieved` is 2026-12-19. All 194 domains are
  registrable domains under the bundled Public Suffix List (`lenta.kharkiv.ua` too: `kharkiv.ua` is a suffix).
- **File shape.** The spec's example plus: a published list's `title`, `published` (2024-02-12, the PDF's date) and
  `attribution` (the required wording), which the model requires of every list but `project` and forbids on it;
  a citation's `publisher` (`DFRLab`), so the report (M9-08) can say "named by DFRLab"; the network's name is
  "Portal Kombat (the Pravda network)", as the Interface states. The model (`irr_common/networks_model.py`,
  pydantic) checks the order, uniqueness, case, known lists and the citation rule; `origin.py` loads it once and
  reports a malformed file as a broken install.
- **`refresh_networks.py`** reads the `pdftotext -layout` text of annex 1 (rows with a defanged name, a date and
  `Yes`/`No`, between the "ANNEX 1" and "ANNEX 2" headings), joins a name cut at a hyphen, and needs `--retrieved`
  (a date from the clock would break byte-identical output). Creation dates and active flags are not kept.
- **`network:<id>` is an origin form everywhere** (`normalize_origin`), checked only for its spelling, so a board
  still loads after a list changes; the board derives it in claims mode only, and in media mode a typed one is an
  `ORIGIN_MISMATCH` where a `domain:` origin is derived.
- **Beyond the derived origin (criterion 7).** At verdict time an item is the network's also when its own origin is
  a listed site's `domain:` key (typed by the agent where the board derives none) or, for a supporting item, when
  any origin merged with its own is a listed site's (a site serving a listed site's page; the canonical key of a
  merge set is its smallest member, which need not be the listed one). Contradicting items read their own origin
  only, as merges do.
- **The input's origin** is `input.origin` (the final URL's domain after `input set`) and the domain of the input's
  URL as given (they differ after a redirect to another domain; ADR-0036 section 4 rule 2 names "the domain of the
  input's URL"), each with its canonical origin after merges, and `network:<id>` when either is listed; a pasted
  text without a URL has none. EVIDENCE-RULES 11.5 and I28 state both.
- **Notes and `network_sources`.** `not counted: <list> lists <domain> as part of <network>: E<n> adds no weight
  and counts for no gate`; a project entry adds `(from DFRLab, "Pravda in the pipeline", 2026-04-08)`; an item
  stored as `network:<id>` whose domain `check` did not trace names the origin instead; input-origin notes list
  every supporting item of the input's origin (each one loses its weight, not only gate items). `network_sources` items carry `evidence`, `domain`, `network`, `network_name`, `lists`
  (names) and `cited`; `check` fills them (`RunFacts.network_sources`) from the URL the origin was derived from.
- **No weight (decided by the maintainer on 2026-12-19, in this session).** The auditor showed that a listed page
  at strength 20 lifted two weak independent sources (ratio 2.25) to `SUPPORTED`, and the input's own site did the
  same. Asked with that use case, the maintainer chose "no weight": an item of a listed network adds no weight in
  either direction, and a supporting item of the input's own origin adds none (a contradicting one still counts).
  `board_rules_claims._weighed` rescores the board without them, as for withdrawn items; recorded in ADR-0036
  ("Amendment (2026-12-19, M9-05)"), 11.5 and I28.
- **Archives, proxies and exact hosts (decided by the maintainer on 2026-12-19, in this session: "Fix in M9-05").**
  The auditor read a listed page through Arquivo.pt, the Library of Congress archive, the AMP cache, Google's AMP
  viewer and translate.goog (each a second, unlisted origin), and showed that an exact-host entry was matched by a
  fetched page but not by an origin resolver's `domain:` origin or a merge. The maintainer added the two archives
  and three proxies to section 5's closed list in both modes (ADR-0025 amendment A7) and chose to refuse exact-host
  entries until every lookup can match one: `origin._network_table` stops as a broken install, and
  `refresh_networks.py` refuses an annex row below a registrable domain. `network_origin` reads `domain:` origins
  only. The M5-06 attack on proxies and other archives now holds for the three added forms; the UK Government Web
  Archive, Wikiwix and reader proxies stay a strict xfail.
- **Second audit (2026-12-19).** The evidence-auditor found two holes in the new forms, both fixed here as
  readings of rules already decided, not new rules: an open redirect through translate.goog
  (`a-org.translate.goog/out?url=https://b-org.translate.goog/story`) merged two sites, since the target is named
  only by the copy's host label; `board_evidence.open_redirect` now also reads a copy's literal host (ADR-0025
  section 5, B-162). And a `\` in a copy's archived URL (`https://pravda-fr.com\@b.org/a`) moved its host to `b.org`
  under `urlsplit`; `origin._capture` reads `\` as `/`, as the URL Standard and ADR-0025 section 5 do (this also
  closes it for the Wayback Machine and archive.today copies, where it predated M9-05). Open questions from the
  audit are in Follow-ups.
- **A nested copy without a scheme.** `archived_url` took any inner capture containing `://` as having a scheme, so
  `google.com/amp/s/web.archive.org/web/<t>/https://<site>` stopped at `web.archive.org/...`; it now checks for a
  scheme at the start (`_SCHEME_RE`). Found by a test of the new forms; the same fault applied to an archive.today
  `/o/<id>/` copy of a schemeless Wayback URL.
- **Documents.** EVIDENCE-RULES section 5 (the form), 11.5 (both rules, the notes, a list change) and 11.6
  (`network_sources`), invariant I28; DATA-SOURCES (the claims table: VIGINUM bundled, the project list,
  CheckFirst not bundled); LIMITATIONS (lists are snapshots; a limit decided in ADR-0036, Consequences);
  DEV-SETUP (how to refresh); `data/README.md` (the row).

## Outcome

`data/influence-networks.json` bundles VIGINUM's 193 Portal Kombat domains (Etalab 2.0, attributed) and the
project-written `news-pravda.com` (cited from DFRLab), rebuilt byte-identically by `scripts/dev/refresh_networks.py`.
In claims mode a listed site's page is the origin `network:portal-kombat`; its items are no gate and add no weight in
either direction, and supporting items of the input's own origin are no gate for `SUPPORTED` and add no weight. The
verdict's notes attribute each flag to its list, and `network_sources` carries the list, domain and citation for the
report. Section 5's closed list gained Arquivo.pt, the Library of Congress, the AMP cache, Google's AMP viewer and
translate.goog (both modes). Tests: `tests/test_networks.py`, `tests/test_board_claims_networks.py`,
`tests/test_origin_proxy_forms.py`, `tests/adversarial/test_board_m9_05_attacks.py` (the auditor's attacks).

## Follow-ups

- A page that holds the input text is the input's origin (ADR-0036 section 4 rule 2): with near-identical text in
  M9-06 (kept as a strict xfail in `tests/adversarial/test_board_m9_05_attacks.py`).
- Other web archives and proxies (the UK Government Web Archive, Wikiwix, reader proxies such as `r.jina.ai`) are
  still a second origin (strict xfail in `tests/adversarial/test_board_m5_06_attacks.py`): a rule question for the
  maintainer when a real case needs one.
- Check the forms of Arquivo.pt, the Library of Congress archive, the AMP cache, Google's AMP viewer and
  translate.goog against each service's documentation (`docs/DATA-SOURCES.md` records them as unchecked), by M9-11.
- Google's AMP viewer is read on `google.com` and `www.google.com` only; its country domains (`google.de/amp/s/...`)
  are still a second origin: with the other archives and proxies above.
- `board.py rank` and `show` apply 11.5's weights in claims mode (they still weigh listed and input-origin items;
  the open judgement mode ranks from them), by M9-08: decided by the maintainer on 2026-12-19 as a follow-up, not
  part of M9-05; verdicts already apply them.
- Arquivo.pt's `/textextracted?m=<URL>/<timestamp>` stays a stated gap (decided by the maintainer on 2026-12-19;
  strict xfail in `tests/adversarial/test_board_m9_05_attacks.py`): added when a real case needs it, after checking
  Arquivo.pt's documentation.
- Minor, from the second audit: an item both listed and of the input's origin gets two notes (both true); Google's
  `/AMP/` and `/amp/S/` spellings are not read.
- Exact-host entries in a network list: supported only once origin resolvers and merges can match a host (needed
  if a later list names a site on a shared host such as `blogspot.com`).
- The report (M9-08) words the `not counted:` notes and `network_sources` for a reader.
