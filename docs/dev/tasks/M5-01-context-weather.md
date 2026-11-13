# M5-01: `context.py weather`: historical weather for the claimed time and place

- Status: ready
- Tags: none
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
  `domain:open-meteo.com`, detector family `weather`; the detector target rule for family
  `weather` and any `detector` item citing `irr.weather/1`: direction `contradicts`, target a time
  or place claim the record names (`DETECTOR_TARGET` otherwise).
- `doctor.py`: `IRR_OPEN_METEO_API_KEY` in the API-key line (informational).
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
  them with board.py claims").
- Request: `GET https://archive-api.open-meteo.com/v1/archive` with `latitude`, `longitude`
  rounded to 0.1 degrees (half away from zero), `start_date`/`end_date` (UTC dates of
  `start - 72 h` and `end`), `hourly=temperature_2m,precipitation,rain,snowfall,snow_depth,
  cloud_cover,weather_code,is_day`, `timezone=UTC`. With `IRR_OPEN_METEO_API_KEY` set, the
  subscription host `customer-archive-api.open-meteo.com` with the key in `apikey` (Open-Meteo's
  pricing page, read 2026-11-13: a subscription gives "an API key for the dedicated customer
  endpoint at customer-api.open-meteo.com. The API syntax is identical to the free tier — only
  the domain and key parameter differ"; the archive API takes the same `customer-` prefix; M5-07
  confirms it with a key). `apikey` is already in `SECRET_PARAMS`. The window is at most 31 days (longer: exit 2).
- A claimed day less than 5 days ago may come from ECMWF IFS only (ERA5 has a 5-day delay):
  record the API's answer as it is.
- Result (`irr.weather/1`, `context/weather-<sha8 of the request>.json`):

```json
{
  "claims": {"time": "C1", "place": "C2"},
  "request": {"lat": 39.5, "lon": -0.4, "start_date": "2024-10-26", "end_date": "2024-10-29"},
  "grid": {"lat": 39.47276, "lon": -0.3734436, "elevation_m": 20.0},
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
- Exit codes per `docs/SCRIPT-CONTRACT.md`: 2 input errors, 3 service unavailable or refused
  (including 429), 4 output path errors.

## Acceptance criteria

1. The Valencia fixture gives `summary.in_interval.precipitation_mm` 105.0 and cloud cover mean
   at least 95; values are taken from the response, never interpolated.
2. Coordinates sent are rounded to 0.1 degrees; the full-precision claim coordinates never appear
   in a request URL, the cache key or the envelope's `request` (test on the recorded request).
3. The window is `start - 72 h` to `end` in UTC dates; over 31 days is exit 2; a place without
   coordinates is exit 2; a missing claim or a claim of the wrong kind is exit 2.
4. With `IRR_OPEN_METEO_API_KEY` set, the key never appears in the envelope, stdout, logs or the
   cache (test with a dummy key).
5. Offline replay of every fixture gives byte-identical envelopes (except the envelope
   timestamp); an all-miss offline run is exit 3.
6. Board: a `detector` item of family `weather` citing the record and contradicting the time or
   place claim the record names is accepted (origin `domain:open-meteo.com`, cap 3); supporting,
   any other target, any other kind (`computed`, `read`) is refused (`DETECTOR_TARGET` or
   `FAMILY_UNDECLARED`) at add time and by `check`.
7. The record gives no gate tag (no predicate registered for `irr.weather/1`).
8. B-166: `tests/test_board_traced_outputs.py` no longer names `irr.context/1`.
9. The repository test that every production schema declares an origin or resolver covers
   `irr.weather/1`.

## Out of scope

The sun check (M5-02); any weather rule that decides (ADR-0026 section 2); other weather services.

## Decisions

## Outcome

## Follow-ups
