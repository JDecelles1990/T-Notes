"""QComboBox subclass whose dropdown popup expands cleanly to fit long item labels."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QComboBox, QStyle, QWidget

from src.ui.components.iridescent_glass_menu import install_glass_combobox_popup


class AutoWidthComboBox(QComboBox):
    """Combo box whose popup list width decouples from the closed control width."""

    _DEFAULT_POPUP_PADDING = 48

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._base_tooltip: str = ""
        self._popup_padding: int = self._DEFAULT_POPUP_PADDING

        view = self.view()
        view.setTextElideMode(Qt.TextElideMode.ElideNone)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.currentIndexChanged.connect(self._sync_tooltip)
        install_glass_combobox_popup(self)

    def setBaseToolTip(self, tooltip: str) -> None:
        """Store descriptive context tooltip and keep it synchronized with the selected label."""
        self._base_tooltip = tooltip or ""
        self._sync_tooltip()

    def _sync_tooltip(self, *_args: object) -> None:
        current = self.currentText().strip()
        if self._base_tooltip and current:
            if current in self._base_tooltip:
                super().setToolTip(self._base_tooltip)
            else:
                super().setToolTip(f"{self._base_tooltip} — {current}")
        elif current:
            super().setToolTip(current)
        else:
            super().setToolTip(self._base_tooltip)

    def _active_screen_geometry(self) -> QRect:
        center = self.mapToGlobal(self.rect().center()) if self.isVisible() else QPoint(0, 0)
        screen = self.screen() or QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        if screen is not None:
            return screen.availableGeometry()
        return QRect(0, 0, 1280, 720)

    def recalculate_popup_width(self) -> int:
        """Recompute popup list view minimum width from item text metrics."""
        view = self.view()
        view.setTextElideMode(Qt.TextElideMode.ElideNone)
        fm = view.fontMetrics()

        max_text_w = 0
        for idx in range(self.count()):
            text_w = fm.horizontalAdvance(self.itemText(idx))
            if text_w > max_text_w:
                max_text_w = text_w

        sb_extent = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, view)
        padding = max(self._popup_padding, sb_extent + 32)
        desired = max_text_w + padding

        avail_w = max(self.width() + 32, self._active_screen_geometry().width())
        max_allowed = max(self.width(), avail_w - 32)
        popup_width = max(self.width(), min(desired, max_allowed))

        view.setMinimumWidth(popup_width)
        return popup_width

    def addItem(self, *args, **kwargs) -> None:  # type: ignore[override]
        super().addItem(*args, **kwargs)
        self.recalculate_popup_width()
        self._sync_tooltip()

    def addItems(self, texts) -> None:  # type: ignore[override]
        super().addItems(texts)
        self.recalculate_popup_width()
        self._sync_tooltip()

    def insertItem(self, *args, **kwargs) -> None:  # type: ignore[override]
        super().insertItem(*args, **kwargs)
        self.recalculate_popup_width()
        self._sync_tooltip()

    def insertItems(self, index: int, texts) -> None:  # type: ignore[override]
        super().insertItems(index, texts)
        self.recalculate_popup_width()
        self._sync_tooltip()

    def removeItem(self, index: int) -> None:
        super().removeItem(index)
        self.recalculate_popup_width()
        self._sync_tooltip()

    def setItemText(self, index: int, text: str) -> None:
        super().setItemText(index, text)
        self.recalculate_popup_width()
        self._sync_tooltip()

    def clear(self) -> None:
        super().clear()
        self.recalculate_popup_width()
        self._sync_tooltip()

    def showPopup(self) -> None:
        popup_width = self.recalculate_popup_width()
        super().showPopup()

        popup = self.view().window()
        if popup is not None and popup is not self.window():
            avail = self._active_screen_geometry()
            max_w = max(self.width(), avail.width() - 32)
            target_w = max(popup.width(), min(popup_width, max_w))
            if target_w != popup.width():
                popup.resize(target_w, popup.height())

            pos = popup.pos()
            clamped_x = max(avail.left(), min(pos.x(), avail.right() - popup.width() + 1))
            clamped_y = max(avail.top(), min(pos.y(), avail.bottom() - popup.height() + 1))
            if clamped_x != pos.x() or clamped_y != pos.y():
                popup.move(clamped_x, clamped_y)
