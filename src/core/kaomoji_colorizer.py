"""Pure-Python per-character semantic and neon gradient colorizer for Kaomoji lines."""

from __future__ import annotations

import html
import random
from typing import Literal, Optional, Sequence
import unicodedata

KaomojiColorMode = Literal["semantic", "gradient"]

KAOMOJI_COLOR_MODE_SEMANTIC: KaomojiColorMode = "semantic"
KAOMOJI_COLOR_MODE_GRADIENT: KaomojiColorMode = "gradient"
VALID_KAOMOJI_COLOR_MODES: tuple[str, ...] = (
    KAOMOJI_COLOR_MODE_SEMANTIC,
    KAOMOJI_COLOR_MODE_GRADIENT,
)

KAOMOJI_CHAR_COLORS: dict[str, str] = {
    # Yellow / Gold (#FFD84D)
    "✧": "#FFD84D",
    "☆": "#FFD84D",
    "★": "#FFD84D",
    "✦": "#FFD84D",
    "φ": "#FFD84D",
    "°": "#FFD84D",
    # Green (#4ADE80)
    "◕": "#4ADE80",
    "◉": "#4ADE80",
    "◎": "#4ADE80",
    "•": "#4ADE80",
    "●": "#4ADE80",
    "≧": "#4ADE80",
    "≦": "#4ADE80",
    "▽": "#4ADE80",
    "º": "#4ADE80",
    # Sky Blue (#38BDF8)
    "◡": "#38BDF8",
    "‿": "#38BDF8",
    "ω": "#38BDF8",
    "￣": "#38BDF8",
    "ᴥ": "#38BDF8",
    # Electric Blue (#60A5FA)
    "*": "#60A5FA",
    "＊": "#60A5FA",
    # Beige / Warm Tan (#E2C290)
    "(": "#E2C290",
    ")": "#E2C290",
    "o": "#E2C290",
    "O": "#E2C290",
    # Purple (#C084FC)
    "✿": "#C084FC",
    "❀": "#C084FC",
    "❁": "#C084FC",
    # Pink (#F472B6)
    "｡": "#F472B6",
    ".": "#F472B6",
    ":": "#F472B6",
    "･": "#F472B6",
    # Warm Brown (#C88A55)
    "ʕ": "#C88A55",
    "ʔ": "#C88A55",
    "づ": "#C88A55",
    "ง": "#C88A55",
    "ノ": "#C88A55",
    "┬": "#C88A55",
    "─": "#C88A55",
    "┴": "#C88A55",
    # 90% Dark Grey (#262A33)
    "■": "#262A33",
    "█": "#262A33",
    "▪": "#262A33",
    "▫": "#262A33",
}

LIGHT_KAOMOJI_CHAR_COLORS: dict[str, str] = {
    # Deep Gold (#B45309)
    "✧": "#B45309",
    "☆": "#B45309",
    "★": "#B45309",
    "✦": "#B45309",
    "φ": "#B45309",
    "°": "#B45309",
    # Emerald (#15803D)
    "◕": "#15803D",
    "◉": "#15803D",
    "◎": "#15803D",
    "•": "#15803D",
    "●": "#15803D",
    "≧": "#15803D",
    "≦": "#15803D",
    "▽": "#15803D",
    "º": "#15803D",
    # Sapphire (#0369A1)
    "◡": "#0369A1",
    "‿": "#0369A1",
    "ω": "#0369A1",
    "￣": "#0369A1",
    "ᴥ": "#0369A1",
    # Royal Blue (#1D4ED8)
    "*": "#1D4ED8",
    "＊": "#1D4ED8",
    # Warm Umber (#92400E)
    "(": "#92400E",
    ")": "#92400E",
    "o": "#92400E",
    "O": "#92400E",
    "ʕ": "#92400E",
    "ʔ": "#92400E",
    "づ": "#92400E",
    "ง": "#92400E",
    "ノ": "#92400E",
    "┬": "#92400E",
    "─": "#92400E",
    "┴": "#92400E",
    # Deep Purple (#7E22CE)
    "✿": "#7E22CE",
    "❀": "#7E22CE",
    "❁": "#7E22CE",
    # Rose (#BE185D)
    "｡": "#BE185D",
    ".": "#BE185D",
    ":": "#BE185D",
    "･": "#BE185D",
    # Slate (#334155)
    "■": "#334155",
    "█": "#334155",
    "▪": "#334155",
    "▫": "#334155",
}

FALLBACK_GRADIENT_PALETTES: tuple[tuple[tuple[int, int, int], ...], ...] = (
    # Cyan -> Violet -> Pink
    ((56, 189, 248), (167, 139, 250), (244, 114, 182)),
    # Gold -> Coral -> Magenta
    ((255, 216, 77), (251, 113, 133), (217, 70, 239)),
    # Mint -> Sky -> Lavender
    ((74, 222, 128), (56, 189, 248), (192, 132, 252)),
    # Amber -> Teal -> Violet
    ((251, 191, 36), (45, 212, 191), (139, 92, 246)),
    # Electric Blue -> Cyan -> Emerald
    ((96, 165, 250), (34, 211, 238), (52, 211, 153)),
)

