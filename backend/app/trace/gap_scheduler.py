"""Review scheduling for saved gaps. Pure logic: the caller supplies the time and stores the result."""

from datetime import datetime, timedelta
from typing import Literal

# A gap counts as remediated after this many practice passes in a row.
REMEDIATED_AFTER = 3


def next_review_after(
    event: Literal["saved", "practice_pass", "practice_fail"],
    pass_count: int,
    now: datetime,
) -> tuple[datetime, int]:
    """Returns (next_review_at, new_pass_count) after one event on a gap."""
    if event == "saved":
        return now + timedelta(days=1), 0
    if event == "practice_pass":
        new_count = pass_count + 1
        # Passes space out: a first pass waits three days, later passes a week.
        days = 3 if new_count == 1 else 7
        return now + timedelta(days=days), new_count
    if event == "practice_fail":
        return now + timedelta(days=1), 0
    raise ValueError(f"unknown gap event: {event!r}")
