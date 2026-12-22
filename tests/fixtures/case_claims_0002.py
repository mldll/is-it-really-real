"""Recorded answers and inputs of the regression case `cases/claims-0002` (task M9-10).

Claims mode, `SUPPORTED`: a message says that the bridge of the invented town of Riverton is open
again. Three pages say so: an agency story on `example.org`, the same story in another site's
frame on `example.com`, and a report of its own on `example.net`. `textmatch.py` finds the two
copies near-identical and the board counts them as one origin, so the claim has two independent
sources, not three. The variant `copies-only` cites the two copies alone: one origin, and the
claim stays `UNVERIFIED`.

Every text is synthetic, written for the case, under RFC 2606 domains. Licence: the project's
(MIT).

Regenerate (after a change to what the scripts request), from `case.json`:
    uv run python -m tests.fixtures.case_claims_0002
"""

import json
from pathlib import Path

from tests.fixtures.case_web import FakeWeb, main_for, page

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "cases" / "claims-0002"
AGENCY_PAGE = "https://www.example.org/news/riverton-bridge-reopens"
COPY_PAGE = "https://valley.example.com/regional/bridge-open-again"
REPORT_PAGE = "https://riverton.example.net/2026/09/first-bus-over-the-bridge"
AGENCY_STORY = [
    "RIVERTON (Agency) - The bridge over the Lowen at Riverton reopened to traffic on 4 "
    "September 2026, five months after a flood damaged two of its piers, the regional roads "
    "office said.",
    "Engineers replaced the bearings of both piers and laid a new surface on the 180-metre "
    "deck. The work cost 6.2 million, a little less than planned, and ended nine days early.",
    "During the closure drivers had to use the crossing at Eastmere, a detour of 22 kilometres. "
    "The roads office said that lorries over 30 tonnes would still have to take that route "
    "until load tests are finished in October.",
]


def web() -> FakeWeb:
    return FakeWeb(
        routes={
            AGENCY_PAGE: page(
                "Riverton bridge reopens", AGENCY_STORY, published="2026-09-04T12:00:00Z"
            ),
            COPY_PAGE: page(
                "Bridge open again",
                [
                    "Valley Pages: news for the valley, every day.",
                    *AGENCY_STORY,
                    "More from Valley Pages: market days in September; a new cycle path.",
                ],
                published="2026-09-04T13:10:00Z",
            ),
            REPORT_PAGE: page(
                "The first bus over the bridge",
                [
                    "At ten past six this morning, Friday 4 September 2026, the number 7 bus was "
                    "the first vehicle to cross the reopened Riverton bridge. I stood at the "
                    "eastern end with some thirty neighbours, a brass band and a very cold flask "
                    "of tea.",
                    "The driver sounded the horn all the way over. Her route had ended at the "
                    "mill since April, and pupils had walked across the footbridge to reach the "
                    "school. The baker on the square gave away rolls until they ran out.",
                ],
                published="2026-09-04T07:45:00Z",
            ),
        }
    )


def write_inputs(recorded: Path) -> None:
    lines = [AGENCY_PAGE, COPY_PAGE, REPORT_PAGE]
    (recorded / "results.txt").write_text("\n".join(lines) + "\n", "utf-8", newline="\n")


def main() -> int:
    case = json.loads((CASE / "case.json").read_text("utf-8"))
    return main_for(CASE, web, case, None, write_inputs)


if __name__ == "__main__":
    raise SystemExit(main())
