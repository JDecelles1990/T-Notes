"""Tests for Pass C Detached M365 PowerShell Launcher, ExecutionCoordinator, and Detached History Search/Restore."""

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt

from src.core.m365_execution_guard import (
    M365ExecutionCoordinator,
    OWNER_DETACHED,
    OWNER_MAIN,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# 1. M365ExecutionCoordinator lock contention & release tests
# ---------------------------------------------------------------------------


def test_m365_execution_coordinator_live_contention_and_synthetic_concurrency():
    coord = M365ExecutionCoordinator()

    # Main acquires live lock -> Detached live run blocked with clear status message
    ok_main, msg_main = coord.try_acquire(OWNER_MAIN, "M365.ENTRA.USER_IDENTITY", is_synthetic=False)
    assert ok_main is True and msg_main == ""
    assert coord.active_owner == OWNER_MAIN

    ok_det, msg_det = coord.try_acquire(OWNER_DETACHED, "M365.EXO.MAILBOX", is_synthetic=False)
    assert ok_det is False
    assert "Main T-Notes" in msg_det

    # Synthetic preview remains allowed concurrently without overwriting live lock
    ok_syn, msg_syn = coord.try_acquire(OWNER_DETACHED, "M365.EXO.MAILBOX", is_synthetic=True)
    assert ok_syn is True and msg_syn == ""
    assert coord.active_owner == OWNER_MAIN

    # Release frees lock so Detached can acquire live execution
    coord.release(OWNER_MAIN)
    assert coord.active_owner is None
    ok_det2, msg_det2 = coord.try_acquire(OWNER_DETACHED, "M365.EXO.MAILBOX", is_synthetic=False)
    assert ok_det2 is True and msg_det2 == ""
    assert coord.active_owner == OWNER_DETACHED
    coord.release(OWNER_DETACHED)
    assert coord.active_owner is None


# ---------------------------------------------------------------------------
# 2 & 3. Detached M365 Sidebar Binding + Width Sync + Detached History Restore
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_workspace(qapp, tmp_path):
    db_file = tmp_path / "detached_pass_c.db"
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
    yield win, scratch_service, session_service
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()


def test_detached_m365_binds_detached_editor_blocks_concurrent_live_and_restores_width(isolated_workspace, qapp):
    win, scratch_service, _session_service = isolated_workspace
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    # Main keeps Ticket 1; create Ticket 2 and detach it
    main_ed = win.tab_widget.get_current_editor()
    main_ed.setPlainText("Main window ticket text")
    win.create_new_tab()
    qapp.processEvents()
    det_orig_ed = win.tab_widget.get_current_editor()
    det_id = det_orig_ed.scratchpad_id
    det_orig_ed.setPlainText("Detached window ticket body")

    detached = win.detach_active_ticket()
    qapp.processEvents()
    assert detached is not None
    assert detached.tab_widget.count() == 1

    # Opening M365 inside DetachedTicketWindow binds its Active Ticket sidebar strictly to detached ticket
    assert detached.show_m365_workspace() is True
    qapp.processEvents()
    assert detached.is_m365_workspace is True
    assert detached.m365_workspace is not None
    assert detached.m365_workspace.ticket_editor.document() is not det_orig_ed.document()
    assert detached.m365_workspace.ticket_editor.document() is not main_ed.document()

    # Narrow textWidth on M365 sidebar must never shrink detached editor's document textWidth
    detached.m365_workspace.ticket_editor.document().setTextWidth(240.0)
    expected_vw = float(det_orig_ed.viewport().width())
    assert abs(det_orig_ed.document().textWidth() - expected_vw) <= 1.0
    detached.show_notes_workspace()
    qapp.processEvents()
    assert detached.is_m365_workspace is False
    expected_vw = float(det_orig_ed.viewport().width())
    assert abs(det_orig_ed.document().textWidth() - expected_vw) <= 1.0

    # Shared coordinator blocks Detached live operation while Main holds live lock
    ok, _ = win.m365_execution_coordinator.try_acquire(OWNER_MAIN, "M365.ENTRA.USER_IDENTITY", is_synthetic=False)
    assert ok is True
    detached.show_m365_workspace()
    detached.m365_workspace.enable_live_pilot_mode()
    if detached.m365_workspace.operation_list.count() == 0:
        detached.m365_workspace.navigation.setCurrentRow(0)
    # Pick first real operation item
    for i in range(detached.m365_workspace.operation_list.count()):
        item = detached.m365_workspace.operation_list.item(i)
        if item.data(Qt.ItemDataRole.UserRole):
            detached.m365_workspace.operation_list.setCurrentItem(item)
            break
    if detached.m365_workspace.current_operation_id is not None:
        outcome = detached.m365_workspace.run_selected_operation()
        qapp.processEvents()
        assert outcome is None
        assert "Main T-Notes" in detached.lbl_notice_banner.text()
    win.m365_execution_coordinator.release(OWNER_MAIN)

    # Restore notes view cleanly
    detached.show_notes_workspace()
    qapp.processEvents()
    assert detached.is_m365_workspace is False
    assert det_orig_ed.scratchpad_id == det_id


def test_detached_history_search_restore_and_dock_back_with_edits(isolated_workspace, qapp):
    win, scratch_service, _session_service = isolated_workspace
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    # Create & archive a ticket so HistorySearchPage finds it
    arch_ticket = scratch_service.create_ticket(
        ticket_number="INC-7777",
        client_name="Northwind",
        title="VPN Tunnel Failure",
    )
    arch_id = arch_ticket["id"]
    scratch_service.save_content(arch_id, "<p>Archived troubleshooting note</p>", {})
    scratch_service.archive_ticket(arch_id)

    # Detach active tab so DetachedTicketWindow is open
    win.create_new_tab()
    qapp.processEvents()
    detached = win.detach_active_ticket()
    assert detached is not None

    # Open HistorySearchPage inside DetachedTicketWindow
    assert detached.open_history_search_page(refresh_default=True) is True
    qapp.processEvents()
    assert detached.is_history_search_page is True
    assert detached.history_search_page is not None

    # Emit restore_requested for the archived ticket -> opens directly inside DetachedTicketWindow
    detached.history_search_page.restore_requested.emit(arch_id)
    qapp.processEvents()

    assert detached.is_history_search_page is False
    assert arch_id in detached.get_detached_ids()
    assert win.tab_widget.count() == 1
    assert scratch_service.get_ticket(arch_id)["status"] == "active"

    # Single-owner check: must not exist in Main T-Notes while in Detached Window
    assert all(win.tab_widget.get_scratchpad_id_at(i) != arch_id for i in range(win.tab_widget.count()))

    # Edit restored ticket inside DetachedTicketWindow, then close DetachedTicketWindow via X
    restored_ed, _, _ = win._find_editor_by_id(arch_id)
    assert restored_ed is not None
    restored_ed.textCursor().insertText("Edited after detached history restore ")
    qapp.processEvents()

    detached.close()
    qapp.processEvents()

    # Restored ticket docked cleanly back into Main T-Notes with edits & active status preserved
    main_ids = [win.tab_widget.get_scratchpad_id_at(i) for i in range(win.tab_widget.count())]
    assert arch_id in main_ids
    persisted = scratch_service.get_ticket(arch_id)
    assert persisted["status"] == "active"
    assert "Edited after detached history restore" in persisted["content_html"]


# ---------------------------------------------------------------------------
# 4. Architectural AST / SQL isolation audit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/ticket_placement.py",
        "src/core/m365_execution_guard.py",
        "src/ui/detached_window.py",
    ],
)
def test_pass_c_modules_contain_zero_sqlite3_or_raw_sql(rel_path):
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
