"""Pure-Python iridescent prism color math, specular shine, and caret pulse helpers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
import os
import random
from typing import Any, List, Literal, Optional, Tuple

from src.core.kaomoji_colorizer import (
    KAOMOJI_COLOR_MODE_SEMANTIC,
    KaomojiColorMode,
    normalize_kaomoji_color_mode,
)

ThemeMode = Literal["dark", "light"]
FxIntensity = Literal["subtle", "normal", "vivid"]
FxSpeed = Literal["slow", "normal", "fast"]

VALID_THEME_MODES: Tuple[str, ...] = ("dark", "light")
VALID_FX_INTENSITIES: Tuple[str, ...] = ("subtle", "normal", "vivid")
VALID_FX_SPEEDS: Tuple[str, ...] = ("slow", "normal", "fast")

_INTENSITY_SCALES: dict[str, float] = {
    "subtle": 0.6,
    "normal": 1.0,
    "vivid": 1.35,
}
_SPEED_SCALES: dict[str, float] = {
    "slow": 0.55,
    "normal": 1.0,
    "fast": 1.65,
}

_TRUE_STRINGS = frozenset({"true", "1", "yes", "on"})
_FALSE_STRINGS = frozenset({"false", "0", "no", "off"})

THEME_MODE_KEY = "theme_mode"
FX_CARET_KEY = "fx_iridescent_caret_enabled"
FX_SPARKS_KEY = "fx_typing_sparks_enabled"
FX_SCROLLBARS_KEY = "fx_iridescent_scrollbars_enabled"
FX_AURORA_GLOW_KEY = "fx_aurora_glow_enabled"
FX_IMAGE_EDITOR_NEON_KEY = "fx_image_editor_neon_enabled"
FX_KAOMOJI_COLOR_MODE_KEY = "fx_kaomoji_color_mode"
FX_INTENSITY_KEY = "fx_intensity"
FX_SPEED_KEY = "fx_speed"
LEGACY_IRIDESCENT_FX_KEY = "iridescent_fx_enabled"
LEGACY_KAOMOJI_COLOR_MODE_KEY = "kaomoji_color_mode"


@dataclass(frozen=True)
class VisualEffectsConfig:
    """Immutable configuration controlling T-Notes visual effects and theme mode."""

    theme_mode: ThemeMode = "dark"
    iridescent_caret_enabled: bool = True
    typing_sparks_enabled: bool = True
    iridescent_scrollbars_enabled: bool = True
    aurora_glow_enabled: bool = True
    image_editor_neon_enabled: bool = True
    kaomoji_color_mode: KaomojiColorMode = KAOMOJI_COLOR_MODE_SEMANTIC
    intensity: FxIntensity = "normal"
    speed: FxSpeed = "normal"


def _normalize_theme_mode(value: Any) -> ThemeMode:
    if isinstance(value, str) and value.strip().lower() == "light":
        return "light"
    return "dark"


def _normalize_intensity(value: Any) -> FxIntensity:
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _INTENSITY_SCALES:
            return low  # type: ignore[return-value]
    return "normal"


def _normalize_speed(value: Any) -> FxSpeed:
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _SPEED_SCALES:
            return low  # type: ignore[return-value]
    return "normal"


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        if value == 1:
            return True
        if value == 0:
            return False
        return default
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _TRUE_STRINGS:
            return True
        if low in _FALSE_STRINGS:
            return False
    return default


def get_fx_multipliers(config: VisualEffectsConfig) -> dict[str, float]:
    """Returns bounded visual effect scaling multipliers for intensity and speed."""
    intensity = _normalize_intensity(getattr(config, "intensity", "normal"))
    speed = _normalize_speed(getattr(config, "speed", "normal"))
    i_scale = _INTENSITY_SCALES[intensity]
    s_scale = _SPEED_SCALES[speed]
    return {
        "alpha_scale": i_scale,
        "halo_scale": i_scale,
        "spark_count_scale": i_scale,
        "phase_speed_scale": s_scale,
    }


def preset_full_prism(theme_mode: str = "dark") -> VisualEffectsConfig:
    """All visual effects enabled at normal intensity and speed."""
    return VisualEffectsConfig(
        theme_mode=_normalize_theme_mode(theme_mode),
        iridescent_caret_enabled=True,
        typing_sparks_enabled=True,
        iridescent_scrollbars_enabled=True,
        aurora_glow_enabled=True,
        image_editor_neon_enabled=True,
        kaomoji_color_mode=KAOMOJI_COLOR_MODE_SEMANTIC,
        intensity="normal",
        speed="normal",
    )


def preset_calm_screenshare(theme_mode: str = "dark") -> VisualEffectsConfig:
    """Subtle, slow caret and scrollbars only; sparks, aurora glow, and image neon off."""
    return VisualEffectsConfig(
        theme_mode=_normalize_theme_mode(theme_mode),
        iridescent_caret_enabled=True,
        typing_sparks_enabled=False,
        iridescent_scrollbars_enabled=True,
        aurora_glow_enabled=False,
        image_editor_neon_enabled=False,
        kaomoji_color_mode=KAOMOJI_COLOR_MODE_SEMANTIC,
        intensity="subtle",
        speed="slow",
    )


def preset_minimal_classic(theme_mode: str = "dark") -> VisualEffectsConfig:
    """All animated visual effects disabled for native caret and static scrollbars."""
    return VisualEffectsConfig(
        theme_mode=_normalize_theme_mode(theme_mode),
        iridescent_caret_enabled=False,
        typing_sparks_enabled=False,
        iridescent_scrollbars_enabled=False,
        aurora_glow_enabled=False,
        image_editor_neon_enabled=False,
        kaomoji_color_mode=KAOMOJI_COLOR_MODE_SEMANTIC,
        intensity="normal",
        speed="normal",
    )


def sanitize_visual_effects_config(raw: Any) -> VisualEffectsConfig:
    """Sanitizes a VisualEffectsConfig or raw mapping (app_settings or field names)."""
    if isinstance(raw, VisualEffectsConfig):
        caret_on = _parse_bool(raw.iridescent_caret_enabled, True)
        sparks_on = _parse_bool(raw.typing_sparks_enabled, True) if caret_on else False
        return VisualEffectsConfig(
            theme_mode=_normalize_theme_mode(raw.theme_mode),
            iridescent_caret_enabled=caret_on,
            typing_sparks_enabled=sparks_on,
            iridescent_scrollbars_enabled=_parse_bool(raw.iridescent_scrollbars_enabled, True),
            aurora_glow_enabled=_parse_bool(raw.aurora_glow_enabled, True),
            image_editor_neon_enabled=_parse_bool(raw.image_editor_neon_enabled, True),
            kaomoji_color_mode=normalize_kaomoji_color_mode(raw.kaomoji_color_mode),
            intensity=_normalize_intensity(raw.intensity),
            speed=_normalize_speed(raw.speed),
        )

    if not isinstance(raw, Mapping):
        return VisualEffectsConfig()

    legacy_default = True
    if LEGACY_IRIDESCENT_FX_KEY in raw:
        legacy_default = _parse_bool(raw.get(LEGACY_IRIDESCENT_FX_KEY), True)

    def _pick(primary_key: str, fallback_key: Optional[str] = None) -> tuple[bool, Any]:
        if primary_key in raw:
            return True, raw[primary_key]
        if fallback_key is not None and fallback_key in raw:
            return True, raw[fallback_key]
        return False, None

    has_caret, raw_caret = _pick(FX_CARET_KEY, "iridescent_caret_enabled")
    caret_on = _parse_bool(raw_caret, legacy_default) if has_caret else legacy_default

    has_sparks, raw_sparks = _pick(FX_SPARKS_KEY, "typing_sparks_enabled")
    sparks_on = _parse_bool(raw_sparks, legacy_default) if has_sparks else legacy_default
    if not caret_on:
        sparks_on = False

    has_sb, raw_sb = _pick(FX_SCROLLBARS_KEY, "iridescent_scrollbars_enabled")
    scrollbars_on = _parse_bool(raw_sb, legacy_default) if has_sb else legacy_default

    has_aurora, raw_aurora = _pick(FX_AURORA_GLOW_KEY, "aurora_glow_enabled")
    aurora_on = _parse_bool(raw_aurora, True) if has_aurora else True

    has_img, raw_img = _pick(FX_IMAGE_EDITOR_NEON_KEY, "image_editor_neon_enabled")
    img_neon_on = _parse_bool(raw_img, True) if has_img else True

    if FX_KAOMOJI_COLOR_MODE_KEY in raw:
        raw_kaomoji = raw[FX_KAOMOJI_COLOR_MODE_KEY]
    elif "kaomoji_color_mode" in raw:
        raw_kaomoji = raw["kaomoji_color_mode"]
    else:
        raw_kaomoji = KAOMOJI_COLOR_MODE_SEMANTIC

    _, raw_theme = _pick(THEME_MODE_KEY)
    _, raw_intensity = _pick(FX_INTENSITY_KEY, "intensity")
    _, raw_speed = _pick(FX_SPEED_KEY, "speed")

    return VisualEffectsConfig(
        theme_mode=_normalize_theme_mode(raw_theme),
        iridescent_caret_enabled=caret_on,
        typing_sparks_enabled=sparks_on,
        iridescent_scrollbars_enabled=scrollbars_on,
        aurora_glow_enabled=aurora_on,
        image_editor_neon_enabled=img_neon_on,
        kaomoji_color_mode=normalize_kaomoji_color_mode(raw_kaomoji),
        intensity=_normalize_intensity(raw_intensity),
        speed=_normalize_speed(raw_speed),
    )


def visual_effects_config_to_settings(config: VisualEffectsConfig) -> dict[str, str]:
    """Serializes a VisualEffectsConfig into canonical app_settings keys + legacy mirrors."""
    cfg = sanitize_visual_effects_config(config)

    def _b(flag: bool) -> str:
        return "true" if flag else "false"

    return {
        THEME_MODE_KEY: cfg.theme_mode,
        FX_CARET_KEY: _b(cfg.iridescent_caret_enabled),
        FX_SPARKS_KEY: _b(cfg.typing_sparks_enabled),
        FX_SCROLLBARS_KEY: _b(cfg.iridescent_scrollbars_enabled),
        FX_AURORA_GLOW_KEY: _b(cfg.aurora_glow_enabled),
        FX_IMAGE_EDITOR_NEON_KEY: _b(cfg.image_editor_neon_enabled),
        FX_KAOMOJI_COLOR_MODE_KEY: cfg.kaomoji_color_mode,
        FX_INTENSITY_KEY: cfg.intensity,
        FX_SPEED_KEY: cfg.speed,
        LEGACY_IRIDESCENT_FX_KEY: _b(
            cfg.iridescent_caret_enabled or cfg.iridescent_scrollbars_enabled
        ),
        LEGACY_KAOMOJI_COLOR_MODE_KEY: cfg.kaomoji_color_mode,
    }

DARK_IRIDESCENT_STOPS: Tuple[str, ...] = (
    "#38F9FF",
    "#A855F7",
    "#F472B6",
    "#FDE047",
    "#34D399",
    "#38F9FF",
)

LIGHT_IRIDESCENT_STOPS: Tuple[str, ...] = (
    "#0284C7",
    "#7C3AED",
    "#DB2777",
    "#D97706",
    "#059669",
    "#0284C7",
)

# Backward-compatible alias for Dark Mode stops
IRIDESCENT_STOPS: Tuple[str, ...] = DARK_IRIDESCENT_STOPS


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Converts a #RRGGBB hex string into an (r, g, b) integer tuple."""
    raw = hex_color.strip().lstrip("#")
    return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))


