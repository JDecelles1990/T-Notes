"""Tests for shared ActiveTicketSidebar, top-bar 🗒️ swap on History & Company Directory, and Detached parity."""

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.active_ticket_sidebar import ActiveTicketSidebar
from src.ui.main_window import TechPadMainWindow


@pytest.fixture
def workspace(qapp, tmp_path):
    db_file = tmp_path / "active_ticket_sidebar_pages.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    win.show()
    qapp.processEvents()
    yield win, scratch_service, manager
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


def test_top_bar_button_swap_and_bottom_bar_preserved(workspace, qapp):
    win, _svc, _mgr = workspace

    # Notes view baseline: top 🕰️ (non-checkable drawer toggle) + bottom 🕰️
    assert win.toolbar.btn_history.text() == "🕰️"
    assert win.toolbar.btn_history.isCheckable() is False
    assert win.btn_toggle_drawer.text() == "🕰️"

    # Open right HistoryDrawer before navigating to verify clean collision avoidance
    if win.history_drawer.isHidden():
        win.toolbar.btn_history.click()
        qapp.processEvents()
    assert win.history_drawer.isVisible() is True

    # History page: top swaps to checkable 🗒️, HistoryDrawer hides, bottom bar stays intact
    win.open_history_search_page()
    qapp.processEvents()
    assert win.is_history_search_page is True
    assert win.history_drawer.isHidden() is True
    assert win.toolbar.btn_history.text() == "🗒️"
    assert win.toolbar.btn_history.isCheckable() is True
    assert win.toolbar.btn_history.toolTip() == "Toggle Active Ticket Right Pane"
    assert win.btn_toggle_drawer.isVisible() is True

    # Company Directory page: top swaps to checkable 🗒️, bottom 🕰️ remains untouched
    win.open_company_directory_page()
    qapp.processEvents()
    assert win.is_company_directory_page is True
    assert win.history_drawer.isHidden() is True
    assert win.toolbar.btn_history.text() == "🗒️"
    assert win.toolbar.btn_history.isCheckable() is True
    assert win.toolbar.btn_history.toolTip() == "Toggle Active Ticket Right Pane"
    assert win.btn_toggle_drawer.text() == "🕰️"
    assert win.btn_toggle_drawer.isVisible() is True

    # Returning to Notes restores top 🕰️ and prior HistoryDrawer visibility
    win.close_company_directory_page()
    qapp.processEvents()
    assert win.is_company_directory_page is False
    assert win.toolbar.btn_history.text() == "🕰️"
    assert win.toolbar.btn_history.isCheckable() is False
    assert win.history_drawer.isVisible() is True


