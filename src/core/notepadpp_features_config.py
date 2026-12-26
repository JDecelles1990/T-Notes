"""Pure-Python configuration model, setting keys, and one-click presets for Notepad++ editor features."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping

from src.core.autocomplete_engine import AUTOCOMPLETE_ENABLED_KEY
from src.core.editor_power_ops import (
    EDITOR_AUTO_WRAP_PAIRS_KEY,
    EDITOR_SHOW_LINE_NUMBERS_KEY,
    EDITOR_SMART_HIGHLIGHT_KEY,
)

EDITOR_SHOW_DOCUMENT_MAP_KEY = "editor_show_document_map"
EDITOR_LINE_OPERATIONS_KEY = "editor_line_operations_enabled"
EDITOR_REGEX_FIND_AND_EXTRACT_KEY = "editor_regex_find_and_extract_enabled"
EDITOR_SPLIT_DIFF_KEY = "editor_split_diff_enabled"
EDITOR_LINE_BOOKMARKS_KEY = "editor_line_bookmarks_enabled"
EDITOR_COLUMN_EDITOR_KEY = "editor_column_editor_enabled"

NOTEPADPP_SETTING_KEYS: dict[str, str] = {
    "show_line_numbers": EDITOR_SHOW_LINE_NUMBERS_KEY,
    "show_document_map": EDITOR_SHOW_DOCUMENT_MAP_KEY,
    "autocomplete_enabled": AUTOCOMPLETE_ENABLED_KEY,
    "smart_highlight_enabled": EDITOR_SMART_HIGHLIGHT_KEY,
    "line_operations_enabled": EDITOR_LINE_OPERATIONS_KEY,
    "auto_wrap_pairs_enabled": EDITOR_AUTO_WRAP_PAIRS_KEY,
    "regex_find_and_extract_enabled": EDITOR_REGEX_FIND_AND_EXTRACT_KEY,
    "split_diff_enabled": EDITOR_SPLIT_DIFF_KEY,
    "line_bookmarks_enabled": EDITOR_LINE_BOOKMARKS_KEY,
    "column_editor_enabled": EDITOR_COLUMN_EDITOR_KEY,
}

NOTEPADPP_FEATURE_SETTING_KEYS: tuple[str, ...] = tuple(NOTEPADPP_SETTING_KEYS.values())

NotepadPPPresetName = Literal["full", "log_triage", "minimalist", "custom"]


@dataclass(frozen=True)
class NotepadPPFeaturesConfig:
    """Individual feature toggles for every Notepad++-style editor feature in T-Notes."""

    show_line_numbers: bool = True
    show_document_map: bool = False
    autocomplete_enabled: bool = True
    smart_highlight_enabled: bool = True
    line_operations_enabled: bool = True
    auto_wrap_pairs_enabled: bool = True
    regex_find_and_extract_enabled: bool = True
    split_diff_enabled: bool = True
    line_bookmarks_enabled: bool = True
    column_editor_enabled: bool = True


_DEFAULT_CONFIG = NotepadPPFeaturesConfig()


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value) if value in (0, 1) else default
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return default


def sanitize_notepadpp_features_config(
    raw: Mapping[str, Any] | NotepadPPFeaturesConfig | None,
) -> NotepadPPFeaturesConfig:
    """Normalizes a config instance or mapping keyed by app_settings keys or field names."""
    if isinstance(raw, NotepadPPFeaturesConfig):
        return NotepadPPFeaturesConfig(
            show_line_numbers=_coerce_bool(raw.show_line_numbers, _DEFAULT_CONFIG.show_line_numbers),
            show_document_map=_coerce_bool(raw.show_document_map, _DEFAULT_CONFIG.show_document_map),
            autocomplete_enabled=_coerce_bool(raw.autocomplete_enabled, _DEFAULT_CONFIG.autocomplete_enabled),
            smart_highlight_enabled=_coerce_bool(
                raw.smart_highlight_enabled, _DEFAULT_CONFIG.smart_highlight_enabled
            ),
            line_operations_enabled=_coerce_bool(
                raw.line_operations_enabled, _DEFAULT_CONFIG.line_operations_enabled
            ),
            auto_wrap_pairs_enabled=_coerce_bool(
                raw.auto_wrap_pairs_enabled, _DEFAULT_CONFIG.auto_wrap_pairs_enabled
            ),
            regex_find_and_extract_enabled=_coerce_bool(
                raw.regex_find_and_extract_enabled, _DEFAULT_CONFIG.regex_find_and_extract_enabled
            ),
            split_diff_enabled=_coerce_bool(raw.split_diff_enabled, _DEFAULT_CONFIG.split_diff_enabled),
            line_bookmarks_enabled=_coerce_bool(
                raw.line_bookmarks_enabled, _DEFAULT_CONFIG.line_bookmarks_enabled
            ),
            column_editor_enabled=_coerce_bool(
                raw.column_editor_enabled, _DEFAULT_CONFIG.column_editor_enabled
            ),
        )

    if not isinstance(raw, Mapping):
        return NotepadPPFeaturesConfig()

    def _read(field_name: str, default: bool) -> bool:
        setting_key = NOTEPADPP_SETTING_KEYS[field_name]
        if setting_key in raw:
            return _coerce_bool(raw.get(setting_key), default)
        if field_name in raw:
            return _coerce_bool(raw.get(field_name), default)
        return default

    return NotepadPPFeaturesConfig(
        show_line_numbers=_read("show_line_numbers", _DEFAULT_CONFIG.show_line_numbers),
        show_document_map=_read("show_document_map", _DEFAULT_CONFIG.show_document_map),
        autocomplete_enabled=_read("autocomplete_enabled", _DEFAULT_CONFIG.autocomplete_enabled),
        smart_highlight_enabled=_read("smart_highlight_enabled", _DEFAULT_CONFIG.smart_highlight_enabled),
        line_operations_enabled=_read("line_operations_enabled", _DEFAULT_CONFIG.line_operations_enabled),
        auto_wrap_pairs_enabled=_read("auto_wrap_pairs_enabled", _DEFAULT_CONFIG.auto_wrap_pairs_enabled),
        regex_find_and_extract_enabled=_read(
            "regex_find_and_extract_enabled", _DEFAULT_CONFIG.regex_find_and_extract_enabled
        ),
        split_diff_enabled=_read("split_diff_enabled", _DEFAULT_CONFIG.split_diff_enabled),
        line_bookmarks_enabled=_read("line_bookmarks_enabled", _DEFAULT_CONFIG.line_bookmarks_enabled),
        column_editor_enabled=_read("column_editor_enabled", _DEFAULT_CONFIG.column_editor_enabled),
    )


def notepadpp_features_config_to_settings(config: NotepadPPFeaturesConfig) -> dict[str, str]:
    """Serializes a NotepadPPFeaturesConfig to canonical app_settings key/value strings."""
    cfg = sanitize_notepadpp_features_config(config)
    return {
        setting_key: ("true" if getattr(cfg, field_name) else "false")
        for field_name, setting_key in NOTEPADPP_SETTING_KEYS.items()
    }


def all_enabled_notepadpp_config() -> NotepadPPFeaturesConfig:
    """Returns a config with all 10 Notepad++ features enabled."""
    return NotepadPPFeaturesConfig(
        show_line_numbers=True,
        show_document_map=True,
        autocomplete_enabled=True,
        smart_highlight_enabled=True,
        line_operations_enabled=True,
        auto_wrap_pairs_enabled=True,
        regex_find_and_extract_enabled=True,
        split_diff_enabled=True,
        line_bookmarks_enabled=True,
        column_editor_enabled=True,
    )


def minimal_notepadpp_config() -> NotepadPPFeaturesConfig:
    """Returns a distraction-free config with all 10 Notepad++ features disabled."""
    return NotepadPPFeaturesConfig(
        show_line_numbers=False,
        show_document_map=False,
        autocomplete_enabled=False,
        smart_highlight_enabled=False,
        line_operations_enabled=False,
        auto_wrap_pairs_enabled=False,
        regex_find_and_extract_enabled=False,
        split_diff_enabled=False,
        line_bookmarks_enabled=False,
        column_editor_enabled=False,
    )


NOTEPADPP_FEATURE_PRESETS: dict[str, NotepadPPFeaturesConfig] = {
    "full": all_enabled_notepadpp_config(),
    "log_triage": NotepadPPFeaturesConfig(
        show_line_numbers=True,
        show_document_map=True,
        autocomplete_enabled=False,
        smart_highlight_enabled=True,
        line_operations_enabled=True,
        auto_wrap_pairs_enabled=False,
        regex_find_and_extract_enabled=True,
        split_diff_enabled=True,
        line_bookmarks_enabled=True,
        column_editor_enabled=True,
    ),
    "minimalist": minimal_notepadpp_config(),
}


def detect_active_notepadpp_preset(config: NotepadPPFeaturesConfig) -> NotepadPPPresetName:
    """Returns the matching preset key ('full', 'log_triage', 'minimalist') or 'custom'."""
    cfg = sanitize_notepadpp_features_config(config)
    for preset_key, preset_cfg in NOTEPADPP_FEATURE_PRESETS.items():
        if cfg == preset_cfg:
            return preset_key  # type: ignore[return-value]
    return "custom"
