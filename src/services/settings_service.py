"""Service layer wrapper for application preferences stored in app_settings."""

from __future__ import annotations

from typing import Callable, Dict, List
from src.core.autocomplete_engine import (
    AUTOCOMPLETE_ACCEPT_ENTER_KEY,
    AUTOCOMPLETE_ACCEPT_TAB_KEY,
    AUTOCOMPLETE_CUSTOM_DICTIONARY_KEY,
    AUTOCOMPLETE_ENABLED_KEY,
    AUTOCOMPLETE_INCLUDE_CUSTOM_KEY,
    AUTOCOMPLETE_INCLUDE_IT_GLOSSARY_KEY,
    AUTOCOMPLETE_INCLUDE_OPEN_TABS_KEY,
    AUTOCOMPLETE_MAX_SUGGESTIONS_KEY,
    AUTOCOMPLETE_MIN_CHARS_KEY,
    AUTOCOMPLETE_SETTING_KEYS,
    AutocompleteConfig,
    CustomDictAppendStatus,
    append_to_custom_dictionary,
    autocomplete_config_to_settings,
    sanitize_autocomplete_config,
)
from src.core.editor_power_ops import (
    EDITOR_AUTO_WRAP_PAIRS_KEY,
    EDITOR_POWER_OPS_SETTING_KEYS,
    EDITOR_SHOW_LINE_NUMBERS_KEY,
    EDITOR_SMART_HIGHLIGHT_KEY,
    EditorPowerOpsConfig,
    editor_power_ops_config_to_settings,
    sanitize_editor_power_ops_config,
)
from src.core.notepadpp_features_config import (
    EDITOR_COLUMN_EDITOR_KEY,
    EDITOR_LINE_BOOKMARKS_KEY,
    EDITOR_LINE_OPERATIONS_KEY,
    EDITOR_REGEX_FIND_AND_EXTRACT_KEY,
    EDITOR_SHOW_DOCUMENT_MAP_KEY,
    EDITOR_SPLIT_DIFF_KEY,
    NOTEPADPP_FEATURE_SETTING_KEYS,
    NotepadPPFeaturesConfig,
    notepadpp_features_config_to_settings,
    sanitize_notepadpp_features_config,
)
from src.core.spellcheck_engine import (
    SPELLCHECK_ENABLED_KEY,
    SPELLCHECK_LANGUAGE_KEY,
    SPELLCHECK_SETTING_KEYS,
    SpellCheckConfig,
    sanitize_spellcheck_config,
    spellcheck_config_to_settings,
)
from src.core.image_editor_prefs import (
    IMAGE_EDITOR_PREF_KEYS,
    ImageEditorPrefs,
    image_editor_prefs_to_settings,
    sanitize_image_editor_prefs,
)
from src.core.quick_tools_command_library import (
    QUICK_TOOLS_CUSTOM_COMMANDS_KEY,
    CommandTemplate,
    parse_custom_commands_json,
    serialize_custom_commands_json,
)
from src.core.iridescent_fx import (
    FX_AURORA_GLOW_KEY,
    FX_CARET_KEY,
    FX_IMAGE_EDITOR_NEON_KEY,
    FX_INTENSITY_KEY,
    FX_KAOMOJI_COLOR_MODE_KEY,
    FX_SCROLLBARS_KEY,
    FX_SPARKS_KEY,
    FX_SPEED_KEY,
    LEGACY_IRIDESCENT_FX_KEY,
    LEGACY_KAOMOJI_COLOR_MODE_KEY,
    THEME_MODE_KEY,
    VisualEffectsConfig,
    sanitize_visual_effects_config,
    visual_effects_config_to_settings,
)
from src.core.kaomoji_colorizer import (
    KAOMOJI_COLOR_MODE_SEMANTIC,
    KaomojiColorMode,
    normalize_kaomoji_color_mode,
)
from src.repositories.session_repository import SessionRepository


