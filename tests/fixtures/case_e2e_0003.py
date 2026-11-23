"""Recorded answers of the regression case `cases/e2e-0003` (task M6-04).

Nothing found: the original camera picture (`camera.jpg` of `tests/fixtures/make_fixtures.py`,
with EXIF time and GPS) shared as "Geneva, this afternoon, 17 May 2024"; the person declines
the upload, so no reverse search runs. The only answers are the Open-Meteo archive's for the
claimed day (synthetic: mild, dry, partly cloudy). Licence: the project's (MIT).

Regenerate (after a change to what the scripts request), from `case.json`:
    uv run python -m tests.fixtures.case_e2e_0003
Before a dogfooding session (every plausible weather window):
    uv run python -m tests.fixtures.case_e2e_0003 --session
"""

from pathlib import Path

from tests.fixtures.case_web import FakeWeb, main_for, weather_windows

CASE = Path(__file__).resolve().parents[2] / "cases" / "e2e-0003"
CONTEXT = 'Shared in a group chat on 17 May 2024: "Geneva this afternoon"'


def web() -> FakeWeb:
    return FakeWeb()


def write_inputs(recorded: Path) -> None:
    """The case has no input files."""


REFERENCE = {
    "id": "e2e-0003", "title": "reference pipeline", "offline": True,
    "media": [{"fixture": "camera", "license": "MIT"}],
    "claimed_context": CONTEXT, "settings": {"report": "strict"},
    "search_skipped": "declined",
    "claims": [],
    "pipeline": [["intake.py", "--run", "{run}"]],
    "expected": {"verdict": "UNVERIFIED", "key_gates": []},
}  # fmt: skip

SESSION_WEATHER = weather_windows(
    [46.2], [6.1, 6.2], ["2024-05-13", "2024-05-14"], ["2024-05-17", "2024-05-18"]
)


def main() -> int:
    return main_for(CASE, web, REFERENCE, SESSION_WEATHER, write_inputs)


if __name__ == "__main__":
    raise SystemExit(main())
