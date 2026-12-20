"""Reusable semi-transparent animated Cyber Neon glass QMenu with matching submenus."""

from __future__ import annotations

import time
from typing import Optional, Tuple

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QComboBox, QFrame, QMenu, QWidget

from src.core.glass_menu_fx import (
    DARK_GLASS_MENU_STOPS,
    compute_glass_menu_orbs,
    compute_glass_menu_rim_angle,
)
from src.core.iridescent_fx import is_offscreen_platform_env

_GLOBAL_GLASS_MENU_ENABLED: bool = True


def set_global_glass_menu_enabled(enabled: bool) -> None:
    """Set application-wide preference for animated glass context menus."""
    global _GLOBAL_GLASS_MENU_ENABLED
    _GLOBAL_GLASS_MENU_ENABLED = bool(enabled)


def is_global_glass_menu_enabled() -> bool:
    """Return True when animated translucent glass context menus are enabled."""
    return _GLOBAL_GLASS_MENU_ENABLED


_GLASS_MENU_QSS = """
QMenu {
    background: transparent;
    border: none;
    padding: 8px 6px;
    color: #F1F5F9;
    font-size: 9.5pt;
}
QMenu::item {
    background: transparent;
    color: #F1F5F9;
    padding: 6px 22px 6px 12px;
    border-radius: 6px;
    border: 1px solid transparent;
    margin: 1px 2px;
}
QMenu::item:selected {
    background-color: rgba(56, 249, 255, 0.16);
    border: 1px solid rgba(168, 85, 247, 0.55);
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #64748B;
}
QMenu::separator {
    height: 1px;
    background: rgba(148, 163, 184, 0.24);
    margin: 5px 10px;
}
"""

_GLASS_COMBO_POPUP_QSS = """
QFrame#glassComboPopup {
    background: transparent;
    border: none;
    padding: 4px;
}
"""

_GLASS_COMBO_VIEW_QSS = """
QListView, QAbstractItemView {
    background: transparent;
    background-color: transparent;
    border: none;
    outline: none;
    color: #F1F5F9;
    padding: 3px;
    selection-background-color: rgba(56, 249, 255, 0.16);
    selection-color: #FFFFFF;
}
QListView::item, QAbstractItemView::item {
    background: transparent;
    color: #F1F5F9;
    padding: 5px 10px;
    border-radius: 5px;
    border: 1px solid transparent;
    margin: 1px 2px;
}
QListView::item:hover, QAbstractItemView::item:hover,
QListView::item:selected, QAbstractItemView::item:selected {
    background-color: rgba(56, 249, 255, 0.16);
    border: 1px solid rgba(168, 85, 247, 0.55);
    color: #FFFFFF;
}
"""


def paint_iridescent_glass_surface(
    painter: QPainter,
    widget_rect: QRectF,
    *,
    phase: float,
    animated: bool,
    palette: Tuple[str, ...] = DARK_GLASS_MENU_STOPS,
    radius: float = 12.0,
    inset: float = 2.0,
    theme_mode: Optional[str] = None,
) -> None:
    """Paint frosted dark- or light-glass fill, optional aurora orbs/sheen, and prism rim."""
    from src.core.iridescent_fx import LIGHT_IRIDESCENT_STOPS

    if theme_mode is None:
        try:
            from src.ui.components.neon_scrollbar import get_global_visual_effects_config

            theme_mode = get_global_visual_effects_config().theme_mode
        except Exception:
            theme_mode = "dark"
    is_light = str(theme_mode).strip().lower() == "light"
    active_palette = LIGHT_IRIDESCENT_STOPS if is_light else palette

    rect = widget_rect.adjusted(inset, inset, -inset, -inset)
    if rect.width() <= 4.0 or rect.height() <= 4.0:
        return

    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    clip_path = QPainterPath()
    clip_path.addRoundedRect(rect, radius, radius)

    painter.save()
    painter.setClipPath(clip_path)

    # Base frosted glass fill
    painter.fillRect(rect, QColor(248, 250, 252, 238) if is_light else QColor(13, 18, 32, 218))

    if animated:
        max_dim = max(rect.width(), rect.height())
        alpha_factor = 0.36 if is_light else 1.0
        for orb in compute_glass_menu_orbs(phase, palette=active_palette):
            cx = rect.left() + orb.cx_norm * rect.width()
            cy = rect.top() + orb.cy_norm * rect.height()
            orb_radius = max(24.0, orb.radius_norm * max_dim)
            grad = QRadialGradient(QPointF(cx, cy), orb_radius)
            r, g, b = orb.rgb
            alpha_int = max(0, min(255, int(round(orb.alpha * 255.0 * alpha_factor))))
            grad.setColorAt(0.0, QColor(r, g, b, alpha_int))
            grad.setColorAt(0.6, QColor(r, g, b, int(alpha_int * 0.35)))
            grad.setColorAt(1.0, QColor(r, g, b, 0))
            painter.fillRect(rect, grad)

        sheen = QLinearGradient(
            rect.topLeft(),
            QPointF(rect.left(), rect.top() + min(42.0, rect.height() * 0.35)),
        )
        sheen.setColorAt(0.0, QColor(255, 255, 255, 65 if is_light else 18))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(rect, sheen)

    painter.restore()

    # Perimeter neon / prism rim
    if animated:
        rim_grad = QConicalGradient(
            rect.center(),
            compute_glass_menu_rim_angle(phase),
        )
        stop_count = max(2, len(active_palette))
        for idx, hex_col in enumerate(active_palette):
            c = QColor(hex_col)
            c.setAlpha(165 if is_light else 185)
            rim_grad.setColorAt(idx / (stop_count - 1), c)
        painter.setPen(QPen(rim_grad, 1.4))
    else:
        static_rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if is_light:
            static_rim.setColorAt(0.0, QColor(2, 132, 199, 140))
            static_rim.setColorAt(1.0, QColor(124, 58, 237, 140))
        else:
            static_rim.setColorAt(0.0, QColor(56, 189, 248, 130))
            static_rim.setColorAt(1.0, QColor(168, 85, 247, 130))
        painter.setPen(QPen(static_rim, 1.2))

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)


