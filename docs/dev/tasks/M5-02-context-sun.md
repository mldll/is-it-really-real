# M5-02: `context.py sun`: the sun's position for the claimed time and place, against what the picture shows

- Status: done
- Tags: none (changes `docs/EVIDENCE-RULES.md` sections 4, 5 and 9: the PR waits for the maintainer)
- Depends on: M5-01 merged (`context.py`, `context_model.py` and `register_item_rule` exist;
  branches never stack, so this task starts after the maintainer approved and merged M5-01)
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
  (<https://gml.noaa.gov/grad/solcalc/calcdetails.html>, NOAA Global Monitoring Laboratory;
  `gml.noaa.gov` is not on the session's allow list, and the parity test against `astral` is
  what checks the implementation) and its accuracy.
- `context.py sun` subcommand; `irr.context/1` models in `irr_common/context_model.py`.
- Board declarations in `irr_common/gates/context.py`: `irr.context/1` origin `subject`, the
  computed family `sun`, and its item rule through `register_item_rule` (M5-01): only `computed`
  items of family `sun`, direction `contradicts`, target the record's time or place claim
  (`CONTEXT_RULE` otherwise); `irr.context/1` is not quotable (`read` items refused, EVIDENCE-RULES
  section 4's list and I13), so no item can cite a sun record in any other way while M5-04's
  predicate is missing. Until M5-04 recomputes, the rule also refuses a `computed` item at a rule
  whose stored `mismatch` is false. M5-04 adds the predicate and replaces that refusal by the
  recomputed one.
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
  through `irr_common.media`). Missing or not an image: exit 2. The envelope's inputs list every
  board subject file (path and sha256) and the crop, so the record traces to the subject
  (`outputs.traces_to_subject`, EVIDENCE-RULES section 4). The crop's path is agent-chosen text:
  shown only cleaned and at most 120 characters.
- Claims as in M5-01 (time with a value; place with coordinates). The interval is at most 7 days
  (longer: exit 2, "a claim this vague cannot be checked against the sun").
- Computation: the interval sampled every minute from `start` to `end` (both included); at each
  instant the subsolar point; the geometric elevation extremes over the cap of angular radius
  `radius_m / 6371008.8 m` (radians) around the claimed centre: `90 - min(180, d + r)` and
  `90 - max(0, d - r)` degrees, `d` the angular distance from the centre to the subsolar point.
  The record keeps the overall minimum and maximum elevation with their instants, the centre's
  elevation and azimuth at `start`, `end` and the midpoint, and sunrise/sunset at the centre on
  each claimed UTC date (for the report; not used by rules).
- Rules (ADR-0026 section 2), each `{rule, observation, threshold_deg, extreme_deg, mismatch}`
  (`rule` and `observation` carry the same word today; both are kept so a later rule can read
  one observation in two ways):
  `direct-sunlight` mismatches when `max_elevation <= -2.0`; `night-sky` when
  `min_elevation >= 10.0`. Only rules whose observation was given are listed.
