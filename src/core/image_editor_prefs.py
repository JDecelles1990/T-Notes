"""Pure-Python Image Editor Studio preferences & sanitization helpers.

Contains zero PySide6 and zero sqlite3 imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

IMG_EDITOR_COLOR_KEY = "img_editor_color"
IMG_EDITOR_STROKE_WIDTH_KEY = "img_editor_stroke_width"
IMG_EDITOR_FONT_SIZE_KEY = "img_editor_font_size"
IMG_EDITOR_FONT_FAMILY_KEY = "img_editor_font_family"
IMG_EDITOR_REDACT_MODE_KEY = "img_editor_redact_mode"
IMG_EDITOR_REDACT_STRENGTH_KEY = "img_editor_redact_strength"
IMG_EDITOR_SHOW_GRID_KEY = "img_editor_show_grid"
IMG_EDITOR_INSPECTOR_COLLAPSED_KEY = "img_editor_inspector_collapsed"
IMG_EDITOR_SHAPE_FILL_MODE_KEY = "img_editor_shape_fill_mode"
IMG_EDITOR_OPACITY_KEY = "img_editor_opacity"
IMG_EDITOR_STROKE_STYLE_KEY = "img_editor_stroke_style"
IMG_EDITOR_CORNER_RADIUS_KEY = "img_editor_corner_radius"
IMG_EDITOR_ARROW_STYLE_KEY = "img_editor_arrow_style"
IMG_EDITOR_SPOTLIGHT_DIM_KEY = "img_editor_spotlight_dim"

IMAGE_EDITOR_PREF_KEYS: tuple[str, ...] = (
    IMG_EDITOR_COLOR_KEY,
    IMG_EDITOR_STROKE_WIDTH_KEY,
    IMG_EDITOR_FONT_SIZE_KEY,
    IMG_EDITOR_FONT_FAMILY_KEY,
    IMG_EDITOR_REDACT_MODE_KEY,
    IMG_EDITOR_REDACT_STRENGTH_KEY,
    IMG_EDITOR_SHOW_GRID_KEY,
    IMG_EDITOR_INSPECTOR_COLLAPSED_KEY,
    IMG_EDITOR_SHAPE_FILL_MODE_KEY,
    IMG_EDITOR_OPACITY_KEY,
    IMG_EDITOR_STROKE_STYLE_KEY,
    IMG_EDITOR_CORNER_RADIUS_KEY,
    IMG_EDITOR_ARROW_STYLE_KEY,
    IMG_EDITOR_SPOTLIGHT_DIM_KEY,
)

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_VALID_FONT_FAMILIES = ("sans", "mono")
_VALID_REDACT_MODES = ("blur", "pixelate", "blackout")
_VALID_FILL_MODES = ("none", "translucent", "solid")
_VALID_STROKE_STYLES = ("solid", "dashed")
_VALID_ARROW_STYLES = ("single", "double")


@dataclass(frozen=True)
class ImageEditorPrefs:
    """Immutable persisted defaults for the Cyber Neon Studio Image Editor."""

    color: str = "#ff3b30"
    stroke_width: int = 4
    font_size: int = 18
    font_family: str = "sans"
    redact_mode: str = "pixelate"
    redact_strength: int = 14
    show_grid: bool = False
    inspector_collapsed: bool = False
    shape_fill_mode: str = "none"
    opacity: float = 1.0
    stroke_style: str = "solid"
    corner_radius: int = 0
    arrow_style: str = "single"
    spotlight_dim: float = 0.58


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


def _parse_int(value: Any, lo: int, hi: int, default: int) -> int:
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _parse_float(value: Any, lo: float, hi: float, default: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN guard
        return default
    return max(lo, min(hi, v))


def _parse_choice(value: Any, allowed: tuple[str, ...], default: str) -> str:
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in allowed:
            return norm
    return default


def _parse_color(value: Any, default: str) -> str:
    if isinstance(value, str):
        cleaned = value.strip()
        if _HEX_COLOR_RE.match(cleaned):
            return cleaned.lower()
    return default


def _pick(raw: Mapping[str, Any], field_key: str, setting_key: str) -> tuple[bool, Any]:
    if setting_key in raw:
        return True, raw[setting_key]
    if field_key in raw:
        return True, raw[field_key]
    return False, None


def sanitize_image_editor_prefs(
    raw: Mapping[str, Any] | ImageEditorPrefs | None,
) -> ImageEditorPrefs:
    """Normalizes and clamps ImageEditorPrefs safely against invalid persisted values."""
    if isinstance(raw, ImageEditorPrefs):
        return ImageEditorPrefs(
            color=_parse_color(raw.color, "#ff3b30"),
            stroke_width=_parse_int(raw.stroke_width, 2, 12, 4),
            font_size=_parse_int(raw.font_size, 8, 96, 18),
            font_family=_parse_choice(raw.font_family, _VALID_FONT_FAMILIES, "sans"),
            redact_mode=_parse_choice(raw.redact_mode, _VALID_REDACT_MODES, "pixelate"),
            redact_strength=_parse_int(raw.redact_strength, 4, 40, 14),
            show_grid=bool(raw.show_grid),
            inspector_collapsed=bool(raw.inspector_collapsed),
            shape_fill_mode=_parse_choice(raw.shape_fill_mode, _VALID_FILL_MODES, "none"),
            opacity=_parse_float(raw.opacity, 0.1, 1.0, 1.0),
            stroke_style=_parse_choice(raw.stroke_style, _VALID_STROKE_STYLES, "solid"),
            corner_radius=_parse_int(raw.corner_radius, 0, 40, 0),
            arrow_style=_parse_choice(raw.arrow_style, _VALID_ARROW_STYLES, "single"),
            spotlight_dim=_parse_float(raw.spotlight_dim, 0.2, 0.9, 0.58),
        )
    if not isinstance(raw, Mapping):
        return ImageEditorPrefs()

    defaults = ImageEditorPrefs()
    has_c, vc = _pick(raw, "color", IMG_EDITOR_COLOR_KEY)
    has_sw, vsw = _pick(raw, "stroke_width", IMG_EDITOR_STROKE_WIDTH_KEY)
    has_fs, vfs = _pick(raw, "font_size", IMG_EDITOR_FONT_SIZE_KEY)
    has_ff, vff = _pick(raw, "font_family", IMG_EDITOR_FONT_FAMILY_KEY)
    has_rm, vrm = _pick(raw, "redact_mode", IMG_EDITOR_REDACT_MODE_KEY)
    has_rs, vrs = _pick(raw, "redact_strength", IMG_EDITOR_REDACT_STRENGTH_KEY)
    has_g, vg = _pick(raw, "show_grid", IMG_EDITOR_SHOW_GRID_KEY)
    has_ic, vic = _pick(raw, "inspector_collapsed", IMG_EDITOR_INSPECTOR_COLLAPSED_KEY)
    has_fm, vfm = _pick(raw, "shape_fill_mode", IMG_EDITOR_SHAPE_FILL_MODE_KEY)
    has_op, vop = _pick(raw, "opacity", IMG_EDITOR_OPACITY_KEY)
    has_ss, vss = _pick(raw, "stroke_style", IMG_EDITOR_STROKE_STYLE_KEY)
    has_cr, vcr = _pick(raw, "corner_radius", IMG_EDITOR_CORNER_RADIUS_KEY)
    has_as, vas = _pick(raw, "arrow_style", IMG_EDITOR_ARROW_STYLE_KEY)
    has_sd, vsd = _pick(raw, "spotlight_dim", IMG_EDITOR_SPOTLIGHT_DIM_KEY)

    return ImageEditorPrefs(
        color=_parse_color(vc, defaults.color) if has_c else defaults.color,
        stroke_width=_parse_int(vsw, 2, 12, defaults.stroke_width) if has_sw else defaults.stroke_width,
        font_size=_parse_int(vfs, 8, 96, defaults.font_size) if has_fs else defaults.font_size,
        font_family=_parse_choice(vff, _VALID_FONT_FAMILIES, defaults.font_family) if has_ff else defaults.font_family,
        redact_mode=_parse_choice(vrm, _VALID_REDACT_MODES, defaults.redact_mode) if has_rm else defaults.redact_mode,
        redact_strength=_parse_int(vrs, 4, 40, defaults.redact_strength) if has_rs else defaults.redact_strength,
        show_grid=_parse_bool(vg, defaults.show_grid) if has_g else defaults.show_grid,
        inspector_collapsed=_parse_bool(vic, defaults.inspector_collapsed) if has_ic else defaults.inspector_collapsed,
        shape_fill_mode=_parse_choice(vfm, _VALID_FILL_MODES, defaults.shape_fill_mode) if has_fm else defaults.shape_fill_mode,
        opacity=_parse_float(vop, 0.1, 1.0, defaults.opacity) if has_op else defaults.opacity,
        stroke_style=_parse_choice(vss, _VALID_STROKE_STYLES, defaults.stroke_style) if has_ss else defaults.stroke_style,
        corner_radius=_parse_int(vcr, 0, 40, defaults.corner_radius) if has_cr else defaults.corner_radius,
        arrow_style=_parse_choice(vas, _VALID_ARROW_STYLES, defaults.arrow_style) if has_as else defaults.arrow_style,
        spotlight_dim=_parse_float(vsd, 0.2, 0.9, defaults.spotlight_dim) if has_sd else defaults.spotlight_dim,
    )


def image_editor_prefs_to_settings(config: ImageEditorPrefs) -> dict[str, str]:
    """Serializes a sanitized ImageEditorPrefs into app_settings string pairs."""
    cfg = sanitize_image_editor_prefs(config)
    return {
        IMG_EDITOR_COLOR_KEY: cfg.color,
        IMG_EDITOR_STROKE_WIDTH_KEY: str(cfg.stroke_width),
        IMG_EDITOR_FONT_SIZE_KEY: str(cfg.font_size),
        IMG_EDITOR_FONT_FAMILY_KEY: cfg.font_family,
        IMG_EDITOR_REDACT_MODE_KEY: cfg.redact_mode,
        IMG_EDITOR_REDACT_STRENGTH_KEY: str(cfg.redact_strength),
        IMG_EDITOR_SHOW_GRID_KEY: "true" if cfg.show_grid else "false",
        IMG_EDITOR_INSPECTOR_COLLAPSED_KEY: "true" if cfg.inspector_collapsed else "false",
        IMG_EDITOR_SHAPE_FILL_MODE_KEY: cfg.shape_fill_mode,
        IMG_EDITOR_OPACITY_KEY: f"{cfg.opacity:.2f}",
        IMG_EDITOR_STROKE_STYLE_KEY: cfg.stroke_style,
        IMG_EDITOR_CORNER_RADIUS_KEY: str(cfg.corner_radius),
        IMG_EDITOR_ARROW_STYLE_KEY: cfg.arrow_style,
        IMG_EDITOR_SPOTLIGHT_DIM_KEY: f"{cfg.spotlight_dim:.2f}",
    }