def test_live_sync_unbind_safety_metadata_refresh_and_empty_state(workspace, qapp):
    win, scratch_service, _mgr = workspace

    active_ed = win._get_underlying_tab_editor()
    assert active_ed is not None
    orig_doc = active_ed.document()
    scratch_service.update_metadata(
        scratchpad_id=active_ed.scratchpad_id,
        ticket_number="INC-5150",
        client_name="Northwind",
        title="Mailbox sync stall",
    )
    active_ed.setPlainText("Initial ticket note")
    qapp.processEvents()

    # 1. History page: toggle 🗒️ open, check metadata + live bidirectional sync + ✕ close button
    win.open_history_search_page()
    qapp.processEvents()
    assert win.history_search_page.ticket_sidebar.isHidden() is True
    win.toolbar.btn_history.click()
    qapp.processEvents()
    assert win.toolbar.btn_history.isChecked() is True
    assert win.history_search_page.ticket_sidebar.isVisible() is True
    assert "#INC-5150" in win.history_search_page.lbl_ticket_id.text()
    assert "Northwind" in win.history_search_page.lbl_ticket_client.text()
    assert "Mailbox sync stall" in win.history_search_page.lbl_ticket_subject.text()
    assert "Initial ticket note" in win.history_search_page.ticket_editor.toPlainText()

    win.history_search_page.ticket_editor.append("History sidebar line")
    qapp.processEvents()
    win.close_history_search_page()
    qapp.processEvents()
    assert active_ed.document() is orig_doc
    assert "History sidebar line" in active_ed.toPlainText()

    # Edit in Notes -> reopen History -> verify sidebar shows updated text
    active_ed.append("Notes tab line")
    qapp.processEvents()
    win.open_history_search_page()
    qapp.processEvents()
    assert "Notes tab line" in win.history_search_page.ticket_editor.toPlainText()

    # Corner ✕ button hides sidebar and syncs top-bar 🗒️ checked state
    assert win.history_search_page.ticket_sidebar.btn_close is not None
    win.history_search_page.ticket_sidebar.btn_close.click()
    qapp.processEvents()
    assert win.history_search_page.ticket_sidebar.isHidden() is True
    assert win.toolbar.btn_history.isChecked() is False

    # 2. Company Directory page: toggle 🗒️, edit, hide/reopen, assign company -> live header refresh
    win.open_company_directory_page()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isHidden() is True
    win.toolbar.btn_history.click()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isVisible() is True
    assert "Notes tab line" in win.company_directory_page.ticket_editor.toPlainText()

    win.company_directory_page.ticket_editor.append("Company sidebar line")
    qapp.processEvents()

    # Hide and reopen 🗒️ without losing underlying document content
    win.toolbar.btn_history.click()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isHidden() is True
    win.toolbar.btn_history.click()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isVisible() is True
    assert "Company sidebar line" in win.company_directory_page.ticket_editor.toPlainText()
    assert active_ed.document() is orig_doc
    assert "Company sidebar line" in active_ed.toPlainText()

    # Assign company -> sidebar header updates immediately without losing editor text
    comp = win.company_service.create_company("Contoso Health", shortcode="CON")
    win._assign_company_to_active_ticket(comp["display_name"])
    qapp.processEvents()
    assert "Contoso Health" in win.company_directory_page.ticket_sidebar.lbl_ticket_client.text()
    assert "Company sidebar line" in win.company_directory_page.ticket_editor.toPlainText()

    # 3. Empty-state handling when no active ticket is bound
    win.company_directory_page.ticket_sidebar.bind_ticket(None)
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.lbl_ticket_id.text() == "No Ticket"
    assert "No active ticket open" in win.company_directory_page.ticket_sidebar.lbl_ticket_subject.text()
    assert win.company_directory_page.ticket_sidebar.ticket_editor.isReadOnly() is True
    assert win.company_directory_page.ticket_sidebar.ticket_editor.isEnabled() is False

    win.close_company_directory_page()
    qapp.processEvents()
    assert active_ed.document() is orig_doc
    assert "Company sidebar line" in active_ed.toPlainText()


def test_m365_launcher_shared_sidebar_non_regression(workspace, qapp):
    win, _svc, _mgr = workspace

    active_ed = win._get_underlying_tab_editor()
    assert active_ed is not None
    active_ed.setPlainText("M365 regression base")
    qapp.processEvents()

    assert win.show_m365_workspace() is True
    qapp.processEvents()
    launcher = win.m365_workspace
    assert isinstance(launcher.ticket_sidebar, ActiveTicketSidebar)
    assert launcher.ticket_sidebar.isVisible() is True
    assert "M365 regression base" in launcher.ticket_editor.toPlainText()

    launcher.ticket_editor.append("Added in M365")
    qapp.processEvents()
    win.show_notes_workspace()
    qapp.processEvents()
    assert "Added in M365" in active_ed.toPlainText()


