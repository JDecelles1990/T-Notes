"""Service layer wrapper for application preferences stored in app_settings."""

from __future__ import annotations

from typing import Callable, Dict, List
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
