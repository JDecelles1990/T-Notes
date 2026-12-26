"""Keyboard-first dialogs for one-click archive taxonomy tagging and retroactive tag editing."""

from __future__ import annotations

import re
import sys
from typing import Any, Sequence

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

from src.core.guideit_bridge import (
    suggest_domain_tags,
    suggest_platform_tags,
)
from src.database.history_fts import (
    create_custom_taxonomy_node,
    delete_custom_taxonomy_node,
    get_ticket_taxonomy,
    list_taxonomy_nodes,
    persist_taxonomy_assignments,
    suggest_taxonomy_for_text,
)
from src.services.guideit_bridge_service import GuideITBridgeService
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.taxonomy_tag_picker import TaxonomyTagPickerWidget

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


def _resolve_selector_nodes_and_mode(
    *,
    nodes: Sequence[dict[str, object]] | None,
    conn: Any,
    scratchpad_service: Any,
    guideit_bridge_service: GuideITBridgeService | None,
) -> tuple[list[dict[str, object]] | None, str, Any]:
    """Resolve taxonomy nodes, sync mode, and optional `LoadedTaxonomy` bundle."""
    if nodes is not None:
        return list(nodes), "bundled", None

    custom_nodes: list[dict[str, object]] = []
    if scratchpad_service is not None:
        try:
            custom_nodes = [
                dict(n)
                for n in scratchpad_service.list_taxonomy_nodes(active_only=True)
                if n.get("is_custom")
            ]
        except Exception:
            custom_nodes = []
    elif conn is not None:
        try:
            custom_nodes = [
                dict(n)
                for n in list_taxonomy_nodes(conn, active_only=True)
                if n.get("is_custom")
            ]
        except Exception:
            custom_nodes = []

    if guideit_bridge_service is not None:
        loaded = guideit_bridge_service.load_taxonomy()
        return (
            guideit_bridge_service.to_selector_nodes(loaded, custom_nodes=custom_nodes),
            loaded.mode,
            loaded,
        )

    if scratchpad_service is not None:
        try:
            db_nodes = scratchpad_service.list_taxonomy_nodes(active_only=True)
            if db_nodes:
                return list(db_nodes), "bundled", None
        except Exception:
            pass
    if conn is not None:
        try:
            db_nodes = list_taxonomy_nodes(conn, active_only=True)
            if db_nodes:
                return list(db_nodes), "bundled", None
        except Exception:
            pass
    return None, "bundled", None


def _build_combined_suggestions(
    *,
    title: str,
    body_text: str,
    conn: Any,
    loaded_tax: Any,
    max_per_axis: int = 2,
) -> dict[str, list[dict[str, object]]]:
    base = suggest_taxonomy_for_text(title=title, body=body_text, conn=conn, max_per_axis=max_per_axis)
    combined_text = f"{title or ''}\n{body_text or ''}".strip()
    if loaded_tax is not None and combined_text:
        plat_ids = suggest_platform_tags(combined_text, loaded_tax.platform_tags, max_results=2)
        if plat_ids:
            plat_by_id = {p.id: p for p in loaded_tax.platform_tags}
            base["platform"] = [
                {
                    "slug": pid,
                    "axis": "platform",
                    "label": plat_by_id[pid].label,
                    "confidence": 0.85,
                    "score": 3.0,
                }
                for pid in plat_ids
                if pid in plat_by_id
            ]
        dom_ids = suggest_domain_tags(combined_text, loaded_tax.domain_tags, max_results=4)
        if dom_ids:
            dom_by_id = {d.id: d for d in loaded_tax.domain_tags}
            base["domain"] = [
                {
                    "slug": did,
                    "axis": "domain",
                    "label": dom_by_id[did].label,
                    "parent_slug": dom_by_id[did].domain_id,
                    "confidence": 0.85,
                    "score": 3.0,
                }
                for did in dom_ids
                if did in dom_by_id
            ]
    return base