_DARK_IRIDESCENT_RGB_STOPS: Tuple[Tuple[int, int, int], ...] = tuple(
    _hex_to_rgb(stop) for stop in DARK_IRIDESCENT_STOPS
)
_LIGHT_IRIDESCENT_RGB_STOPS: Tuple[Tuple[int, int, int], ...] = tuple(
    _hex_to_rgb(stop) for stop in LIGHT_IRIDESCENT_STOPS
)
_IRIDESCENT_RGB_STOPS: Tuple[Tuple[int, int, int], ...] = _DARK_IRIDESCENT_RGB_STOPS


def _stops_for_theme(theme: str = "dark") -> Tuple[Tuple[int, int, int], ...]:
    if isinstance(theme, str) and theme.strip().lower() == "light":
        return _LIGHT_IRIDESCENT_RGB_STOPS
    return _DARK_IRIDESCENT_RGB_STOPS


def sample_iridescent_rgb(t: float, theme: ThemeMode = "dark") -> Tuple[int, int, int]:
    """Smoothly interpolates an (r, g, b) color along the cyclical iridescent prism."""
    palette = _stops_for_theme(theme)
    u = float(t) % 1.0
    seg_count = len(palette) - 1
    scaled = u * seg_count
    idx = int(math.floor(scaled))
    if idx >= seg_count:
        idx = 0
        frac = 0.0
    else:
        frac = scaled - idx

    r0, g0, b0 = palette[idx]
    r1, g1, b1 = palette[idx + 1]

    r = max(0, min(255, int(round(r0 + (r1 - r0) * frac))))
    g = max(0, min(255, int(round(g0 + (g1 - g0) * frac))))
    b = max(0, min(255, int(round(b0 + (b1 - b0) * frac))))
    return (r, g, b)


