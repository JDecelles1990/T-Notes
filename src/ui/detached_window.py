"""Single-process secondary top-level window for detached T-Notes tickets."""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import QEvent, QPoint, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QCloseEvent,
    QColor,
    QFont,
    QGuiApplication,
    QKeySequence,
    QPainter,
    QScreen,
    QShortcut,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from src.core.autocomplete_engine import (
    AutocompleteConfig,
    sanitize_autocomplete_config,
    tokenize_document_words,
)
from src.core.constants import APP_NAME
from src.core.editor_power_ops import (
    EditorPowerOpsConfig,
    sanitize_editor_power_ops_config,
)
from src.core.notepadpp_features_config import (
    NotepadPPFeaturesConfig,
    sanitize_notepadpp_features_config,
)
from src.core.spellcheck_engine import (
    SpellCheckConfig,
    collect_company_contact_terms,
    sanitize_spellcheck_config,
)
from src.core.editor_performance import compute_telemetry_debounce_ms
from dataclasses import replace as _dc_replace
from src.core.iridescent_fx import (
    VisualEffectsConfig,
    sanitize_visual_effects_config,
)
from src.core.kaomoji_colorizer import (
    KAOMOJI_COLOR_MODE_SEMANTIC,
    normalize_kaomoji_color_mode,
    opposite_kaomoji_color_mode,
)
from src.core.m365_execution_guard import M365ExecutionCoordinator, OWNER_DETACHED
from src.core.ticket_placement import (
    DETACHED_LEFT,
    DETACHED_SPLIT,
    DetachmentOrigin,
    MAIN_LEFT,
    MAIN_SPLIT,
    TicketLocationEntry,
    UNASSIGNED,
)
from src.services.ollama_action_service import load_verified_m365_catalog_hints
from src.services.ollama_client import OllamaClient
from src.services.quick_tools_ai_service import QuickToolsAiService
from src.services.m365_diagnosis_service import M365DiagnosisService
from src.services.similar_tickets_service import SimilarTicketsService
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import (
    TicketContext,
    TicketContextBuilder,
    TicketContextRequest,
)
from src.ui.components.company_directory_page import CompanyDirectoryPage
from src.ui.components.custom_title_bar import CustomTitleBar
from src.ui.components.editor import TechPadEditor
from src.ui.components.split_diff_bar import SplitDiffBar, SplitDiffController
from src.ui.components.glass_backdrop import install_glass_backdrop
from src.ui.components.glow_effect import (
    AuroraAccentBar,
    apply_glow_to_buttons,
    apply_glow_to_inputs,
)
from src.ui.components.history_drawer import HistoryDrawer
from src.ui.components.history_search_page import HistorySearchPage
from src.ui.components.similar_tickets_worker import (
    ResolutionRecapWorker,
    SimilarTicketsWorker,
)
from src.core.guideit_bridge import resolve_guideit_launch_hint
from src.services.guideit_bridge_service import GuideITBridgeService
from src.ui.components.iridescent_glass_menu import (
    IridescentGlassMenu,
    apply_glass_popups_to_window,
    is_global_glass_menu_enabled,
    set_global_glass_menu_enabled,
)
from src.ui.components.neon_scrollbar import (
    apply_iridescent_fx_to_window,
    apply_visual_effects_to_window,
    get_global_visual_effects_config,
    install_neon_scrollbars,
    is_global_iridescent_fx_enabled,
    stop_iridescent_fx_in_window,
)
from src.ui.components.panel_transition import fade_in_widget
from src.ui.components.system_tray import get_or_create_app_icon
from src.ui.components.tab_widget import TechPadTabWidget
from src.ui.components.toolbar import TechPadToolBar
from src.ui.components.zip_export_helper import prompt_and_export_all_notes_zip
from src.ui.dialogs.archive_taxonomy_dialog import ArchiveTaxonomyDialog
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.dialogs.quick_tools_dialog import QuickToolsDialog
from src.ui.components.window_chrome import (
    FramelessResizeFilter,
    apply_save_status_pill_style,
    build_active_ticket_toggle_button,
    build_status_bar_pills,
    build_vip_badge_pill,
    format_active_ticket_text,
    format_telemetry_text,
    load_dark_theme_stylesheet,
    update_vip_badge_pill,
)
from src.core.contacts_model import format_contacts_tooltip_lines
from src.ui.m365.launcher_widget import M365LauncherWidget

_SLOT_DISPLAY_NAMES = {
    MAIN_LEFT: "Main Left",
    MAIN_SPLIT: "Main Split",
    DETACHED_LEFT: "Detached Left",
    DETACHED_SPLIT: "Detached Split",
    UNASSIGNED: "Active Backlog",
}

_PICKER_SECTION_SPECS: tuple[tuple[str, str], ...] = (
    (MAIN_LEFT, "Main Window — Left Pane"),
    (MAIN_SPLIT, "Main Window — Split Pane"),
    (UNASSIGNED, "Other Active Tickets"),
)