def test_detached_window_parity_and_isolation(workspace, qapp):
    win, scratch_service, _mgr = workspace

    # Create Ticket A (stays in Main) and Ticket B (detached into DetachedTicketWindow)
    main_ed = win._get_underlying_tab_editor()
    assert main_ed is not None
    scratch_service.update_metadata(
        scratchpad_id=main_ed.scratchpad_id,
        ticket_number="INC-1001",
        client_name="MainClient",
        title="Main Ticket A",
    )
    main_ed.setPlainText("Main Ticket A body")

    ticket_b = scratch_service.create_ticket(
        ticket_number="INC-2002",
        client_name="DetachedClient",
        title="Detached Ticket B",
        content_html="<p>Detached Ticket B body</p>",
    )
    det_ed_in_main = win._create_editor(ticket_b["id"], ticket_b["content_html"])
    idx_b = win.tab_widget.add_ticket_tab(ticket_b, det_ed_in_main)
    win.tab_widget.setCurrentIndex(idx_b)
    qapp.processEvents()

    detached = win.detach_active_ticket()
    assert detached is not None
    detached.show()
    qapp.processEvents()

    # Ensure Ticket A is active in Main
    win._on_editor_focused(main_ed.scratchpad_id)
    qapp.processEvents()

    # Open Detached's HistoryDrawer, then enter HistorySearchPage -> drawer hides cleanly & top swaps to 🗒️
    detached.toggle_history_drawer()
    qapp.processEvents()
    assert detached.history_drawer is not None and detached.history_drawer.isVisible() is True

    assert detached.open_history_search_page() is True
    qapp.processEvents()
    assert detached.history_drawer.isHidden() is True
    assert detached.toolbar.btn_history.text() == "🗒️"
    assert detached.toolbar.btn_history.isCheckable() is True
    assert detached.btn_toggle_drawer.isVisible() is True

    detached.toolbar.btn_history.click()
    qapp.processEvents()
    assert detached.history_search_page.ticket_sidebar.isVisible() is True
    assert "#INC-2002" in detached.history_search_page.lbl_ticket_id.text()
    assert "DetachedClient" in detached.history_search_page.lbl_ticket_client.text()
    assert "Detached Ticket B body" in detached.history_search_page.ticket_editor.toPlainText()

    detached.history_search_page.ticket_editor.append("Detached History Edit")
    qapp.processEvents()

    # Switch Detached to Company Directory -> top stays 🗒️, bottom 🕰️ untouched, binds strictly to Ticket B
    assert detached.open_company_directory_page() is True
    qapp.processEvents()
    assert detached.toolbar.btn_history.text() == "🗒️"
    assert detached.toolbar.btn_history.isCheckable() is True
    assert detached.btn_toggle_drawer.text() == "🕰️"
    assert detached.history_drawer.isHidden() is True

    detached.toolbar.btn_history.click()
    qapp.processEvents()
    assert detached.company_directory_page.ticket_sidebar.isVisible() is True
    assert "#INC-2002" in detached.company_directory_page.ticket_sidebar.lbl_ticket_id.text()
    assert "Detached History Edit" in detached.company_directory_page.ticket_editor.toPlainText()

    detached.company_directory_page.ticket_editor.append("Detached Company Edit")
    qapp.processEvents()

    # Return Detached to Notes -> top restores 🕰️, Ticket B has both edits, Main's Ticket A untouched
    detached.close_company_directory_page()
    qapp.processEvents()
    assert detached.toolbar.btn_history.text() == "🕰️"
    assert detached.toolbar.btn_history.isCheckable() is False
    det_active_ed = detached.get_active_editor()
    assert det_active_ed is not None
    assert "Detached History Edit" in det_active_ed.toPlainText()
    assert "Detached Company Edit" in det_active_ed.toPlainText()

    assert "Main Ticket A body" in main_ed.toPlainText()
    assert "Detached History Edit" not in main_ed.toPlainText()
    assert "Detached Company Edit" not in main_ed.toPlainText()


