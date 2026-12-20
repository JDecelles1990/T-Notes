"""Pure-Python centralized theme token engine and WCAG contrast helpers (zero PySide6, zero sqlite3)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from src.core.constants import LOG_BADGES

ThemeMode = Literal["dark", "light"]

THEME_MODE_DARK: ThemeMode = "dark"
THEME_MODE_LIGHT: ThemeMode = "light"
VALID_THEME_MODES: tuple[str, ...] = (THEME_MODE_DARK, THEME_MODE_LIGHT)


def normalize_theme_mode(value: Any) -> ThemeMode:
    """Normalizes any value into 'dark' or 'light', defaulting safely to 'dark'."""
    if isinstance(value, str) and value.strip().lower() == THEME_MODE_LIGHT:
        return THEME_MODE_LIGHT
    return THEME_MODE_DARK


@dataclass(frozen=True)
class ThemeTokens:
    """Semantic color token set shared across QSS builders, custom painters, and dialogs."""

    mode: ThemeMode
    name: str
    window_bg: str
    surface_bg: str
    surface_alt_bg: str
    editor_bg: str
    editor_bg_hex: str
    input_bg: str
    card_bg: str
    card_bg_hex: str
    popup_bg: str
    border: str
    border_hex: str
    border_hover: str
    text_primary: str
    text_secondary: str
    text_heading: str
    text_accent: str
    selection_bg: str
    selection_text: str
    accent_primary: str
    accent_secondary: str
    link_color: str
    checklist_checked: str
    checklist_unchecked: str
    code_bg: str
    code_text: str
    code_border: str
    success_text: str
    success_bg: str
    success_border: str
    warning_text: str
    warning_bg: str
    warning_border: str
    error_text: str
    error_bg: str
    error_border: str
    info_text: str
    info_bg: str
    info_border: str
    scrollbar_track: str
    scrollbar_static_start: str
    scrollbar_static_end: str
    scrollbar_static_rim: str
    button_bg: str
    button_bg_hover: str
    button_text: str
    danger_bg: str
    danger_text: str
    danger_border: str
    muted_bg: str
    muted_text: str


DARK_THEME_TOKENS = ThemeTokens(
    mode="dark",
    name="Cyber Neon Aurora",
    window_bg="#0b101b",
    surface_bg="#121a2d",
    surface_alt_bg="#1b253b",
    editor_bg="rgba(12, 18, 34, 0.60)",
    editor_bg_hex="#0e1422",
    input_bg="#151f33",
    card_bg="rgba(15, 23, 42, 0.54)",
    card_bg_hex="#0f172a",
    popup_bg="#101728",
    border="rgba(56, 189, 248, 0.24)",
    border_hex="#24324d",
    border_hover="#38bdf8",
    text_primary="#e2e8f0",
    text_secondary="#94a3b8",
    text_heading="#7dd3fc",
    text_accent="#67e8f9",
    selection_bg="#0ea5e9",
    selection_text="#ffffff",
    accent_primary="#38bdf8",
    accent_secondary="#a855f7",
    link_color="#38bdf8",
    checklist_checked="#4ade80",
    checklist_unchecked="#007acc",
    code_bg="#252526",
    code_text="#9cdcfe",
    code_border="#3c3c3c",
    success_text="#4ade80",
    success_bg="rgba(16, 185, 129, 0.12)",
    success_border="rgba(74, 222, 128, 0.45)",
    warning_text="#fde047",
    warning_bg="rgba(234, 179, 8, 0.14)",
    warning_border="rgba(250, 204, 21, 0.55)",
    error_text="#fca5a5",
    error_bg="rgba(239, 68, 68, 0.16)",
    error_border="rgba(239, 68, 68, 0.65)",
    info_text="#7dd3fc",
    info_bg="rgba(56, 189, 248, 0.12)",
    info_border="rgba(56, 189, 248, 0.40)",
    scrollbar_track="#0c111e",
    scrollbar_static_start="#475569",
    scrollbar_static_end="#64748b",
    scrollbar_static_rim="rgba(148, 163, 184, 0.35)",
    button_bg="#1b253a",
    button_bg_hover="#1e3a5f",
    button_text="#e2e8f0",
    danger_bg="#2b1d2e",
    danger_text="#fecdd3",
    danger_border="rgba(244, 63, 94, 0.5)",
    muted_bg="#131926",
    muted_text="#64748b",
)

LIGHT_THEME_TOKENS = ThemeTokens(
    mode="light",
    name="Prism Glass",
    window_bg="#EEF2F8",
    surface_bg="#E4EAF4",
    surface_alt_bg="#DCE4F0",
    editor_bg="#FFFFFF",
    editor_bg_hex="#FFFFFF",
    input_bg="#FFFFFF",
    card_bg="#F8FAFC",
    card_bg_hex="#F8FAFC",
    popup_bg="#FFFFFF",
    border="#CBD5E1",
    border_hex="#CBD5E1",
    border_hover="#94A3B8",
    text_primary="#0F172A",
    text_secondary="#475569",
    text_heading="#0369A1",
    text_accent="#7C3AED",
    selection_bg="rgba(124, 58, 237, 0.18)",
    selection_text="#0F172A",
    accent_primary="#7C3AED",
    accent_secondary="#0284C7",
    link_color="#0369A1",
    checklist_checked="#059669",
    checklist_unchecked="#0284C7",
    code_bg="#F1F5F9",
    code_text="#0F172A",
    code_border="#7C3AED",
    success_text="#047857",
    success_bg="#ECFDF5",
    success_border="#6EE7B7",
    warning_text="#B45309",
    warning_bg="#FFFBEB",
    warning_border="#FCD34D",
    error_text="#B91C1C",
    error_bg="#FEF2F2",
    error_border="#FCA5A5",
    info_text="#0369A1",
    info_bg="#F0F9FF",
    info_border="#7DD3FC",
    scrollbar_track="rgba(148, 163, 184, 0.22)",
    scrollbar_static_start="#CBD5E1",
    scrollbar_static_end="#94A3B8",
    scrollbar_static_rim="rgba(100, 116, 139, 0.45)",
    button_bg="#FFFFFF",
    button_bg_hover="#EDE9FE",
    button_text="#0F172A",
    danger_bg="#FEF2F2",
    danger_text="#B91C1C",
    danger_border="#FCA5A5",
    muted_bg="#E2E8F0",
    muted_text="#64748B",
)

LIGHT_LOG_BADGES: dict[str, dict[str, str]] = {
    "PASS": {
        "label": "🟢 PASS",
        "bg_color": "#DCFCE7",
        "text_color": "#166534",
        "border_color": "#22C55E",
    },
    "FAIL": {
        "label": "🔴 FAIL",
        "bg_color": "#FEE2E2",
        "text_color": "#991B1B",
        "border_color": "#EF4444",
    },
    "WARN": {
        "label": "🟡 WARN",
        "bg_color": "#FEF3C7",
        "text_color": "#92400E",
        "border_color": "#F59E0B",
    },
    "INFO": {
        "label": "ℹ️ INFO",
        "bg_color": "#E0F2FE",
        "text_color": "#075985",
        "border_color": "#0EA5E9",
    },
    "RESOLVED": {
        "label": "✅ RESOLVED",
        "bg_color": "#D1FAE5",
        "text_color": "#065F46",
        "border_color": "#10B981",
    },
    "BLOCKED": {
        "label": "⛔ BLOCKED",
        "bg_color": "#FFE4E6",
        "text_color": "#9F1239",
        "border_color": "#F43F5E",
    },
    "WAITING": {
        "label": "⏳ WAITING",
        "bg_color": "#FFEDD5",
        "text_color": "#9A3412",
        "border_color": "#F97316",
    },
    "P1": {
        "label": "🔥 P1",
        "bg_color": "#FEE2E2",
        "text_color": "#7F1D1D",
        "border_color": "#DC2626",
    },
    "VIP": {
        "label": "⭐ VIP",
        "bg_color": "#F3E8FF",
        "text_color": "#6B21A8",
        "border_color": "#9333EA",
    },
}


def get_theme_tokens(theme_mode: Any = "dark") -> ThemeTokens:
    """Returns the frozen ThemeTokens instance for 'dark' or 'light' mode."""
    if normalize_theme_mode(theme_mode) == THEME_MODE_LIGHT:
        return LIGHT_THEME_TOKENS
    return DARK_THEME_TOKENS


def get_triage_badges(theme_mode: Any = "dark") -> dict[str, dict[str, str]]:
    """Returns LOG_BADGES for Dark Mode or WCAG-AA LIGHT_LOG_BADGES for Light Mode."""
    if normalize_theme_mode(theme_mode) == THEME_MODE_LIGHT:
        return LIGHT_LOG_BADGES
    return LOG_BADGES


def _hex_to_rgb_tuple(hex_color: str) -> tuple[int, int, int]:
    raw = hex_color.strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))


def relative_luminance(hex_color: str) -> float:
    """Computes WCAG 2.1 relative luminance for a #RRGGBB hex string."""
    r_i, g_i, b_i = _hex_to_rgb_tuple(hex_color)
    channels = []
    for c in (r_i, g_i, b_i):
        s = c / 255.0
        channels.append(s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Computes WCAG 2.1 contrast ratio (>= 1.0, <= 21.0) between two #RRGGBB colors."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)
