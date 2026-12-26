"""Canonical shared TaxonomyTagPickerWidget used by Edit Ticket Metadata & Archive Ticket dialogs.

Zero sqlite3 imports, zero raw SQL, and zero QGraphicsBlurEffect.
"""

from __future__ import annotations

from src.ui.components.taxonomy_pill_selector import (
    FlowLayout,
    TaxonomyPillSelector,
    persist_taxonomy_assignments,
)


class TaxonomyTagPickerWidget(TaxonomyPillSelector):
    """Shared Cyber Neon Aurora tag picker (Platform + 9 Domains / 28 Subjects + Symptom + Resolution).

    Public API:
    - `set_initial_state(saved_tag_ids, suggested_tag_ids=())`
    - `selected_tag_ids() -> list[str]`
    - `clear_selection()`
    """


__all__ = [
    "FlowLayout",
    "TaxonomyPillSelector",
    "TaxonomyTagPickerWidget",
    "persist_taxonomy_assignments",
]
