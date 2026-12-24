"""Print the result rows of fact-check, sun and weather runs (written for M5-07: the runbook
`git show dfc0cee:docs/dev/validation/M5-07-validate-context-and-factchecks.md`).

Usage (from the repository root):
    uv run python scripts/dev/factcheck_tables.py run RUN [--out FILE.md]
    uv run python scripts/dev/factcheck_tables.py lookup [--rating TEXT ...] [--url URL ...]
    uv run python scripts/dev/factcheck_tables.py crop RUN SOURCE --box X Y W H --out crops/NAME.png
    uv run python scripts/dev/factcheck_tables.py record --cache DIR --host HOST [...] --out DIR

- `run`: the run's recorded outputs as markdown tables: review pages (`irr.fetch/1` page items
  with ClaimReview markup or lead pictures: publisher, rating, rating class), match rows that
  carry a page's reviews (`irr.match/1`, with whether the `FACTCHECK_MATCH` predicate holds and,
  when not, the first condition that fails), Fact Check Tools API and link records
  (`irr.factcheck/1`), sun checks (`irr.context/1`), weather (`irr.weather/1`), the board's
  evidence with its gate tags, and the verdict. `--out` writes the same text in UTF-8 (a
  PowerShell 5 redirect would write UTF-16), so two platforms' files can be compared with diff.
- `lookup`: the class `classify_rating` gives each rating text, and the listed publisher
  `publisher_for` gives each URL (for strings and addresses read in a browser, without a run).
- `crop`: cut a box (stored pixels after the EXIF orientation, as a viewer shows them) out of
  an image of the run (the subject under `input/`, or a keyframe) and save it as a PNG inside
  the run, for `context.py sun --crop`. It never overwrites a file and never writes under
  `input/`.
- `record`: copy the HTTP cache entries (`<key>.json` and `<key>.body`) whose URL is on one of
  the hosts into a recordings folder, for a later task to trim and commit as fixtures. It
  refuses to copy an entry whose URL holds a `key` parameter or whose files hold the value of
  `IRR_FACTCHECK_API_KEY` (when set and not `proxy`), and refuses the API host
  (`factchecktools.googleapis.com`) altogether while that variable is unset.

A developer aid: nothing in `skills/` imports it, it writes nothing into runs except the crop
`crop` is asked for, and its output is not evidence. Every text it prints from a page is the
page's (untrusted), shown on one line and cut.
"""

import argparse
import io
import json
import os
import shutil
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from irr_common.factcheck_rules import (  # noqa: E402 - needs the sys.path insert
    FALSE_CONTEXT,
    classify_rating,
    factcheckers_sha256,
    publisher_for,
    ratings_sha256,
)
from irr_common.fetch_model import RATING_CHARS  # noqa: E402 - needs the sys.path insert
from irr_common.firstseen_model import tie_url  # noqa: E402 - needs the sys.path insert
from irr_common.gates.match import (  # noqa: E402 - needs the sys.path insert
    factcheck_review,
    names_page,
    review_class,
)
from irr_common.match_model import (  # noqa: E402 - needs the sys.path insert
    NEAR_DUP_CLASSES,
    MatchCandidate,
)

__all__ = [
    "NEAR_DUP_CLASSES",
    "RATING_CHARS",
    "factcheck_review",
    "main",
    "run_tables",
    "why_no_factcheck",
]

Json = dict[str, Any]
TEXT_CHARS = 80  # page text shown per cell
URL_CHARS = 100
FULL_URL_CHARS = 4000  # a URL the runbook asks to copy (factcheck.py api --image-url): never cut
KEY_ENV = "IRR_FACTCHECK_API_KEY"
API_HOST = "factchecktools.googleapis.com"
SKIP_DIRS = frozenset({"input", ".irr"})


# --- Reading runs ----------------------------------------------------------------------------


def cell(value: object, limit: int = TEXT_CHARS) -> str:
    """A table cell: `-` for None, else the value on one line, `|` escaped, cut to `limit`."""
    if value is None:
        return "-"
    if isinstance(value, dict) and value.get("untrusted") is True:
        value = value.get("text")
    text = " ".join(str(value).split()).replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 3] + "..."


def text_of(value: object) -> str | None:
    """The `text` of an UntrustedText object, or None."""
    if isinstance(value, dict) and isinstance(value.get("text"), str):
        return str(value["text"])
    return None