class IridescentGlassMenu(QMenu):
    """Translucent frosted Cyber Neon QMenu with animated aurora orbs and neon rim."""

    def __init__(
        self,
        title: str = "",
        parent: Optional[QWidget] = None,
        *,
        animated: Optional[bool] = None,
        fx_speed_scale: float = 1.0,
        palette: Tuple[str, ...] = DARK_GLASS_MENU_STOPS,
    ) -> None:
        super().__init__(title, parent)
        self._animated_override: Optional[bool] = None if animated is None else bool(animated)
        self._animated: bool = (
            is_global_glass_menu_enabled() if animated is None else bool(animated)
        )
        self._fx_speed_scale: float = max(0.1, float(fx_speed_scale))
        self._palette: Tuple[str, ...] = tuple(palette) if palette else DARK_GLASS_MENU_STOPS
        self._phase: float = 0.0
        self._last_tick: float = 0.0

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config
        from src.ui.styles.theme_qss import build_glass_menu_qss

        self.setStyleSheet(build_glass_menu_qss(get_global_visual_effects_config().theme_mode))

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._on_anim_tick)

    @property
    def animated(self) -> bool:
        return self._animated

    def set_animated(self, enabled: bool) -> None:
        """Enable or disable aurora/rim animation dynamically."""
        self._animated_override = bool(enabled)
        self._apply_animated_state(self._animated_override)

    def sync_global_animated(self) -> None:
        """Refresh animation state from the global setting when no explicit override was set."""
        if self._animated_override is None:
            self._apply_animated_state(is_global_glass_menu_enabled())

    def _apply_animated_state(self, enabled: bool) -> None:
        self._animated = bool(enabled)
        if not self._animated:
            self._anim_timer.stop()
        elif self.isVisible() and not is_offscreen_platform_env() and not self._anim_timer.isActive():
            self._last_tick = time.monotonic()
            self._anim_timer.start()
        self.update()

    def addMenu(self, *args):  # type: ignore[override]
        """Create matching IridescentGlassMenu submenus while preserving QMenu overload API."""
        if len(args) == 1 and isinstance(args[0], QMenu):
            return super().addMenu(args[0])
        if len(args) == 1 and isinstance(args[0], str):
            sub = IridescentGlassMenu(
                args[0],
                self,
                animated=self._animated_override,
                fx_speed_scale=self._fx_speed_scale,
                palette=self._palette,
            )
            super().addMenu(sub)
            return sub
        if len(args) == 2 and isinstance(args[1], str):
            sub = IridescentGlassMenu(
                args[1],
                self,
                animated=self._animated_override,
                fx_speed_scale=self._fx_speed_scale,
                palette=self._palette,
            )
            sub.setIcon(args[0])
            super().addMenu(sub)
            return sub
        return super().addMenu(*args)

    def add_glass_submenu(self, title: str) -> "IridescentGlassMenu":
        """Explicitly create and attach a matching IridescentGlassMenu submenu."""
        return self.addMenu(title)

    def populate_from_standard_menu(self, standard_menu: QMenu) -> None:
        """Transplant actions from createStandardContextMenu() without embedding standard_menu as a child widget."""
        if standard_menu is None:
            return
        for act in list(standard_menu.actions()):
            standard_menu.removeAction(act)
            if act.parent() is standard_menu:
                act.setParent(self)
            self.addAction(act)
        standard_menu.hide()
        standard_menu.deleteLater()

    def _on_anim_tick(self) -> None:
        now = time.monotonic()
        dt = max(0.001, min(0.1, now - self._last_tick)) if self._last_tick else 0.033
        self._last_tick = now
        self._phase += dt * self._fx_speed_scale
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        if self._animated_override is None:
            self._animated = is_global_glass_menu_enabled()
        super().showEvent(event)
        if self._animated and not is_offscreen_platform_env():
            self._last_tick = time.monotonic()
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._anim_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._anim_timer.stop()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        rect = QRectF(self.rect())
        if rect.width() > 8.0 and rect.height() > 8.0:
            painter = QPainter(self)
            paint_iridescent_glass_surface(
                painter,
                rect,
                phase=self._phase,
                animated=self._animated,
                palette=self._palette,
                radius=12.0,
                inset=2.0,
            )
            painter.end()

        super().paintEvent(event)


