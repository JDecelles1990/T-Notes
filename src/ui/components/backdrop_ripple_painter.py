"""Chromodynamic animated backdrop, mouse-hover dynamic gradient, and click ripple painter.

Pure Qt painting engine (zero ``sqlite3`` imports, zero raw SQL) shared across all
redesigned T-Notes, M365 PowerShell Launcher, Company Directory, and History pop-up
windows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from src.core.iridescent_fx import LIGHT_IRIDESCENT_STOPS

# High-saturation cyber-neon prism palette
CHROMODYNAMIC_STOPS: tuple[str, ...] = (
    "#ff007f",  # Hyper Magenta
    "#ff4d6d",  # Laser Coral
    "#ff9e00",  # Solar Neon Orange
    "#ffe600",  # Volt Gold
    "#00ff9d",  # Cyber Mint
    "#00f0ff",  # Electric Cyan
    "#3b82f6",  # Plasma Blue
    "#9d4edd",  # Ultraviolet
    "#ff00e5",  # Neon Fuchsia
)


def sample_chromodynamic_color(phase: float, alpha: int = 255, *, theme: str = "dark") -> QColor:
    """Smoothly interpolates a vivid neon color along dark or light prism stops."""
    stops = LIGHT_IRIDESCENT_STOPS if isinstance(theme, str) and theme.strip().lower() == "light" else CHROMODYNAMIC_STOPS
    n = len(stops)
    pos = (float(phase) % 1.0) * n
    idx = int(pos) % n
    frac = pos - int(pos)
    c1 = QColor(stops[idx])
    c2 = QColor(stops[(idx + 1) % n])
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * frac),
        int(c1.green() + (c2.green() - c1.green()) * frac),
        int(c1.blue() + (c2.blue() - c1.blue()) * frac),
        max(0, min(255, int(alpha))),
    )


@dataclass
class BackdropRipple:
    """State of a single expanding multi-ring neon click ripple."""

    origin: QPointF
    progress: float = 0.02
    hue_offset: float = 0.0
    max_radius: float = 195.0


class ChromodynamicBackdropRipplePainter:
    """Paints an animated colorful backdrop, mouse-hover dynamic gradient, and click ripples."""

    MAX_RIPPLES: int = 6

    def __init__(self, theme_mode: str = "dark") -> None:
        self._phase: float = 0.0
        self._cursor_pos: Optional[QPointF] = None
        self._hover_intensity: float = 0.0
        self._ripples: list[BackdropRipple] = []
        self._theme_mode: str = "light" if str(theme_mode).strip().lower() == "light" else "dark"

    @property
    def theme_mode(self) -> str:
        return self._theme_mode

    @theme_mode.setter
    def theme_mode(self, value: str) -> None:
        self._theme_mode = "light" if str(value).strip().lower() == "light" else "dark"

    @property
    def phase(self) -> float:
        return self._phase

    @phase.setter
    def phase(self, value: float) -> None:
        self._phase = float(value) % 1.0

    @property
    def cursor_pos(self) -> Optional[QPointF]:
        return self._cursor_pos

    @property
    def hover_intensity(self) -> float:
        return self._hover_intensity

    @property
    def active_ripples(self) -> list[BackdropRipple]:
        return list(self._ripples)

    def set_cursor_pos(self, pos: Optional[QPointF]) -> None:
        """Updates the live cursor position in pop-up coordinates for dynamic hover gradients."""
        if pos is None:
            self._cursor_pos = None
            return
        self._cursor_pos = QPointF(pos)
        self._hover_intensity = max(0.45, min(1.0, self._hover_intensity + 0.22))

    def clear_cursor(self) -> None:
        """Marks pointer leave so the hover spotlight smoothly decays."""
        self._cursor_pos = None

    def spawn_ripple(self, origin: QPointF, *, max_radius: float = 195.0) -> BackdropRipple:
        """Spawns an expanding multi-ring chromatic neon click ripple at *origin*."""
        ripple = BackdropRipple(
            origin=QPointF(origin),
            progress=0.02,
            hue_offset=(self._phase + len(self._ripples) * 0.19) % 1.0,
            max_radius=max(60.0, float(max_radius)),
        )
        self._ripples.append(ripple)
        if len(self._ripples) > self.MAX_RIPPLES:
            self._ripples = self._ripples[-self.MAX_RIPPLES :]
        return ripple

    def sync_phase(self, phase: float, *, ripple_step: float = 0.068) -> None:
        """Synchronizes to an external animation clock tick and steps active ripples."""
        self._phase = float(phase) % 1.0
        self._step_dynamics(ripple_step=ripple_step)

    def advance(self, phase_delta: float = 0.02, *, ripple_step: float = 0.068) -> None:
        """Deterministically advances backdrop phase, hover envelope, and ripple radii."""
        self._phase = (self._phase + float(phase_delta)) % 1.0
        self._step_dynamics(ripple_step=ripple_step)

    def _step_dynamics(self, *, ripple_step: float) -> None:
        if self._cursor_pos is not None:
            self._hover_intensity = min(1.0, self._hover_intensity + 0.16)
        else:
            self._hover_intensity = max(0.0, self._hover_intensity - 0.12)

        step = max(0.01, float(ripple_step))
        alive: list[BackdropRipple] = []
        for r in self._ripples:
            nxt = r.progress + step
            if nxt < 1.0:
                r.progress = nxt
                alive.append(r)
        self._ripples = alive

    def paint_underlay(self, painter: QPainter, rect: QRect | QRectF) -> None:
        """Paints the colorful animated aurora background + mouse-hover dynamic gradient."""
        r = QRectF(rect)
        w, h = r.width(), r.height()
        if w <= 1.0 or h <= 1.0:
            return

        phase = self._phase
        tm = self._theme_mode
        is_light = tm == "light"
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. Base gradient (deep cyber-aurora dark vs. frosted Prism Glass light)
        base = QLinearGradient(r.topLeft(), r.bottomRight())
        if is_light:
            base.setColorAt(0.0, QColor("#EEF2F8"))
            base.setColorAt(0.52, QColor("#F8FAFC"))
            base.setColorAt(1.0, QColor("#E4EAF4"))
        else:
            c_top = sample_chromodynamic_color(phase + 0.58, 255, theme=tm)
            c_mid = sample_chromodynamic_color(phase + 0.82, 255, theme=tm)
            c_bot = sample_chromodynamic_color(phase + 0.14, 255, theme=tm)
            base.setColorAt(0.0, QColor(max(6, c_top.red() // 11), max(6, c_top.green() // 12), min(42, 18 + c_top.blue() // 9)))
            base.setColorAt(0.52, QColor(max(8, c_mid.red() // 12), max(7, c_mid.green() // 13), min(48, 22 + c_mid.blue() // 9)))
            base.setColorAt(1.0, QColor(max(6, c_bot.red() // 11), max(9, c_bot.green() // 11), min(44, 20 + c_bot.blue() // 9)))
        painter.fillRect(r, QBrush(base))

        # 2. Three orbiting colorful aurora nebula clouds
        diag = max(w, h)
        a_scale = 0.42 if is_light else 1.0
        orb_a = QPointF(
            r.left() + w * (0.18 + 0.14 * math.cos(phase * math.tau)),
            r.top() + h * (0.20 + 0.12 * math.sin(phase * math.tau)),
        )
        g_a = QRadialGradient(orb_a, diag * 0.62)
        g_a.setColorAt(0.0, sample_chromodynamic_color(phase, int(64 * a_scale), theme=tm))
        g_a.setColorAt(0.55, sample_chromodynamic_color(phase + 0.18, int(24 * a_scale), theme=tm))
        g_a.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(r, QBrush(g_a))

        orb_b = QPointF(
            r.left() + w * (0.82 + 0.13 * math.sin(phase * math.tau * 1.0)),
            r.top() + h * (0.78 + 0.13 * math.cos(phase * math.tau * 1.0)),
        )
        g_b = QRadialGradient(orb_b, diag * 0.60)
        g_b.setColorAt(0.0, sample_chromodynamic_color(phase + 0.44, int(62 * a_scale), theme=tm))
        g_b.setColorAt(0.55, sample_chromodynamic_color(phase + 0.62, int(24 * a_scale), theme=tm))
        g_b.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(r, QBrush(g_b))

        orb_c = QPointF(
            r.left() + w * (0.52 + 0.20 * math.sin((phase + 0.25) * math.tau)),
            r.top() + h * (0.46 + 0.16 * math.cos((phase + 0.25) * math.tau)),
        )
        g_c = QRadialGradient(orb_c, diag * 0.48)
        g_c.setColorAt(0.0, sample_chromodynamic_color(phase + 0.72, int(46 * a_scale), theme=tm))
        g_c.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(r, QBrush(g_c))

        # 3. Flowing Bezier rainbow plasma ribbons
        ribbon_specs = (
            (0.18, 0.26, 0.00, 18.0, int(34 * a_scale)),
            (0.52, 0.46, 0.34, 22.0, int(28 * a_scale)),
            (0.84, 0.76, 0.67, 16.0, int(34 * a_scale)),
        )
        for idx, (y0_ratio, y1_ratio, offset, stroke_w, alpha) in enumerate(ribbon_specs):
            wave_a = math.sin((phase + offset) * math.tau)
            wave_b = math.cos((phase + offset) * math.tau)
            p0 = QPointF(r.left() - w * 0.05, r.top() + h * y0_ratio + wave_a * 20.0)
            c1 = QPointF(r.left() + w * 0.32, r.top() + h * y0_ratio - wave_b * 46.0)
            c2 = QPointF(r.left() + w * 0.68, r.top() + h * y1_ratio + wave_a * 44.0)
            p3 = QPointF(r.left() + w * 1.05, r.top() + h * y1_ratio - wave_b * 20.0)

            path = QPainterPath(p0)
            path.cubicTo(c1, c2, p3)

            outer_grad = QLinearGradient(p0, p3)
            inner_grad = QLinearGradient(p0, p3)
            for s in range(6):
                st = s / 5.0
                hue_p = phase + offset + st * 0.85 + idx * 0.08
                outer_grad.setColorAt(st, sample_chromodynamic_color(hue_p, alpha, theme=tm))
                inner_grad.setColorAt(st, sample_chromodynamic_color(hue_p, min(90, alpha + int(32 * a_scale)), theme=tm))

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QBrush(outer_grad), stroke_w * 1.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
            painter.setPen(QPen(QBrush(inner_grad), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)

        # 4. Diagonal glass specular sheen sweep
        sweep_x = r.left() + (((phase * 1.4) % 1.6) - 0.3) * (w + h)
        sheen = QLinearGradient(sweep_x - 150.0, r.top(), sweep_x + 150.0, r.top() + h * 0.72)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 0))
        sheen.setColorAt(0.5, QColor(255, 255, 255, 58) if is_light else QColor(196, 240, 255, 22))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(r, QBrush(sheen))

        # 5. Mouse-hover dynamic prism backdrop gradient (hue reacts to both cursor XY and clock!)
        if self._cursor_pos is not None and self._hover_intensity > 0.01:
            nx = max(0.0, min(1.0, (self._cursor_pos.x() - r.left()) / max(1.0, w)))
            ny = max(0.0, min(1.0, (self._cursor_pos.y() - r.top()) / max(1.0, h)))
            dynamic_hue = (phase + nx * 0.48 + ny * 0.32) % 1.0

            outer_r = max(185.0, min(w, h) * 0.50)
            spot = QRadialGradient(self._cursor_pos, outer_r)
            s_scale = 0.45 if is_light else 1.0
            spot.setColorAt(0.0, sample_chromodynamic_color(dynamic_hue, int(92 * self._hover_intensity * s_scale), theme=tm))
            spot.setColorAt(0.38, sample_chromodynamic_color(dynamic_hue + 0.24, int(52 * self._hover_intensity * s_scale), theme=tm))
            spot.setColorAt(0.72, sample_chromodynamic_color(dynamic_hue + 0.52, int(22 * self._hover_intensity * s_scale), theme=tm))
            spot.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(r, QBrush(spot))

            # Crisp bright inner hover core
            core_r = max(65.0, outer_r * 0.34)
            core = QRadialGradient(self._cursor_pos, core_r)
            core.setColorAt(0.0, QColor(255, 255, 255, int(34 * self._hover_intensity)))
            core.setColorAt(0.5, sample_chromodynamic_color(dynamic_hue + 0.12, int(44 * self._hover_intensity * s_scale), theme=tm))
            core.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(r, QBrush(core))

        painter.restore()

    def paint_ripples(self, painter: QPainter, rect: QRect | QRectF) -> None:
        """Paints expanding multi-ring chromatic click ripples (safe for top mouse-transparent overlay)."""
        if not self._ripples:
            return
        r = QRectF(rect)
        if r.width() <= 1.0 or r.height() <= 1.0:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()
        clip.addRoundedRect(r.adjusted(2.0, 2.0, -2.0, -2.0), 10.0, 10.0)
        painter.setClipPath(clip)

        for ripple in self._ripples:
            p = max(0.0, min(1.0, ripple.progress))
            envelope = (1.0 - p) ** 1.35
            alpha_main = max(0, min(255, int(210 * envelope)))
            if alpha_main <= 1:
                continue

            radius_outer = 10.0 + p * ripple.max_radius
            col_outer = sample_chromodynamic_color(ripple.hue_offset + p * 0.55, alpha_main, theme=self._theme_mode)
            col_inner = sample_chromodynamic_color(ripple.hue_offset + 0.36 + p * 0.55, int(alpha_main * 0.82), theme=self._theme_mode)

            # Soft iridescent radial wave wash between inner and outer rings
            wave_grad = QRadialGradient(ripple.origin, max(12.0, radius_outer))
            wave_grad.setColorAt(0.0, QColor(0, 0, 0, 0))
            wave_grad.setColorAt(0.62, QColor(col_inner.red(), col_inner.green(), col_inner.blue(), int(alpha_main * 0.12)))
            wave_grad.setColorAt(0.92, QColor(col_outer.red(), col_outer.green(), col_outer.blue(), int(alpha_main * 0.24)))
            wave_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(wave_grad))
            painter.drawEllipse(ripple.origin, radius_outer, radius_outer)

            # Outer neon shockwave ring + soft outer bloom
            bloom_col = QColor(col_outer.red(), col_outer.green(), col_outer.blue(), int(alpha_main * 0.36))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(bloom_col, 5.2))
            painter.drawEllipse(ripple.origin, radius_outer, radius_outer)

            painter.setPen(QPen(col_outer, 2.2))
            painter.drawEllipse(ripple.origin, radius_outer, radius_outer)

            # Secondary harmonic trailing ring
            if p > 0.08:
                radius_inner = max(6.0, radius_outer * 0.64)
                painter.setPen(QPen(col_inner, 1.5))
                painter.drawEllipse(ripple.origin, radius_inner, radius_inner)

            # Initial white-hot prism spark at click origin
            if p < 0.38:
                spark_t = 1.0 - (p / 0.38)
                spark_r = 6.0 + 22.0 * (1.0 - spark_t)
                spark = QRadialGradient(ripple.origin, spark_r)
                spark.setColorAt(0.0, QColor(255, 255, 255, int(215 * spark_t)))
                spark.setColorAt(0.5, sample_chromodynamic_color(ripple.hue_offset + 0.18, int(145 * spark_t), theme=self._theme_mode))
                spark.setColorAt(1.0, QColor(255, 255, 255, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(spark))
                painter.drawEllipse(ripple.origin, spark_r, spark_r)

        painter.restore()

