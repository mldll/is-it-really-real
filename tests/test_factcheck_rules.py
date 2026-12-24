"""Tests for the fact-checker and rating tables (task M5-03, acceptance criteria 7 and 8;
ADR-0026 section 6): `data/factcheckers.json` and its refresh script, `data/factcheck-sites.json`,
`data/factcheck-ratings.json`, `irr_common.factcheck_rules`.

The IFCN answer used here (`tests/fixtures/http/factcheck/ifcn/`) was recorded on 2026-11-16 and
trimmed with `refresh_factcheckers.py --trim`: only the fields the script reads, every person's
name replaced by a placeholder.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import refresh_factcheckers
from irr_common import factcheck_rules
from irr_common.factcheck_rules import (
    FACTCHECKERS_PATH,
    RATINGS_PATH,
    SITES_PATH,
    claims_fakery,
    classify_rating,
    load_sites,
    publisher_for,
)
from irr_common.textnorm import normalize_text

from tests.fixtures.factcheck_fixtures import (
    FULLFACT_RATING,
    IFCN_ANSWER,
    IFCN_DATE,
    PAGE_RATINGS,
    PAGE_URLS,
)

TABLE: dict[str, Any] = json.loads(FACTCHECKERS_PATH.read_text(encoding="utf-8"))
RATINGS: dict[str, Any] = json.loads(RATINGS_PATH.read_text(encoding="utf-8"))
ANSWER: dict[str, Any] = json.loads(IFCN_ANSWER.read_text(encoding="utf-8"))
# Claims real reviews checked (M10-02): of fakery, of fakery in other words, ordinary ones.
REAL_CLAIMS: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "fakery_claims.json").read_text(encoding="utf-8")
)
PUBLISHERS: dict[str, dict[str, Any]] = {entry["name"]: entry for entry in TABLE["publishers"]}
# The table's order (ADR-0030 section 3, M6-18): the classes that give no tag first, then
# `ai_generated` (FACTCHECK_AI), then `altered` (FACTCHECK_EDIT).
EXCLUDING = ("satire", "mixed", "true", "ambiguous", "ai_generated", "altered")

# --- AC7: the publisher table ----------------------------------------------------------------


def test_the_table_holds_only_listed_statuses() -> None:
    assert {entry["status"] for entry in TABLE["publishers"]} == {
        "Verified Signatory",
        "In Renewal",
    }
    assert TABLE["statuses"] == ["Verified Signatory", "In Renewal"]
    assert TABLE["retrieved"] == IFCN_DATE
    assert (
        len(TABLE["publishers"])
        == TABLE["counts"]["Verified Signatory"] + TABLE["counts"]["In Renewal"]
    )
    assert len(TABLE["publishers"]) > 150
    expired = {
        o["name"] for o in ANSWER["organizations"] if o["signatory_status"] == "Expired Signatory"
    }
    assert expired
    assert not expired & set(PUBLISHERS)


def test_no_field_of_the_table_can_hold_a_persons_name() -> None:
    assert set(TABLE) == {
        "schema", "version", "source", "retrieved", "statuses", "counts", "publishers",
    }  # fmt: skip
    for entry in TABLE["publishers"]:
        assert set(entry) == {"name", "status", "domains", "languages"}
        assert "Person " not in entry["name"]  # no owner placeholder leaked into a name
        assert entry["domains"] == sorted(entry["domains"])
        assert entry["domains"]
        for domain in entry["domains"]:
            assert re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", domain), domain
        for language in entry["languages"]:
            assert re.fullmatch(r"[a-z]{2,3}", language), language


def test_every_owner_name_in_the_recorded_answer_is_a_placeholder() -> None:
    organisations = ANSWER["organizations"]
    assert len(organisations) == 226
    for number, organisation in enumerate(organisations, start=1):
        assert set(organisation) == {"name", "signatory_status", "organization_owner"}
        owner = organisation["organization_owner"]
        assert set(owner) == {"name", "website", "languages"}  # no ids, no assessors
        assert owner["name"] == f"Person {number}"


def test_the_refresh_script_reproduces_the_table(tmp_path: Path, capsys: Any) -> None:
    out = tmp_path / "factcheckers.json"
    argv = ["--answer", str(IFCN_ANSWER), "--date", IFCN_DATE, "--out", str(out)]
    assert refresh_factcheckers.main(argv) == 0
    assert out.read_bytes() == FACTCHECKERS_PATH.read_bytes()
    printed = capsys.readouterr().out
    # Publishers whose domain holds no word of their name are printed for the maintainer.
    assert "check: AFP Fact Check is listed by afp.com (no word of its name)" in printed
    assert "check: Full Fact" not in printed
    assert "183 publishers" in printed


def test_publishers_come_from_at_least_five_continents() -> None:
    continents = {
        "Africa": "Africa Check",
        "Asia": "BOOM",
        "Europe": "Full Fact",
        "North America": "PolitiFact",
        "Oceania": "AAP FactCheck",
        "South America": "Chequeado",
    }
    for continent, name in continents.items():
        assert name in PUBLISHERS, continent
    languages = {language for entry in TABLE["publishers"] for language in entry["languages"]}
    assert {"en", "es", "fr", "de", "pt", "uk", "ar", "hi", "id", "ja", "ko", "tr"} <= languages


def test_review_domains_are_mapped() -> None:
    assert PUBLISHERS["Reuters"]["domains"] == ["reuters.com", "reutersagency.com"]
    assert PUBLISHERS["AP Fact Check"]["domains"] == ["ap.org", "apnews.com"]
    reuters = publisher_for("https://www.reuters.com/fact-check/some-review-2026-06-01/")
    assert reuters is not None
    assert (reuters.name, reuters.domain) == ("Reuters", "reuters.com")
    ap = publisher_for("https://apnews.com/article/fact-check-some-review")
    assert ap is not None
    assert ap.name == "AP Fact Check"
    review_map = json.loads(refresh_factcheckers.REVIEW_DOMAINS_PATH.read_text(encoding="utf-8"))
    for entry in review_map["publishers"]:
        assert entry["publisher"] in PUBLISHERS
        assert entry["review_url"].startswith("https://")
        for domain in entry["domains"]:
            assert publisher_for(entry["review_url"]).domain == domain  # type: ignore[union-attr]


def test_shared_hosts_are_keyed_by_exact_host() -> None:
    assert PUBLISHERS["Polígrafo"]["domains"] == ["poligrafo.sapo.pt"]
    assert PUBLISHERS["UOL Confere"]["domains"] == ["noticias.uol.com.br"]
    assert PUBLISHERS["HKBU Fact Check"]["domains"] == ["factcheck.hkbu.edu.hk"]
    listed = publisher_for("https://poligrafo.sapo.pt/fact-check/x")
    assert listed is not None
    assert listed.name == "Polígrafo"
    assert publisher_for("https://www.poligrafo.sapo.pt/x") is not None
    for neighbour in (
        "https://blogs.sapo.pt/x",
        "https://sapo.pt/",
        "https://evil.poligrafo.sapo.pt/x",
        "https://outro.uol.com.br/x",
    ):
        assert publisher_for(neighbour) is None, neighbour
    domains = {domain for entry in TABLE["publishers"] for domain in entry["domains"]}
    assert not domains & (refresh_factcheckers.SHARED_HOSTS | refresh_factcheckers.PLATFORMS)


@pytest.mark.parametrize(
    ("website", "expected"),
    [
        ("https://fullfact.org", "fullfact.org"),
        ("www.efectococuyo.com", "efectococuyo.com"),  # no scheme: read as https
        ("HTTPS://WWW.Snopes.COM/fact-check/", "snopes.com"),
        ("https://factcheck.afp.com/", "afp.com"),
        ("https://checker.blogspot.com/p/about.html", "checker.blogspot.com"),
        ("https://www.checker.wordpress.com", "checker.wordpress.com"),
        ("https://someone.github.io/checks", "someone.github.io"),
        ("https://poligrafo.sapo.pt", "poligrafo.sapo.pt"),
    ],
)
def test_website_domains(website: str, expected: str) -> None:
    assert refresh_factcheckers.website_domain(website) == (expected, None)


@pytest.mark.parametrize(
    "website",
    [
        "https://www.facebook.com/somechecker",
        "https://x.com/somechecker",
        "https://t.me/somechecker",
        "https://medium.com/@somechecker",
        "https://somechecker.substack.com",
        "https://www.youtube.com/@somechecker",
        "https://blogspot.com/",  # the shared host itself
        "",
        "not a website",
        "https://192.0.2.1/",
        "https://localhost/",
    ],
)
def test_platform_and_unreadable_websites_are_dropped(website: str) -> None:
    domain, reason = refresh_factcheckers.website_domain(website)
    assert domain is None
    assert reason


def answer_with(**owner: Any) -> dict[str, Any]:
    base = {"name": "Person 1", "website": "https://checker.example.org", "languages": [40]}
    return {
        "organizations": [
            {
                "name": "Some Checker",
                "signatory_status": "Verified Signatory",
                "organization_owner": {**base, **owner},
            },
            {
                "name": "Expired Checker",
                "signatory_status": "Expired Signatory",
                "organization_owner": {**base, "website": "https://expired.example.org"},
            },
        ]
    }


def test_build_keeps_no_owner_and_drops_platforms() -> None:
    document, notes = refresh_factcheckers.build(answer_with(), "2026-01-02")
    assert document["publishers"] == [
        {
            "name": "Some Checker",
            "status": "Verified Signatory",
            "domains": ["example.org"],
            "languages": ["en"],
        }
    ]
    assert "Person" not in json.dumps(document)
    assert notes[0] == "check: Some Checker is listed by example.org (no word of its name)"
    # The curated review-domain map names publishers this small answer does not hold.
    assert all("review-domain map names" in note for note in notes[1:])
    document, notes = refresh_factcheckers.build(
        answer_with(website="https://www.facebook.com/somechecker"), "2026-01-02"
    )
    assert document["publishers"] == []
    assert notes[:2] == [
        "dropped website of Some Checker: a website on the platform facebook.com",
        "not listed: Some Checker has no usable domain",
    ]


def test_an_unknown_language_id_stops_the_refresh(tmp_path: Path, capsys: Any) -> None:
    with pytest.raises(ValueError, match="language id 9999"):
        refresh_factcheckers.build(answer_with(languages=[9999]), "2026-01-02")
    with pytest.raises(ValueError, match="organizations"):
        refresh_factcheckers.build({"data": []}, "2026-01-02")
    answer = tmp_path / "answer.json"
    answer.write_text(json.dumps(answer_with(languages=[9999])), encoding="utf-8")
    out = tmp_path / "out.json"
    argv = ["--answer", str(answer), "--date", "2026-01-02", "--out", str(out)]
    assert refresh_factcheckers.main(argv) == 1
    assert not out.exists()
    assert "language id 9999" in capsys.readouterr().err


def test_trim_keeps_only_what_the_script_reads(tmp_path: Path) -> None:
    full = {
        "organizations": [
            {
                "_id": "abc",
                "name": "Some Checker",
                "signatory_status": "In Renewal",
                "organization_owner": {
                    "_id": "def",
                    "name": "A Real Person",
                    "website": "https://checker.example.org",
                    "languages": [149],
                    "countries": [724],
                },
                "applications": [{"assignedAssessor": {"name": "Another Person"}}],
            }
        ]
    }
    source, target = tmp_path / "full.json", tmp_path / "trimmed.json"
    source.write_text(json.dumps(full), encoding="utf-8")
    assert refresh_factcheckers.main(["--trim", str(source), str(target)]) == 0
    text = target.read_text(encoding="utf-8")
    assert "Real Person" not in text
    assert "Another Person" not in text
    assert json.loads(text) == {
        "organizations": [
            {
                "name": "Some Checker",
                "signatory_status": "In Renewal",
                "organization_owner": {
                    "name": "Person 1",
                    "website": "https://checker.example.org",
                    "languages": [149],
                },
            }
        ]
    }


def test_the_language_map_is_complete_for_the_listed_publishers() -> None:
    languages = json.loads(refresh_factcheckers.LANGUAGES_PATH.read_text(encoding="utf-8"))
    assert languages["languages"]["40"] == {"code": "en", "name": "English"}
    assert languages["languages"]["169"] == {"code": "uk", "name": "Ukrainian"}
    codes = [entry["code"] for entry in languages["languages"].values()]
    assert len(codes) == len(set(codes))


# --- AC7: the sites `links` searches ---------------------------------------------------------


def test_every_search_site_is_a_listed_publisher() -> None:
    sites = load_sites()
    assert len(sites) >= 20
    assert len({domain for _, domain, _ in sites}) == len(sites)
    for name, domain, languages in sites:
        assert publisher_for(f"https://{domain}/") is not None, name
        assert languages, name
    document = json.loads(SITES_PATH.read_text(encoding="utf-8"))
    assert all(set(site) == {"name", "domain", "languages"} for site in document["sites"])
    covered = {language for _, _, languages in sites for language in languages}
    assert {"en", "es", "fr", "de", "pt", "uk", "it", "pl", "hi"} <= covered


# --- publisher_for ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://fullfact.org/online/x/", "Full Fact"),
        ("https://www.snopes.com//fact-check/x/", "Snopes.com"),
        ("HTTPS://WWW.FULLFACT.ORG./x", "Full Fact"),
        ("https://factuel.afp.com/x", "AFP Fact Check"),
        ("https://fullfact.org:8443/x", "Full Fact"),
        ("https://user@fullfact.org/x", "Full Fact"),
    ],
)
def test_listed_urls(url: str, name: str) -> None:
    found = publisher_for(url)
    assert found is not None
    assert found.name == name
    assert found.status in ("Verified Signatory", "In Renewal")


@pytest.mark.parametrize(
    "url",
    [
        "https://fullfact.org.evil.example/x",
        "https://evil-fullfact.org/x",
        "https://notfullfact.org/x",
        "https://example.org/fullfact.org",
        "https://example.org/?u=https://fullfact.org/",
        "ftp://fullfact.org/x",
        "fullfact.org",
        "//fullfact.org/x",
        "https:///x",
        "https://[::1]/x",
        "https://fullf\u0430ct.org/x",  # a Cyrillic letter
        "https://xn--fullfact-.org/x",  # an A-label that decodes to plain `fullfact`
        "https://xn--poligrafo-.sapo.pt/x",  # another host on a shared portal
        "https://xn--noticias-.uol.com.br/x",
        "https://other.hkbu.edu.hk/x",  # another department of the university
        "",
        None,
        42,
    ],
)
def test_unlisted_urls(url: object) -> None:
    assert publisher_for(url) is None


def test_every_page_fixture_is_on_a_listed_publishers_domain() -> None:
    for name, url in PAGE_URLS.items():
        assert publisher_for(url) is not None, name


# --- AC8: rating classes ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "False", "Mostly false", "Misleading", "Out of context", "Miscaptioned", FULLFACT_RATING,
        "FALSE.", "  false  ", "Mostly False", "Missing Context", "This claim lacks context",
        "Wrong context", "Old photo", "Old image", "Old video", "Outdated",
        "\uff26\uff41\uff4c\uff53\uff45", "fal\u200bse", "Out\u00a0of\ncontext",
        "Photo is out of context \u2013 from 2019",
        "Bulo", "BULO", "bulo", "Distorcido", "DISTORCIDO", "distorcido",  # M5-07 (N-1)
    ],
)  # fmt: skip
def test_false_context_ratings(text: str) -> None:
    assert classify_rating(text) == "false_context"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Mixture", "mixed"),
        ("False: AI-generated image", "ai_generated"),
        ("Altered", "altered"),
        ("Satire", "satire"),
        ("True", "true"),
        ("Fake", "ambiguous"),
        ("This is not an old photo", "ambiguous"),
        ("Not misleading", "ambiguous"),
        ("Genuine photo", "ambiguous"),
        ("Half true", "mixed"),
        ("Partially false", "mixed"),
        ("Half false", "mixed"),
        ("Teilweise falsch", "mixed"),
        ("Parcialmente falso", "mixed"),
        ("Partiellement faux", "mixed"),
        ("En partie faux", "mixed"),
        ("Em parte falso", "mixed"),
        ("Kein altes Foto", "ambiguous"),
        ("Pas trompeur", "ambiguous"),
        ("Non faux", "ambiguous"),
        ("Nem falso", "ambiguous"),
        ("Ni falso", "ambiguous"),
        ("Partly false", "mixed"),
        ("Mostly true", "true"),
        ("False. The video is a deepfake", "ai_generated"),
        ("Misleading: digitally altered photo", "altered"),
        ("Fake news", "ambiguous"),
        ("This isn\u2019t out of context", "ambiguous"),
        ("No, this is false", "ambiguous"),
        ("Never out of context", "ambiguous"),
        ("Real photo, false caption", "ambiguous"),
        ("Authentic, but misleading", "ambiguous"),
        ("al\u200btered", "altered"),
        ("AI generated", "ai_generated"),
        ("Labeled Satire", "satire"),
        ("Correct Attribution", "true"),
        ("Accurate", "true"),
        ("No es un bulo", "ambiguous"),  # M5-07 (N-1): a negation still wins
        ("Não é distorcido", "ambiguous"),
    ],
)
def test_excluding_ratings(text: str, expected: str) -> None:
    assert classify_rating(text) == expected
    assert expected in EXCLUDING


# --- M7-09: the labels met in the M7-06 benchmark runs ----------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Nothing New", "false_context"),  # Lead Stories, bench-held-0001
        ("Predates It", "false_context"),  # Lead Stories, bench-held-0003
        ("AI Made It", "ai_generated"),  # Lead Stories, bench-held-0006
        ("AI Clip", "ai_generated"),  # Lead Stories, bench-dev-0009 (B-259)
        ("NOTHING NEW", "false_context"),
        ("predates it.", "false_context"),
        ("ai made it", "ai_generated"),
        ("AI\u00a0Clip", "ai_generated"),
    ],
)
def test_the_labels_met_in_m7_06_have_their_class(text: str, expected: str) -> None:
    assert classify_rating(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Not AI Clip",  # a negation wins (the table's order)
        "Wrongly called an AI clip",  # a denial word (ADR-0030 section 11)
        "Falsely described as AI Made It",
        "AI made it? No",
        "Nothing new here, it is real",  # an authenticity word wins
        "Not nothing new",
        "It never predates it",
        # The M7-09 audit: a caption made up (a denial, ADR-0030 section 11 as amended on
        # 2026-12-09), a negation without its apostrophe.
        "AI made it up",
        "AI clip? Doesnt seem so",
        "AI made it? Didnt happen",
        "AI clip? These arent made with AI",
        "AI clip? Werent made with AI",
    ],
)
def test_the_negated_and_denied_forms_of_the_m7_06_labels_are_ambiguous(text: str) -> None:
    assert classify_rating(text) == "ambiguous"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # `denials` is read only for the AI and edit classes (ADR-0030 section 11).
        ("False: he made it up", "false_context"),
        ("Old photo; the poster made it up", "false_context"),
        # Authenticity words outside `ambiguous` (the M7-09 decision): the tag stays.
        ("Unedited video shared out of context", "false_context"),
        ("Unaltered old photo", "false_context"),
        # Stated cost: an edit denied with "nothing new" (the M7-09 audit).
        ("Unaltered: nothing new added", "false_context"),
        # Stated cost: "ai made it" opens any clause, as "AI-Doctored" is an AI rating.
        ("AI made it sharper", "ai_generated"),
    ],
)
def test_what_the_m7_09_decision_keeps(text: str, expected: str) -> None:
    assert classify_rating(text) == expected


@pytest.mark.parametrize(
    "text", ["Nothing", "New", "Predates", "AI", "Clip", "Made it", "Nothing newer", "AI clips"]
)
def test_parts_of_the_m7_06_labels_have_no_class(text: str) -> None:
    assert classify_rating(text) is None


def test_checked_names_m7_06_and_the_four_labels() -> None:
    checked = RATINGS["checked"]
    line = checked[checked.index("M7-09") :]
    assert "M7-06" in line
    for label in ("Nothing New", "Predates It", "AI Made It", "AI Clip"):
        assert label in line, label
    assert RATINGS["version"] == 5


@pytest.mark.parametrize(
    "text",
    ["", "   ", "\u200b", "Pants on fire", "Unproven", "Research in progress", "Falsehood",
     "falsely", "untrue", "context", "x" * 3000, "false " * 500, None, 5, ["False"]],
)  # fmt: skip
def test_unknown_ratings_have_no_class(text: object) -> None:
    assert classify_rating(text) is None


def _seed_cases() -> list[tuple[str, str, str]]:
    return [
        (name, language, pattern)
        for name, by_language in RATINGS["classes"].items()
        for language, patterns in by_language.items()
        for pattern in patterns
    ]


@pytest.mark.parametrize(("name", "language", "pattern"), _seed_cases())
def test_every_seed_pattern_gives_its_class(name: str, language: str, pattern: str) -> None:
    """Each pattern of each language, alone and capitalised: a false-context pattern gives
    `false_context`, an excluding pattern an excluding class (its own unless a class earlier in
    the order also holds one of its words, as `manipulated image` holds no other, but `fake
    news` is `ambiguous` either way)."""
    text = pattern.removesuffix("*") + ("є фото" if pattern.endswith("*") else "")
    for variant in (text, text.upper(), text.capitalize(), f"«{text}»."):
        found = classify_rating(variant)
        if name == "false_context":
            assert found == "false_context", variant
        else:
            assert found == name, variant
            assert classify_rating(f"False - {variant}") in EXCLUDING  # an excluding match wins


def test_the_rating_table_is_closed_and_normalised() -> None:
    assert RATINGS["excluding"] == list(EXCLUDING)
    assert set(RATINGS["classes"]) == {"false_context", *EXCLUDING}
    assert {"en", "es", "fr", "de", "pt", "uk"} <= set(RATINGS["classes"]["false_context"])
    for _, _, pattern in _seed_cases():
        assert normalize_text(pattern.removesuffix("*")) == pattern.removesuffix("*")
    # No pattern is in false_context and in an excluding class at once.
    false_context = {p for v in RATINGS["classes"]["false_context"].values() for p in v}
    excluding = {p for name in EXCLUDING for v in RATINGS["classes"][name].values() for p in v}
    assert not false_context & excluding


def test_patterns_match_whole_words_only() -> None:
    assert classify_rating("неправда") == "false_context"  # holds `не` and `правда` inside
    assert classify_rating("не правда") in EXCLUDING  # `правда` (true) and `не` both exclude
    assert classify_rating("Falso") == "false_context"
    assert classify_rating("Falsos") is None
    assert classify_rating("notable falsehoods") is None
    assert classify_rating("nothing false_here") is None  # `_` joins a word
    assert classify_rating("справжня світлина") == "ambiguous"  # the prefix pattern
    assert classify_rating("несправжнє") is None


@pytest.mark.parametrize("name", sorted(PAGE_RATINGS))
def test_every_fixture_rating_string_has_its_class(name: str) -> None:
    for text, expected in PAGE_RATINGS[name]:
        assert classify_rating(text) == expected


def test_the_table_hashes_name_the_files() -> None:
    from irr_common.hashing import sha256_bytes

    assert factcheck_rules.factcheckers_sha256() == sha256_bytes(FACTCHECKERS_PATH.read_bytes())
    assert factcheck_rules.ratings_sha256() == sha256_bytes(RATINGS_PATH.read_bytes())


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda d: d.update(denials={"en": []}), "empty pattern list"),
        (lambda d: d.pop("denials"), "no `denials`"),
        (lambda d: d["classes"]["altered"].update({k: [] for k in d["classes"]["altered"]}),
         "empty pattern list"),
        # M10-02, criterion 9: `fakery_claims` holds the table's languages and no empty pattern.
        (lambda d: d.pop("fakery_claims"), "no `fakery_claims`"),
        (lambda d: d.update(fakery_claims={}), "empty pattern list"),
        (lambda d: d["fakery_claims"].update(it=["finto"]), "the language 'it'"),
        (lambda d: d["fakery_claims"].update(de=[]), "no `fakery_claims` list for 'de'"),
        (lambda d: d["fakery_claims"].update(de="ki"), "no `fakery_claims` list for 'de'"),
        (lambda d: d["fakery_claims"]["de"].append(""), "the pattern ''"),
        (lambda d: d["fakery_claims"]["de"].append("*"), "the pattern '\\*'"),
        (lambda d: d["fakery_claims"]["de"].append("Fake"), "the pattern 'Fake', not normalised"),
        (lambda d: d["fakery_claims"]["de"].append(None), "pattern of 'de', no text"),
    ],
    ids=["empty-denials", "no-denials", "empty-class", "no-fakery", "empty-fakery",
         "fakery-language", "fakery-empty-list", "fakery-no-list", "fakery-empty-pattern",
         "fakery-star", "fakery-upper-case", "fakery-no-text"],
)  # fmt: skip
def test_a_table_with_an_empty_list_is_a_broken_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, edit: Any, message: str
) -> None:
    """ADR-0030 section 11 (2): an empty `denials` or class list would compile to an empty
    alternation that matches almost anywhere; the table is refused instead."""
    data = json.loads(RATINGS_PATH.read_text(encoding="utf-8"))
    edit(data)
    path = tmp_path / "factcheck-ratings.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(factcheck_rules, "RATINGS_PATH", path)
    factcheck_rules._ratings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match=message):
            classify_rating("Made With AI")
    finally:
        monkeypatch.undo()
        factcheck_rules._ratings.cache_clear()


@pytest.mark.parametrize(
    ("rating", "expected"),
    [
        ("True", True), ("Mostly true", True), ("TRUE.", True), ("Correct", True),
        ("Verdadero", True), ("\u041f\u0440\u0430\u0432\u0434\u0430", True),
        ("Not true", False), ("False: the true figure is 85", False), ("Untrue", False),
        ("Wrongly rated true", False), ("False", False), ("", False), (None, False),
        ("Half-true", False), ("Barely true", False), ("Almost true", False),
        ("Sort of true", False), ("Far from accurate", False), ("Partially correct", False),
        ("The correct figure is 85", False), ("Correct number: 85 households", False),
        ("Accurate in 2019", False), ("True?", False), ("Correct Attribution", False),
        ("Wrong. The correct figure is 85", False), ("Casi verdadero", False),
    ],
)  # fmt: skip
def test_states_true_needs_a_rating_that_says_nothing_else(rating: object, expected: bool) -> None:
    """M9-07: for a text claim `true` supports, so a denial, a hedge or a correction that holds
    the word is no true rating."""
    assert factcheck_rules.states_true(rating) is expected


def test_the_true_ratings_are_written_as_compared() -> None:
    """Each entry is normalised (else no rating could equal it) and in the table's true class."""
    for entry in factcheck_rules.TRUE_RATINGS:
        assert normalize_text(entry) == entry == entry.strip(" .!")
        assert classify_rating(entry) == "true"


