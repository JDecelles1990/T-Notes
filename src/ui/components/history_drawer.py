"""Collapsible history drawer backed by SQLite FTS5 for searching and restoring tickets."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from src.services.scratchpad_service import ScratchpadService
from src.services.similar_tickets_service import SimilarTicketMatch
from src.ui.components.auto_width_combo import AutoWidthComboBox
from src.ui.components.iridescent_glass_menu import IridescentGlassMenu
from src.ui.components.neon_scrollbar import install_neon_scrollbars


class SimilarTicketCard(QFrame):
    """Compact Dark Neon Glass card displaying a Similar Solved Ticket hit."""

    open_split_requested = Signal(int)
    recap_requested = Signal(str, str)

    def __init__(self, match: SimilarTicketMatch, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.match = match
        self.setObjectName("similarTicketCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            """
            QFrame#similarTicketCard {
                background-color: rgba(15, 23, 42, 0.85);
                border: 1px solid rgba(56, 189, 248, 0.28);
                border-radius: 6px;
            }
            QFrame#similarTicketCard:hover {
                border-color: rgba(56, 189, 248, 0.65);
            }
            """
        )

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(8, 7, 8, 7)
        vbox.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)

        self.lbl_title = QLabel(match.title or f"Ticket #{match.ticket_id}", self)
        self.lbl_title.setWordWrap(True)
        self.lbl_title.setStyleSheet("color: #e2e8f0; font-weight: 700; font-size: 9.5pt; background: transparent;")
        top_row.addWidget(self.lbl_title, 1)

        btn_style = (
            "QToolButton { background-color: #161b22; border: 1px solid #30363d; border-radius: 4px; "
            "color: #c9d1d9; font-size: 11px; padding: 2px; } "
            "QToolButton:hover { background-color: #1e293b; border-color: #38bdf8; color: #ffffff; }"
        )
        self.btn_split = QToolButton(self)
        self.btn_split.setText("◫")
        self.btn_split.setFixedSize(24, 22)
        self.btn_split.setToolTip("Open in Split View")
        self.btn_split.setStyleSheet(btn_style)
        self.btn_split.clicked.connect(self._on_split_clicked)
        top_row.addWidget(self.btn_split)

        self.btn_recap = QToolButton(self)
        self.btn_recap.setText("✨")
        self.btn_recap.setFixedSize(24, 22)
        self.btn_recap.setToolTip("2-Bullet Fix Recap (Ollama / Offline Checklist)")
        self.btn_recap.setStyleSheet(btn_style)
        self.btn_recap.clicked.connect(lambda: self.recap_requested.emit(self.match.ticket_id, self.match.title))
        top_row.addWidget(self.btn_recap)
        vbox.addLayout(top_row)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(4)
        date_text = (match.updated_at or "")[:16] or "Archived"
        self.lbl_date = QLabel(f"📅 {date_text}", self)
        self.lbl_date.setStyleSheet("color: #94a3b8; font-size: 8pt; background: transparent;")
        meta_row.addWidget(self.lbl_date)

        reason_colors = {
            "Entity": ("#fde68a", "rgba(245, 158, 11, 0.18)", "rgba(251, 191, 36, 0.50)"),
            "FTS5": ("#7dd3fc", "rgba(56, 189, 248, 0.16)", "rgba(56, 189, 248, 0.45)"),
            "Semantic": ("#c4b5fd", "rgba(139, 92, 246, 0.18)", "rgba(167, 139, 250, 0.48)"),
            "RESOLVED": ("#86efac", "rgba(34, 197, 94, 0.18)", "rgba(74, 222, 128, 0.48)"),
        }
        for reason in match.match_reasons:
            fg, bg, bd = reason_colors.get(
                reason,
                ("#cbd5e1", "rgba(148, 163, 184, 0.14)", "rgba(148, 163, 184, 0.35)"),
            )
            pill = QLabel(reason, self)
            pill.setStyleSheet(
                f"color: {fg}; background-color: {bg}; border: 1px solid {bd}; "
                "border-radius: 7px; padding: 0px 5px; font-size: 7.5pt; font-weight: 700;"
            )
            meta_row.addWidget(pill)
        meta_row.addStretch(1)
        vbox.addLayout(meta_row)

        snippet_text = (match.snippet or "").strip() or "No preview available."
        self.lbl_snippet = QLabel(snippet_text, self)
        self.lbl_snippet.setWordWrap(True)
        self.lbl_snippet.setMaximumHeight(36)
        self.lbl_snippet.setStyleSheet("color: #cbd5e1; font-size: 8.5pt; background: transparent;")
        vbox.addWidget(self.lbl_snippet)

        self.lbl_recap = QLabel("", self)
        self.lbl_recap.setWordWrap(True)
        self.lbl_recap.setVisible(False)
        self.lbl_recap.setStyleSheet(
            "color: #bae6fd; background-color: rgba(14, 116, 144, 0.22); "
            "border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 4px; "
            "padding: 5px 6px; font-size: 8.5pt;"
        )
        vbox.addWidget(self.lbl_recap)

    def _on_split_clicked(self) -> None:
        try:
            tid = int(self.match.ticket_id)
        except (TypeError, ValueError):
            return
        self.open_split_requested.emit(tid)

    def set_recap_loading(self) -> None:
        self.lbl_recap.setText("⏳ Summarizing resolution...")
        self.lbl_recap.setVisible(True)

    def set_recap(self, summary_text: str, engine: str) -> None:
        badge = "Ollama" if engine == "ollama" else "Offline Checklist"
        self.lbl_recap.setText(f"[{badge}]\n{summary_text}")
        self.lbl_recap.setVisible(True)


class HistoryDrawer(QDockWidget):
    """Side drawer for viewing, searching, and restoring archived tickets."""

    restore_requested = Signal(int)        # Emits scratchpad_id
    split_restore_requested = Signal(int)  # Emits scratchpad_id to restore in split view
    delete_requested = Signal(int)         # Emits scratchpad_id
    similar_mode_activated = Signal()
    similar_refresh_requested = Signal()
    recap_requested = Signal(str, str)     # Emits (ticket_id, title)

    def __init__(self, scratchpad_service: ScratchpadService, parent: Optional[QWidget] = None):
        super().__init__("Ticket Archive & History", parent)
        self.scratchpad_service = scratchpad_service
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable)
        self.setMinimumWidth(280)

        self._setup_ui()
        self.refresh_list()

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles HistoryDrawer headers, engine badge, and similar cards for 'dark' or 'light'."""
        from src.core.theme_tokens import get_theme_tokens

        t = get_theme_tokens(theme_mode)
        if hasattr(self, "lbl_related_header"):
            self.lbl_related_header.setStyleSheet(f"color: {t.text_heading}; font-weight: bold; margin-top: 4px;")
        if hasattr(self, "lbl_similar_engine"):
            self.lbl_similar_engine.setStyleSheet(
                f"color: {t.info_text}; background-color: {t.info_bg}; "
                f"border: 1px solid {t.info_border}; border-radius: 4px; "
                "padding: 2px 6px; font-size: 8pt; font-weight: 600;"
            )
        if hasattr(self, "lbl_similar_count"):
            self.lbl_similar_count.setStyleSheet(f"color: {t.text_secondary}; font-size: 8.5pt; font-weight: 600;")
        for card in self.findChildren(SimilarTicketCard):
            card.setStyleSheet(
                f"SimilarTicketCard {{ background-color: {t.card_bg_hex}; border: 1px solid {t.border}; border-radius: 6px; }}"
            )
            if hasattr(card, "lbl_title"):
                card.lbl_title.setStyleSheet(f"color: {t.text_primary}; font-weight: 700; font-size: 9.5pt; background: transparent;")
            if hasattr(card, "lbl_date"):
                card.lbl_date.setStyleSheet(f"color: {t.text_secondary}; font-size: 8pt; background: transparent;")
            if hasattr(card, "lbl_snippet"):
                card.lbl_snippet.setStyleSheet(f"color: {t.text_secondary}; font-size: 8.5pt; background: transparent;")

    def sizeHint(self) -> QSize:
        """Provides an ergonomic default width so ticket previews and tags are not truncated."""
        return QSize(380, 600)

    def _setup_ui(self) -> None:
        container = QWidget(self)
        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(10, 10, 10, 10)
        root_layout.setSpacing(8)

        # Compact two-pill mode switch: 🕰️ History vs 🧭 Similar
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(6)

        pill_style = """
            QPushButton {
                background-color: #111a2d;
                color: #94a3b8;
                border: 1px solid #24324d;
                border-radius: 12px;
                padding: 4px 10px;
                font-size: 8.5pt;
                font-weight: 700;
            }
            QPushButton:hover {
                border-color: #38bdf8;
                color: #e2e8f0;
            }
            QPushButton:checked {
                background-color: rgba(56, 189, 248, 0.22);
                border-color: #38bdf8;
                color: #7dd3fc;
            }
        """
        self.btn_mode_history = QPushButton("🕰️ History", container)
        self.btn_mode_history.setCheckable(True)
        self.btn_mode_history.setChecked(True)
        self.btn_mode_history.setStyleSheet(pill_style)

        self.btn_mode_similar = QPushButton("🧭 Similar", container)
        self.btn_mode_similar.setCheckable(True)
        self.btn_mode_similar.setToolTip("Similar Solved Tickets (Ctrl+Alt+S)")
        self.btn_mode_similar.setStyleSheet(pill_style)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self.btn_mode_history)
        self._mode_group.addButton(self.btn_mode_similar)
        self.btn_mode_history.clicked.connect(lambda: self.set_mode("history"))
        self.btn_mode_similar.clicked.connect(lambda: self.set_mode("similar"))

        mode_row.addWidget(self.btn_mode_history, 1)
        mode_row.addWidget(self.btn_mode_similar, 1)
        root_layout.addLayout(mode_row)

        self.mode_stack = QStackedWidget(container)
        root_layout.addWidget(self.mode_stack, 1)

        # Page 0: Existing History Archive List
        history_page = QWidget(self.mode_stack)
        layout = QVBoxLayout(history_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # FTS5 Search Box
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("🔍 Search tickets, clients, notes...")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.textChanged.connect(self._on_search_changed)
        layout.addWidget(self.txt_search)

        # Compact Taxonomy Tag Filter (Platform + Domain/Subject + legacy alias support)
        self.combo_tag_filter = AutoWidthComboBox()
        self.combo_tag_filter.setBaseToolTip("Filter archived tickets by Platform, Domain/Subject, or legacy tag")
        self.combo_tag_filter.currentIndexChanged.connect(lambda _idx: self.refresh_list())
        layout.addWidget(self.combo_tag_filter)
        self.reload_tag_filter()

        # List of tickets
        self.list_tickets = QListWidget()
        self.list_tickets.setTextElideMode(Qt.TextElideMode.ElideNone)
        install_neon_scrollbars(
            self.list_tickets,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.list_tickets.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list_tickets.itemSelectionChanged.connect(self._update_button_states)
        self.list_tickets.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list_tickets.customContextMenuRequested.connect(self._on_history_context_menu)
        layout.addWidget(self.list_tickets)

        # Action Buttons
        btn_layout = QHBoxLayout()
        self.btn_restore = QPushButton("Restore Tab")
        self.btn_restore.setEnabled(False)
        self.btn_restore.setToolTip("Re-open ticket as an active tab")
        self.btn_restore.clicked.connect(self._on_restore_clicked)

        self.btn_delete = QPushButton("Delete")
        self.btn_delete.setObjectName("btnDanger")
        self.btn_delete.setEnabled(False)
        self.btn_delete.setToolTip("Permanently delete ticket and images")
        self.btn_delete.clicked.connect(self._on_delete_clicked)

        btn_layout.addWidget(self.btn_restore)
        btn_layout.addWidget(self.btn_delete)
        layout.addLayout(btn_layout)

        # Related Past Notes (Semantic Embedding Cosine Matches)
        self.lbl_related_header = QLabel("🔗 Related Past Notes")
        self.lbl_related_header.setStyleSheet("color: #7dd3fc; font-weight: bold; margin-top: 4px;")
        layout.addWidget(self.lbl_related_header)

        self.list_related = QListWidget()
        self.list_related.setTextElideMode(Qt.TextElideMode.ElideNone)
        install_neon_scrollbars(
            self.list_related,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.list_related.setMinimumHeight(80)
        self.list_related.setMaximumHeight(150)
        self.list_related.itemDoubleClicked.connect(self._on_related_double_clicked)
        self.list_related.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list_related.customContextMenuRequested.connect(self._on_related_context_menu)
        layout.addWidget(self.list_related)

        self.mode_stack.addWidget(history_page)

        # Page 1: 🧭 Similar Solved Tickets
        self.similar_page = QWidget(self.mode_stack)
        sim_layout = QVBoxLayout(self.similar_page)
        sim_layout.setContentsMargins(0, 0, 0, 0)
        sim_layout.setSpacing(6)

        sim_header = QHBoxLayout()
        sim_header.setContentsMargins(0, 0, 0, 0)
        sim_header.setSpacing(6)

        self.lbl_similar_engine = QLabel("Offline FTS5", self.similar_page)
        self.lbl_similar_engine.setStyleSheet(
            "color: #7dd3fc; background-color: rgba(56, 189, 248, 0.16); "
            "border: 1px solid rgba(56, 189, 248, 0.45); border-radius: 8px; "
            "padding: 2px 7px; font-size: 8pt; font-weight: 700;"
        )
        sim_header.addWidget(self.lbl_similar_engine)

        self.lbl_similar_count = QLabel("0 matches", self.similar_page)
        self.lbl_similar_count.setStyleSheet("color: #94a3b8; font-size: 8.5pt; font-weight: 600;")
        sim_header.addWidget(self.lbl_similar_count)
        sim_header.addStretch(1)

        self.btn_similar_refresh = QToolButton(self.similar_page)
        self.btn_similar_refresh.setText("🔄")
        self.btn_similar_refresh.setFixedSize(26, 24)
        self.btn_similar_refresh.setToolTip("Refresh Similar Solved Tickets")
        self.btn_similar_refresh.clicked.connect(self.similar_refresh_requested.emit)
        sim_header.addWidget(self.btn_similar_refresh)
        sim_layout.addLayout(sim_header)

        self.similar_scroll = QScrollArea(self.similar_page)
        self.similar_scroll.setWidgetResizable(True)
        self.similar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        install_neon_scrollbars(
            self.similar_scroll,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.similar_cards_container = QWidget(self.similar_scroll)
        self.similar_cards_layout = QVBoxLayout(self.similar_cards_container)
        self.similar_cards_layout.setContentsMargins(0, 0, 2, 0)
        self.similar_cards_layout.setSpacing(6)
        self.similar_cards_layout.addStretch(1)
        self.similar_scroll.setWidget(self.similar_cards_container)
        sim_layout.addWidget(self.similar_scroll, 1)

        self._similar_cards: dict[str, SimilarTicketCard] = {}
        self.mode_stack.addWidget(self.similar_page)
        self.render_similar_matches([])

        self.set_related_notes([])
        self.setWidget(container)

    @property
    def is_similar_mode(self) -> bool:
        return self.mode_stack.currentIndex() == 1

    def set_mode(self, mode: str) -> None:
        target_similar = str(mode).lower() == "similar"
        self.btn_mode_similar.blockSignals(True)
        self.btn_mode_history.blockSignals(True)
        try:
            self.btn_mode_similar.setChecked(target_similar)
            self.btn_mode_history.setChecked(not target_similar)
        finally:
            self.btn_mode_similar.blockSignals(False)
            self.btn_mode_history.blockSignals(False)
        self.mode_stack.setCurrentIndex(1 if target_similar else 0)
        if target_similar:
            self.similar_mode_activated.emit()

    def set_similar_loading(self, loading: bool) -> None:
        if loading:
            self.lbl_similar_count.setText("Searching...")
            self.btn_similar_refresh.setEnabled(False)
        else:
            self.btn_similar_refresh.setEnabled(True)

    def render_similar_matches(self, matches: List[SimilarTicketMatch]) -> None:
        """Populates the 🧭 Similar view with compact Dark Neon Glass match cards."""
        self.btn_similar_refresh.setEnabled(True)
        self._similar_cards.clear()
        while self.similar_cards_layout.count() > 1:
            item = self.similar_cards_layout.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.hide()
                w.deleteLater()

        count = len(matches)
        self.lbl_similar_count.setText(f"{count} {'match' if count == 1 else 'matches'}")
        if matches and matches[0].mode == "hybrid_rrf":
            self.lbl_similar_engine.setText("Hybrid RRF")
        else:
            self.lbl_similar_engine.setText("Offline FTS5")

        if not matches:
            empty_lbl = QLabel(
                "No similar solved tickets found yet.\nAdd details to the active ticket or click 🔄.",
                self.similar_cards_container,
            )
            empty_lbl.setWordWrap(True)
            empty_lbl.setStyleSheet("color: #94a3b8; font-size: 8.5pt; padding: 8px;")
            self.similar_cards_layout.insertWidget(0, empty_lbl)
            return

        for match in matches:
            card = SimilarTicketCard(match, self.similar_cards_container)
            card.open_split_requested.connect(self.split_restore_requested.emit)
            card.recap_requested.connect(self._on_card_recap_requested)
            self._similar_cards[match.ticket_id] = card
            self.similar_cards_layout.insertWidget(self.similar_cards_layout.count() - 1, card)

    def _on_card_recap_requested(self, ticket_id: str, title: str) -> None:
        card = self._similar_cards.get(ticket_id)
        if card is not None:
            card.set_recap_loading()
        self.recap_requested.emit(ticket_id, title)

    def set_card_recap(self, ticket_id: str, summary_text: str, engine: str) -> None:
        card = self._similar_cards.get(str(ticket_id))
        if card is not None:
            card.set_recap(summary_text, engine)

    def reload_tag_filter(self) -> None:
        """Populates the compact Platform + Domain/Subject tag filter dropdown."""
        if not hasattr(self, "combo_tag_filter"):
            return
        previous = self.combo_tag_filter.currentData()
        self.combo_tag_filter.blockSignals(True)
        self.combo_tag_filter.clear()
        self.combo_tag_filter.addItem("All Tags", None)
        try:
            nodes = self.scratchpad_service.list_taxonomy_nodes(active_only=True)
        except Exception:
            nodes = []
        for axis, prefix in (("platform", "Platform: "), ("domain", "Domain: ")):
            for node in nodes:
                if node.get("axis") != axis:
                    continue
                slug = str(node.get("slug", ""))
                label = str(node.get("label", slug))
                self.combo_tag_filter.addItem(f"{prefix}{label}", slug)
        restore_idx = self.combo_tag_filter.findData(previous)
        self.combo_tag_filter.setCurrentIndex(restore_idx if restore_idx >= 0 else 0)
        self.combo_tag_filter.blockSignals(False)
        self.combo_tag_filter.recalculate_popup_width()
        self.combo_tag_filter._sync_tooltip()

    def refresh_list(self) -> None:
        """Fetches archived tickets or runs the current search query + optional tag filter."""
        query = self.txt_search.text().strip()
        selected_tag = self.combo_tag_filter.currentData() if hasattr(self, "combo_tag_filter") else None
        if query:
            tickets = self.scratchpad_service.search_tickets(
                query,
                status="archived",
                taxonomy_slug=selected_tag or None,
            )
        else:
            tickets = self.scratchpad_service.get_archived_tickets(
                taxonomy_slug=selected_tag or None,
            )

        self.list_tickets.clear()
        for t in tickets:
            item = QListWidgetItem()
            t_num = t.get("ticket_number", "")
            client = t.get("client_name", "")
            title = t.get("title", "")
            date_str = str(t.get("archived_at") or t.get("updated_at", ""))[:16]
            elapsed = t.get("elapsed_seconds", 0) or 0
            time_tag = f"⏱️ {elapsed // 60}m | " if elapsed > 0 else ""

            header = f"#{t_num}"
            if client:
                header += f" — {client}"
            if title:
                header += f" ({title})"

            matched_shot = bool(t.get("matched_in_screenshot"))
            shot_badge = " | 🖼️ Screenshot Match" if matched_shot else ""
            ocr_snip = str(t.get("ocr_snippet", "") or "").strip()
            if matched_shot and ocr_snip:
                first_line = ocr_snip
            else:
                first_line = self.scratchpad_service.format_preview_snippet(t, max_len=60) or "Empty note"

            tag_labels: list[str] = []
            tid_val = t.get("id")
            if tid_val is not None:
                try:
                    tag_rows = self.scratchpad_service.get_ticket_taxonomy(int(tid_val))
                    tag_labels = [str(r.get("label", "")).strip() for r in tag_rows if r.get("label")]
                except Exception:
                    tag_labels = []
            tooltip_text = (
                f"Ticket: #{t_num}\n"
                f"Client: {client or 'N/A'}\n"
                f"Title: {title or 'N/A'}\n"
                f"Created: {t.get('created_at', 'N/A')}\n"
                f"Archived: {t.get('archived_at') or t.get('updated_at', 'N/A')}\n"
                f"Troubleshooting Time: {elapsed}s"
            )
            if tag_labels:
                tooltip_text += f"\nTags: {' · '.join(tag_labels)}"
            item.setText(f"{header}\n{time_tag}📅 {date_str}{shot_badge} | {first_line}")
            item.setToolTip(tooltip_text)
            item.setData(Qt.UserRole, t.get("id"))
            self.list_tickets.addItem(item)

        self._update_button_states()

    def _on_search_changed(self, text: str) -> None:
        self.refresh_list()

    def _update_button_states(self) -> None:
        has_selection = bool(self.list_tickets.selectedItems())
        self.btn_restore.setEnabled(has_selection)
        self.btn_delete.setEnabled(has_selection)

    def _get_selected_ticket_id(self) -> Optional[int]:
        selected = self.list_tickets.selectedItems()
        if selected:
            return selected[0].data(Qt.UserRole)
        return None

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        ticket_id = item.data(Qt.UserRole)
        if ticket_id is not None:
            self.restore_requested.emit(ticket_id)

    def _on_restore_clicked(self) -> None:
        ticket_id = self._get_selected_ticket_id()
        if ticket_id is not None:
            self.restore_requested.emit(ticket_id)

    def _on_delete_clicked(self) -> None:
        ticket_id = self._get_selected_ticket_id()
        if ticket_id is None:
            return

        res = QMessageBox.warning(
            self,
            "Confirm Permanent Deletion",
            "Are you sure you want to permanently delete this archived ticket and all its embedded images?\nThis action cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if res == QMessageBox.Yes:
            self.delete_requested.emit(ticket_id)

    def _on_history_context_menu(self, pos) -> None:
        """Displays rich context menu for archived tickets."""
        item = self.list_tickets.itemAt(pos)
        if not item:
            return
        ticket_id = item.data(Qt.UserRole)
        if ticket_id is None:
            return

        menu = IridescentGlassMenu(parent=self)
        act_restore = menu.addAction("Restore Tab")
        act_restore.triggered.connect(lambda: self.restore_requested.emit(ticket_id))

        act_split = menu.addAction("◫ Open in Side-by-Side Split")
        act_split.triggered.connect(lambda: self.split_restore_requested.emit(ticket_id))

        menu.addSeparator()

        act_delete = menu.addAction("Delete Permanently")
        act_delete.triggered.connect(self._on_delete_clicked)

        try:
            menu.exec(self.list_tickets.mapToGlobal(pos))
        finally:
            menu.deleteLater()

    def set_related_notes(self, hits: List[Any]) -> None:
        """Populates the Related Past Notes list from semantic similarity hits."""
        self.list_related.clear()
        if not hits:
            placeholder = QListWidgetItem("No indexed semantic matches yet.")
            placeholder.setFlags(Qt.NoItemFlags)
            self.list_related.addItem(placeholder)
            return

        for hit in hits:
            t_num = getattr(hit, "ticket_number", "")
            client = getattr(hit, "client_name", "")
            title = getattr(hit, "title", "")
            score = float(getattr(hit, "score", 0.0))
            pct = int(round(score * 100))
            label = f"#{t_num}" if t_num else f"Note {getattr(hit, 'scratchpad_id', '')}"
            if client:
                label += f" — {client}"
            if title:
                label += f" ({title})"
            item = QListWidgetItem(f"{pct}% | {label}")
            item.setToolTip(f"Similarity: {score:.2f} | Status: {getattr(hit, 'status', '')}")
            item.setData(Qt.UserRole, getattr(hit, "scratchpad_id", None))
            self.list_related.addItem(item)

    def _on_related_double_clicked(self, item: QListWidgetItem) -> None:
        ticket_id = item.data(Qt.UserRole)
        if ticket_id is not None:
            self.restore_requested.emit(int(ticket_id))

    def _on_related_context_menu(self, pos) -> None:
        item = self.list_related.itemAt(pos)
        if not item:
            return
        ticket_id = item.data(Qt.UserRole)
        if ticket_id is None:
            return
        menu = IridescentGlassMenu(parent=self)
        act_open = menu.addAction("Open / Restore Tab")
        act_open.triggered.connect(lambda: self.restore_requested.emit(int(ticket_id)))
        act_split = menu.addAction("◫ Open in Side-by-Side Split")
        act_split.triggered.connect(lambda: self.split_restore_requested.emit(int(ticket_id)))
        try:
            menu.exec(self.list_related.mapToGlobal(pos))
        finally:
            menu.deleteLater()