class InlineTicketPickerPanel(QFrame):
    """Inline left-pane Cyber Neon ticket picker for mounting a ticket into Detached Split."""

    ticket_selected = Signal(int)
    cancel_requested = Signal()

    def __init__(
        self,
        directory: Optional[dict[str, list[TicketLocationEntry]]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("InlineTicketPickerPanel")
        self.setStyleSheet(
            """
            QFrame#InlineTicketPickerPanel {
                background-color: #0e1422;
                border: 1px solid #24324d;
                border-top: 2px solid #38bdf8;
                border-radius: 6px;
            }
            QLabel#lblInlinePickerHeader {
                color: #7dd3fc;
                font-weight: 700;
                font-size: 10pt;
                background: transparent;
            }
            QPushButton#btnInlinePickerCancel {
                background: rgba(30, 41, 59, 0.72);
                color: #cbd5e1;
                border: 1px solid rgba(71, 85, 105, 0.55);
                border-radius: 5px;
                padding: 2px 8px;
                font-weight: 700;
            }
            QPushButton#btnInlinePickerCancel:hover {
                background: rgba(244, 63, 94, 0.28);
                border-color: #fb7185;
                color: #ffffff;
            }
            QLineEdit#txtInlinePickerSearch {
                background-color: #111a2d;
                color: #e2e8f0;
                border: 1px solid #24324d;
                border-radius: 5px;
                padding: 5px 8px;
            }
            QLineEdit#txtInlinePickerSearch:focus {
                border-color: #38bdf8;
            }
            QListWidget#lstInlinePickerTickets {
                background-color: #0b101b;
                color: #e2e8f0;
                border: 1px solid #1e293b;
                border-radius: 5px;
                outline: none;
            }
            QListWidget#lstInlinePickerTickets::item {
                padding: 6px 8px;
                border-radius: 4px;
                margin: 1px 2px;
            }
            QListWidget#lstInlinePickerTickets::item:hover {
                background-color: rgba(56, 189, 248, 0.16);
            }
            QListWidget#lstInlinePickerTickets::item:selected {
                background-color: rgba(56, 189, 248, 0.28);
                color: #ffffff;
            }
            """
        )
        self._directory: dict[str, list[TicketLocationEntry]] = directory or {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_lbl = QLabel("◫ Open Ticket in Split Pane", self)
        header_lbl.setObjectName("lblInlinePickerHeader")
        header_row.addWidget(header_lbl, 1)

        self.btn_cancel = QPushButton("✕", self)
        self.btn_cancel.setObjectName("btnInlinePickerCancel")
        self.btn_cancel.setToolTip("Cancel Split Picker (Esc)")
        self.btn_cancel.setAccessibleName("Cancel Split Picker")
        self.btn_cancel.clicked.connect(self.cancel_requested.emit)
        header_row.addWidget(self.btn_cancel)
        layout.addLayout(header_row)

        self.search_input = QLineEdit(self)
        self.search_input.setObjectName("txtInlinePickerSearch")
        self.search_input.setPlaceholderText("Filter active tickets...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.populate_list)
        self.search_input.installEventFilter(self)
        layout.addWidget(self.search_input)

        self.list_widget = QListWidget(self)
        self.list_widget.setObjectName("lstInlinePickerTickets")
        self.list_widget.setWordWrap(False)
        self.list_widget.setTextElideMode(Qt.TextElideMode.ElideNone)
        install_neon_scrollbars(
            self.list_widget,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.list_widget.itemActivated.connect(self._on_item_activated)
        self.list_widget.itemClicked.connect(self._on_item_activated)
        self.list_widget.installEventFilter(self)
        layout.addWidget(self.list_widget, 1)

        self.populate_list("")

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if event.type() == QEvent.KeyPress and watched in (self.search_input, self.list_widget):
            key = event.key()
            if key == Qt.Key_Escape:
                self.cancel_requested.emit()
                return True
            if watched is self.search_input and key in (Qt.Key_Return, Qt.Key_Enter):
                for i in range(self.list_widget.count()):
                    item = self.list_widget.item(i)
                    if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
                        self._on_item_activated(item)
                        return True
        return super().eventFilter(watched, event)

    def set_directory(self, directory: dict[str, list[TicketLocationEntry]]) -> None:
        """Refreshes the directory snapshot and preserves current search filter."""
        self._directory = directory or {}
        self.populate_list(self.search_input.text())

    def populate_list(self, filter_text: str = "") -> None:
        """Populates sub-divided active ticket sections filtered by filter_text."""
        self.list_widget.clear()
        query = (filter_text or "").strip().lower()

        for slot_key, heading in _PICKER_SECTION_SPECS:
            entries = self._directory.get(slot_key, [])
            if query:
                entries = [
                    e
                    for e in entries
                    if query in e.title.lower() or query in _SLOT_DISPLAY_NAMES.get(e.slot, "").lower()
                ]
            if not entries:
                continue

            header_item = QListWidgetItem(f"── {heading} ──")
            header_item.setFlags(Qt.ItemFlag.NoItemFlags)
            header_font = QFont()
            header_font.setBold(True)
            header_item.setFont(header_font)
            header_item.setForeground(QBrush(QColor("#38bdf8")))
            self.list_widget.addItem(header_item)

            for entry in entries:
                badges: list[str] = []
                if entry.is_pane_active:
                    slot_lbl = _SLOT_DISPLAY_NAMES.get(entry.slot, entry.slot)
                    badges.append(f"★ Active • {slot_lbl}")
                if entry.is_dirty:
                    badges.append("● Unsaved")

                suffix = f"   [{' | '.join(badges)}]" if badges else ""
                item = QListWidgetItem(f"{entry.title}{suffix}")
                item.setData(Qt.ItemDataRole.UserRole, entry.scratchpad_id)
                item.setData(Qt.ItemDataRole.UserRole + 1, entry.slot)
                item.setData(Qt.ItemDataRole.UserRole + 2, entry.is_pane_active)
                if entry.is_pane_active and entry.slot == MAIN_LEFT:
                    item.setBackground(QBrush(QColor(56, 189, 248, 42)))
                    item.setForeground(QBrush(QColor("#f8fafc")))
                elif entry.is_pane_active and entry.slot == MAIN_SPLIT:
                    item.setBackground(QBrush(QColor(129, 140, 248, 48)))
                    item.setForeground(QBrush(QColor("#f8fafc")))
                self.list_widget.addItem(item)

        # Collapsed non-duplicating indicator for tickets already open in Detached Window
        detached_entries = [
            *self._directory.get(DETACHED_LEFT, []),
            *self._directory.get(DETACHED_SPLIT, []),
        ]
        if query:
            detached_entries = [
                e
                for e in detached_entries
                if query in e.title.lower() or query in _SLOT_DISPLAY_NAMES.get(e.slot, "").lower()
            ]
        if detached_entries:
            header_item = QListWidgetItem("── Already Open in Detached Window ──")
            header_item.setFlags(Qt.ItemFlag.NoItemFlags)
            header_font = QFont()
            header_font.setBold(True)
            header_item.setFont(header_font)
            header_item.setForeground(QBrush(QColor("#64748b")))
            self.list_widget.addItem(header_item)

            for entry in detached_entries:
                slot_lbl = _SLOT_DISPLAY_NAMES.get(entry.slot, entry.slot)
                item = QListWidgetItem(f"{entry.title}   [Open in {slot_lbl}]")
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                item.setForeground(QBrush(QColor("#94a3b8")))
                self.list_widget.addItem(item)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid is None:
            return
        self.ticket_selected.emit(int(sid))


class DetachedTicketWindow(QMainWindow):
    """Independent top-level window hosting detached tickets inside the same T-Notes process.

    Instantiated with ``parent=None`` and standard ``Qt.Window`` flags (plus frameless
    window hints, keeping system-menu/minimize/maximize hints and NEVER using ``Qt.Tool``
    or ``Qt.Popup``) so Windows 11 Task View (Win+Tab) and the taskbar treat it as a
    standalone top-level window movable across Virtual Desktops.
    """

    dock_ticket_requested = Signal(int)
    dock_all_requested = Signal()
    save_requested = Signal(int)
    active_ticket_changed = Signal(int)
    move_ticket_to_detached_split_requested = Signal(int)
    close_detached_split_requested = Signal()
    restore_ticket_requested = Signal(int)
    split_restore_ticket_requested = Signal(int)
    focus_ticket_requested = Signal(int)
    note_modified = Signal(int)

    def __init__(
        self,
        *,
        directory_provider: Optional[Callable[[], dict[str, list[TicketLocationEntry]]]] = None,
        origin_provider: Optional[Callable[[int], Optional[DetachmentOrigin]]] = None,
        scratchpad_service: Any = None,
        image_service: Any = None,
        company_directory: Any = None,
        company_service: Any = None,
        execution_coordinator: Optional[M365ExecutionCoordinator] = None,
        get_history_conn: Optional[Callable[[], Any]] = None,
        action_handlers: Optional[dict[str, Callable[..., Any]]] = None,
        tts_coordinator: Any = None,
        guideit_bridge_service: Optional[GuideITBridgeService] = None,
        backup_service: Any = None,
        settings_service: Any = None,
    ) -> None:
        # Must stay parent=None with standard Qt.Window flags (no Qt.Tool / Qt.Popup) for Win+Tab
        super().__init__(
            parent=None,
            flags=(
                Qt.WindowType.Window
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowSystemMenuHint
                | Qt.WindowType.WindowMinimizeButtonHint
                | Qt.WindowType.WindowMaximizeButtonHint
            ),
        )
        self.setObjectName("DetachedTicketWindow")
        self.setWindowIcon(get_or_create_app_icon())
        self.setWindowTitle(f"{APP_NAME} [Detached]")
        self.resize(1020, 720)
        self.setMinimumSize(660, 400)
        self.setMouseTracking(True)
        from src.ui.styles.theme_qss import build_app_stylesheet

        init_theme = get_global_visual_effects_config().theme_mode
        self.setStyleSheet(build_app_stylesheet(init_theme))
        self._applied_qss_theme: Optional[str] = init_theme
        self._applied_theme_mode: Optional[str] = None

        self._directory_provider = directory_provider
        self._origin_provider = origin_provider
        self.scratchpad_service = scratchpad_service
        self.image_service = image_service
        self.company_directory = company_directory
        self.company_service = company_service
        self._execution_coordinator = execution_coordinator
        self._get_history_conn = get_history_conn
        self._action_handlers: dict[str, Callable[..., Any]] = dict(action_handlers or {})
        self.tts_coordinator = tts_coordinator
        self.guideit_bridge_service = guideit_bridge_service or GuideITBridgeService()
        self.backup_service = backup_service
        self.settings_service = settings_service
        self._autocomplete_config: AutocompleteConfig = (
            self.settings_service.get_autocomplete_config()
            if self.settings_service is not None
            else AutocompleteConfig()
        )
        self._editor_power_ops_config: EditorPowerOpsConfig = (
            self.settings_service.get_editor_power_ops_config()
            if self.settings_service is not None
            else EditorPowerOpsConfig()
        )
        self._notepadpp_features_config: NotepadPPFeaturesConfig = (
            self.settings_service.get_notepadpp_features_config()
            if self.settings_service is not None
            else NotepadPPFeaturesConfig()
        )
        self._spellcheck_config: SpellCheckConfig = (
            self.settings_service.get_spellcheck_config()
            if self.settings_service is not None
            else SpellCheckConfig()
        )
        self._last_detached_left_tab_id: Optional[int] = None
        self._last_detached_split_tab_id: Optional[int] = None
        self._active_pane: str = DETACHED_LEFT
        self._kaomoji_color_mode: str = KAOMOJI_COLOR_MODE_SEMANTIC
        self._is_mini_hud: bool = False
        self._saved_normal_geometry: Optional[bytes] = None
        self._saved_was_maximized: bool = False
        self._saved_drawer_visible: bool = False
        self._saved_split_was_open: bool = False
        self._related_history_state: tuple[str, str, int] = ("", "", 0)
        self._notes_visibility: dict[QWidget, bool] = {}

        # Coalesced formatting & telemetry timers (mirrors TechPadMainWindow)
        self._toolbar_sync_timer = QTimer(self)
        self._toolbar_sync_timer.setSingleShot(True)
        self._toolbar_sync_timer.setInterval(75)
        self._toolbar_sync_timer.timeout.connect(self._flush_toolbar_format_sync)

        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.setSingleShot(True)
        self._telemetry_timer.timeout.connect(self._flush_telemetry_update)
        self._pending_telemetry_editor: Optional[TechPadEditor] = None

        self._similar_request_seq: int = 0
        self._similar_last_signature: str = ""
        self._similar_context_builder = TicketContextBuilder(TechToolsService)
        self._similar_debounce_timer = QTimer(self)
        self._similar_debounce_timer.setSingleShot(True)
        self._similar_debounce_timer.setInterval(1200)
        self._similar_debounce_timer.timeout.connect(self._run_similar_tickets_search)

        self._setup_ui()
        self._setup_shortcuts()

        self._resize_filter = FramelessResizeFilter(self, border_width=6)
        if app := QApplication.instance():
            app.installEventFilter(self._resize_filter)

    def _setup_ui(self) -> None:
        # Frameless Custom Title Bar (same chrome component as Main T-Notes)
        self.title_bar = CustomTitleBar(
            self,
            title=f"📝 {APP_NAME} — Detached",
            target_window=self,
            show_opacity_controls=True,
        )
        self.title_bar.btn_close.setToolTip("Close Detached Window (Dock All Tickets Back)")
        self.setMenuWidget(self.title_bar)

        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Inline Notice Banner (e.g., live M365 execution coordinator lock notices)
        self.lbl_notice_banner = QLabel("", central)
        self.lbl_notice_banner.setObjectName("lblDetachedNoticeBanner")
        self.lbl_notice_banner.setStyleSheet(
            "background-color: rgba(234, 179, 8, 0.16); color: #fde047; "
            "border-bottom: 1px solid rgba(250, 204, 21, 0.45); "
            "padding: 4px 10px; font-weight: 600;"
        )
        self.lbl_notice_banner.setVisible(False)
        root_layout.addWidget(self.lbl_notice_banner)

        # Compact Split-View Diff (Compare) control strip directly above workspace splitter
        self.split_diff_bar = SplitDiffBar(central)
        root_layout.addWidget(self.split_diff_bar)
        self.split_diff_controller = SplitDiffController(
            self.split_diff_bar,
            self._get_split_diff_editors,
            on_status=lambda msg, ms=3000: self.status_bar.showMessage(msg, ms)
            if hasattr(self, "status_bar")
            else None,
            parent=self,
        )
        self.split_diff_controller.active_changed.connect(self._on_split_diff_active_changed)

        # Main Stack: Page 0 = Detached Notes Splitter, Page 1 = M365, Page 2 = History Search
        self.main_stack = QStackedWidget(central)
        self.workspace_splitter = QSplitter(Qt.Orientation.Horizontal, self.main_stack)
        self.workspace_splitter.setChildrenCollapsible(False)

        # Left Pane Stack: Page 0 = InlineTicketPickerPanel, Page 1 = Detached Split TechPadTabWidget
        self.left_pane_stack = QStackedWidget(self.workspace_splitter)
        self.ticket_picker_panel = InlineTicketPickerPanel(parent=self.left_pane_stack)
        self.ticket_picker_panel.ticket_selected.connect(self._on_picker_ticket_selected)
        self.ticket_picker_panel.cancel_requested.connect(self.close_split_picker)
        self.left_pane_stack.addWidget(self.ticket_picker_panel)

        self.secondary_tab_widget = TechPadTabWidget(self.left_pane_stack)
        self.secondary_tab_widget.set_neon_scrollbars_enabled(True)
        if hasattr(self.secondary_tab_widget, "btn_add"):
            self.secondary_tab_widget.btn_add.setVisible(False)
        self.secondary_tab_widget.tab_edit_requested.connect(
            lambda idx: self._edit_tab_metadata(self.secondary_tab_widget, idx)
        )
        self.secondary_tab_widget.tab_context_menu_requested.connect(
            lambda idx, pos: self._on_detached_tab_context_menu(self.secondary_tab_widget, idx, pos)
        )
        self.secondary_tab_widget.tab_close_prompted.connect(self._on_split_tab_close_requested)
        self.secondary_tab_widget.currentChanged.connect(lambda _idx: self._on_pane_activated(DETACHED_SPLIT))
        self.secondary_tab_widget.tabBar().tabBarClicked.connect(lambda _idx: self._on_pane_activated(DETACHED_SPLIT))
        self.left_pane_stack.addWidget(self.secondary_tab_widget)
        self.left_pane_stack.setCurrentWidget(self.secondary_tab_widget)
        self.left_pane_stack.hide()
        self.workspace_splitter.addWidget(self.left_pane_stack)

        # Right Pane: Primary Detached TechPadTabWidget
        self.tab_widget = TechPadTabWidget(self.workspace_splitter)
        self.primary_tab_widget = self.tab_widget
        if hasattr(self.tab_widget, "btn_add"):
            self.tab_widget.btn_add.setVisible(False)
        self.tab_widget.tab_edit_requested.connect(
            lambda idx: self._edit_tab_metadata(self.tab_widget, idx)
        )
        self.tab_widget.tab_context_menu_requested.connect(
            lambda idx, pos: self._on_detached_tab_context_menu(self.tab_widget, idx, pos)
        )
        self.tab_widget.tab_close_prompted.connect(self._on_left_tab_close_requested)
        self.tab_widget.currentChanged.connect(lambda _idx: self._on_pane_activated(DETACHED_LEFT))
        self.tab_widget.tabBar().tabBarClicked.connect(lambda _idx: self._on_pane_activated(DETACHED_LEFT))
        self.workspace_splitter.addWidget(self.tab_widget)

        self.main_stack.addWidget(self.workspace_splitter)

        # Lazy/optional M365 workspace & History Search page
        self.m365_workspace: Optional[M365LauncherWidget] = None
        if (
            self.scratchpad_service is not None
            or self.company_directory is not None
            or self._execution_coordinator is not None
        ):
            self._init_m365_workspace()

        self.history_search_page: Optional[HistorySearchPage] = None
        if self._get_history_conn is not None:
            self._init_history_search_page()

        self.company_directory_page = CompanyDirectoryPage(
            company_service=self.company_service,
            scratchpad_service=self.scratchpad_service,
            parent=self.main_stack,
        )
        self.company_directory_page.back_requested.connect(self.close_company_directory_page)
        self.company_directory_page.assign_active_ticket_requested.connect(self._assign_company_to_active_ticket)
        self.company_directory_page.open_m365_company_requested.connect(self._open_m365_for_company)
        self.company_directory_page.focus_active_ticket_requested.connect(self._focus_ticket_from_company_directory)
        self.company_directory_page.restore_ticket_requested.connect(self._restore_ticket_from_company_directory)
        self.company_directory_page.split_restore_ticket_requested.connect(
            self._split_restore_ticket_from_company_directory
        )
        self.company_directory_page.note_modified.connect(self.note_modified.emit)
        self.company_directory_page.save_requested.connect(self.save_requested.emit)
        self.company_directory_page.send_default_email_requested.connect(
            lambda: self._invoke_action("send_default_email", self.get_active_editor())
        )
        self.company_directory_page.edit_template_requested.connect(
            lambda ref: self._invoke_action("edit_template", ref)
        )
        self.company_directory_page.ticket_panel_toggle.toggled.connect(self._on_company_ticket_panel_toggled)
        self.main_stack.addWidget(self.company_directory_page)

        self.main_stack.setCurrentWidget(self.workspace_splitter)
        root_layout.addWidget(self.main_stack, 1)
        self.setCentralWidget(central)

        # Row 1 & Row 2 Toolbars (exact parity with Main T-Notes)
        self.toolbar = TechPadToolBar(self)
        self._wire_toolbar_signals()
        self.addToolBar(Qt.TopToolBarArea, self.toolbar)
        self.addToolBarBreak(Qt.TopToolBarArea)
        self.addToolBar(Qt.TopToolBarArea, self.toolbar.secondary_toolbar)
        self.setContextMenuPolicy(Qt.NoContextMenu)
        for tb in (self.toolbar, self.toolbar.secondary_toolbar):
            toggle_act = tb.toggleViewAction()
            toggle_act.setVisible(False)
            toggle_act.setEnabled(False)

        # History / Archive Side Drawer (lazy if scratchpad_service missing at construction)
        self.history_drawer: Optional[HistoryDrawer] = None
        if self.scratchpad_service is not None:
            self._init_history_drawer()

        # Bottom Status Bar (exact same control order as Main T-Notes, with ↩ Dock Back in ↗ slot)
        self.status_bar = QStatusBar(self)
        self.setStatusBar(self.status_bar)
        self.toolbar.stopwatch.status_message_requested.connect(self.status_bar.showMessage)
        if self.m365_workspace is not None:
            self.m365_workspace.status_message_requested.connect(self.status_bar.showMessage)
        if self.history_search_page is not None:
            self.history_search_page.status_message_requested.connect(self.status_bar.showMessage)
        self.company_directory_page.status_message_requested.connect(self.status_bar.showMessage)
        self.company_directory_page.send_contact_to_m365_requested.connect(self._send_contact_email_to_m365)

        self.btn_status_hud = QPushButton("📌")
        self.btn_status_hud.setObjectName("btnSecondary")
        self.btn_status_hud.setFlat(True)
        self.btn_status_hud.setStyleSheet("padding: 2px 6px;")
        self.btn_status_hud.setAccessibleName("Always-on-Top Mini-HUD")
        self.btn_status_hud.setToolTip("Always-on-Top Mini-HUD (Alt+T)")
        self.btn_status_hud.clicked.connect(self.toggle_mini_hud_mode)
        self.status_bar.addWidget(self.btn_status_hud)

        self.btn_m365 = QPushButton("🪟")
        self.btn_m365.setObjectName("btnSecondary")
        self.btn_m365.setFlat(True)
        self.btn_m365.setStyleSheet("padding: 2px 6px;")
        self.btn_m365.setToolTip("M365 Launcher (Alt+F8)")
        self.btn_m365.setAccessibleName("M365 Launcher")
        self.btn_m365.setFocusPolicy(Qt.StrongFocus)
        self.btn_m365.clicked.connect(self.switch_workspace)
        self.status_bar.addWidget(self.btn_m365)
        self.toolbar.btn_m365 = self.btn_m365

        self.btn_toggle_split = QPushButton("◫")
        self.btn_split_picker = self.btn_toggle_split
        self.btn_toggle_split.setObjectName("btnSecondary")
        self.btn_toggle_split.setFlat(True)
        self.btn_toggle_split.setCheckable(True)
        self.btn_toggle_split.setStyleSheet("padding: 2px 6px;")
        self.btn_toggle_split.setAccessibleName("Toggle Split View")
        self.btn_toggle_split.setToolTip("Open Split Ticket Picker / Toggle Split View (Ctrl+\\ / Alt+Z)")
        self.btn_toggle_split.clicked.connect(self.toggle_split_view)
        self.status_bar.addWidget(self.btn_toggle_split)

        self.btn_toggle_drawer = QPushButton("🕰️")
        self.bottom_history_btn = self.btn_toggle_drawer
        self.btn_toggle_drawer.setObjectName("btnSecondary")
        self.btn_toggle_drawer.setFlat(True)
        self.btn_toggle_drawer.setStyleSheet("padding: 2px 6px;")
        self.btn_toggle_drawer.setCheckable(True)
        self.btn_toggle_drawer.setAccessibleName("History Search")
        self.btn_toggle_drawer.setToolTip("History Search (Ctrl+Shift+F)")
        self.btn_toggle_drawer.clicked.connect(self.toggle_history_search_page)
        self.status_bar.addWidget(self.btn_toggle_drawer)

        self.btn_companies = QPushButton("🏢")
        self.btn_companies.setObjectName("btnSecondary")
        self.btn_companies.setFlat(True)
        self.btn_companies.setStyleSheet("padding: 2px 6px;")
        self.btn_companies.setCheckable(True)
        self.btn_companies.setAccessibleName("Company Directory")
        self.btn_companies.setToolTip("Company Directory")
        self.btn_companies.clicked.connect(self.toggle_company_directory_page)
        self.status_bar.addWidget(self.btn_companies)

        self.btn_dock_back = QPushButton("↩")
        self.btn_dock_back.setObjectName("btnSecondary")
        self.btn_dock_back.setFlat(True)
        self.btn_dock_back.setStyleSheet("padding: 2px 6px;")
        self.btn_dock_back.setAccessibleName("Dock Back to Main T-Notes")
        self.btn_dock_back.setToolTip("Dock Active Ticket Back to Main T-Notes")
        self.btn_dock_back.clicked.connect(self._request_dock_current)
        self.status_bar.addWidget(self.btn_dock_back)

        self.btn_m365_active_ticket = build_active_ticket_toggle_button(
            self.status_bar,
            accessible_name="Toggle active ticket panel",
            tooltip="Show or hide the active ticket sidebar",
        )
        self.btn_m365_active_ticket.clicked.connect(self._toggle_m365_active_ticket)
        self._wire_m365_active_ticket_button()

        self.btn_company_active_ticket = build_active_ticket_toggle_button(
            self.status_bar,
            accessible_name="Toggle active ticket panel in Company Directory",
            tooltip="Show or hide the active ticket sidebar",
            checked=self.company_directory_page.ticket_panel_toggle.isChecked(),
        )
        self.btn_company_active_ticket.clicked.connect(self._toggle_company_active_ticket)
        self.company_directory_page.ticket_panel_toggle.toggled.connect(
            self.btn_company_active_ticket.setChecked
        )
        self.company_directory_page.btn_active_ticket = self.btn_company_active_ticket

        (
            self.lbl_save_status,
            self.lbl_telemetry,
            self.btn_related_history,
            self.lbl_active_info,
        ) = build_status_bar_pills(self.status_bar)
        self.lbl_vip_badge = build_vip_badge_pill(self.status_bar)
        self.btn_related_history.clicked.connect(self._on_related_history_pill_clicked)
        self.status_bar.messageChanged.connect(self._keep_status_buttons_visible)

        # Neon Aurora shimmer accent strips
        self._toolbar_aurora_bar = AuroraAccentBar(height=2).attach_to(
            self.toolbar.secondary_toolbar, edge="bottom"
        )
        self._statusbar_aurora_bar = AuroraAccentBar(height=2).attach_to(
            self.status_bar, edge="top"
        )

        # Button & input glow animations
        glow_roots: list[QWidget] = [
            self.toolbar,
            self.toolbar.secondary_toolbar,
            self.status_bar,
            self.tab_widget,
            self.secondary_tab_widget,
            self.ticket_picker_panel,
        ]
        if self.history_drawer is not None:
            glow_roots.append(self.history_drawer)
        if self.m365_workspace is not None:
            glow_roots.append(self.m365_workspace)
        if self.history_search_page is not None:
            glow_roots.append(self.history_search_page)
        glow_roots.append(self.company_directory_page)
        apply_glow_to_buttons(glow_roots)
        input_roots: list[QWidget] = [self.ticket_picker_panel, self.company_directory_page]
        if self.history_drawer is not None:
            input_roots.append(self.history_drawer)
        if self.m365_workspace is not None:
            input_roots.append(self.m365_workspace)
        if self.history_search_page is not None:
            input_roots.append(self.history_search_page)
        apply_glow_to_inputs(input_roots)

        # Dynamic gradient backdrop & interactive glass overlay
        self.glass_backdrop = install_glass_backdrop(self)
        self._visual_effects_config: VisualEffectsConfig = get_global_visual_effects_config()
        self.apply_visual_effects(self._visual_effects_config)
        self.apply_glass_context_menu_setting(is_global_glass_menu_enabled())

    def _setup_shortcuts(self) -> None:
        # Window-scoped shortcuts ONLY (never register global Win32 F8 or QSystemTrayIcon here)
        self._shortcut_save = QShortcut(QKeySequence("Ctrl+S"), self, self._request_save_current)
        self._shortcut_save.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_find = QShortcut(QKeySequence("Ctrl+F"), self, self._on_find_requested)
        self._shortcut_find.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_replace = QShortcut(QKeySequence("Ctrl+H"), self, self._on_replace_requested)
        self._shortcut_replace.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_split_picker = QShortcut(QKeySequence("Ctrl+\\"), self, self.toggle_split_view)
        self._shortcut_split_picker.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_split_alt = QShortcut(QKeySequence("Alt+Z"), self, self.toggle_split_view)
        self._shortcut_split_alt.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_hud = QShortcut(QKeySequence("Alt+T"), self, self.toggle_mini_hud_mode)
        self._shortcut_hud.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_m365 = QShortcut(QKeySequence("Alt+F8"), self, self.switch_workspace)
        self._shortcut_m365.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_m365.setAutoRepeat(False)
        self._shortcut_history = QShortcut(QKeySequence("Ctrl+Shift+F"), self, self.toggle_history_search_page)
        self._shortcut_history.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_history_drawer = QShortcut(QKeySequence("Alt+H"), self, self.toggle_history_drawer)
        self._shortcut_history_drawer.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_similar_tickets = QShortcut(QKeySequence("Ctrl+Alt+S"), self, self._open_similar_tickets)
        self._shortcut_similar_tickets.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_m365_suggest = QShortcut(QKeySequence("Ctrl+Alt+D"), self, self._open_m365_suggester)
        self._shortcut_m365_suggest.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_translate = QShortcut(
            QKeySequence("Ctrl+Alt+T"),
            self,
            lambda: self._invoke_action("translate", self.get_active_editor(), False),
        )
        self._shortcut_translate.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_send_email = QShortcut(
            QKeySequence("Ctrl+Alt+M"),
            self,
            lambda: self._invoke_action("send_default_email", self.get_active_editor()),
        )
        self._shortcut_send_email.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_next_steps = QShortcut(
            QKeySequence("Ctrl+Alt+Shift+L"),
            self,
            lambda: self._invoke_action("suggest_next_steps", self.get_active_editor(), False),
        )
        self._shortcut_next_steps.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_pii_scrubber = QShortcut(
            QKeySequence("Ctrl+Alt+P"),
            self,
            lambda: self._invoke_action("pii_scrubber", self.get_active_editor(), False),
        )
        self._shortcut_pii_scrubber.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_quick_tools = QShortcut(
            QKeySequence("Ctrl+Alt+Q"),
            self,
            self._open_quick_tools,
        )
        self._shortcut_quick_tools.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_insert_table = QShortcut(
            QKeySequence("Ctrl+Alt+Shift+T"),
            self,
            lambda: self._on_insert_table(3, 3, True),
        )
        self._shortcut_insert_table.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_split_diff = QShortcut(
            QKeySequence("Ctrl+Alt+Shift+D"),
            self,
            self.toggle_split_diff,
        )
        self._shortcut_split_diff.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_column_editor = QShortcut(
            QKeySequence("Alt+C"),
            self,
            self._open_column_editor,
        )
        self._shortcut_column_editor.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_settings = QShortcut(
            QKeySequence("Ctrl+,"),
            self,
            lambda: self._invoke_action("settings"),
        )
        self._shortcut_settings.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_command_palette = QShortcut(
            QKeySequence("Ctrl+K"),
            self,
            lambda: self._invoke_action("command_palette"),
        )
        self._shortcut_command_palette.setContext(Qt.ShortcutContext.WindowShortcut)

    def _wire_toolbar_signals(self) -> None:
        self.toolbar.image_requested.connect(self._on_insert_image_file)
        self.toolbar.skeleton_selected.connect(self._on_skeleton_selected)
        self.toolbar.add_template_requested.connect(lambda: self._invoke_action("add_template"))
        self.toolbar.edit_template_requested.connect(lambda ref: self._invoke_action("edit_template", ref))
        self.toolbar.table_requested.connect(self._on_insert_table)
        self.toolbar.checklist_requested.connect(self._on_insert_checklist)
        self.toolbar.copy_formatted_requested.connect(lambda: self._invoke_action("copy_formatted", self.get_active_editor()))
        self.toolbar.export_note_requested.connect(lambda: self._invoke_action("export_note", self.get_active_editor()))
        self.toolbar.export_file_requested.connect(lambda: self._invoke_action("export_file", self.get_active_editor()))
        self.toolbar.export_two_panes_requested.connect(lambda: self._invoke_action("export_two_panes"))
        self.toolbar.export_all_active_requested.connect(lambda: self._invoke_action("export_all_active"))
        self.toolbar.export_all_zip_requested.connect(self._on_export_notes_to_zip)
        self.toolbar.export_active_html_requested.connect(lambda: self._invoke_action("export_active_html", self.get_active_editor()))
        self.toolbar.print_active_requested.connect(lambda: self._invoke_action("print_active", self.get_active_editor()))
        self.toolbar.export_split_html_requested.connect(lambda: self._invoke_action("export_split_html"))
        self.toolbar.print_split_requested.connect(lambda: self._invoke_action("print_split"))
        self.toolbar.copy_client_email_requested.connect(lambda lang: self._invoke_action("copy_client_email", self.get_active_editor(), lang))
        self.toolbar.copy_psa_note_requested.connect(lambda lang: self._invoke_action("copy_psa_note", self.get_active_editor(), lang))
        self.toolbar.send_default_email_requested.connect(lambda: self._invoke_action("send_default_email", self.get_active_editor()))
        self.toolbar.summary_dialog_requested.connect(lambda: self._invoke_action("summary_dialog", self.get_active_editor()))
        self.toolbar.split_view_requested.connect(self.toggle_split_view)
        self.toolbar.compare_split_requested.connect(self.toggle_split_diff)
        self.toolbar.mini_hud_requested.connect(self.toggle_mini_hud_mode)
        self.toolbar.bind_opacity_title_bar(self.title_bar)
        self.toolbar.opacity_changed.connect(self._on_opacity_changed)
        self.btn_compare_split = self.toolbar.btn_compare_split
        self.toolbar.history_requested.connect(self._on_toolbar_history_button_clicked)
        self.toolbar.settings_requested.connect(lambda: self._invoke_action("settings"))
        self.toolbar.m365_requested.connect(self.switch_workspace)
        self.toolbar.command_palette_requested.connect(lambda: self._invoke_action("command_palette"))
        self.toolbar.quick_tools_requested.connect(self._open_quick_tools)
        self.toolbar.translate_requested.connect(lambda append_below: self._invoke_action("translate", self.get_active_editor(), append_below))
        self.toolbar.ocr_requested.connect(lambda: self._invoke_action("ocr", self.get_active_editor()))
        self.toolbar.kaomoji_requested.connect(
            lambda alternate_mode: self._invoke_action("kaomoji", self.get_active_editor(), alternate_mode)
        )
        self.toolbar.next_steps_requested.connect(
            lambda offline_only: self._invoke_action("suggest_next_steps", self.get_active_editor(), offline_only)
        )
        self.toolbar.pii_scrubber_requested.connect(
            lambda instant_copy: self._invoke_action("pii_scrubber", self.get_active_editor(), instant_copy)
        )
        self.toolbar.guideit_requested.connect(self._open_in_guideit)
        self.toolbar.stopwatch.time_updated.connect(self._on_stopwatch_time_updated)

    def _on_export_notes_to_zip(self) -> Any:
        """Triggers the shared categorized ZIP export workflow from DetachedTicketWindow."""
        if "export_all_zip" in self._action_handlers:
            return self._invoke_action("export_all_zip", self)
        return prompt_and_export_all_notes_zip(
            self,
            self.backup_service,
            status_callback=self.status_bar.showMessage,
            show_success_dialog=False,
        )

    def _invoke_action(self, name: str, *args: Any) -> Any:
        handler = self._action_handlers.get(name)
        if handler is not None:
            return handler(*args)
        if name == "kaomoji":
            editor = args[0] if args else self.get_active_editor()
            alternate_mode = bool(args[1]) if len(args) > 1 else False
            if editor is not None:
                saved_mode = self.get_kaomoji_color_mode()
                mode = opposite_kaomoji_color_mode(saved_mode) if alternate_mode else saved_mode
                editor.insert_random_kaomoji_line(single=False, color_mode=mode)
                editor.setFocus()
            return None
        if name == "command_palette":
            self._on_find_requested()
        elif name == "quick_tools":
            self.switch_workspace()
        return None

    def _init_history_drawer(self) -> Optional[HistoryDrawer]:
        if self.history_drawer is None and self.scratchpad_service is not None:
            self.history_drawer = HistoryDrawer(self.scratchpad_service, self)
            self.history_drawer.restore_requested.connect(self.restore_ticket_requested.emit)
            self.history_drawer.split_restore_requested.connect(self.split_restore_ticket_requested.emit)
            self.history_drawer.similar_mode_activated.connect(
                lambda: self._schedule_similar_tickets_refresh(force=True)
            )
            self.history_drawer.similar_refresh_requested.connect(
                lambda: self._schedule_similar_tickets_refresh(force=True)
            )
            self.history_drawer.recap_requested.connect(self._on_similar_recap_requested)
            self.addDockWidget(Qt.RightDockWidgetArea, self.history_drawer)
            self.resizeDocks([self.history_drawer], [340], Qt.Horizontal)
            self.history_drawer.hide()
            apply_glow_to_buttons([self.history_drawer])
            apply_glow_to_inputs([self.history_drawer])
        return self.history_drawer

    def _get_diagnosis_service(self) -> M365DiagnosisService:
        shared = self._action_handlers.get("m365_diagnosis_service")
        if isinstance(shared, M365DiagnosisService):
            return shared
        if not hasattr(self, "_local_diagnosis_service") or self._local_diagnosis_service is None:
            self._local_diagnosis_service = M365DiagnosisService()
        return self._local_diagnosis_service

    def _init_m365_workspace(self) -> M365LauncherWidget:
        if self.m365_workspace is None:
            builder = self._action_handlers.get("build_ollama_client")
            self.m365_workspace = M365LauncherWidget(
                self.main_stack,
                company_directory=self.company_directory,
                company_service=self.company_service,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                execution_coordinator=self._execution_coordinator,
                execution_owner=OWNER_DETACHED,
                ollama_client_factory=builder if callable(builder) else None,
                diagnosis_service=self._get_diagnosis_service(),
                skill_service=self._action_handlers.get("m365_skill_service"),
                custom_script_service=self._action_handlers.get("m365_custom_script_service"),
            )
            self.m365_workspace.back_requested.connect(self.show_notes_workspace)
            self.m365_workspace.note_modified.connect(self.note_modified.emit)
            self.m365_workspace.save_requested.connect(self.save_requested.emit)
            self.m365_workspace.status_message_requested.connect(self._on_child_status_message)
            self.m365_workspace.edit_template_requested.connect(
                lambda ref: self._invoke_action("edit_template", ref)
            )
            if self.scratchpad_service is not None:
                self.m365_workspace.update_templates_menu(
                    self.scratchpad_service.get_custom_templates(),
                    builtin_templates=self.scratchpad_service.get_builtin_templates(),
                )
            self.m365_workspace.link_company_to_active_ticket_requested.connect(
                self._on_m365_link_company_to_active_ticket
            )
            self.m365_workspace.open_company_directory_requested.connect(
                self._open_company_directory_for_company
            )
            self._wire_m365_active_ticket_button()
            self.main_stack.addWidget(self.m365_workspace)
            apply_glow_to_buttons([self.m365_workspace])
            apply_glow_to_inputs([self.m365_workspace])
            apply_glass_popups_to_window(self.m365_workspace)
            apply_visual_effects_to_window(
                self.m365_workspace,
                getattr(self, "_visual_effects_config", get_global_visual_effects_config()),
            )
        return self.m365_workspace

    def _init_history_search_page(self) -> Optional[HistorySearchPage]:
        if self.history_search_page is None and self._get_history_conn is not None:
            self.history_search_page = HistorySearchPage(
                get_conn=self._get_history_conn,
                parent=self.main_stack,
                guideit_bridge_service=self.guideit_bridge_service,
            )
            self.history_search_page.back_requested.connect(self.close_history_search_page)
            self.history_search_page.restore_requested.connect(self.restore_ticket_requested.emit)
            self.history_search_page.note_modified.connect(self.note_modified.emit)
            self.history_search_page.save_requested.connect(self.save_requested.emit)
            self.history_search_page.status_message_requested.connect(self._on_child_status_message)
            self.history_search_page.send_default_email_requested.connect(
                lambda: self._invoke_action("send_default_email", self.get_active_editor())
            )
            self.history_search_page.edit_template_requested.connect(
                lambda ref: self._invoke_action("edit_template", ref)
            )
            if self.scratchpad_service is not None:
                self.history_search_page.update_templates_menu(
                    self.scratchpad_service.get_custom_templates(),
                    builtin_templates=self.scratchpad_service.get_builtin_templates(),
                )
            self.history_search_page.ticket_panel_toggle.toggled.connect(self._on_history_ticket_panel_toggled)
            self.main_stack.addWidget(self.history_search_page)
            apply_glow_to_buttons([self.history_search_page])
            apply_glow_to_inputs([self.history_search_page])
            apply_glass_popups_to_window(self.history_search_page)
            apply_visual_effects_to_window(
                self.history_search_page,
                getattr(self, "_visual_effects_config", get_global_visual_effects_config()),
            )
        return self.history_search_page

    def _on_child_status_message(self, message: str, timeout_ms: int = 4000) -> None:
        self._show_notice_banner(message, timeout_ms)
        if hasattr(self, "status_bar"):
            self.status_bar.showMessage(message, timeout_ms)

    def _show_notice_banner(self, message: str, _timeout_ms: int = 4000) -> None:
        text = (message or "").strip()
        if not text:
            self.lbl_notice_banner.setVisible(False)
            self.lbl_notice_banner.setText("")
            return
        self.lbl_notice_banner.setText(text)
        self.lbl_notice_banner.setVisible(True)

    def clear_notice_banner(self) -> None:
        self.lbl_notice_banner.setVisible(False)
        self.lbl_notice_banner.setText("")

    def _wire_m365_active_ticket_button(self) -> None:
        if self.m365_workspace is None or not hasattr(self, "btn_m365_active_ticket"):
            return
        if not hasattr(self.m365_workspace, "ticket_panel_toggle"):
            return
        if getattr(self, "_m365_active_ticket_btn_wired", False):
            return
        self.btn_m365_active_ticket.setChecked(self.m365_workspace.ticket_panel_toggle.isChecked())
        self.m365_workspace.ticket_panel_toggle.toggled.connect(self.btn_m365_active_ticket.setChecked)
        self.m365_workspace.btn_active_ticket = self.btn_m365_active_ticket
        self._m365_active_ticket_btn_wired = True

    def _toggle_m365_active_ticket(self) -> None:
        """Toggles the Detached M365 active ticket sidebar."""
        if self.m365_workspace is not None and hasattr(self.m365_workspace, "ticket_panel_toggle"):
            self.m365_workspace.ticket_panel_toggle.setChecked(self.btn_m365_active_ticket.isChecked())

    def _toggle_company_active_ticket(self) -> None:
        """Toggles the Detached Company Directory active ticket sidebar."""
        if hasattr(self, "company_directory_page") and hasattr(self.company_directory_page, "ticket_panel_toggle"):
            self.company_directory_page.ticket_panel_toggle.setChecked(self.btn_company_active_ticket.isChecked())

    def _update_module_status_bar_buttons(self, is_m365: Optional[bool] = None) -> None:
        """Updates bottom status bar buttons for M365 vs Notes/History/Company Directory modes."""
        if is_m365 is None:
            is_m365 = self.is_m365_workspace
        is_company = (not is_m365) and self.is_company_directory_page
        for btn in (self.btn_status_hud, self.btn_m365, self.btn_toggle_drawer, self.btn_companies, self.btn_dock_back):
            btn.setVisible(True)
        self.btn_toggle_split.setVisible(not is_m365)
        if hasattr(self, "toolbar"):
            npp_cfg = getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
            show_compare = (
                (not is_m365)
                and (not self.is_history_search_page)
                and (not is_company)
                and bool(npp_cfg.split_diff_enabled)
            )
            self.toolbar.set_compare_split_visible(show_compare)
        if is_m365:
            self.btn_toggle_drawer.setChecked(False)
            self.btn_companies.setChecked(False)
        if hasattr(self, "btn_m365_active_ticket"):
            self.btn_m365_active_ticket.setVisible(bool(is_m365))
        if hasattr(self, "btn_company_active_ticket"):
            self.btn_company_active_ticket.setVisible(bool(is_company))

    def _keep_status_buttons_visible(self, _msg: str = "") -> None:
        self._update_module_status_bar_buttons()

    @property
    def active_pane(self) -> str:
        return self._active_pane

    @property
    def is_m365_workspace(self) -> bool:
        return self.m365_workspace is not None and self.main_stack.currentWidget() is self.m365_workspace

    @property
    def is_history_search_page(self) -> bool:
        return self.history_search_page is not None and self.main_stack.currentWidget() is self.history_search_page

    @property
    def is_company_directory_page(self) -> bool:
        return hasattr(self, "company_directory_page") and self.main_stack.currentWidget() is self.company_directory_page

    @property
    def is_picker_open(self) -> bool:
        return (
            not self.left_pane_stack.isHidden()
            and self.left_pane_stack.currentWidget() is self.ticket_picker_panel
        )

    @property
    def is_split_open(self) -> bool:
        return (
            self.secondary_tab_widget.count() > 0
            and not self.left_pane_stack.isHidden()
            and self.left_pane_stack.currentWidget() is self.secondary_tab_widget
        )

    @property
    def is_mini_hud(self) -> bool:
        return self._is_mini_hud

    def set_providers(
        self,
        *,
        directory_provider: Optional[Callable[[], dict[str, list[TicketLocationEntry]]]] = None,
        origin_provider: Optional[Callable[[int], Optional[DetachmentOrigin]]] = None,
        scratchpad_service: Any = None,
        image_service: Any = None,
        company_directory: Any = None,
        company_service: Any = None,
        execution_coordinator: Optional[M365ExecutionCoordinator] = None,
        get_history_conn: Optional[Callable[[], Any]] = None,
        action_handlers: Optional[dict[str, Callable[..., Any]]] = None,
        tts_coordinator: Any = None,
        guideit_bridge_service: Optional[GuideITBridgeService] = None,
        backup_service: Any = None,
        settings_service: Any = None,
    ) -> None:
        if directory_provider is not None:
            self._directory_provider = directory_provider
        if origin_provider is not None:
            self._origin_provider = origin_provider
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
            if self.history_drawer is None:
                self._init_history_drawer()
        if image_service is not None:
            self.image_service = image_service
        if company_directory is not None:
            self.company_directory = company_directory
        if company_service is not None:
            self.company_service = company_service
            if self.m365_workspace is not None:
                self.m365_workspace.company_service = company_service
        if hasattr(self, "company_directory_page"):
            self.company_directory_page.set_services(self.company_service, self.scratchpad_service)
        if execution_coordinator is not None:
            self._execution_coordinator = execution_coordinator
            if self.m365_workspace is not None:
                self.m365_workspace._execution_coordinator = execution_coordinator
        if get_history_conn is not None:
            self._get_history_conn = get_history_conn
            if self.history_search_page is None:
                self._init_history_search_page()
        if action_handlers is not None:
            self._action_handlers.update(action_handlers)
            if self.m365_workspace is not None:
                self.m365_workspace.set_skill_and_custom_services(
                    skill_service=self._action_handlers.get("m365_skill_service"),
                    custom_script_service=self._action_handlers.get("m365_custom_script_service"),
                )
        if tts_coordinator is not None:
            self.tts_coordinator = tts_coordinator
        if guideit_bridge_service is not None:
            self.guideit_bridge_service = guideit_bridge_service
        if settings_service is not None:
            self.settings_service = settings_service
            self.apply_autocomplete_config(self.settings_service.get_autocomplete_config())
            self.apply_editor_power_ops_config(self.settings_service.get_editor_power_ops_config())
            self.apply_notepadpp_features_config(self.settings_service.get_notepadpp_features_config())
            self.apply_spellcheck_config(self.settings_service.get_spellcheck_config())
            if self.history_search_page is not None:
                self.history_search_page.guideit_bridge_service = guideit_bridge_service

    def _sync_all_editor_widths(self) -> None:
        for tw in (self.tab_widget, self.secondary_tab_widget):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None:
                    ed.sync_document_width()

    def _sync_split_button_state(self) -> None:
        active = self.is_split_open or self.is_picker_open
        self.btn_toggle_split.setChecked(active)
        self.btn_toggle_split.setText("▭" if self.is_split_open else "◫")
        self.btn_toggle_split.setAccessibleName("Single View" if self.is_split_open else "Toggle Split View")
        self.toolbar.btn_split.blockSignals(True)
        self.toolbar.btn_split.setChecked(active)
        self.toolbar.btn_split.blockSignals(False)
        self.toolbar.set_split_export_actions_enabled(self.is_split_open)

    def switch_workspace(self) -> None:
        if self.is_m365_workspace:
            self.show_notes_workspace()
        else:
            self.show_m365_workspace()

    def show_m365_workspace(self) -> bool:
        """Switches DetachedTicketWindow to its M365LauncherWidget, bound to the detached active ticket."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        if self.is_history_search_page:
            self.close_history_search_page()
        if self.is_company_directory_page:
            self.close_company_directory_page()
        m365 = self._init_m365_workspace()
        active_ed = self.get_active_editor()
        if active_ed is not None:
            self.save_requested.emit(active_ed.scratchpad_id)
        ticket = (
            self.scratchpad_service.get_ticket(active_ed.scratchpad_id)
            if (active_ed is not None and self.scratchpad_service is not None)
            else None
        )
        m365.set_active_ticket(
            editor=active_ed,
            ticket_data=ticket,
            scratchpad_service=self.scratchpad_service,
            image_service=self.image_service,
            stopwatch=self.toolbar.stopwatch,
        )
        self.main_stack.setCurrentWidget(m365)
        fade_in_widget(self.main_stack)
        self.toolbar.hide()
        self.toolbar.secondary_toolbar.hide()
        if self.history_drawer is not None:
            self.history_drawer.hide()
        self.btn_m365.setText("📝")
        self.btn_m365.setToolTip("Return to T-Notes (Alt+F8)")
        self.btn_m365.setAccessibleName("T-Notes")
        self.btn_toggle_drawer.setChecked(False)
        self.btn_companies.setChecked(False)
        self._update_module_status_bar_buttons(is_m365=True)
        m365.schedule_suggestions_refresh(force=False)
        return True

    def _on_toolbar_history_button_clicked(self) -> None:
        """Top-bar button: toggles 🗒️ Active Ticket pane on History/Company pages, else 🕰️ History drawer."""
        if self.is_history_search_page and self.history_search_page is not None:
            self.history_search_page.ticket_panel_toggle.setChecked(self.toolbar.btn_history.isChecked())
        elif self.is_company_directory_page:
            self.company_directory_page.ticket_panel_toggle.setChecked(self.toolbar.btn_history.isChecked())
        else:
            self.toggle_history_drawer()

    def _on_history_ticket_panel_toggled(self, checked: bool) -> None:
        if self.is_history_search_page:
            self.toolbar.set_active_ticket_pane_checked(checked)

    def _on_company_ticket_panel_toggled(self, checked: bool) -> None:
        if self.is_company_directory_page:
            self.toolbar.set_active_ticket_pane_checked(checked)

    def show_notes_workspace(self) -> None:
        """Returns from Detached M365/History/Company Directory to Detached Notes and restores full editor textWidth()."""
        if self.m365_workspace is not None:
            self.m365_workspace.unbind_active_ticket()
        if self.history_search_page is not None:
            self.history_search_page.unbind_active_ticket()
        if hasattr(self, "company_directory_page"):
            self.company_directory_page.unbind_active_ticket()
        self.main_stack.setCurrentWidget(self.workspace_splitter)
        fade_in_widget(self.main_stack)
        self.toolbar.show()
        self.toolbar.secondary_toolbar.show()
        self.toolbar.check_responsive_mode(self.width())
        self.toolbar.set_history_button_mode("history")
        self.btn_m365.setText("🪟")
        self.btn_m365.setToolTip("M365 Launcher (Alt+F8)")
        self.btn_m365.setAccessibleName("M365 Launcher")
        self.btn_toggle_drawer.setChecked(False)
        self.btn_companies.setChecked(False)
        self._update_module_status_bar_buttons(is_m365=False)
        self._sync_all_editor_widths()
        active_ed = self.get_active_editor()
        self.toolbar.set_active_editor(active_ed)
        if active_ed is not None:
            self.toolbar.update_format_states(active_ed.currentCharFormat())
            active_ed.setFocus()
        self.update_header_for_current()
        if getattr(self, "_right_pane_was_visible", False) and self.history_drawer is not None:
            self.history_drawer.show()
            self._right_pane_was_visible = False

    def toggle_history_search_page(self) -> None:
        if self.is_history_search_page:
            self.close_history_search_page()
        else:
            self.open_history_search_page()

    def open_history_search_page(self, refresh_default: bool = True) -> bool:
        """Opens HistorySearchPage inside DetachedTicketWindow bound to its detached active editor."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        if self.is_m365_workspace:
            self.show_notes_workspace()
        if self.is_company_directory_page:
            self.close_company_directory_page()
        page = self._init_history_search_page()
        if page is None:
            return False
        active_ed = self.get_active_editor()
        if active_ed is not None:
            self.save_requested.emit(active_ed.scratchpad_id)
        ticket = (
            self.scratchpad_service.get_ticket(active_ed.scratchpad_id)
            if (active_ed is not None and self.scratchpad_service is not None)
            else None
        )
        page.set_active_ticket(
            editor=active_ed,
            ticket_data=ticket,
            scratchpad_service=self.scratchpad_service,
            image_service=self.image_service,
            stopwatch=self.toolbar.stopwatch,
        )
        ticket_ed = page.ticket_editor
        if ticket_ed is not None and not getattr(self, "_history_ticket_editor_wired", False):
            ticket_ed.currentCharFormatChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.selectionChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.cursorPositionChanged.connect(self._schedule_toolbar_format_sync)
            self._history_ticket_editor_wired = True

        if not self.is_history_search_page:
            was_open = bool(
                self.history_drawer is not None
                and (
                    self.history_drawer.isVisible()
                    if self.isVisible()
                    else (not self.history_drawer.isHidden())
                )
            )
            self._right_pane_was_visible = was_open
            if self.history_drawer is not None and (was_open or not self.history_drawer.isHidden()):
                self.history_drawer.hide()

        self.main_stack.setCurrentWidget(page)
        self.toolbar.set_active_editor(ticket_ed if active_ed is not None else None)
        if active_ed is not None and ticket_ed is not None:
            self.toolbar.update_format_states(ticket_ed.currentCharFormat())
            self.update_telemetry(ticket_ed)
        self.btn_toggle_drawer.setChecked(True)
        self.btn_m365.setText("🪟")
        self._update_module_status_bar_buttons(is_m365=False)
        self.toolbar.set_history_button_mode(
            "active_ticket",
            checked=page.ticket_panel_toggle.isChecked(),
        )
        if refresh_default:
            page.refresh_and_focus()
        return True

    def close_history_search_page(self) -> None:
        """Closes Detached HistorySearchPage back to Notes and restores full editor textWidth()."""
        self.show_notes_workspace()

    def toggle_company_directory_page(self) -> None:
        if self.is_company_directory_page:
            self.close_company_directory_page()
        else:
            self.open_company_directory_page()

    def open_company_directory_page(self) -> bool:
        """Opens CompanyDirectoryPage inside DetachedTicketWindow."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        if self.is_m365_workspace:
            self.show_notes_workspace()
        if self.is_history_search_page:
            self.close_history_search_page()
        active_ed = self.get_active_editor()
        if active_ed is not None:
            self.save_requested.emit(active_ed.scratchpad_id)
        ticket = (
            self.scratchpad_service.get_ticket(active_ed.scratchpad_id)
            if (active_ed is not None and self.scratchpad_service is not None)
            else None
        )
        self.company_directory_page.set_active_ticket(
            editor=active_ed,
            ticket_data=ticket,
            scratchpad_service=self.scratchpad_service,
            image_service=self.image_service,
            stopwatch=self.toolbar.stopwatch,
        )
        ticket_ed = self.company_directory_page.ticket_editor
        if ticket_ed is not None and not getattr(self, "_company_ticket_editor_wired", False):
            ticket_ed.currentCharFormatChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.selectionChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.cursorPositionChanged.connect(self._schedule_toolbar_format_sync)
            self._company_ticket_editor_wired = True

        if not self.is_company_directory_page:
            was_open = bool(
                self.history_drawer is not None
                and (
                    self.history_drawer.isVisible()
                    if self.isVisible()
                    else (not self.history_drawer.isHidden())
                )
            )
            self._right_pane_was_visible = was_open
            if self.history_drawer is not None and (was_open or not self.history_drawer.isHidden()):
                self.history_drawer.hide()

        self.main_stack.setCurrentWidget(self.company_directory_page)
        self.toolbar.set_active_editor(ticket_ed if active_ed is not None else None)
        if active_ed is not None and ticket_ed is not None:
            self.toolbar.update_format_states(ticket_ed.currentCharFormat())
            self.update_telemetry(ticket_ed)
        self.btn_companies.setChecked(True)
        self.btn_toggle_drawer.setChecked(False)
        self.btn_m365.setText("🪟")
        self._update_module_status_bar_buttons(is_m365=False)
        self.toolbar.set_history_button_mode(
            "active_ticket",
            checked=self.company_directory_page.ticket_panel_toggle.isChecked(),
        )
        self.company_directory_page.refresh_and_focus()
        if ticket:
            self.company_directory_page.select_company_for_ticket(ticket)
        return True

    def close_company_directory_page(self) -> None:
        """Closes Detached CompanyDirectoryPage back to Notes and restores editor textWidth()."""
        self.show_notes_workspace()

    def _sync_open_page_active_ticket(self) -> None:
        """Keeps an open M365, History, or Company Directory sidebar bound to DetachedTicketWindow's active ticket."""
        if self.is_m365_workspace and self.m365_workspace is not None:
            ed = self.get_active_editor()
            ticket = (
                self.scratchpad_service.get_ticket(ed.scratchpad_id)
                if (ed is not None and self.scratchpad_service is not None)
                else None
            )
            self.m365_workspace.set_active_ticket(
                editor=ed,
                ticket_data=ticket,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                stopwatch=self.toolbar.stopwatch,
            )
            return
        if not (self.is_history_search_page or self.is_company_directory_page):
            return
        ed = self.get_active_editor()
        ticket = (
            self.scratchpad_service.get_ticket(ed.scratchpad_id)
            if (ed is not None and self.scratchpad_service is not None)
            else None
        )
        page = self.history_search_page if self.is_history_search_page else self.company_directory_page
        if page is None:
            return
        if getattr(page, "_active_editor", None) is ed:
            page.refresh_active_ticket_metadata(ticket)
        else:
            page.set_active_ticket(
                editor=ed,
                ticket_data=ticket,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                stopwatch=self.toolbar.stopwatch,
            )
        ticket_ed = getattr(page, "ticket_editor", None)
        self.toolbar.set_active_editor(ticket_ed if ed is not None else None)
        if ed is not None and ticket_ed is not None:
            self.toolbar.update_format_states(ticket_ed.currentCharFormat())
            self.update_telemetry(ticket_ed)

    def _on_m365_link_company_to_active_ticket(self, company_id: str, company_name: str) -> None:
        """Links a company selected/suggested inside Detached M365 Launcher to the detached active ticket."""
        self._assign_company_to_active_ticket(company_name, company_id=company_id or None)

    def _assign_company_to_active_ticket(
        self,
        company_name: str,
        *,
        company_id: Optional[str] = None,
    ) -> None:
        """Assigns selected Company Directory client to DetachedTicketWindow's active ticket."""
        editor = self.get_active_editor()
        if editor is None or self.scratchpad_service is None:
            return
        tw = (
            self.secondary_tab_widget
            if (self._active_pane == DETACHED_SPLIT and self.is_split_open)
            else self.tab_widget
        )
        idx = tw.indexOf(editor)
        if idx < 0:
            return
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        t_num = ticket.get("ticket_number", "")
        title = ticket.get("title", "")
        matched = None
        if self.company_service is not None:
            if company_id:
                matched = self.company_service.get_company(company_id)
            if matched is None and company_name:
                matched = self.company_service.get_company_by_name(company_name)
        canonical_name = matched["display_name"] if matched is not None else company_name
        self.scratchpad_service.update_metadata(
            scratchpad_id=editor.scratchpad_id,
            ticket_number=t_num,
            client_name=canonical_name,
            title=title,
            company_id=matched["company_id"] if matched is not None else None,
        )
        elapsed = (
            self.toolbar.stopwatch.elapsed_seconds
            if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id
            else (ticket.get("elapsed_seconds", 0) or 0)
        )
        is_vip = self._is_ticket_vip(editor.scratchpad_id)
        tw.update_tab_title(
            index=idx,
            ticket_number=t_num,
            client_name=canonical_name,
            title=title,
            elapsed_seconds=elapsed,
            is_vip_requester=is_vip,
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        updated_ticket = (
            self.scratchpad_service.get_ticket(editor.scratchpad_id)
            or {
                "id": editor.scratchpad_id,
                "ticket_number": t_num,
                "client_name": canonical_name,
                "title": title,
                "company_id": matched["company_id"] if matched is not None else None,
            }
        )
        self.update_header_for_current()
        self.company_directory_page.refresh_active_ticket_metadata(updated_ticket)
        self.company_directory_page.refresh_list(preserve_selection=True)
        if self.is_history_search_page and self.history_search_page is not None:
            self.history_search_page.refresh_active_ticket_metadata(updated_ticket)
        if self.m365_workspace is not None and self.is_m365_workspace:
            if hasattr(self.m365_workspace, "ticket_sidebar"):
                self.m365_workspace.ticket_sidebar.refresh_metadata(updated_ticket)
            self.m365_workspace.sync_company_from_active_ticket(updated_ticket)
        editor.refresh_spellcheck_company_context()
        if hasattr(self, "status_bar"):
            self.status_bar.showMessage(f"✓ Set active ticket client to '{canonical_name}'", 3500)

    def _open_m365_for_company(self, company_id: str) -> None:
        """Navigates from Detached Company Directory to M365 Launcher with company pre-selected."""
        self.close_company_directory_page()
        if self.show_m365_workspace() and self.m365_workspace is not None:
            self.m365_workspace.select_company_by_id(company_id, self.company_service)

    def _focus_ticket_from_company_directory(self, scratchpad_id: int) -> None:
        """Closes Detached Company Directory and focuses the chosen tab (or delegates to Main)."""
        for pane_slot, tw in ((DETACHED_LEFT, self.tab_widget), (DETACHED_SPLIT, self.secondary_tab_widget)):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None and ed.scratchpad_id == scratchpad_id:
                    self.close_company_directory_page()
                    if pane_slot == DETACHED_SPLIT and self.left_pane_stack.isHidden():
                        self.left_pane_stack.setCurrentWidget(self.secondary_tab_widget)
                        self.left_pane_stack.show()
                    tw.setCurrentIndex(i)
                    self._on_pane_activated(pane_slot)
                    ed.sync_document_width()
                    ed.setFocus()
                    self.update_header_for_current()
                    return
        self.close_company_directory_page()
        self.focus_ticket_requested.emit(scratchpad_id)

    def _restore_ticket_from_company_directory(self, scratchpad_id: int) -> None:
        """Closes Detached Company Directory and restores an archived ticket into Detached Window."""
        self.close_company_directory_page()
        self.restore_ticket_requested.emit(scratchpad_id)

    def _split_restore_ticket_from_company_directory(self, scratchpad_id: int) -> None:
        """Closes Detached Company Directory and restores an archived ticket into Detached Split."""
        self.close_company_directory_page()
        self.split_restore_ticket_requested.emit(scratchpad_id)

    def _open_summary_formatter_dialog(
        self,
        _auto_trigger_handoff: bool = False,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> None:
        """Opens SummaryFormatterDialog scoped to the detached window's active editor."""
        self._invoke_action("summary_dialog", target_editor or self.get_active_editor())

    def _is_ticket_vip(self, scratchpad_id: Optional[int]) -> bool:
        if not scratchpad_id or self.scratchpad_service is None:
            return False
        if not hasattr(self.scratchpad_service, "is_ticket_vip_requester"):
            return False
        try:
            return bool(self.scratchpad_service.is_ticket_vip_requester(int(scratchpad_id)))
        except Exception:
            return False

    def _get_ticket_contact_tooltip_lines(self, scratchpad_id: Optional[int]) -> list[str]:
        if not scratchpad_id or self.scratchpad_service is None:
            return []
        if not hasattr(self.scratchpad_service, "get_ticket_contacts_bundle"):
            return []
        try:
            bundle = self.scratchpad_service.get_ticket_contacts_bundle(int(scratchpad_id))
            return format_contacts_tooltip_lines(bundle)
        except Exception:
            return []

    def _send_contact_email_to_m365(self, company_id: str = "", email: str = "") -> None:
        """Lazily initializes Detached M365 workspace and populates target UPN from a contact email."""
        clean_email = (email or "").strip()
        if not clean_email:
            return
        ws = self._init_m365_workspace()
        if company_id and hasattr(ws, "select_company_by_id") and not getattr(ws, "_is_live_connected", False):
            try:
                ws.select_company_by_id(company_id, self.company_service)
            except Exception:
                pass
        panel = getattr(ws, "company_panel", None)
        if panel is not None and hasattr(panel, "set_target_values_programmatically"):
            panel.set_target_values_programmatically(upn_value=clean_email)
        elif panel is not None and hasattr(panel, "target_upn"):
            panel.target_upn.setText(clean_email)
            if hasattr(ws, "context_service"):
                ws.context_service.set_target(clean_email, panel.target_object_id.text())
        if hasattr(self, "status_bar"):
            self.status_bar.showMessage(f"⚡ M365 target set to {clean_email}", 3500)

    def _refresh_open_ticket_metadata_from_db(self) -> None:
        """Refreshes open detached tab titles, VIP badges, and header readout after company/contact changes."""
        if self.scratchpad_service is None:
            return
        for tw in (self.tab_widget, self.secondary_tab_widget):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is None:
                    continue
                ticket = self.scratchpad_service.get_ticket(ed.scratchpad_id)
                if not ticket:
                    continue
                elapsed = (
                    self.toolbar.stopwatch.elapsed_seconds
                    if self.toolbar.stopwatch.current_scratchpad_id == ed.scratchpad_id
                    else (ticket.get("elapsed_seconds", 0) or 0)
                )
                is_vip = self._is_ticket_vip(ed.scratchpad_id)
                tw.update_tab_title(
                    index=i,
                    ticket_number=ticket.get("ticket_number", ""),
                    client_name=ticket.get("client_name", ""),
                    title=ticket.get("title", ""),
                    elapsed_seconds=elapsed,
                    is_vip_requester=is_vip,
                    contact_lines=self._get_ticket_contact_tooltip_lines(ed.scratchpad_id),
                )
        self.update_header_for_current()

    def _edit_tab_metadata(self, tw: TechPadTabWidget, index: int) -> None:
        """Opens EditTicketDialog for a detached tab and updates tab + status readout."""
        editor = tw.get_editor_at(index)
        if editor is None or self.scratchpad_service is None:
            return
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        builder = self._action_handlers.get("build_ollama_client")
        ollama_client = builder() if callable(builder) else None
        dlg = EditTicketDialog(
            ticket_number=ticket.get("ticket_number", ""),
            client_name=ticket.get("client_name", ""),
            title=ticket.get("title", ""),
            parent=self,
            company_id=ticket.get("company_id"),
            company_service=self.company_service,
            tab_color=tw.get_tab_color(index).name(),
            note_text=editor.toPlainText(),
            ollama_client=ollama_client,
            ticket_id=editor.scratchpad_id,
            scratchpad_service=self.scratchpad_service,
            guideit_bridge_service=self.guideit_bridge_service,
            on_open_in_guideit=lambda dom, q: self._open_in_guideit(
                target_editor=editor,
                domain_id=dom,
                search_query=q,
            ),
            on_send_to_m365=self._send_contact_email_to_m365,
            on_manage_company_contacts=self._open_company_directory_for_company,
        )
        self._last_edit_ticket_dialog = dlg
        if dlg.exec():
            data = dlg.get_data()
            if dlg.selected_tab_color:
                tw.set_tab_color(editor.scratchpad_id, dlg.selected_tab_color)
            if dlg.triage_pill_to_insert:
                editor.insert_triage_badge(dlg.triage_pill_to_insert)
            self.scratchpad_service.update_metadata(
                scratchpad_id=editor.scratchpad_id,
                ticket_number=data["ticket_number"],
                client_name=data["client_name"],
                title=data["title"],
                company_id=data.get("company_id"),
            )
            if hasattr(dlg, "get_contacts_data") and hasattr(self.scratchpad_service, "save_ticket_contacts"):
                self.scratchpad_service.save_ticket_contacts(
                    editor.scratchpad_id,
                    **dlg.get_contacts_data(),
                )
            if hasattr(dlg, "selected_assignments") and hasattr(self.scratchpad_service, "persist_ticket_taxonomy"):
                try:
                    self.scratchpad_service.persist_ticket_taxonomy(
                        editor.scratchpad_id,
                        dlg.selected_assignments(),
                        replace_existing=True,
                        extra_nodes=dlg.extra_selector_nodes(),
                    )
                except Exception:
                    pass
            self.sync_ticket_tag_badges(editor.scratchpad_id)
            elapsed = (
                self.toolbar.stopwatch.elapsed_seconds
                if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id
                else (ticket.get("elapsed_seconds", 0) or 0)
            )
            is_vip = self._is_ticket_vip(editor.scratchpad_id)
            tw.update_tab_title(
                index=index,
                ticket_number=data["ticket_number"],
                client_name=data["client_name"],
                title=data["title"],
                elapsed_seconds=elapsed,
                is_vip_requester=is_vip,
                contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
            )
            updated_ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {
                "ticket_number": data["ticket_number"],
                "client_name": data["client_name"],
                "company_id": data.get("company_id"),
                "title": data["title"],
            }
            self.update_header_for_current()
            if hasattr(self, "company_directory_page"):
                self.company_directory_page.refresh_active_ticket_metadata(updated_ticket)
                if self.is_company_directory_page:
                    self.company_directory_page.refresh_list(preserve_selection=True)
            if (
                self.m365_workspace is not None
                and getattr(self.m365_workspace, "_active_editor", None) is editor
            ):
                self.m365_workspace.sync_company_from_active_ticket(updated_ticket)
            editor.refresh_spellcheck_company_context()

    def toggle_history_drawer(self) -> None:
        if self.is_history_search_page:
            was_visible = getattr(self, "_right_pane_was_visible", False)
            self._right_pane_was_visible = False
            self.close_history_search_page()
            if was_visible and self.history_drawer is not None:
                self.history_drawer.hide()
                return
        elif self.is_company_directory_page:
            was_visible = getattr(self, "_right_pane_was_visible", False)
            self._right_pane_was_visible = False
            self.close_company_directory_page()
            if was_visible and self.history_drawer is not None:
                self.history_drawer.hide()
                return
        drawer = self._init_history_drawer()
        if drawer is None:
            return
        if drawer.isVisible():
            self._similar_debounce_timer.stop()
            drawer.hide()
        else:
            drawer.refresh_list()
            drawer.show()
            if drawer.is_similar_mode:
                self._schedule_similar_tickets_refresh(force=True)

    def _build_similar_tickets_service(self) -> SimilarTicketsService:
        builder = self._action_handlers.get("build_ollama_client")
        ollama = builder() if callable(builder) else OllamaClient()
        embed_getter = self._action_handlers.get("get_embed_model")
        embed_model = (embed_getter() if callable(embed_getter) else "") or "qwen3-embedding:0.6b"
        return SimilarTicketsService(
            self.scratchpad_service,
            ollama,
            embed_model=embed_model,
        )

    def _capture_active_ticket_request(self) -> Optional[TicketContextRequest]:
        editor = self.get_active_editor()
        if editor is None:
            return None
        doc = editor.document()
        plain_text = doc.toPlainText() if doc is not None else ""
        cursor = editor.textCursor()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        selection_text = plain_text[start:end] if end > start else ""
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if self.scratchpad_service else {}
        ticket = ticket or {}
        title = " — ".join(
            part
            for part in (
                str(ticket.get("ticket_number", "") or "").strip(),
                str(ticket.get("client_name", "") or "").strip(),
                str(ticket.get("title", "") or "").strip(),
            )
            if part
        )
        elapsed_seconds = int(ticket.get("elapsed_seconds") or 0)
        if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id:
            elapsed_seconds = max(elapsed_seconds, int(self.toolbar.stopwatch.elapsed_seconds))
        ticket_id_str = str(editor.scratchpad_id)
        last_m365_summary = self._get_diagnosis_service().get_latest_summary(ticket_id_str)
        return TicketContextRequest(
            ticket_id=ticket_id_str,
            title=title,
            plain_text=plain_text,
            selection_text=selection_text,
            selection_start=start,
            selection_end=end,
            elapsed_seconds=elapsed_seconds,
            last_m365_summary=last_m365_summary,
        )

    def _resolve_quick_tools_editor(
        self,
        target_editor: Optional[TechPadEditor] = None,
    ) -> Optional[TechPadEditor]:
        if target_editor is not None:
            return target_editor
        focus_w = QApplication.focusWidget()
        if isinstance(focus_w, TechPadEditor) and focus_w.window() is self:
            return focus_w
        if focus_w is not None and isinstance(focus_w.parent(), TechPadEditor) and focus_w.window() is self:
            return focus_w.parent()
        if self.is_m365_workspace and self.m365_workspace is not None and getattr(self.m365_workspace, "ticket_editor", None) is not None:
            return self.m365_workspace.ticket_editor
        if self.is_history_search_page and self.history_search_page is not None and getattr(self.history_search_page, "ticket_editor", None) is not None:
            return self.history_search_page.ticket_editor
        if self.is_company_directory_page and getattr(self.company_directory_page, "ticket_editor", None) is not None:
            return self.company_directory_page.ticket_editor
        return self.get_active_editor()

    def _send_extracted_entity_to_m365(self, upn: str = "", object_id: str = "") -> None:
        """Populates DetachedTicketWindow's M365 Workspace target UPN/GUID from extracted note entities."""
        if not self.show_m365_workspace() or self.m365_workspace is None:
            return
        panel = self.m365_workspace.company_panel
        if upn:
            panel.target_upn.setText(upn)
        if object_id:
            panel.target_object_id.setText(object_id)
        self.m365_workspace.context_service.set_target(
            panel.target_upn.text(),
            panel.target_object_id.text(),
        )
        summary = upn or object_id
        if summary and hasattr(self, "status_bar"):
            self.status_bar.showMessage(f"☁️ Sent M365 target '{summary}' to workspace.", 3500)

    def _open_company_directory_for_company(self, company_id: str) -> None:
        """Opens DetachedTicketWindow's Company Directory page pre-selected to company_id."""
        if self.open_company_directory_page() and hasattr(self, "company_directory_page"):
            self.company_directory_page.select_company_by_id(company_id)

    def _open_quick_tools(
        self,
        *,
        target_editor: Optional[TechPadEditor] = None,
        show_modal: bool = False,
    ) -> QuickToolsDialog:
        """Opens independent non-modal 8-Tab Smart Entity Extractor & Tech Quick-Tools for DetachedTicketWindow."""
        editor = self._resolve_quick_tools_editor(target_editor)
        text = editor.toPlainText().replace("\u2029", "\n") if editor else ""

        existing = getattr(self, "_quick_tools_dialog", None)
        if existing is not None and not show_modal and target_editor is None:
            try:
                if existing.isVisible():
                    existing.refresh_from_note(text)
                    if existing.isMinimized():
                        existing.showNormal()
                    existing.show()
                    existing.raise_()
                    existing.activateWindow()
                    return existing
            except RuntimeError:
                self._quick_tools_dialog = None

        def _read_current_note() -> str:
            active = self._resolve_quick_tools_editor(target_editor) or editor
            if active is None:
                return ""
            return active.toPlainText().replace("\u2029", "\n")

        def _insert_into_note(value: str) -> None:
            active = self._resolve_quick_tools_editor(target_editor) or editor
            if active is None:
                return
            plain_fmt = QTextCharFormat()
            plain_fmt.setAnchor(False)
            plain_fmt.setAnchorHref("")
            plain_fmt.setFontUnderline(False)
            plain_fmt.clearForeground()
            plain_fmt.setForeground(QColor("#cccccc"))
            cursor = active.textCursor()
            cursor.beginEditBlock()
            try:
                cursor.setCharFormat(plain_fmt)
                cursor.insertText(value, plain_fmt)
            finally:
                cursor.endEditBlock()
            active.setTextCursor(cursor)
            active.setCurrentCharFormat(plain_fmt)
            active.setFocus()
            active.reset_horizontal_scroll()
            active.sync_editor_overlays()

        builder = self._action_handlers.get("build_ollama_client")
        ollama = builder() if callable(builder) else OllamaClient()
        m365_hints = load_verified_m365_catalog_hints(
            getattr(getattr(self, "m365_workspace", None), "catalog_service", None)
        )
        dlg = QuickToolsDialog(
            note_text=text,
            on_insert_text=_insert_into_note if editor is not None else None,
            on_send_to_m365=self._send_extracted_entity_to_m365,
            ai_service=QuickToolsAiService(ollama, model=ollama.model),
            m365_catalog_hints=m365_hints,
            company_service=self.company_service,
            on_assign_company=self._assign_company_to_active_ticket,
            on_open_company_directory=self._open_company_directory_for_company,
            on_open_m365_company=self._open_m365_for_company,
            settings_service=self.settings_service,
            note_provider=_read_current_note if editor is not None else None,
            parent=self,
        )

        def _clear_qt_ref(*_args) -> None:
            if getattr(self, "_quick_tools_dialog", None) is dlg:
                self._quick_tools_dialog = None

        dlg.finished.connect(_clear_qt_ref)
        dlg.destroyed.connect(_clear_qt_ref)
        self._quick_tools_dialog = dlg
        if show_modal:
            dlg.exec()
        else:
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
        return dlg

    def _insert_m365_diagnosis_note(self) -> None:
        """Triggers 1-click M365 Diagnosis Note insertion for the detached active ticket."""
        req = self._capture_active_ticket_request()
        if req is None or not self.show_m365_workspace() or self.m365_workspace is None:
            return
        self.m365_workspace.trigger_insert_diagnosis_note(use_ollama=True, ticket_request=req)

    def _open_translation_dialog(self) -> None:
        """Context-menu entry point delegating to FR-to-EN selection translation."""
        self._invoke_action("translate", self.get_active_editor(), False)

    def _open_m365_suggester(self) -> None:
        """Snapshot active detached ticket, open M365 Launcher, and suggest diagnostics."""
        req = self._capture_active_ticket_request()
        if not self.show_m365_workspace() or self.m365_workspace is None:
            return
        self.m365_workspace.trigger_suggestions_for_request(req, force=True)

    def _on_screenshot_ocr_indexed(self, scratchpad_id: int, image_name: str) -> None:
        """Schedules optional CPU embedding refresh and notifies technician in DetachedTicketWindow."""
        sched = self._action_handlers.get("schedule_embedding_index")
        if callable(sched):
            sched()
        if getattr(self, "status_bar", None) is not None:
            self.status_bar.showMessage(
                "Saved screenshot OCR to FTS5 History Search (Ctrl+Shift+F & Alt+H)",
                4000,
            )

    def _open_similar_tickets(self) -> None:
        """Opens DetachedTicketWindow's right-side History drawer directly to 🧭 Similar."""
        if self.is_m365_workspace or self.is_history_search_page or self.is_company_directory_page:
            self.show_notes_workspace()
        self._right_pane_was_visible = False
        drawer = self._init_history_drawer()
        if drawer is None:
            return
        drawer.show()
        drawer.set_mode("similar")
        self._schedule_similar_tickets_refresh(force=True)

    def _schedule_similar_tickets_refresh(self, *, force: bool = False) -> None:
        if (
            self.history_drawer is None
            or not self.history_drawer.isVisible()
            or not self.history_drawer.is_similar_mode
        ):
            self._similar_debounce_timer.stop()
            return
        if force:
            self._similar_debounce_timer.stop()
            self._run_similar_tickets_search(force=True)
        else:
            self._similar_debounce_timer.start(1200)

    def _run_similar_tickets_search(self, *, force: bool = False) -> None:
        if (
            self.history_drawer is None
            or not self.history_drawer.isVisible()
            or not self.history_drawer.is_similar_mode
        ):
            return
        req = self._capture_active_ticket_request()
        if req is None:
            self._similar_request_seq += 1
            self._similar_last_signature = ""
            self.history_drawer.render_similar_matches([])
            return
        ctx = self._similar_context_builder.build(req)
        svc = self._build_similar_tickets_service()
        sig = svc.compute_signature(ctx)
        if not force and sig == self._similar_last_signature:
            return
        self._similar_request_seq += 1
        seq = self._similar_request_seq
        self._similar_last_signature = sig
        self.history_drawer.set_similar_loading(True)
        worker = SimilarTicketsWorker(svc, ctx, request_seq=seq, signature=sig, limit=5, use_semantic=True)
        worker.signals.finished.connect(self._on_similar_tickets_ready)
        worker.signals.failed.connect(self._on_similar_tickets_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_similar_tickets_ready(self, request_seq: int, _signature: str, matches: list) -> None:
        if request_seq != self._similar_request_seq:
            return
        if self.history_drawer is not None:
            self.history_drawer.render_similar_matches(matches)

    def _on_similar_tickets_failed(self, request_seq: int, _signature: str, _err: str) -> None:
        if request_seq != self._similar_request_seq:
            return
        if self.history_drawer is not None:
            self.history_drawer.render_similar_matches([])

    def _on_similar_recap_requested(self, ticket_id: str, past_title: str) -> None:
        if self.history_drawer is None or self.scratchpad_service is None:
            return
        try:
            tid_int = int(ticket_id)
        except (TypeError, ValueError):
            return
        ticket = self.scratchpad_service.get_ticket(tid_int)
        if not ticket:
            self.history_drawer.set_card_recap(ticket_id, "Ticket body unavailable.", "offline_extract")
            return
        doc = QTextDocument()
        doc.setHtml(ticket.get("content_html", "") or "")
        past_plain_text = doc.toPlainText()
        req = self._capture_active_ticket_request()
        ctx = (
            self._similar_context_builder.build(req)
            if req is not None
            else TicketContext(
                ticket_id="",
                title="",
                clean_text="",
                selection_text="",
                selection_start=0,
                selection_end=0,
            )
        )
        worker = ResolutionRecapWorker(
            self._build_similar_tickets_service(),
            ctx,
            ticket_id=ticket_id,
            past_title=past_title or ticket.get("title", ""),
            past_plain_text=past_plain_text,
        )
        worker.signals.finished.connect(self._on_similar_recap_ready)
        worker.signals.failed.connect(self._on_similar_recap_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_similar_recap_ready(self, ticket_id: str, summary_text: str, engine: str) -> None:
        if self.history_drawer is not None:
            self.history_drawer.set_card_recap(ticket_id, summary_text, engine)

    def _on_similar_recap_failed(self, ticket_id: str, err: str) -> None:
        if self.history_drawer is not None:
            self.history_drawer.set_card_recap(ticket_id, f"Recap unavailable: {err}", "offline_extract")

    def _on_insert_image_file(self) -> None:
        editor = self.get_active_editor()
        if editor is None:
            return
        if "insert_image" in self._action_handlers:
            self._action_handlers["insert_image"](editor)
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Screenshot or Image",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if file_path:
            with open(file_path, "rb") as f:
                editor.insert_embedded_image(f.read())

    def _on_skeleton_selected(self, skeleton_name: str) -> None:
        editor = self.get_active_editor()
        if editor is None:
            return
        if "skeleton_selected" in self._action_handlers:
            self._action_handlers["skeleton_selected"](editor, skeleton_name)
            return
        if self.scratchpad_service is not None:
            html = self.scratchpad_service.get_skeleton_html(skeleton_name)
            if html:
                if hasattr(editor, "insert_template_html"):
                    editor.insert_template_html(html)
                else:
                    editor.textCursor().insertHtml(html)

    def _on_insert_checklist(self) -> None:
        editor = self.get_active_editor()
        if editor is not None:
            editor.insert_checklist_item()

    def _on_insert_table(
        self,
        rows: int = 3,
        cols: int = 3,
        has_header: bool = True,
    ) -> None:
        editor = self.get_active_editor()
        if editor is not None:
            editor.insert_table(rows, cols, has_header=has_header)
            editor.setFocus()

    def _on_find_requested(self) -> None:
        editor = self.get_active_editor()
        if editor is not None and hasattr(editor, "show_find_replace"):
            editor.show_find_replace(replace_mode=False)

    def _on_replace_requested(self) -> None:
        editor = self.get_active_editor()
        if editor is not None and hasattr(editor, "show_find_replace"):
            editor.show_find_replace(replace_mode=True)

    def _on_opacity_changed(self, value: int) -> None:
        clamped = max(60, min(100, int(value)))
        self.setWindowOpacity(clamped / 100.0)

    def toggle_mini_hud_mode(self) -> None:
        """Toggles Always-on-Top Mini-HUD mode for DetachedTicketWindow without Qt.Tool/Qt.Popup."""
        if self._is_mini_hud:
            self._disable_mini_hud()
        else:
            self._enable_mini_hud()

    def _enable_mini_hud(self) -> None:
        self._saved_normal_geometry = self.saveGeometry()
        self._saved_was_maximized = self.isMaximized()
        self._saved_drawer_visible = bool(self.history_drawer and self.history_drawer.isVisible())
        self._saved_split_was_open = self.is_split_open
        if self._saved_was_maximized:
            self.showNormal()
        self._is_mini_hud = True
        if self.history_drawer is not None:
            self.history_drawer.hide()
        self.left_pane_stack.hide()
        self.tab_widget.set_hud_nav_arrows_visible(not self.is_m365_workspace)
        self.toolbar.set_mini_hud_state(True)
        self.setMinimumSize(340, 200)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.show()

        screen: Optional[QScreen] = (
            QGuiApplication.screenAt(self.geometry().center())
            or self.screen()
            or QGuiApplication.primaryScreen()
        )
        if screen is not None:
            avail = screen.availableGeometry()
            sidebar_w = min(440, avail.width())
            sidebar_h = max(200, avail.height())
            self.setGeometry(avail.x() + avail.width() - sidebar_w, avail.y(), sidebar_w, sidebar_h)
        self.toolbar.check_responsive_mode(self.width())
        self.update_header_for_current()

    def _disable_mini_hud(self) -> None:
        self._is_mini_hud = False
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
        self.setMinimumSize(660, 400)
        self.tab_widget.set_hud_nav_arrows_visible(False)
        self.toolbar.set_mini_hud_state(False)
        if self._saved_was_maximized:
            self.showMaximized()
        elif self._saved_normal_geometry:
            self.restoreGeometry(self._saved_normal_geometry)
            self.show()
        else:
            self.show()
        if self._saved_split_was_open and self.secondary_tab_widget.count() > 0:
            self.left_pane_stack.setCurrentWidget(self.secondary_tab_widget)
            self.left_pane_stack.show()
        if self._saved_drawer_visible and self.history_drawer is not None:
            self.history_drawer.show()
        self.toolbar.check_responsive_mode(self.width())
        self._sync_all_editor_widths()
        self.update_header_for_current()

    def _schedule_toolbar_format_sync(self, *_args: Any) -> None:
        self._toolbar_sync_timer.start(75)

    def _flush_toolbar_format_sync(self) -> None:
        editor = None
        if self.is_history_search_page and self.history_search_page is not None and getattr(self.history_search_page, "_active_editor", None) is not None:
            editor = self.history_search_page.ticket_editor
        elif self.is_company_directory_page and getattr(self.company_directory_page, "_active_editor", None) is not None:
            editor = self.company_directory_page.ticket_editor
        if editor is None:
            editor = self.get_active_editor()
        if editor is not None and getattr(editor, "_content_loaded", True):
            self.toolbar.update_format_states(editor.currentCharFormat())

    def _schedule_telemetry_update(self, editor: Optional[TechPadEditor] = None) -> None:
        target = editor or self.get_active_editor()
        self._pending_telemetry_editor = target
        char_count = (
            target.document().characterCount()
            if (target is not None and target.document() is not None and getattr(target, "_content_loaded", True))
            else 0
        )
        self._telemetry_timer.start(compute_telemetry_debounce_ms(char_count))

    def _flush_telemetry_update(self) -> None:
        target = self._pending_telemetry_editor or self.get_active_editor()
        self._pending_telemetry_editor = None
        if target is not None and not getattr(target, "_content_loaded", True):
            return
        self.update_telemetry(target)

    def update_telemetry(self, editor: Optional[TechPadEditor] = None) -> None:
        target = editor or self.get_active_editor()
        self.lbl_telemetry.setText(format_telemetry_text(target))

    def _update_related_history_pill(self, editor: Optional[TechPadEditor] = None) -> None:
        target = editor or self.get_active_editor()
        if target is None or self.scratchpad_service is None:
            self._related_history_state = ("", "", 0)
            self.btn_related_history.setVisible(False)
            return
        ticket = self.scratchpad_service.get_ticket(target.scratchpad_id) or {}
        title = ticket.get("title", "") or ""
        client = ticket.get("client_name", "") or ""
        note_text = target.toPlainText()
        results, total, query = self.scratchpad_service.find_related_history(
            title=title,
            note_text=note_text,
            client=client,
            limit=5,
        )
        self._related_history_state = (query, client, total)
        if total <= 0:
            self.btn_related_history.setVisible(False)
            self.btn_related_history.setToolTip("No related archived tickets found")
            return
        self.btn_related_history.setText(f"💡 {total} Related")
        preview_lines = [
            f"• #{r.ticket_number}"
            + (f" ({r.client})" if r.client else "")
            + (f" — {r.title}" if r.title else "")
            for r in results[:4]
        ]
        self.btn_related_history.setToolTip(
            "Related past tickets (click to open side-by-side):\n" + "\n".join(preview_lines)
        )
        self.btn_related_history.setVisible(
            (not self.is_m365_workspace) and (not self.is_history_search_page)
        )

    def _on_related_history_pill_clicked(self) -> None:
        query, client, total = self._related_history_state
        if total <= 0:
            return
        if self.open_history_search_page(refresh_default=False) and self.history_search_page is not None:
            self.history_search_page.open_for_related_query(query=query, client=client)

    def _on_stopwatch_time_updated(self, scratchpad_id: int, elapsed_seconds: int) -> None:
        """Persists stopwatch seconds and updates detached tab titles with live (Nm) elapsed time."""
        if self.scratchpad_service is not None:
            self.scratchpad_service.update_elapsed_time(scratchpad_id, elapsed_seconds)
            ticket = self.scratchpad_service.get_ticket(scratchpad_id)
        else:
            ticket = None
        if not ticket:
            return
        for tw in (self.tab_widget, self.secondary_tab_widget):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None and ed.scratchpad_id == scratchpad_id:
                    tw.update_tab_title(
                        index=i,
                        ticket_number=ticket.get("ticket_number", ""),
                        client_name=ticket.get("client_name", ""),
                        title=ticket.get("title", ""),
                        elapsed_seconds=elapsed_seconds,
                    )
                    break

    def flush_stopwatch_for(self, scratchpad_id: int) -> int:
        """Saves and pauses detached stopwatch if tracking scratchpad_id, returning elapsed seconds."""
        sw = self.toolbar.stopwatch
        if sw.current_scratchpad_id == scratchpad_id:
            elapsed = sw.elapsed_seconds
            sw.pause_timer()
            if self.scratchpad_service is not None:
                self.scratchpad_service.update_elapsed_time(scratchpad_id, elapsed)
            return elapsed
        if self.scratchpad_service is not None:
            ticket = self.scratchpad_service.get_ticket(scratchpad_id)
            if ticket:
                return ticket.get("elapsed_seconds", 0) or 0
        return 0

    def _sync_stopwatch_to_editor(self, editor: Optional[TechPadEditor], *, ticket: Optional[dict] = None) -> None:
        sw = self.toolbar.stopwatch
        if editor is None:
            sw.pause_timer()
            return
        if sw.current_scratchpad_id == editor.scratchpad_id:
            return
        if ticket is None and self.scratchpad_service is not None:
            ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id)
        elapsed = (ticket.get("elapsed_seconds", 0) or 0) if ticket else 0
        sw.load_scratchpad(
            scratchpad_id=editor.scratchpad_id,
            elapsed_seconds=elapsed,
            auto_start=True,
        )

    def _wire_editor_focus_pane(self, editor: TechPadEditor, pane_slot: str) -> None:
        editor.setProperty("_detached_slot", pane_slot)
        if not editor.property("_detached_focus_wired"):
            editor.setProperty("_detached_focus_wired", True)
            editor.editor_focused.connect(self._on_detached_editor_focused)
            editor.currentCharFormatChanged.connect(self._schedule_toolbar_format_sync)
            editor.selectionChanged.connect(self._schedule_toolbar_format_sync)
            editor.cursorPositionChanged.connect(self._schedule_toolbar_format_sync)
            editor.content_modified.connect(self._on_detached_editor_modified)

    def _on_detached_editor_modified(self, scratchpad_id: int) -> None:
        ed = self.get_active_editor()
        if ed is not None and ed.scratchpad_id == scratchpad_id:
            self._schedule_similar_tickets_refresh()

    def _on_detached_editor_focused(self, scratchpad_id: int) -> None:
        for slot, tw in ((DETACHED_SPLIT, self.secondary_tab_widget), (DETACHED_LEFT, self.tab_widget)):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None and ed.scratchpad_id == scratchpad_id:
                    self._on_pane_activated(slot)
                    return

    def _get_split_diff_editors(self) -> tuple[Optional[TechPadEditor], Optional[TechPadEditor]]:
        if not self.is_split_open:
            return (None, None)
        return (self.secondary_tab_widget.get_current_editor(), self.tab_widget.get_current_editor())

    def _on_split_diff_active_changed(self, active: bool) -> None:
        if hasattr(self, "btn_compare_split"):
            self.btn_compare_split.blockSignals(True)
            self.btn_compare_split.setChecked(bool(active))
            self.btn_compare_split.blockSignals(False)

    def toggle_split_diff(self) -> bool:
        """Toggles Split-View Diff (Compare) mode across Detached Split (left) and Detached Left (right)."""
        if not getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig()).split_diff_enabled:
            if hasattr(self, "btn_compare_split"):
                self.btn_compare_split.setChecked(False)
            return False
        if self.is_m365_workspace or self.is_history_search_page or self.is_company_directory_page:
            return False
        if not self.is_split_open and not self.split_diff_controller.is_active:
            self.status_bar.showMessage("Open Split View (◫) with 2 tickets to compare.", 3000)
            if hasattr(self, "btn_compare_split"):
                self.btn_compare_split.setChecked(False)
            return False
        return self.split_diff_controller.toggle()

    def _open_column_editor(self) -> bool:
        if not getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig()).column_editor_enabled:
            return False
        if self.is_m365_workspace or self.is_history_search_page or self.is_company_directory_page:
            return False
        ed = self.get_active_editor()
        return ed.open_column_editor_dialog() if ed is not None else False

    def create_extracted_ticket_tab(self, title_hint: str, extracted_text: str) -> Optional[TechPadEditor]:
        """Creates a new ticket tab with extracted matching lines inside DetachedTicketWindow."""
        creator = self._action_handlers.get("create_extracted_tab")
        if callable(creator):
            ticket = creator(title_hint, extracted_text)
        elif self.scratchpad_service is not None:
            ticket = self.scratchpad_service.create_ticket(
                ticket_number="INC-EXT",
                title=(title_hint or "Extracted Lines")[:80],
            )
        else:
            return None
        editor = TechPadEditor(ticket["id"], self.image_service, self)
        if hasattr(self, "_visual_effects_config"):
            editor.apply_visual_effects(self._visual_effects_config)
        editor.apply_notepadpp_features_config(
            getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
        )
        editor.apply_spellcheck_config(
            getattr(self, "_spellcheck_config", SpellCheckConfig())
        )
        editor.setPlainText(extracted_text or "")
        self.add_detached_editor(ticket, editor)
        self.save_requested.emit(ticket["id"])
        return editor

    def _hide_all_autocomplete_popups(self) -> None:
        """Hides any open auto-completion popups across all editors in DetachedTicketWindow."""
        for ed in self.findChildren(TechPadEditor):
            ed.hide_autocomplete_popup()

    def get_notepadpp_features_config(self) -> NotepadPPFeaturesConfig:
        return self._notepadpp_features_config

    def apply_notepadpp_features_config(self, config: NotepadPPFeaturesConfig) -> None:
        """Applies all 10 Notepad++ feature toggles live across DetachedTicketWindow."""
        sanitized = sanitize_notepadpp_features_config(config)
        self._notepadpp_features_config = sanitized
        self._editor_power_ops_config = EditorPowerOpsConfig(
            show_line_numbers=sanitized.show_line_numbers,
            smart_highlight_enabled=sanitized.smart_highlight_enabled,
            auto_wrap_pairs_enabled=sanitized.auto_wrap_pairs_enabled,
        )
        self._autocomplete_config = _dc_replace(
            self._autocomplete_config,
            enabled=sanitized.autocomplete_enabled,
        )
        for ed in self.findChildren(TechPadEditor):
            ed.apply_notepadpp_features_config(sanitized)
        if not sanitized.split_diff_enabled:
            if hasattr(self, "split_diff_controller") and self.split_diff_controller.is_active:
                self.split_diff_controller.deactivate()
            if hasattr(self, "btn_compare_split"):
                self.btn_compare_split.blockSignals(True)
                self.btn_compare_split.setChecked(False)
                self.btn_compare_split.blockSignals(False)
            if hasattr(self, "toolbar"):
                self.toolbar.set_compare_split_visible(False)
        self._update_module_status_bar_buttons()

    def get_editor_power_ops_config(self) -> EditorPowerOpsConfig:
        return self._editor_power_ops_config

    def apply_editor_power_ops_config(self, config: EditorPowerOpsConfig) -> None:
        """Applies updated EditorPowerOpsConfig live to every editor in DetachedTicketWindow."""
        sanitized = sanitize_editor_power_ops_config(config)
        self._editor_power_ops_config = sanitized
        if hasattr(self, "_notepadpp_features_config"):
            self._notepadpp_features_config = _dc_replace(
                self._notepadpp_features_config,
                show_line_numbers=sanitized.show_line_numbers,
                smart_highlight_enabled=sanitized.smart_highlight_enabled,
                auto_wrap_pairs_enabled=sanitized.auto_wrap_pairs_enabled,
            )
        for ed in self.findChildren(TechPadEditor):
            ed.apply_editor_power_ops_config(sanitized)

    def get_autocomplete_config(self) -> AutocompleteConfig:
        return self._autocomplete_config

    def apply_autocomplete_config(self, config: AutocompleteConfig) -> None:
        """Applies updated AutocompleteConfig live to every editor in DetachedTicketWindow."""
        sanitized = sanitize_autocomplete_config(config)
        self._autocomplete_config = sanitized
        if hasattr(self, "_notepadpp_features_config"):
            self._notepadpp_features_config = _dc_replace(
                self._notepadpp_features_config,
                autocomplete_enabled=sanitized.enabled,
            )
        for ed in self.findChildren(TechPadEditor):
            ed.apply_autocomplete_config(sanitized)

    def _get_completion_context_for_editor(self, editor: TechPadEditor) -> tuple[list[str], list[str]]:
        """Standalone context fallback returning (open_tab_words, company_words) with zero SQL."""
        open_tab_words: list[str] = []
        seen_ids: set[int] = {editor.scratchpad_id}
        for tw in (self.tab_widget, self.secondary_tab_widget):
            for i in range(tw.count()):
                other = tw.get_editor_at(i)
                if other is None or other is editor or other.scratchpad_id in seen_ids:
                    continue
                seen_ids.add(other.scratchpad_id)
                open_tab_words.extend(other.get_cached_ticket_words())

        company_words: list[str] = []
        if self.scratchpad_service is not None:
            ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id)
            client_name = str((ticket or {}).get("client_name") or "").strip()
            if client_name:
                company_words.append(client_name)
                company_words.extend(tokenize_document_words(client_name, min_len=2))
                if self.company_service is not None:
                    company = self.company_service.get_company_by_name(client_name)
                    if isinstance(company, dict):
                        for field in (
                            "display_name",
                            "shortcode",
                            "primary_domain",
                            "onmicrosoft_domain",
                            "contact_name",
                            "contact_email",
                        ):
                            val = str(company.get(field) or "").strip()
                            if val:
                                company_words.append(val)
                        notes = str(company.get("notes") or "")
                        if notes:
                            company_words.extend(tokenize_document_words(notes, min_len=3))
        return (open_tab_words, company_words)

    def _on_add_custom_dictionary_term(self, term: str) -> None:
        handler = self._action_handlers.get("add_custom_dictionary")
        if callable(handler):
            handler(term)
            return
        if self.settings_service is not None:
            updated_cfg, status = self.settings_service.add_custom_dictionary_term(term)
            if status == "added":
                self.apply_autocomplete_config(updated_cfg)
                self.status_bar.showMessage(f'Added "{term}" to Custom Dictionary', 3500)

    def get_spellcheck_config(self) -> SpellCheckConfig:
        return getattr(self, "_spellcheck_config", SpellCheckConfig())

    def apply_spellcheck_config(self, config: SpellCheckConfig) -> None:
        """Applies updated SpellCheckConfig live to every editor in DetachedTicketWindow."""
        sanitized = sanitize_spellcheck_config(config)
        self._spellcheck_config = sanitized
        for ed in self.findChildren(TechPadEditor):
            ed.apply_spellcheck_config(sanitized)

    def refresh_all_editors_spellcheck(self, *, invalidate_company_cache: bool = False) -> None:
        """Re-evaluates visible spell-check underlines across DetachedTicketWindow."""
        for ed in self.findChildren(TechPadEditor):
            if invalidate_company_cache:
                ed.refresh_spellcheck_company_context()
            elif ed.get_spellcheck_config().enabled:
                ed.run_spellcheck_now()

    def _extract_spellcheck_company_words(self, scratchpad_id: int) -> list[str]:
        """Collects linked company & contact names for spell-check whitelisting without SQL."""
        if self.scratchpad_service is None or not scratchpad_id:
            return []
        ticket = self.scratchpad_service.get_ticket(scratchpad_id)
        if not ticket:
            return []
        client_name = str(ticket.get("client_name") or "").strip()
        company = None
        company_contacts = ()
        if self.company_service is not None and client_name:
            company = self.company_service.get_company_by_name(client_name)
            if isinstance(company, dict) and company.get("company_id"):
                try:
                    company_contacts = self.company_service.list_company_contacts(
                        str(company["company_id"])
                    )
                except Exception:
                    company_contacts = ()
        bundle = None
        if hasattr(self.scratchpad_service, "get_ticket_contacts_bundle"):
            try:
                bundle = self.scratchpad_service.get_ticket_contacts_bundle(scratchpad_id)
            except Exception:
                bundle = None
        return collect_company_contact_terms(
            ticket=ticket,
            company=company,
            company_contacts=company_contacts,
            contacts_bundle=bundle,
        )

    def _on_spellcheck_word_ignored(self, word: str) -> None:
        handler = self._action_handlers.get("spellcheck_word_ignored")
        if callable(handler):
            handler(word)
            return
        self.refresh_all_editors_spellcheck(invalidate_company_cache=False)
        self.status_bar.showMessage(f'Ignored "{word}" for this session', 3000)

    def _wire_editor_autocomplete(self, editor: TechPadEditor) -> None:
        editor.apply_autocomplete_config(self._autocomplete_config)
        editor.apply_editor_power_ops_config(self._editor_power_ops_config)
        editor.apply_notepadpp_features_config(
            getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
        )
        if getattr(editor, "_completion_context_provider", None) is None:
            editor.set_completion_context_provider(
                lambda ed=editor: self._get_completion_context_for_editor(ed)
            )
        if getattr(editor, "_spellcheck_company_provider", None) is None:
            editor.set_spellcheck_company_provider(
                lambda ed=editor: self._extract_spellcheck_company_words(ed.scratchpad_id)
            )
        editor.apply_spellcheck_config(getattr(self, "_spellcheck_config", SpellCheckConfig()))
        if not editor.property("_ac_dict_wired"):
            editor.setProperty("_ac_dict_wired", True)
            editor.add_custom_dictionary_requested.connect(self._on_add_custom_dictionary_term)
        if not editor.property("_sc_ignore_wired"):
            editor.setProperty("_sc_ignore_wired", True)
            editor.spellcheck_word_ignored.connect(self._on_spellcheck_word_ignored)

    def _on_pane_activated(self, pane_slot: str) -> None:
        self._hide_all_autocomplete_popups()
        if pane_slot == DETACHED_SPLIT and self.secondary_tab_widget.count() == 0:
            pane_slot = DETACHED_LEFT
        self._active_pane = pane_slot
        ed = self.get_active_editor()
        new_id = ed.scratchpad_id if ed is not None else None
        if self.tts_coordinator is not None:
            if pane_slot == DETACHED_SPLIT:
                prev_id = self._last_detached_split_tab_id
                if prev_id is not None and prev_id != new_id:
                    self.tts_coordinator.on_tab_deactivated(prev_id)
                self._last_detached_split_tab_id = new_id
            else:
                prev_id = self._last_detached_left_tab_id
                if prev_id is not None and prev_id != new_id:
                    self.tts_coordinator.on_tab_deactivated(prev_id)
                self._last_detached_left_tab_id = new_id
        if self.is_history_search_page or self.is_company_directory_page:
            self._sync_open_page_active_ticket()
        else:
            self.toolbar.set_active_editor(ed)
        self.update_header_for_current()
        if ed is not None:
            ed.sync_document_width()
            self._sync_stopwatch_to_editor(ed)
            if not (self.is_history_search_page or self.is_company_directory_page):
                self.toolbar.update_format_states(ed.currentCharFormat())
            if self.tts_coordinator is not None:
                self.tts_coordinator.on_tab_activated(ed.scratchpad_id, ed)
            self.active_ticket_changed.emit(ed.scratchpad_id)
            self._schedule_similar_tickets_refresh()
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.on_panes_changed()

    def add_detached_editor(self, ticket: dict, editor: TechPadEditor) -> int:
        """Transfers an existing live TechPadEditor tab into Detached Left (right pane)."""
        self._hide_all_autocomplete_popups()
        if self.tts_coordinator is not None:
            editor.set_tts_coordinator(self.tts_coordinator)
        self._wire_editor_autocomplete(editor)
        idx = self.tab_widget.add_ticket_tab(
            ticket,
            editor,
            is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        self._wire_editor_focus_pane(editor, DETACHED_LEFT)
        self.tab_widget.setCurrentIndex(idx)
        self._active_pane = DETACHED_LEFT
        self._last_detached_left_tab_id = editor.scratchpad_id
        editor.sync_document_width()
        editor.setFocus()
        self.toolbar.set_active_editor(editor)
        self._sync_stopwatch_to_editor(editor, ticket=ticket)
        self.update_header_for_current()
        self._sync_open_page_active_ticket()
        if self.tts_coordinator is not None:
            self.tts_coordinator.on_tab_activated(editor.scratchpad_id, editor)
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.on_panes_changed()
        return idx

    def add_detached_split_editor(self, ticket: dict, editor: TechPadEditor) -> int:
        """Transfers an existing live TechPadEditor tab into Detached Split (left pane) and shows it."""
        self._hide_all_autocomplete_popups()
        if self.tts_coordinator is not None:
            editor.set_tts_coordinator(self.tts_coordinator)
        self._wire_editor_autocomplete(editor)
        idx = self.secondary_tab_widget.add_ticket_tab(
            ticket,
            editor,
            is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        self._wire_editor_focus_pane(editor, DETACHED_SPLIT)
        self.secondary_tab_widget.setCurrentIndex(idx)
        self.left_pane_stack.setCurrentWidget(self.secondary_tab_widget)
        self.left_pane_stack.show()
        total_w = max(660, self.workspace_splitter.width() or self.width())
        self.workspace_splitter.setSizes([total_w // 2, total_w - (total_w // 2)])
        self._active_pane = DETACHED_SPLIT
        self._last_detached_split_tab_id = editor.scratchpad_id
        editor.sync_document_width()
        editor.setFocus()
        self.toolbar.set_active_editor(editor)
        self._sync_stopwatch_to_editor(editor, ticket=ticket)
        self.update_header_for_current()
        self._sync_open_page_active_ticket()
        if self.tts_coordinator is not None:
            self.tts_coordinator.on_tab_activated(editor.scratchpad_id, editor)
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.on_panes_changed()
        return idx

    def take_editor(self, scratchpad_id: int) -> Optional[TechPadEditor]:
        """Removes the tab for scratchpad_id from either detached pane without deleting the widget."""
        self._hide_all_autocomplete_popups()
        self.flush_stopwatch_for(scratchpad_id)
        for slot, tw in ((DETACHED_LEFT, self.tab_widget), (DETACHED_SPLIT, self.secondary_tab_widget)):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None and ed.scratchpad_id == scratchpad_id:
                    tw.removeTab(i)
                    if slot == DETACHED_SPLIT and self.secondary_tab_widget.count() == 0:
                        self.left_pane_stack.hide()
                        self._active_pane = DETACHED_LEFT
                    self._sync_all_editor_widths()
                    rem = self.get_active_editor()
                    self.toolbar.set_active_editor(rem)
                    self._sync_stopwatch_to_editor(rem)
                    self.update_header_for_current()
                    self._sync_open_page_active_ticket()
                    if getattr(self, "split_diff_controller", None) is not None:
                        self.split_diff_controller.on_panes_changed()
                    return ed
        return None

    def get_active_editor(self) -> Optional[TechPadEditor]:
        if self._active_pane == DETACHED_SPLIT and self.is_split_open:
            sec = self.secondary_tab_widget.get_current_editor()
            if sec is not None:
                return sec
        return self.tab_widget.get_current_editor() or self.secondary_tab_widget.get_current_editor()

    def get_detached_left_ids(self) -> list[int]:
        return [
            ed.scratchpad_id
            for i in range(self.tab_widget.count())
            if (ed := self.tab_widget.get_editor_at(i)) is not None
        ]

    def get_detached_split_ids(self) -> list[int]:
        return [
            ed.scratchpad_id
            for i in range(self.secondary_tab_widget.count())
            if (ed := self.secondary_tab_widget.get_editor_at(i)) is not None
        ]

    def get_detached_ids(self) -> list[int]:
        """Returns scratchpad IDs currently held across Detached Left and Detached Split."""
        return self.get_detached_left_ids() + self.get_detached_split_ids()

    def update_header_for_current(self) -> None:
        """Synchronizes window title, title bar, split button, telemetry, and Active Ticket status readout."""
        self._sync_split_button_state()
        ed = self.get_active_editor()
        if ed is None:
            self.setWindowTitle(f"{APP_NAME} [Detached]")
            self.title_bar.set_title(f"📝 {APP_NAME} — Detached")
            self.lbl_active_info.setText("")
            update_vip_badge_pill(getattr(self, "lbl_vip_badge", None), False)
            self.lbl_telemetry.setText("📝 0w • 1L")
            self.btn_related_history.setVisible(False)
            return

        target_tw = (
            self.secondary_tab_widget
            if (self._active_pane == DETACHED_SPLIT and self.is_split_open)
            else self.tab_widget
        )
        idx = target_tw.currentIndex()
        is_vip = self._is_ticket_vip(ed.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(ed.scratchpad_id) if self.scratchpad_service is not None else None
        if idx >= 0 and ticket is not None:
            elapsed = (
                self.toolbar.stopwatch.elapsed_seconds
                if self.toolbar.stopwatch.current_scratchpad_id == ed.scratchpad_id
                else (ticket.get("elapsed_seconds", 0) or 0)
            )
            target_tw.update_tab_title(
                index=idx,
                ticket_number=ticket.get("ticket_number", ""),
                client_name=ticket.get("client_name", ""),
                title=ticket.get("title", ""),
                elapsed_seconds=elapsed,
                is_vip_requester=is_vip,
                contact_lines=self._get_ticket_contact_tooltip_lines(ed.scratchpad_id),
            )
        tab_title = target_tw.tabText(idx) if idx >= 0 else "Ticket"
        self.setWindowTitle(f"{APP_NAME} [Detached] — {tab_title}")
        self.title_bar.set_title(f"📝 {APP_NAME} — Detached ({tab_title})")

        self.lbl_active_info.setText(format_active_ticket_text(ticket))
        update_vip_badge_pill(getattr(self, "lbl_vip_badge", None), is_vip)
        self.update_telemetry(ed)
        self._update_related_history_pill(ed)

    update_active_ticket_ui = update_header_for_current

    def set_save_status(self, text: str, is_saved: bool = True) -> None:
        """Updates the detached status bar's save state pill."""
        apply_save_status_pill_style(self.lbl_save_status, text, is_saved=is_saved, pulse=True)

    def _build_directory_snapshot(self) -> dict[str, list[TicketLocationEntry]]:
        if self._directory_provider is not None:
            return self._directory_provider()
        return {
            MAIN_LEFT: [],
            MAIN_SPLIT: [],
            DETACHED_LEFT: [],
            DETACHED_SPLIT: [],
            UNASSIGNED: [],
        }

    def open_split_picker(self) -> InlineTicketPickerPanel:
        """Opens the inline left-pane ticket picker inside DetachedTicketWindow."""
        if self.is_m365_workspace or self.is_history_search_page:
            self.show_notes_workspace()
        if self._is_mini_hud:
            self._disable_mini_hud()
        self.ticket_picker_panel.set_directory(self._build_directory_snapshot())
        self.left_pane_stack.setCurrentWidget(self.ticket_picker_panel)
        self.left_pane_stack.show()
        total_w = max(660, self.workspace_splitter.width() or self.width())
        left_w = max(260, int(total_w * 0.42))
        self.workspace_splitter.setSizes([left_w, max(300, total_w - left_w)])
        self._sync_all_editor_widths()
        self._sync_split_button_state()
        self.ticket_picker_panel.search_input.setFocus()
        return self.ticket_picker_panel

    def close_split_picker(self) -> None:
        """Collapses the inline picker back to single-pane mode (or existing split tabs)."""
        if self.secondary_tab_widget.count() > 0:
            self.left_pane_stack.setCurrentWidget(self.secondary_tab_widget)
            self.left_pane_stack.show()
        else:
            self.left_pane_stack.hide()
        self._sync_all_editor_widths()
        self._sync_split_button_state()
        active_ed = self.get_active_editor()
        if active_ed is not None:
            active_ed.setFocus()

    def toggle_split_view(self) -> None:
        """Toggles inline left-pane split picker or docks/closes open detached split pane."""
        if self.is_picker_open:
            self.close_split_picker()
        elif self.is_split_open:
            self.close_detached_split_requested.emit()
        else:
            self.open_split_picker()

    def _on_picker_ticket_selected(self, scratchpad_id: int) -> None:
        self.move_ticket_to_detached_split_requested.emit(scratchpad_id)

    def shutdown_embedded_workspaces(self) -> None:
        """Cancels M365 workers, releases shared lock, stops History indexer, and restores Notes view."""
        if self.m365_workspace is not None:
            self.m365_workspace.shutdown()
        if self.history_search_page is not None:
            self.history_search_page.stop_background_indexing()
        if self.main_stack.currentWidget() is not self.workspace_splitter:
            self.show_notes_workspace()

    def sync_ticket_tag_badges(
        self,
        scratchpad_id: int,
        *,
        labels: Optional[list[str]] = None,
    ) -> list[str]:
        """Refreshes saved taxonomy tag labels on detached tab tooltips & active ticket readout."""
        resolved: list[str]
        if labels is not None:
            resolved = [str(lbl).strip() for lbl in labels if str(lbl).strip()]
        elif self.scratchpad_service is not None:
            try:
                rows = self.scratchpad_service.get_ticket_taxonomy(scratchpad_id)
                resolved = [str(r.get("label", "")).strip() for r in rows if r.get("label")]
            except Exception:
                resolved = []
        else:
            resolved = []

        for tw in (self.tab_widget, self.secondary_tab_widget):
            tw.set_tab_tag_labels(scratchpad_id, resolved)

        active_ed = self.get_active_editor()
        if active_ed is not None and active_ed.scratchpad_id == scratchpad_id and hasattr(self, "lbl_active_info"):
            self.lbl_active_info.setToolTip(f"Tags: {' · '.join(resolved)}" if resolved else "")
        return resolved

    def reload_guideit_bridge_views(self) -> None:
        """Reload GuideIT taxonomy & History filters inside DetachedTicketWindow."""
        if self.guideit_bridge_service is not None:
            self.guideit_bridge_service.load_taxonomy(use_cache=False)
        if self.history_search_page is not None:
            self.history_search_page._reload_taxonomy_filters()
            self.history_search_page._run_fresh_search()
        if self.history_drawer is not None:
            self.history_drawer.reload_tag_filter()
            self.history_drawer.refresh_list()

    def _open_in_guideit(
        self,
        *,
        target_editor: Optional[TechPadEditor] = None,
        domain_id: Optional[str] = None,
        search_query: Optional[str] = None,
    ) -> tuple[bool, str]:
        """Launch GuideIT Master from DetachedTicketWindow (delegates to Main handler when wired)."""
        ed = target_editor or self.get_active_editor()
        handler = self._action_handlers.get("open_in_guideit")
        if callable(handler):
            return handler(ed, domain_id, search_query)
        resolved_dom = domain_id
        resolved_search = search_query
        if resolved_dom is None and ed is not None and self.scratchpad_service is not None:
            ticket = self.scratchpad_service.get_ticket(ed.scratchpad_id) or {}
            title = str(ticket.get("title", "") or "")
            resolved_dom, resolved_search = resolve_guideit_launch_hint([], [], fallback_query=title)
        ok, msg = self.guideit_bridge_service.open_in_guideit(
            domain_id=resolved_dom,
            search_query=resolved_search,
        )
        if getattr(self, "status_bar", None) is not None:
            self.status_bar.showMessage(msg, 4500)
        return ok, msg

    def _move_tab_between_detached_panes(self, source_tw: TechPadTabWidget, index: int) -> bool:
        """Delegates moving a tab between Detached Left and Detached Split to the placement owner."""
        editor = source_tw.get_editor_at(index)
        if editor is None:
            return False
        target_slot = DETACHED_LEFT if source_tw is self.secondary_tab_widget else DETACHED_SPLIT
        if target_slot == DETACHED_SPLIT and self.tab_widget.count() <= 1:
            self.open_split_picker()
            return False
        handler = self._action_handlers.get("move_detached_pane")
        if callable(handler):
            return bool(handler(editor.scratchpad_id, target_slot))
        return False

    def _on_detached_tab_context_menu(self, tab_widget: TechPadTabWidget, index: int, global_pos) -> None:
        """Right-click tab menu with 1:1 Duplicate, Split, GuideIT & Archive parity (tab X still docks back)."""
        if index < 0:
            return
        editor = tab_widget.get_editor_at(index)
        if editor is None:
            return
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if self.scratchpad_service else None
        t_num = str((ticket or {}).get("ticket_number", "") or "")
        pane_slot = DETACHED_SPLIT if tab_widget is self.secondary_tab_widget else DETACHED_LEFT
        menu = IridescentGlassMenu(parent=self, animated=is_global_glass_menu_enabled())
        act_rename = menu.addAction(f"✏️ Rename Ticket #{t_num}...")
        act_rename.triggered.connect(lambda: self._edit_tab_metadata(tab_widget, index))
        act_duplicate = menu.addAction("📋 Duplicate Ticket Note")
        act_duplicate.triggered.connect(
            lambda checked=False, e=editor, slot=pane_slot: self._invoke_action("duplicate_tab", e, slot)
        )
        act_copy_rich = menu.addAction("📋 Copy Formatted Note (Rich Text & Images)")
        act_copy_rich.triggered.connect(lambda: self._invoke_action("copy_formatted", editor))
        act_copy_clean = menu.addAction("📤 Copy Clean Note for Ticket Tool")
        act_copy_clean.triggered.connect(lambda: self._invoke_action("export_note", editor))
        menu.addSeparator()
        if tab_widget is self.secondary_tab_widget:
            act_split = menu.addAction("◫ Move to Right Pane")
            act_split.triggered.connect(
                lambda checked=False, tw=tab_widget, idx=index: self._move_tab_between_detached_panes(tw, idx)
            )
        elif self.tab_widget.count() > 1:
            act_split = menu.addAction("◫ Move to Split Pane (Left)")
            act_split.triggered.connect(
                lambda checked=False, tw=tab_widget, idx=index: self._move_tab_between_detached_panes(tw, idx)
            )
        else:
            act_split = menu.addAction("◫ Open in Split Sidebar (Alt+Z)")
            act_split.triggered.connect(self.open_split_picker)
        act_guideit = menu.addAction("📖 Open in GuideIT")
        act_guideit.triggered.connect(lambda checked=False, e=editor: self._open_in_guideit(target_editor=e))
        menu.addSeparator()
        act_dock = menu.addAction("↩ Dock Back to Main T-Notes")
        act_dock.triggered.connect(lambda checked=False, sid=editor.scratchpad_id: self.dock_ticket_requested.emit(sid))
        act_archive = menu.addAction("📦 Archive to History")
        act_archive.triggered.connect(lambda checked=False, tw=tab_widget, idx=index: self._archive_tab(tw, idx))
        try:
            menu.exec(global_pos)
        finally:
            menu.deleteLater()

    def archive_active_ticket(self, *, prompt_taxonomy: bool = True) -> bool:
        """Explicitly archive the active detached ticket via the shared Categorize & Tag dialog."""
        ed = self.get_active_editor()
        if ed is None:
            return False
        for tw in (self.tab_widget, self.secondary_tab_widget):
            idx = tw.indexOf(ed)
            if idx >= 0:
                return self._archive_tab(tw, idx, prompt_taxonomy=prompt_taxonomy)
        return False

    def _archive_tab(
        self,
        tab_widget: TechPadTabWidget,
        index: int,
        *,
        prompt_taxonomy: bool = True,
    ) -> bool:
        """Archive a detached tab via ArchiveTaxonomyDialog and persist through Main/ScratchpadService."""
        from PySide6.QtWidgets import QDialog

        editor = tab_widget.get_editor_at(index)
        if editor is None:
            return False
        sid = editor.scratchpad_id
        ticket = (self.scratchpad_service.get_ticket(sid) or {}) if self.scratchpad_service else {}
        conn = self._get_history_conn() if callable(self._get_history_conn) else None
        extra_nodes: list[dict[str, object]] = []
        assignments: list[dict[str, object]] = []

        if prompt_taxonomy:
            saved_tax = []
            if self.scratchpad_service is not None:
                try:
                    saved_tax = list(self.scratchpad_service.get_ticket_taxonomy(sid))
                except Exception:
                    saved_tax = []
            dlg = ArchiveTaxonomyDialog(
                ticket_id=sid,
                ticket_number=str(ticket.get("ticket_number", "") or ""),
                client_name=str(ticket.get("client_name", "") or ""),
                title=str(ticket.get("title", "") or ""),
                body_text=editor.toPlainText(),
                conn=conn,
                scratchpad_service=self.scratchpad_service,
                guideit_bridge_service=self.guideit_bridge_service,
                saved_tags=saved_tax,
                parent=self,
            )
            self._last_archive_taxonomy_dialog = dlg
            result = dlg.exec()
            if result != QDialog.DialogCode.Accepted or dlg.outcome == ArchiveTaxonomyDialog.OUTCOME_CANCEL:
                return False
            if dlg.outcome != ArchiveTaxonomyDialog.OUTCOME_ARCHIVE_WITHOUT_TAGS:
                assignments = dlg.selected_assignments()
                extra_nodes = dlg.extra_selector_nodes()

        handler = self._action_handlers.get("archive_detached_ticket")
        if callable(handler):
            if not handler(sid, assignments, extra_nodes):
                return False
        elif self.scratchpad_service is not None:
            pending_edits = dict(getattr(editor, "in_memory_image_edits", {}) or {})
            self.scratchpad_service.save_content(
                sid,
                editor.toHtml(),
                editor.in_memory_images,
                in_memory_image_edits=pending_edits or None,
            )
            if hasattr(editor, "in_memory_image_edits"):
                editor.in_memory_image_edits.clear()
            self.scratchpad_service.archive_ticket(sid)
            self.scratchpad_service.persist_ticket_taxonomy(
                sid,
                assignments,
                replace_existing=True,
                extra_nodes=extra_nodes or None,
            )
        else:
            return False

        self.flush_stopwatch_for(sid)
        self.take_editor(sid)
        if self.history_drawer is not None:
            self.history_drawer.refresh_list()
        if self.history_search_page is not None:
            self.history_search_page._reload_clients()
            self.history_search_page._run_fresh_search()
        if not self.get_detached_ids():
            self.hide()
        else:
            self.update_header_for_current()
        if getattr(self, "status_bar", None) is not None:
            self.status_bar.showMessage("✓ Ticket archived to History Drawer", 3000)
        return True

    def _on_left_tab_close_requested(self, index: int) -> None:
        ed = self.tab_widget.get_editor_at(index)
        if ed is not None:
            self.dock_ticket_requested.emit(ed.scratchpad_id)

    def _on_split_tab_close_requested(self, index: int) -> None:
        ed = self.secondary_tab_widget.get_editor_at(index)
        if ed is not None:
            self.dock_ticket_requested.emit(ed.scratchpad_id)

    def _request_dock_current(self) -> None:
        ed = self.get_active_editor()
        if ed is not None:
            self.dock_ticket_requested.emit(ed.scratchpad_id)

    def _request_save_current(self) -> None:
        ed = self.get_active_editor()
        if ed is not None:
            self.save_requested.emit(ed.scratchpad_id)

    def paintEvent(self, event: Any) -> None:
        super().paintEvent(event)
        if hasattr(self, "glass_backdrop") and self.glass_backdrop is not None:
            painter = QPainter(self)
            self.glass_backdrop.paint_backdrop(painter, self.rect())
            painter.end()

    def get_visual_effects_config(self) -> VisualEffectsConfig:
        """Returns the active VisualEffectsConfig for DetachedTicketWindow."""
        return getattr(self, "_visual_effects_config", get_global_visual_effects_config())

    def apply_theme_and_effects(self, config: VisualEffectsConfig) -> None:
        """Applies theme stylesheet and VisualEffectsConfig live across all DetachedTicketWindow widgets."""
        if getattr(self, "_applying_theme_and_effects", False):
            return
        self._applying_theme_and_effects = True
        try:
            from src.core.theme_tokens import get_theme_tokens
            from src.ui.components.window_chrome import apply_status_bar_pills_theme
            from src.ui.styles.theme_qss import build_app_stylesheet, build_inline_picker_stylesheet

            sanitized = sanitize_visual_effects_config(config)
            theme_changed = getattr(self, "_applied_theme_mode", None) != sanitized.theme_mode

            self._visual_effects_config = sanitized
            self._theme_mode = sanitized.theme_mode
            self._kaomoji_color_mode = sanitized.kaomoji_color_mode

            if getattr(self, "_applied_qss_theme", None) != sanitized.theme_mode or not self.styleSheet():
                self.setStyleSheet(build_app_stylesheet(sanitized.theme_mode))
                self._applied_qss_theme = sanitized.theme_mode

            apply_visual_effects_to_window(self, sanitized, apply_theme=theme_changed)

            if theme_changed:
                t = get_theme_tokens(sanitized.theme_mode)
                if all(
                    hasattr(self, attr)
                    for attr in ("lbl_save_status", "lbl_telemetry", "btn_related_history", "lbl_active_info")
                ):
                    apply_status_bar_pills_theme(
                        self.lbl_save_status,
                        self.lbl_telemetry,
                        self.btn_related_history,
                        self.lbl_active_info,
                        sanitized.theme_mode,
                    )
                if hasattr(self, "lbl_notice_banner"):
                    self.lbl_notice_banner.setStyleSheet(
                        f"background-color: {t.info_bg}; color: {t.info_text}; "
                        f"border-bottom: 1px solid {t.info_border}; padding: 4px 10px; font-weight: 600;"
                    )
                if hasattr(self, "ticket_picker_panel") and self.ticket_picker_panel is not None:
                    self.ticket_picker_panel.setStyleSheet(build_inline_picker_stylesheet(sanitized.theme_mode))
                if hasattr(self, "split_diff_bar") and self.split_diff_bar is not None:
                    self.split_diff_bar.apply_theme(sanitized.theme_mode)

            self._applied_theme_mode = sanitized.theme_mode
        finally:
            self._applying_theme_and_effects = False

    def apply_visual_effects(self, config: VisualEffectsConfig) -> None:
        """Applies granular VisualEffectsConfig live across all DetachedTicketWindow widgets."""
        self.apply_theme_and_effects(config)

    def apply_iridescent_fx_setting(self, enabled: bool) -> None:
        """Applies iridescent caret, sparks & scrollbar preference across DetachedTicketWindow."""
        flag = bool(enabled)
        curr_cfg = getattr(self, "_visual_effects_config", get_global_visual_effects_config())
        self.apply_visual_effects(
            _dc_replace(
                curr_cfg,
                iridescent_caret_enabled=flag,
                typing_sparks_enabled=flag,
                iridescent_scrollbars_enabled=flag,
            )
        )

    def apply_glass_context_menu_setting(self, enabled: bool) -> None:
        """Applies animated translucent glass context menu preference to DetachedTicketWindow."""
        self._glass_context_menu_enabled = bool(enabled)
        set_global_glass_menu_enabled(self._glass_context_menu_enabled)
        apply_glass_popups_to_window(self)

    def get_kaomoji_color_mode(self) -> str:
        """Returns the current Kaomoji color mode ('semantic' or 'gradient') for DetachedTicketWindow."""
        return normalize_kaomoji_color_mode(getattr(self, "_kaomoji_color_mode", KAOMOJI_COLOR_MODE_SEMANTIC))

    def apply_kaomoji_color_mode_setting(self, mode: str) -> None:
        """Applies Kaomoji line color mode preference to DetachedTicketWindow."""
        self._kaomoji_color_mode = normalize_kaomoji_color_mode(mode)

    def _resume_visible_gutter_animations(self) -> None:
        for editor in self.findChildren(TechPadEditor):
            if editor.isVisible() and getattr(editor, "_line_number_gutter", None) is not None:
                editor._line_number_gutter.resume_animation()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            if hasattr(self, "title_bar"):
                self.title_bar.sync_window_state(self.isMaximized())
            if self.isMinimized():
                stop_iridescent_fx_in_window(self)
            else:
                self._resume_visible_gutter_animations()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._resume_visible_gutter_animations()

    def hideEvent(self, event: Any) -> None:
        stop_iridescent_fx_in_window(self)
        super().hideEvent(event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toolbar"):
            self.toolbar.check_responsive_mode(self.width())

    def cleanup_event_filters(self) -> None:
        """Removes application-level resize filter when DetachedTicketWindow is torn down."""
        if app := QApplication.instance():
            app.removeEventFilter(self._resize_filter)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Closing the detached window flushes stopwatch/M365/History and docks every ticket back."""
        if (qt_dlg := getattr(self, "_quick_tools_dialog", None)) is not None:
            self._quick_tools_dialog = None
            try:
                qt_dlg.close()
                qt_dlg.deleteLater()
            except RuntimeError:
                pass
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        self._hide_all_autocomplete_popups()
        if self.tts_coordinator is not None:
            self.tts_coordinator.pause_for_window(self)
        stop_iridescent_fx_in_window(self)
        self.toolbar.stopwatch.save_current_state()
        self.toolbar.stopwatch.pause_timer()
        self.shutdown_embedded_workspaces()
        if self.get_detached_ids():
            self.dock_all_requested.emit()
        self.hide()
        event.accept()