- Result (`irr.context/1`, `context/sun-<sha8>.json`, the sha8 of the canonical JSON of the two
  claim IDs and values, the sorted observations, the shadow azimuth and the crop's sha256):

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
  "rules": [{"rule": "direct-sunlight", "observation": "direct-sunlight", "threshold_deg": -2.0,
             "extreme_deg": -14.9, "mismatch": true}]
}
```

- `claim_values` are the claims' values as `board.py` stored them when the check ran. M5-04's
  predicate recomputes from `claim_values` only (`interval` and `place` are derived copies for
  display) and gives no tag when the target claim's current value differs.
- Stdout summary: the sun's elevation range over the claim, each rule's result, and "A mismatch
  rests on what you said the crop shows; the report puts the crop next to these numbers."

## Acceptance criteria

1. `sun.py` agrees with `astral` (`elevation(..., with_refraction=False)`, `azimuth`) within 0.05
   degrees in elevation over 1,000 seeded instants (years 1950-2050) and places (latitudes -89 to
   89), and within 0.1 degrees in azimuth where the elevation is below 89 degrees (the azimuth is
   undefined at the zenith).
2. The cap extremes equal a brute-force search over a dense sample of the whole disk (a polar
   grid of 100 radii by 360 bearings, plus the centre) within 0.05 degrees for random caps, and
   are exactly +90 or -90 for caps containing the subsolar or antisolar point anywhere inside.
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
7. At mid-latitudes (up to 60 degrees) a whole-day interval gives no mismatch for either rule; a 7-day interval is accepted, 8 days
   is exit 2; a place without coordinates is exit 2; a crop that is not an image is exit 2.
8. Records are deterministic: the same inputs give byte-identical envelopes (except the
   timestamp); no network call is made (the test forbids sockets).
9. Board: `irr.context/1` declares origin `subject` and the computed family `sun` (repository
   test covers the schema); no tag yet.

10. Board, at add time and by `check`: a `computed` item of family `sun` contradicting the
    record's time claim, or its place claim, at a rule with a stored mismatch, is accepted and
    the record is a traced output of the run (its inputs list the subject files and the crop); a
    supporting item, another target, another family, or a rule whose stored `mismatch` is false
    is refused as `CONTEXT_RULE`; `read`, `observed` and `inferred` items citing the record are
    refused.

## Out of scope

The predicate and the board rules for `CONTEXT_CONTRA` (M5-04); deciding from shadow direction,
snow, rain or floods (ADR-0026 section 2).

## Decisions

- **The item must point at a rule** (`--pointer /result/rules/<i>`): "a rule whose stored
  `mismatch` is false" needs a rule to look at, so an item without a pointer, or pointing
  elsewhere in the record, is refused (`CONTEXT_RULE`). M5-04's predicate can tag the same
  object.
- **The item rule also requires the target claim's current value to be the recorded one**
  (`claim_values`; for a place the circle's `lat`, `lon`, `radius_m`, the name is not used), as
  the weather rule does. The spec asks this of M5-04's predicate only; without it an ungated
  `computed` item could count against a claim that was changed after the check. Stricter than
  the spec, never weaker.
- **A record must be consistent with itself to validate** (`SunResult`): interval and place
  equal `claim_values`, observations sorted and distinct, rules equal to what
  `evaluate_rules` gives for the stored observations and extremes. A record whose `mismatch`
  does not follow from its own numbers is "not a valid irr.context/1 record".
- **Stored extremes are rounded outwards to 0.001 degrees** (the lowest down, the highest up,
  `round_extremes`) **and the rules read the stored values**, so a record's rules can be
  recomputed from its own numbers and rounding never creates a mismatch inside a margin. The
  inclusive margins of AC5 are tested on `evaluate_rules`.
- **"Another family" at add time** is refused by the earlier family rules (`FAMILY_UNDECLARED`,
  or "family ... is detector output" for a detector family on a `computed` item) before the
  item rule runs; on a board, `check` reports `CONTEXT_RULE` (and the family code). AC10's
  list reads "refused as `CONTEXT_RULE`"; the tests assert the refusal at add time and
  `CONTEXT_RULE` from `check`. The same holds for `read` (`READ_NOT_FETCHED` first).
- **Envelope inputs**: `board.json` (the claims were read from it, as `context.py weather`
  records it), every subject file, the crop.
- **Crop rules**: a path under `input/` or `.irr/` is exit 2 (the subject copy is not a crop
  the agent made); a path outside the run is exit 4 (`RunDir.resolve_inside`); `--out` equal
  to the crop is exit 4.
- **Sunrise and sunset** are the first upward and downward passes of the centre of the sun
  through -0.833 degrees within each UTC date of the interval (found on the minute grid, then
  by bisection to the second); `null` on a date without one. Far from Greenwich the sunset of
  a UTC date can precede its sunrise. No rule reads them.
- **`centre`** lists `start`, the midpoint and `end`, without repeats (one row for an instant).
- **`context.py` now declares Pillow and numpy** in its PEP 723 header (the crop is decoded
  through `irr_common.media`); `irr_common/sun.py` uses the standard library only and
  `context_model.py` stays pydantic-only, so `board.py` loads neither Pillow nor numpy.
- **A circle wider than the earth** (any `radius_m`; the board sets no upper limit) spans
  -90 to +90 and never mismatches.

## Outcome

`context.py sun`, `irr_common/sun.py`, the `irr.context/1` models and the board declarations
are in place; EVIDENCE-RULES sections 3, 4, 5 and 9 and invariants I13 and I19 state the rules.
The parity test against `astral` 3.2 passes (1,000 seeded cases, 0.05 degrees in elevation,
0.1 in azimuth); sunrise and sunset agree with `astral` within two minutes at three places.

## Follow-ups

- (M5-04) The item rule and the predicate see only the target claim's value: a sun item
  against the time claim survives a later change of the check's place claim (and the reverse).
  Stated in EVIDENCE-RULES section 4; M5-04 decides whether the conflict check or `check`
  should read both claims of the record.
- (evidence-auditor) `context.py sun --out board.json` replaced the board with the record
  (as `context.py weather` did since M5-01); `context.py` now refuses it (exit 4). Other
  scripts that read the board were not probed: a general refusal of `board.json` in
  `RunDir.output_path` is backlog item B-189.
- (M5-04, evidence-auditor) `SunResult` does not check the 7-day limit, `start <= end`, or
  that `min_at`, `max_at`, `centre` and `sunrise_sunset` lie in the interval; the recomputing
  predicate must start from `claim_values` only and apply the limits itself.
- (reviewer, non-blocking) AC7's whole-day case is tested on `elevation_range` at one
  longitude, not through the CLI.
