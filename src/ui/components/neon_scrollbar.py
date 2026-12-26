"""Unified animated iridescent Cyber Neon scrollbar and window FX helpers."""

from __future__ import annotations

from dataclasses import replace as _dc_replace
from typing import Optional, Tuple

from PySide6.QtCore import (
    Property,
    QEvent,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QScrollBar,
    QStyle,
    QStyleOptionSlider,
    QWidget,
)

from src.core.iridescent_fx import (
    VisualEffectsConfig,
    build_iridescent_gradient_stops,
    compute_specular_position,
    get_fx_multipliers,
    is_offscreen_platform_env,
    sanitize_visual_effects_config,
)

_GLOBAL_IRIDESCENT_FX_ENABLED: bool = True
_GLOBAL_VISUAL_EFFECTS_CONFIG: VisualEffectsConfig = VisualEffectsConfig()


def get_global_visual_effects_config() -> VisualEffectsConfig:
    """Returns the active process-wide VisualEffectsConfig snapshot."""
    return _GLOBAL_VISUAL_EFFECTS_CONFIG


def set_global_visual_effects_config(config: VisualEffectsConfig) -> VisualEffectsConfig:
    """Updates the active process-wide VisualEffectsConfig and legacy FX flag."""
    global _GLOBAL_VISUAL_EFFECTS_CONFIG, _GLOBAL_IRIDESCENT_FX_ENABLED
    sanitized = sanitize_visual_effects_config(config)
    _GLOBAL_VISUAL_EFFECTS_CONFIG = sanitized
    _GLOBAL_IRIDESCENT_FX_ENABLED = bool(
        sanitized.iridescent_caret_enabled or sanitized.iridescent_scrollbars_enabled
    )
    return sanitized


def is_global_iridescent_fx_enabled() -> bool:
    """Returns the global preference flag for animated iridescent caret & scrollbars."""
    return _GLOBAL_IRIDESCENT_FX_ENABLED


def set_global_iridescent_fx_enabled(enabled: bool) -> None:
    """Updates the global preference flag for animated iridescent caret & scrollbars."""
    global _GLOBAL_IRIDESCENT_FX_ENABLED, _GLOBAL_VISUAL_EFFECTS_CONFIG
    flag = bool(enabled)
    _GLOBAL_IRIDESCENT_FX_ENABLED = flag
    _GLOBAL_VISUAL_EFFECTS_CONFIG = sanitize_visual_effects_config(
        _dc_replace(
            _GLOBAL_VISUAL_EFFECTS_CONFIG,
            iridescent_caret_enabled=flag,
            typing_sparks_enabled=flag,
            iridescent_scrollbars_enabled=flag,
        )
    )


def _is_offscreen_qt() -> bool:
    """Returns True when running under the headless Qt offscreen platform."""
    if is_offscreen_platform_env():
        return True
    app = QApplication.instance()
    return app is not None and app.platformName().strip().lower() == "offscreen"


class _ShimmerStateAdapter:
    """Lightweight compatibility adapter exposing QVariantAnimation-like state() over _anim_timer."""

    def __init__(self, timer: QTimer) -> None:
        self._timer = timer

    def state(self) -> QVariantAnimation.State:
        return QVariantAnimation.Running if self._timer.isActive() else QVariantAnimation.Stopped

    def stop(self) -> None:
        self._timer.stop()


