"""`agora run --repeat N`: hold the same debate N times, one after the other."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from agora.debate import run_debate


def model_calls(speakers: int, rounds: int, interventions: bool = True) -> int:
    """Model calls of one full debate: every turn, one moderator check per round from round 2, the synthesis.

    With ``--dynamic`` a debate can end earlier and need fewer. Retries after a provider error are not counted.
    """
    return speakers * rounds + (rounds - 1 if interventions else 0) + 1


def repeat_folder(output_dir: str | Path, topic: str) -> Path:
    """Create an empty folder for the runs, so their files never mix with other debates."""
    slug = re.sub(r"[^\w]+", "_", topic.lower())[:40].strip("_")
    stem = f"repeat_{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    number = 1
    Path(output_dir).mkdir(parents=True, exist_ok=True)  # an error here is no taken name, so not inside the loop
    while True:
        folder = Path(output_dir) / (stem if number == 1 else f"{stem}_{number}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            number += 1


def repeat_debate(
    times: int, folder: str | Path, announce: Callable[[int], None], **debate
) -> tuple[list[str], Optional[BaseException]]:
    """Run the debate ``times`` times into ``folder``; return the reports and what stopped it early, if anything.

    ``debate`` are the arguments of ``run_debate``. The first error (or Ctrl+C) ends the series: the runs
    before it are finished and paid for, so they are returned, and no further call is made. While streaming, the
    renderer has already printed the error and raises ``SystemExit`` (code 0 for Ctrl+C); that ends the series, too.
    """
    reports: list[str] = []
    for number in range(1, times + 1):
        announce(number)
        try:
            reports.append(run_debate(output_dir=str(folder), **debate))
        except (Exception, KeyboardInterrupt, SystemExit) as exc:
            return reports, exc
    return reports, None
