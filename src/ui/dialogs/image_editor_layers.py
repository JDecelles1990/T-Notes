"""Inspector Layers panel widget for the Cyber Neon Studio Image Editor."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.ui.dialogs.image_editor_items import AnnotationItem


class LayersPanelWidget(QWidget):
    """Top-to-bottom editable layer stack with visibility, lock, drag reorder, and z-order controls."""

    selection_changed = Signal(list)       # list[str] item_ids
    order_changed = Signal(list)           # list[str] bottom-to-top item_ids
    visibility_toggled = Signal(str, bool) # item_id, visible
    lock_toggled = Signal(str, bool)       # item_id, locked
    z_action_requested = Signal(str)       # 'front' | 'up' | 'down' | 'back'
    delete_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._syncing = False
        self._theme_mode = "dark"
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Z-order & delete action bar
        bar = QHBoxLayout()
        bar.setSpacing(3)

        self.btn_front = self._mk_btn("⏫", "Bring to Front (Ctrl+Shift+])", lambda: self.z_action_requested.emit("front"))
        self.btn_up = self._mk_btn("⬆", "Bring Forward (Ctrl+])", lambda: self.z_action_requested.emit("up"))
        self.btn_down = self._mk_btn("⬇", "Send Backward (Ctrl+[)", lambda: self.z_action_requested.emit("down"))
        self.btn_back = self._mk_btn("⏬", "Send to Back (Ctrl+Shift+[)", lambda: self.z_action_requested.emit("back"))
        self.btn_delete = self._mk_btn("🗑️", "Delete Selected Layers (Del)", self.delete_requested.emit)

        for btn in (self.btn_front, self.btn_up, self.btn_down, self.btn_back):
            bar.addWidget(btn)
        bar.addStretch()
        bar.addWidget(self.btn_delete)
        layout.addLayout(bar)

        self.list_widget = QListWidget(self)
        self.list_widget.setObjectName("layersList")
        self.list_widget.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list_widget.setDragDropMode(QAbstractItemView.InternalMove)
        self.list_widget.setDefaultDropAction(Qt.MoveAction)
        self.list_widget.setSpacing(2)
        self.list_widget.itemSelectionChanged.connect(self._on_list_selection_changed)
        self.list_widget.model().rowsMoved.connect(self._on_rows_moved)
        layout.addWidget(self.list_widget, 1)

        self.lbl_count = QLabel("0 layers")
        self.lbl_count.setStyleSheet("font-size: 8pt; color: #94a3b8;")
        layout.addWidget(self.lbl_count)

    def _mk_btn(self, text: str, tip: str, cb) -> QPushButton:
        btn = QPushButton(text, self)
        btn.setToolTip(tip)
        btn.setFixedHeight(24)
        btn.setMinimumWidth(28)
        btn.clicked.connect(cb)
        return btn

    def apply_theme(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        is_light = self._theme_mode == "light"
        self.lbl_count.setStyleSheet(
            f"font-size: 8pt; color: {'#475569' if is_light else '#94a3b8'};"
        )
        btn_qss = (
            "QPushButton { background: #f1f5f9; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 5px; padding: 1px 4px; }"
            "QPushButton:hover { background: #e2e8f0; border-color: #7c3aed; }"
            if is_light
            else "QPushButton { background: #141a2e; color: #e2e8f0; border: 1px solid #334155; border-radius: 5px; padding: 1px 4px; }"
                 "QPushButton:hover { background: #1e293b; border-color: #38bdf8; }"
        )
        for btn in (self.btn_front, self.btn_up, self.btn_down, self.btn_back, self.btn_delete):
            btn.setStyleSheet(btn_qss)

    def sync_from_canvas(
        self,
        items: list[AnnotationItem],
        selected_items: list[AnnotationItem],
    ) -> None:
        self._syncing = True
        try:
            selected_ids = {it.item_id for it in selected_items}
            self.list_widget.clear()
            # Display top-to-bottom (last item in render list appears first)
            for item in reversed(items):
                lw_item = QListWidgetItem(self.list_widget)
                lw_item.setData(Qt.UserRole, item.item_id)
                row_w = QWidget(self.list_widget)
                row_lay = QHBoxLayout(row_w)
                row_lay.setContentsMargins(6, 2, 4, 2)
                row_lay.setSpacing(4)

                lbl = QLabel(item.display_label(), row_w)
                lbl.setStyleSheet(
                    "font-size: 8.5pt; background: transparent;"
                    + (" color: #94a3b8;" if not item.visible else "")
                )
                row_lay.addWidget(lbl, 1)

                btn_eye = QToolButton(row_w)
                btn_eye.setText("👁️" if item.visible else "🚫")
                btn_eye.setToolTip("Toggle layer visibility")
                btn_eye.setFixedSize(22, 20)
                btn_eye.setAutoRaise(True)
                iid = item.item_id
                cur_vis = item.visible
                btn_eye.clicked.connect(lambda _=False, i=iid, v=not cur_vis: self.visibility_toggled.emit(i, v))
                row_lay.addWidget(btn_eye)

                btn_lock = QToolButton(row_w)
                btn_lock.setText("🔒" if item.locked else "🔓")
                btn_lock.setToolTip("Toggle layer lock")
                btn_lock.setFixedSize(22, 20)
                btn_lock.setAutoRaise(True)
                cur_lock = item.locked
                btn_lock.clicked.connect(lambda _=False, i=iid, lk=not cur_lock: self.lock_toggled.emit(i, lk))
                row_lay.addWidget(btn_lock)

                lw_item.setSizeHint(row_w.sizeHint())
                self.list_widget.setItemWidget(lw_item, row_w)
                if item.item_id in selected_ids:
                    lw_item.setSelected(True)

            n = len(items)
            sel = len(selected_items)
            if sel > 1:
                self.lbl_count.setText(f"{n} layer{'s' if n != 1 else ''} • {sel} selected")
            else:
                self.lbl_count.setText(f"{n} layer{'s' if n != 1 else ''}")
        finally:
            self._syncing = False

    def _on_list_selection_changed(self) -> None:
        if self._syncing:
            return
        ids = [
            str(self.list_widget.item(i).data(Qt.UserRole))
            for i in range(self.list_widget.count())
            if self.list_widget.item(i).isSelected()
        ]
        self.selection_changed.emit(ids)

    def _on_rows_moved(self, *_args) -> None:
        if self._syncing:
            return
        top_to_bottom = [
            str(self.list_widget.item(i).data(Qt.UserRole))
            for i in range(self.list_widget.count())
        ]
        bottom_to_top = list(reversed(top_to_bottom))
        self.order_changed.emit(bottom_to_top)
