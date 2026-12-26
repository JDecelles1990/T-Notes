"""Non-focus-stealing Cyber Neon Aurora glass popup for Notepad++-style text auto-completion."""

from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.core.autocomplete_engine import AutocompleteItem

SOURCE_BADGES: dict[str, str] = {
    "custom": "User",
    "ticket": "Note",
    "company": "Org",
    "tabs": "Tab",
    "glossary": "IT",
}

_DARK_BADGE_COLORS: dict[str, tuple[QColor, QColor, QColor]] = {
    "custom": (QColor(245, 158, 11, 46), QColor(251, 191, 36, 165), QColor("#FDE68A")),
    "ticket": (QColor(56, 249, 255, 38), QColor(56, 249, 255, 130), QColor("#67E8F9")),
    "company": (QColor(52, 211, 153, 38), QColor(52, 211, 153, 130), QColor("#6EE7B7")),
    "tabs": (QColor(129, 140, 248, 42), QColor(129, 140, 248, 135), QColor("#C7D2FE")),
    "glossary": (QColor(148, 163, 184, 34), QColor(148, 163, 184, 105), QColor("#CBD5E1")),
}

_LIGHT_BADGE_COLORS: dict[str, tuple[QColor, QColor, QColor]] = {
    "custom": (QColor(217, 119, 6, 36), QColor(180, 83, 9, 135), QColor("#92400E")),
    "ticket": (QColor(2, 132, 199, 32), QColor(2, 132, 199, 120), QColor("#0369A1")),
    "company": (QColor(5, 150, 105, 32), QColor(5, 150, 105, 120), QColor("#065F46")),
    "tabs": (QColor(99, 102, 241, 32), QColor(79, 70, 229, 120), QColor("#3730A3")),
    "glossary": (QColor(100, 116, 139, 30), QColor(100, 116, 139, 110), QColor("#334155")),
}


def badge_for_source(source: str) -> str:
    """Returns the compact badge label for an autocomplete item source."""
    return SOURCE_BADGES.get(str(source or "").strip().lower(), "IT")


class _AutocompleteItemDelegate(QStyledItemDelegate):
    """Paints completion text on the left and a subtle source badge pill on the right."""

    ROW_HEIGHT = 26

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme_mode: str = "dark"

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"

    def sizeHint(self, option, index) -> QSize:
        return QSize(option.rect.width() or 240, self.ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        is_light = self._theme_mode == "light"
        rect = QRectF(option.rect).adjusted(2.0, 1.0, -2.0, -1.0)
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hover = bool(option.state & QStyle.StateFlag.State_MouseOver)

        if is_selected:
            fill = QColor(2, 132, 199, 44) if is_light else QColor(56, 249, 255, 56)
            border = QColor(2, 132, 199, 165) if is_light else QColor(56, 249, 255, 165)
            painter.setBrush(fill)
            painter.setPen(QPen(border, 1.0))
            painter.drawRoundedRect(rect, 5.0, 5.0)
        elif is_hover:
            hover_fill = QColor(124, 58, 237, 22) if is_light else QColor(168, 85, 247, 36)
            painter.setBrush(hover_fill)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 5.0, 5.0)

        source = str(index.data(Qt.ItemDataRole.UserRole + 1) or "glossary")
        badge_text = badge_for_source(source)
        badge_font = QFont(option.font)
        badge_font.setPointSizeF(max(7.0, badge_font.pointSizeF() - 2.0))
        badge_font.setBold(True)
        badge_fm = QFontMetrics(badge_font)
        badge_w = badge_fm.horizontalAdvance(badge_text) + 10
        badge_h = 16
        badge_rect = QRectF(
            rect.right() - badge_w - 6.0,
            rect.center().y() - badge_h / 2.0,
            float(badge_w),
            float(badge_h),
        )

        palette = _LIGHT_BADGE_COLORS if is_light else _DARK_BADGE_COLORS
        b_fill, b_border, b_fg = palette.get(source, palette["glossary"])
        painter.setBrush(b_fill)
        painter.setPen(QPen(b_border, 1.0))
        painter.drawRoundedRect(badge_rect, 4.0, 4.0)
        painter.setFont(badge_font)
        painter.setPen(b_fg)
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

        display_text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        text_font = QFont(option.font)
        text_font.setPointSizeF(max(8.5, text_font.pointSizeF()))
        if is_selected:
            text_font.setWeight(QFont.Weight.DemiBold)
        text_fm = QFontMetrics(text_font)
        text_left = rect.left() + 8.0
        avail_w = max(20, int(badge_rect.left() - text_left - 8.0))
        elided = text_fm.elidedText(display_text, Qt.TextElideMode.ElideRight, avail_w)
        text_rect = QRectF(text_left, rect.top(), float(avail_w), rect.height())
        painter.setFont(text_font)
        if is_light:
            painter.setPen(QColor("#0F172A"))
        else:
            painter.setPen(QColor("#FFFFFF") if is_selected else QColor("#F1F5F9"))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

        painter.restore()


