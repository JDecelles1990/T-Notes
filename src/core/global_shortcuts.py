"""Centralized shortcut matching helpers invoked by application event filters."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt


def match_global_shortcut(
    key: int,
    *,
    has_ctrl: bool,
    has_shift: bool,
    has_alt: bool,
) -> Optional[str]:
    """Maps global Ctrl+P / Ctrl+Shift+P / Ctrl+Shift+N / Ctrl+Alt+T / Ctrl+Alt+S / Ctrl+Alt+D / Ctrl+Alt+P / Ctrl+Alt+Shift+L / Ctrl+Alt+Shift+T."""
    if has_ctrl and has_alt and has_shift:
        if key == Qt.Key_L:
            return "suggest_next_steps"
        if key == Qt.Key_T:
            return "insert_default_table"
        if key == Qt.Key_D:
            return "toggle_split_diff"
        return None
    if has_ctrl and has_alt and not has_shift:
        if key == Qt.Key_T:
            return "translate_selection"
        if key == Qt.Key_S:
            return "open_similar_tickets"
        if key == Qt.Key_D:
            return "suggest_m365_diagnostics"
        if key == Qt.Key_P:
            return "open_pii_scrubber"
        return None
    if not has_ctrl or has_alt:
        return None
    if key == Qt.Key_P:
        return "print_split" if has_shift else "print_active"
    if key == Qt.Key_N and has_shift:
        return "detach_active_ticket"
    return None
