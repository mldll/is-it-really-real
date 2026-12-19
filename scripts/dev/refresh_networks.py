"""Rebuild `data/influence-networks.json` from a saved text of VIGINUM's Portal Kombat annex
(ADR-0036 section 4 rule 1, M9-05).

Usage:
    pdftotext -layout <report>.pdf annex.txt
    uv run python scripts/dev/refresh_networks.py --from annex.txt --retrieved YYYY-MM-DD
        [--out FILE]

Source: VIGINUM (SGDSN), "Portal Kombat: a structured and coordinated pro-Russian propaganda
network" (technical report, February 2024), annex 1, "List of identified sites in the 'Portal
Kombat' network", English PDF at `REPORT_URL`. The SGDSN site's contents are under the Licence
Ouverte / Etalab 2.0 unless a third party's rights are stated (none are for the report):
redistribution with attribution (`ATTRIBUTION`), recorded in `data/README.md`. The PDF is not
committed: save its text (with `pdftotext -layout`, or the annex rows copied by hand) and pass
it with `--from`.

What is read: every row of annex 1 (between "ANNEX 1" and "ANNEX 2" when the text holds them)
that gives a defanged domain (`pravda-fr[.]com`), a creation date and `Yes` or `No`. A name cut
at a hyphen onto the next line is joined. Each name is restored (`[.]` to `.`), lowercased and
checked as a registrable domain under the Public Suffix List (`irr_common.origin`): a host below
one (an exact host on a shared host) stops the script, since the skill refuses such entries
(decided by the maintainer on 2026-12-19). Nothing is fetched. The creation dates and the
active flags are not kept.

The project-written list (`project`, decided by the maintainer on 2026-12-18) is kept as it is
in `--out`: its domains are written by hand from a cited public report, never from a dataset.
The output is byte-identical for the same input, date and project entries.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/is-it-really-real/scripts"))

from irr_common.networks_model import PROJECT_LIST, InfluenceNetworks  # noqa: E402
from irr_common.origin import host_domain  # noqa: E402

DATA_PATH = ROOT / "skills/is-it-really-real/data/influence-networks.json"
REPORT_URL = (
    "https://www.sgdsn.gouv.fr/files/files/"
    "20240212_NP_SGDSN_VIGINUM_PORTAL-KOMBAT-NETWORK_ENG_VF.pdf"
)
ATTRIBUTION = "Source: SGDSN / VIGINUM, Portal Kombat, February 2024"
NETWORK_ID = "portal-kombat"
NETWORK_NAME = "Portal Kombat (the Pravda network)"
LIST_ID = "viginum"
VIGINUM_LIST: dict[str, Any] = {
    "id": LIST_ID,
    "name": "VIGINUM (SGDSN)",
    "licence": "Etalab-2.0",
    "url": REPORT_URL,
    "title": "Portal Kombat: a structured and coordinated pro-Russian propaganda network",
    "published": "2024-02-12",
    "attribution": ATTRIBUTION,
}
PROJECT_LIST_ENTRY: dict[str, Any] = {
    "id": PROJECT_LIST,
    "name": "is-it-really-real, from public reports",
    "licence": "MIT",
}
_ROW_RE = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9.-]*\[\.\][A-Za-z0-9.\[\]-]*)\s+"
    r"(?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})\s+(?P<active>Yes|No)\b"
)
# A name cut after a hyphen, alone on its line: the rest begins the next line.
_CUT_RE = re.compile(r"^\s*(?P<head>[A-Za-z0-9.-]+-)\s*$")
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")


def _annex(text: str) -> str:
    """The text of annex 1 when the text holds its heading, else all of it."""
    start = text.find("ANNEX 1")
    if start == -1:
        return text
    end = text.find("ANNEX 2", start)
    return text[start : end if end != -1 else len(text)]


def parse_annex(text: str) -> list[str]:
    """The restored domains of annex 1's rows, sorted and unique. Raises ValueError for a name
    that is no domain."""
    lines = _annex(text).splitlines()
    joined: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        cut = _CUT_RE.match(line)
        if cut is not None and index + 1 < len(lines):
            joined.append(cut.group("head") + lines[index + 1].lstrip())
            index += 2
            continue
        joined.append(line)
        index += 1
    domains: set[str] = set()
    for line in joined:
        row = _ROW_RE.match(line)
        if row is None:
            continue
        name = row.group("name").replace("[.]", ".").lower()
        if not _HOST_RE.fullmatch(name) or host_domain(name) is None:
            raise ValueError(f"annex row {line.strip()!r}: {name!r} is not a domain")
        if host_domain(name) != name:  # the skill refuses exact-host entries (M9-05)
            raise ValueError(
                f"annex row {line.strip()!r}: {name!r} is a host under {host_domain(name)}, not "
                "a registrable domain; the lists take registrable domains only"
            )
        domains.add(name)
    if not domains:
        raise ValueError("no annex row found (a defanged domain, a creation date, Yes or No)")
    return sorted(domains)


def _project_domains(existing: Path) -> list[dict[str, Any]]:
    """The project-written entries of the current file, as they are (validated)."""
    if not existing.exists():
        return []
    current = InfluenceNetworks.model_validate(json.loads(existing.read_text(encoding="utf-8")))
    kept: list[dict[str, Any]] = []
    for network in current.networks:
        for entry in network.domains:
            if PROJECT_LIST in entry.lists:
                if network.id != NETWORK_ID:
                    raise ValueError(f"project entry {entry.domain} is in network {network.id}")
                kept.append(
                    {
                        "domain": entry.domain,
                        "lists": [PROJECT_LIST],
                        "cited": [c.model_dump() for c in entry.cited],
                    }
                )
    return kept


def build(domains: list[str], retrieved: str, project: list[dict[str, Any]]) -> dict[str, Any]:
    """The file's document: VIGINUM's domains and the project entries, merged by domain."""
    by_domain: dict[str, dict[str, Any]] = {
        d: {"domain": d, "lists": [LIST_ID], "cited": []} for d in domains
    }
    for entry in project:
        found = by_domain.setdefault(
            entry["domain"], {"domain": entry["domain"], "lists": [], "cited": []}
        )
        found["lists"] = sorted({*found["lists"], PROJECT_LIST})
        found["cited"] = entry["cited"]
    rows = []
    for name in sorted(by_domain):
        row = by_domain[name]
        rows.append(
            {
                "domain": name,
                "lists": row["lists"],
                **({"cited": row["cited"]} if row["cited"] else {}),
            }
        )
    lists = [PROJECT_LIST_ENTRY, {**VIGINUM_LIST, "retrieved": retrieved}]
    document = {
        "schema": "irr.influence-networks/1",
        "version": 1,
        "networks": [{"id": NETWORK_ID, "name": NETWORK_NAME, "lists": lists, "domains": rows}],
    }
    InfluenceNetworks.model_validate(document)  # the shape the skill loads
    return document


def dump(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--from", dest="source", type=Path, required=True, help="a saved text of annex 1"
    )
    parser.add_argument(
        "--retrieved", required=True, help="the day the report was retrieved (YYYY-MM-DD)"
    )
    parser.add_argument("--out", type=Path, default=DATA_PATH)
    args = parser.parse_args(argv)
    if not _DATE_RE.fullmatch(args.retrieved):
        parser.error("--retrieved takes a date YYYY-MM-DD")
    try:
        domains = parse_annex(args.source.read_text(encoding="utf-8"))
        document = build(domains, args.retrieved, _project_domains(args.out))
    except (OSError, ValueError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    args.out.write_text(dump(document), encoding="utf-8", newline="\n")
    project = sum(1 for d in document["networks"][0]["domains"] if PROJECT_LIST in d["lists"])
    print(f"{len(domains)} VIGINUM domains, {project} project domains -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