def build_iridescent_gradient_stops(
    phase: float, stop_count: int = 5, theme: ThemeMode = "dark"
) -> List[Tuple[float, Tuple[int, int, int]]]:
    """Builds evenly spaced gradient stops (position_0_to_1, (r, g, b)) shifted by phase."""
    count = max(2, int(stop_count))
    denom = float(count - 1)
    return [
        (i / denom, sample_iridescent_rgb(float(phase) + (i / denom), theme=theme))
        for i in range(count)
    ]


def compute_specular_position(phase: float) -> float:
    """Computes a smooth sine-wave specular highlight position in [0.1, 0.9]."""
    pos = 0.5 + 0.4 * math.sin(float(phase) * 2.0 * math.pi)
    return max(0.1, min(0.9, pos))


def compute_caret_opacity(idle_seconds: float, pulse_phase: float) -> float:
    """Returns 1.0 during active typing (< 0.45s idle), then breathes smoothly in [0.38, 1.0]."""
    if float(idle_seconds) < 0.45:
        return 1.0
    wave = 0.5 * (1.0 + math.cos(float(pulse_phase) * 2.0 * math.pi))
    opacity = 0.38 + 0.62 * wave
    return max(0.38, min(1.0, opacity))


def is_offscreen_platform_env() -> bool:
    """Returns True when QT_QPA_PLATFORM is explicitly configured for offscreen execution."""
    return os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen"


