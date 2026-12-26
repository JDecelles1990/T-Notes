"""Full-page master-detail History Search workspace backed by SQLite FTS5."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
import html
import re
import sys
from typing import Any, Callable, Sequence
import unicodedata

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QGuiApplication,
    QKeySequence,
    QShortcut,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.database.history_fts import (
    HistorySearchResult,
    _get_main_db_file,
    get_history_ticket,
    get_ticket_taxonomy,
    list_history_clients,
    list_taxonomy_nodes,
    persist_taxonomy_assignments,
    sanitize_fts5_query,
    search_history,
)
from src.database.semantic_search import (
    DatabaseError,
    EmbeddingIndexWorker,
    EmbeddingProvider,
    OllamaEmbeddingProvider,
    QueryEmbeddingWorker,
    get_semantic_settings,
    has_indexed_embeddings,
    search_history_hybrid,
)
from src.services.snippet_sanitizer import sanitize_snippet_html
from src.ui.components.active_ticket_sidebar import ActiveTicketSidebar
from src.ui.components.auto_width_combo import AutoWidthComboBox
from src.ui.components.editor import TechPadEditor
from src.ui.components.flow_layout import FlowLayout
from src.ui.components.neon_scrollbar import install_neon_scrollbars
from src.ui.components.panel_transition import PanelWidthTransition
from src.ui.dialogs.archive_taxonomy_dialog import (
    EditTicketTaxonomyDialog,
)
from src.ui.dialogs.semantic_settings_dialog import SemanticSettingsDialog

# Expose as top-level `history_search_page` as well so direct imports work identically.
sys.modules.setdefault("history_search_page", sys.modules[__name__])

_RESULT_ROLE = Qt.ItemDataRole.UserRole + 1
_QUERY_TOKEN_RE = re.compile(r'"([^"]+)"|(\S+)')
_RAW_SNIPPET_HTML_RE = re.compile(
    r"<(?!/?b\b)(?:!DOCTYPE|head|style|script|p|div|span|img|a|br|hr|ul|ol|li|table|tr|td|th|font|html|body)\b",
    re.IGNORECASE,
)


def _extract_highlight_terms(raw_query: str) -> list[str]:
    """Pull searchable terms out of the query string for preview highlighting."""
    terms: list[str] = []
    for phrase, token in _QUERY_TOKEN_RE.findall(raw_query or ""):
        if not phrase and token == "OR":
            continue
        candidate = (phrase or token).strip('"').strip()
        if any(ch.isalnum() for ch in candidate):
            terms.append(candidate)
    return terms


def _strip_accents_with_map(text: str) -> tuple[str, list[int]]:
    """Return (lowercased_ascii_folded_text, index_map) for accent-insensitive offset mapping."""
    norm_chars: list[str] = []
    idx_map: list[int] = []
    for orig_idx, ch in enumerate(text):
        decomposed = unicodedata.normalize("NFKD", ch)
        for part in decomposed:
            if unicodedata.category(part) != "Mn":
                norm_chars.append(part.lower())
                idx_map.append(orig_idx)
    return "".join(norm_chars), idx_map


class HistoryItemDelegate(QStyledItemDelegate):
    """Renders compact multi-line rich-text result cards with taxonomy badges and FTS5 snippets."""

    _PADDING_X = 10
    _PADDING_Y = 7

    def __init__(
        self,
        parent: QWidget | None = None,
        label_lookup: Callable[[str], str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._label_lookup = label_lookup

    def _build_document(self, option: QStyleOptionViewItem, result: HistorySearchResult) -> QTextDocument:
        doc = QTextDocument()
        doc.setDefaultFont(option.font)
        doc.setDocumentMargin(0)

        date_short = (result.archived_at or "")[:10]
        client_part = f" · {html.escape(result.client)}" if result.client else ""
        match_badge = ""
        m_type = getattr(result, "match_type", "exact")
        is_light = getattr(self, "_theme_mode", "dark") == "light"
        if m_type == "both":
            match_badge = (
                " &nbsp;<span style='background-color:#EDE9FE; color:#5B21B6; "
                "padding:0px 4px; border-radius:3px; font-size:10px;'>Hybrid</span>"
                if is_light
                else " &nbsp;<span style='background-color:rgba(167,139,250,0.22); color:#ddd6fe; "
                "padding:0px 4px; border-radius:3px; font-size:10px;'>Hybrid</span>"
            )
        elif m_type == "semantic":
            match_badge = (
                " &nbsp;<span style='background-color:#D1FAE5; color:#065F46; "
                "padding:0px 4px; border-radius:3px; font-size:10px;'>Semantic</span>"
                if is_light
                else " &nbsp;<span style='background-color:rgba(16,185,129,0.22); color:#6ee7b7; "
                "padding:0px 4px; border-radius:3px; font-size:10px;'>Semantic</span>"
            )
        screenshot_badge = ""
        if getattr(result, "matched_in_screenshot", False):
            screenshot_badge = (
                " &nbsp;<span style='background-color:#E0F2FE; color:#075985; "
                "border:1px solid #38BDF8; padding:0px 5px; border-radius:4px; "
                "font-size:10px; font-weight:700;'>🖼️ Screenshot Match</span>"
                if is_light
                else " &nbsp;<span style='background-color:rgba(0,240,255,0.18); color:#67e8f9; "
                "border:1px solid rgba(56,189,248,0.45); padding:0px 5px; border-radius:4px; "
                "font-size:10px; font-weight:700;'>🖼️ Screenshot Match</span>"
            )
        header_meta = f"{html.escape(result.ticket_number)}{client_part}{match_badge}{screenshot_badge}"
        title_safe = html.escape(result.title or "(Untitled)")
        raw_snippet = result.snippet_html or ""
        if _RAW_SNIPPET_HTML_RE.search(raw_snippet):
            marked = raw_snippet.replace("<b>", "\x01").replace("</b>", "\x02")
            snippet_safe = sanitize_snippet_html(marked, start_marker="\x01", end_marker="\x02", max_len=160)
        else:
            snippet_safe = raw_snippet

        ocr_snip_html = ""
        raw_ocr_snip = str(getattr(result, "ocr_snippet", "") or "").strip()
        if getattr(result, "matched_in_screenshot", False) and raw_ocr_snip and raw_ocr_snip != raw_snippet:
            if _RAW_SNIPPET_HTML_RE.search(raw_ocr_snip):
                marked_ocr = raw_ocr_snip.replace("<b>", "\x01").replace("</b>", "\x02")
                clean_ocr = sanitize_snippet_html(
                    marked_ocr, start_marker="\x01", end_marker="\x02", max_len=160
                )
            else:
                clean_ocr = raw_ocr_snip
            if clean_ocr:
                ocr_snip_html = (
                    f"<div style='font-size:11.5px; color:#67e8f9; margin-top:2px;'>"
                    f"🖼️ {clean_ocr}</div>"
                )

        tax_badges_html = ""
        if getattr(result, "taxonomy_slugs", ()):
            pills = []
            for slug in result.taxonomy_slugs:
                lbl = html.escape(self._label_lookup(slug) if self._label_lookup else slug)
                pills.append(
                    f"<span style='background-color:rgba(56,189,248,0.14); color:#7dd3fc; "
                    f"padding:1px 5px; border-radius:3px; font-size:10px;'>{lbl}</span>"
                )
            tax_badges_html = f"<div style='margin-top:3px;'>{' &nbsp;'.join(pills)}</div>"

        muted_color = option.palette.placeholderText().color().name()
        text_color = (
            option.palette.highlightedText().color().name()
            if option.state & QStyle.StateFlag.State_Selected
            else option.palette.text().color().name()
        )

        card_html = (
            f"<div style='color:{text_color};'>"
            f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td style='font-size:11px; color:{muted_color};'><b>{header_meta}</b></td>"
            f"<td align='right' style='font-size:11px; color:{muted_color};'>{html.escape(date_short)}</td>"
            f"</tr></table>"
            f"<div style='font-size:13px; margin-top:2px;'><b>{title_safe}</b></div>"
            f"{tax_badges_html}"
            f"<div style='font-size:12px; color:{muted_color}; margin-top:2px;'>{snippet_safe}</div>"
            f"{ocr_snip_html}"
            f"</div>"
        )
        doc.setHtml(card_html)
        avail_width = max(option.rect.width() - (self._PADDING_X * 2), 200)
        doc.setTextWidth(avail_width)
        return doc

    def paint(self, painter, option: QStyleOptionViewItem, index) -> None:
        result: HistorySearchResult | None = index.data(_RESULT_ROLE)
        if result is None:
            super().paint(painter, option, index)
            return

        painter.save()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""

        style = opt.widget.style() if opt.widget else None
        if style:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        doc = self._build_document(opt, result)
        painter.translate(opt.rect.left() + self._PADDING_X, opt.rect.top() + self._PADDING_Y)
        clip = QRectF(0, 0, opt.rect.width() - self._PADDING_X * 2, opt.rect.height() - self._PADDING_Y * 2)

        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.palette = opt.palette
        ctx.clip = clip
        doc.documentLayout().draw(painter, ctx)

        painter.restore()
        painter.save()
        divider = opt.palette.mid().color()
        divider.setAlpha(60)
        painter.setPen(divider)
        painter.drawLine(opt.rect.bottomLeft(), opt.rect.bottomRight())
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        result: HistorySearchResult | None = index.data(_RESULT_ROLE)
        if result is None:
            return super().sizeHint(option, index)
        doc = self._build_document(option, result)
        height = int(doc.size().height()) + (self._PADDING_Y * 2) + 2
        return QSize(option.rect.width(), max(height, 64))


class HistorySearchPage(QWidget):
    """Full-page master-detail search workspace for archived T-Notes tickets."""

    back_requested = Signal()
    restore_requested = Signal(int)
    clone_requested = Signal(int)
    note_modified = Signal(int)
    save_requested = Signal(int)
    send_default_email_requested = Signal()
    edit_template_requested = Signal(object)
    status_message_requested = Signal(str, int)

    _PAGE_SIZE = 100

    def __init__(
        self,
        get_conn: Callable[[], Any],
        parent: QWidget | None = None,
        guideit_bridge_service: Any = None,
    ) -> None:
        super().__init__(parent)
        self._get_conn = get_conn
        self._loaded_count = 0
        self._total_count = 0
        self._current_ticket: dict[str, str | int] | None = None
        self.scratchpad_service = None
        self.image_service = None
        self.guideit_bridge_service = guideit_bridge_service
        self._active_editor: TechPadEditor | None = None
        self._current_ticket_number = ""
        self._taxonomy_labels: dict[str, str] = {}
        self._embedding_provider: EmbeddingProvider | None = None
        self._index_worker: EmbeddingIndexWorker | None = None
        self._reindex_pending = False
        self._active_query_workers: list[QueryEmbeddingWorker] = []
        self._search_generation = 0
        self._cached_query_vec: tuple[str, str, list[float]] | None = None

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(180)
        self._debounce.timeout.connect(self._run_fresh_search)

        self._build_ui()
        self._wire_signals()
        self._init_search_mode_from_settings()

    def apply_theme(self, theme_mode: str) -> None:
        """Updates HistorySearchPage delegate theme and repaints the results viewport."""
        from src.core.theme_tokens import normalize_theme_mode

        mode = normalize_theme_mode(theme_mode)
        self._theme_mode = mode
        if hasattr(self, "results_list") and self.results_list is not None:
            delegate = self.results_list.itemDelegate()
            if delegate is not None:
                delegate._theme_mode = mode  # type: ignore[attr-defined]
            self.results_list.viewport().update()
        if hasattr(self, "ticket_sidebar") and self.ticket_sidebar is not None and hasattr(self.ticket_sidebar, "apply_theme"):
            self.ticket_sidebar.apply_theme(mode)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # --- 2-Row Filter Header (Row 1: Search & Mode, Row 2: Wrapping Filter Dropdowns) ---
        self.filter_header = QWidget(self)
        header_layout = QVBoxLayout(self.filter_header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)

        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(8)

        self.back_btn = QPushButton("← Active Tickets")
        self.back_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.back_btn.setToolTip("Return to active workspace (Esc)")

        self.search_input = QLineEdit()
        self.search_input.setMinimumWidth(220)
        self.search_input.setPlaceholderText(
            'Search archived tickets (e.g. INC-40219, vpn, "blue screen")...'
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.installEventFilter(self)

        self.mode_combo = AutoWidthComboBox()
        self.mode_combo.setMinimumWidth(88)
        self.mode_combo.addItem("Exact", "exact")
        self.mode_combo.addItem("Smart", "smart")
        self.mode_combo.setBaseToolTip("Search mode: Exact FTS5 or Smart Hybrid FTS5 + Embeddings")

        self.semantic_btn = QPushButton("⚙ Semantic")
        self.semantic_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.semantic_btn.setToolTip("Configure local Ollama semantic search & background indexing")

        self.count_label = QLabel("")
        self.count_label.setMinimumWidth(84)
        self.count_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.count_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        search_row.addWidget(self.back_btn)
        search_row.addWidget(self.search_input, stretch=1)
        search_row.addWidget(self.mode_combo)
        search_row.addWidget(self.semantic_btn)
        search_row.addWidget(self.count_label)
        header_layout.addLayout(search_row)

        self.filter_row_widget = QWidget(self.filter_header)
        row_policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row_policy.setHeightForWidth(True)
        self.filter_row_widget.setSizePolicy(row_policy)
        filter_flow = FlowLayout(self.filter_row_widget, margin=0, h_spacing=8, v_spacing=6)

        self.client_combo = AutoWidthComboBox()
        self.client_combo.setMinimumWidth(125)
        self.client_combo.addItem("All Clients", None)
        self.client_combo.setBaseToolTip("Filter archived tickets by Client / Company")

        self.date_combo = AutoWidthComboBox()
        self.date_combo.setMinimumWidth(110)
        self.date_combo.addItem("All Time", None)
        self.date_combo.addItem("Last 7 Days", 7)
        self.date_combo.addItem("Last 30 Days", 30)
        self.date_combo.addItem("Last 90 Days", 90)
        self.date_combo.setBaseToolTip("Filter by archive date window")

        self.platform_combo = AutoWidthComboBox()
        self.platform_combo.setMinimumWidth(120)
        self.platform_combo.addItem("All Platforms", None)
        self.platform_combo.setBaseToolTip("Filter by Platform (Windows, macOS, Linux, Mobile, Cloud/M365)")

        self.domain_combo = AutoWidthComboBox()
        self.domain_combo.setMinimumWidth(130)
        self.domain_combo.addItem("All Domains", None)
        self.domain_combo.setBaseToolTip("Filter by Technical Domain")

        self.symptom_combo = AutoWidthComboBox()
        self.symptom_combo.setMinimumWidth(130)
        self.symptom_combo.addItem("All Symptoms", None)
        self.symptom_combo.setBaseToolTip("Filter by Symptom")

        self.resolution_combo = AutoWidthComboBox()
        self.resolution_combo.setMinimumWidth(135)
        self.resolution_combo.addItem("All Resolutions", None)
        self.resolution_combo.setBaseToolTip("Filter by Resolution")

        self.sort_combo = AutoWidthComboBox()
        self.sort_combo.setMinimumWidth(135)
        self.sort_combo.addItem("Relevance", "relevance")
        self.sort_combo.addItem("Newest Archived", "date")
        self.sort_combo.setBaseToolTip("Sort results by BM25 relevance or newest archive date")

        for combo in (
            self.client_combo,
            self.date_combo,
            self.platform_combo,
            self.domain_combo,
            self.symptom_combo,
            self.resolution_combo,
            self.sort_combo,
        ):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(10)
            combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            filter_flow.addWidget(combo)

        header_layout.addWidget(self.filter_row_widget)
        root.addWidget(self.filter_header)

        # --- Master-Detail Splitter ---
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        # Left Pane: Results List + Load More
        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)

        self.results_list = QListWidget()
        self.results_list.setItemDelegate(
            HistoryItemDelegate(
                self.results_list,
                label_lookup=lambda slug: self._taxonomy_labels.get(slug, slug),
            )
        )
        self.results_list.setUniformItemSizes(False)
        self.results_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        install_neon_scrollbars(
            self.results_list,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.results_list.setSpacing(0)

        self.load_more_btn = QPushButton("Load More")
        self.load_more_btn.setVisible(False)

        left_layout.addWidget(self.results_list, stretch=1)
        left_layout.addWidget(self.load_more_btn)

        # Right Pane: Preview Header + Action Strip + Highlighted Body
        right_pane = QWidget()
        right_layout = QVBoxLayout(right_pane)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(8)

        self.meta_label = QLabel("Select an archived ticket to inspect its notes.")
        self.meta_label.setWordWrap(True)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(6)
        self.copy_all_btn = QPushButton("Copy All")
        self.copy_all_btn.setToolTip("Copy ticket header and full note body to clipboard")
        self.copy_body_btn = QPushButton("Copy Body")
        self.copy_body_btn.setToolTip("Copy ticket note body only to clipboard")
        self.edit_tags_btn = QPushButton("Edit Tags")
        self.edit_tags_btn.setToolTip("Edit or auto-suggest 3-axis taxonomy tags for this archived ticket")
        self.restore_btn = QPushButton("Restore to Active")
        self.restore_btn.setToolTip("Re-open this archived ticket as an active workspace tab")
        self.clone_btn = QPushButton("Clone to New")
        self.clone_btn.setToolTip("Create a fresh active ticket pre-filled from this archived note")
        self.feedback_label = QLabel("")

        for btn in (self.copy_all_btn, self.copy_body_btn, self.edit_tags_btn, self.restore_btn, self.clone_btn):
            btn.setEnabled(False)
            action_bar.addWidget(btn)
        action_bar.addStretch(1)
        action_bar.addWidget(self.feedback_label)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Sunken)

        self.preview_edit = QPlainTextEdit()
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        install_neon_scrollbars(
            self.preview_edit,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.preview_edit.setPlaceholderText("Ticket notes preview...")

        right_layout.addWidget(self.meta_label)
        right_layout.addLayout(action_bar)
        right_layout.addWidget(divider)
        right_layout.addWidget(self.preview_edit, stretch=1)

        self.splitter.addWidget(left_pane)
        self.splitter.addWidget(right_pane)

        # Hidden toggle button kept synchronized with bottom status-bar "Active Ticket" button
        self.ticket_panel_toggle = QToolButton(self)
        self.ticket_panel_toggle.setText("Active Ticket")
        self.ticket_panel_toggle.setToolTip("Show or hide the Active Ticket right pane")
        self.ticket_panel_toggle.setAccessibleName("Toggle active ticket panel in History")
        self.ticket_panel_toggle.setFocusPolicy(Qt.StrongFocus)
        self.ticket_panel_toggle.setCheckable(True)
        self.ticket_panel_toggle.setChecked(False)
        self.ticket_panel_toggle.setVisible(False)

        # Far-Right Pane: Shared Active Ticket Sidebar
        self.ticket_sidebar = ActiveTicketSidebar(
            parent=self.splitter,
            image_service=self.image_service,
            scratchpad_service=self.scratchpad_service,
            min_width=240,
            show_close_button=True,
            lazy_editor=True,
            header_card_style="""
                QWidget#ticketHeaderCard {
                    background-color: rgba(18, 27, 46, 0.68);
                    border: 1px solid rgba(56, 189, 248, 0.28);
                    border-radius: 4px;
                }
            """,
        )
        self.ticket_sidebar.close_requested.connect(lambda: self.ticket_panel_toggle.setChecked(False))
        self.ticket_sidebar.note_modified.connect(self.note_modified.emit)
        self.ticket_sidebar.save_requested.connect(self.save_requested.emit)
        self.ticket_sidebar.status_message_requested.connect(self.status_message_requested.emit)
        self.ticket_sidebar.send_default_email_requested.connect(self.send_default_email_requested.emit)
        self.ticket_sidebar.edit_template_requested.connect(self.edit_template_requested.emit)

        self.ticket_header_card = self.ticket_sidebar.ticket_header_card
        self.lbl_ticket_id = self.ticket_sidebar.lbl_ticket_id
        self.lbl_ticket_client = self.ticket_sidebar.lbl_ticket_client
        self.lbl_ticket_subject = self.ticket_sidebar.lbl_ticket_subject
        self.btn_template = self.ticket_sidebar.btn_template
        self.btn_copy_note = self.ticket_sidebar.btn_copy_note
        self.btn_more = self.ticket_sidebar.btn_more
        self.menu_text_features = self.ticket_sidebar.menu_text_features
        self.act_bold = self.ticket_sidebar.act_bold
        self.act_italic = self.ticket_sidebar.act_italic
        self.act_underline = self.ticket_sidebar.act_underline
        self.act_color = self.ticket_sidebar.act_color
        self.act_highlight = self.ticket_sidebar.act_highlight
        self.act_code = self.ticket_sidebar.act_code
        self.menu_badge = self.ticket_sidebar.menu_badge
        self.act_checklist = self.ticket_sidebar.act_checklist
        self.act_timestamp = self.ticket_sidebar.act_timestamp
        self.act_image = self.ticket_sidebar.act_image
        self.lbl_sidebar_stopwatch = self.ticket_sidebar.lbl_sidebar_stopwatch
        self.btn_sidebar_stopwatch_toggle = self.ticket_sidebar.btn_sidebar_stopwatch_toggle
        self.btn_sidebar_stopwatch_reset = self.ticket_sidebar.btn_sidebar_stopwatch_reset

        self._ticket_transition = PanelWidthTransition(self.ticket_sidebar, default_width=300)
        self.ticket_sidebar.hide()

        self.splitter.addWidget(self.ticket_sidebar)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([360, 560, 300])
        root.addWidget(self.splitter, stretch=1)

        esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        esc_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc_shortcut.activated.connect(self._handle_escape)

    def _wire_signals(self) -> None:
        self.back_btn.clicked.connect(self.back_requested.emit)
        self.search_input.textChanged.connect(lambda _: self._debounce.start())
        self.search_input.returnPressed.connect(self._run_fresh_search)
        self.client_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.date_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.platform_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.domain_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.symptom_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.resolution_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.sort_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.mode_combo.currentIndexChanged.connect(self._run_fresh_search)
        self.semantic_btn.clicked.connect(self._open_semantic_settings)
        self.load_more_btn.clicked.connect(self._load_next_page)
        self.results_list.currentItemChanged.connect(self._on_result_selected)

        self.copy_all_btn.clicked.connect(self._copy_all)
        self.copy_body_btn.clicked.connect(self._copy_body)
        self.edit_tags_btn.clicked.connect(self._open_edit_tags_dialog)
        self.restore_btn.clicked.connect(self._emit_restore)
        self.clone_btn.clicked.connect(self._emit_clone)
        self.ticket_panel_toggle.toggled.connect(self._on_ticket_panel_toggled)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.search_input and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Down and self.results_list.count() > 0:
                self.results_list.setFocus()
                if self.results_list.currentRow() < 0:
                    self.results_list.setCurrentRow(0)
                return True
        return super().eventFilter(watched, event)

    # --- Public entry point when navigating to this page ---

    def refresh_and_focus(self) -> None:
        """Reload client and taxonomy dropdowns, run current query, and focus the search bar."""
        self._reload_clients()
        self._reload_taxonomy_filters()
        self._run_fresh_search()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def open_with_related_query(
        self,
        query: str,
        client: str | None = None,
        open_active_ticket_pane: bool = True,
    ) -> None:
        """Populate filters for related past tickets, select the best match, and optionally open Active Ticket."""
        self._reload_clients()
        self._reload_taxonomy_filters()
        clean_query = (query or "").strip()

        for combo in (self.platform_combo, self.domain_combo, self.symptom_combo, self.resolution_combo):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
            combo._sync_tooltip()

        self.client_combo.blockSignals(True)
        if not clean_query and client:
            client_idx = self.client_combo.findData(client)
            self.client_combo.setCurrentIndex(client_idx if client_idx >= 0 else 0)
        else:
            self.client_combo.setCurrentIndex(0)
        self.client_combo.blockSignals(False)
        self.client_combo._sync_tooltip()

        self.sort_combo.blockSignals(True)
        sort_idx = self.sort_combo.findData("relevance" if clean_query else "date")
        if sort_idx >= 0:
            self.sort_combo.setCurrentIndex(sort_idx)
        self.sort_combo.blockSignals(False)
        self.sort_combo._sync_tooltip()

        self.search_input.blockSignals(True)
        self.search_input.setText(clean_query)
        self.search_input.blockSignals(False)

        self._run_fresh_search()
        if open_active_ticket_pane:
            self.ticket_panel_toggle.setChecked(True)
        if self.results_list.count() > 0:
            self.results_list.setFocus()
        else:
            self.search_input.setFocus()

    def _reload_clients(self) -> None:
        previous_client = self.client_combo.currentData()
        clients = list_history_clients(self._get_conn())

        self.client_combo.blockSignals(True)
        self.client_combo.clear()
        self.client_combo.addItem("All Clients", None)
        for client_name in clients:
            self.client_combo.addItem(client_name, client_name)

        restore_idx = self.client_combo.findData(previous_client)
        self.client_combo.setCurrentIndex(restore_idx if restore_idx >= 0 else 0)
        self.client_combo.blockSignals(False)
        self.client_combo.recalculate_popup_width()
        self.client_combo._sync_tooltip()

    def _reload_taxonomy_filters(self) -> None:
        try:
            all_nodes = list_taxonomy_nodes(self._get_conn(), active_only=False)
        except DatabaseError:
            all_nodes = []
        nodes = [n for n in all_nodes if n.get("is_active", True)]
        self._taxonomy_labels = {str(n["slug"]): str(n["label"]) for n in all_nodes}

        # Merge live GuideIT synced domain subjects when bridge service is configured
        if self.guideit_bridge_service is not None:
            try:
                loaded = self.guideit_bridge_service.load_taxonomy()
                existing_slugs = {str(n["slug"]) for n in nodes}
                for subj in loaded.domain_tags:
                    self._taxonomy_labels.setdefault(subj.id, subj.label)
                    self._taxonomy_labels.setdefault(subj.domain_id, subj.domain_label)
                    if subj.id not in existing_slugs:
                        nodes.append(
                            {
                                "slug": subj.id,
                                "axis": "domain",
                                "label": subj.label,
                                "parent_slug": subj.domain_id,
                                "is_active": True,
                            }
                        )
                        existing_slugs.add(subj.id)
            except Exception:
                pass

        combos = (
            (self.platform_combo, "All Platforms", "platform"),
            (self.domain_combo, "All Domains", "domain"),
            (self.symptom_combo, "All Symptoms", "symptom"),
            (self.resolution_combo, "All Resolutions", "resolution"),
        )
        for combo, default_label, axis in combos:
            previous = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(default_label, None)
            for node in nodes:
                if node.get("axis") != axis:
                    continue
                label = str(node["label"])
                slug = str(node["slug"])
                combo.addItem(label, slug)
                idx = combo.count() - 1
                combo.setItemData(idx, label, Qt.ItemDataRole.ToolTipRole)
            restore_idx = combo.findData(previous)
            combo.setCurrentIndex(restore_idx if restore_idx >= 0 else 0)
            combo.blockSignals(False)
            combo.recalculate_popup_width()
            combo._sync_tooltip()

    def _selected_taxonomy_slugs(self) -> list[str]:
        return [
            slug
            for slug in (
                self.platform_combo.currentData(),
                self.domain_combo.currentData(),
                self.symptom_combo.currentData(),
                self.resolution_combo.currentData(),
            )
            if slug
        ]

    # --- Semantic Provider & Background Worker Lifecycle ---

    def _init_search_mode_from_settings(self) -> None:
        try:
            settings = get_semantic_settings(self._get_conn())
        except DatabaseError:
            settings = {"enabled": False, "search_mode": "exact"}
        target_mode = "smart" if (settings.get("enabled") and settings.get("search_mode") == "smart") else "exact"
        idx = self.mode_combo.findData(target_mode)
        if idx >= 0:
            self.mode_combo.blockSignals(True)
            self.mode_combo.setCurrentIndex(idx)
            self.mode_combo.blockSignals(False)
            self.mode_combo._sync_tooltip()

    def set_embedding_provider(self, provider: EmbeddingProvider | None) -> None:
        """Inject a custom or mock EmbeddingProvider (used by offline tests or configured Ollama)."""
        self._embedding_provider = provider
        self._cached_query_vec = None

    def get_embedding_provider(self) -> EmbeddingProvider | None:
        """Return injected provider or build OllamaEmbeddingProvider when semantic search is enabled."""
        if self._embedding_provider is not None:
            return self._embedding_provider
        try:
            settings = get_semantic_settings(self._get_conn())
        except DatabaseError:
            return None
        if not settings.get("enabled"):
            return None
        return OllamaEmbeddingProvider(
            base_url=str(settings.get("ollama_url", "")),
            model_id=str(settings.get("model_id", "")),
        )

    def _has_indexed_embeddings(self, conn: Any, model_id: str) -> bool:
        return has_indexed_embeddings(conn, model_id)

    def _open_semantic_settings(self) -> bool:
        dlg = SemanticSettingsDialog(
            get_conn=self._get_conn,
            provider=self._embedding_provider,
            parent=self,
        )
        self._last_semantic_settings_dialog = dlg
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._cached_query_vec = None
            settings = get_semantic_settings(self._get_conn())
            if not settings.get("enabled") and self._embedding_provider is None:
                self.mode_combo.setCurrentIndex(self.mode_combo.findData("exact"))
            self._run_fresh_search()
            return True
        return False

    def start_background_indexing(self, *, force: bool = False) -> bool:
        """Queue incremental background embedding indexing on a dedicated WAL SQLite connection."""
        conn = self._get_conn()
        db_file = _get_main_db_file(conn)
        if db_file is None:
            return False

        if not force and self._embedding_provider is None:
            try:
                settings = get_semantic_settings(conn)
            except DatabaseError:
                return False
            if not settings.get("enabled"):
                return False

        provider = self.get_embedding_provider()
        if provider is None:
            return False

        if self._index_worker is not None and self._index_worker.isRunning():
            self._reindex_pending = True
            return True

        worker = EmbeddingIndexWorker(db_file, provider, parent=self)
        self._index_worker = worker
        worker.indexing_finished.connect(self._on_index_worker_finished)
        worker.start()
        return True

    def _on_index_worker_finished(self, _count: int, status: str) -> None:
        if self._index_worker is not None:
            self._index_worker.deleteLater()
            self._index_worker = None
        if status and status != "Stopped":
            self.status_message_requested.emit(f"Semantic index: {status}", 3000)
        if self._reindex_pending:
            self._reindex_pending = False
            self.start_background_indexing(force=True)
            return
        if self.mode_combo.currentData() == "smart" and self.search_input.text().strip():
            self._run_fresh_search()

    def stop_background_workers(self, timeout_ms: int = 3000) -> None:
        """Stop all background indexing and query embedding threads cleanly before shutdown."""
        self._reindex_pending = False
        if self._index_worker is not None:
            self._index_worker.stop_and_wait(timeout_ms)
            self._index_worker.deleteLater()
            self._index_worker = None
        for worker in list(self._active_query_workers):
            worker.requestInterruption()
            if worker.isRunning():
                worker.wait(timeout_ms)
            worker.deleteLater()
        self._active_query_workers.clear()

    stop_background_indexing = stop_background_workers

    def closeEvent(self, event) -> None:
        self.stop_background_workers()
        super().closeEvent(event)

    # --- Search & Pagination ---

    def _compute_date_from(self) -> str | None:
        days = self.date_combo.currentData()
        if not days:
            return None
        return (datetime.now() - timedelta(days=int(days))).strftime("%Y-%m-%d")

    def _run_fresh_search(self) -> None:
        self._debounce.stop()
        self._loaded_count = 0
        self.results_list.clear()
        self._clear_preview()
        self._load_next_page()

        if self.results_list.count() > 0:
            self.results_list.setCurrentRow(0)

        # If Smart mode is active and query isn't embedded yet, embed off UI thread cleanly
        conn = self._get_conn()
        query = self.search_input.text()
        mode = self.mode_combo.currentData() or "exact"
        provider = self.get_embedding_provider() if mode == "smart" else None
        if (
            mode == "smart"
            and provider is not None
            and sanitize_fts5_query(query) is not None
            and self._has_indexed_embeddings(conn, provider.model_id)
        ):
            cached = self._cached_query_vec
            if cached is None or cached[0] != provider.model_id or cached[1] != query:
                self._launch_async_query_embed(query, provider)

    def _launch_async_query_embed(self, query: str, provider: EmbeddingProvider) -> None:
        self._search_generation += 1
        gen = self._search_generation
        worker = QueryEmbeddingWorker(gen, query, provider, parent=self)
        self._active_query_workers.append(worker)
        worker.query_embedded.connect(self._on_query_embedded)
        worker.finished.connect(lambda w=worker: self._cleanup_query_worker(w))
        worker.start()

    def _cleanup_query_worker(self, worker: QueryEmbeddingWorker) -> None:
        if worker in self._active_query_workers:
            self._active_query_workers.remove(worker)
        worker.deleteLater()

    def _on_query_embedded(self, generation: int, query_str: str, vec: object) -> None:
        if generation != self._search_generation or query_str != self.search_input.text():
            return
        if self.mode_combo.currentData() != "smart":
            return
        provider = self.get_embedding_provider()
        if provider is None or vec is None:
            return
        self._cached_query_vec = (provider.model_id, query_str, list(vec))  # type: ignore[arg-type]
        self._run_fresh_search()

    def _load_next_page(self) -> None:
        conn = self._get_conn()
        query = self.search_input.text()
        mode = self.mode_combo.currentData() or "exact"
        provider = self.get_embedding_provider() if mode == "smart" else None
        cached = self._cached_query_vec
        if (
            mode == "smart"
            and provider is not None
            and cached is not None
            and cached[0] == provider.model_id
            and cached[1] == query
        ):
            results, total = search_history_hybrid(
                conn,
                query=query,
                mode="smart",
                provider=provider,
                query_vector=cached[2],
                client=self.client_combo.currentData(),
                date_from=self._compute_date_from(),
                taxonomy_slugs=self._selected_taxonomy_slugs() or None,
                sort_by=self.sort_combo.currentData() or "relevance",
                limit=self._PAGE_SIZE,
                offset=self._loaded_count,
            )
        else:
            results, total = search_history(
                conn,
                query=query,
                client=self.client_combo.currentData(),
                date_from=self._compute_date_from(),
                taxonomy_slugs=self._selected_taxonomy_slugs() or None,
                sort_by=self.sort_combo.currentData() or "relevance",
                limit=self._PAGE_SIZE,
                offset=self._loaded_count,
            )

        self._total_count = total
        for res in results:
            item = QListWidgetItem()
            item.setData(_RESULT_ROLE, res)
            self.results_list.addItem(item)

        self._loaded_count += len(results)
        self._update_counters()

    def _update_counters(self) -> None:
        if self._total_count == 0:
            self.count_label.setText("0 matches")
        elif self._loaded_count < self._total_count:
            self.count_label.setText(f"{self._loaded_count} of {self._total_count}")
        else:
            suffix = "match" if self._total_count == 1 else "matches"
            self.count_label.setText(f"{self._total_count} {suffix}")

        remaining = self._total_count - self._loaded_count
        self.load_more_btn.setVisible(remaining > 0)
        if remaining > 0:
            self.load_more_btn.setText(f"Load More ({remaining} remaining)")

    # --- Preview & Accent-Insensitive Match Highlighting ---

    def _on_result_selected(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            self._clear_preview()
            return

        res: HistorySearchResult | None = current.data(_RESULT_ROLE)
        if res is None:
            self._clear_preview()
            return

        ticket = get_history_ticket(self._get_conn(), res.id)
        if ticket is None:
            self._clear_preview()
            return

        self._current_ticket = ticket

        try:
            tax_nodes = get_ticket_taxonomy(self._get_conn(), res.id)
        except DatabaseError:
            tax_nodes = []
        self._update_meta_label(self._current_ticket, tax_nodes)

        body_text = str(self._current_ticket["body"])
        self.preview_edit.setPlainText(body_text)
        self._highlight_preview_matches(body_text, self.search_input.text())

        for btn in (self.copy_all_btn, self.copy_body_btn, self.edit_tags_btn, self.restore_btn, self.clone_btn):
            btn.setEnabled(True)

    def _update_meta_label(
        self,
        ticket: dict[str, str | int],
        tax_nodes: Sequence[dict[str, object]],
    ) -> None:
        tax_part = (
            "<br>Taxonomy: "
            + " · ".join(f"<b>{html.escape(str(n['label']))}</b>" for n in tax_nodes)
            if tax_nodes
            else ""
        )
        tags_part = f" · Tags: {html.escape(str(ticket['tags']))}" if ticket["tags"] else ""
        self.meta_label.setText(
            f"<b>{html.escape(str(ticket['ticket_number']))}</b> — "
            f"{html.escape(str(ticket['title']))}<br>"
            f"Client: {html.escape(str(ticket['client']))} · "
            f"Archived: {html.escape(str(ticket['archived_at'])[:16])}{tags_part}{tax_part}"
        )

    def _highlight_preview_matches(self, text: str, raw_query: str) -> None:
        terms = _extract_highlight_terms(raw_query)
        if not text or not terms:
            self.preview_edit.setExtraSelections([])
            return

        norm_text, idx_map = _strip_accents_with_map(text)
        norm_terms = [_strip_accents_with_map(t)[0] for t in terms]
        norm_terms = [t for t in norm_terms if t]
        if not norm_terms:
            self.preview_edit.setExtraSelections([])
            return

        pattern = re.compile("|".join(re.escape(t) for t in norm_terms))

        highlight_fmt = QTextCharFormat()
        highlight_fmt.setBackground(QColor(245, 194, 17, 95))
        highlight_fmt.setForeground(self.preview_edit.palette().text())

        selections: list[QTextEdit.ExtraSelection] = []
        first_match_pos: int | None = None

        for match in pattern.finditer(norm_text):
            orig_start = idx_map[match.start()]
            orig_end = idx_map[match.end() - 1] + 1
            while orig_end < len(text) and unicodedata.category(text[orig_end]) == "Mn":
                orig_end += 1

            cursor = self.preview_edit.textCursor()
            cursor.setPosition(orig_start)
            cursor.setPosition(orig_end, QTextCursor.MoveMode.KeepAnchor)

            sel = QTextEdit.ExtraSelection()
            sel.cursor = cursor
            sel.format = highlight_fmt
            selections.append(sel)

            if first_match_pos is None:
                first_match_pos = orig_start

        self.preview_edit.setExtraSelections(selections)

        if first_match_pos is not None:
            cursor = self.preview_edit.textCursor()
            cursor.setPosition(first_match_pos)
            self.preview_edit.setTextCursor(cursor)
            self.preview_edit.centerCursor()

    def _clear_preview(self) -> None:
        self._current_ticket = None
        self.meta_label.setText("Select an archived ticket to inspect its notes.")
        self.preview_edit.clear()
        self.preview_edit.setExtraSelections([])
        for btn in (self.copy_all_btn, self.copy_body_btn, self.edit_tags_btn, self.restore_btn, self.clone_btn):
            btn.setEnabled(False)

    # --- Actions ---

    def _flash_feedback(self, message: str) -> None:
        self.feedback_label.setText(message)
        QTimer.singleShot(1800, lambda: self.feedback_label.setText(""))

    def _copy_all(self) -> None:
        if not self._current_ticket:
            return
        t = self._current_ticket
        text = (
            f"Ticket: {t['ticket_number']}\n"
            f"Client: {t['client']}\n"
            f"Title: {t['title']}\n"
            f"Archived: {t['archived_at']}\n\n"
            f"{t['body']}"
        )
        QGuiApplication.clipboard().setText(text)
        self._flash_feedback("Copied full ticket")

    def _copy_body(self) -> None:
        if not self._current_ticket:
            return
        QGuiApplication.clipboard().setText(str(self._current_ticket["body"]))
        self._flash_feedback("Copied body")

    def _open_edit_tags_dialog(self) -> bool:
        """Open EditTicketTaxonomyDialog for the selected archived ticket and update cards in place."""
        if not self._current_ticket:
            return False
        ticket_id = int(self._current_ticket["id"])
        dlg = EditTicketTaxonomyDialog(
            ticket_id=ticket_id,
            ticket_number=str(self._current_ticket["ticket_number"]),
            client_name=str(self._current_ticket["client"]),
            title=str(self._current_ticket["title"]),
            body_text=str(self._current_ticket["body"]),
            conn=self._get_conn(),
            scratchpad_service=self.scratchpad_service,
            guideit_bridge_service=self.guideit_bridge_service,
            parent=self,
        )
        self._last_edit_tags_dialog = dlg
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        if getattr(dlg, "custom_tags_changed", False):
            self._reload_taxonomy_filters()
        if accepted:
            self.apply_ticket_taxonomy_edits(
                ticket_id,
                dlg.selected_assignments(),
                extra_nodes=dlg.extra_selector_nodes(),
            )
            return True
        return False

    def apply_ticket_taxonomy_edits(
        self,
        ticket_id: int,
        assignments: Sequence[dict[str, object]],
        *,
        extra_nodes: Sequence[dict[str, object]] | None = None,
    ) -> list[dict[str, object]]:
        """Persist updated taxonomy tags and refresh preview + result card without resetting scroll."""
        updated = persist_taxonomy_assignments(
            self._get_conn(),
            ticket_id,
            assignments,
            replace_existing=True,
            extra_nodes=extra_nodes,
        )
        updated_slugs = tuple(str(n["slug"]) for n in updated)

        scroll_bar = self.results_list.verticalScrollBar()
        scroll_pos = scroll_bar.value()
        current_row = self.results_list.currentRow()

        for row in range(self.results_list.count()):
            item = self.results_list.item(row)
            res: HistorySearchResult | None = item.data(_RESULT_ROLE)
            if res is not None and res.id == ticket_id:
                item.setData(_RESULT_ROLE, replace(res, taxonomy_slugs=updated_slugs))

        if self._current_ticket and int(self._current_ticket["id"]) == ticket_id:
            self._update_meta_label(self._current_ticket, updated)

        self.results_list.doItemsLayout()
        self.results_list.viewport().update()
        if current_row >= 0 and current_row < self.results_list.count():
            self.results_list.blockSignals(True)
            self.results_list.setCurrentRow(current_row)
            self.results_list.blockSignals(False)
        scroll_bar.setValue(scroll_pos)
        self._flash_feedback("Tags updated")
        self.start_background_indexing()
        return updated

    def _emit_restore(self) -> None:
        if self._current_ticket:
            self.restore_requested.emit(int(self._current_ticket["id"]))

    def _emit_clone(self) -> None:
        if self._current_ticket:
            self.clone_requested.emit(int(self._current_ticket["id"]))

    def _handle_escape(self) -> None:
        if self.search_input.hasFocus() and self.search_input.text():
            self.search_input.clear()
        else:
            self.back_requested.emit()

    # --- Active Ticket Right Sidebar (Shared Component) ---

    @property
    def ticket_editor(self) -> TechPadEditor | None:
        return self.ticket_sidebar.ticket_editor

    def _ensure_ticket_editor(self) -> TechPadEditor:
        """Returns the shared sidebar TechPadEditor, creating it lazily if needed."""
        return self.ticket_sidebar.ensure_ticket_editor()

    def _ensure_sidebar_splitter_width(self) -> None:
        sizes = self.splitter.sizes()
        if len(sizes) == 3 and sizes[2] < 240:
            total = max(900, sum(sizes))
            side_w = min(320, max(240, total // 3))
            rem = max(200, total - side_w)
            left_w = max(240, int(rem * 0.42))
            self.splitter.setSizes([left_w, max(200, rem - left_w), side_w])

    def _on_ticket_panel_toggled(self, visible: bool) -> None:
        """Slides the Active Ticket right pane open/closed."""
        if visible:
            self._ensure_ticket_editor()
            self._ticket_transition.show_panel(
                target_width=300,
                on_finished=self._ensure_sidebar_splitter_width,
            )
            self._ensure_sidebar_splitter_width()
        else:
            self._ticket_transition.hide_panel()

    def set_active_ticket(
        self,
        editor: TechPadEditor | None,
        ticket_data: dict | None = None,
        scratchpad_service=None,
        image_service=None,
        stopwatch=None,
    ) -> None:
        """Binds the active ticket's content and stopwatch into the right sidebar."""
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
        if image_service is not None:
            self.image_service = image_service
        self._active_editor = editor
        self.ticket_sidebar.bind_ticket(
            editor=editor,
            ticket_data=ticket_data,
            scratchpad_service=scratchpad_service,
            image_service=image_service,
            stopwatch=stopwatch,
        )
        self._current_ticket_number = self.ticket_sidebar._current_ticket_number

    def refresh_active_ticket_metadata(self, ticket_data: dict | None) -> None:
        """Updates sidebar header metadata without disturbing editor content."""
        self.ticket_sidebar.refresh_metadata(ticket_data)
        self._current_ticket_number = self.ticket_sidebar._current_ticket_number

    def unbind_active_ticket(self) -> None:
        """Detaches ticket_editor from any active editor sync while History Search is inactive."""
        self._active_editor = None
        self.ticket_sidebar.unbind_ticket()

    def update_templates_menu(
        self,
        custom_templates: list | None = None,
        builtin_templates: list | None = None,
    ) -> None:
        """Updates the Active Ticket sidebar template menu with built-in and custom templates."""
        self.ticket_sidebar.update_templates_menu(
            custom_templates,
            builtin_templates=builtin_templates,
        )
