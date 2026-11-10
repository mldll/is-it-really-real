"""Read and validate the C2PA manifest store of a subject file, offline (M2-03, ADR-0013).

`read_c2pa` reads the store with the C2PA SDK (c2pa-python, the only module that imports it)
against the trust lists bundled with the skill (`irr_common.c2pa_trust`) and returns a bounded
`C2paResult`: the validation state, the active manifest and every ingredient manifest with its
relationship, parent and own validation failures, their actions and digital source types, and
the signed capture fields of the active manifest. The gate predicates (M2-07) are computed
from that summary without the SDK.

Reading never uses the network: remote manifests are not fetched (only their URL is recorded),
OCSP is off, every network host is refused and CAWG identity assertions are not decoded.

The result is deterministic for the same file, the same trust lists **and the same date**:
validation checks certificate validity at the signing time when a trusted timestamp gives
one, otherwise now, so a certificate that expires later can turn `Trusted` into something
less. A manifest says what its signer declared; `Trusted` means only that the signer chains to
the bundled C2PA Trust List.
"""

import re
from collections import deque
from collections.abc import Iterable, Mapping
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

import c2pa

from irr_common import c2pa_trust
from irr_common.cli import BadInputError
from irr_common.envelope import UntrustedText, parse_json_bytes
from irr_common.intake_model import (
    MAX_ACTIONS,
    MAX_C2PA_TEXT,
    MAX_INGREDIENTS,
    MAX_MANIFESTS,
    C2paAction,
    C2paManifestSummary,
    C2paResult,
    C2paSignedCapture,
    Relationship,
    ValidationState,
)
from irr_common.untrusted import (
    ACTION_RE,
    CODE_RE,
    ISO_TIME_RE,
    LABEL_RE,
    OFFSET_RE,
    SOURCE_TYPE_RE,
    bounded_text,
    matches,
    normalise_source_type,
)

TRUST_DIR = c2pa_trust.TRUST_DIR
# Key purposes a claim signing certificate may carry (C2PA Certificate Policy: claimSigning plus
# one of these). The SDK accepts emailProtection, timeStamping and OCSPSigning on its own.
SIGNING_EKUS = ("1.3.6.1.5.5.7.3.4", "1.3.6.1.5.5.7.3.36")
MANIFEST_TRUST_URI = "irr:c2pa-trust-list"
TSA_TRUST_URI = "irr:c2pa-tsa-trust-list"

# c2pa-rs 0.91.0 refuses an unfetched remote manifest with this message; it is the only place
# the SDK reports the URL of a remote manifest it did not read.
_REMOTE_RE = re.compile(r"Remote: must fetch remote manifests from url (\S+)")
_DELTA_URI_RE = re.compile(r"self#jumbf=/c2pa/(.+)/c2pa\.assertions/([^/]+)")
_ACTION_LABELS = frozenset({"c2pa.actions", "c2pa.actions.v2"})
_EXIF_LABELS = frozenset({"stds.exif", "c2pa.metadata"})
_RELATIONSHIPS: frozenset[str] = frozenset({"parentOf", "componentOf", "inputTo"})
_STATES: frozenset[str] = frozenset({"Trusted", "Valid", "Invalid"})
_TIME_PARTS_RE = re.compile(
    r"([0-9]{4})[-:]([0-9]{2})[-:]([0-9]{2})[T ]([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]{1,9})?"
)
_GPS_RE = re.compile(
    r"([0-9]{1,3}),([0-9]{1,2}(?:\.[0-9]{1,12})?)(?:,([0-9]{1,2}(?:\.[0-9]{1,12})?))?([NSEW])"
)

Json = Mapping[str, Any]


