"""Word-style floating mini formatting toolbar surfaced above active text selections."""

from typing import Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton, QWidget


class SelectionMiniBar(QFrame):
    """Lightweight, non-focus-stealing mini toolbar for selected text formatting and box controls."""

    bold_toggled = Signal(bool)
    italic_toggled = Signal(bool)
    underline_toggled = Signal(bool)
    text_color_requested = Signal()
    highlight_color_requested = Signal()
    box_action_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setObjectName("selectionMiniBar")
        self.setStyleSheet(
            """
            QFrame#selectionMiniBar {
                background-color: #1e293b;
                border: 1px solid #38bdf8;
                border-radius: 7px;
                padding: 2px 4px;
            }
            QFrame#selectionMiniBar QToolButton {
                background-color: transparent;
                color: #e2e8f0;
                border: 1px solid transparent;
                border-radius: 4px;
                padding: 3px 6px;
                font-size: 12px;
                font-weight: 600;
            }
            QFrame#selectionMiniBar QToolButton:hover {
                background-color: rgba(56, 189, 248, 0.18);
                border-color: rgba(56, 189, 248, 0.5);
            }
            QFrame#selectionMiniBar QToolButton:checked {
                background-color: rgba(56, 189, 248, 0.28);
                color: #ffffff;
                border-color: #38bdf8;
            }
            """
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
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
