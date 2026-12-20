"""Keyboard-first dialogs for one-click archive taxonomy tagging and retroactive tag editing."""

from __future__ import annotations

import re
import sqlite3
import sys
from typing import Sequence

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.database.history_fts import (
    create_custom_taxonomy_node,
    delete_custom_taxonomy_node,
    get_ticket_taxonomy,
    list_taxonomy_nodes,
    suggest_taxonomy_for_text,
)
from src.ui.components.taxonomy_pill_selector import (
    TaxonomyPillSelector,
    persist_taxonomy_assignments,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window

sys.modules.setdefault("archive_taxonomy_dialog", sys.modules[__name__])


def _format_ticket_summary(ticket_number: str, client_name: str, title: str) -> str:
    parts: list[str] = []
    num = (ticket_number or "").strip()
    client = (client_name or "").strip()
    subj = (title or "").strip()
    if num:
        parts.append(num if num.startswith("#") else f"#{num}")
    if client:
        parts.append(client)
    if subj:
        parts.append(subj)
    return " · ".join(parts) if parts else "Active Ticket"


class ArchiveTaxonomyDialog(QDialog):
    """Fast keyboard-first modal intercepting single-ticket archive with auto-suggested EN/FR pills."""

    OUTCOME_CANCEL = 0
    OUTCOME_ARCHIVE_WITH_TAGS = 1
    OUTCOME_ARCHIVE_WITHOUT_TAGS = 2

    def __init__(
        self,
        *,
        ticket_number: str = "",
        client_name: str = "",
        title: str = "",
        body_text: str = "",
        conn: sqlite3.Connection | None = None,
        nodes: Sequence[dict[str, object]] | None = None,
        suggestions: dict[str, list[dict[str, object]]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._conn = conn
        self._title_text = title or ""
        self._body_text = body_text or ""
        self.outcome = self.OUTCOME_CANCEL

        self.setWindowTitle("Archive Ticket — Categorize & Tag")
        self.setModal(True)
        self.setMinimumWidth(640)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        self.summary_label = QLabel(_format_ticket_summary(ticket_number, client_name, title), self)
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            "font-weight: 700; font-size: 13px; color: #f8fafc; "
            "background-color: rgba(18, 27, 46, 0.72); "
            "border: 1px solid rgba(56, 189, 248, 0.28); "
            "border-radius: 6px; padding: 7px 10px;"
        )
        root.addWidget(self.summary_label)

        resolved_nodes = list(nodes) if nodes is not None else None
        if resolved_nodes is None and conn is not None:
            resolved_nodes = list_taxonomy_nodes(conn, active_only=True) or None

        self.pill_selector = TaxonomyPillSelector(nodes=resolved_nodes, conn=conn, parent=self)
        auto_sug = (
            suggestions
            if suggestions is not None
            else suggest_taxonomy_for_text(title=self._title_text, body=self._body_text, conn=conn, max_per_axis=2)
        )
        self.pill_selector.set_auto_suggestions(auto_sug, clear_existing=True, max_per_axis=1)
        root.addWidget(self.pill_selector)

        divider = QFrame(self)
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("color: rgba(56, 189, 248, 0.22);")
        root.addWidget(divider)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.cancel_btn = QPushButton("Cancel", self)
        self.cancel_btn.setObjectName("btnCancel")
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.setToolTip("Cancel archiving and keep ticket active (Esc)")
        self.cancel_btn.clicked.connect(self._on_cancel)

        self.archive_untagged_btn = QPushButton("Archive Without Tags", self)
        self.archive_untagged_btn.setAutoDefault(False)
        self.archive_untagged_btn.setToolTip("Archive ticket immediately with zero taxonomy tags assigned")
        self.archive_untagged_btn.clicked.connect(self._on_archive_without_tags)

        self.archive_btn = QPushButton("Archive Ticket", self)
        self.archive_btn.setObjectName("btnPrimary")
        self.archive_btn.setDefault(True)
        self.archive_btn.setAutoDefault(True)
        self.archive_btn.setToolTip("Confirm selected tags and move ticket to History (Enter)")
        self.archive_btn.clicked.connect(self._on_archive_with_tags)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.archive_untagged_btn)
        btn_row.addWidget(self.archive_btn)
        root.addLayout(btn_row)

        self.archive_btn.setFocus()
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(self, icon="🗃️")

    def _on_archive_with_tags(self) -> None:
        self.outcome = self.OUTCOME_ARCHIVE_WITH_TAGS
        self.accept()

    def _on_archive_without_tags(self) -> None:
        self.outcome = self.OUTCOME_ARCHIVE_WITHOUT_TAGS
        self.accept()

    def _on_cancel(self) -> None:
        self.outcome = self.OUTCOME_CANCEL
        self.reject()

    def reject(self) -> None:
        self.outcome = self.OUTCOME_CANCEL
        super().reject()

    def selected_slugs(self) -> list[str]:
        if self.outcome != self.OUTCOME_ARCHIVE_WITH_TAGS:
            return []
        return self.pill_selector.selected_slugs()

    def selected_assignments(self) -> list[dict[str, object]]:
        if self.outcome != self.OUTCOME_ARCHIVE_WITH_TAGS:
            return []
        return self.pill_selector.selected_assignments()


class EditTicketTaxonomyDialog(QDialog):
    """Modal dialog for retroactively viewing, adding/deleting custom tags, and editing tags on an archived ticket."""

    def __init__(
        self,
        *,
        ticket_id: int,
        ticket_number: str = "",
        client_name: str = "",
        title: str = "",
        body_text: str = "",
        conn: sqlite3.Connection | None = None,
        scratchpad_service=None,
        nodes: Sequence[dict[str, object]] | None = None,
        saved_tags: Sequence[dict[str, object] | str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ticket_id = int(ticket_id)
        self._conn = conn
        self._scratchpad_service = scratchpad_service
        self._title_text = title or ""
        self._body_text = body_text or ""
        self.custom_tags_changed: bool = False

        self.setWindowTitle("Edit Ticket Taxonomy Tags")
        self.setModal(True)
        self.setMinimumWidth(640)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        header_bar = QHBoxLayout()
        header_bar.setSpacing(8)
        self.summary_label = QLabel(_format_ticket_summary(ticket_number, client_name, title), self)
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            "font-weight: 700; font-size: 13px; color: #f8fafc; "
            "background-color: rgba(18, 27, 46, 0.72); "
            "border: 1px solid rgba(56, 189, 248, 0.28); "
            "border-radius: 6px; padding: 7px 10px;"
        )
        header_bar.addWidget(self.summary_label, stretch=1)

        self.add_tag_btn = QPushButton("+ Add Tag", self)
        self.add_tag_btn.setAutoDefault(False)
        self.add_tag_btn.setToolTip("Add a custom tag under Domain, Symptom, or Resolution")
        self.add_tag_btn.clicked.connect(self._toggle_add_tag_bar)
        header_bar.addWidget(self.add_tag_btn)
        root.addLayout(header_bar)

        # Compact inline input bar for adding custom taxonomy tags
        self.add_tag_bar = QFrame(self)
        self.add_tag_bar.setObjectName("addTagInlineBar")
        self.add_tag_bar.setStyleSheet(
            "QFrame#addTagInlineBar { "
            "background-color: rgba(15, 23, 42, 0.85); "
            "border: 1px solid rgba(56, 189, 248, 0.32); "
            "border-radius: 6px; }"
        )
        bar_outer = QVBoxLayout(self.add_tag_bar)
        bar_outer.setContentsMargins(10, 8, 10, 8)
        bar_outer.setSpacing(4)

        bar_row = QHBoxLayout()
        bar_row.setSpacing(6)

        self.add_tag_category = QComboBox(self.add_tag_bar)
        self.add_tag_category.addItem("Domain", "domain")
        self.add_tag_category.addItem("Symptom", "symptom")
        self.add_tag_category.addItem("Resolution", "resolution")
        self.add_tag_category.setMinimumWidth(115)
        bar_row.addWidget(self.add_tag_category)

        self.add_tag_input = QLineEdit(self.add_tag_bar)
        self.add_tag_input.setPlaceholderText("New custom tag name...")
        self.add_tag_input.returnPressed.connect(self._submit_custom_tag)
        self.add_tag_input.textChanged.connect(lambda _t: self._clear_add_tag_error())
        self.add_tag_category.currentIndexChanged.connect(lambda _i: self._clear_add_tag_error())
        bar_row.addWidget(self.add_tag_input, stretch=1)

        self.add_tag_confirm_btn = QPushButton("Add", self.add_tag_bar)
        self.add_tag_confirm_btn.setAutoDefault(False)
        self.add_tag_confirm_btn.clicked.connect(self._submit_custom_tag)
        bar_row.addWidget(self.add_tag_confirm_btn)

        self.add_tag_cancel_btn = QPushButton("Cancel", self.add_tag_bar)
        self.add_tag_cancel_btn.setAutoDefault(False)
        self.add_tag_cancel_btn.clicked.connect(self._hide_add_tag_bar)
        bar_row.addWidget(self.add_tag_cancel_btn)

        bar_outer.addLayout(bar_row)

        self.add_tag_error_label = QLabel("", self.add_tag_bar)
        self.add_tag_error_label.setStyleSheet("color: #f87171; font-size: 11px;")
        self.add_tag_error_label.setVisible(False)
        bar_outer.addWidget(self.add_tag_error_label)

        self.add_tag_bar.setVisible(False)
        self.add_tag_input.installEventFilter(self)
        self.add_tag_category.installEventFilter(self)
        root.addWidget(self.add_tag_bar)

        resolved_nodes = list(nodes) if nodes is not None else None
        if resolved_nodes is None and scratchpad_service is not None:
            resolved_nodes = scratchpad_service.list_taxonomy_nodes() or None
        if resolved_nodes is None and conn is not None:
            resolved_nodes = list_taxonomy_nodes(conn, active_only=True) or None

        self.pill_selector = TaxonomyPillSelector(nodes=resolved_nodes, conn=conn, parent=self)
        self.pill_selector.set_legend_text(
            "Click any pill to toggle tags · Use + Add Tag to create or × to delete custom tags"
        )
        self.pill_selector.custom_tag_delete_requested.connect(self._on_delete_custom_tag)
        initial_tags = (
            list(saved_tags)
            if saved_tags is not None
            else (
                scratchpad_service.get_ticket_taxonomy(self._ticket_id)
                if scratchpad_service is not None
                else (get_ticket_taxonomy(conn, self._ticket_id) if conn is not None else [])
            )
        )
        self.pill_selector.set_saved_tags(initial_tags)
        root.addWidget(self.pill_selector)

        divider = QFrame(self)
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("color: rgba(56, 189, 248, 0.22);")
        root.addWidget(divider)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.cancel_btn = QPushButton("Cancel", self)
        self.cancel_btn.setObjectName("btnCancel")
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.clicked.connect(self.reject)

        self.save_btn = QPushButton("Save Tags", self)
        self.save_btn.setObjectName("btnPrimary")
        self.save_btn.setDefault(True)
        self.save_btn.setAutoDefault(True)
        self.save_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.save_btn)
        root.addLayout(btn_row)

        self.save_btn.setFocus()
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(self, icon="🏷️")

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if (
            obj in (self.add_tag_input, self.add_tag_category)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
            and self.add_tag_bar.isVisible()
        ):
            self._hide_add_tag_bar()
            return True
        return super().eventFilter(obj, event)

    def _toggle_add_tag_bar(self) -> None:
        if self.add_tag_bar.isVisible():
            self._hide_add_tag_bar()
        else:
            self._clear_add_tag_error()
            self.add_tag_bar.setVisible(True)
            self.add_tag_input.setFocus()

    def _hide_add_tag_bar(self) -> None:
        self.add_tag_input.clear()
        self._clear_add_tag_error()
        self.add_tag_bar.setVisible(False)
        self.add_tag_btn.setFocus()

    def _clear_add_tag_error(self) -> None:
        self.add_tag_error_label.clear()
        self.add_tag_error_label.setVisible(False)

    def _show_add_tag_error(self, message: str) -> None:
        self.add_tag_error_label.setText(message)
        self.add_tag_error_label.setVisible(True)

    def _submit_custom_tag(self) -> bool:
        axis = str(self.add_tag_category.currentData() or "").strip().lower()
        if axis not in ("domain", "symptom", "resolution"):
            self._show_add_tag_error("Please select Domain, Symptom, or Resolution.")
            return False

        cleaned_label = re.sub(r"\s+", " ", self.add_tag_input.text().strip())
        if not cleaned_label:
            self._show_add_tag_error("Tag name cannot be empty.")
            return False

        if self.pill_selector.has_label_in_axis(axis, cleaned_label):
            self._show_add_tag_error(f"Tag '{cleaned_label}' already exists in {axis.title()}.")
            return False

        try:
            if self._scratchpad_service is not None:
                created = self._scratchpad_service.create_custom_taxonomy_node(axis=axis, label=cleaned_label)
            elif self._conn is not None:
                created = create_custom_taxonomy_node(self._conn, axis=axis, label=cleaned_label)
            else:
                slug_base = re.sub(r"[^a-z0-9]+", "_", cleaned_label.lower()).strip("_") or "tag"
                created = {
                    "id": 0,
                    "slug": f"{axis}.custom.{slug_base}",
                    "axis": axis,
                    "label": cleaned_label,
                    "parent_slug": None,
                    "aliases": [],
                    "sort_order": 999,
                    "is_active": True,
                    "is_custom": True,
                }
        except ValueError as exc:
            self._show_add_tag_error(str(exc))
            return False

        self.pill_selector.add_custom_node(created, checked=True)
        self.custom_tags_changed = True
        self._hide_add_tag_bar()
        return True

    def _on_delete_custom_tag(self, slug: str) -> bool:
        deleted = True
        if self._scratchpad_service is not None:
            deleted = self._scratchpad_service.delete_custom_taxonomy_node(slug=slug)
        elif self._conn is not None:
            deleted = delete_custom_taxonomy_node(self._conn, slug=slug)
        if deleted:
            self.pill_selector.remove_custom_node(slug)
            self.custom_tags_changed = True
        return deleted

    def _on_suggest_clicked(self) -> None:
        suggestions = suggest_taxonomy_for_text(
            title=self._title_text,
            body=self._body_text,
            conn=self._conn,
            max_per_axis=2,
        )
        self.pill_selector.set_auto_suggestions(suggestions, clear_existing=False, max_per_axis=1)

    def selected_slugs(self) -> list[str]:
        return self.pill_selector.selected_slugs()

    def selected_assignments(self) -> list[dict[str, object]]:
        return self.pill_selector.selected_assignments()


__all__ = [
    "ArchiveTaxonomyDialog",
    "EditTicketTaxonomyDialog",
    "persist_taxonomy_assignments",
]