def c2pa_settings(trust_anchors_pem: str, tsa_anchors_pem: str | None) -> dict[str, Any]:
    """SDK settings for one offline read (passed per Reader through a `c2pa.Context`).

    Remote manifest and OCSP fetching are off, every network host is refused, redirects are
    not followed, CAWG identity assertions (which may resolve `did:web`) are not decoded.
    Trust is checked for signers and timestamps against `trust_anchors_pem` (manifest signers)
    and `tsa_anchors_pem` (time-stamp signers) with the key purposes of `SIGNING_EKUS`.
    """
    anchors = [
        {
            "trust_anchors": trust_anchors_pem,
            "trust_uri": MANIFEST_TRUST_URI,
            "trust_kind": "manifest",
        }
    ]
    if tsa_anchors_pem is not None:
        anchors.append(
            {"trust_anchors": tsa_anchors_pem, "trust_uri": TSA_TRUST_URI, "trust_kind": "tsa"}
        )
    return {
        "core": {
            "allowed_network_hosts": [],
            "allow_redirects": False,
            "decode_identity_assertions": False,
        },
        "verify": {
            "verify_after_reading": True,
            "verify_trust": True,
            "verify_timestamp_trust": True,
            "remote_manifest_fetch": False,
            "ocsp_fetch": False,
        },
        "trust": {"trust_config": "".join(f"{eku}\n" for eku in SIGNING_EKUS), "anchors": anchors},
    }


def sdk_version() -> str:
    """The version of the C2PA SDK (c2pa-rs) bundled with c2pa-python, e.g. "0.91.0"."""
    return str(c2pa.sdk_version())


@cache
def _supported_media_types() -> frozenset[str]:
    return frozenset(str(name).lower() for name in c2pa.Reader.get_supported_mime_types())


def read_c2pa(path: Path, media_type: str, *, trust_anchors_pem: str | None = None) -> C2paResult:
    """Read and validate the C2PA manifest store of the file at `path` (`media_type` as sniffed).

    `trust_anchors_pem=None` uses the bundled C2PA Trust List (`c2pa_trust.load_trust_anchors`).
    The parameter exists for tests only: no CLI flag or environment variable reaches it, so an
    agent cannot make intake trust its own CA. The settings go to the SDK per Reader through a
    `c2pa.Context`, never through the process-global `load_settings`, so one read cannot change
    the trust of the next.

    No store, or a media type the SDK does not support: `present=False` and nothing else. A
    manifest stored remotely: `present=True`, `embedded=False`, `remote_url` (never fetched),
    no validation state. A store, or a file, the SDK cannot parse: `present=True`, `Invalid`,
    `read_error` (whether a store exists is then unknown). A missing file raises BadInputError.
    """
    if not path.is_file():
        raise BadInputError(f"not a file: {path}")
    trust_pem = c2pa_trust.load_trust_anchors() if trust_anchors_pem is None else trust_anchors_pem
    tsa_pem = c2pa_trust.load_tsa_anchors()
    cuts = _Cuts()
    common: dict[str, Any] = {
        "sdk_version": sdk_version(),
        "trust_list_sha256": c2pa_trust.anchors_sha256(trust_pem, tsa_pem),
    }
    if media_type.lower() not in _supported_media_types():
        return _absent(common)
    # Built outside the `try`: a settings error is a broken install, not a broken file.
    context = c2pa.Context.from_dict(c2pa_settings(trust_pem, tsa_pem))
    try:
        with (
            context,
            path.open("rb") as stream,
            c2pa.Reader(media_type, stream, None, context) as reader,
        ):
            raw = str(reader.json())
            state = reader.get_validation_state()
            embedded = bool(reader.is_embedded())
            remote = reader.get_remote_url()
    except (c2pa.C2paError.ManifestNotFound, c2pa.C2paError.NotSupported):
        return _absent(common)
    except c2pa.C2paError as err:
        message = str(err)
        remote_match = _REMOTE_RE.fullmatch(message)
        if remote_match:
            url = cuts.text(remote_match.group(1))
            return _absent(
                common, present=True, embedded=False, remote_url=url, truncated=cuts.truncated
            )
        return _unreadable(common, message)
    try:
        store = parse_json_bytes(raw.encode("utf-8"), "C2PA manifest store")
    except BadInputError as err:
        return _unreadable(common, str(err))
    if not isinstance(store, dict):
        return _unreadable(common, "C2PA manifest store is not a JSON object")
    return _summarise(store, state, embedded, remote, cuts, common)