class SettingsService:
    """Manages application preferences and notifies UI observers on change."""

    IRIDESCENT_FX_KEY = LEGACY_IRIDESCENT_FX_KEY
    GLASS_CONTEXT_MENU_KEY = "fx_glass_context_menu_enabled"
    KAOMOJI_COLOR_MODE_KEY = LEGACY_KAOMOJI_COLOR_MODE_KEY

    THEME_MODE_KEY = THEME_MODE_KEY
    FX_CARET_KEY = FX_CARET_KEY
    FX_SPARKS_KEY = FX_SPARKS_KEY
    FX_SCROLLBARS_KEY = FX_SCROLLBARS_KEY
    FX_AURORA_GLOW_KEY = FX_AURORA_GLOW_KEY
    FX_IMAGE_EDITOR_NEON_KEY = FX_IMAGE_EDITOR_NEON_KEY
    FX_KAOMOJI_COLOR_MODE_KEY = FX_KAOMOJI_COLOR_MODE_KEY
    FX_INTENSITY_KEY = FX_INTENSITY_KEY
    FX_SPEED_KEY = FX_SPEED_KEY

    AUTOCOMPLETE_ENABLED_KEY = AUTOCOMPLETE_ENABLED_KEY
    AUTOCOMPLETE_MIN_CHARS_KEY = AUTOCOMPLETE_MIN_CHARS_KEY
    AUTOCOMPLETE_ACCEPT_TAB_KEY = AUTOCOMPLETE_ACCEPT_TAB_KEY
    AUTOCOMPLETE_ACCEPT_ENTER_KEY = AUTOCOMPLETE_ACCEPT_ENTER_KEY
    AUTOCOMPLETE_INCLUDE_OPEN_TABS_KEY = AUTOCOMPLETE_INCLUDE_OPEN_TABS_KEY
    AUTOCOMPLETE_INCLUDE_IT_GLOSSARY_KEY = AUTOCOMPLETE_INCLUDE_IT_GLOSSARY_KEY
    AUTOCOMPLETE_MAX_SUGGESTIONS_KEY = AUTOCOMPLETE_MAX_SUGGESTIONS_KEY
    AUTOCOMPLETE_INCLUDE_CUSTOM_KEY = AUTOCOMPLETE_INCLUDE_CUSTOM_KEY
    AUTOCOMPLETE_CUSTOM_DICTIONARY_KEY = AUTOCOMPLETE_CUSTOM_DICTIONARY_KEY
    AUTOCOMPLETE_KEYS: tuple[str, ...] = AUTOCOMPLETE_SETTING_KEYS

    EDITOR_SHOW_LINE_NUMBERS_KEY = EDITOR_SHOW_LINE_NUMBERS_KEY
    EDITOR_SHOW_DOCUMENT_MAP_KEY = EDITOR_SHOW_DOCUMENT_MAP_KEY
    EDITOR_SMART_HIGHLIGHT_KEY = EDITOR_SMART_HIGHLIGHT_KEY
    EDITOR_LINE_OPERATIONS_KEY = EDITOR_LINE_OPERATIONS_KEY
    EDITOR_AUTO_WRAP_PAIRS_KEY = EDITOR_AUTO_WRAP_PAIRS_KEY
    EDITOR_REGEX_FIND_AND_EXTRACT_KEY = EDITOR_REGEX_FIND_AND_EXTRACT_KEY
    EDITOR_SPLIT_DIFF_KEY = EDITOR_SPLIT_DIFF_KEY
    EDITOR_LINE_BOOKMARKS_KEY = EDITOR_LINE_BOOKMARKS_KEY
    EDITOR_COLUMN_EDITOR_KEY = EDITOR_COLUMN_EDITOR_KEY
    EDITOR_POWER_OPS_KEYS: tuple[str, ...] = EDITOR_POWER_OPS_SETTING_KEYS
    NOTEPADPP_FEATURE_KEYS: tuple[str, ...] = NOTEPADPP_FEATURE_SETTING_KEYS
    SPELLCHECK_ENABLED_KEY = SPELLCHECK_ENABLED_KEY
    SPELLCHECK_LANGUAGE_KEY = SPELLCHECK_LANGUAGE_KEY
    SPELLCHECK_KEYS: tuple[str, ...] = SPELLCHECK_SETTING_KEYS
    IMAGE_EDITOR_PREF_KEYS: tuple[str, ...] = IMAGE_EDITOR_PREF_KEYS
    QUICK_TOOLS_CUSTOM_COMMANDS_KEY = QUICK_TOOLS_CUSTOM_COMMANDS_KEY

    VISUAL_EFFECTS_KEYS: tuple[str, ...] = (
        THEME_MODE_KEY,
        FX_CARET_KEY,
        FX_SPARKS_KEY,
        FX_SCROLLBARS_KEY,
        FX_AURORA_GLOW_KEY,
        FX_IMAGE_EDITOR_NEON_KEY,
        FX_KAOMOJI_COLOR_MODE_KEY,
        FX_INTENSITY_KEY,
        FX_SPEED_KEY,
        IRIDESCENT_FX_KEY,
        KAOMOJI_COLOR_MODE_KEY,
    )

    _GRANULAR_FX_KEYS: tuple[str, ...] = (
        THEME_MODE_KEY,
        FX_CARET_KEY,
        FX_SPARKS_KEY,
        FX_SCROLLBARS_KEY,
        FX_AURORA_GLOW_KEY,
        FX_IMAGE_EDITOR_NEON_KEY,
        FX_KAOMOJI_COLOR_MODE_KEY,
        FX_INTENSITY_KEY,
        FX_SPEED_KEY,
    )

    def __init__(self, session_repo: SessionRepository) -> None:
        self.session_repo = session_repo
        self._listeners: List[Callable[[str, str], None]] = []

    def add_listener(self, callback: Callable[[str, str], None]) -> None:
        """Registers a callback(key, value) invoked when settings are updated."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[str, str], None]) -> None:
        """Unregisters a previously registered settings callback."""
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify(self, key: str, value: str) -> None:
        for cb in list(self._listeners):
            cb(key, value)

    def get_all_settings(self) -> Dict[str, str]:
        """Returns all persisted settings."""
        return self.session_repo.get_all_settings()

    def get_setting(self, key: str, default: str = "") -> str:
        """Returns a single persisted setting or default."""
        return self.session_repo.get_setting(key, default)

    def get_visual_effects_config(self) -> VisualEffectsConfig:
        """Returns the sanitized VisualEffectsConfig from persisted app_settings."""
        return sanitize_visual_effects_config(self.session_repo.get_all_settings())

    def save_visual_effects_config(self, config: VisualEffectsConfig) -> VisualEffectsConfig:
        """Validates, persists, and broadcasts a VisualEffectsConfig."""
        sanitized = sanitize_visual_effects_config(config)
        payload = visual_effects_config_to_settings(sanitized)
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)
        return sanitized

    def save_settings(self, settings: Dict[str, str]) -> None:
        """Persists multiple settings and notifies listeners."""
        normalized_settings = dict(settings)

        # Symmetrically normalize & mirror Kaomoji color mode keys
        if (
            self.FX_KAOMOJI_COLOR_MODE_KEY in normalized_settings
            or self.KAOMOJI_COLOR_MODE_KEY in normalized_settings
        ):
            raw_km = (
                normalized_settings[self.FX_KAOMOJI_COLOR_MODE_KEY]
                if self.FX_KAOMOJI_COLOR_MODE_KEY in normalized_settings
                else normalized_settings[self.KAOMOJI_COLOR_MODE_KEY]
            )
            km = normalize_kaomoji_color_mode(raw_km)
            normalized_settings[self.KAOMOJI_COLOR_MODE_KEY] = km
            normalized_settings[self.FX_KAOMOJI_COLOR_MODE_KEY] = km

        # Mirror legacy iridescent_fx_enabled when no granular caret/sparks/scrollbars keys are supplied
        has_legacy_iridescent = self.IRIDESCENT_FX_KEY in normalized_settings
        has_granular_iridescent = any(
            k in normalized_settings
            for k in (self.FX_CARET_KEY, self.FX_SPARKS_KEY, self.FX_SCROLLBARS_KEY)
        )
        if has_legacy_iridescent and not has_granular_iridescent:
            legacy_on = str(normalized_settings[self.IRIDESCENT_FX_KEY]).strip().lower() in (
                "true",
                "1",
                "yes",
                "on",
            )
            val = "true" if legacy_on else "false"
            normalized_settings[self.IRIDESCENT_FX_KEY] = val
            normalized_settings[self.FX_CARET_KEY] = val
            normalized_settings[self.FX_SPARKS_KEY] = val
            normalized_settings[self.FX_SCROLLBARS_KEY] = val

        # Sanitize any supplied granular visual effects keys against current persisted state
        if any(k in normalized_settings for k in self._GRANULAR_FX_KEYS):
            merged = self.session_repo.get_all_settings()
            merged.update(normalized_settings)
            sanitized_cfg = sanitize_visual_effects_config(merged)
            fx_payload = visual_effects_config_to_settings(sanitized_cfg)
            for key, value in fx_payload.items():
                if key in normalized_settings or key in (
                    self.IRIDESCENT_FX_KEY,
                    self.KAOMOJI_COLOR_MODE_KEY,
                    self.FX_KAOMOJI_COLOR_MODE_KEY,
                    self.FX_SPARKS_KEY,
                ):
                    normalized_settings[key] = value

        # Sanitize any supplied auto-completion keys against current persisted state
        if any(k in normalized_settings for k in self.AUTOCOMPLETE_KEYS):
            merged_ac = self.session_repo.get_all_settings()
            merged_ac.update(normalized_settings)
            ac_payload = autocomplete_config_to_settings(sanitize_autocomplete_config(merged_ac))
            for key, value in ac_payload.items():
                if key in normalized_settings:
                    normalized_settings[key] = value

        # Sanitize any supplied editor power-ops keys against current persisted state
        if any(k in normalized_settings for k in self.EDITOR_POWER_OPS_KEYS):
            merged_po = self.session_repo.get_all_settings()
            merged_po.update(normalized_settings)
            po_payload = editor_power_ops_config_to_settings(sanitize_editor_power_ops_config(merged_po))
            for key, value in po_payload.items():
                if key in normalized_settings:
                    normalized_settings[key] = value

        # Sanitize any supplied Notepad++ feature toggle keys against current persisted state
        if any(k in normalized_settings for k in self.NOTEPADPP_FEATURE_KEYS):
            merged_npp = self.session_repo.get_all_settings()
            merged_npp.update(normalized_settings)
            npp_payload = notepadpp_features_config_to_settings(
                sanitize_notepadpp_features_config(merged_npp)
            )
            for key, value in npp_payload.items():
                if key in normalized_settings:
                    normalized_settings[key] = value

        # Sanitize any supplied spell-check keys against current persisted state
        if any(k in normalized_settings for k in self.SPELLCHECK_KEYS):
            merged_sc = self.session_repo.get_all_settings()
            merged_sc.update(normalized_settings)
            sc_payload = spellcheck_config_to_settings(sanitize_spellcheck_config(merged_sc))
            for key, value in sc_payload.items():
                if key in normalized_settings:
                    normalized_settings[key] = value

        # Sanitize any supplied Image Editor preference keys against current persisted state
        if any(k in normalized_settings for k in self.IMAGE_EDITOR_PREF_KEYS):
            merged_ie = self.session_repo.get_all_settings()
            merged_ie.update(normalized_settings)
            ie_payload = image_editor_prefs_to_settings(sanitize_image_editor_prefs(merged_ie))
            for key, value in ie_payload.items():
                if key in normalized_settings:
                    normalized_settings[key] = value

        self.session_repo.set_settings(normalized_settings)
        for key, value in normalized_settings.items():
            self._notify(key, str(value))

    def is_iridescent_fx_enabled(self) -> bool:
        """Returns True if animated iridescent caret or scrollbars are enabled."""
        cfg = self.get_visual_effects_config()
        return bool(cfg.iridescent_caret_enabled or cfg.iridescent_scrollbars_enabled)

    def set_iridescent_fx_enabled(self, enabled: bool) -> None:
        """Persists iridescent FX preference (caret, sparks, scrollbars) and notifies observers."""
        val = "true" if enabled else "false"
        payload = {
            self.IRIDESCENT_FX_KEY: val,
            self.FX_CARET_KEY: val,
            self.FX_SPARKS_KEY: val,
            self.FX_SCROLLBARS_KEY: val,
        }
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)

    def is_glass_context_menu_enabled(self) -> bool:
        """Returns True if animated translucent glass context menus are enabled."""
        raw = self.session_repo.get_setting(self.GLASS_CONTEXT_MENU_KEY, "true")
        return str(raw).strip().lower() in ("true", "1", "yes")

    def set_glass_context_menu_enabled(self, enabled: bool) -> None:
        """Persists translucent glass context menu preference and notifies UI observers immediately."""
        val = "true" if enabled else "false"
        self.session_repo.set_setting(self.GLASS_CONTEXT_MENU_KEY, val)
        self._notify(self.GLASS_CONTEXT_MENU_KEY, val)

    def get_kaomoji_color_mode(self) -> KaomojiColorMode:
        """Returns the normalized Kaomoji line color mode ('semantic' or 'gradient')."""
        return self.get_visual_effects_config().kaomoji_color_mode

    def set_kaomoji_color_mode(self, mode: str) -> KaomojiColorMode:
        """Persists validated Kaomoji line color mode and notifies UI observers immediately."""
        normalized = normalize_kaomoji_color_mode(mode)
        payload = {
            self.KAOMOJI_COLOR_MODE_KEY: normalized,
            self.FX_KAOMOJI_COLOR_MODE_KEY: normalized,
        }
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)
        return normalized

    def get_autocomplete_config(self) -> AutocompleteConfig:
        """Returns the sanitized AutocompleteConfig from persisted app_settings."""
        return sanitize_autocomplete_config(self.session_repo.get_all_settings())

    def save_autocomplete_config(self, config: AutocompleteConfig) -> AutocompleteConfig:
        """Validates, persists, and broadcasts an AutocompleteConfig."""
        sanitized = sanitize_autocomplete_config(config)
        payload = autocomplete_config_to_settings(sanitized)
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)
        return sanitized

    def add_custom_dictionary_term(self, term: str) -> tuple[AutocompleteConfig, CustomDictAppendStatus]:
        """Appends a validated term to the persisted custom dictionary if not duplicate/invalid."""
        current = self.get_autocomplete_config()
        updated_raw, status = append_to_custom_dictionary(current.custom_dictionary_raw, term)
        if status != "added":
            return current, status
        updated_cfg = AutocompleteConfig(
            enabled=current.enabled,
            min_chars=current.min_chars,
            accept_with_tab=current.accept_with_tab,
            accept_with_enter=current.accept_with_enter,
            include_open_tabs=current.include_open_tabs,
            include_it_glossary=current.include_it_glossary,
            max_suggestions=current.max_suggestions,
            include_custom_dictionary=current.include_custom_dictionary,
            custom_dictionary_raw=updated_raw,
        )
        saved = self.save_autocomplete_config(updated_cfg)
        return saved, "added"

    def get_editor_power_ops_config(self) -> EditorPowerOpsConfig:
        """Returns the sanitized EditorPowerOpsConfig from persisted app_settings."""
        return sanitize_editor_power_ops_config(self.session_repo.get_all_settings())

    def save_editor_power_ops_config(self, config: EditorPowerOpsConfig) -> EditorPowerOpsConfig:
        """Validates, persists, and broadcasts an EditorPowerOpsConfig."""
        sanitized = sanitize_editor_power_ops_config(config)
        payload = editor_power_ops_config_to_settings(sanitized)
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)
        return sanitized

    def get_notepadpp_features_config(self) -> NotepadPPFeaturesConfig:
        """Returns the sanitized NotepadPPFeaturesConfig from persisted app_settings."""
        return sanitize_notepadpp_features_config(self.session_repo.get_all_settings())

    def save_notepadpp_features_config(self, config: NotepadPPFeaturesConfig) -> NotepadPPFeaturesConfig:
        """Validates, persists, and broadcasts all 10 Notepad++ feature toggles."""
        sanitized = sanitize_notepadpp_features_config(config)
        payload = notepadpp_features_config_to_settings(sanitized)
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)
        return sanitized

    def get_spellcheck_config(self) -> SpellCheckConfig:
        """Returns the sanitized SpellCheckConfig from persisted app_settings."""
        return sanitize_spellcheck_config(self.session_repo.get_all_settings())

    def save_spellcheck_config(self, config: SpellCheckConfig) -> SpellCheckConfig:
        """Validates, persists, and broadcasts SpellCheckConfig."""
        sanitized = sanitize_spellcheck_config(config)
        payload = spellcheck_config_to_settings(sanitized)
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)
        return sanitized

    def get_image_editor_prefs(self) -> ImageEditorPrefs:
        """Returns the sanitized ImageEditorPrefs from persisted app_settings."""
        return sanitize_image_editor_prefs(self.session_repo.get_all_settings())

    def save_image_editor_prefs(self, prefs: ImageEditorPrefs) -> ImageEditorPrefs:
        """Validates, persists, and broadcasts ImageEditorPrefs."""
        sanitized = sanitize_image_editor_prefs(prefs)
        payload = image_editor_prefs_to_settings(sanitized)
        self.session_repo.set_settings(payload)
        for key, value in payload.items():
            self._notify(key, value)
        return sanitized

    def get_quick_tools_custom_commands(self) -> list[CommandTemplate]:
        """Returns persisted personal read-only command templates for Quick-Tools."""
        raw = self.session_repo.get_all_settings().get(self.QUICK_TOOLS_CUSTOM_COMMANDS_KEY, "")
        return parse_custom_commands_json(raw)

    def save_quick_tools_custom_commands(
        self,
        commands: list[CommandTemplate],
    ) -> list[CommandTemplate]:
        """Persists and broadcasts personal read-only command templates."""
        serialized = serialize_custom_commands_json(commands)
        self.session_repo.set_settings({self.QUICK_TOOLS_CUSTOM_COMMANDS_KEY: serialized})
        self._notify(self.QUICK_TOOLS_CUSTOM_COMMANDS_KEY, serialized)
        return parse_custom_commands_json(serialized)
