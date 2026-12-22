"""Recorded answers and inputs of the regression case `cases/claims-0001` (task M9-10).

Claims mode, `CONTRADICTED`: a post says that the council of the invented town of Marlow Bay cut
off the tap water of every home. A review on the address of a listed fact-checker rates that
claim false, which decides it (`FACTCHECK_RATED`); a second claim has one source and stays open.

Everything is synthetic, written for the case: the post, the review and the local report. A
rating counts only from a site of the bundled list (`data/factcheckers.json`), so the review is
served under such a site's address, which never published it; its title and text say so. The
other pages use RFC 2606 domains. Licence: the project's (MIT).

Regenerate (after a change to what the scripts request), from `case.json`:
    uv run python -m tests.fixtures.case_claims_0001
"""

import json
from pathlib import Path

from tests.fixtures.case_web import FakeWeb, main_for, page

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "cases" / "claims-0001"
REVIEW_PAGE = "https://www.factcheck.org/synthetic-test-page/marlow-bay-tap-water/"
LOCAL_PAGE = "https://harbour-news.example.org/2026/06/water-points"
REVIEWED = "The council of Marlow Bay cut off the tap water in all 14,000 homes"


def web() -> FakeWeb:
    review = {
        "@context": "https://schema.org",
        "@type": "ClaimReview",
        "claimReviewed": REVIEWED,
        "reviewRating": {"@type": "Rating", "alternateName": "False"},
    }
    return FakeWeb(
        routes={
            REVIEW_PAGE: page(
                "Synthetic test page: tap water in Marlow Bay",
                [
                    "This page was written for the tests of an open-source project. No "
                    "fact-checker published it, and the town of Marlow Bay does not exist.",
                    "The water company's log shows that the supply was never cut off. On 2 June "
                    "2026 it lowered the pressure in two streets near the harbour, 160 homes in "
                    "all, for four hours, while a valve was replaced. The council told us that it "
                    "gave no order to close the network, and laboratory samples taken on the same "
                    "day at six taps met every limit for drinking water.",
                ],
                published="2026-06-04T09:00:00Z",
                reviews=[review],
            ),
            LOCAL_PAGE: page(
                "Water points at the harbour",
                [
                    "The council opened three water points at the harbour on Tuesday for the "
                    "residents of the two streets where a valve was being replaced. Volunteers "
                    "of the rowing club carried bottles to older neighbours, and the points "
                    "closed again in the evening, when the pressure was back to normal. About "
                    "forty people had used them by then, the harbour office said.",
                ],
                published="2026-06-02T19:30:00Z",
            ),
        }
    )


def write_inputs(recorded: Path) -> None:
    (recorded / "reviews.txt").write_text(REVIEW_PAGE + "\n", "utf-8", newline="\n")
    (recorded / "results.txt").write_text(LOCAL_PAGE + "\n", "utf-8", newline="\n")


def main() -> int:
    case = json.loads((CASE / "case.json").read_text("utf-8"))
    return main_for(CASE, web, case, None, write_inputs)


if __name__ == "__main__":
    raise SystemExit(main())