def _absent(common: Mapping[str, Any], **changes: object) -> C2paResult:
    """The result without a store, with `changes` applied (validated like any result)."""
    return C2paResult.model_validate(
        {
            "present": False,
            "embedded": None,
            "remote_url": None,
            "validation_state": None,
            "failure_codes": [],
            "read_error": None,
            "active": None,
            "ingredients": [],
            "source_types": [],
            "dropped": 0,
            "truncated": False,
            **common,
            **changes,
        }
    )


def _unreadable(common: Mapping[str, Any], message: str) -> C2paResult:
    error = bounded_text(message, MAX_C2PA_TEXT)
    return _absent(
        common, present=True, validation_state="Invalid", read_error=error.text, truncated=error.cut
    )


class _Cuts:
    """Counts what normalisation refused (`dropped`) or cut (`truncated`) in one result."""

    def __init__(self) -> None:
        self.dropped = 0
        self.truncated = False

    def text(self, value: object) -> UntrustedText | None:
        if value is None:
            return None
        if not isinstance(value, str):
            self.dropped += 1
            return None
        bounded = bounded_text(value, MAX_C2PA_TEXT)
        self.truncated |= bounded.cut
        return bounded.text

    def pattern(self, pattern: str, value: object) -> str | None:
        """`value` if it matches `pattern`; None if absent; None and counted if refused."""
        if value is None:
            return None
        if isinstance(value, str) and matches(pattern, value):
            return value
        self.dropped += 1
        return None

    def time(self, value: object) -> str | None:
        """An RFC 3339 time with zone that is a real date; None and counted otherwise."""
        if value is None:
            return None
        if matches(ISO_TIME_RE, value) and _is_real_time(str(value)):
            return str(value)
        self.dropped += 1
        return None

    def codes(self, entries: Iterable[object]) -> list[str]:
        """Sorted unique status codes; an entry without a valid code is counted in `dropped`."""
        found: set[str] = set()
        for entry in entries:
            code = self.pattern(CODE_RE, _mapping(entry).get("code", ""))
            if code is not None:
                found.add(code)
        return self.capped(found)

    def capped(self, found: set[str]) -> list[str]:
        if len(found) > MAX_ACTIONS:
            self.truncated = True
        return sorted(found)[:MAX_ACTIONS]


def _is_real_time(value: str) -> bool:
    text = re.sub(r"\.([0-9]+)", lambda m: "." + m.group(1)[:6].ljust(6, "0"), value)
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _mapping(value: object) -> Json:
    return value if isinstance(value, Mapping) else {}


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _status_lists(results: object) -> tuple[list[Any], list[Any]]:
    """(success, failure) entries of a `validationResults.activeManifest` or a delta."""
    entries = _mapping(results)
    return _list(entries.get("success")), _list(entries.get("failure"))


# A success the reader reports in an ingredient delta replaces these recorded failures for the
# same URL (C2PA status codes that state the opposite of each other). Any other recorded failure
# stays, whatever the reader reports.
_REPLACES: Mapping[str, frozenset[str]] = {
    "signingCredential.trusted": frozenset({"signingCredential.untrusted"}),
    "claimSignature.validated": frozenset({"claimSignature.mismatch"}),
    "claimSignature.insideValidity": frozenset({"claimSignature.outsideValidity"}),
    "timeStamp.trusted": frozenset({"timeStamp.untrusted"}),
    "assertion.hashedURI.match": frozenset({"assertion.hashedURI.mismatch"}),
    "assertion.dataHash.match": frozenset({"assertion.dataHash.mismatch"}),
    "ingredient.manifest.validated": frozenset({"ingredient.manifest.mismatch"}),
}