class GlassComboPopupFilter(QObject):
    """Event filter painting an animated translucent glass backdrop behind QComboBox dropdown popups."""

    def __init__(
        self,
        combo: QComboBox,
        *,
        fx_speed_scale: float = 1.0,
        palette: Tuple[str, ...] = DARK_GLASS_MENU_STOPS,
    ) -> None:
        super().__init__(combo)
        self._combo = combo
        self._fx_speed_scale = max(0.1, float(fx_speed_scale))
        self._palette: Tuple[str, ...] = tuple(palette) if palette else DARK_GLASS_MENU_STOPS
        self._animated: bool = is_global_glass_menu_enabled()
        self._phase: float = 0.0
        self._last_tick: float = 0.0
        self._popup: Optional[QWidget] = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self.attach_popup()

    def attach_popup(self) -> None:
        """Configures QComboBox popup container flags, transparent styling, and paint filter."""
        view = self._combo.view()
        if view is None:
            return
        popup = view.window()
        if popup is None or popup is self._combo.window():
            return

        if isinstance(view, QFrame):
            view.setFrameShape(QFrame.Shape.NoFrame)
        view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if view.viewport() is not None:
            view.viewport().setAutoFillBackground(False)
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config
        from src.ui.styles.theme_qss import build_glass_combo_view_qss

        view.setStyleSheet(build_glass_combo_view_qss(get_global_visual_effects_config().theme_mode))

        popup.setObjectName("glassComboPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        popup.setWindowFlags(
            popup.windowFlags()
            | Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        popup.setStyleSheet(_GLASS_COMBO_POPUP_QSS)

        if self._popup is not popup:
            if self._popup is not None:
                try:
                    self._popup.removeEventFilter(self)
                except RuntimeError:
                    pass
            self._popup = popup
            popup.installEventFilter(self)

    def sync_global_animated(self) -> None:
        self._animated = is_global_glass_menu_enabled()
        if not self._animated:
            self._anim_timer.stop()
        elif self._popup is not None and self._popup.isVisible() and not is_offscreen_platform_env():
            if not self._anim_timer.isActive():
                self._last_tick = time.monotonic()
                self._anim_timer.start()
        if self._popup is not None:
            self._popup.update()

    def _on_anim_tick(self) -> None:
        if self._popup is None or not self._popup.isVisible():
            self._anim_timer.stop()
            return
        now = time.monotonic()
        dt = max(0.001, min(0.1, now - self._last_tick)) if self._last_tick else 0.033
        self._last_tick = now
        self._phase += dt * self._fx_speed_scale
        self._popup.update()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        popup = getattr(self, "_popup", None)
        if popup is not None and watched is popup:
            etype = event.type()
            if etype == QEvent.Type.Show:
                self._animated = is_global_glass_menu_enabled()
                if self._animated and not is_offscreen_platform_env():
                    self._last_tick = time.monotonic()
                    if not self._anim_timer.isActive():
                        self._anim_timer.start()
                else:
                    self._anim_timer.stop()
            elif etype in (QEvent.Type.Hide, QEvent.Type.Close):
                self._anim_timer.stop()
            elif etype == QEvent.Type.Paint:
                rect = QRectF(self._popup.rect())
                if rect.width() > 8.0 and rect.height() > 8.0:
                    painter = QPainter(self._popup)
                    paint_iridescent_glass_surface(
                        painter,
                        rect,
                        phase=self._phase,
                        animated=self._animated,
                        palette=self._palette,
                        radius=10.0,
                        inset=2.0,
                    )
                    painter.end()
                return True
        return super().eventFilter(watched, event)


def install_glass_combobox_popup(combo: QComboBox) -> GlassComboPopupFilter:
    """Idempotently installs translucent animated glass popup styling on a QComboBox."""
    existing = getattr(combo, "_glass_popup_filter", None)
    if isinstance(existing, GlassComboPopupFilter):
        existing.attach_popup()
        existing.sync_global_animated()
        return existing
    flt = GlassComboPopupFilter(combo)
    combo._glass_popup_filter = flt  # type: ignore[attr-defined]
    return flt


def apply_glass_popups_to_window(root: Optional[QWidget]) -> None:
    """Applies and syncs translucent glass styling on all QComboBox popups, glass menus, and mini bars."""
    if root is None:
        return
    for combo in root.findChildren(QComboBox):
        install_glass_combobox_popup(combo)
    for menu in root.findChildren(IridescentGlassMenu):
        menu.sync_global_animated()
    for widget in root.findChildren(QWidget):
        if not isinstance(widget, IridescentGlassMenu) and hasattr(widget, "sync_global_animated"):
            try:
                widget.sync_global_animated()
            except Exception:
                pass
