"""Pure-Python Notepad++-style editor power ops: smart occurrence matching, line transforms, and auto-wrap.

Contains zero PySide6 and zero sqlite3 imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Literal, Mapping, Optional

# Persisted app_settings keys
EDITOR_SHOW_LINE_NUMBERS_KEY = "editor_show_line_numbers"
EDITOR_SMART_HIGHLIGHT_KEY = "editor_smart_highlight_enabled"
EDITOR_AUTO_WRAP_PAIRS_KEY = "editor_auto_wrap_pairs_enabled"

EDITOR_POWER_OPS_SETTING_KEYS: tuple[str, ...] = (
    EDITOR_SHOW_LINE_NUMBERS_KEY,
    EDITOR_SMART_HIGHLIGHT_KEY,
    EDITOR_AUTO_WRAP_PAIRS_KEY,
)

AUTO_WRAP_PAIRS: dict[str, str] = {
    '"': '"',
    "'": "'",
    "(": ")",
    "[": "]",
    "{": "}",
    "`": "`",
}

_IT_TOKEN_CHARS = (".", "@", "-", ":")
_EXTENDED_IT_BOUNDARY_CHARS = (".", "@", "-")
_DISALLOWED_NEEDLE_CHARS = ("\n", "\r", "\t", "\u2029", "\u2028")


@dataclass(frozen=True)
class EditorPowerOpsConfig:
    """Immutable configuration for Line Numbers, Smart Highlighting, and Auto-Wrap."""

    show_line_numbers: bool = True
    smart_highlight_enabled: bool = True
    auto_wrap_pairs_enabled: bool = True


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return bool(value)
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in ("true", "1", "yes", "on"):
            return True
        if norm in ("false", "0", "no", "off"):
            return False
    return default


def _pick_value(raw: Mapping[str, Any], field_key: str, setting_key: str) -> tuple[bool, Any]:
    if setting_key in raw:
        return True, raw[setting_key]
    if field_key in raw:
        return True, raw[field_key]
    return False, None


def sanitize_editor_power_ops_config(
    raw: Mapping[str, Any] | EditorPowerOpsConfig | None,
) -> EditorPowerOpsConfig:
    """Normalizes invalid types safely for EditorPowerOpsConfig."""
    if isinstance(raw, EditorPowerOpsConfig):
        return EditorPowerOpsConfig(
            show_line_numbers=bool(raw.show_line_numbers),
            smart_highlight_enabled=bool(raw.smart_highlight_enabled),
            auto_wrap_pairs_enabled=bool(raw.auto_wrap_pairs_enabled),
        )
    if not isinstance(raw, Mapping):
        return EditorPowerOpsConfig()

    has_ln, v_ln = _pick_value(raw, "show_line_numbers", EDITOR_SHOW_LINE_NUMBERS_KEY)
    has_hl, v_hl = _pick_value(raw, "smart_highlight_enabled", EDITOR_SMART_HIGHLIGHT_KEY)
    has_aw, v_aw = _pick_value(raw, "auto_wrap_pairs_enabled", EDITOR_AUTO_WRAP_PAIRS_KEY)

    return EditorPowerOpsConfig(
        show_line_numbers=_parse_bool(v_ln, True) if has_ln else True,
        smart_highlight_enabled=_parse_bool(v_hl, True) if has_hl else True,
        auto_wrap_pairs_enabled=_parse_bool(v_aw, True) if has_aw else True,
    )


def editor_power_ops_config_to_settings(config: EditorPowerOpsConfig) -> dict[str, str]:
    """Serializes a sanitized EditorPowerOpsConfig into app_settings string pairs."""
    cfg = sanitize_editor_power_ops_config(config)
    return {
        EDITOR_SHOW_LINE_NUMBERS_KEY: "true" if cfg.show_line_numbers else "false",
        EDITOR_SMART_HIGHLIGHT_KEY: "true" if cfg.smart_highlight_enabled else "false",
        EDITOR_AUTO_WRAP_PAIRS_KEY: "true" if cfg.auto_wrap_pairs_enabled else "false",
    }


def normalize_highlight_needle(selection: str) -> Optional[str]:
    """Normalizes selected text for smart occurrence highlighting, or returns None if ineligible."""
    if not isinstance(selection, str):
        return None
    if any(ch in selection for ch in _DISALLOWED_NEEDLE_CHARS):
        return None
    cleaned = selection.replace("\ufffc", "").strip()
    if len(cleaned) < 2 or len(cleaned) > 120:
        return None
    if not any(ch.isalnum() for ch in cleaned):
        return None
    return cleaned


def find_occurrence_spans(
    doc_text: str,
    needle: str,
    *,
    active_start: int,
    active_end: int,
    case_sensitive: bool = False,
    max_matches: int = 250,
) -> list[tuple[int, int]]:
    """Finds non-overlapping matching spans in doc_text excluding [active_start, active_end]."""
    if not doc_text or not needle or max_matches <= 0:
        return []
    lo = min(int(active_start), int(active_end))
    hi = max(int(active_start), int(active_end))
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(re.escape(needle), flags=flags)

    check_left = needle[0].isalnum()
    check_right = needle[-1].isalnum()
    is_it_token = any(ch in needle for ch in _IT_TOKEN_CHARS)
    doc_len = len(doc_text)

    spans: list[tuple[int, int]] = []
    for match in pattern.finditer(doc_text):
        start, end = match.start(), match.end()
        # Exclude any match overlapping the active selection
        if not (end <= lo or start >= hi):
            continue

        if check_left and start > 0:
            prev_ch = doc_text[start - 1]
            if prev_ch.isalnum():
                continue
            if is_it_token and (
                prev_ch == "_"
                or (
                    prev_ch in _EXTENDED_IT_BOUNDARY_CHARS
                    and start >= 2
                    and doc_text[start - 2].isalnum()
                )
            ):
                continue

        if check_right and end < doc_len:
            next_ch = doc_text[end]
            if next_ch.isalnum():
                continue
            if is_it_token and (
                next_ch == "_"
                or (
                    next_ch in _EXTENDED_IT_BOUNDARY_CHARS
                    and end + 1 < doc_len
                    and doc_text[end + 1].isalnum()
                )
            ):
                continue

        spans.append((start, end))
        if len(spans) >= max_matches:
            break

    return spans


def duplicate_selected_lines(
    lines: list[str],
    start_idx: int,
    end_idx: int,
) -> tuple[list[str], int, int]:
    """Duplicates lines[start_idx..end_idx] directly below and returns updated range."""
    if not lines:
        return [], 0, 0
    s = max(0, min(int(start_idx), len(lines) - 1))
    e = max(s, min(int(end_idx), len(lines) - 1))
    block = list(lines[s : e + 1])
    new_lines = lines[: e + 1] + block + lines[e + 1 :]
    new_start = e + 1
    new_end = new_start + len(block) - 1
    return new_lines, new_start, new_end


def move_selected_lines(
    lines: list[str],
    start_idx: int,
    end_idx: int,
    direction: Literal[-1, 1],
) -> tuple[list[str], int, int, bool]:
    """Shifts selected line block up (-1) or down (+1), returning (lines, start, end, moved)."""
    if not lines or direction not in (-1, 1):
        return list(lines), int(start_idx), int(end_idx), False
    s = max(0, min(int(start_idx), len(lines) - 1))
    e = max(s, min(int(end_idx), len(lines) - 1))

    if direction == -1:
        if s == 0:
            return list(lines), s, e, False
        moving = lines[s - 1]
        new_lines = lines[: s - 1] + lines[s : e + 1] + [moving] + lines[e + 1 :]
        return new_lines, s - 1, e - 1, True

    if e >= len(lines) - 1:
        return list(lines), s, e, False
    moving = lines[e + 1]
    new_lines = lines[:s] + [moving] + lines[s : e + 1] + lines[e + 2 :]
    return new_lines, s + 1, e + 1, True


def sort_lines(
    lines: list[str],
    *,
    descending: bool = False,
    case_insensitive: bool = True,
) -> list[str]:
    """Sorts lines ascending or descending."""
    key_fn = (lambda s: s.casefold()) if case_insensitive else None
    return sorted(lines, key=key_fn, reverse=bool(descending))


def remove_duplicate_lines(lines: list[str], *, preserve_order: bool = True) -> list[str]:
    """Removes duplicate lines while optionally preserving first-seen order."""
    if not preserve_order:
        return sorted(set(lines))
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        if line in seen:
            continue
        seen.add(line)
        out.append(line)
    return out


def remove_empty_lines(lines: list[str], *, strip_whitespace_only: bool = True) -> list[str]:
    """Removes empty (or whitespace-only) lines."""
    if strip_whitespace_only:
        return [line for line in lines if line.strip() != ""]
    return [line for line in lines if line != ""]


def trim_trailing_whitespace(lines: list[str]) -> list[str]:
    """Strips trailing spaces/tabs from every line."""
    return [line.rstrip(" \t") for line in lines]


def resolve_auto_wrap_pair(typed_text: str, has_selection: bool) -> Optional[tuple[str, str]]:
    """Returns (open_char, close_char) when wrapping an active selection."""
    if not has_selection or typed_text not in AUTO_WRAP_PAIRS:
        return None
    return (typed_text, AUTO_WRAP_PAIRS[typed_text])
