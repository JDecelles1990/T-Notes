"""Single-process secondary top-level window for detached T-Notes tickets."""

from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QCloseEvent, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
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
    QVBoxLayout,
    QWidget,
)

from src.core.constants import APP_NAME
from src.core.m365_execution_guard import M365ExecutionCoordinator, OWNER_DETACHED
from src.core.paths import resource_path
from src.core.ticket_placement import (
    DETACHED_LEFT,
    DETACHED_SPLIT,
    DetachmentOrigin,
    MAIN_LEFT,
    MAIN_SPLIT,
    TicketLocationEntry,
    UNASSIGNED,
)
from src.ui.components.editor import TechPadEditor
from src.ui.components.neon_scrollbar import install_neon_scrollbars
from src.ui.components.history_search_page import HistorySearchPage
from src.ui.components.system_tray import get_or_create_app_icon
from src.ui.components.tab_widget import TechPadTabWidget
from src.ui.m365.launcher_widget import M365LauncherWidget

_FALLBACK_SLATE_QSS = (
    "QMainWindow#DetachedTicketWindow { background-color: #DCE3EC; color: #1E293B; } "
    "QMainWindow#DetachedTicketWindow QTextEdit { background-color: #EEF2F7; color: #1E293B; }"
)

_SLOT_DISPLAY_NAMES = {
    MAIN_LEFT: "Main Left",
    MAIN_SPLIT: "Main Split",
    DETACHED_LEFT: "Detached Left",
    DETACHED_SPLIT: "Detached Split",
    UNASSIGNED: "Active Backlog",
}

_SECTION_SPECS: tuple[tuple[str, str], ...] = (
    (MAIN_LEFT, "Main Window — Left Pane"),
    (MAIN_SPLIT, "Main Window — Split Pane"),
    (DETACHED_LEFT, "Detached Window — Left Pane"),
    (DETACHED_SPLIT, "Detached Window — Split Pane"),
    (UNASSIGNED, "Other Active Tickets"),
)


def load_detached_slate_stylesheet() -> str:
    """Loads the scoped lighter-slate stylesheet for DetachedTicketWindow."""
    qss_path: Path = resource_path("assets", "styles", "detached_light_slate.qss")
    if qss_path.exists():
        try:
            return qss_path.read_text(encoding="utf-8")
        except OSError:
            pass
    return _FALLBACK_SLATE_QSS