@pytest.mark.parametrize(
    ("rating", "expected"),
    [
        ("Claims that this is false are baseless", True), ("Wrongly labelled as false", True),
        ("False", False), ("Misleading", False), ("Nothing false here", False), (None, False),
    ],
)  # fmt: skip
def test_denies_finds_the_tables_denials(rating: object, expected: bool) -> None:
    assert factcheck_rules.denies(rating) is expected


# --- M10-02: claims of fakery (ADR-0038 section 3) --------------------------------------------


def _real(kind: str) -> list[str]:
    return [entry["text"] for entry in REAL_CLAIMS[kind]]


@pytest.mark.parametrize("claim", _real("fakery"))
def test_a_real_claim_of_fakery_is_found(claim: str) -> None:
    assert claims_fakery(claim)
    assert claims_fakery(claim.upper())


@pytest.mark.parametrize("claim", _real("ordinary"))
def test_an_ordinary_real_claim_is_not_one(claim: str) -> None:
    assert not claims_fakery(claim)


@pytest.mark.parametrize("claim", _real("fakery_missed"))
def test_a_claim_of_fakery_in_other_words_is_not_found(claim: str) -> None:
    """The stated cost of ADR-0038 section 3, on real claims."""
    assert not claims_fakery(claim)


def _fakery_cases() -> list[tuple[str, str]]:
    return [(lang, p) for lang, patterns in RATINGS["fakery_claims"].items() for p in patterns]


