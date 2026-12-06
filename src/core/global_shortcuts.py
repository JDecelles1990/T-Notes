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
    """Maps global Ctrl+P / Ctrl+Shift+P print shortcuts to semantic action names."""
    if not has_ctrl or has_alt:
        return None
    if key == Qt.Key_P:
        return "print_split" if has_shift else "print_active"
    return None
