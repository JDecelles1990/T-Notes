"""Responsive wrapping FlowLayout for filter toolbars and tag strips."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy, QWidget


class FlowLayout(QLayout):
    """Horizontal layout that wraps child items cleanly onto subsequent rows."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 0,
        h_spacing: int = 8,
        v_spacing: int = 6,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self) -> None:
        item = self.takeAt(0)
        while item is not None:
            item = self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def horizontalSpacing(self) -> int:
        return self._h_spacing

    def verticalSpacing(self) -> int:
        return self._v_spacing

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            widget = item.widget()
            if widget is not None and not widget.isVisibleTo(self.parentWidget()):
                continue
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        effective_rect = rect.adjusted(left, top, -right, -bottom)
        x = effective_rect.x()
        y = effective_rect.y()
        line_height = 0

        for item in self._items:
            widget = item.widget()
            if widget is not None and not widget.isVisibleTo(self.parentWidget()):
                continue

            hint = item.sizeHint()
            min_sz = item.minimumSize()
            item_w = max(hint.width(), min_sz.width())
            item_h = max(hint.height(), min_sz.height())

            space_x = self._h_spacing
            if space_x == -1 and widget is not None:
                space_x = widget.style().layoutSpacing(
                    QSizePolicy.ControlType.ComboBox,
                    QSizePolicy.ControlType.ComboBox,
                    Qt.Orientation.Horizontal,
                )
            space_y = self._v_spacing
            if space_y == -1 and widget is not None:
                space_y = widget.style().layoutSpacing(
                    QSizePolicy.ControlType.ComboBox,
                    QSizePolicy.ControlType.ComboBox,
                    Qt.Orientation.Vertical,
                )

            next_x = x + item_w + space_x
            if next_x - space_x > effective_rect.right() + 1 and line_height > 0:
                x = effective_rect.x()
                y = y + line_height + space_y
                next_x = x + item_w + space_x
                line_height = 0

            if not test_only:
                avail_w = max(min_sz.width(), effective_rect.right() - x + 1)
                final_w = min(item_w, avail_w) if effective_rect.width() > 0 else item_w
                item.setGeometry(QRect(QPoint(x, y), QSize(final_w, item_h)))

            x = next_x
            line_height = max(line_height, item_h)

        return y + line_height - rect.y() + bottom