def test_company_directory_bottom_bar_active_ticket_button_and_detached_parity(workspace, qapp):
    win, scratch_service, _mgr = workspace

    # Main T-Notes: hidden in Notes, History Search, and M365 modes
    assert win.btn_company_active_ticket.text() == "👉"
    assert win.btn_company_active_ticket.isCheckable() is True
    assert win.btn_company_active_ticket.isVisible() is False

    win.open_history_search_page()
    qapp.processEvents()
    assert win.btn_company_active_ticket.isVisible() is False

    win.show_m365_workspace()
    qapp.processEvents()
    assert win.btn_company_active_ticket.isVisible() is False
    assert win.btn_m365_active_ticket.isVisible() is True

    # Main T-Notes Company Directory: visible to the right of 🏢, M365 👉 stays hidden
    win.open_company_directory_page()
    qapp.processEvents()
    assert win.is_company_directory_page is True
    assert win.btn_company_active_ticket.isVisible() is True
    assert win.btn_m365_active_ticket.isVisible() is False
    assert win.btn_companies.x() < win.btn_company_active_ticket.x()
    assert win.btn_company_active_ticket.isChecked() is False

    # Remains visible during temporary status bar message
    win.status_bar.showMessage("Temp company notice", 1000)
    qapp.processEvents()
    assert win.btn_company_active_ticket.isVisible() is True
    assert win.btn_m365_active_ticket.isVisible() is False

    # Clicking bottom 👉 opens sidebar and syncs top-bar 🗒️
    win.btn_company_active_ticket.click()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isVisible() is True
    assert win.btn_company_active_ticket.isChecked() is True
    assert win.toolbar.btn_history.isChecked() is True

    # Clicking bottom 👉 again closes sidebar and unchecks both
    win.btn_company_active_ticket.click()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isHidden() is True
    assert win.btn_company_active_ticket.isChecked() is False
    assert win.toolbar.btn_history.isChecked() is False

    # Top-bar 🗒️ opens sidebar & checks bottom 👉; corner ✕ closes & unchecks both
    win.toolbar.btn_history.click()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isVisible() is True
    assert win.btn_company_active_ticket.isChecked() is True

    assert win.company_directory_page.ticket_sidebar.btn_close is not None
    win.company_directory_page.ticket_sidebar.btn_close.click()
    qapp.processEvents()
    assert win.company_directory_page.ticket_sidebar.isHidden() is True
    assert win.btn_company_active_ticket.isChecked() is False
    assert win.toolbar.btn_history.isChecked() is False

    # Closing Company Directory hides bottom 👉
    win.close_company_directory_page()
    qapp.processEvents()
    assert win.btn_company_active_ticket.isVisible() is False

    # DetachedTicketWindow parity
    ticket_b = scratch_service.create_ticket(
        ticket_number="INC-3003",
        client_name="ParityClient",
        title="Detached Company Button",
        content_html="<p>Parity body</p>",
    )
    det_ed = win._create_editor(ticket_b["id"], ticket_b["content_html"])
    idx_b = win.tab_widget.add_ticket_tab(ticket_b, det_ed)
    win.tab_widget.setCurrentIndex(idx_b)
    qapp.processEvents()

    detached = win.detach_active_ticket()
    assert detached is not None
    detached.show()
    qapp.processEvents()

    assert detached.btn_company_active_ticket.text() == "👉"
    assert detached.btn_company_active_ticket.isCheckable() is True
    assert detached.btn_company_active_ticket.isVisible() is False

    assert detached.open_history_search_page() is True
    qapp.processEvents()
    assert detached.btn_company_active_ticket.isVisible() is False

    assert detached.show_m365_workspace() is True
    qapp.processEvents()
    assert detached.btn_company_active_ticket.isVisible() is False
    assert detached.btn_m365_active_ticket.isVisible() is True

    assert detached.open_company_directory_page() is True
    qapp.processEvents()
    assert detached.btn_company_active_ticket.isVisible() is True
    assert detached.btn_m365_active_ticket.isVisible() is False
    assert (
        detached.btn_companies.x()
        < detached.btn_dock_back.x()
        < detached.btn_company_active_ticket.x()
    )

    detached.status_bar.showMessage("Temp detached company notice", 1000)
    qapp.processEvents()
    assert detached.btn_company_active_ticket.isVisible() is True
    assert detached.btn_m365_active_ticket.isVisible() is False

    detached.btn_company_active_ticket.click()
    qapp.processEvents()
    assert detached.company_directory_page.ticket_sidebar.isVisible() is True
    assert detached.btn_company_active_ticket.isChecked() is True
    assert detached.toolbar.btn_history.isChecked() is True

    detached.company_directory_page.ticket_sidebar.btn_close.click()
    qapp.processEvents()
    assert detached.company_directory_page.ticket_sidebar.isHidden() is True
    assert detached.btn_company_active_ticket.isChecked() is False
    assert detached.toolbar.btn_history.isChecked() is False

    detached.btn_company_active_ticket.click()
    qapp.processEvents()
    assert detached.company_directory_page.ticket_sidebar.isVisible() is True
    detached.toolbar.btn_history.click()
    qapp.processEvents()
    assert detached.company_directory_page.ticket_sidebar.isHidden() is True
    assert detached.btn_company_active_ticket.isChecked() is False

    detached.close_company_directory_page()
    qapp.processEvents()
    assert detached.btn_company_active_ticket.isVisible() is False


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/ui/components/active_ticket_sidebar.py",
        "src/ui/components/window_chrome.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
        "src/ui/components/history_search_page.py",
        "src/ui/components/company_directory_page.py",
    ],
)
def test_ui_layer_ast_zero_sqlite3_or_raw_sql(rel_path):
    root = Path(__file__).resolve().parent.parent
    source = (root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bCREATE\s+TABLE\b|\bPRAGMA\s+\w+",
        re.IGNORECASE | re.DOTALL,
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not raw_sql_re.search(node.value), f"Raw SQL string in {rel_path}: {node.value[:80]!r}"
