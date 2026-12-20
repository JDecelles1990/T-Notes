"""Pure-Python state resolver for 2-stage Ctrl+A smart selection inside boxes."""

from __future__ import annotations

from typing import Literal


def compute_next_select_all_action(
    sel_start: int,
    sel_end: int,
    box_span: tuple[int, int] | None,
) -> Literal["select_box", "select_all"]:
    """Decides whether the next Ctrl+A press selects the enclosing box or the entire ticket."""
    if box_span is None:
        return "select_all"

    box_start, box_end = box_span
    if box_end <= box_start:
        return "select_all"

    norm_start = min(sel_start, sel_end)
    norm_end = max(sel_start, sel_end)

    if norm_start == box_start and norm_end == box_end:
        return "select_all"

    if norm_start < box_start or norm_end > box_end:
        return "select_all"

    return "select_box"