class DetachedSplitPickerDialog(QDialog):
    """Vertical 4-pane ticket picker for opening a ticket in Detached Split."""

    ticket_selected = Signal(int)
    close_split_requested = Signal()

    def __init__(
        self,
        directory: dict[str, list[TicketLocationEntry]],
        split_open: bool,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DetachedSplitPicker")
        self.setWindowTitle("4-Pane Ticket Picker — Open in Detached Split")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowCloseButtonHint)
        self.setModal(True)
        self.resize(440, 480)
        self._directory = directory

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_lbl = QLabel("Pick any active ticket to view in Detached Split:", self)
        header_lbl.setStyleSheet("font-weight: 700; color: #0F172A;")
        header_row.addWidget(header_lbl, 1)

        self.btn_close_split = QPushButton("✕ Close Split", self)
        self.btn_close_split.setVisible(bool(split_open))
        self.btn_close_split.clicked.connect(self._on_close_split)
        header_row.addWidget(self.btn_close_split)
        layout.addLayout(header_row)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Filter active tickets...")
        self.search_input.textChanged.connect(self.populate_list)
        layout.addWidget(self.search_input)

        self.list_widget = QListWidget(self)
        self.list_widget.setWordWrap(False)
        self.list_widget.setTextElideMode(Qt.TextElideMode.ElideNone)
        install_neon_scrollbars(
            self.list_widget,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.list_widget.itemActivated.connect(self._on_item_activated)
        self.list_widget.itemClicked.connect(self._on_item_activated)
        layout.addWidget(self.list_widget, 1)

        self.populate_list("")

    def populate_list(self, filter_text: str = "") -> None:
        """Populates grouped 4-pane sections filtered cleanly by filter_text."""
        self.list_widget.clear()
        query = (filter_text or "").strip().lower()

        for slot_key, heading in _SECTION_SPECS:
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
            header_item.setForeground(QBrush(QColor("#0369A1")))
            self.list_widget.addItem(header_item)

            for entry in entries:
                badges: list[str] = []
                if entry.is_pane_active:
                    slot_lbl = _SLOT_DISPLAY_NAMES.get(entry.slot, entry.slot)
                    badges.append(f"★ Active • {slot_lbl}")
                elif entry.slot in (DETACHED_LEFT, DETACHED_SPLIT):
                    badges.append(_SLOT_DISPLAY_NAMES[entry.slot])
                if entry.is_dirty:
                    badges.append("● Unsaved")

                suffix = f"   [{' | '.join(badges)}]" if badges else ""
                item = QListWidgetItem(f"{entry.title}{suffix}")
                item.setData(Qt.ItemDataRole.UserRole, entry.scratchpad_id)
                item.setData(Qt.ItemDataRole.UserRole + 1, entry.slot)
                item.setData(Qt.ItemDataRole.UserRole + 2, entry.is_pane_active)
                if entry.is_pane_active and entry.slot in (MAIN_LEFT, MAIN_SPLIT):
                    item.setBackground(QBrush(QColor("#E0F2FE")))
                    item.setForeground(QBrush(QColor("#0F172A")))
                self.list_widget.addItem(item)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid is None:
            return
        self.ticket_selected.emit(int(sid))
        self.accept()

    def _on_close_split(self) -> None:
        self.close_split_requested.emit()
        self.accept()


class DetachedTicketWindow(QMainWindow):
    """Independent top-level window hosting detached tickets inside the same T-Notes process.

    Instantiated with ``parent=None`` and standard ``Qt.Window`` flags so Windows 11 Task View
    (Win+Tab) and the taskbar treat it as a standalone top-level window movable across Virtual
    Desktops, while sharing the exact live ``QTextDocument`` / save pipeline with Main T-Notes.
    """

    dock_ticket_requested = Signal(int)
    dock_all_requested = Signal()
    save_requested = Signal(int)
    active_ticket_changed = Signal(int)
    move_ticket_to_detached_split_requested = Signal(int)
    close_detached_split_requested = Signal()
    restore_ticket_requested = Signal(int)
    note_modified = Signal(int)

    def __init__(
        self,
        *,
        directory_provider: Optional[Callable[[], dict[str, list[TicketLocationEntry]]]] = None,
        origin_provider: Optional[Callable[[int], Optional[DetachmentOrigin]]] = None,
        scratchpad_service: Any = None,
        image_service: Any = None,
        company_directory: Any = None,
        execution_coordinator: Optional[M365ExecutionCoordinator] = None,
        get_history_conn: Optional[Callable[[], Any]] = None,
    ) -> None:
        # Must stay parent=None with standard Qt.Window flags (no Qt.Tool / Qt.Popup) for Win+Tab
        super().__init__(parent=None, flags=Qt.WindowType.Window)
        self.setObjectName("DetachedTicketWindow")
        self.setWindowIcon(get_or_create_app_icon())
        self.setWindowTitle(f"{APP_NAME} [Detached]")
        self.resize(980, 700)
        self.setMinimumSize(520, 340)
        self.setStyleSheet(load_detached_slate_stylesheet())

        self._directory_provider = directory_provider
        self._origin_provider = origin_provider
        self.scratchpad_service = scratchpad_service
        self.image_service = image_service
        self.company_directory = company_directory
        self._execution_coordinator = execution_coordinator
        self._get_history_conn = get_history_conn
        self._active_pane: str = DETACHED_LEFT
        self._last_picker_dialog: Optional[DetachedSplitPickerDialog] = None

        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Header Banner (ticket label, 4-pane location pill, save pill, M365, History, Split, Dock Back)
        self.header_banner = QFrame(central)
        self.header_banner.setObjectName("detachedHeaderBanner")
        banner_layout = QHBoxLayout(self.header_banner)
        banner_layout.setContentsMargins(10, 6, 10, 6)
        banner_layout.setSpacing(6)

        self.lbl_ticket_title = QLabel(f"{APP_NAME} [Detached]", self.header_banner)
        self.lbl_ticket_title.setObjectName("lblDetachedTicketTitle")
        banner_layout.addWidget(self.lbl_ticket_title, 1)

        self.lbl_location_badge = QLabel("Detached Left", self.header_banner)
        self.lbl_location_badge.setObjectName("lblDetachedLocationBadge")
        banner_layout.addWidget(self.lbl_location_badge)

        self.lbl_save_status = QLabel("● Saved", self.header_banner)
        self.lbl_save_status.setObjectName("lblDetachedSaveStatus")
        self.set_save_status("Saved", is_saved=True)
        banner_layout.addWidget(self.lbl_save_status)

        self.btn_m365 = QPushButton("☁️", self.header_banner)
        self.btn_m365.setObjectName("btnDetachedM365")
        self.btn_m365.setCheckable(True)
        self.btn_m365.setToolTip("Toggle Detached M365 PowerShell Launcher (Alt+F8)")
        self.btn_m365.clicked.connect(self.switch_workspace)
        banner_layout.addWidget(self.btn_m365)

        self.btn_history = QPushButton("🕰️", self.header_banner)
        self.btn_history.setObjectName("btnDetachedHistory")
        self.btn_history.setCheckable(True)
        self.btn_history.setToolTip("Toggle Detached History Search & Restore (Ctrl+Shift+F)")
        self.btn_history.clicked.connect(self.toggle_history_search_page)
        banner_layout.addWidget(self.btn_history)

        self.btn_split_picker = QPushButton("◫ Split", self.header_banner)
        self.btn_split_picker.setObjectName("btnDetachedSplit")
        self.btn_split_picker.setCheckable(True)
        self.btn_split_picker.setToolTip("Open 4-Pane Ticket Picker for Detached Split (Ctrl+\\)")
        self.btn_split_picker.clicked.connect(self.open_split_picker)
        banner_layout.addWidget(self.btn_split_picker)

        self.btn_dock_back = QPushButton("↩ Dock Back", self.header_banner)
        self.btn_dock_back.setObjectName("btnDockBack")
        self.btn_dock_back.setToolTip("Return the active detached ticket tab cleanly back into Main T-Notes")
        self.btn_dock_back.clicked.connect(self._request_dock_current)
        banner_layout.addWidget(self.btn_dock_back)

        root_layout.addWidget(self.header_banner)

        # Inline Notice Banner (e.g., live M365 execution coordinator lock notices)
        self.lbl_notice_banner = QLabel("", central)
        self.lbl_notice_banner.setObjectName("lblDetachedNoticeBanner")
        self.lbl_notice_banner.setVisible(False)
        root_layout.addWidget(self.lbl_notice_banner)

        # Stacked Workspaces: Page 0 = Detached Notes Splitter, Page 1 = M365, Page 2 = History Search
        self.main_stack = QStackedWidget(central)
        self.workspace_splitter = QSplitter(Qt.Orientation.Horizontal, self.main_stack)
        self.workspace_splitter.setChildrenCollapsible(False)

        self.tab_widget = TechPadTabWidget(self.workspace_splitter)
        self.primary_tab_widget = self.tab_widget
        self.tab_widget.setProperty("detachedTheme", "light_slate")
        self.tab_widget._update_active_pane_glow()
        if hasattr(self.tab_widget, "btn_add"):
            self.tab_widget.btn_add.setVisible(False)
        self.tab_widget.tab_close_prompted.connect(self._on_left_tab_close_requested)
        self.tab_widget.currentChanged.connect(lambda _idx: self._on_pane_activated(DETACHED_LEFT))
        self.tab_widget.tabBar().tabBarClicked.connect(lambda _idx: self._on_pane_activated(DETACHED_LEFT))
        self.workspace_splitter.addWidget(self.tab_widget)

        self.secondary_tab_widget = TechPadTabWidget(self.workspace_splitter)
        self.secondary_tab_widget.set_neon_scrollbars_enabled(True)
        self.secondary_tab_widget.setProperty("detachedTheme", "light_slate")
        self.secondary_tab_widget._update_active_pane_glow()
        if hasattr(self.secondary_tab_widget, "btn_add"):
            self.secondary_tab_widget.btn_add.setVisible(False)
        self.secondary_tab_widget.tab_close_prompted.connect(self._on_split_tab_close_requested)
        self.secondary_tab_widget.currentChanged.connect(lambda _idx: self._on_pane_activated(DETACHED_SPLIT))
        self.secondary_tab_widget.tabBar().tabBarClicked.connect(lambda _idx: self._on_pane_activated(DETACHED_SPLIT))
        self.secondary_tab_widget.hide()
        self.workspace_splitter.addWidget(self.secondary_tab_widget)

        self.main_stack.addWidget(self.workspace_splitter)

        # Lazy/optional M365 workspace & History Search page
        self.m365_workspace: Optional[M365LauncherWidget] = None
        if scratchpad_service is not None or company_directory is not None or execution_coordinator is not None:
            self._init_m365_workspace()

        self.history_search_page: Optional[HistorySearchPage] = None
        if get_history_conn is not None:
            self._init_history_search_page()

        self.main_stack.setCurrentWidget(self.workspace_splitter)
        root_layout.addWidget(self.main_stack, 1)
        self.setCentralWidget(central)

        # Window-scoped shortcuts ONLY (never register global Win32 F8 here)
        self._shortcut_save = QShortcut(QKeySequence("Ctrl+S"), self, self._request_save_current)
        self._shortcut_save.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_split_picker = QShortcut(QKeySequence("Ctrl+\\"), self, self.open_split_picker)
        self._shortcut_split_picker.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_m365 = QShortcut(QKeySequence("Alt+F8"), self, self.switch_workspace)
        self._shortcut_m365.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut_m365.setAutoRepeat(False)
        self._shortcut_history = QShortcut(QKeySequence("Ctrl+Shift+F"), self, self.toggle_history_search_page)
        self._shortcut_history.setContext(Qt.ShortcutContext.WindowShortcut)

    def _init_m365_workspace(self) -> M365LauncherWidget:
        if self.m365_workspace is None:
            self.m365_workspace = M365LauncherWidget(
                self.main_stack,
                company_directory=self.company_directory,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                execution_coordinator=self._execution_coordinator,
                execution_owner=OWNER_DETACHED,
            )
            self.m365_workspace.back_requested.connect(self.show_notes_workspace)
            self.m365_workspace.note_modified.connect(self.note_modified.emit)
            self.m365_workspace.save_requested.connect(self.save_requested.emit)
            self.m365_workspace.status_message_requested.connect(self._show_notice_banner)
            self.main_stack.addWidget(self.m365_workspace)
        return self.m365_workspace

    def _init_history_search_page(self) -> Optional[HistorySearchPage]:
        if self.history_search_page is None and self._get_history_conn is not None:
            self.history_search_page = HistorySearchPage(get_conn=self._get_history_conn, parent=self.main_stack)
            self.history_search_page.back_requested.connect(self.close_history_search_page)
            self.history_search_page.restore_requested.connect(self.restore_ticket_requested.emit)
            self.history_search_page.note_modified.connect(self.note_modified.emit)
            self.history_search_page.save_requested.connect(self.save_requested.emit)
            self.history_search_page.status_message_requested.connect(self._show_notice_banner)
            self.main_stack.addWidget(self.history_search_page)
        return self.history_search_page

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

    @property
    def active_pane(self) -> str:
        return self._active_pane

    @property
    def is_m365_workspace(self) -> bool:
        return self.m365_workspace is not None and self.main_stack.currentWidget() is self.m365_workspace

    @property
    def is_history_search_page(self) -> bool:
        return self.history_search_page is not None and self.main_stack.currentWidget() is self.history_search_page

    def set_providers(
        self,
        *,
        directory_provider: Optional[Callable[[], dict[str, list[TicketLocationEntry]]]] = None,
        origin_provider: Optional[Callable[[int], Optional[DetachmentOrigin]]] = None,
        scratchpad_service: Any = None,
        image_service: Any = None,
        company_directory: Any = None,
        execution_coordinator: Optional[M365ExecutionCoordinator] = None,
        get_history_conn: Optional[Callable[[], Any]] = None,
    ) -> None:
        if directory_provider is not None:
            self._directory_provider = directory_provider
        if origin_provider is not None:
            self._origin_provider = origin_provider
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
        if image_service is not None:
            self.image_service = image_service
        if company_directory is not None:
            self.company_directory = company_directory
        if execution_coordinator is not None:
            self._execution_coordinator = execution_coordinator
            if self.m365_workspace is not None:
                self.m365_workspace._execution_coordinator = execution_coordinator
        if get_history_conn is not None:
            self._get_history_conn = get_history_conn
            if self.history_search_page is None:
                self._init_history_search_page()

    @property
    def is_split_open(self) -> bool:
        return self.secondary_tab_widget.count() > 0 and not self.secondary_tab_widget.isHidden()

    def _sync_all_editor_widths(self) -> None:
        for tw in (self.tab_widget, self.secondary_tab_widget):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None:
                    ed.sync_document_width()

    def switch_workspace(self) -> None:
        if self.is_m365_workspace:
            self.show_notes_workspace()
        else:
            self.show_m365_workspace()

    def show_m365_workspace(self) -> bool:
        """Switches DetachedTicketWindow to its M365LauncherWidget, bound to the detached active ticket."""
        if self.is_history_search_page:
            self.close_history_search_page()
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
            stopwatch=None,
        )
        self.main_stack.setCurrentWidget(m365)
        self.btn_m365.setChecked(True)
        self.btn_history.setChecked(False)
        return True

    def show_notes_workspace(self) -> None:
        """Returns from Detached M365/History to Detached Notes and restores full editor textWidth()."""
        self.main_stack.setCurrentWidget(self.workspace_splitter)
        self.btn_m365.setChecked(False)
        self.btn_history.setChecked(False)
        self._sync_all_editor_widths()
        active_ed = self.get_active_editor()
        if active_ed is not None:
            active_ed.setFocus()
        self.update_header_for_current()

    def toggle_history_search_page(self) -> None:
        if self.is_history_search_page:
            self.close_history_search_page()
        else:
            self.open_history_search_page()

    def open_history_search_page(self, refresh_default: bool = True) -> bool:
        """Opens HistorySearchPage inside DetachedTicketWindow bound to its detached active editor."""
        if self.is_m365_workspace:
            self.show_notes_workspace()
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
            stopwatch=None,
        )
        self.main_stack.setCurrentWidget(page)
        self.btn_history.setChecked(True)
        self.btn_m365.setChecked(False)
        if refresh_default:
            page.refresh_and_focus()
        return True

    def close_history_search_page(self) -> None:
        """Closes Detached HistorySearchPage back to Notes and restores full editor textWidth()."""
        self.show_notes_workspace()

    def _wire_editor_focus_pane(self, editor: TechPadEditor, pane_slot: str) -> None:
        editor.setProperty("_detached_slot", pane_slot)
        if not editor.property("_detached_focus_wired"):
            editor.setProperty("_detached_focus_wired", True)
            editor.editor_focused.connect(self._on_detached_editor_focused)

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
        self.update_header_for_current()
        ed = self.get_active_editor()
        if ed is not None:
            ed.sync_document_width()
            self.active_ticket_changed.emit(ed.scratchpad_id)

    def add_detached_editor(self, ticket: dict, editor: TechPadEditor) -> int:
        """Transfers an existing live TechPadEditor tab into Detached Left."""
        idx = self.tab_widget.add_ticket_tab(ticket, editor)
        self._wire_editor_focus_pane(editor, DETACHED_LEFT)
        self.tab_widget.setCurrentIndex(idx)
        self._active_pane = DETACHED_LEFT
        editor.sync_document_width()
        editor.setFocus()
        self.update_header_for_current()
        return idx

    def add_detached_split_editor(self, ticket: dict, editor: TechPadEditor) -> int:
        """Transfers an existing live TechPadEditor tab into Detached Split and reveals the splitter."""
        idx = self.secondary_tab_widget.add_ticket_tab(ticket, editor)
        self._wire_editor_focus_pane(editor, DETACHED_SPLIT)
        self.secondary_tab_widget.setCurrentIndex(idx)
        self.secondary_tab_widget.show()
        total_w = max(600, self.workspace_splitter.width() or self.width())
        self.workspace_splitter.setSizes([total_w // 2, total_w - (total_w // 2)])
        self.btn_split_picker.setChecked(True)
        self._active_pane = DETACHED_SPLIT
        editor.sync_document_width()
        editor.setFocus()
        self.update_header_for_current()
        return idx

    def take_editor(self, scratchpad_id: int) -> Optional[TechPadEditor]:
        """Removes the tab for scratchpad_id from either detached pane without deleting the widget."""
        for slot, tw in ((DETACHED_LEFT, self.tab_widget), (DETACHED_SPLIT, self.secondary_tab_widget)):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is not None and ed.scratchpad_id == scratchpad_id:
                    tw.removeTab(i)
                    if slot == DETACHED_SPLIT and self.secondary_tab_widget.count() == 0:
                        self.secondary_tab_widget.hide()
                        self.btn_split_picker.setChecked(False)
                        self._active_pane = DETACHED_LEFT
                    self.update_header_for_current()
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
        """Synchronizes window title, banner label, and 4-pane location badge."""
        self.btn_split_picker.setChecked(self.is_split_open)
        target_tw = (
            self.secondary_tab_widget
            if (self._active_pane == DETACHED_SPLIT and self.is_split_open)
            else self.tab_widget
        )
        active_slot = DETACHED_SPLIT if target_tw is self.secondary_tab_widget else DETACHED_LEFT
        idx = target_tw.currentIndex()
        ed = target_tw.get_editor_at(idx) if idx >= 0 else None
        if ed is None:
            self.setWindowTitle(f"{APP_NAME} [Detached]")
            self.lbl_ticket_title.setText(f"{APP_NAME} [Detached]")
            self.lbl_location_badge.setText(_SLOT_DISPLAY_NAMES[active_slot])
            return

        tab_title = target_tw.tabText(idx) or "Ticket"
        self.setWindowTitle(f"{APP_NAME} [Detached] — {tab_title}")
        self.lbl_ticket_title.setText(tab_title)

        slot_name = _SLOT_DISPLAY_NAMES[active_slot]
        origin = self._origin_provider(ed.scratchpad_id) if self._origin_provider else None
        if origin is not None:
            home_name = _SLOT_DISPLAY_NAMES.get(origin.origin_pane, origin.origin_pane)
            self.lbl_location_badge.setText(f"{slot_name} • from {home_name}")
        else:
            self.lbl_location_badge.setText(slot_name)

    def set_save_status(self, text: str, is_saved: bool = True) -> None:
        """Updates the detached header's save state badge."""
        if is_saved:
            self.lbl_save_status.setText("● Saved")
            self.lbl_save_status.setStyleSheet(
                "color: #166534; font-weight: 700; padding: 2px 9px; "
                "background-color: #DCFCE7; border: 1px solid #86EFAC; border-radius: 9px;"
            )
        elif "fail" in text.lower():
            self.lbl_save_status.setText(f"● {text}")
            self.lbl_save_status.setStyleSheet(
                "color: #991B1B; font-weight: 700; padding: 2px 9px; "
                "background-color: #FEE2E2; border: 1px solid #FCA5A5; border-radius: 9px;"
            )
        else:
            self.lbl_save_status.setText("↻ Saving...")
            self.lbl_save_status.setStyleSheet(
                "color: #854D0E; font-weight: 700; padding: 2px 9px; "
                "background-color: #FEF9C3; border: 1px solid #FDE047; border-radius: 9px;"
            )

    def create_split_picker_dialog(self) -> DetachedSplitPickerDialog:
        """Builds the 4-pane vertical ticket picker without executing it (useful for tests too)."""
        directory = (
            self._directory_provider()
            if self._directory_provider is not None
            else {
                MAIN_LEFT: [],
                MAIN_SPLIT: [],
                DETACHED_LEFT: [],
                DETACHED_SPLIT: [],
                UNASSIGNED: [],
            }
        )
        dlg = DetachedSplitPickerDialog(directory=directory, split_open=self.is_split_open, parent=self)
        dlg.setStyleSheet(self.styleSheet())
        dlg.ticket_selected.connect(self.move_ticket_to_detached_split_requested.emit)
        dlg.close_split_requested.connect(self.close_detached_split_requested.emit)
        self._last_picker_dialog = dlg
        return dlg

    def open_split_picker(self) -> int:
        """Opens the modal 4-pane vertical ticket picker anchored inside DetachedTicketWindow."""
        if not self.isVisible() and self.main_stack.currentWidget() is not self.workspace_splitter:
            self.show_notes_workspace()
        elif self.is_m365_workspace or self.is_history_search_page:
            self.show_notes_workspace()
        dlg = self.create_split_picker_dialog()
        return dlg.exec()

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

    def closeEvent(self, event: QCloseEvent) -> None:
        """Closing the detached window cancels M365 workers, switches to Notes, and docks every ticket back."""
        self.shutdown_embedded_workspaces()
        if self.get_detached_ids():
            self.dock_all_requested.emit()
        self.hide()
        event.accept()