def _well_formed(delta: object) -> bool:
    """Whether a delta's `validationDeltas` is an object whose status lists are lists (or absent);
    `_status_lists` reads any other form as empty."""
    entries = _mapping(delta).get("validationDeltas")
    return isinstance(entries, Mapping) and all(
        isinstance(entries.get(name, []), list) for name in ("success", "failure")
    )


def _deltas(
    results: Json,
) -> tuple[dict[tuple[str, str], tuple[list[Any], list[Any]]], set[tuple[str, str]]]:
    """The reader's own validation deltas per ingredient, keyed by (parent label, assertion);
    a delta whose URI has another form is keyed ("", uri) and attributed to no ingredient.
    Also the keys with a delta that is not well formed (`_well_formed`)."""
    found: dict[tuple[str, str], tuple[list[Any], list[Any]]] = {}
    malformed: set[tuple[str, str]] = set()
    for delta in _list(results.get("ingredientDeltas")):
        uri = _mapping(delta).get("ingredientAssertionURI")
        match = _DELTA_URI_RE.fullmatch(uri) if isinstance(uri, str) else None
        key = (match.group(1), match.group(2)) if match else ("", str(uri))
        if not _well_formed(delta):
            malformed.add(key)
        success, failure = _status_lists(_mapping(delta).get("validationDeltas"))
        known = found.setdefault(key, ([], []))
        known[0].extend(success)
        known[1].extend(failure)
    return found, malformed


def _ingredient_failures(ingredient: Json, delta: tuple[list[Any], list[Any]] | None) -> list[Any]:
    """An ingredient manifest's failures now: those its parent recorded at signing time, minus
    those a delta success replaces for the same URL (`_REPLACES`), plus the deltas' failures.
    A recorded `validation_status` list (older ingredients) counts as failures in full."""
    recorded = _mapping(ingredient.get("validation_results"))
    _, failures = _status_lists(recorded.get("activeManifest"))
    # Every recorded failure counts: a `validation_status` list next to `validation_results`,
    # and the failures the parent recorded for the ingredient's own parts (M3-11 audit).
    failures = [*failures, *_list(ingredient.get("validation_status"))]
    for delta in _list(recorded.get("ingredientDeltas")):
        failures += _status_lists(_mapping(delta).get("validationDeltas"))[1]
    successes, new_failures = delta if delta is not None else ([], [])
    replaced = {
        (code, _mapping(entry).get("url"))
        for entry in successes
        for code in _REPLACES.get(str(_mapping(entry).get("code")), ())
    }
    kept = [
        entry
        for entry in failures
        if (_mapping(entry).get("code"), _mapping(entry).get("url")) not in replaced
    ]
    return kept + list(new_failures)