@pytest.mark.parametrize(("language", "pattern"), _fakery_cases())
def test_every_fakery_pattern_is_found_as_a_whole_word(language: str, pattern: str) -> None:
    text = pattern.removesuffix("*")
    assert normalize_text(text) == text
    for variant in (text, text.upper(), f"\u00ab{text}\u00bb.", f"x {text} x"):
        assert claims_fakery(variant), variant
    if pattern.endswith("*"):
        assert claims_fakery(f"{text}x")


@pytest.mark.parametrize(
    "claim",
    [
        "The photo was generated with AI", "The photo was generated using AI",
        "The image is AI-made", "An AI-created picture", "An AI-image of the flood",
        "Das Bild ist KI generiert", "Das Foto wurde mit einer KI erstellt",
        "La foto es falsa", "Una foto hecha con una IA", "Une photo faite par une IA",
        "La vid\u00e9o est fausse", "A foto \u00e9 falsa", "Uma foto feita por uma IA",
        "Фото створене за допомогою штучного інтелекту", "Вибух на станції - це постановка",
        "Une photo faite par l&#8217;IA", "Une mise en sc&egrave;ne",  # escaped markup
    ],
)  # fmt: skip
def test_other_ways_to_say_fake_or_ai_made_are_found(claim: str) -> None:
    assert claims_fakery(claim)


