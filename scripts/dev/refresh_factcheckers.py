"""Rebuild `data/factcheckers.json` from the IFCN signatories list (ADR-0026 section 6, M5-03).

Usage:
    uv run python scripts/dev/refresh_factcheckers.py                      # live, today's date
    uv run python scripts/dev/refresh_factcheckers.py --answer FILE --date YYYY-MM-DD [--out FILE]
    uv run python scripts/dev/refresh_factcheckers.py --trim IN.json OUT.json   # a test fixture

Source: `GET https://ifcn-cop-prod-server-8q9x7.ondigitalocean.app/api/organization/signatories`,
the address the script of <https://ifcncodeofprinciples.poynter.org/signatories> loads
(`docs/dev/DEV-SETUP.md`: the host is a deployment name that may change). The live request goes
through `irr_common.http`. Run it once per milestone, then run the tests: every entry of
`data/factcheck-sites.json` must still be a listed publisher.

What is kept, per organisation with status `Verified Signatory` or `In Renewal`: its `name`,
`status`, `domains` and `languages`. **No personal names**: the answer's
`organization_owner.name`, assessors and ids are never copied.

- `domains`: the registrable domain of `organization_owner.website` (a value without a scheme
  is read as `https://`), plus the review domains of `factchecker-review-domains.json`. On a
  shared host (a registrable domain in the Public Suffix List's private section, or one of
  `SHARED_HOSTS`) the exact host name is kept instead, so other sites on that host are not
  listed; a website on a platform of `PLATFORMS` is dropped and printed, because even its exact
  host would list the whole platform.
- `languages`: ISO 639 codes from `ifcn-languages.json` (the list gives its own ids); an id
  missing there stops the script, so a code is never guessed.

Printed for the maintainer to check: dropped websites, and every publisher whose website domain
contains no word of its name (its reviews may live on another domain: add it to
`factchecker-review-domains.json` with a review URL that shows it).

`--trim` writes the test fixture: every organisation with only the fields this script reads,
each `organization_owner.name` replaced by a placeholder (`Person 1`, ...).
"""

import argparse
import json
import re
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/is-it-really-real/scripts"))

import tldextract  # noqa: E402
from irr_common.http import HttpClient  # noqa: E402
from irr_common.origin import extractor  # noqa: E402

API_URL = "https://ifcn-cop-prod-server-8q9x7.ondigitalocean.app/api/organization/signatories"
PAGE_URL = "https://ifcncodeofprinciples.poynter.org/signatories"
LISTED_STATUSES = ("Verified Signatory", "In Renewal")
DATA_PATH = ROOT / "skills/is-it-really-real/data/factcheckers.json"
LANGUAGES_PATH = Path(__file__).resolve().parent / "ifcn-languages.json"
REVIEW_DOMAINS_PATH = Path(__file__).resolve().parent / "factchecker-review-domains.json"
# Hosts that carry many unrelated sites: a publisher there is listed by its exact host. The
# first group is the task's list; `sapo.pt` and `uol.com.br` are portals that host other
# people's blogs and sites next to a signatory's, and `hkbu.edu.hk` is a university whose
# fact-check desk is one host of many (M5-03, Decisions).
SHARED_HOSTS = frozenset(
    {
        "blogspot.com", "wordpress.com", "medium.com", "substack.com", "github.io",
        "facebook.com", "instagram.com", "x.com", "twitter.com", "youtube.com", "t.me",
        "sapo.pt", "uol.com.br", "hkbu.edu.hk",
    }
)  # fmt: skip
# Social and publishing platforms: a website there is dropped, never listed.
PLATFORMS = frozenset(
    {
        "facebook.com", "instagram.com", "x.com", "twitter.com", "youtube.com", "t.me",
        "medium.com", "substack.com",
    }
)  # fmt: skip
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")
_WORD_RE = re.compile(r"[a-z0-9]{4,}")


def _private_extractor() -> tldextract.TLDExtract:
    """As `irr_common.origin.extractor`, with the Public Suffix List's private section."""
    return tldextract.TLDExtract(
        cache_dir=None,
        suffix_list_urls=(),
        fallback_to_snapshot=True,
        include_psl_private_domains=True,
    )


def website_domain(website: str) -> tuple[str | None, str | None]:
    """`(domain, dropped)` for a website as the list gives it: the registrable domain, or the
    exact host on a shared host; `(None, reason)` when it gives no domain or is on a platform."""
    value = website.strip()
    if not value:
        return None, "no website"
    try:
        host = (urlsplit(value if "://" in value else f"https://{value}").hostname or "").lower()
        host = host.rstrip(".").encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        return None, f"unreadable website {value!r}"
    if not host or not _HOST_RE.fullmatch(host):
        return None, f"unreadable website {value!r}"
    domain = extractor()(host).top_domain_under_public_suffix
    if not domain:
        return None, f"no registrable domain in {value!r}"
    if domain in PLATFORMS:
        return None, f"a website on the platform {domain}"
    private = _private_extractor()(host).top_domain_under_public_suffix
    if domain in SHARED_HOSTS or (private and private != domain):
        exact = host.removeprefix("www.")
        if exact == domain:
            return None, f"the shared host {domain} itself"
        return exact, None
    return domain, None


def _words(text: str) -> set[str]:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return set(_WORD_RE.findall(folded.lower()))


def name_matches_domain(name: str, domain: str) -> bool:
    """Whether the domain holds a word (4 letters or more) of the publisher's name."""
    squeezed = domain.replace("-", "").replace(".", "")
    return any(word in squeezed for word in _words(name))