def _summarise(
    store: Json,
    state: object,
    embedded: bool,
    remote: object,
    cuts: _Cuts,
    common: Mapping[str, Any],
) -> C2paResult:
    manifests = _mapping(store.get("manifests"))
    results = _mapping(store.get("validation_results"))
    deltas, malformed = _deltas(results)
    _, active_failures = _status_lists(results.get("activeManifest"))
    delta_failures = [entry for _, fails in deltas.values() for entry in fails]
    used_deltas: set[tuple[str, str]] = set()
    plain_keys: set[tuple[str, str]] = set()  # ingredients of summarised manifests naming none
    named_keys: set[tuple[str, str]] = set()  # ingredients that name a manifest, found or not
    source_types: set[str] = set()
    summaries: list[C2paManifestSummary] = []
    active_label = store.get("active_manifest")
    queue: deque[tuple[str, str, str | None, list[Any]]] = deque()
    if isinstance(active_label, str) and isinstance(manifests.get(active_label), Mapping):
        queue.append((active_label, "active", None, active_failures))
    expanded: set[str] = set()
    while queue:
        label, relationship, parent, failures = queue.popleft()
        if len(summaries) == MAX_MANIFESTS:
            cuts.truncated = True
            break
        manifest = _mapping(manifests.get(label))
        if cuts.pattern(LABEL_RE, label) is None:
            continue
        without_manifest: list[Relationship] = []
        plain_failures: list[Any] = []  # recorded failures of manifest-less ingredients (B-066)
        ingredients = _list(manifest.get("ingredients"))
        if len(ingredients) > MAX_INGREDIENTS:
            cuts.truncated = True
        for ingredient in ingredients[:MAX_INGREDIENTS]:
            entry = _mapping(ingredient)
            kind = entry.get("relationship")
            ingredient_relationship: Relationship = "other"
            if isinstance(kind, str) and kind in _RELATIONSHIPS:
                ingredient_relationship = kind  # type: ignore[assignment]
            else:
                cuts.dropped += 1
            child = entry.get("active_manifest")
            if child is not None:
                named_keys.add((label, str(entry.get("label"))))
            if child is not None and not matches(LABEL_RE, child):
                cuts.dropped += 1  # an unreadable label: kept visible as a manifest-less part
                child = None
            if not isinstance(child, str) or not isinstance(manifests.get(child), Mapping):
                without_manifest.append(ingredient_relationship)
                plain_failures += _ingredient_failures(entry, None)
                own_label = entry.get("label")
                if entry.get("active_manifest") is None and isinstance(own_label, str):
                    plain_keys.add((label, own_label))
            elif label not in expanded:
                key = (label, str(entry.get("label")))
                used_deltas.add(key)
                failures_now = _ingredient_failures(entry, deltas.get(key))
                queue.append((child, ingredient_relationship, label, failures_now))
        expanded.add(label)
        summary = _summary(
            cuts,
            manifest,
            label,
            relationship,
            parent,
            failures,
            without_manifest,
            plain_failures,
            source_types,
        )
        summaries.append(summary)
    # Deltas no summarised ingredient took (an unexpected URI, an ingredient without a label, or
    # one past a limit) still count in the store codes; they are counted as dropped. A delta
    # without failures of an ingredient that names no manifest (a plain-file part, listed in
    # `ingredients_without_manifest`) hides nothing and is not. A failing or malformed one, or one
    # whose key an ingredient naming a manifest shares, stays dropped: the gates read `dropped`,
    # not the store's `failure_codes`.
    clean_plain = {
        key for key in plain_keys - named_keys - malformed if key in deltas and not deltas[key][1]
    }
    cuts.dropped += len(set(deltas) - used_deltas - clean_plain)
    store_codes = set(cuts.codes(active_failures + delta_failures))
    for summary in summaries:
        store_codes.update(summary.failure_codes)
        store_codes.update(summary.ingredient_failure_codes)
    if len(source_types) > MAX_ACTIONS:
        cuts.truncated = True
    validation_state: ValidationState = (
        state if isinstance(state, str) and state in _STATES else "Invalid"  # type: ignore[assignment]
    )
    return C2paResult.model_validate(
        {
            **common,
            "present": True,
            "embedded": embedded,
            "remote_url": cuts.text(remote) if isinstance(remote, str) else None,
            "validation_state": validation_state,
            "failure_codes": cuts.capped(store_codes),
            "read_error": None,
            "active": summaries[0] if summaries else None,
            "ingredients": sorted(
                summaries[1:],
                key=lambda s: (s.label, s.parent_label or "", s.relationship, s.failure_codes),
            ),
            "source_types": sorted(source_types)[:MAX_ACTIONS],
            "dropped": cuts.dropped,
            "truncated": cuts.truncated,
        }
    )