@dataclass(frozen=True)
class TypingSpark:
    """Lightweight prism micro-spark emitted around the caret on text input."""

    x: float
    y: float
    vx: float
    vy: float
    radius: float
    rgb: Tuple[int, int, int]
    born_at: float
    ttl: float


@dataclass(frozen=True)
class KeystrokePulse:
    """Soft radial keystroke aura centered on the caret."""

    x: float
    y: float
    born_at: float
    ttl: float = 0.24
    rgb: Tuple[int, int, int] = (56, 249, 255)


def spawn_typing_sparks(
    cx: float,
    cy: float,
    phase: float,
    now: float,
    *,
    count: int = 3,
    rng: Optional[random.Random] = None,
    theme: ThemeMode = "dark",
) -> Tuple[KeystrokePulse, List[TypingSpark]]:
    """Spawns 1 soft radial keystroke pulse and 2-3 prism micro-sparks radiating from (cx, cy)."""
    rand = rng if rng is not None else random
    now_f = float(now)
    pulse = KeystrokePulse(
        x=float(cx),
        y=float(cy),
        born_at=now_f,
        ttl=0.24,
        rgb=sample_iridescent_rgb(phase, theme=theme),
    )

    spark_count = max(0, int(count))
    sparks: List[TypingSpark] = []
    base_angle = rand.uniform(0.0, 2.0 * math.pi) if spark_count > 0 else 0.0
    for i in range(spark_count):
        angle = base_angle + (i * (2.0 * math.pi / max(1, spark_count))) + rand.uniform(-0.45, 0.45)
        speed = rand.uniform(16.0, 34.0)
        vx = math.cos(angle) * speed
        vy = math.sin(angle) * speed - 6.0
        radius = rand.uniform(1.2, 2.4)
        ttl = rand.uniform(0.22, 0.32)
        rgb = sample_iridescent_rgb(float(phase) + i * 0.14, theme=theme)
        sparks.append(
            TypingSpark(
                x=float(cx),
                y=float(cy),
                vx=vx,
                vy=vy,
                radius=radius,
                rgb=rgb,
                born_at=now_f,
                ttl=ttl,
            )
        )
    return pulse, sparks