class IridescentScrollBar(QScrollBar):
    """QScrollBar with flowing iridescent prism fill, outer glow, and gliding specular sheen."""

    IDLE_THICKNESS = 6.0
    HOVER_THICKNESS = 8.0
    PRESS_THICKNESS = 9.0
    TRACK_EXTENT = 10
    IDLE_INTERVAL_MS = 45
    ACTIVE_INTERVAL_MS = 25
    IDLE_TIMEOUT_MS = 650

    def __init__(
        self,
        orientation: Qt.Orientation = Qt.Vertical,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover, True)

        self._phase: float = 0.0
        self._hover_strength: float = 0.0
        self._pressed_strength: float = 0.0
        self._hovered: bool = False
        self._pressed: bool = False
        self._scrolling: bool = False
        self._fx_config: VisualEffectsConfig = get_global_visual_effects_config()
        self._fx_multipliers: dict[str, float] = get_fx_multipliers(self._fx_config)
        self._iridescent_enabled: bool = bool(self._fx_config.iridescent_scrollbars_enabled)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(self.IDLE_INTERVAL_MS)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self._shimmer_anim = _ShimmerStateAdapter(self._anim_timer)

        self._scroll_idle_timer = QTimer(self)
        self._scroll_idle_timer.setSingleShot(True)
        self._scroll_idle_timer.setInterval(self.IDLE_TIMEOUT_MS)
        self._scroll_idle_timer.timeout.connect(self._on_scroll_idle)

        self.valueChanged.connect(self._on_value_changed)
        self.rangeChanged.connect(self._on_range_changed)

    def getHoverProgress(self) -> float:
        return self._hover_strength

    def setHoverProgress(self, value: float) -> None:
        val = max(0.0, min(1.0, float(value)))
        if abs(self._hover_strength - val) > 1e-4:
            self._hover_strength = val
            self.update()

    hoverProgress = Property(float, getHoverProgress, setHoverProgress)

    def is_iridescent_enabled(self) -> bool:
        """Returns whether iridescent rendering and animation are enabled on this scrollbar."""
        return self._iridescent_enabled

    def set_iridescent_enabled(self, enabled: bool) -> None:
        """Enables or disables iridescent gradient/sheen animation cleanly."""
        self._iridescent_enabled = bool(enabled)
        if not self._iridescent_enabled:
            self._anim_timer.stop()
        else:
            self._sync_anim_timer()
        self.update()

    def apply_visual_effects(self, config: VisualEffectsConfig) -> None:
        """Applies granular VisualEffectsConfig (toggle, intensity, speed) to this scrollbar."""
        sanitized = sanitize_visual_effects_config(config)
        self._fx_config = sanitized
        self._fx_multipliers = get_fx_multipliers(sanitized)
        self.set_iridescent_enabled(bool(sanitized.iridescent_scrollbars_enabled))

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        if self.orientation() == Qt.Vertical:
            return QSize(self.TRACK_EXTENT, max(24, base.height()))
        return QSize(max(24, base.width()), self.TRACK_EXTENT)

    def _window_is_active_visible(self) -> bool:
        win = self.window()
        if win is None:
            return True
        return win.isVisible() and not win.isMinimized()

    def _sync_anim_timer(self) -> None:
        want_run = (
            self._iridescent_enabled
            and self.isVisible()
            and (self.maximum() > self.minimum())
            and self._window_is_active_visible()
            and not _is_offscreen_qt()
        )
        if want_run:
            interval = (
                self.ACTIVE_INTERVAL_MS
                if (self._hovered or self._pressed or self._scrolling)
                else self.IDLE_INTERVAL_MS
            )
            if self._anim_timer.interval() != interval:
                self._anim_timer.setInterval(interval)
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            if self._anim_timer.isActive():
                self._anim_timer.stop()

    def _on_anim_tick(self) -> None:
        if not (
            self._iridescent_enabled
            and self.isVisible()
            and (self.maximum() > self.minimum())
            and self._window_is_active_visible()
            and not _is_offscreen_qt()
        ):
            self._anim_timer.stop()
            return

        target_hover = 1.0 if self._hovered else 0.0
        target_press = 1.0 if self._pressed else 0.0
        self._hover_strength += (target_hover - self._hover_strength) * 0.28
        self._pressed_strength += (target_press - self._pressed_strength) * 0.35
        if abs(target_hover - self._hover_strength) < 0.005:
            self._hover_strength = target_hover
        if abs(target_press - self._pressed_strength) < 0.005:
            self._pressed_strength = target_press

        step = 0.012 if (self._hovered or self._pressed or self._scrolling) else 0.007
        step *= self._fx_multipliers.get("phase_speed_scale", 1.0)
        self._phase = (self._phase + step) % 1.0
        self.update()

    def _on_range_changed(self, _min: int, _max: int) -> None:
        self._sync_anim_timer()

    def _on_value_changed(self, _value: int) -> None:
        if not self.isVisible():
            return
        self._scrolling = True
        self._scroll_idle_timer.start()
        self._sync_anim_timer()

    def _on_scroll_idle(self) -> None:
        self._scrolling = False
        self._sync_anim_timer()
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_anim_timer()

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self._sync_anim_timer()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._sync_anim_timer()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self._sync_anim_timer()
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = False
            self._hovered = self.rect().contains(event.pos())
            self._sync_anim_timer()
            self.update()
        super().mouseReleaseEvent(event)

    def hideEvent(self, event) -> None:
        self.stop_animations()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self.stop_animations()
        super().closeEvent(event)

    def stop_animations(self) -> None:
        """Stops all animation and idle timers immediately so hidden/idle CPU stays near 0%."""
        self._hovered = False
        self._pressed = False
        self._scrolling = False
        self._hover_strength = 0.0
        self._pressed_strength = 0.0
        self._scroll_idle_timer.stop()
        self._anim_timer.stop()

    def _build_axis_gradient(self, target: QRectF, alpha: int) -> QLinearGradient:
        if self.orientation() == Qt.Vertical:
            grad = QLinearGradient(target.topLeft(), target.bottomLeft())
        else:
            grad = QLinearGradient(target.topLeft(), target.topRight())
        a = max(0, min(255, int(alpha)))
        theme_mode = self._fx_config.theme_mode if hasattr(self, "_fx_config") else "dark"
        for pos, (r, g, b) in build_iridescent_gradient_stops(
            self._phase, stop_count=5, theme=theme_mode
        ):
            grad.setColorAt(pos, QColor(r, g, b, a))
        return grad

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        is_light = getattr(self, "_fx_config", None) is not None and self._fx_config.theme_mode == "light"
        rect = QRectF(self.rect())
        track_radius = min(rect.width(), rect.height()) / 2.0
        track_path = QPainterPath()
        track_path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), track_radius, track_radius)
        if is_light:
            track_alpha = int(56 + 32 * max(self._hover_strength, self._pressed_strength))
            painter.fillPath(track_path, QColor(148, 163, 184, track_alpha))
        else:
            track_alpha = int(115 + 45 * max(self._hover_strength, self._pressed_strength))
            painter.fillPath(track_path, QColor(12, 18, 32, track_alpha))

        if self.minimum() >= self.maximum():
            painter.end()
            return

        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        handle_rect = self.style().subControlRect(
            QStyle.CC_ScrollBar, opt, QStyle.SC_ScrollBarSlider, self
        )
        if not handle_rect.isValid() or handle_rect.isEmpty():
            painter.end()
            return

        thickness = (
            self.IDLE_THICKNESS
            + (self.HOVER_THICKNESS - self.IDLE_THICKNESS) * self._hover_strength
            + (self.PRESS_THICKNESS - self.HOVER_THICKNESS) * self._pressed_strength
        )

        if self.orientation() == Qt.Vertical:
            w = min(float(rect.width()) - 2.0, thickness)
            x = rect.center().x() - w / 2.0
            thumb = QRectF(
                x,
                float(handle_rect.top()) + 1.0,
                max(2.0, w),
                max(14.0, float(handle_rect.height()) - 2.0),
            )
        else:
            h = min(float(rect.height()) - 2.0, thickness)
            y = rect.center().y() - h / 2.0
            thumb = QRectF(
                float(handle_rect.left()) + 1.0,
                y,
                max(14.0, float(handle_rect.width()) - 2.0),
                max(2.0, h),
            )

        radius = min(thumb.width(), thumb.height()) / 2.0
        thumb_path = QPainterPath()
        thumb_path.addRoundedRect(thumb, radius, radius)

        if self._iridescent_enabled:
            alpha_scale = self._fx_multipliers.get("alpha_scale", 1.0)
            halo_scale = self._fx_multipliers.get("halo_scale", 1.0)

            # 1. Outer Neon Glow
            glow_alpha = min(
                255,
                max(
                    0,
                    int(
                        round(
                            (38 + 55 * self._hover_strength + 45 * self._pressed_strength)
                            * alpha_scale
                        )
                    ),
                ),
            )
            pad = 1.5 * halo_scale
            glow_rect = thumb.adjusted(-pad, -pad, pad, pad)
            glow_path = QPainterPath()
            glow_path.addRoundedRect(glow_rect, radius + pad, radius + pad)
            painter.fillPath(glow_path, self._build_axis_gradient(glow_rect, glow_alpha))

            # 2. Flowing Iridescent Gradient Fill
            fill_alpha = min(255, int(175 + 55 * self._hover_strength + 25 * self._pressed_strength))
            painter.fillPath(thumb_path, self._build_axis_gradient(thumb, fill_alpha))

            # 3. Gliding Specular Sheen clipped to thumb pill
            painter.save()
            painter.setClipPath(thumb_path)
            spec_pos = compute_specular_position(self._phase)
            sheen_alpha = min(
                255,
                max(
                    0,
                    int(
                        round(
                            (120 + 75 * max(self._hover_strength, self._pressed_strength))
                            * alpha_scale
                        )
                    ),
                ),
            )
            if self.orientation() == Qt.Vertical:
                sheen_grad = QLinearGradient(thumb.topLeft(), thumb.bottomLeft())
            else:
                sheen_grad = QLinearGradient(thumb.topLeft(), thumb.topRight())
            band = 0.16
            low = max(0.0, spec_pos - band)
            high = min(1.0, spec_pos + band)
            sheen_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
            if low > 0.0:
                sheen_grad.setColorAt(low, QColor(255, 255, 255, 0))
            sheen_grad.setColorAt(spec_pos, QColor(255, 255, 255, sheen_alpha))
            if high < 1.0:
                sheen_grad.setColorAt(high, QColor(255, 255, 255, 0))
            sheen_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(thumb, sheen_grad)
            painter.restore()

            # 4. Crisp 1 px translucent highlight rim
            rim_alpha = min(
                255,
                max(
                    0,
                    int(
                        round(
                            (75 + 85 * max(self._hover_strength, self._pressed_strength))
                            * alpha_scale
                        )
                    ),
                ),
            )
            painter.setPen(QPen(QColor(255, 255, 255, rim_alpha), 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(thumb_path)
        else:
            # Static clean handle when iridescent FX are disabled
            if self.orientation() == Qt.Vertical:
                static_grad = QLinearGradient(thumb.topLeft(), thumb.bottomLeft())
            else:
                static_grad = QLinearGradient(thumb.topLeft(), thumb.topRight())
            if is_light:
                boost = int(32 * max(self._hover_strength, self._pressed_strength))
                static_grad.setColorAt(0.0, QColor(max(0, 203 - boost), max(0, 213 - boost), max(0, 225 - boost), 230))
                static_grad.setColorAt(1.0, QColor(max(0, 148 - boost), max(0, 163 - boost), max(0, 184 - boost), 240))
                painter.fillPath(thumb_path, static_grad)
                painter.setPen(QPen(QColor(100, 116, 139, 115), 1.0))
            else:
                boost = int(35 * max(self._hover_strength, self._pressed_strength))
                static_grad.setColorAt(0.0, QColor(71 + boost, 85 + boost, 105 + boost, 210))
                static_grad.setColorAt(1.0, QColor(100 + boost, 116 + boost, 139 + boost, 225))
                painter.fillPath(thumb_path, static_grad)
                painter.setPen(QPen(QColor(148, 163, 184, 90), 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(thumb_path)

        painter.end()


# Compatibility alias for existing imports and tests
NeonAnimatedScrollBar = IridescentScrollBar


def install_iridescent_scrollbars(
    area: QAbstractScrollArea,
    *,
    horizontal_policy: Qt.ScrollBarPolicy = Qt.ScrollBarAsNeeded,
    vertical_policy: Qt.ScrollBarPolicy = Qt.ScrollBarAsNeeded,
    enabled: Optional[bool] = None,
) -> Tuple[IridescentScrollBar, IridescentScrollBar]:
    """Installs IridescentScrollBar on both vertical and horizontal bars of a scroll area."""
    cfg = get_global_visual_effects_config()
    if enabled is not None:
        cfg = sanitize_visual_effects_config(
            _dc_replace(cfg, iridescent_scrollbars_enabled=bool(enabled))
        )
    vbar = IridescentScrollBar(Qt.Vertical, area)
    hbar = IridescentScrollBar(Qt.Horizontal, area)
    vbar.apply_visual_effects(cfg)
    hbar.apply_visual_effects(cfg)
    area.setVerticalScrollBar(vbar)
    area.setHorizontalScrollBar(hbar)
    area.setVerticalScrollBarPolicy(vertical_policy)
    area.setHorizontalScrollBarPolicy(horizontal_policy)
    return vbar, hbar


# Compatibility alias
install_neon_scrollbars = install_iridescent_scrollbars


def apply_visual_effects_to_window(
    window: QWidget,
    config: VisualEffectsConfig,
    *,
    apply_theme: bool = True,
) -> None:
    """Propagates VisualEffectsConfig live across scrollbars, editors, aurora bars, backdrop, tabs, glows, and dialogs."""
    if window is None:
        return
    sanitized = sanitize_visual_effects_config(config)

    for sb in window.findChildren(IridescentScrollBar):
        sb.apply_visual_effects(sanitized)

    from src.ui.components.editor import TechPadEditor

    for editor in window.findChildren(TechPadEditor):
        editor.apply_visual_effects(sanitized)

    from src.ui.components.glow_effect import AuroraAccentBar

    seen_bars: set[int] = set()
    for bar in window.findChildren(AuroraAccentBar):
        seen_bars.add(id(bar))
        bar.apply_visual_effects(sanitized)
    for bar_attr in ("_toolbar_aurora_bar", "_statusbar_aurora_bar"):
        bar = getattr(window, bar_attr, None)
        if bar is not None and id(bar) not in seen_bars and hasattr(bar, "apply_visual_effects"):
            seen_bars.add(id(bar))
            bar.apply_visual_effects(sanitized)

    for backdrop_attr in ("glass_backdrop", "_glass_backdrop"):
        backdrop = getattr(window, backdrop_attr, None)
        if backdrop is not None and hasattr(backdrop, "apply_visual_effects"):
            backdrop.apply_visual_effects(sanitized)

    from src.ui.components.tab_widget import TechPadTabBar

    for tab_bar in window.findChildren(TechPadTabBar):
        tab_bar.apply_visual_effects(sanitized)

    seen_anims: set[int] = set()
    for widget in window.findChildren(QWidget):
        for anim_attr in ("_glow_animator", "_input_glow_animator"):
            anim = getattr(widget, anim_attr, None)
            if anim is not None and id(anim) not in seen_anims and hasattr(anim, "apply_visual_effects"):
                seen_anims.add(id(anim))
                anim.apply_visual_effects(sanitized)

    from src.ui.dialogs.resize_image_dialog import ResizeImageDialog, TextAnnotationDialog

    seen_themed: set[int] = set()
    for dlg_cls in (ResizeImageDialog, TextAnnotationDialog):
        for dlg in window.findChildren(dlg_cls):
            seen_themed.add(id(dlg))
            dlg.apply_visual_effects(sanitized)

    if apply_theme:
        theme_mode = sanitized.theme_mode
        for widget in window.findChildren(QWidget):
            wid = id(widget)
            if wid in seen_themed:
                continue
            if isinstance(widget, (IridescentScrollBar, TechPadEditor, AuroraAccentBar, TechPadTabBar)):
                continue
            apply_fn = getattr(widget, "apply_theme", None)
            if callable(apply_fn):
                seen_themed.add(wid)
                try:
                    apply_fn(theme_mode)
                except Exception:
                    pass
            popup_chrome = getattr(widget, "_cyber_popup_chrome", None)
            if popup_chrome is not None and hasattr(popup_chrome, "apply_theme"):
                try:
                    popup_chrome.apply_theme(theme_mode)
                except Exception:
                    pass


def apply_iridescent_fx_to_window(window: QWidget, enabled: bool) -> None:
    """Propagates iridescent FX preference to every IridescentScrollBar and TechPadEditor in window."""
    if window is None:
        return
    fx_enabled = bool(enabled)
    for sb in window.findChildren(IridescentScrollBar):
        sb.set_iridescent_enabled(fx_enabled)
    from src.ui.components.editor import TechPadEditor

    for editor in window.findChildren(TechPadEditor):
        editor.set_iridescent_caret_enabled(fx_enabled and not _is_offscreen_qt())


def stop_iridescent_fx_in_window(window: QWidget) -> None:
    """Immediately stops all iridescent scrollbar, caret, and line-number gutter timers inside window."""
    if window is None:
        return
    for sb in window.findChildren(IridescentScrollBar):
        sb.stop_animations()
    from src.ui.components.editor import TechPadEditor

    for editor in window.findChildren(TechPadEditor):
        editor.stop_caret_animation()
        gutter = getattr(editor, "_line_number_gutter", None)
        if gutter is not None and hasattr(gutter, "stop_animation"):
            gutter.stop_animation()