class AutocompletePopup(QFrame):
    """Floating dark frosted glass completion popup that never steals editor focus."""

    item_accepted = Signal(str)

    ROLE_INSERTION_TEXT = Qt.ItemDataRole.UserRole
    ROLE_SOURCE = Qt.ItemDataRole.UserRole + 1
    ROLE_ITEM_OBJ = Qt.ItemDataRole.UserRole + 2

    MIN_WIDTH = 220
    MAX_WIDTH = 440
    MAX_VISIBLE_ROWS = 8

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme_mode: str = "dark"
        self.setObjectName("autocompletePopup")
        self.setWindowFlags(
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(0)

        self.list_widget = QListWidget(self)
        self.list_widget.setObjectName("autocompletePopupList")
        self.list_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list_widget.setMouseTracking(True)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_widget.setFrameShape(QFrame.Shape.NoFrame)
        self.list_widget.setUniformItemSizes(True)
        self.list_widget.setStyleSheet(
            "QListWidget#autocompletePopupList { background: transparent; border: none; outline: none; }"
            "QListWidget#autocompletePopupList::item { background: transparent; border: none; }"
        )
        self._delegate = _AutocompleteItemDelegate(self.list_widget)
        self.list_widget.setItemDelegate(self._delegate)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.list_widget)

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles the frosted glass popup for 'dark' or 'light' mode."""
        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._theme_mode = mode
        self._delegate.set_theme_mode(mode)
        self.list_widget.viewport().update()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._theme_mode == "light":
            bg = QColor(248, 250, 252, 240)
            border = QColor(2, 132, 199, 150)
        else:
            bg = QColor(15, 21, 36, 232)
            border = QColor(56, 249, 255, 135)
        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 8.0, 8.0)
        painter.end()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        text = item.data(self.ROLE_INSERTION_TEXT)
        self.hide()
        if isinstance(text, str) and text:
            self.item_accepted.emit(text)

    def _populate_items(self, items: Sequence[AutocompleteItem]) -> None:
        self.list_widget.clear()
        for entry in items:
            row = QListWidgetItem(entry.text)
            insert_val = entry.insertion_text if entry.insertion_text is not None else entry.text
            row.setData(self.ROLE_INSERTION_TEXT, insert_val)
            row.setData(self.ROLE_SOURCE, entry.source)
            row.setData(self.ROLE_ITEM_OBJ, entry)
            self.list_widget.addItem(row)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _compute_popup_size(self, items: Sequence[AutocompleteItem]) -> QSize:
        fm = QFontMetrics(self.list_widget.font())
        max_row_w = self.MIN_WIDTH
        for entry in items:
            badge_w = fm.horizontalAdvance(badge_for_source(entry.source)) + 24
            needed = fm.horizontalAdvance(entry.text) + badge_w + 34
            if needed > max_row_w:
                max_row_w = needed
        width = max(self.MIN_WIDTH, min(self.MAX_WIDTH, max_row_w))
        visible_rows = min(self.MAX_VISIBLE_ROWS, max(1, len(items)))
        height = visible_rows * _AutocompleteItemDelegate.ROW_HEIGHT + 12
        return QSize(width, height)

    def show_at_cursor(self, editor: QTextEdit, items: Sequence[AutocompleteItem]) -> None:
        """Populates suggestions and anchors near editor.cursorRect() within screen bounds."""
        if not items:
            self.hide()
            return
        self._populate_items(items)
        popup_size = self._compute_popup_size(items)
        self.resize(popup_size)

        cr = editor.cursorRect()
        vp = editor.viewport()
        global_bottom_left = vp.mapToGlobal(cr.bottomLeft())
        global_top_left = vp.mapToGlobal(cr.topLeft())
        anchor = QPoint(global_bottom_left.x(), global_bottom_left.y() + 4)

        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        x = anchor.x()
        y = anchor.y()
        if screen is not None:
            avail: QRect = screen.availableGeometry()
            if y + popup_size.height() > avail.bottom():
                flipped_y = global_top_left.y() - popup_size.height() - 4
                if flipped_y >= avail.top():
                    y = flipped_y
                else:
                    y = max(avail.top(), avail.bottom() - popup_size.height())
            if x + popup_size.width() > avail.right():
                x = max(avail.left(), avail.right() - popup_size.width())
            x = max(avail.left(), x)
            y = max(avail.top(), y)

        self.move(QPoint(x, y))
        self.show()
        self.raise_()

    def move_selection(self, delta: int) -> None:
        """Moves the active suggestion row by delta, wrapping cleanly top ↔ bottom."""
        count = self.list_widget.count()
        if count <= 0:
            return
        cur = self.list_widget.currentRow()
        if cur < 0:
            cur = 0
        next_row = (cur + delta) % count
        self.list_widget.setCurrentRow(next_row)
        item = self.list_widget.item(next_row)
        if item is not None:
            self.list_widget.scrollToItem(item)

    def current_item(self) -> Optional[AutocompleteItem]:
        """Returns the currently highlighted AutocompleteItem, if any."""
        row = self.list_widget.currentItem()
        if row is None:
            return None
        val = row.data(self.ROLE_ITEM_OBJ)
        return val if isinstance(val, AutocompleteItem) else None

    def current_text(self) -> Optional[str]:
        """Returns the insertion text for the currently highlighted suggestion."""
        row = self.list_widget.currentItem()
        if row is None:
            return None
        val = row.data(self.ROLE_INSERTION_TEXT)
        return val if isinstance(val, str) and val else None
