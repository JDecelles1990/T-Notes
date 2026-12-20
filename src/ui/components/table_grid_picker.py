"""Frameless dark neon 8x8 grid picker popup for inserting rich tables."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)


class _TableGridCanvas(QWidget):
    """Interactive 8x8 hoverable cell grid widget."""

    hovered_changed = Signal(int, int)  # (rows, cols)
    cell_chosen = Signal(int, int)      # (rows, cols)

    CELL_SIZE = 20
    CELL_GAP = 4
    PADDING = 6

    def __init__(self, grid_rows: int = 8, grid_cols: int = 8, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.grid_rows = grid_rows
        self.grid_cols = grid_cols
        self._hover_rows = 1
        self._hover_cols = 1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        total_w = self.PADDING * 2 + grid_cols * self.CELL_SIZE + (grid_cols - 1) * self.CELL_GAP
        total_h = self.PADDING * 2 + grid_rows * self.CELL_SIZE + (grid_rows - 1) * self.CELL_GAP
        self.setFixedSize(QSize(total_w, total_h))

    @property
    def selected_rows(self) -> int:
        return self._hover_rows

    @property
    def selected_cols(self) -> int:
        return self._hover_cols

    def set_highlight(self, rows: int, cols: int) -> None:
        r = max(1, min(self.grid_rows, int(rows)))
        c = max(1, min(self.grid_cols, int(cols)))
        if r != self._hover_rows or c != self._hover_cols:
            self._hover_rows = r
            self._hover_cols = c
            self.hovered_changed.emit(r, c)
            self.update()

    def _cell_from_pos(self, pos: QPoint) -> tuple[int, int]:
        step = self.CELL_SIZE + self.CELL_GAP
        col = (pos.x() - self.PADDING) // step + 1
        row = (pos.y() - self.PADDING) // step + 1
        return (
            max(1, min(self.grid_rows, int(row))),
            max(1, min(self.grid_cols, int(col))),
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        r, c = self._cell_from_pos(event.position().toPoint())
        self.set_highlight(r, c)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            r, c = self._cell_from_pos(event.position().toPoint())
            self.set_highlight(r, c)
            self.cell_chosen.emit(r, c)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        step = self.CELL_SIZE + self.CELL_GAP

        for r in range(self.grid_rows):
            for c in range(self.grid_cols):
                x = self.PADDING + c * step
                y = self.PADDING + r * step
                rect = QRect(x, y, self.CELL_SIZE, self.CELL_SIZE)
                active = (r < self._hover_rows) and (c < self._hover_cols)
                if active:
                    painter.setPen(QPen(QColor("#38f9ff"), 1.5))
                    painter.setBrush(QColor(14, 165, 233, 130))
                else:
                    painter.setPen(QPen(QColor("#334155"), 1.0))
                    painter.setBrush(QColor("#1e293b"))
                painter.drawRoundedRect(rect, 3, 3)

        painter.end()


class TableGridPickerPopup(QFrame):
    """Lightweight frameless dark neon glass popup displaying an 8x8 table size picker."""

    GRID_ROWS: int = 8
    GRID_COLS: int = 8

    table_selected = Signal(int, int)         # (rows, cols)
    table_configured = Signal(int, int, bool) # (rows, cols, has_header)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint,
        )
        self.setObjectName("TableGridPickerPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setStyleSheet(
            """
            QFrame#TableGridPickerPopup {
                background-color: #0f172a;
                border: 1px solid #38bdf8;
                border-radius: 8px;
            }
            QLabel {
                color: #e2e8f0;
                font-size: 11px;
                font-weight: 600;
            }
            QCheckBox {
                color: #cbd5e1;
                font-size: 11px;
                spacing: 5px;
            }
            QCheckBox::indicator {
                width: 13px;
                height: 13px;
                border: 1px solid #475569;
                border-radius: 3px;
                background: #1e293b;
            }
            QCheckBox::indicator:checked {
                border-color: #38f9ff;
                background: #0284c7;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self.grid_canvas = _TableGridCanvas(self.GRID_ROWS, self.GRID_COLS, self)
        self.grid_canvas.hovered_changed.connect(self._on_hovered_changed)
        self.grid_canvas.cell_chosen.connect(self.select_dimensions)
        root.addWidget(self.grid_canvas)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        footer.setSpacing(8)

        self.size_label = QLabel("1 x 1 Table", self)
        footer.addWidget(self.size_label)
        footer.addStretch(1)

        self.header_checkbox = QCheckBox("Header Row", self)
        self.header_checkbox.setChecked(True)
        footer.addWidget(self.header_checkbox)

        root.addLayout(footer)
        self.adjustSize()

    @property
    def has_header(self) -> bool:
        return self.header_checkbox.isChecked()

    def _on_hovered_changed(self, rows: int, cols: int) -> None:
        self.size_label.setText(f"{rows} x {cols} Table")

    def select_dimensions(self, rows: int, cols: int) -> None:
        """Emits selection signals for (rows, cols) and closes the popup."""
        r = max(1, min(self.GRID_ROWS, int(rows)))
        c = max(1, min(self.GRID_COLS, int(cols)))
        self.grid_canvas.set_highlight(r, c)
        self.table_selected.emit(r, c)
        self.table_configured.emit(r, c, self.header_checkbox.isChecked())
        self.close()

    def show_below(self, anchor_widget: QWidget) -> None:
        """Positions popup directly below anchor_widget, clamped to screen geometry."""
        self.adjustSize()
        pos = anchor_widget.mapToGlobal(QPoint(0, anchor_widget.height() + 4))
        screen = anchor_widget.screen() or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = max(avail.left(), min(pos.x(), avail.right() - self.width()))
            y = max(avail.top(), min(pos.y(), avail.bottom() - self.height()))
            pos = QPoint(x, y)
        self.move(pos)
        self.show()
        self.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        if key == Qt.Key.Key_Right:
            self.grid_canvas.set_highlight(self.grid_canvas.selected_rows, self.grid_canvas.selected_cols + 1)
            event.accept()
            return
        if key == Qt.Key.Key_Left:
            self.grid_canvas.set_highlight(self.grid_canvas.selected_rows, self.grid_canvas.selected_cols - 1)
            event.accept()
            return
        if key == Qt.Key.Key_Down:
            self.grid_canvas.set_highlight(self.grid_canvas.selected_rows + 1, self.grid_canvas.selected_cols)
            event.accept()
            return
        if key == Qt.Key.Key_Up:
            self.grid_canvas.set_highlight(self.grid_canvas.selected_rows - 1, self.grid_canvas.selected_cols)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.select_dimensions(self.grid_canvas.selected_rows, self.grid_canvas.selected_cols)
            event.accept()
            return
        super().keyPressEvent(event)
