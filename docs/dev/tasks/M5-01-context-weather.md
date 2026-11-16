# M5-01: `context.py weather`: historical weather for the claimed time and place

- Status: done
- Tags: none (changes `docs/EVIDENCE-RULES.md` sections 4 and 5: the PR waits for the maintainer)
- Depends on: M5-00
- Read first: `docs/decisions/0026-context-and-factcheck-gates.md` sections 3 and 5 and
  "Implementation choices"; `docs/SCRIPT-CONTRACT.md`; `docs/DATA-SOURCES.md` (Open-Meteo row);
  `docs/EVIDENCE-RULES.md` sections 4 and 5; `skills/is-it-really-real/scripts/irr_common/http.py`
  (`HttpClient`, recorded responses, `SECRET_PARAMS`), `revsearch.py` (a script with a service and
  an optional key), `irr_common/board_gates.py` (`register_origin`,
  `register_detector_families`, `detector_targets`); `tests/test_board_traced_outputs.py` (B-166)

## Goal

The agent can ask what the weather was at the claimed place and time: `context.py weather` reads
the Open-Meteo Historical Weather API for the claim's interval (plus 72 hours before), records the
hourly values and a short summary in `irr.weather/1`, and the board accepts it only as weak
evidence that contradicts a time or place claim (ADR-0026 sections 3 and 5). It never gives a
gate tag. It is the first subcommand of `context.py`; M5-02 adds `sun`.

## Deliverables

- `skills/is-it-really-real/scripts/context.py` (PEP 723 header, subcommand `weather`),
  `irr_common/context_model.py` (pydantic models of `irr.weather/1`; M5-02 adds `irr.context/1`),
  `irr_common/openmeteo.py` (request building, rounding, response parsing).
- Board declarations in `irr_common/gates/context.py`: `irr.weather/1` origin
  `domain:open-meteo.com`, detector family `weather` (detector-only schema). A new per-schema
  item-rule hook in `irr_common/board_gates.py`, `register_item_rule(schema, rule)`, where `rule`
  receives the item (kind, family, target, direction, pointer), its `GateContext` (the parsed
  cited record, the pointer, the target and the target claim's value) and the item's evaluated
  gate tags, and returns None or a refusal message; `board_evidence` runs it at add time and in `check` after the
  detector rules (last, once the gate tags are computed; see Decisions), reporting code `CONTEXT_RULE` (new in EVIDENCE-RULES section 9). The weather
  rule: direction `contradicts`, target the record's time or place claim (`claims.time`,
  `claims.place`); anything else is `CONTEXT_RULE`. M5-02 and M5-04 reuse the hook.
- Recorded responses under `tests/fixtures/http/openmeteo/` (Valencia 2024-10-29, a snowy day, a
  dry day, an error answer), recorded live in this task (the host is on the allow list) and
  trimmed to the requested variables.
- Docs: `docs/ARCHITECTURE.md` (inventory, run directory `context/weather-<sha8>.json`),
  `docs/DATA-SOURCES.md` (row verified, the commercial-use notice, attribution text),
  `docs/EVIDENCE-RULES.md` section 4 (family `weather`) and section 5 (origin).
- B-166: `tests/test_board_traced_outputs.py` stops using `irr.context/1` as an unregistered
  name (use an `irr.test/*` name).

## Interface

```
context.py weather --run RUN --time C<n> --place C<m> [--offline] [--out PATH]
```

