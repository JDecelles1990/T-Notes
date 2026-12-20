"""Pure-Python aurora orb and iridescent rim math for translucent glass context menus."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Tuple

from src.core.iridescent_fx import IRIDESCENT_STOPS, _hex_to_rgb

DARK_GLASS_MENU_STOPS: Tuple[str, ...] = IRIDESCENT_STOPS


@dataclass(frozen=True)
class AuroraOrbFrame:
    """Immutable normalized aurora orb state for a glass menu paint frame."""

    cx_norm: float
    cy_norm: float
    radius_norm: float
    rgb: Tuple[int, int, int]
    alpha: float


def _sample_palette_rgb(t: float, palette: Tuple[str, ...]) -> Tuple[int, int, int]:
    stops = palette if len(palette) >= 2 else DARK_GLASS_MENU_STOPS
    rgb_stops = tuple(_hex_to_rgb(s) for s in stops)
    u = float(t) % 1.0
    seg_count = len(rgb_stops) - 1
    scaled = u * seg_count
    idx = int(math.floor(scaled))
    if idx >= seg_count:
        idx = 0
        frac = 0.0
    else:
        frac = scaled - idx
    r0, g0, b0 = rgb_stops[idx]
    r1, g1, b1 = rgb_stops[idx + 1]
    return (
        max(0, min(255, int(round(r0 + (r1 - r0) * frac)))),
        max(0, min(255, int(round(g0 + (g1 - g0) * frac)))),
        max(0, min(255, int(round(b0 + (b1 - b0) * frac)))),
    )


def compute_glass_menu_orbs(
    phase: float,
    *,
    palette: Tuple[str, ...] = DARK_GLASS_MENU_STOPS,
    alpha_scale: float = 1.0,
) -> List[AuroraOrbFrame]:
    """Compute 3 slow-drifting Lissajous aurora orbs with capped subtle alpha (<= 0.22)."""
    p = float(phase)
    scale = max(0.0, min(1.0, float(alpha_scale)))
    max_alpha = 0.22 * scale

    orb_specs = (
        # (fx, fy, px, py, radius_norm, color_offset, base_alpha)
        (0.70, 1.10, 0.0, 0.9, 0.58, 0.00, 0.20),
        (1.30, 0.70, 2.1, 0.4, 0.52, 0.31, 0.17),
        (0.50, 1.70, 4.2, 1.8, 0.48, 0.63, 0.15),
    )

    orbs: List[AuroraOrbFrame] = []
    for fx, fy, px, py, radius, color_offset, base_alpha in orb_specs:
        cx = max(0.0, min(1.0, 0.5 + 0.34 * math.sin(p * fx + px)))
        cy = max(0.0, min(1.0, 0.5 + 0.34 * math.cos(p * fy + py)))
        rgb = _sample_palette_rgb((p * 0.06) + color_offset, palette)
        alpha = min(max_alpha, base_alpha * scale)
        orbs.append(
            AuroraOrbFrame(
                cx_norm=cx,
                cy_norm=cy,
                radius_norm=radius,
                rgb=rgb,
                alpha=alpha,
            )
        )
    return orbs


def compute_glass_menu_rim_angle(phase: float) -> float:
    """Return continuous [0, 360) rotation angle for the outer QConicalGradient neon rim."""
    return (float(phase) * 36.0) % 360.0
