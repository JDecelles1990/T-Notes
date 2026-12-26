"""Reusable Neon Aurora Glass custom title bar for frameless windows."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QWidget,
)

_TITLE_BAR_QSS = """
QWidget#CustomTitleBar {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(22, 31, 51, 0.88),
        stop: 0.5 rgba(15, 23, 42, 0.86),
        stop: 1 rgba(17, 24, 49, 0.90)
    );
    border: none;
    border-bottom: 1px solid rgba(56, 189, 248, 0.28);
}

QLabel#titleBarTitleLabel {
    background: transparent;
    color: #e2e8f0;
    font-weight: 600;
    font-size: 9.5pt;
    padding: 0px 4px 0px 0px;
}

QWidget#titleBarDragStrip {
    background: transparent;
}

QPushButton#titleBarBtnMinimize,
QPushButton#titleBarBtnMaximize,
QPushButton#titleBarBtnClose {
    background: rgba(30, 41, 59, 0.45);
    color: #e2e8f0;
    border: 1px solid rgba(71, 85, 105, 0.40);
    border-radius: 5px;
    padding: 0px;
    font-size: 9pt;
    font-weight: 600;
}

QPushButton#titleBarBtnMinimize:hover,
QPushButton#titleBarBtnMaximize:hover {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(56, 189, 248, 0.28),
        stop: 1 rgba(129, 140, 248, 0.28)
    );
    border: 1px solid #38bdf8;
    color: #ffffff;
}

QPushButton#titleBarBtnMinimize:pressed,
QPushButton#titleBarBtnMaximize:pressed {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(14, 165, 233, 0.48),
        stop: 1 rgba(99, 102, 241, 0.48)
    );
    border: 1px solid #7dd3fc;
}

QPushButton#titleBarBtnClose:hover {
    background: rgba(244, 63, 94, 0.38);
    border: 1px solid #fb7185;
    color: #ffffff;
}