def step_typing_sparks(
    sparks: List[TypingSpark],
    pulses: List[KeystrokePulse],
    now: float,
) -> Tuple[List[TypingSpark], List[KeystrokePulse]]:
    """Prunes expired typing sparks and keystroke pulses cleanly."""
    now_f = float(now)
    eps = 1e-12
    live_sparks = [s for s in sparks if s.ttl > 0.0 and (now_f - s.born_at) < (s.ttl - eps)]
    live_pulses = [p for p in pulses if p.ttl > 0.0 and (now_f - p.born_at) < (p.ttl - eps)]
    return live_sparks, live_pulses


def compute_spark_state(
    spark: TypingSpark, now: float
) -> Tuple[float, float, float, float]:
    """Returns (draw_x, draw_y, draw_radius, alpha_0_to_1) with ease-out quadratic decay."""
    age = max(0.0, float(now) - spark.born_at)
    if spark.ttl <= 0.0 or age >= (spark.ttl - 1e-12):
        ttl_pos = max(0.0, spark.ttl)
        return (spark.x + spark.vx * ttl_pos, spark.y + spark.vy * ttl_pos, 0.0, 0.0)
    p = min(1.0, age / spark.ttl)
    eased = 1.0 - (1.0 - p) ** 2
    decay = (1.0 - p) ** 2
    draw_x = spark.x + spark.vx * spark.ttl * eased
    draw_y = spark.y + spark.vy * spark.ttl * eased
    draw_radius = max(0.0, spark.radius * (0.35 + 0.65 * (1.0 - p)))
    alpha = max(0.0, min(1.0, decay))
    return (draw_x, draw_y, draw_radius, alpha)


def compute_pulse_state(pulse: KeystrokePulse, now: float) -> Tuple[float, float]:
    """Returns (radius_px, alpha_0_to_1) expanding 4->15 px and fading 0.38->0.0."""
    age = max(0.0, float(now) - pulse.born_at)
    if pulse.ttl <= 0.0 or age >= (pulse.ttl - 1e-12):
        return (15.0, 0.0)
    p = min(1.0, age / pulse.ttl)
    eased = 1.0 - (1.0 - p) ** 2
    radius_px = 4.0 + 11.0 * eased
    alpha = max(0.0, min(0.38, 0.38 * (1.0 - p) ** 2))
    return (radius_px, alpha)
