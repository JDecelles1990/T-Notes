"""Single-process secondary top-level window for detached T-Notes tickets."""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QCloseEvent, QColor, QFont, QGuiApplication, QKeySequence, QPainter, QScreen, QShortcut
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

from src.core.constants import APP_NAME
from src.core.editor_performance import compute_telemetry_debounce_ms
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
from src.ui.components.company_directory_page import CompanyDirectoryPage
from src.ui.components.custom_title_bar import CustomTitleBar
from src.ui.components.editor import TechPadEditor
from src.ui.components.glass_backdrop import install_glass_backdrop
from src.ui.components.glow_effect import (
    AuroraAccentBar,
    apply_glow_to_buttons,
    apply_glow_to_inputs,
)
from src.ui.components.history_drawer import HistoryDrawer
from src.ui.components.history_search_page import HistorySearchPage
from src.ui.components.neon_scrollbar import (
    apply_iridescent_fx_to_window,
    install_neon_scrollbars,
    is_global_iridescent_fx_enabled,
    stop_iridescent_fx_in_window,
)
from src.ui.components.panel_transition import fade_in_widget
from src.ui.components.system_tray import get_or_create_app_icon
from src.ui.components.tab_widget import TechPadTabWidget
from src.ui.components.toolbar import TechPadToolBar
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.components.window_chrome import (
    FramelessResizeFilter,
    apply_save_status_pill_style,
    build_status_bar_pills,
    format_active_ticket_text,
    format_telemetry_text,
    load_dark_theme_stylesheet,
)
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
        self.setStyleSheet(load_dark_theme_stylesheet())

        self._directory_provider = directory_provider
        self._origin_provider = origin_provider
        self.scratchpad_service = scratchpad_service
        self.image_service = image_service
        self.company_directory = company_directory
        self.company_service = company_service
        self._execution_coordinator = execution_coordinator
        self._get_history_conn = get_history_conn
        self._action_handlers: dict[str, Callable[..., Any]] = dict(action_handlers or {})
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

        self._setup_ui()
        self._setup_shortcuts()

        self._resize_filter = FramelessResizeFilter(self, border_width=6)
        if app := QApplication.instance():
            app.installEventFilter(self._resize_filter)

    def _setup_ui(self) -> None:
        # Frameless Custom Title Bar (same chrome component as Main T-Notes)
        self.title_bar = CustomTitleBar(self, title=f"📝 {APP_NAME} — Detached", target_window=self)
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

        (
            self.lbl_save_status,
            self.lbl_telemetry,
            self.btn_related_history,
            self.lbl_active_info,
        ) = build_status_bar_pills(self.status_bar)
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
        self.apply_iridescent_fx_setting(is_global_iridescent_fx_enabled())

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

    def _wire_toolbar_signals(self) -> None:
        self.toolbar.image_requested.connect(self._on_insert_image_file)
        self.toolbar.skeleton_selected.connect(self._on_skeleton_selected)
        self.toolbar.add_template_requested.connect(lambda: self._invoke_action("add_template"))
        self.toolbar.checklist_requested.connect(self._on_insert_checklist)
        self.toolbar.copy_formatted_requested.connect(lambda: self._invoke_action("copy_formatted", self.get_active_editor()))
        self.toolbar.export_note_requested.connect(lambda: self._invoke_action("export_note", self.get_active_editor()))
        self.toolbar.export_file_requested.connect(lambda: self._invoke_action("export_file", self.get_active_editor()))
        self.toolbar.export_two_panes_requested.connect(lambda: self._invoke_action("export_two_panes"))
        self.toolbar.export_all_active_requested.connect(lambda: self._invoke_action("export_all_active"))
        self.toolbar.export_active_html_requested.connect(lambda: self._invoke_action("export_active_html", self.get_active_editor()))
        self.toolbar.print_active_requested.connect(lambda: self._invoke_action("print_active", self.get_active_editor()))
        self.toolbar.export_split_html_requested.connect(lambda: self._invoke_action("export_split_html"))
        self.toolbar.print_split_requested.connect(lambda: self._invoke_action("print_split"))
        self.toolbar.copy_client_email_requested.connect(lambda lang: self._invoke_action("copy_client_email", self.get_active_editor(), lang))
        self.toolbar.copy_psa_note_requested.connect(lambda lang: self._invoke_action("copy_psa_note", self.get_active_editor(), lang))
        self.toolbar.send_default_email_requested.connect(lambda: self._invoke_action("send_default_email", self.get_active_editor()))
        self.toolbar.summary_dialog_requested.connect(lambda: self._invoke_action("summary_dialog", self.get_active_editor()))
        self.toolbar.split_view_requested.connect(self.toggle_split_view)
        self.toolbar.mini_hud_requested.connect(self.toggle_mini_hud_mode)
        self.toolbar.opacity_changed.connect(self._on_opacity_changed)
        self.toolbar.history_requested.connect(self._on_toolbar_history_button_clicked)
        self.toolbar.settings_requested.connect(lambda: self._invoke_action("settings"))
        self.toolbar.m365_requested.connect(self.switch_workspace)
        self.toolbar.command_palette_requested.connect(lambda: self._invoke_action("command_palette"))
        self.toolbar.quick_tools_requested.connect(lambda: self._invoke_action("quick_tools", self.get_active_editor()))
        self.toolbar.translate_requested.connect(lambda append_below: self._invoke_action("translate", self.get_active_editor(), append_below))
        self.toolbar.ocr_requested.connect(lambda: self._invoke_action("ocr", self.get_active_editor()))
        self.toolbar.kaomoji_requested.connect(
            lambda alternate_mode: self._invoke_action("kaomoji", self.get_active_editor(), alternate_mode)
        )
        self.toolbar.stopwatch.time_updated.connect(self._on_stopwatch_time_updated)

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
            self.history_drawer.split_restore_requested.connect(self.restore_ticket_requested.emit)
            self.addDockWidget(Qt.RightDockWidgetArea, self.history_drawer)
            self.resizeDocks([self.history_drawer], [340], Qt.Horizontal)
            self.history_drawer.hide()
            apply_glow_to_buttons([self.history_drawer])
            apply_glow_to_inputs([self.history_drawer])
        return self.history_drawer

    def _init_m365_workspace(self) -> M365LauncherWidget:
        if self.m365_workspace is None:
            self.m365_workspace = M365LauncherWidget(
                self.main_stack,
                company_directory=self.company_directory,
                company_service=self.company_service,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                execution_coordinator=self._execution_coordinator,
                execution_owner=OWNER_DETACHED,
            )
            self.m365_workspace.back_requested.connect(self.show_notes_workspace)
            self.m365_workspace.note_modified.connect(self.note_modified.emit)
            self.m365_workspace.save_requested.connect(self.save_requested.emit)
            self.m365_workspace.status_message_requested.connect(self._on_child_status_message)
            self.main_stack.addWidget(self.m365_workspace)
            apply_glow_to_buttons([self.m365_workspace])
            apply_glow_to_inputs([self.m365_workspace])
        return self.m365_workspace

    def _init_history_search_page(self) -> Optional[HistorySearchPage]:
        if self.history_search_page is None and self._get_history_conn is not None:
            self.history_search_page = HistorySearchPage(get_conn=self._get_history_conn, parent=self.main_stack)
            self.history_search_page.back_requested.connect(self.close_history_search_page)
            self.history_search_page.restore_requested.connect(self.restore_ticket_requested.emit)
            self.history_search_page.note_modified.connect(self.note_modified.emit)
            self.history_search_page.save_requested.connect(self.save_requested.emit)
            self.history_search_page.status_message_requested.connect(self._on_child_status_message)
            self.history_search_page.send_default_email_requested.connect(
                lambda: self._invoke_action("send_default_email", self.get_active_editor())
            )
            self.history_search_page.ticket_panel_toggle.toggled.connect(self._on_history_ticket_panel_toggled)
            self.main_stack.addWidget(self.history_search_page)
            apply_glow_to_buttons([self.history_search_page])
            apply_glow_to_inputs([self.history_search_page])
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

    def _keep_status_buttons_visible(self, _msg: str = "") -> None:
        for btn in (
            self.btn_status_hud,
            self.btn_m365,
            self.btn_toggle_split,
            self.btn_toggle_drawer,
            self.btn_companies,
            self.btn_dock_back,
        ):
            btn.setVisible(True)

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
        self.toolbar.set_history_button_mode(
            "active_ticket",
            checked=self.company_directory_page.ticket_panel_toggle.isChecked(),
        )
        self.company_directory_page.refresh_and_focus()
        return True

    def close_company_directory_page(self) -> None:
        """Closes Detached CompanyDirectoryPage back to Notes and restores editor textWidth()."""
        self.show_notes_workspace()

    def _sync_open_page_active_ticket(self) -> None:
        """Keeps an open History or Company Directory sidebar bound to DetachedTicketWindow's active ticket."""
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

    def _assign_company_to_active_ticket(self, company_name: str) -> None:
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
        self.scratchpad_service.update_metadata(
            scratchpad_id=editor.scratchpad_id,
            ticket_number=t_num,
            client_name=company_name,
            title=title,
        )
        elapsed = (
            self.toolbar.stopwatch.elapsed_seconds
            if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id
            else (ticket.get("elapsed_seconds", 0) or 0)
        )
        tw.update_tab_title(
            index=idx,
            ticket_number=t_num,
            client_name=company_name,
            title=title,
            elapsed_seconds=elapsed,
        )
        updated_ticket = (
            self.scratchpad_service.get_ticket(editor.scratchpad_id)
            or {
                "ticket_number": t_num,
                "client_name": company_name,
                "title": title,
            }
        )
        self.update_header_for_current()
        self.company_directory_page.refresh_active_ticket_metadata(updated_ticket)
        self.company_directory_page.refresh_list(preserve_selection=True)
        if self.is_history_search_page and self.history_search_page is not None:
            self.history_search_page.refresh_active_ticket_metadata(updated_ticket)
        if hasattr(self, "status_bar"):
            self.status_bar.showMessage(f"✓ Set active ticket client to '{company_name}'", 3500)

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

    def _edit_tab_metadata(self, tw: TechPadTabWidget, index: int) -> None:
        """Opens EditTicketDialog for a detached tab and updates tab + status readout."""
        editor = tw.get_editor_at(index)
        if editor is None or self.scratchpad_service is None:
            return
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        dlg = EditTicketDialog(
            ticket_number=ticket.get("ticket_number", ""),
            client_name=ticket.get("client_name", ""),
            title=ticket.get("title", ""),
            parent=self,
            company_service=self.company_service,
        )
        if dlg.exec():
            data = dlg.get_data()
            self.scratchpad_service.update_metadata(
                scratchpad_id=editor.scratchpad_id,
                ticket_number=data["ticket_number"],
                client_name=data["client_name"],
                title=data["title"],
            )
            elapsed = (
                self.toolbar.stopwatch.elapsed_seconds
                if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id
                else (ticket.get("elapsed_seconds", 0) or 0)
            )
            tw.update_tab_title(
                index=index,
                ticket_number=data["ticket_number"],
                client_name=data["client_name"],
                title=data["title"],
                elapsed_seconds=elapsed,
            )
            self.update_header_for_current()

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
            drawer.hide()
        else:
            drawer.refresh_list()
            drawer.show()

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

    def _on_detached_editor_focused(self, scratchpad_id: int) -> None:
        for slot, tw in ((DETACHED_SPLIT, self.secondary_tab_widget), (DETACHED_LEFT, self.tab_widget)):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None and ed.scratchpad_id == scratchpad_id:
                    self._on_pane_activated(slot)
                    return

    def _on_pane_activated(self, pane_slot: str) -> None:
        if pane_slot == DETACHED_SPLIT and self.secondary_tab_widget.count() == 0:
            pane_slot = DETACHED_LEFT
        self._active_pane = pane_slot
        ed = self.get_active_editor()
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
            self.active_ticket_changed.emit(ed.scratchpad_id)

    def add_detached_editor(self, ticket: dict, editor: TechPadEditor) -> int:
        """Transfers an existing live TechPadEditor tab into Detached Left (right pane)."""
        idx = self.tab_widget.add_ticket_tab(ticket, editor)
        self._wire_editor_focus_pane(editor, DETACHED_LEFT)
        self.tab_widget.setCurrentIndex(idx)
        self._active_pane = DETACHED_LEFT
        editor.sync_document_width()
        editor.setFocus()
        self.toolbar.set_active_editor(editor)
        self._sync_stopwatch_to_editor(editor, ticket=ticket)
        self.update_header_for_current()
        self._sync_open_page_active_ticket()
        return idx

    def add_detached_split_editor(self, ticket: dict, editor: TechPadEditor) -> int:
        """Transfers an existing live TechPadEditor tab into Detached Split (left pane) and shows it."""
        idx = self.secondary_tab_widget.add_ticket_tab(ticket, editor)
        self._wire_editor_focus_pane(editor, DETACHED_SPLIT)
        self.secondary_tab_widget.setCurrentIndex(idx)
        self.left_pane_stack.setCurrentWidget(self.secondary_tab_widget)
        self.left_pane_stack.show()
        total_w = max(660, self.workspace_splitter.width() or self.width())
        self.workspace_splitter.setSizes([total_w // 2, total_w - (total_w // 2)])
        self._active_pane = DETACHED_SPLIT
        editor.sync_document_width()
        editor.setFocus()
        self.toolbar.set_active_editor(editor)
        self._sync_stopwatch_to_editor(editor, ticket=ticket)
        self.update_header_for_current()
        self._sync_open_page_active_ticket()
        return idx

    def take_editor(self, scratchpad_id: int) -> Optional[TechPadEditor]:
        """Removes the tab for scratchpad_id from either detached pane without deleting the widget."""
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
            self.lbl_telemetry.setText("📝 0w • 1L")
            self.btn_related_history.setVisible(False)
            return

        target_tw = (
            self.secondary_tab_widget
            if (self._active_pane == DETACHED_SPLIT and self.is_split_open)
            else self.tab_widget
        )
        idx = target_tw.currentIndex()
        tab_title = target_tw.tabText(idx) if idx >= 0 else "Ticket"
        self.setWindowTitle(f"{APP_NAME} [Detached] — {tab_title}")
        self.title_bar.set_title(f"📝 {APP_NAME} — Detached ({tab_title})")

        ticket = self.scratchpad_service.get_ticket(ed.scratchpad_id) if self.scratchpad_service is not None else None
        self.lbl_active_info.setText(format_active_ticket_text(ticket))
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

    def apply_iridescent_fx_setting(self, enabled: bool) -> None:
        """Applies iridescent caret & scrollbar preference across all DetachedTicketWindow widgets."""
        apply_iridescent_fx_to_window(self, bool(enabled))

    def get_kaomoji_color_mode(self) -> str:
        """Returns the current Kaomoji color mode ('semantic' or 'gradient') for DetachedTicketWindow."""
        return normalize_kaomoji_color_mode(getattr(self, "_kaomoji_color_mode", KAOMOJI_COLOR_MODE_SEMANTIC))

    def apply_kaomoji_color_mode_setting(self, mode: str) -> None:
        """Applies Kaomoji line color mode preference to DetachedTicketWindow."""
        self._kaomoji_color_mode = normalize_kaomoji_color_mode(mode)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            if hasattr(self, "title_bar"):
                self.title_bar.sync_window_state(self.isMaximized())
            if self.isMinimized():
                stop_iridescent_fx_in_window(self)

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
        stop_iridescent_fx_in_window(self)
        self.toolbar.stopwatch.save_current_state()
        self.toolbar.stopwatch.pause_timer()
        self.shutdown_embedded_workspaces()
        if self.get_detached_ids():
            self.dock_all_requested.emit()
        self.hide()
        event.accept()