class ArchiveTaxonomyDialog(QDialog):
    """Compact 1280×720-friendly keyboard-first modal intercepting single-ticket archive."""

    OUTCOME_CANCEL = 0
    OUTCOME_ARCHIVE_WITH_TAGS = 1
    OUTCOME_ARCHIVE_WITHOUT_TAGS = 2

    def __init__(
        self,
        *,
        ticket_id: int | None = None,
        ticket_number: str = "",
        client_name: str = "",
        title: str = "",
        body_text: str = "",
        conn: Any = None,
        scratchpad_service: Any = None,
        guideit_bridge_service: GuideITBridgeService | None = None,
        nodes: Sequence[dict[str, object]] | None = None,
        saved_tags: Sequence[dict[str, object] | str] | None = None,
        suggestions: dict[str, list[dict[str, object]]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ticket_id = int(ticket_id) if ticket_id is not None else None
        self._conn = conn
        self._scratchpad_service = scratchpad_service
        self._guideit_bridge_service = guideit_bridge_service
        self._title_text = title or ""
        self._body_text = body_text or ""
        self.outcome = self.OUTCOME_CANCEL
        self._extra_selector_nodes: list[dict[str, object]] = []

        self.setWindowTitle("Archive Ticket — Categorize & Tag")
        self.setModal(True)
        self.setMinimumWidth(720)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(6)

        self.summary_label = QLabel(_format_ticket_summary(ticket_number, client_name, title), self)
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            "font-weight: 700; font-size: 12px; color: #f8fafc; "
            "background-color: rgba(18, 27, 46, 0.72); "
            "border: 1px solid rgba(56, 189, 248, 0.28); "
            "border-radius: 6px; padding: 5px 9px;"
        )
        root.addWidget(self.summary_label)

        resolved_nodes, tax_mode, loaded_tax = _resolve_selector_nodes_and_mode(
            nodes=nodes,
            conn=conn,
            scratchpad_service=scratchpad_service,
            guideit_bridge_service=guideit_bridge_service,
        )
        if resolved_nodes is not None:
            self._extra_selector_nodes = list(resolved_nodes)

        self.tag_picker = TaxonomyTagPickerWidget(
            nodes=resolved_nodes,
            conn=conn,
            taxonomy_mode=tax_mode,
            parent=self,
        )
        self.pill_selector = self.tag_picker
        auto_sug = (
            suggestions
            if suggestions is not None
            else _build_combined_suggestions(
                title=self._title_text,
                body_text=self._body_text,
                conn=conn,
                loaded_tax=loaded_tax,
                max_per_axis=2,
            )
        )

        # Pre-fill tags saved from Edit Ticket Metadata and only auto-suggest missing axes
        existing_saved: list[dict[str, object] | str]
        if saved_tags is not None:
            existing_saved = list(saved_tags)
        elif self._ticket_id is not None and scratchpad_service is not None:
            try:
                existing_saved = list(scratchpad_service.get_ticket_taxonomy(self._ticket_id))
            except Exception:
                existing_saved = []
        elif self._ticket_id is not None and conn is not None:
            try:
                existing_saved = list(get_ticket_taxonomy(conn, self._ticket_id))
            except Exception:
                existing_saved = []
        else:
            existing_saved = []

        if existing_saved:
            saved_ids: list[str] = []
            covered_axes: set[str] = set()
            for entry in existing_saved:
                if isinstance(entry, str):
                    slug_val = entry.strip()
                    node_meta = self.tag_picker._nodes_by_slug.get(slug_val, {})
                    axis_val = str(node_meta.get("axis", "")).strip()
                else:
                    slug_val = str(entry.get("slug", "")).strip()
                    axis_val = str(entry.get("axis", "")).strip()
                    if not axis_val:
                        node_meta = self.tag_picker._nodes_by_slug.get(slug_val, {})
                        axis_val = str(node_meta.get("axis", "")).strip()
                if slug_val and slug_val not in saved_ids:
                    saved_ids.append(slug_val)
                if axis_val:
                    covered_axes.add(axis_val)

            new_suggested_ids: list[str] = []
            for axis_key in ("platform", "domain", "symptom", "resolution"):
                if axis_key in covered_axes:
                    continue
                limit = 2 if axis_key == "platform" else 1
                for item in (auto_sug.get(axis_key) or ())[:limit]:
                    sid = str(item.get("slug", "")).strip()
                    if sid and sid not in saved_ids and sid not in new_suggested_ids:
                        new_suggested_ids.append(sid)

            self.tag_picker.set_initial_state(saved_ids, new_suggested_ids)
        else:
            suggested_ids: list[str] = []
            for axis_key in ("platform", "domain", "symptom", "resolution"):
                limit = 2 if axis_key == "platform" else 1
                for item in (auto_sug.get(axis_key) or ())[:limit]:
                    sid = str(item.get("slug", "")).strip()
                    if sid and sid not in suggested_ids:
                        suggested_ids.append(sid)
            self.tag_picker.set_initial_state((), suggested_ids)

        root.addWidget(self.tag_picker)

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

    def extra_selector_nodes(self) -> list[dict[str, object]]:
        """Return selector node metadata so live GuideIT subjects register cleanly on save."""
        return list(self._extra_selector_nodes)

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
        conn: Any = None,
        scratchpad_service: Any = None,
        guideit_bridge_service: GuideITBridgeService | None = None,
        nodes: Sequence[dict[str, object]] | None = None,
        saved_tags: Sequence[dict[str, object] | str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ticket_id = int(ticket_id)
        self._conn = conn
        self._scratchpad_service = scratchpad_service
        self._guideit_bridge_service = guideit_bridge_service
        self._title_text = title or ""
        self._body_text = body_text or ""
        self.custom_tags_changed: bool = False
        self._extra_selector_nodes: list[dict[str, object]] = []

        self.setWindowTitle("Edit Ticket Taxonomy Tags")
        self.setModal(True)
        self.setMinimumWidth(720)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(6)

        header_bar = QHBoxLayout()
        header_bar.setSpacing(8)
        self.summary_label = QLabel(_format_ticket_summary(ticket_number, client_name, title), self)
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            "font-weight: 700; font-size: 12px; color: #f8fafc; "
            "background-color: rgba(18, 27, 46, 0.72); "
            "border: 1px solid rgba(56, 189, 248, 0.28); "
            "border-radius: 6px; padding: 5px 9px;"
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
        bar_outer.setContentsMargins(10, 6, 10, 6)
        bar_outer.setSpacing(4)

        bar_row = QHBoxLayout()
        bar_row.setSpacing(6)

        self.add_tag_category = QComboBox(self.add_tag_bar)
        self.add_tag_category.addItem("Platform", "platform")
        self.add_tag_category.addItem("Domain", "domain")
        self.add_tag_category.addItem("Symptom", "symptom")
        self.add_tag_category.addItem("Resolution", "resolution")
        self.add_tag_category.setCurrentIndex(1)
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

        resolved_nodes, tax_mode, loaded_tax = _resolve_selector_nodes_and_mode(
            nodes=nodes,
            conn=conn,
            scratchpad_service=scratchpad_service,
            guideit_bridge_service=guideit_bridge_service,
        )
        self._loaded_tax = loaded_tax
        if resolved_nodes is not None:
            self._extra_selector_nodes = list(resolved_nodes)

        self.tag_picker = TaxonomyTagPickerWidget(
            nodes=resolved_nodes,
            conn=conn,
            taxonomy_mode=tax_mode,
            parent=self,
        )
        self.pill_selector = self.tag_picker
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

    def extra_selector_nodes(self) -> list[dict[str, object]]:
        return list(self._extra_selector_nodes)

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
        if axis not in ("platform", "domain", "symptom", "resolution"):
            self._show_add_tag_error("Please select Platform, Domain, Symptom, or Resolution.")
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
        suggestions = _build_combined_suggestions(
            title=self._title_text,
            body_text=self._body_text,
            conn=self._conn,
            loaded_tax=getattr(self, "_loaded_tax", None),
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