def build(answer: Any, date: str) -> tuple[dict[str, Any], list[str]]:
    """The data file's content for an answer of the signatories API, and the notes to print.
    Raises ValueError for an answer of another shape or a language id that is not mapped."""
    languages = json.loads(LANGUAGES_PATH.read_text(encoding="utf-8"))["languages"]
    review = json.loads(REVIEW_DOMAINS_PATH.read_text(encoding="utf-8"))["publishers"]
    extra = {entry["publisher"]: list(entry["domains"]) for entry in review}
    organisations = answer.get("organizations") if isinstance(answer, dict) else None
    if not isinstance(organisations, list) or not organisations:
        raise ValueError("the answer holds no `organizations` list")
    notes: list[str] = []
    publishers: dict[str, dict[str, Any]] = {}
    counts: dict[str, int] = {}
    for organisation in organisations:
        status = organisation.get("signatory_status")
        counts[str(status)] = counts.get(str(status), 0) + 1
        if status not in LISTED_STATUSES:
            continue
        name = " ".join(str(organisation.get("name", "")).split())
        owner = organisation.get("organization_owner") or {}
        if not name:
            raise ValueError("a listed organisation has no name")
        domains: list[str] = []
        domain, dropped = website_domain(str(owner.get("website") or ""))
        if domain is None:
            notes.append(f"dropped website of {name}: {dropped}")
        else:
            domains.append(domain)
            if not name_matches_domain(name, domain) and name not in extra:
                notes.append(f"check: {name} is listed by {domain} (no word of its name)")
        domains += [d for d in extra.get(name, []) if d not in domains]
        codes: list[str] = []
        for language in owner.get("languages") or []:
            entry = languages.get(str(language))
            if entry is None:
                raise ValueError(
                    f"language id {language} of {name} is not in {LANGUAGES_PATH.name}: add it "
                    f"from the language table in the script of {PAGE_URL}"
                )
            codes.append(entry["code"])
        if name in publishers:
            raise ValueError(f"two listed organisations are named {name}")
        if not domains:
            notes.append(f"not listed: {name} has no usable domain")
            continue
        publishers[name] = {
            "name": name,
            "status": status,
            "domains": sorted(domains),
            "languages": sorted(set(codes)),
        }
    for name in sorted(set(extra) - set(publishers)):
        notes.append(f"review-domain map names {name}, which is not a listed publisher")
    owners: dict[str, str] = {}
    for publisher in publishers.values():
        for domain in publisher["domains"]:
            if domain in owners:
                notes.append(f"check: {domain} lists both {owners[domain]} and {publisher['name']}")
            owners.setdefault(domain, publisher["name"])
    listed = sorted(publishers.values(), key=lambda p: (p["name"].casefold(), p["name"]))
    document = {
        "schema": "irr.factcheckers/1",
        "version": 1,
        "source": (
            f"IFCN Code of Principles signatories, {PAGE_URL} (data from the API its page "
            "loads); organisation name, status, website domain and languages only, no personal "
            "names; review domains from scripts/dev/factchecker-review-domains.json"
        ),
        "retrieved": date,
        "statuses": list(LISTED_STATUSES),
        "counts": {status: counts.get(status, 0) for status in sorted(counts)},
        "publishers": listed,
    }
    return document, notes


def trim(answer: Any) -> dict[str, Any]:
    """The answer reduced to what `build` reads, every owner name replaced by a placeholder."""
    organisations = answer["organizations"]
    kept = []
    for number, organisation in enumerate(organisations, start=1):
        owner = organisation.get("organization_owner") or {}
        kept.append(
            {
                "name": organisation.get("name"),
                "signatory_status": organisation.get("signatory_status"),
                "organization_owner": {
                    "name": f"Person {number}",
                    "website": owner.get("website"),
                    "languages": owner.get("languages"),
                },
            }
        )
    return {"organizations": kept}


def dump(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def _fetch_live() -> Any:
    with HttpClient(ROOT / ".irr-cache", offline=False) as client:
        response = client.get(API_URL, ttl_s=0)
    if response.status != 200:
        raise ValueError(f"the signatories API answered HTTP {response.status}")
    return json.loads(response.content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--answer", type=Path, help="a saved answer of the signatories API")
    parser.add_argument("--date", help="the day the answer was retrieved (YYYY-MM-DD)")
    parser.add_argument("--out", type=Path, default=DATA_PATH)
    parser.add_argument("--trim", nargs=2, type=Path, metavar=("IN", "OUT"))
    args = parser.parse_args(argv)
    if args.trim:
        source, target = args.trim
        trimmed = trim(json.loads(source.read_text(encoding="utf-8")))
        target.write_text(dump(trimmed), encoding="utf-8", newline="\n")
        print(f"trimmed {len(trimmed['organizations'])} organisations -> {target}")
        return 0
    if args.answer is not None:
        if not args.date or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", args.date):
            parser.error("--answer needs --date YYYY-MM-DD (the day it was retrieved)")
        answer, date = json.loads(args.answer.read_text(encoding="utf-8")), args.date
    else:
        answer, date = _fetch_live(), datetime.now(UTC).date().isoformat()
    try:
        document, notes = build(answer, date)
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    args.out.write_text(dump(document), encoding="utf-8", newline="\n")
    for note in notes:
        print(note)
    print(f"{len(document['publishers'])} publishers ({document['counts']}) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