def records(run: Path) -> Iterator[tuple[str, Json]]:
    """Every JSON envelope of the run outside `input/` and `.irr/`, as (run-relative path,
    document), sorted by path. Files that are not envelopes are skipped."""
    for path in sorted(run.rglob("*.json")):
        rel = path.relative_to(run)
        if rel.parts[0] in SKIP_DIRS:
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
        except OSError, UnicodeDecodeError, json.JSONDecodeError:
            continue
        if isinstance(doc, dict) and isinstance(doc.get("schema"), str):
            yield rel.as_posix(), doc


def of_schema(run: Path, schema: str) -> list[tuple[str, Json]]:
    return [(rel, doc) for rel, doc in records(run) if doc["schema"] == schema]


def publisher_cell(url: object) -> str:
    found = publisher_for(url)
    return "-" if found is None else f"{found.name} ({found.status}; {found.domain})"


def rating_text(rating: Json | None) -> str | None:
    """A ClaimReview rating's text as the predicate reads it: `alternateName`, else `name`."""
    if not rating:
        return None
    return text_of(rating.get("alternate_name")) or text_of(rating.get("name"))


def review_pages(run: Path) -> list[str]:
    lines = [
        "## Review pages (fetch.py)",
        "| fetch output | candidate | page (final URL) | listed publisher | lead pictures"
        " | review | review URL on the same entry | rating | class | pictures named |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for rel, doc in of_schema(run, "irr.fetch/1"):
        for item in doc["result"].get("items", []):
            if item.get("kind") != "page":
                continue
            reviews = item.get("claim_reviews") or []
            leads = item.get("lead_image_urls") or []
            if not reviews and not leads:
                continue
            page = item.get("final_url")
            publisher = publisher_for(page)
            candidate = (item.get("candidate") or {}).get("id")
            head = (
                f"| {rel} | {cell(candidate)} | {cell(page, URL_CHARS)}"
                f" | {publisher_cell(page)} | {len(leads)}: {cell(leads[0] if leads else None)}"
            )
            if not reviews:
                lines.append(f"{head} | none | - | - | - | - |")
            for n, review in enumerate(reviews):
                own = publisher_for(review.get("url"))
                same = (
                    "no URL"
                    if review.get("url") is None
                    else "yes"
                    if publisher is not None and own is not None and own.domain == publisher.domain
                    else "no"
                )
                text = rating_text(review.get("rating"))
                lines.append(
                    f"{head} | {n} | {same} | {cell(text)} | {cell(classify_rating(text))}"
                    f" | {len(review.get('image_urls') or [])} |"
                )
    return lines


def why_no_factcheck(candidate: MatchCandidate, document: Json) -> str | None:
    """The first condition of the `FACTCHECK_MATCH` predicate (`irr_common.gates.match`) that
    the row fails, in the predicate's order, or None when all hold. A diagnostic: the tag
    itself is always taken from `factcheck_review` and the board, never from this."""
    if candidate.near_threshold:
        return "near a limit (near_threshold)"
    if candidate.cls not in NEAR_DUP_CLASSES:
        return f"class {candidate.cls}"
    reviews = candidate.page_claim_reviews
    if reviews is None or candidate.page_lead_image_urls is None:
        return "no page reviews on the row"
    if candidate.page_origin_basis not in ("listed", "engine"):
        return f"basis {candidate.page_origin_basis}"
    if candidate.page_final_url is None or candidate.page_final_url != candidate.page_url:
        return "page redirected (final URL is not the requested one)"
    if candidate.page_claim_reviews_complete is not True:
        return "page reviews incomplete"
    tools = (document.get("result") or {}).get("tools") or {}
    if (
        tools.get("factcheckers_sha256") != factcheckers_sha256()
        or tools.get("factcheck_ratings_sha256") != ratings_sha256()
    ):
        return "tables in the record are not the installed ones"
    found = [r.rating_alternate_name or r.rating_name for r in reviews]
    texts = [t.text if t is not None else None for t in found]
    if any(len(t or "") >= RATING_CHARS for t in texts):
        return "a rating was cut"
    classes = [review_class(r) for r in reviews]  # a "false" fakery claim: ambiguous (M10-02)
    excluding = [c for c in classes if c is not None and c != FALSE_CONTEXT]
    if excluding:
        return f"an excluding rating ({excluding[0]})"
    if publisher_for(candidate.page_final_url) is None:
        return "page not a listed fact-checker's"
    if FALSE_CONTEXT not in classes:
        return "no false_context rating"
    picture = {
        tie_url(u)
        for u in (candidate.image_requested_url, candidate.image_final_url, candidate.image_url)
        if u is not None
    }
    lead = {tie_url(u) for u in candidate.page_lead_image_urls}
    publisher = publisher_for(candidate.page_final_url)
    on_entry = [
        review
        for number, (review, cls) in enumerate(zip(reviews, classes, strict=True))
        if (candidate.named_by is None or number == candidate.claim_review_index)  # Q13 (5)
        and cls == FALSE_CONTEXT
        and review.url is not None
        and (own := publisher_for(review.url)) is not None
        and publisher is not None
        and own.domain == publisher.domain
    ]
    if not on_entry:
        return "no false_context review whose own URL is on the page's publisher entry"
    # ADR-0030 section 2: any picture the page shows, with one review or one rating class.
    shown = candidate.named_by is None and (len(reviews) == 1 or len(set(classes)) == 1)
    for review in on_entry:
        if review.image_urls:
            if picture & {tie_url(u) for u in review.image_urls}:
                return None
        elif picture & lead or (
            shown and names_page(review.url, candidate.page_final_url, document)
        ):
            return None
    return (
        "the picture is not the review's own (review image, lead picture, or a picture the page "
        "shows while it carries one review or one rating class and the review's own url names the "
        "page, ADR-0030 section 11, ADR-0031 section 2)"
    )


def tag_cell(candidate: MatchCandidate, document: Json) -> str:
    """`yes: <publisher>` when the row gives `FACTCHECK_MATCH` (the predicate holds and the row
    is a near-duplicate class not near a limit: `why_no_factcheck` is None), else `-`. M5-07
    read `yes` on rows the class stopped (M5-08, N-4)."""
    found = factcheck_review(candidate, document)
    if found is None or why_no_factcheck(candidate, document) is not None:
        return "-"
    return f"yes: {found[0].name}"


def match_rows(run: Path) -> list[str]:
    lines = [
        "## Match rows with page reviews (match.py)",
        "| match output | pointer | class | near limit | basis | page | image URL"
        " | FACTCHECK_MATCH (tag) | first failing condition |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for rel, doc in of_schema(run, "irr.match/1"):
        for i, raw in enumerate(doc["result"].get("candidates", [])):
            if raw.get("page_claim_reviews") is None:
                continue
            row = MatchCandidate.model_validate(raw)
            tag = tag_cell(row, doc)
            why = why_no_factcheck(row, doc)
            lines.append(
                f"| {rel} | /result/candidates/{i} | {row.cls} | {row.near_threshold}"
                f" | {cell(row.page_origin_basis)} | {cell(row.page_final_url, URL_CHARS)}"
                f" | {cell(row.image_url, FULL_URL_CHARS)} | {tag} | {cell(why)} |"
            )
    return lines


def factcheck_records(run: Path) -> list[str]:
    lines = ["## Fact Check Tools API and links (factcheck.py)"]
    for rel, doc in of_schema(run, "irr.factcheck/1"):
        result = doc["result"]
        explorer = [
            link["url"] for link in result.get("links", []) if link.get("kind") == "explorer"
        ]
        lines.append(
            f"- {rel}: mode {result.get('mode')}, query {cell(result.get('query'))}, image URL"
            f" {cell(result.get('image_url'), URL_CHARS)}, language {cell(result.get('language'))},"
            f" {len(result.get('links', []))} link(s), {len(result.get('reviews', []))} review(s)"
        )
        for url in explorer:
            lines.append(f"  - Explorer link: {url}")
        if result.get("reviews"):
            lines.append(
                "\n| id | publisher (index) | listed publisher | review URL | rating | class"
                " | review date | language |"
            )
            lines.append("|---|---|---|---|---|---|---|---|")
        for review in result.get("reviews", []):
            text = text_of(review.get("textual_rating"))
            lines.append(
                f"| {review['id']} | {cell(review.get('publisher_name'))}"
                f" | {cell(review.get('listed_publisher'))} | {cell(review.get('url'), URL_CHARS)}"
                f" | {cell(text)} | {cell(classify_rating(text))}"
                f" | {cell(review.get('review_date'))} | {cell(review.get('language'))} |"
            )
    return lines


def sun_records(run: Path) -> list[str]:
    lines = [
        "## Sun checks (context.py sun)",
        "| record | claims (time, place) | interval | place (lat, lon, radius m) | observations"
        " | elevation min (at) | elevation max (at) | rules (extreme, mismatch) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for rel, doc in of_schema(run, "irr.context/1"):
        r = doc["result"]
        e, p, t = r["elevation"], r["place"], r["interval"]
        rules = "; ".join(
            f"/result/rules/{i} {x['rule']} {x['extreme_deg']}"
            f" {'MISMATCH' if x['mismatch'] else 'no mismatch'}"
            for i, x in enumerate(r.get("rules", []))
        )
        lines.append(
            f"| {rel} | {r['claims']['time']}, {r['claims']['place']} | {t['start']} to {t['end']}"
            f" | {p['lat']}, {p['lon']}, {p['radius_m']} | {', '.join(r.get('observations', []))}"
            f" | {e['min_deg']} ({e['min_at']}) | {e['max_deg']} ({e['max_at']}) | {rules or '-'} |"
        )
    return lines


def weather_records(run: Path) -> list[str]:
    lines = [
        "## Weather (context.py weather)",
        "| record | claims | interval | grid (lat, lon, m) | hours | precipitation mm"
        " | snowfall cm | snow depth max m | cloud % | temperature C | weather codes"
        " | before: hours, precipitation mm, snowfall cm |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for rel, doc in of_schema(run, "irr.weather/1"):
        r = doc["result"]
        s, b, g = r["summary"]["in_interval"], r["summary"]["before_72h"], r["grid"]
        lines.append(
            f"| {rel} | {r['claims']['time']}, {r['claims']['place']}"
            f" | {r['interval']['start']} to {r['interval']['end']}"
            f" | {g['lat']}, {g['lon']}, {cell(g.get('elevation_m'))} | {s['hours']}"
            f" | {cell(s['precipitation_mm'])} | {cell(s['snowfall_cm'])}"
            f" | {cell(s['snow_depth_max_m'])} | {cell(s['cloud_cover_mean_pct'])}"
            f" | {cell(s['temperature_min_c'])} to {cell(s['temperature_max_c'])}"
            f" | {','.join(str(c) for c in s['weather_codes']) or '-'}"
            f" | {cell(b.get('hours'))} h: {cell(b.get('precipitation_mm'))},"
            f" {cell(b.get('snowfall_cm'))} |"
        )
    return lines


def board_lines(run: Path) -> list[str]:
    lines = ["## Board"]
    board = _load(run / "board.json")
    for e in (board.get("result") or {}).get("evidence", []):
        lines.append(
            f"- {e['id']} {e['kind']} {e['direction']} {e['target']}"
            f" {e['file']}{e.get('pointer') or ''} family={e.get('family') or '-'}"
            f" gates={','.join(e.get('gate_tags') or []) or '-'}"
        )
    verdict = (_load(run / "report" / "verdict.json").get("result")) or {}
    if verdict:
        gates = [f"{g['tag']} ({','.join(g['evidence_ids'])})" for g in verdict["deciding_gates"]]
        lines.append(
            f"verdict: {verdict['verdict']} ({verdict['confidence']}), deciding gates:"
            f" {', '.join(gates) or '-'}"
        )
        lines.extend(f"note: {cell(n, 400)}" for n in verdict.get("notes", []))
    return lines


def _load(path: Path) -> Json:
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    return doc if isinstance(doc, dict) else {}


def run_tables(run: Path) -> str:
    sections = [
        review_pages(run),
        match_rows(run),
        factcheck_records(run),
        sun_records(run),
        weather_records(run),
        board_lines(run),
    ]
    return "\n\n".join("\n".join(s) for s in sections) + "\n"


# --- lookup, crop, record --------------------------------------------------------------------


def lookup(ratings: Sequence[str], urls: Sequence[str]) -> str:
    lines: list[str] = []
    if ratings:
        lines += ["| rating | class |", "|---|---|"]
        lines += [f"| {cell(t, 200)} | {cell(classify_rating(t))} |" for t in ratings]
    if urls:
        if lines:
            lines.append("")
        lines += ["| URL | listed publisher |", "|---|---|"]
        lines += [f"| {cell(u, 200)} | {publisher_cell(u)} |" for u in urls]
    return "\n".join(lines) + "\n"


def inside(run: Path, rel: str) -> Path:
    """`rel` resolved inside `run`, else ValueError."""
    path = (run / rel).resolve()
    if not path.is_relative_to(run.resolve()) or Path(rel).is_absolute():
        raise ValueError(f"not inside the run: {rel}")
    return path


def crop(run: Path, source: str, box: Sequence[int], out: str) -> Path:
    """Cut `box` (x, y, width, height) from the run image `source` into the PNG `out`."""
    from PIL import Image, ImageOps

    src, dst = inside(run, source), inside(run, out)
    parts = dst.relative_to(run.resolve()).parts
    if not parts:
        raise ValueError(f"name a file inside the run: {out}")
    if parts[0] in SKIP_DIRS:
        raise ValueError(f"the crop may not be written under input/ or .irr/: {out}")
    if dst.suffix.lower() != ".png":
        raise ValueError(f"the crop is written as PNG: {out}")
    if dst.exists():
        raise ValueError(f"exists, not overwritten: {out}")
    x, y, w, h = box
    if w <= 0 or h <= 0 or x < 0 or y < 0:
        raise ValueError("the box needs x, y >= 0 and a positive width and height")
    with Image.open(src) as image:
        shown = ImageOps.exif_transpose(image)
        if x + w > shown.width or y + h > shown.height:
            raise ValueError(f"the box leaves the picture ({shown.width} x {shown.height})")
        part = shown.crop((x, y, x + w, y + h))
        if part.mode not in ("RGB", "RGBA", "L"):
            part = part.convert("RGB")
        dst.parent.mkdir(parents=True, exist_ok=True)
        part.save(dst, format="PNG")
    return dst


def _host_matches(url: object, hosts: Sequence[str]) -> bool:
    if not isinstance(url, str):
        return False
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in hosts)


def _leaks(entry: Json, blobs: Sequence[bytes]) -> str | None:
    for field in ("url", "request_url"):
        value = entry.get(field)
        if isinstance(value, str) and any(
            k.lower() == "key" for k, _ in parse_qsl(urlsplit(value).query)
        ):
            return f"a key parameter in {field}"
    secret = os.environ.get(KEY_ENV, "").strip()
    if secret and secret.lower() != "proxy" and any(secret.encode() in b for b in blobs):
        return f"the value of {KEY_ENV}"
    return None


def record(cache: Path, hosts: Sequence[str], out: Path) -> list[str]:
    """Copy the cache entries on `hosts` into `out`; return one line per entry.

    Raises ValueError for the API host when `IRR_FACTCHECK_API_KEY` is unset (or `proxy`):
    the key's value could not be looked for in the copied files."""
    hosts = [h.lower().removeprefix("www.") for h in hosts]
    secret = os.environ.get(KEY_ENV, "").strip()
    if any(_host_matches(f"https://{h}/", [API_HOST]) for h in hosts) and (
        not secret or secret.lower() == "proxy"
    ):
        raise ValueError(
            f"set {KEY_ENV} to the key used for the calls, so its value can be looked for in "
            "the copied answers (run this in the terminal that made them)"
        )
    lines: list[str] = []
    for meta in sorted(cache.glob("*.json")):
        body = meta.with_suffix(".body")
        try:
            entry = json.loads(meta.read_text(encoding="utf-8"))
        except OSError, UnicodeDecodeError, json.JSONDecodeError:
            continue
        if not isinstance(entry, dict) or not _host_matches(entry.get("url"), hosts):
            continue
        blobs = [meta.read_bytes(), body.read_bytes() if body.is_file() else b""]
        leak = _leaks(entry, blobs)
        if leak is not None:
            lines.append(f"REFUSED {meta.stem[:12]} {entry.get('url')}: {leak}")
            continue
        out.mkdir(parents=True, exist_ok=True)
        there = (out / meta.name).exists()
        for path in (meta, body):
            if path.is_file() and not (out / path.name).exists():
                shutil.copy2(path, out / path.name)
        lines.append(
            f"{meta.stem[:12]} {entry.get('status')} {entry.get('bytes')} B"
            f" {entry.get('recorded_at')} {entry.get('url')}"
            + (" (already there, not copied again)" if there else "")
        )
    return lines


# --- CLI -------------------------------------------------------------------------------------


def write(text: str, out: str | None) -> None:
    if out is None:
        if isinstance(sys.stdout, io.TextIOWrapper):  # page text may hold non-ASCII
            sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(text)
    else:
        Path(out).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {out}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("run", type=Path)
    p.add_argument("--out")
    p = sub.add_parser("lookup")
    p.add_argument("--rating", action="append", default=[])
    p.add_argument("--url", action="append", default=[])
    p = sub.add_parser("crop")
    p.add_argument("run", type=Path)
    p.add_argument("source")
    p.add_argument("--box", type=int, nargs=4, required=True, metavar=("X", "Y", "W", "H"))
    p.add_argument("--out", required=True)
    p = sub.add_parser("record")
    p.add_argument("--cache", type=Path, default=Path("irr-runs/.irr-cache"))
    p.add_argument("--host", action="append", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            write(run_tables(args.run), args.out)
        elif args.command == "lookup":
            write(lookup(args.rating, args.url), None)
        elif args.command == "crop":
            path = crop(args.run, args.source, args.box, args.out)
            print(f"crop: {path.relative_to(args.run.resolve()).as_posix()}")
        else:
            lines = record(args.cache, args.host, args.out)
            print("\n".join(lines) if lines else "no cache entry on these hosts")
            if any(line.startswith("REFUSED") for line in lines):
                return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
