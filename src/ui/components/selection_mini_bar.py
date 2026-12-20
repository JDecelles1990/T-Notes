"""Word-style floating mini formatting toolbar surfaced above active text selections."""

from __future__ import annotations

import time
from typing import Optional, Tuple

from PySide6.QtCore import QPoint, QRect, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton, QWidget

from src.core.glass_menu_fx import DARK_GLASS_MENU_STOPS
from src.core.iridescent_fx import is_offscreen_platform_env
from src.ui.components.iridescent_glass_menu import (
    is_global_glass_menu_enabled,
    paint_iridescent_glass_surface,
)


class SelectionMiniBar(QFrame):
    """Lightweight, non-focus-stealing mini toolbar for selected text formatting and box controls."""

    bold_toggled = Signal(bool)
    italic_toggled = Signal(bool)
    underline_toggled = Signal(bool)
    text_color_requested = Signal()
    highlight_color_requested = Signal()
    box_action_requested = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        animated: Optional[bool] = None,
        fx_speed_scale: float = 1.0,
        palette: Tuple[str, ...] = DARK_GLASS_MENU_STOPS,
    ) -> None:
        super().__init__(parent)
        self._animated_override: Optional[bool] = None if animated is None else bool(animated)
        self._animated: bool = (
            is_global_glass_menu_enabled() if animated is None else bool(animated)
        )
        self._fx_speed_scale: float = max(0.1, float(fx_speed_scale))
        self._palette: Tuple[str, ...] = tuple(palette) if palette else DARK_GLASS_MENU_STOPS
        self._phase: float = 0.0
        self._last_tick: float = 0.0

        self.setWindowFlags(
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setObjectName("selectionMiniBar")
        self.setStyleSheet(
            """
            QFrame#selectionMiniBar {
                background: transparent;
                border: none;
                padding: 2px 4px;
            }
            QFrame#selectionMiniBar QToolButton {
                background-color: transparent;
                color: #F1F5F9;
                border: 1px solid transparent;
                border-radius: 5px;
                padding: 3px 6px;
                font-size: 12px;
                font-weight: 600;
            }
            QFrame#selectionMiniBar QToolButton:hover {
                background-color: rgba(56, 249, 255, 0.16);
                border: 1px solid rgba(168, 85, 247, 0.55);
                color: #FFFFFF;
            }
            QFrame#selectionMiniBar QToolButton:checked {
                background-color: rgba(56, 249, 255, 0.28);
                color: #FFFFFF;
                border: 1px solid #38F9FF;
            }
            """
        )

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(2)

        self.btn_bold = self._make_btn("B", "Bold (Ctrl+B)", checkable=True)
        self.btn_bold.clicked.connect(lambda checked: self.bold_toggled.emit(bool(checked)))
        layout.addWidget(self.btn_bold)

        self.btn_italic = self._make_btn("I", "Italic (Ctrl+I)", checkable=True)
        self.btn_italic.clicked.connect(lambda checked: self.italic_toggled.emit(bool(checked)))
        layout.addWidget(self.btn_italic)

        self.btn_underline = self._make_btn("U", "Underline (Ctrl+U)", checkable=True)
        self.btn_underline.clicked.connect(lambda checked: self.underline_toggled.emit(bool(checked)))
        layout.addWidget(self.btn_underline)

        self.btn_text_color = self._make_btn("🎨", "Text Color (Ctrl+Alt+X)")
        self.btn_text_color.clicked.connect(self.text_color_requested.emit)
        layout.addWidget(self.btn_text_color)

        self.btn_highlight = self._make_btn("🖍️", "Highlight Color (Ctrl+Alt+H)")
        self.btn_highlight.clicked.connect(self.highlight_color_requested.emit)
        layout.addWidget(self.btn_highlight)

        self.btn_box = self._make_btn("▭ Box", "Wrap Selection in Rounded Box")
        self.btn_box.clicked.connect(self.box_action_requested.emit)
        layout.addWidget(self.btn_box)

        self._in_box: bool = False
        self.adjustSize()

    @staticmethod
    def _make_btn(text: str, tooltip: str, *, checkable: bool = False) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return btn

    @property
    def apply_theme(self, theme_mode: str) -> None:
        """Restyles SelectionMiniBar for 'dark' or 'light' mode."""
        from src.ui.styles.theme_qss import build_selection_mini_bar_stylesheet

        self.setStyleSheet(build_selection_mini_bar_stylesheet(theme_mode))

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
                radius=10.0,
                inset=2.0,
            )
            painter.end()
        super().paintEvent(event)

    @property
    def in_box(self) -> bool:
        return self._in_box

    def sync_state(self, *, bold: bool, italic: bool, underline: bool, in_box: bool) -> None:
        """Synchronizes button checked/box labels to the active selection state."""
        self.btn_bold.blockSignals(True)
        self.btn_bold.setChecked(bool(bold))
        self.btn_bold.blockSignals(False)

        self.btn_italic.blockSignals(True)
        self.btn_italic.setChecked(bool(italic))
        self.btn_italic.blockSignals(False)

        self.btn_underline.blockSignals(True)
        self.btn_underline.setChecked(bool(underline))
        self.btn_underline.blockSignals(False)

        self._in_box = bool(in_box)
        if self._in_box:
            self.btn_box.setText("✕ Remove Box")
            self.btn_box.setToolTip("Remove Rounded Box while keeping text & formatting")
        else:
            self.btn_box.setText("▭ Box")
            self.btn_box.setToolTip("Wrap Selection in Rounded Box")
        self.adjustSize()

    def show_above_rect(self, anchor_global_rect: QRect, screen_rect: Optional[QRect] = None) -> None:
        """Positions the floating mini-bar cleanly above anchor_global_rect, clamped to screen bounds."""
        self.adjustSize()
        size = self.sizeHint()
        x = anchor_global_rect.center().x() - size.width() // 2
        y = anchor_global_rect.top() - size.height() - 8

        if screen_rect is not None and screen_rect.isValid():
            if y < screen_rect.top() + 4:
                y = anchor_global_rect.bottom() + 8
            x = max(screen_rect.left() + 4, min(x, screen_rect.right() - size.width() - 4))
            y = max(screen_rect.top() + 4, min(y, screen_rect.bottom() - size.height() - 4))

        self.move(QPoint(x, y))
        self.show()
        self.raise_()
