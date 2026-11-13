# M5-02: `context.py sun`: the sun's position for the claimed time and place, against what the picture shows

- Status: ready
- Tags: none
- Depends on: M5-01 (`context.py` and `context_model.py` exist)
- Read first: `docs/decisions/0026-context-and-factcheck-gates.md` sections 1-4 and
  "Implementation choices"; `docs/SCRIPT-CONTRACT.md`; `docs/EVIDENCE-RULES.md` sections 2, 5
  and 7; `skills/is-it-really-real/scripts/irr_common/perceptual.py` (an own implementation with a
  parity test against a dev-only library: `tests/test_irr_common_perceptual.py`)

## Goal

`context.py sun` computes where the sun was over the claimed interval and place circle, records
what the agent says the picture shows (closed vocabulary, with the crop that shows it), and
states for each decisive rule of ADR-0026 section 2 whether the sun rules out the observation.
The record (`irr.context/1`) is the source of `CONTEXT_CONTRA`, whose predicate M5-04 adds. No
network, no model.

## Deliverables

- `irr_common/sun.py`: NOAA solar position (declination, equation of time, hour angle; geometric
  elevation and azimuth), pure functions on UTC datetimes; the exact extremes over a spherical
  cap; module docstring with the source of the equations
  (<https://gml.noaa.gov/grad/solcalc/calcdetails.html>, NOAA Global Monitoring Laboratory,
  read in this task) and its accuracy.
- `context.py sun` subcommand; `irr.context/1` models in `irr_common/context_model.py`.
- Board declarations in `irr_common/gates/context.py`: `irr.context/1` origin `subject`, the
  family `sun` for `computed` items (no predicate yet: M5-04).
- Dev dependency `astral` (Apache-2.0) for a parity test only (`uv add --group dev astral`).
- Docs: `docs/ARCHITECTURE.md` (inventory, `context/sun-<sha8>.json`), `docs/DATA-SOURCES.md`
  (the NOAA equations replace "astral or equivalent"; astral as test-only).

## Interface

```
context.py sun --run RUN --time C<n> --place C<m> --shows WORD [--shows WORD ...]
               --crop PATH [--shadow-azimuth DEG] [--out PATH]
```

- Vocabulary (`--shows`, closed, argparse choices): decisive `direct-sunlight`, `night-sky`;
  recorded only `clear-sky`, `overcast`, `rain-falling`, `wet-ground`, `snow-falling`,
  `snow-lying`, `flooding`. `--shadow-azimuth` (0-360, degrees from north, as the agent read it)
  is recorded only.
- `--crop`: a run-relative image the agent made from the subject (not under `input/`, decoded
  through `irr_common.media`, recorded with its sha256 in the envelope inputs). Missing or not an
  image: exit 2.
- Claims as in M5-01 (time with a value; place with coordinates). The interval is at most 7 days
  (longer: exit 2, "a claim this vague cannot be checked against the sun").
- Computation: the interval sampled every minute from `start` to `end` (both included); at each
  instant the subsolar point; the geometric elevation extremes over the cap of angular radius
  `radius_m / 6371008.8 m` (radians) around the claimed centre: `90 - min(180, d + r)` and
  `90 - max(0, d - r)` degrees, `d` the angular distance from the centre to the subsolar point.
  The record keeps the overall minimum and maximum elevation with their instants, the centre's
  elevation and azimuth at `start`, `end` and the midpoint, and sunrise/sunset at the centre on
  each claimed UTC date (for the report; not used by rules).
- Rules (ADR-0026 section 2), each `{rule, observation, threshold_deg, extreme_deg, mismatch}`:
  `direct-sunlight` mismatches when `max_elevation <= -2.0`; `night-sky` when
  `min_elevation >= 10.0`. Only rules whose observation was given are listed.
- Result (`irr.context/1`, `context/sun-<sha8>.json`):

```json
{
  "check": "sun",
  "claims": {"time": "C1", "place": "C2"},
  "claim_values": {"time": {"start": "...", "end": "..."}, "place": {"lat": 50.45, "lon": 30.52, "radius_m": 5000}},
  "interval": {"start": "2025-07-15T20:30:00Z", "end": "2025-07-15T20:30:00Z", "step_s": 60},
  "place": {"lat": 50.45, "lon": 30.52, "radius_m": 5000},
  "observations": ["direct-sunlight"], "shadow_azimuth_deg": null,
  "crop": {"path": "crops/street.png", "sha256": "..."},
  "elevation": {"min_deg": -15.1, "min_at": "...", "max_deg": -14.9, "max_at": "..."},
  "centre": [{"at": "...", "elevation_deg": -15.0, "azimuth_deg": 321.4}],
  "sunrise_sunset": [{"date": "2025-07-15", "sunrise": "...", "sunset": "..."}],
  "rules": [{"rule": "direct-sunlight", "threshold_deg": -2.0, "extreme_deg": -14.9, "mismatch": true}]
}
```

- `claim_values` are the claims' values as `board.py` stored them when the check ran (M5-04's
  predicate gives no tag once a claim changed).
- Stdout summary: the sun's elevation range over the claim, each rule's result, and "A mismatch
  rests on what you said the crop shows; the report puts the crop next to these numbers."

## Acceptance criteria

1. `sun.py` agrees with `astral` within 0.05 degrees in elevation and 0.1 degrees in azimuth over
   1,000 seeded instants (years 1950-2050) and places (latitudes -89 to 89).
2. The cap extremes equal a brute-force search over 3,600 points of the circle and its centre
   (within 0.01 degrees) for random caps, including caps containing the subsolar or antisolar
   point (extreme +90 or -90).
3. Kyiv, 2025-07-15 20:30 UTC (23:30 local), radius 5 km, `direct-sunlight`: mismatch true
   (maximum about -15 degrees). The same at 09:00 UTC: mismatch false.
4. `night-sky` at local noon in summer: mismatch true; at sunset: false (minimum below +10).
5. Margins are inclusive: a maximum of exactly -2.0 mismatches, -1.99 does not (tests on
   constructed extremes).
6. Polar cases without special code (radius 1 km, a 24-hour interval on the date):
   Longyearbyen (78.22 N, 15.65 E) on 21 June with `night-sky` mismatches (minimum about
   78.22 + 23.44 - 90 = 11.7 degrees); Tromsø (69.65 N, 18.96 E) on 21 June with `night-sky`
   does not (minimum about 3.1); Tromsø on 21 December with `direct-sunlight` mismatches
   (maximum about 90 - 69.65 - 23.44 = -3.1). Assert the computed values within 0.3 degrees.
7. A whole-day interval gives no mismatch for either rule; a 7-day interval is accepted, 8 days
   is exit 2; a place without coordinates is exit 2; a crop that is not an image is exit 2.
8. Records are deterministic: the same inputs give byte-identical envelopes (except the
   timestamp); no network call is made (the test forbids sockets).
9. Board: `irr.context/1` declares origin `subject` and the computed family `sun` (repository
   test covers the schema); no tag yet.

## Out of scope

The predicate and the board rules for `CONTEXT_CONTRA` (M5-04); deciding from shadow direction,
snow, rain or floods (ADR-0026 section 2).

## Decisions

## Outcome

## Follow-ups