LIGHT_FALLBACK_GRADIENT_PALETTES: tuple[tuple[tuple[int, int, int], ...], ...] = (
    # Sapphire -> Vivid Violet -> Magenta
    ((2, 132, 199), (124, 58, 237), (190, 24, 93)),
    # Deep Amber -> Crimson -> Deep Purple
    ((180, 83, 9), (185, 28, 28), (126, 34, 206)),
    # Emerald -> Sapphire -> Indigo
    ((21, 128, 61), (3, 105, 161), (67, 56, 202)),
    # Umber -> Teal -> Royal Violet
    ((146, 64, 14), (15, 118, 110), (109, 40, 217)),
    # Royal Blue -> Ocean Teal -> Emerald
    ((29, 78, 216), (14, 116, 144), (4, 120, 87)),
)


def normalize_kaomoji_color_mode(value: object) -> KaomojiColorMode:
    """Normalizes any input value into a valid Kaomoji color mode, defaulting to 'semantic'."""
    if isinstance(value, str) and value.strip().lower() == KAOMOJI_COLOR_MODE_GRADIENT:
        return KAOMOJI_COLOR_MODE_GRADIENT
    return KAOMOJI_COLOR_MODE_SEMANTIC


def opposite_kaomoji_color_mode(mode: object) -> KaomojiColorMode:
    """Returns the alternate Kaomoji color mode ('gradient' <-> 'semantic')."""
    if normalize_kaomoji_color_mode(mode) == KAOMOJI_COLOR_MODE_SEMANTIC:
        return KAOMOJI_COLOR_MODE_GRADIENT
    return KAOMOJI_COLOR_MODE_SEMANTIC


def _split_grapheme_clusters(text: str) -> list[str]:
    """Groups each base character with any immediately following Unicode combining marks."""
    clusters: list[str] = []
    for ch in text:
        if clusters and unicodedata.combining(ch) != 0:
            clusters[-1] += ch
        else:
            clusters.append(ch)
    return clusters


def _interpolate_palette(palette: Sequence[tuple[int, int, int]], t: float) -> str:
    """Linearly interpolates along a 2- or 3-stop RGB palette and returns #RRGGBB."""
    clamped = max(0.0, min(1.0, float(t)))
    if len(palette) == 1:
        r, g, b = palette[0]
        return f"#{r:02X}{g:02X}{b:02X}"

    scaled = clamped * (len(palette) - 1)
    idx = min(int(scaled), len(palette) - 2)
    frac = scaled - idx
    c0 = palette[idx]
    c1 = palette[idx + 1]
    r = round(c0[0] + (c1[0] - c0[0]) * frac)
    g = round(c0[1] + (c1[1] - c0[1]) * frac)
    b = round(c0[2] + (c1[2] - c0[2]) * frac)
    return f"#{r:02X}{g:02X}{b:02X}"


def colorize_kaomoji_line(
    text: str,
    *,
    mode: KaomojiColorMode = KAOMOJI_COLOR_MODE_SEMANTIC,
    rng: Optional[random.Random] = None,
    theme: Literal["dark", "light"] = "dark",
) -> str:
    """Builds grapheme-safe, run-length-merged colored HTML spans for a Kaomoji line."""
    if not text:
        return ""

    is_light = isinstance(theme, str) and theme.strip().lower() == "light"
    char_colors = LIGHT_KAOMOJI_CHAR_COLORS if is_light else KAOMOJI_CHAR_COLORS
    palettes = LIGHT_FALLBACK_GRADIENT_PALETTES if is_light else FALLBACK_GRADIENT_PALETTES

    resolved_mode = normalize_kaomoji_color_mode(mode)
    chooser = rng if rng is not None else random
    try:
        palette_idx = chooser.randrange(len(palettes))
        palette = palettes[palette_idx]
    except Exception:
        palette = palettes[0]
    clusters = _split_grapheme_clusters(text)
    total = len(clusters)

    parts: list[str] = []
    current_color: Optional[str] = None
    current_run: list[str] = []
    has_active_run = False

    def _flush_run() -> None:
        if not current_run:
            return
        escaped = html.escape("".join(current_run), quote=False)
        if current_color is None:
            parts.append(escaped)
        else:
            parts.append(f'<span style="color:{current_color}">{escaped}</span>')
        current_run.clear()

    for idx, cluster in enumerate(clusters):
        if cluster.isspace():
            next_color: Optional[str] = None
        else:
            t = 0.0 if total <= 1 else idx / (total - 1)
            if resolved_mode == KAOMOJI_COLOR_MODE_SEMANTIC:
                next_color = char_colors.get(cluster[0])
                if next_color is None:
                    next_color = _interpolate_palette(palette, t)
            else:
                next_color = _interpolate_palette(palette, t)

        if has_active_run and next_color != current_color:
            _flush_run()
        current_color = next_color
        current_run.append(cluster)
        has_active_run = True

    _flush_run()
    return "".join(parts)