QPushButton#titleBarBtnClose:pressed {
    background: rgba(225, 29, 72, 0.58);
    border: 1px solid #fda4af;
}
"""


class CustomTitleBar(QWidget):
    """Frameless Neon Aurora Glass title bar with protected drag strip and emoji controls."""

    minimize_requested = Signal()
    maximize_restore_requested = Signal()
    close_requested = Signal()
    opacity_changed = Signal(int)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        title: str = "📝 T-Notes",
        target_window: Optional[QWidget] = None,
        *,
        show_opacity_controls: bool = False,
    ) -> None:
        super().__init__(parent)
        self._target_window_ref: Optional[QWidget] = target_window
        self._manual_drag_offset: Optional[QPoint] = None
        self._compact_opacity: bool = False

        self.setObjectName("CustomTitleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.setFixedHeight(36)
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config
        self.apply_theme(get_global_visual_effects_config().theme_mode)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 6, 0)
        layout.setSpacing(4)

        # Left: App icon / title (mouse-transparent so dragging works over the title too)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("titleBarTitleLabel")
        self.title_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.title_label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        layout.addWidget(self.title_label)

        # Center: Protected expanding drag strip (minimumWidth >= 60)
        self.drag_strip = QWidget(self)
        self.drag_strip.setObjectName("titleBarDragStrip")
        self.drag_strip.setMinimumWidth(60)
        self.drag_strip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.drag_strip.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.drag_strip, 1)

        # Right-side opacity controls (placed immediately left of Minimize on main/detached windows)
        if show_opacity_controls:
            self.lbl_opacity: Optional[QLabel] = QLabel("👁️ 100%", self)
            self.lbl_opacity.setObjectName("titleBarOpacityLabel")
            self.lbl_opacity.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
            self.lbl_opacity.setToolTip("Window Opacity (60% – 100%)")
            layout.addWidget(self.lbl_opacity)

            self.slider_opacity: Optional[QSlider] = QSlider(Qt.Horizontal, self)
            self.slider_opacity.setObjectName("titleBarOpacitySlider")
            self.slider_opacity.setRange(60, 100)
            self.slider_opacity.setValue(100)
            self.slider_opacity.setFixedWidth(64)
            self.slider_opacity.setFocusPolicy(Qt.NoFocus)
            self.slider_opacity.setToolTip("Window Opacity (60% – 100%)")
            self.slider_opacity.setAccessibleName("Window Opacity")
            self.slider_opacity.valueChanged.connect(self._on_opacity_changed)
            layout.addWidget(self.slider_opacity)
            layout.addSpacing(4)
        else:
            self.lbl_opacity = None
            self.slider_opacity = None

        # Right: Emoji-only window control buttons
        self.btn_minimize = QPushButton("➖", self)
        self.btn_minimize.setObjectName("titleBarBtnMinimize")
        self.btn_minimize.setFixedSize(32, 26)
        self.btn_minimize.setFocusPolicy(Qt.NoFocus)
        self.btn_minimize.setToolTip("Minimize")
        self.btn_minimize.setAccessibleName("Minimize")
        self.btn_minimize.clicked.connect(self._on_minimize_clicked)
        layout.addWidget(self.btn_minimize)

        self.btn_maximize = QPushButton("⬜", self)
        self.btn_maximize.setObjectName("titleBarBtnMaximize")
        self.btn_maximize.setFixedSize(32, 26)
        self.btn_maximize.setFocusPolicy(Qt.NoFocus)
        self.btn_maximize.setToolTip("Maximize")
        self.btn_maximize.setAccessibleName("Maximize")
        self.btn_maximize.clicked.connect(self.toggle_maximize_restore)
        layout.addWidget(self.btn_maximize)

        self.btn_close = QPushButton("❌", self)
        self.btn_close.setObjectName("titleBarBtnClose")
        self.btn_close.setFixedSize(32, 26)
        self.btn_close.setFocusPolicy(Qt.NoFocus)
        self.btn_close.setToolTip("Close (Minimize to Tray)")
        self.btn_close.setAccessibleName("Close")
        self.btn_close.clicked.connect(self._on_close_clicked)
        layout.addWidget(self.btn_close)

    def _target_window(self) -> Optional[QWidget]:
        """Returns the top-level window controlled by this title bar."""
        return self._target_window_ref if self._target_window_ref is not None else self.window()

    def apply_theme(self, theme_mode: str) -> None:
        """Updates the frameless title bar stylesheet for 'dark' or 'light' mode."""
        from src.ui.styles.theme_qss import build_title_bar_stylesheet

        self._theme_mode = str(theme_mode).strip().lower()
        self.setStyleSheet(build_title_bar_stylesheet(self._theme_mode))

    def set_title(self, text: str) -> None:
        """Updates the title label displayed on the left side of the bar."""
        self.title_label.setText(text)

    def _format_opacity_label(self, value: int) -> str:
        return f"{value}%" if self._compact_opacity else f"👁️ {value}%"

    def _on_opacity_changed(self, value: int) -> None:
        clamped = max(60, min(100, int(value)))
        if self.lbl_opacity is not None:
            self.lbl_opacity.setText(self._format_opacity_label(clamped))
        self.opacity_changed.emit(clamped)

    def set_opacity_value(self, val: int) -> None:
        """Sets the opacity slider and label without emitting opacity_changed."""
        if self.slider_opacity is None or self.lbl_opacity is None:
            return
        clamped = max(60, min(100, int(val)))
        self.slider_opacity.blockSignals(True)
        self.slider_opacity.setValue(clamped)
        self.slider_opacity.blockSignals(False)
        self.lbl_opacity.setText(self._format_opacity_label(clamped))

    def set_compact_opacity(self, compact: bool) -> None:
        """Shrinks the opacity slider and hides the eye icon on narrow/Mini-HUD widths."""
        if self.slider_opacity is None or self.lbl_opacity is None:
            return
        flag = bool(compact)
        if self._compact_opacity == flag:
            return
        self._compact_opacity = flag
        self.slider_opacity.setFixedWidth(44 if flag else 64)
        self.lbl_opacity.setText(self._format_opacity_label(self.slider_opacity.value()))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.slider_opacity is not None:
            self.set_compact_opacity(self.width() < 520)

    def sync_window_state(self, is_maximized: bool) -> None:
        """Updates the maximize/restore button glyph and tooltip to match window state."""
        if is_maximized:
            self.btn_maximize.setText("❐")
            self.btn_maximize.setToolTip("Restore")
            self.btn_maximize.setAccessibleName("Restore")
        else:
            self.btn_maximize.setText("⬜")
            self.btn_maximize.setToolTip("Maximize")
            self.btn_maximize.setAccessibleName("Maximize")

    def _on_minimize_clicked(self) -> None:
        self.minimize_requested.emit()
        win = self._target_window()
        if win is not None:
            win.showMinimized()

    def toggle_maximize_restore(self) -> None:
        """Toggles between maximized and normal window states."""
        self.maximize_restore_requested.emit()
        win = self._target_window()
        if win is None:
            return
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()
        self.sync_window_state(win.isMaximized())

    def _on_close_clicked(self) -> None:
        self.close_requested.emit()
        win = self._target_window()
        if win is not None:
            win.close()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            win = self._target_window()
            if win is not None:
                wh = win.windowHandle()
                if wh is not None and wh.startSystemMove():
                    self._manual_drag_offset = None
                    event.accept()
                    return
                if not win.isMaximized():
                    self._manual_drag_offset = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._manual_drag_offset is not None and (event.buttons() & Qt.LeftButton):
            win = self._target_window()
            if win is not None and not win.isMaximized():
                win.move(event.globalPosition().toPoint() - self._manual_drag_offset)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._manual_drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._manual_drag_offset = None
            self.toggle_maximize_restore()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