def _summary(
    cuts: _Cuts,
    manifest: Json,
    label: str,
    relationship: str,
    parent: str | None,
    failures: list[Any],
    without_manifest: list[Relationship],
    plain_failures: list[Any],
    source_types: set[str],
) -> C2paManifestSummary:
    signature = _mapping(manifest.get("signature_info"))
    actions = _actions(cuts, manifest, source_types)
    return C2paManifestSummary.model_validate(
        {
            "label": label,
            "relationship": relationship,
            "parent_label": parent,
            "failure_codes": cuts.codes(failures),
            "claim_generator": cuts.text(_generator(manifest)),
            "signer_issuer": cuts.text(signature.get("issuer")),
            "signer_common_name": cuts.text(signature.get("common_name")),
            "signature_time": cuts.time(signature.get("time")),
            "actions": actions,
            "signed_capture": _signed_capture(cuts, manifest) if relationship == "active" else None,
            "ingredients_without_manifest": without_manifest,
            "ingredient_failure_codes": cuts.codes(plain_failures),
        }
    )


def _assertions(manifest: Json, labels: frozenset[str], *, raw: bool = False) -> list[Any]:
    """Data of the assertions whose label, without an instance suffix (`__1`), is in `labels`.

    Data that is not an object reads as `{}`, or is returned as it is with `raw`."""
    found: list[Any] = []
    for assertion in _list(manifest.get("assertions")):
        label = _mapping(assertion).get("label")
        if isinstance(label, str) and label.split("__", 1)[0] in labels:
            data = _mapping(assertion).get("data")
            found.append(data if raw else _mapping(data))
    return found


def _generator(manifest: Json) -> str | None:
    """`claim_generator` (v1 claims) or the names and versions of `claim_generator_info`."""
    legacy = manifest.get("claim_generator")
    if isinstance(legacy, str):
        return legacy
    parts = [
        " ".join(
            str(part)
            for part in (_mapping(info).get("name"), _mapping(info).get("version"))
            if isinstance(part, str)
        )
        for info in _list(manifest.get("claim_generator_info"))
    ]
    text = "; ".join(part for part in parts if part)
    return text or None


def _agent(value: object) -> object:
    """A `softwareAgent` as text: a string (v1) or the name and version of an object (v2)."""
    if isinstance(value, Mapping):
        parts = [value.get("name"), value.get("version")]
        return " ".join(part for part in parts if isinstance(part, str)) or None
    return value


def _source_type(item: Json) -> object:
    """The item's `digitalSourceType`, normalised when it is a string (ADR-0017 section 1)."""
    value = item.get("digitalSourceType")
    return normalise_source_type(value) if isinstance(value, str) else value


def _actions(cuts: _Cuts, manifest: Json, source_types: set[str]) -> list[C2paAction]:
    """Actions of every actions assertion; their source types (and those of action templates,
    which set defaults for actions) also go into `source_types`."""
    actions: list[C2paAction] = []
    # A structure that may hold actions but cannot be read is refused (`dropped`), never read as
    # empty, which would hide the source types it declares from the capture check (M4-08
    # audit): an `assertions` value that is not an array, an assertion that is not an object or
    # has no string label, an actions assertion whose data is not an object, and an `actions`
    # or `templates` value that is present but not an array.
    assertions = manifest.get("assertions")
    if assertions is not None and not isinstance(assertions, list):
        cuts.dropped += 1
    cuts.dropped += sum(
        not isinstance(item, Mapping) or not isinstance(item.get("label"), str)
        for item in _list(assertions)
    )
    for data in _assertions(manifest, _ACTION_LABELS, raw=True):
        if not isinstance(data, Mapping):
            cuts.dropped += 1
            continue
        for field in ("actions", "templates"):
            if data.get(field) is not None and not isinstance(data[field], list):
                cuts.dropped += 1
        # Templates set defaults for actions: by action name, or for every action ("*"). An
        # action without its own type takes its template's (M3-11 audit: an edit typed by its
        # template is still a generative edit). A template whose `action` is not a string (C2PA
        # 2.x requires an action name or "*") is refused: it counts in `dropped` and sets no
        # default, so it can only withhold tags; its source type still enters `source_types`,
        # where it blocks capture (ADR-0022 section 3, B-153). Templates that give one name (or
        # "*") different types conflict: the name gets no default (not even the "*" one) and
        # the conflict counts in `dropped`, so the result does not depend on their order
        # (B-158).
        named: dict[str, set[str]] = {}
        for template in _list(data.get("templates")):
            entry = _mapping(template)
            kind = cuts.pattern(SOURCE_TYPE_RE, _source_type(entry))
            if kind is not None:
                source_types.add(kind)
            name = entry.get("action")
            if not isinstance(name, str):
                cuts.dropped += 1
            elif kind is not None:
                named.setdefault(name, set()).add(kind)
        defaults: dict[str, str | None] = {}
        for name, kinds in sorted(named.items()):
            defaults[name] = next(iter(kinds)) if len(kinds) == 1 else None
            cuts.dropped += len(kinds) > 1
        for entry in _list(data.get("actions")):
            item = _mapping(entry)
            # Every action's source type counts, also of actions refused or past the limit.
            kind = cuts.pattern(SOURCE_TYPE_RE, _source_type(item))
            if kind is None and item.get("digitalSourceType") is None:
                action_name = item.get("action")
                key = action_name if isinstance(action_name, str) else ""
                kind = defaults[key] if key in defaults else defaults.get("*")
            if kind is not None:
                source_types.add(kind)
            if len(actions) == MAX_ACTIONS:
                cuts.truncated = True
                continue
            name = cuts.pattern(ACTION_RE, item.get("action", ""))
            if name is None:
                continue
            actions.append(
                C2paAction(
                    action=name,
                    digital_source_type=kind,
                    when=cuts.time(item.get("when")),
                    software_agent=cuts.text(_agent(item.get("softwareAgent"))),
                )
            )
    return actions