@pytest.mark.parametrize(
    "claim",
    ["A protest was staged in London", "A montage of photos shows the flood",
     "Montaje del escenario para el concierto", "Монтаж сонячних панелей", "Fake ballots found"],
)  # fmt: skip
def test_a_listed_word_in_its_ordinary_sense_is_found_too(claim: str) -> None:
    """The stated cost of the decided list (ADR-0038 section 3): such a review gives no tag."""
    assert claims_fakery(claim)


def test_the_fakery_list_covers_every_language_of_the_table_once() -> None:
    for kind in ("fakery", "ordinary"):  # each compared with real claims of both kinds
        assert {
            entry["language"] for entry in REAL_CLAIMS[kind]
        } == factcheck_rules.RATING_LANGUAGES
    assert set(RATINGS["fakery_claims"]) == factcheck_rules.RATING_LANGUAGES
    assert set(RATINGS["classes"]["false_context"]) == factcheck_rules.RATING_LANGUAGES
    for patterns in RATINGS["fakery_claims"].values():
        assert len(patterns) == len(set(patterns))


@pytest.mark.parametrize(
    "claim",
    [
        "Protesters staged a sit-in outside parliament",  # "staged" alone is no claim of fakery
        "Shows have been staged there since May", "Le spectacle mis en sc\u00e8ne par une troupe",
        "Постановка на військовий облік",
        "The band staged photographs of the war in a museum show, visitors say",
        "Bearbeitung der Anträge in der Montagehalle", "Fakten zur Impfung",  # parts of words
        "The minister left the stage", "Unedited footage", "A fakery", "", "   ", None, 5, ["fake"],
    ],
)  # fmt: skip
def test_what_is_no_claim_of_fakery(claim: object) -> None:
    assert not claims_fakery(claim)


@pytest.mark.parametrize(
    "claim",
    [
        "The photo is AI-generated", "A doctored photo", "Deepfake of the president",  # the classes
        "The photo is fa\u200bke", "\uff26\uff21\uff2b\uff25 photo", "The photo was\nstaged",
        "The photo shows fake ballots",  # the stated cost: a caption that holds a listed word
        "x " * 1500 + "fake",  # no length limit: the caller's text is bounded already
    ],
)  # fmt: skip
def test_claims_of_fakery_are_normalised_as_ratings_are(claim: str) -> None:
    assert claims_fakery(claim)
