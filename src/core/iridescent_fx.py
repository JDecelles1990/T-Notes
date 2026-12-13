"""Pure-Python iridescent prism color math, specular shine, and caret pulse helpers."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
import random
from typing import List, Optional, Tuple

IRIDESCENT_STOPS: Tuple[str, ...] = (
    "#38F9FF",
    "#A855F7",
    "#F472B6",
    "#FDE047",
    "#34D399",
    "#38F9FF",
)


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Converts a #RRGGBB hex string into an (r, g, b) integer tuple."""
    raw = hex_color.strip().lstrip("#")
    return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))


_IRIDESCENT_RGB_STOPS: Tuple[Tuple[int, int, int], ...] = tuple(
    _hex_to_rgb(stop) for stop in IRIDESCENT_STOPS
)


def sample_iridescent_rgb(t: float) -> Tuple[int, int, int]:
    """Smoothly interpolates an (r, g, b) color along the cyclical iridescent prism."""
    u = float(t) % 1.0
    seg_count = len(_IRIDESCENT_RGB_STOPS) - 1
    scaled = u * seg_count
    idx = int(math.floor(scaled))
    if idx >= seg_count:
        idx = 0
        frac = 0.0
    else:
        frac = scaled - idx

    r0, g0, b0 = _IRIDESCENT_RGB_STOPS[idx]
    r1, g1, b1 = _IRIDESCENT_RGB_STOPS[idx + 1]

    r = max(0, min(255, int(round(r0 + (r1 - r0) * frac))))
    g = max(0, min(255, int(round(g0 + (g1 - g0) * frac))))
    b = max(0, min(255, int(round(b0 + (b1 - b0) * frac))))
    return (r, g, b)


def build_iridescent_gradient_stops(
    phase: float, stop_count: int = 5
) -> List[Tuple[float, Tuple[int, int, int]]]:
    """Builds evenly spaced gradient stops (position_0_to_1, (r, g, b)) shifted by phase."""
    count = max(2, int(stop_count))
    denom = float(count - 1)
    return [
        (i / denom, sample_iridescent_rgb(float(phase) + (i / denom)))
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
) -> Tuple[KeystrokePulse, List[TypingSpark]]:
    """Spawns 1 soft radial keystroke pulse and 2-3 prism micro-sparks radiating from (cx, cy)."""
    rand = rng if rng is not None else random
    now_f = float(now)
    pulse = KeystrokePulse(
        x=float(cx),
        y=float(cy),
        born_at=now_f,
        ttl=0.24,
        rgb=sample_iridescent_rgb(phase),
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
        rgb = sample_iridescent_rgb(float(phase) + i * 0.14)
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