def _signed_capture(cuts: _Cuts, manifest: Json) -> C2paSignedCapture | None:
    """Capture fields of the first EXIF assertion of the active manifest, or None without one."""
    found = _assertions(manifest, _EXIF_LABELS)
    if not found:
        return None
    data = found[0]
    offset = cuts.pattern(OFFSET_RE, data.get("exif:OffsetTimeOriginal"))
    return C2paSignedCapture(
        datetime_original=_capture_time(cuts, data.get("exif:DateTimeOriginal"), offset),
        offset_time_original=offset,
        gps_lat=_gps(cuts, data.get("exif:GPSLatitude"), "NS", 90.0),
        gps_lon=_gps(cuts, data.get("exif:GPSLongitude"), "EW", 180.0),
    )


def _capture_time(cuts: _Cuts, value: object, offset: str | None) -> str | None:
    """ISO 8601 with offset when the value or `offset` gives one, else the EXIF form."""
    if value is None:
        return None
    if isinstance(value, str) and matches(ISO_TIME_RE, value) and _is_real_time(value):
        return value
    parts = _TIME_PARTS_RE.fullmatch(value) if isinstance(value, str) else None
    if parts is None or not _is_real_time("{}-{}-{}T{}:{}:{}+00:00".format(*parts.groups())):
        cuts.dropped += 1
        return None
    year, month, day, hour, minute, second = parts.groups()
    if offset is not None and _is_real_time(
        f"{year}-{month}-{day}T{hour}:{minute}:{second}{offset}"
    ):
        return f"{year}-{month}-{day}T{hour}:{minute}:{second}{offset}"
    return f"{year}:{month}:{day} {hour}:{minute}:{second}"


def _gps(cuts: _Cuts, value: object, refs: str, limit: float) -> float | None:
    """Signed decimal degrees from the XMP GPS form `DDD,MM.mmmR` or `DDD,MM,SS.sR`."""
    if value is None:
        return None
    parts = _GPS_RE.fullmatch(value) if isinstance(value, str) else None
    if parts is None or parts.group(4) not in refs:
        cuts.dropped += 1
        return None
    minutes = float(parts.group(2))
    seconds = float(parts.group(3) or 0)
    degrees = int(parts.group(1)) + minutes / 60 + seconds / 3600
    if minutes >= 60 or seconds >= 60 or degrees > limit:
        cuts.dropped += 1
        return None
    return round(-degrees if parts.group(4) in "SW" else degrees, 7)