- `--time`: a `time` claim with a value; `--place`: a `place` claim with `lat`, `lon`,
  `radius_m` (a place given only by name is exit 2: "the place claim has no coordinates; add
  them with board.py claim add").
- Request: `GET https://archive-api.open-meteo.com/v1/archive` with `latitude`, `longitude`
  rounded to 0.1 degrees (half away from zero), `start_date`/`end_date` (UTC dates of
  `start - 72 h` and `end`), `hourly=temperature_2m,precipitation,rain,snowfall,snow_depth,
  cloud_cover,weather_code,is_day`, `timezone=UTC`. The free endpoint only: Open-Meteo offers no trial, and its subscription for historical data is
  the paid Professional plan (pricing page, read 2026-11-13), so a subscription path cannot be
  tested and is not built (ADR-0026 section 5 as amended; `docs/dev/IDEAS.md` I-020). The request
  also sends `models=best_match` and the record keeps the API's answer as it is. The window, the 72 hours included, is at most 31 days (longer: exit 2); hours are taken from the
  first hour at or after `start - 72 h` to the last hour at or before `end`, both included.
- A claimed day less than 5 days ago may come from ECMWF IFS only (ERA5 has a 5-day delay):
  record the API's answer as it is.
- Result (`irr.weather/1`, `context/weather-<sha8>.json`, the sha8 of the canonical JSON of the
  two claim IDs and their values, so two checks of other claims never share a file and a re-run
  of the same check replaces only its own record):

```json
{
  "claims": {"time": "C1", "place": "C2"},
  "request": {"lat": 39.5, "lon": -0.4, "start_date": "2024-10-26", "end_date": "2024-10-29"},
  "grid": {"lat": 39.47276, "lon": -0.3734436, "elevation_m": 20.0},
  "model": "best_match",
  "units": {"precipitation": "mm", "snowfall": "cm", "...": "..."},
  "hours": [{"time": "2024-10-29T00:00Z", "temperature_2m": 18.1, "precipitation": 0.0, "...": 0}],
  "summary": {
    "in_interval": {"precipitation_mm": 105.0, "snowfall_cm": 0.0, "snow_depth_max_m": 0.0,
                    "cloud_cover_mean_pct": 99, "temperature_min_c": 15.2, "temperature_max_c": 21.0,
                    "weather_codes": [3, 51, 55, 61, 63, 65]},
    "before_72h": {"precipitation_mm": 4.1, "snowfall_cm": 0.0}
  },
  "radius_note": "the claimed circle (radius 25 km) is wider than one grid cell; values are for its centre",
  "attribution": "Weather data by Open-Meteo.com (CC BY 4.0), https://open-meteo.com/"
}
```

- Stdout summary: the claimed interval, the grid point, precipitation, snow, cloud cover and
  temperature range in the interval, and the line "Reanalysis values for a 9-25 km grid cell:
  they can miss local showers, hail, floods from upstream and fog; they never decide a verdict."
- Recording the fixtures live: Open-Meteo's free service may answer "Daily API request limit
  exceeded" from a shared cloud address (seen once in M5-00); retry once after a minute, and
  record only successful answers plus one recorded refusal for the exit-3 test.
- Exit codes per `docs/SCRIPT-CONTRACT.md`: 2 input errors, 3 service unavailable or refused
  (including 429), 4 output path errors.

## Acceptance criteria

1. The Valencia fixture (time claim 2024-10-29T00:00Z to 2024-10-29T23:00Z, place 39.47 N,
   0.38 W, radius 5 km) gives `summary.in_interval.precipitation_mm` 105.0 and cloud cover mean
   at least 95; values are taken from the response, never interpolated.
2. Coordinates sent are rounded to 0.1 degrees; the full-precision claim coordinates never appear
   in a request URL, the cache key or the envelope's `request` (test on the recorded request).
3. The window is `start - 72 h` to `end` in UTC dates; over 31 days is exit 2; a place without
   coordinates is exit 2; a missing claim or a claim of the wrong kind is exit 2.
4. The request carries no key and no media; the only place data sent are the rounded
   coordinates (test on the recorded request URL).
5. Offline replay of every fixture gives byte-identical envelopes (except the envelope
   timestamp); an all-miss offline run is exit 3.
6. Board: a `detector` item of family `weather` citing the record and contradicting the time or
   place claim the record names is accepted (origin `domain:open-meteo.com`, cap 3); supporting,
   or any other target, is refused as `CONTEXT_RULE`; any other kind (`computed`, `read`,
   `observed`) citing the record is refused as `DETECTOR_ONLY`; at add time and by `check`.
7. The record gives no gate tag (no predicate registered for `irr.weather/1`).
8. B-166: `tests/test_board_traced_outputs.py` no longer names `irr.context/1`.
9. The repository test that every production schema declares an origin or resolver covers
   `irr.weather/1`.

## Out of scope

The sun check (M5-02); any weather rule that decides (ADR-0026 section 2); other weather services.

## Decisions

- **Hours of the interval.** The spec fixes the whole window (first hour at or after
  `start - 72 h`, last hour at or before `end`). `summary.in_interval` starts at the hour that
  holds `start` (its floor), so an instant inside an hour has one hour, never none;
  `before_72h` is every earlier hour of the window. AC1's day (00:00 to 23:00) gives 24 hours.
- **`interval` in the record.** The result also states the time claim's value when the check
  ran (`interval.start`, `interval.end`), for the summary and for the item rule. The place
  claim's own coordinates are not stored: `request` holds the rounded ones.
- **The item rule also compares the claim's value.** Besides direction and target (the spec),
  `weather_rule` requires the target claim's value to be the one the record was made for (the
  time claim's interval equal to `interval`; the place claim's coordinates, rounded, equal to
  `request`), and the record to validate. A record of another run or a hand-edited copy with
  the same claim IDs is then `CONTEXT_RULE` too. This only narrows what is accepted.
