"""Service layer wrapper for application preferences stored in app_settings."""

from __future__ import annotations

from typing import Callable, Dict, List
from src.core.kaomoji_colorizer import (
    KAOMOJI_COLOR_MODE_SEMANTIC,
    KaomojiColorMode,
    normalize_kaomoji_color_mode,
)
from src.repositories.session_repository import SessionRepository


class SettingsService:
    """Manages application preferences and notifies UI observers on change."""

    IRIDESCENT_FX_KEY = "iridescent_fx_enabled"
    KAOMOJI_COLOR_MODE_KEY = "kaomoji_color_mode"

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

    def save_settings(self, settings: Dict[str, str]) -> None:
        """Persists multiple settings and notifies listeners."""
        normalized_settings = dict(settings)
        if self.KAOMOJI_COLOR_MODE_KEY in normalized_settings:
            normalized_settings[self.KAOMOJI_COLOR_MODE_KEY] = normalize_kaomoji_color_mode(
                normalized_settings[self.KAOMOJI_COLOR_MODE_KEY]
            )
        self.session_repo.set_settings(normalized_settings)
        for key, value in normalized_settings.items():
            self._notify(key, str(value))

    def is_iridescent_fx_enabled(self) -> bool:
        """Returns True if animated iridescent caret & scrollbars are enabled."""
        raw = self.session_repo.get_setting(self.IRIDESCENT_FX_KEY, "true")
        return str(raw).strip().lower() in ("true", "1", "yes")

    def set_iridescent_fx_enabled(self, enabled: bool) -> None:
        """Persists iridescent FX preference and notifies UI observers immediately."""
        val = "true" if enabled else "false"
        self.session_repo.set_setting(self.IRIDESCENT_FX_KEY, val)
        self._notify(self.IRIDESCENT_FX_KEY, val)

    def get_kaomoji_color_mode(self) -> KaomojiColorMode:
        """Returns the normalized Kaomoji line color mode ('semantic' or 'gradient')."""
        raw = self.session_repo.get_setting(self.KAOMOJI_COLOR_MODE_KEY, KAOMOJI_COLOR_MODE_SEMANTIC)
        return normalize_kaomoji_color_mode(raw)

    def set_kaomoji_color_mode(self, mode: str) -> KaomojiColorMode:
        """Persists validated Kaomoji line color mode and notifies UI observers immediately."""
        normalized = normalize_kaomoji_color_mode(mode)
        self.session_repo.set_setting(self.KAOMOJI_COLOR_MODE_KEY, normalized)
        self._notify(self.KAOMOJI_COLOR_MODE_KEY, normalized)
        return normalized
