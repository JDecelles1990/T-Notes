"""Custom QTabWidget with right-click context menu, double-click renaming, and slide-reordering."""

from typing import Optional
from PySide6.QtCore import QPoint, QRect, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QContextMenuEvent, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QTabBar,
    QTabWidget,
    QToolButton,
    QWidget,
)
from src.ui.components.editor import TechPadEditor
from src.ui.components.neon_scrollbar import NeonAnimatedScrollBar, install_neon_scrollbars

TAB_COLOR_PALETTE = [
    "#38bdf8",  # Sky Blue
    "#34d399",  # Emerald Green
    "#a855f7",  # Purple
    "#fbbf24",  # Amber / Gold
    "#f43f5e",  # Rose / Coral
    "#06b6d4",  # Cyan
    "#fb923c",  # Orange
    "#818cf8",  # Indigo
    "#a3e635",  # Lime
    "#ec4899",  # Pink
    "#2dd4bf",  # Teal
    "#c084fc",  # Lavender
]


class TabDragPreview(QLabel):
    """Floating semi-transparent ghost preview of the dragged tab providing visual drag animation."""

    def __init__(self, tab_bar: "TechPadTabBar", tab_idx: int):
        super().__init__(None)
        self.setWindowFlags(
            Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowOpacity(0.85)

        rect = tab_bar.tabRect(tab_idx)
        raw_pix = tab_bar.grab(rect)
        if raw_pix.isNull() or raw_pix.width() <= 0:
            raw_pix = QPixmap(max(rect.width(), 80), max(rect.height(), 24))
            raw_pix.fill(QColor(40, 40, 40))

        styled_pix = QPixmap(raw_pix.size())
        styled_pix.fill(Qt.transparent)
        p = QPainter(styled_pix)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.drawPixmap(0, 0, raw_pix)
        p.setPen(QColor("#007acc"))
        p.setBrush(Qt.NoBrush)
        p.drawRect(0, 0, raw_pix.width() - 1, raw_pix.height() - 1)
        p.end()

        self.setPixmap(styled_pix)
        self.resize(styled_pix.size())


class TechPadTabBar(QTabBar):
    """Custom tab bar supporting double clicks, right-click context menus, auto-scrolling, and slide reorganization."""

    tab_double_clicked = Signal(int)
    tab_context_menu_requested = Signal(int, QPoint)
    tab_cross_drop_requested = Signal(int, QPoint)  # Emits (source_tab_index, global_position)
    tab_cross_drag_moved = Signal(int, QPoint)      # Emits (source_tab_index, global_position) during cross-pane drag

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._drag_tab_idx: Optional[int] = None
        self._drag_start_pos: Optional[QPoint] = None
        self._is_dragging: bool = False
        self._is_dragging_out: bool = False
        self._had_drag: bool = False
        self._last_mouse_pos: Optional[QPoint] = None
        self._drag_preview: Optional[TabDragPreview] = None

        # Auto-scrolling timer when dragging tabs near left/right edges (smooth, human-controllable speed)
        self._auto_scroll_timer = QTimer(self)
        self._auto_scroll_timer.setInterval(220)
        self._auto_scroll_timer.timeout.connect(self._on_auto_scroll)
        self._scroll_direction: int = 0
        self._is_cross_scrolling: bool = False

        # Colorful hover / click glow animation state (per tab index)
        self.setMouseTracking(True)
        self._glow_levels: dict[int, float] = {}
        self._glow_hover_idx: int = -1
        self._glow_press_idx: int = -1
        self._glow_hue: float = 0.0
        self._aurora_glow_enabled: bool = True
        self._glow_speed_scale: float = 1.0
        self._theme_mode: str = "dark"
        self._glow_timer = QTimer(self)
        self._glow_timer.setInterval(16)
        self._glow_timer.timeout.connect(self._glow_tick)
        self.tabMoved.connect(lambda *_: self._reset_glow())

    # -- hover / click glow ----------------------------------------------------
    def apply_visual_effects(self, config) -> None:
        """Applies granular aurora glow enable, speed, and theme to tab glow."""
        from src.core.iridescent_fx import get_fx_multipliers, sanitize_visual_effects_config

        sanitized = sanitize_visual_effects_config(config)
        mult = get_fx_multipliers(sanitized)
        self._theme_mode = sanitized.theme_mode
        self._aurora_glow_enabled = bool(sanitized.aurora_glow_enabled)
        self._glow_speed_scale = mult["phase_speed_scale"]
        if not self._aurora_glow_enabled:
            self._reset_glow()
        else:
            self.update()

    def glow_level(self, index: int) -> float:
        """Current glow intensity of a tab: 0 idle, ~1 hover, ~1.7 pressed."""
        return self._glow_levels.get(index, 0.0)

    def _set_glow_hover(self, index: int) -> None:
        if index != self._glow_hover_idx:
            self._glow_hover_idx = index
            self._start_glow_timer()

    def _set_glow_press(self, index: int) -> None:
        if index != self._glow_press_idx:
            self._glow_press_idx = index
            self._start_glow_timer()

    def _start_glow_timer(self) -> None:
        if not self._aurora_glow_enabled:
            return
        if not self._glow_timer.isActive():
            self._glow_timer.start()

    def _glow_tick(self) -> None:
        """Eases each tab's glow level toward its hover/press target and cycles hue."""
        if not self._aurora_glow_enabled:
            self._reset_glow()
            return
        self._glow_hue = (self._glow_hue + (16.0 / 3600.0) * self._glow_speed_scale) % 1.0
        for idx in {self._glow_hover_idx, self._glow_press_idx} - {-1}:
            self._glow_levels.setdefault(idx, 0.0)
        for idx in list(self._glow_levels):
            if idx == self._glow_press_idx:
                target = 1.7
            elif idx == self._glow_hover_idx:
                target = 1.0
            else:
                target = 0.0
            level = self._glow_levels[idx]
            level += (target - level) * 0.22
            if abs(target - level) < 0.02:
                level = target
            if level <= 0.0 and target == 0.0:
                del self._glow_levels[idx]
            else:
                self._glow_levels[idx] = level
        if not self._glow_levels and self._glow_hover_idx < 0 and self._glow_press_idx < 0:
            self._glow_timer.stop()
        self.update()

    def _reset_glow(self) -> None:
        self._glow_levels.clear()
        self._glow_hover_idx = -1
        self._glow_press_idx = -1
        self._glow_timer.stop()
        self.update()

    def tabInserted(self, index: int) -> None:
        super().tabInserted(index)
        self._reset_glow()

    def tabRemoved(self, index: int) -> None:
        super().tabRemoved(index)
        self._reset_glow()

    def leaveEvent(self, event) -> None:
        self._glow_press_idx = -1
        self._set_glow_hover(-1)
        super().leaveEvent(event)

    def _paint_tab_glow(self, painter: QPainter, rect: QRect, base: QColor, level: float) -> None:
        """Paints a soft, hue-cycling neon glow inside a tab's rectangle."""
        h, s, v, _ = base.getHsvF()
        hue = (max(h, 0.0) + self._glow_hue) % 1.0
        boost = max(0.0, level - 1.0) / 0.7
        glow = QColor.fromHsvF(hue, max(0.35, s - 0.4 * boost), 1.0)
        strength = min(level, 1.7)

        painter.save()
        painter.setClipRect(rect.adjusted(0, 0, 0, 0))
        painter.setRenderHint(QPainter.Antialiasing, True)

        fill = QColor(glow)
        fill.setAlpha(int(34 * strength))
        painter.fillRect(rect.adjusted(1, 2, -1, 0), fill)

        layers = 6 + int(4 * boost)
        for k in range(layers):
            ring = QColor(glow)
            falloff = (1.0 - k / layers) ** 2
            ring.setAlpha(int(min(255, 210 * strength * falloff)))
            painter.setPen(ring)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1 + k, 2 + k, -2 - k, -1 - k), 3, 3)

        stripe = QColor(glow)
        stripe.setAlpha(int(min(255, 160 + 70 * strength)))
        painter.fillRect(QRect(rect.x() + 1, rect.y(), rect.width() - 2, 3), stripe)
        painter.restore()

    def _scroll_left_btn(self) -> Optional[QToolButton]:
        return self.findChild(QToolButton, "ScrollLeftButton")

    def _scroll_right_btn(self) -> Optional[QToolButton]:
        return self.findChild(QToolButton, "ScrollRightButton")

    def _start_auto_scroll(self, direction: int, is_cross_drag: bool = False) -> None:
        self._scroll_direction = direction
        self._is_cross_scrolling = is_cross_drag
        if not self._auto_scroll_timer.isActive():
            self._auto_scroll_timer.start()

    def _stop_auto_scroll(self) -> None:
        self._scroll_direction = 0
        self._is_cross_scrolling = False
        if self._auto_scroll_timer.isActive():
            self._auto_scroll_timer.stop()

    def _on_auto_scroll(self) -> None:
        if not self._is_cross_scrolling:
            if not self._is_dragging or self._drag_tab_idx is None:
                self._stop_auto_scroll()
                return

        scrolled = False
        parent_tw = self.parent()
        if hasattr(parent_tw, "scroll_left_step") and hasattr(parent_tw, "scroll_right_step"):
            if self._scroll_direction < 0:
                scrolled = parent_tw.scroll_left_step()
            elif self._scroll_direction > 0:
                scrolled = parent_tw.scroll_right_step()
        else:
            if self._scroll_direction < 0:
                btn = self._scroll_left_btn()
                if btn and btn.isEnabled():
                    btn.click()
                    scrolled = True
            elif self._scroll_direction > 0:
                btn = self._scroll_right_btn()
                if btn and btn.isEnabled():
                    btn.click()
                    scrolled = True

        if scrolled:
            if not self._is_cross_scrolling and self._last_mouse_pos:
                self._check_reorder_at(self._last_mouse_pos)
        else:
            self._stop_auto_scroll()

    def _check_reorder_at(self, pos: Optional[QPoint]) -> None:
        """Dynamically reorders the dragged tab to the left or right of the hovered tab or edge."""
        if pos is None or self._drag_tab_idx is None or self.count() <= 1:
            return

        cur_idx = self._drag_tab_idx

        # If hovering at or past the left edge of visible tabs
        if pos.x() <= 15:
            for i in range(cur_idx):
                rect = self.tabRect(i)
                if rect.right() > 0:
                    self.moveTab(cur_idx, i)
                    self._drag_tab_idx = i
                    self.setCurrentIndex(i)
                    break
            return

        # If hovering at or past the right edge of visible tabs
        if pos.x() >= self.width() - 15:
            for i in range(self.count() - 1, cur_idx, -1):
                rect = self.tabRect(i)
                if rect.left() < self.width():
                    self.moveTab(cur_idx, i)
                    self._drag_tab_idx = i
                    self.setCurrentIndex(i)
                    break
            return

        target_idx = self.tabAt(pos)
        if target_idx < 0:
            for i in range(self.count()):
                r = self.tabRect(i)
                if r.left() <= pos.x() <= r.right():
                    target_idx = i
                    break

        if target_idx >= 0 and target_idx != cur_idx:
            rect = self.tabRect(target_idx)
            dest_idx = cur_idx
            if target_idx > cur_idx:
                # Dragging right: past midpoint places tab to right (target_idx), before midpoint places to left (target_idx - 1)
                dest_idx = target_idx if pos.x() >= rect.center().x() else target_idx - 1
            elif target_idx < cur_idx:
                # Dragging left: before midpoint places tab to left (target_idx), past midpoint places to right (target_idx + 1)
                dest_idx = target_idx if pos.x() <= rect.center().x() else target_idx + 1

            if dest_idx != cur_idx and 0 <= dest_idx < self.count():
                self.moveTab(cur_idx, dest_idx)
                self._drag_tab_idx = dest_idx
                self.setCurrentIndex(dest_idx)

    def _destroy_drag_preview(self) -> None:
        """Hides and safely destroys the floating drag preview widget."""
        if self._drag_preview is not None:
            self._drag_preview.hide()
            self._drag_preview.deleteLater()
            self._drag_preview = None

    def paintEvent(self, event) -> None:
        """Paints standard tab layout, then overlays each tab's distinctive owned color."""
        super().paintEvent(event)
        parent_widget = self.parent()
        if not isinstance(parent_widget, TechPadTabWidget):
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        for i in range(self.count()):
            rect = self.tabRect(i)
            color = parent_widget.get_tab_color(i)
            is_selected = (i == self.currentIndex())

            # 1. Subtle background ambient tint with tab's own color
            tint_alpha = 42 if is_selected else 16
            tint = QColor(color.red(), color.green(), color.blue(), tint_alpha)
            painter.fillRect(rect.adjusted(1, 2, -1, 0), tint)

            # 1b. Glossy top-half glass sheen gradient
            from PySide6.QtGui import QLinearGradient
            sheen = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.center().y())
            sheen.setColorAt(0.0, QColor(255, 255, 255, 30 if is_selected else 14))
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(rect.adjusted(1, 2, -1, -(rect.height() // 2)), sheen)

            # 2. Distinct top accent stripe (3px if selected, 2px if unselected)
            stripe_height = 3 if is_selected else 2
            stripe_rect = QRect(rect.x() + 1, rect.y(), rect.width() - 2, stripe_height)
            painter.fillRect(stripe_rect, color)

            # 3. Active drag placeholder animation when tab is picked up and moving
            if self._is_dragging and i == self._drag_tab_idx:
                drag_fill = QColor(226, 232, 240, 180) if getattr(self, "_theme_mode", "dark") == "light" else QColor(10, 10, 10, 160)
                drag_border = "#7C3AED" if getattr(self, "_theme_mode", "dark") == "light" else "#007acc"
                painter.fillRect(rect.adjusted(1, 2, -1, 0), drag_fill)
                painter.setPen(QColor(drag_border))
                painter.drawRect(rect.adjusted(1, 2, -2, -1))
            # 4. Colorful hover / click glow animation (suppressed while dragging)
            elif not self._is_dragging:
                level = self._glow_levels.get(i, 0.0)
                if level > 0.01:
                    self._paint_tab_glow(painter, rect, color, level)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            idx = self.tabAt(event.position().toPoint())
            self._set_glow_press(idx)
            self._set_glow_hover(idx)
            idx = self.tabAt(event.position().toPoint())
            self._drag_tab_idx = idx if idx >= 0 else None
            self._drag_start_pos = event.position().toPoint()
            self._is_dragging = False
            self._is_dragging_out = False
            self._had_drag = False
            self._last_mouse_pos = event.position().toPoint()
            self._destroy_drag_preview()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not (event.buttons() & Qt.LeftButton):
            self._set_glow_hover(self.tabAt(event.position().toPoint()))
        if self._drag_tab_idx is not None and (event.buttons() & Qt.LeftButton) and self._drag_start_pos:
            pos = event.position().toPoint()
            self._last_mouse_pos = pos
            dist = (pos - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                self._had_drag = True
                self._is_dragging = True
                if self._drag_preview is None and 0 <= self._drag_tab_idx < self.count():
                    self._drag_preview = TabDragPreview(self, self._drag_tab_idx)
                    self._drag_preview.show()
                self.update()

            if self._is_dragging:
                gpos = event.globalPosition().toPoint()
                if self._drag_preview:
                    self._drag_preview.move(
                        gpos.x() - self._drag_preview.width() // 2,
                        gpos.y() - self._drag_preview.height() // 2,
                    )

                # Detach for cross-pane transfer:
                # 1. Pulling tab vertically into editor or above bar
                # 2. When split view is open, moving laterally into the adjacent pane
                win = self.window()
                has_split = bool(win and hasattr(win, "secondary_tab_widget") and win.secondary_tab_widget.isVisible())
                is_outside_bar = (
                    pos.y() < -20
                    or pos.y() > self.height() + 25
                    or (has_split and (pos.x() < -15 or pos.x() > self.width() + 15))
                )

                if self._is_dragging_out:
                    # Once detached, stay in cross-pane drag-out mode unless dragged back into source tab bar bounds
                    if not is_outside_bar and self.rect().contains(pos):
                        self._is_dragging_out = False
                        QApplication.restoreOverrideCursor()
                    else:
                        self.tab_cross_drag_moved.emit(self._drag_tab_idx, gpos)
                        return
                elif is_outside_bar:
                    # Detach for cross-pane tab exchange
                    self._stop_auto_scroll()
                    self._is_dragging_out = True
                    QApplication.setOverrideCursor(Qt.DragMoveCursor)
                    self.tab_cross_drag_moved.emit(self._drag_tab_idx, gpos)
                    return

                # Intra-bar reordering and scrolling: horizontal dragging along the tab bar scrolls and reorders tabs
                scroll_margin = 35
                if pos.x() <= scroll_margin:
                    self._start_auto_scroll(-1)
                elif pos.x() >= self.width() - scroll_margin:
                    self._start_auto_scroll(1)
                else:
                    self._stop_auto_scroll()

                self._check_reorder_at(pos)
                return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._set_glow_press(-1)
        self._stop_auto_scroll()
        self._destroy_drag_preview()
        win = self.window()
        if win and hasattr(win, "secondary_tab_widget") and hasattr(win, "tab_widget"):
            win.secondary_tab_widget.tabBar()._stop_auto_scroll()
            win.tab_widget.tabBar()._stop_auto_scroll()
        if self._is_dragging_out:
            self._is_dragging_out = False
            QApplication.restoreOverrideCursor()
            source_idx = self._drag_tab_idx
            self._drag_tab_idx = None
            self._is_dragging = False
            self._had_drag = False
            self.update()
            gpos = event.globalPosition().toPoint()
            super().mouseReleaseEvent(event)
            if source_idx is not None:
                self.tab_cross_drop_requested.emit(source_idx, gpos)
            return

        had_drag = getattr(self, "_had_drag", False)
        if self._is_dragging:
            pos = event.position().toPoint()
            self._check_reorder_at(pos)
            if self._drag_tab_idx is not None:
                self.setCurrentIndex(self._drag_tab_idx)

        self._drag_tab_idx = None
        self._is_dragging = False
        self._had_drag = False
        self.update()
        super().mouseReleaseEvent(event)
        if had_drag and self.parent():
            if hasattr(self.parent(), "tab_reordered"):
                self.parent().tab_reordered.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self._stop_auto_scroll()
            self._destroy_drag_preview()
            win = self.window()
            if win and hasattr(win, "secondary_tab_widget") and hasattr(win, "tab_widget"):
                win.secondary_tab_widget.tabBar()._stop_auto_scroll()
                win.tab_widget.tabBar()._stop_auto_scroll()
            if self._is_dragging_out:
                self._is_dragging_out = False
                QApplication.restoreOverrideCursor()
            self._drag_tab_idx = None
            self._is_dragging = False
            self._had_drag = False
            self.update()
            event.accept()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            index = self.tabAt(event.position().toPoint())
            if index >= 0:
                self.tab_double_clicked.emit(index)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        index = self.tabAt(event.pos())
        self.tab_context_menu_requested.emit(index, event.globalPos())
        event.accept()


class TechPadTabWidget(QTabWidget):
    """Movable, closable tab widget managing ticket scratchpads with context actions."""

    tab_edit_requested = Signal(int)                 # Emits tab_index
    tab_close_prompted = Signal(int)                 # Emits tab_index
    tab_reordered = Signal()                         # Emits when user drags/moves a tab
    new_tab_requested = Signal()                     # Emits when '+' button clicked
    tab_context_menu_requested = Signal(int, QPoint) # Emits (tab_index, global_position)
    tab_cross_drop_requested = Signal(int, QPoint)   # Emits (source_tab_index, global_position)
    tab_cross_drag_moved = Signal(int, QPoint)       # Emits (source_tab_index, global_position) during cross drag

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._tab_checklist_progress: dict[int, tuple[int, int]] = {}
        self._tab_vip_flags: dict[int, bool] = {}
        self._tab_tag_labels: dict[int, list[str]] = {}
        self._tab_contact_lines: dict[int, list[str]] = {}
        self._tab_colors: dict[int, str] = {}
        self._neon_scrollbars_enabled: bool = False

        # 1. Install custom tab bar FIRST before setting movable/closable properties
        self._tab_bar = TechPadTabBar(self)
        self.setTabBar(self._tab_bar)

        # 2. Configure slide-reorganizing, scrollable tabs, and close buttons on both widget and bar
        self.setDocumentMode(True)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.ElideRight)

        self._tab_bar.setMovable(True)
        self._tab_bar.setTabsClosable(True)
        self._tab_bar.setUsesScrollButtons(True)
        self._tab_bar.setElideMode(Qt.ElideRight)
        self._tab_bar.setExpanding(False)

        # Connect signals
        self._tab_bar.tab_double_clicked.connect(self.tab_edit_requested.emit)
        self._tab_bar.tab_context_menu_requested.connect(self.tab_context_menu_requested.emit)
        self._tab_bar.tab_cross_drop_requested.connect(self.tab_cross_drop_requested.emit)
        self._tab_bar.tab_cross_drag_moved.connect(self.tab_cross_drag_moved.emit)
        self._tab_bar.tabMoved.connect(lambda from_idx, to_idx: self.tab_reordered.emit())
        self.tabCloseRequested.connect(self.tab_close_prompted.emit)

        # Left corner: Previous tab navigation button (for HUD mode)
        self.btn_prev = QToolButton(self)
        self.btn_prev.setText("◀")
        self.btn_prev.setToolTip("Previous Ticket Tab (Ctrl+PgUp)")
        self.btn_prev.setObjectName("btnTabPrev")
        self.btn_prev.setStyleSheet("""
            QToolButton {
                font-size: 11px;
                font-weight: bold;
                padding: 2px 6px;
                background-color: transparent;
                border: none;
                color: #9cdcfe;
            }
            QToolButton:hover {
                background-color: #383838;
                border-radius: 3px;
                color: #ffffff;
            }
            QToolButton:disabled {
                color: #555555;
                background-color: transparent;
            }
        """)
        self.btn_prev.clicked.connect(self._navigate_previous_tab)
        self.btn_prev.setVisible(False)
        self.setCornerWidget(self.btn_prev, Qt.TopLeftCorner)

        # Right corner container: Next tab navigation button (for HUD mode) + '+' button
        self.right_corner_widget = QWidget(self)
        right_layout = QHBoxLayout(self.right_corner_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(2)

        self.btn_next = QToolButton(self.right_corner_widget)
        self.btn_next.setText("▶")
        self.btn_next.setToolTip("Next Ticket Tab (Ctrl+PgDown)")
        self.btn_next.setObjectName("btnTabNext")
        self.btn_next.setStyleSheet("""
            QToolButton {
                font-size: 11px;
                font-weight: bold;
                padding: 2px 6px;
                background-color: transparent;
                border: none;
                color: #9cdcfe;
            }
            QToolButton:hover {
                background-color: #383838;
                border-radius: 3px;
                color: #ffffff;
            }
            QToolButton:disabled {
                color: #555555;
                background-color: transparent;
            }
        """)
        self.btn_next.clicked.connect(self._navigate_next_tab)
        self.btn_next.setVisible(False)
        right_layout.addWidget(self.btn_next)

        # Persistent '+' corner button
        self.btn_add = QToolButton(self.right_corner_widget)
        self.btn_add.setText("+")
        self.btn_add.setToolTip("New Ticket Scratchpad (Ctrl+T)")
        self.btn_add.setStyleSheet("""
            QToolButton {
                font-size: 16px;
                font-weight: bold;
                padding: 2px 8px;
                margin-right: 4px;
                background-color: transparent;
                border: none;
                color: #007acc;
            }
            QToolButton:hover {
                background-color: #383838;
                border-radius: 3px;
                color: #ffffff;
            }
        """)
        self.btn_add.clicked.connect(self.new_tab_requested.emit)
        right_layout.addWidget(self.btn_add)

        self.setCornerWidget(self.right_corner_widget, Qt.TopRightCorner)

        self.currentChanged.connect(lambda _: self._update_nav_arrows_state())
        self.currentChanged.connect(lambda _: self._update_active_pane_glow())
        self._update_active_pane_glow()

    def tabInserted(self, index: int) -> None:
        super().tabInserted(index)
        self._update_nav_arrows_state()
        self._update_active_pane_glow()

    def tabRemoved(self, index: int) -> None:
        super().tabRemoved(index)
        self._update_nav_arrows_state()

    def set_hud_nav_arrows_visible(self, visible: bool) -> None:
        """Shows or hides the left and right tab navigation arrows for HUD mode."""
        self.btn_prev.setVisible(visible)
        self.btn_next.setVisible(visible)
        self._update_nav_arrows_state()

    def _update_nav_arrows_state(self) -> None:
        """Updates enabled status of the navigation arrows based on tab count."""
        can_navigate = self.count() > 1
        if hasattr(self, "btn_prev"):
            self.btn_prev.setEnabled(can_navigate)
        if hasattr(self, "btn_next"):
            self.btn_next.setEnabled(can_navigate)

    def scroll_left_step(self) -> bool:
        """Scrolls the tab bar one step left, revealing hidden tabs to the left."""
        btn = self._tab_bar.findChild(QToolButton, "ScrollLeftButton")
        if btn and btn.isEnabled():
            btn.click()
            return True
        if hasattr(self, "btn_prev") and self.btn_prev.isVisible() and self.btn_prev.isEnabled():
            curr = self.currentIndex()
            if curr > 0:
                self.setCurrentIndex(curr - 1)
                return True
        return False

    def scroll_right_step(self) -> bool:
        """Scrolls the tab bar one step right, revealing hidden tabs to the right."""
        btn = self._tab_bar.findChild(QToolButton, "ScrollRightButton")
        if btn and btn.isEnabled():
            btn.click()
            return True
        if hasattr(self, "btn_next") and self.btn_next.isVisible() and self.btn_next.isEnabled():
            curr = self.currentIndex()
            if curr < self.count() - 1:
                self.setCurrentIndex(curr + 1)
                return True
        return False

    def _navigate_previous_tab(self) -> None:
        """Navigates to the previous ticket tab."""
        count = self.count()
        if count > 1:
            idx = (self.currentIndex() - 1) % count
            self.setCurrentIndex(idx)
            editor = self.get_current_editor()
            if editor:
                editor.setFocus()

    def _navigate_next_tab(self) -> None:
        """Navigates to the next ticket tab."""
        count = self.count()
        if count > 1:
            idx = (self.currentIndex() + 1) % count
            self.setCurrentIndex(idx)
            editor = self.get_current_editor()
            if editor:
                editor.setFocus()

    @staticmethod
    def format_title(
        ticket_number: str,
        client_name: str = "",
        title: str = "",
        elapsed_seconds: int = 0,
        checklist_progress: Optional[tuple[int, int]] = None,
        is_vip_requester: bool = False,
    ) -> str:
        """Formats the title displayed on the tab header (e.g. '#4092 ⭐ VIP (14m) ☑️2/5 — ACME')."""
        t_num = ticket_number.strip() if ticket_number else "New"
        if not t_num.startswith("#") and not t_num.upper().startswith("INC") and not t_num.upper().startswith("REQ") and not t_num.upper().startswith("T-"):
            t_num = f"#{t_num}"

        vip_tag = " ⭐ VIP" if is_vip_requester else ""
        time_tag = f" ({elapsed_seconds // 60}m)" if elapsed_seconds > 0 else ""

        progress_tag = ""
        if checklist_progress and checklist_progress[1] > 0:
            completed, total = checklist_progress
            if completed == total:
                progress_tag = f" ✅{completed}/{total}"
            else:
                progress_tag = f" ☑️{completed}/{total}"

        t_display = f"{t_num}{vip_tag}{time_tag}{progress_tag}"

        secondary = client_name.strip() or title.strip()
        if secondary:
            if len(secondary) > 24:
                secondary = secondary[:21] + "..."
            return f"{t_display} — {secondary}"
        return t_display

    def set_neon_scrollbars_enabled(self, enabled: bool = True) -> None:
        """Installs animated vertical & horizontal scrollbars on editors inside this pane."""
        self._neon_scrollbars_enabled = bool(enabled)
        if not self._neon_scrollbars_enabled:
            return
        for i in range(self.count()):
            ed = self.get_editor_at(i)
            if ed is not None:
                self._apply_neon_scrollbars_to_editor(ed)

    @staticmethod
    def _apply_neon_scrollbars_to_editor(editor: TechPadEditor) -> None:
        if not isinstance(editor.verticalScrollBar(), NeonAnimatedScrollBar) or not isinstance(
            editor.horizontalScrollBar(), NeonAnimatedScrollBar
        ):
            install_neon_scrollbars(
                editor,
                horizontal_policy=Qt.ScrollBarAsNeeded,
                vertical_policy=Qt.ScrollBarAsNeeded,
            )

    def _build_tab_tooltip(
        self,
        ticket_number: str,
        client_name: str,
        title: str,
        *,
        vip_flag: bool,
        checklist_progress: Optional[tuple[int, int]],
        elapsed_seconds: int,
        contact_lines: list[str],
        tag_labels: list[str],
    ) -> str:
        """Builds the rich multi-line tooltip for a ticket tab."""
        lines = [
            f"Ticket: {ticket_number}",
            f"Client: {client_name or 'N/A'}",
            f"Title: {title or 'N/A'}",
        ]
        if vip_flag:
            lines.append("Requester: ⭐ VIP")
        if checklist_progress and checklist_progress[1] > 0:
            pct = int(round((checklist_progress[0] / checklist_progress[1]) * 100))
            lines.append(f"Tasks: {checklist_progress[0]}/{checklist_progress[1]} completed ({pct}%)")
        if elapsed_seconds > 0:
            lines.append(f"Troubleshooting Time: {elapsed_seconds // 60}m")
        if contact_lines:
            lines.extend(contact_lines)
        if tag_labels:
            lines.append(f"Tags: {' · '.join(tag_labels)}")
        return "\n".join(lines)

    def insert_ticket_tab(
        self,
        index: int,
        ticket: dict,
        editor: TechPadEditor,
        *,
        is_vip_requester: Optional[bool] = None,
        tag_labels: Optional[list[str] | tuple[str, ...]] = None,
        contact_lines: Optional[list[str] | tuple[str, ...]] = None,
    ) -> int:
        """Inserts a tab at a specific index and binds ticket metadata."""
        if getattr(self, "_neon_scrollbars_enabled", False):
            self._apply_neon_scrollbars_to_editor(editor)
        elapsed = ticket.get("elapsed_seconds", 0) or 0
        sp_id = ticket.get("id")
        if sp_id is not None and sp_id not in self._tab_colors:
            self._tab_colors[sp_id] = TAB_COLOR_PALETTE[(sp_id - 1) % len(TAB_COLOR_PALETTE)]

        vip_flag = bool(
            is_vip_requester
            if is_vip_requester is not None
            else ticket.get("is_vip_requester", False)
        )
        if sp_id is not None:
            self._tab_vip_flags[sp_id] = vip_flag
            if tag_labels is not None:
                self._tab_tag_labels[sp_id] = [str(lbl).strip() for lbl in tag_labels if str(lbl).strip()]
            if contact_lines is not None:
                self._tab_contact_lines[sp_id] = [str(ln) for ln in contact_lines if str(ln).strip()]
        resolved_tags = (
            [str(lbl).strip() for lbl in tag_labels if str(lbl).strip()]
            if tag_labels is not None
            else (self._tab_tag_labels.get(sp_id, []) if sp_id is not None else [])
        )
        resolved_contacts = (
            [str(ln) for ln in contact_lines if str(ln).strip()]
            if contact_lines is not None
            else (self._tab_contact_lines.get(sp_id, []) if sp_id is not None else [])
        )

        checklist_progress = None
        if editor:
            c, tot = editor.get_checklist_stats()
            if tot > 0:
                checklist_progress = (c, tot)
                if sp_id is not None:
                    self._tab_checklist_progress[sp_id] = checklist_progress

        title = self.format_title(
            ticket.get("ticket_number", ""),
            ticket.get("client_name", ""),
            ticket.get("title", ""),
            elapsed_seconds=elapsed,
            checklist_progress=checklist_progress,
            is_vip_requester=vip_flag,
        )
        idx = self.insertTab(index, editor, title)
        editor.setProperty("scratchpad_id", sp_id)

        tooltip = self._build_tab_tooltip(
            ticket.get("ticket_number", ""),
            ticket.get("client_name", ""),
            ticket.get("title", ""),
            vip_flag=vip_flag,
            checklist_progress=checklist_progress,
            elapsed_seconds=elapsed,
            contact_lines=resolved_contacts,
            tag_labels=resolved_tags,
        )
        self.setTabToolTip(idx, tooltip)
        return idx

    def add_ticket_tab(
        self,
        ticket: dict,
        editor: TechPadEditor,
        *,
        is_vip_requester: Optional[bool] = None,
        tag_labels: Optional[list[str] | tuple[str, ...]] = None,
        contact_lines: Optional[list[str] | tuple[str, ...]] = None,
    ) -> int:
        """Adds a new tab at the end and binds ticket metadata."""
        return self.insert_ticket_tab(
            self.count(),
            ticket,
            editor,
            is_vip_requester=is_vip_requester,
            tag_labels=tag_labels,
            contact_lines=contact_lines,
        )

    def update_tab_title(
        self,
        index: int,
        ticket_number: str,
        client_name: str = "",
        title: str = "",
        elapsed_seconds: int = 0,
        checklist_progress: Optional[tuple[int, int]] = None,
        is_vip_requester: Optional[bool] = None,
        tag_labels: Optional[list[str] | tuple[str, ...]] = None,
        contact_lines: Optional[list[str] | tuple[str, ...]] = None,
    ) -> None:
        """Updates tab header title with ticket metadata, VIP flag, elapsed minutes, and task progress."""
        if 0 <= index < self.count():
            sp_id = self.get_scratchpad_id_at(index)
            if checklist_progress is not None and sp_id is not None:
                self._tab_checklist_progress[sp_id] = checklist_progress
            elif sp_id is not None and checklist_progress is None:
                checklist_progress = self._tab_checklist_progress.get(sp_id)

            if is_vip_requester is not None and sp_id is not None:
                self._tab_vip_flags[sp_id] = bool(is_vip_requester)
                vip_flag = bool(is_vip_requester)
            elif sp_id is not None:
                vip_flag = bool(self._tab_vip_flags.get(sp_id, False))
            else:
                vip_flag = bool(is_vip_requester)

            new_title = self.format_title(
                ticket_number,
                client_name,
                title,
                elapsed_seconds=elapsed_seconds,
                checklist_progress=checklist_progress,
                is_vip_requester=vip_flag,
            )
            if self.tabText(index) != new_title:
                self.setTabText(index, new_title)

            if sp_id is not None and tag_labels is not None:
                self._tab_tag_labels[sp_id] = [str(lbl).strip() for lbl in tag_labels if str(lbl).strip()]
            if sp_id is not None and contact_lines is not None:
                self._tab_contact_lines[sp_id] = [str(ln) for ln in contact_lines if str(ln).strip()]
            resolved_tags = (
                [str(lbl).strip() for lbl in tag_labels if str(lbl).strip()]
                if tag_labels is not None
                else (self._tab_tag_labels.get(sp_id, []) if sp_id is not None else [])
            )
            resolved_contacts = (
                [str(ln) for ln in contact_lines if str(ln).strip()]
                if contact_lines is not None
                else (self._tab_contact_lines.get(sp_id, []) if sp_id is not None else [])
            )

            tooltip = self._build_tab_tooltip(
                ticket_number,
                client_name,
                title,
                vip_flag=vip_flag,
                checklist_progress=checklist_progress,
                elapsed_seconds=elapsed_seconds,
                contact_lines=resolved_contacts,
                tag_labels=resolved_tags,
            )
            self.setTabToolTip(index, tooltip)

    def set_tab_contact_lines(self, scratchpad_id: int, contact_lines: list[str] | tuple[str, ...]) -> None:
        """Stores formatted contact tooltip lines for a ticket and refreshes its tab tooltip."""
        clean_lines = [str(ln) for ln in contact_lines if str(ln).strip()]
        self._tab_contact_lines[scratchpad_id] = clean_lines
        for idx in range(self.count()):
            if self.get_scratchpad_id_at(idx) == scratchpad_id:
                existing = self.tabToolTip(idx) or ""
                lines: list[str] = []
                tags_line: Optional[str] = None
                in_contacts = False
                for ln in existing.splitlines():
                    if ln == "Contacts:":
                        in_contacts = True
                        continue
                    if in_contacts and ln.startswith("  • "):
                        continue
                    in_contacts = False
                    if ln.startswith("Tags: "):
                        tags_line = ln
                        continue
                    lines.append(ln)
                lines.extend(clean_lines)
                if tags_line is not None:
                    lines.append(tags_line)
                self.setTabToolTip(idx, "\n".join(lines))
                break

    def set_tab_tag_labels(self, scratchpad_id: int, tag_labels: list[str] | tuple[str, ...]) -> None:
        """Stores display tag labels for a ticket and refreshes its tab tooltip immediately."""
        clean_labels = [str(lbl).strip() for lbl in tag_labels if str(lbl).strip()]
        self._tab_tag_labels[scratchpad_id] = clean_labels
        for idx in range(self.count()):
            if self.get_scratchpad_id_at(idx) == scratchpad_id:
                existing = self.tabToolTip(idx) or ""
                lines = [ln for ln in existing.splitlines() if not ln.startswith("Tags: ")]
                if clean_labels:
                    lines.append(f"Tags: {' · '.join(clean_labels)}")
                self.setTabToolTip(idx, "\n".join(lines))
                break

    def set_tab_vip_requester(self, scratchpad_id: int, is_vip: bool) -> None:
        """Records the VIP requester flag for a scratchpad ID."""
        self._tab_vip_flags[scratchpad_id] = bool(is_vip)

    def is_tab_vip_requester(self, index: int) -> bool:
        """Returns whether the tab at index has a VIP requester badge."""
        sp_id = self.get_scratchpad_id_at(index)
        return bool(self._tab_vip_flags.get(sp_id, False)) if sp_id is not None else False

    def get_editor_at(self, index: int) -> Optional[TechPadEditor]:
        widget = self.widget(index)
        if isinstance(widget, TechPadEditor):
            return widget
        return None

    def get_current_editor(self) -> Optional[TechPadEditor]:
        return self.get_editor_at(self.currentIndex())

    def get_scratchpad_id_at(self, index: int) -> Optional[int]:
        editor = self.get_editor_at(index)
        if editor:
            return editor.scratchpad_id
        return None

    def get_tab_color(self, index: int) -> QColor:
        """Returns the distinctive owned color for the tab at the given index."""
        sp_id = self.get_scratchpad_id_at(index)
        if sp_id is not None and sp_id in self._tab_colors:
            return QColor(self._tab_colors[sp_id])
        if sp_id is not None:
            c = TAB_COLOR_PALETTE[(sp_id - 1) % len(TAB_COLOR_PALETTE)]
            self._tab_colors[sp_id] = c
            return QColor(c)
        return QColor(TAB_COLOR_PALETTE[index % len(TAB_COLOR_PALETTE)])

    def set_tab_color(self, scratchpad_id: int, hex_color: str) -> None:
        """Explicitly sets or overrides the owned color for a scratchpad."""
        self._tab_colors[scratchpad_id] = hex_color
        self._tab_bar.update()
        self._update_active_pane_glow()

    def apply_theme(self, theme_mode: str) -> None:
        """Applies 'dark' or 'light' theme tokens to the tab widget pane and tab bar."""
        from src.core.theme_tokens import normalize_theme_mode

        mode = normalize_theme_mode(theme_mode)
        self._theme_mode = mode
        if hasattr(self, "_tab_bar"):
            self._tab_bar._theme_mode = mode
            self._tab_bar.update()
        self._update_active_pane_glow()

    def _update_active_pane_glow(self) -> None:
        """Aligns the editor pane top aura accent border with the active tab color."""
        from src.core.theme_tokens import get_theme_tokens

        mode = getattr(self, "_theme_mode", "dark")
        tokens = get_theme_tokens(mode)
        idx = self.currentIndex()
        accent = self.get_tab_color(idx).name() if idx >= 0 else tokens.accent_primary
        self.setStyleSheet(
            "QTabWidget::pane { "
            f"border: 1px solid {tokens.border_hex}; border-top: 2px solid {accent}; background-color: {tokens.editor_bg_hex}; "
            "}"
        )