- **Item rules run on the cited bytes**, recorded or not, of this run or another, and fail
  closed (a rule that raises or returns anything but None or a non-empty string refuses the
  item). They run last at add time, after the gate tags are computed, since they receive them.
- **Units are fixed.** An answer whose `hourly_units` are not the documented ones (°C, mm, cm,
  m, %, `wmo code`) is exit 3; the record's `units` are the script's table, so no text of the
  service enters the result. The refusal reason quoted on stderr is stripped of invisible
  characters and cut at 200 characters.
- **Refusals.** Any status but 200 is exit 3 with the service's reason (the recorded refusal is
  HTTP 400 for a date in the future); a time before 1940 is exit 2 without a request. A future
  date is left to the service (a local check would depend on the clock).
- **Missing values** (null, a day too recent for the archive) stay None; sums and extremes use
  the values given, a summary field is None when every value is missing, and the envelope
  carries a warning with the count.
- **`radius_note`** appears when the circle's diameter is over 11 km (0.1 degrees, the rounding
  step), so the 5 km circle of AC1 has none and the spec's 25 km example has one.
- **Envelope input** is `board.json` with the sha256 of the bytes read (the claims come from
  it), as `board.py check --json` records it. The record does not trace to the subject, which
  only `computed` evidence and gate tags need; neither applies to it.
- **Rounding** lives in `context_model.py` (`round_tenth`, pydantic-only) so the board's item
  rule can use it without loading the HTTP client; `gates/context.py` never imports
  `openmeteo.py`.
- **B-166.** The test needs a production-like name without registrations: an `irr.test/*` name
  accepts any family, so it could not show "declares no families". It now uses
  `irr.unregistered/1`, a name no script writes.
- **Fixtures** were recorded live on 2026-11-15 with the script's own request builder (four
  answers, about 5 kB each; nothing to trim, the request names the variables). No rate-limit
  answer was seen.

- **`model`** is the model asked for (`best_match`): the archive's answer does not name the
  reanalysis it chose, so "the model actually used" (ADR-0026, "Implementation choices")
  cannot be recorded beyond that.
- **Cache.** Weather answers are cached for one day (not the client's seven): an answer for a
  recent day holds empty values the archive fills in later.

## Outcome

`context.py weather` writes `irr.weather/1` (`context/weather-<sha8>.json`) from the Open-Meteo
archive for a time claim and a place claim: models in `irr_common/context_model.py`, request
and parsing in `irr_common/openmeteo.py`. The board declares the schema in
`irr_common/gates/context.py` (origin `domain:open-meteo.com`, detector family `weather`, no
predicate) and gained the per-schema item rule (`board_gates.register_item_rule`, code
`CONTEXT_RULE`). Four answers were recorded live for the tests. EVIDENCE-RULES sections 3, 4, 5,
9 and 10 (new invariant I18) changed, so the PR waits for the maintainer. Deviations from the
spec are listed under "Decisions" (the interval's first hour, `interval` in the record, the
rule also comparing the claim's value, the B-166 name).

## Follow-ups

- (reviewer) Open-Meteo's `precipitation`, `rain` and `snowfall` are sums of the hour before
  the stamp, and the window ends at the last hour at or before `end` (spec, AC1). For an
  instant at 14:30 the only row is 14:00 (13:00 to 14:00); rain at 14:30 is in the 15:00 row,
  which is not asked for. `--help` says so. Decide whether the interval should also take the
  hour after `end` (a change of the spec's window and of AC1's sum). To the backlog.
- (reviewer) The item rule sees only the target claim's value, so a record made for another
  interval can be cited against its place claim (stated in EVIDENCE-RULES section 4). Binding
  both values needs the other claim in the rule's context, which I9 keeps out of predicates.
- (reviewer) EVIDENCE-RULES section 7 still describes `CONTEXT_CONTRA` as "weather or
  sun-position"; M5-04 rewrites that row.
- (evidence-auditor) Three escapes of the item rule in the first commit (a copy without a
  `.json` suffix, a copy with a BOM, a record nested too deeply) were closed in this task;
  `tests/adversarial/test_board_m5_01_attacks.py` keeps them and the attacks that held.
- (evidence-auditor) The family `weather` is bound only on the record: a `detector` item of
  family `weather` on another file is an ordinary detector item (stated in EVIDENCE-RULES
  section 5). Decide in M5-04 whether the family should be bound wherever it is used, as the
  forensic families are.
- (reviewer) The commercial-use notice for `SKILL.md` (ADR-0026 section 5) belongs to M6-01.
