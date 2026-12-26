"""Tests for Pass A single-process DetachedTicketWindow and neighbor-anchored placement."""

import ast
import json
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStatusBar

from src.core.ticket_placement import (
    DETACHED_LEFT,
    DETACHED_SPLIT,
    MAIN_LEFT,
    MAIN_SPLIT,
    TicketPlacementManager,
    UNASSIGNED,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.custom_title_bar import CustomTitleBar
from src.ui.components.toolbar import TechPadToolBar
from src.ui.detached_window import DetachedTicketWindow, InlineTicketPickerPanel
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# 1. Pure-Python TicketPlacementManager tests
# ---------------------------------------------------------------------------


def test_placement_manager_neighbor_anchored_return_cases():
    mgr = TicketPlacementManager()
    for tid in (10, 20, 30, 40):
        mgr.set_slot(tid, MAIN_LEFT)

    # Detach 20 between left neighbor 10 and right neighbor 30
    origin = mgr.record_detachment(20, MAIN_LEFT, [10, 20, 30, 40])
    assert origin.origin_index == 1
    assert origin.left_neighbor_id == 10
    assert origin.right_neighbor_id == 30
    assert mgr.get_slot(20) == DETACHED_LEFT

    # Case A: Main tabs untouched -> returns right after left neighbor 10 (index 1)
    assert mgr.resolve_return_target(20, [10, 30, 40], [], is_split_open=False) == (MAIN_LEFT, 1)

    # Case B: Main tabs reordered (10 moved to end) -> follows left neighbor 10 -> index 3
    assert mgr.resolve_return_target(20, [30, 40, 10], [], is_split_open=False) == (MAIN_LEFT, 3)

    # Case C: Left neighbor 10 closed, right neighbor 30 still present -> inserts right before 30
    assert mgr.resolve_return_target(20, [40, 30], [], is_split_open=False) == (MAIN_LEFT, 1)

    # Case D: Both neighbors closed, only 1 tab remains -> clamps safely to len (1)
    assert mgr.resolve_return_target(20, [99], [], is_split_open=False) == (MAIN_LEFT, 1)

    # Case E: Empty main pane -> clamps cleanly to 0
    assert mgr.resolve_return_target(20, [], [], is_split_open=False) == (MAIN_LEFT, 0)


def test_placement_manager_split_origin_and_single_owner_invariant():
    mgr = TicketPlacementManager()
    mgr.set_slot(1, MAIN_LEFT)
    mgr.set_slot(2, MAIN_SPLIT)
    mgr.set_slot(3, MAIN_SPLIT)
    mgr.set_slot(4, MAIN_SPLIT)

    mgr.record_detachment(3, MAIN_SPLIT, [2, 3, 4])
    assert mgr.get_slot(3) == DETACHED_LEFT

    # When Split View is still open, returns into MAIN_SPLIT between 2 and 4
    assert mgr.resolve_return_target(3, [1], [2, 4], is_split_open=True) == (MAIN_SPLIT, 1)

    # When Split View was closed while detached, falls back cleanly into MAIN_LEFT
    assert mgr.resolve_return_target(3, [1, 2, 4], [], is_split_open=False) == (MAIN_LEFT, 2)

    mgr.record_dock(3, MAIN_SPLIT)
    assert mgr.get_slot(3) == MAIN_SPLIT
    assert mgr.get_origin(3) is None


# ---------------------------------------------------------------------------
# 2, 3 & 4. DetachedTicketWindow Qt lifecycle, theme isolation & quit safety
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_main_window(qapp, tmp_path):
    db_file = tmp_path / "detached_test.db"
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


def test_detached_window_flags_theme_parity_and_dock_on_tab_and_window_close(isolated_main_window, qapp):
    win, scratch_service, _session_service = isolated_main_window
    win.show()
    qapp.processEvents()

    # Create two more tickets so Main has [t1, t2, t3]
    win.create_new_tab()
    win.create_new_tab()
    qapp.processEvents()
    assert win.tab_widget.count() == 3

    ids = [win.tab_widget.get_scratchpad_id_at(i) for i in range(3)]
    middle_id = ids[1]
    win.tab_widget.setCurrentIndex(1)
    qapp.processEvents()

    orig_main_style = win.styleSheet()

    # Detach middle ticket via public method / bottom bar flow
    detached = win.detach_active_ticket()
    qapp.processEvents()

    assert isinstance(detached, DetachedTicketWindow)
    assert detached.parent() is None
    flags = detached.windowFlags()
    win_type = flags & Qt.WindowType.WindowType_Mask
    assert win_type == Qt.WindowType.Window
    assert win_type != Qt.WindowType.Tool
    assert win_type != Qt.WindowType.Popup
    assert bool(flags & Qt.WindowType.WindowSystemMenuHint)
    assert bool(flags & Qt.WindowType.WindowMinimizeButtonHint)
    assert bool(flags & Qt.WindowType.WindowMaximizeButtonHint)
    assert detached.objectName() == "DetachedTicketWindow"

    # Full dark Cyber Neon Aurora parity (no light slate overrides)
    det_qss = detached.styleSheet().lower()
    assert "#dce3ec" not in det_qss
    assert "#eef2f7" not in det_qss
    assert "#0b101b" in det_qss or "qmainwindow" in det_qss

    # CustomTitleBar, Row 1 + Row 2 TechPadToolBar, and bottom QStatusBar with ↩ Dock Back
    assert isinstance(detached.title_bar, CustomTitleBar)
    assert "Detached" in detached.title_bar.title_label.text()
    assert isinstance(detached.toolbar, TechPadToolBar)
    assert detached.toolbar.secondary_toolbar is not None
    assert isinstance(detached.statusBar(), QStatusBar)
    assert detached.btn_dock_back.text() == "↩"
    assert detached.btn_status_hud.text() == "📌"
    assert detached.btn_m365.text() == "🪟"
    assert detached.btn_toggle_split.text() == "◫"
    assert detached.btn_toggle_drawer.text() == "🕰️"

    # Main T-Notes stylesheet remains untouched
    assert win.styleSheet() == orig_main_style
    assert detached.tab_widget.count() == 1
    assert win.tab_widget.count() == 2

    # Edit content inside detached window
    det_ed = detached.tab_widget.get_current_editor()
    assert det_ed is not None and det_ed.scratchpad_id == middle_id
    det_ed.textCursor().insertText("Edited inside Virtual Desktop 2 ")
    qapp.processEvents()

    # Tab X close inside DetachedTicketWindow docks back cleanly without archiving/deleting
    detached.tab_widget.tab_close_prompted.emit(0)
    qapp.processEvents()

    assert detached.tab_widget.count() == 0
    assert detached.isVisible() is False
    assert [win.tab_widget.get_scratchpad_id_at(i) for i in range(win.tab_widget.count())] == ids
    stored = scratch_service.get_ticket(middle_id)
    assert stored is not None and stored["status"] == "active"
    assert "Edited inside Virtual Desktop 2" in stored["content_html"]

    # Detach two tabs and close DetachedTicketWindow via X -> both dock back cleanly
    win.detach_active_ticket(ids[0])
    win.detach_active_ticket(ids[2])
    qapp.processEvents()
    assert detached.tab_widget.count() == 2
    assert win.tab_widget.count() == 1

    det_ed_last = detached.tab_widget.get_current_editor()
    det_ed_last.textCursor().insertText("Window X flush edit ")
    qapp.processEvents()

    detached.close()
    qapp.processEvents()

    assert detached.tab_widget.count() == 0
    assert [win.tab_widget.get_scratchpad_id_at(i) for i in range(win.tab_widget.count())] == ids
    for tid in ids:
        t = scratch_service.get_ticket(tid)
        assert t is not None and t["status"] == "active"
    assert "Window X flush edit" in scratch_service.get_ticket(ids[2])["content_html"]


def test_detaching_only_tab_spawns_fresh_tab_and_quit_docks_and_saves(isolated_main_window, qapp):
    win, scratch_service, session_service = isolated_main_window
    win.show()
    qapp.processEvents()

    assert win.tab_widget.count() == 1
    only_id = win.tab_widget.get_scratchpad_id_at(0)

    detached = win.detach_active_ticket()
    qapp.processEvents()
    # Main T-Notes automatically creates a fresh ticket tab so it never stays empty
    assert win.tab_widget.count() == 1
    fresh_id = win.tab_widget.get_scratchpad_id_at(0)
    assert fresh_id != only_id
    assert detached.tab_widget.count() == 1

    # Edit detached note without manually flushing first, then invoke quit_application()
    det_ed = detached.tab_widget.get_current_editor()
    det_ed.textCursor().insertText("Persisted across quit_application")
    qapp.processEvents()

    win.quit_application()
    qapp.processEvents()

    persisted = scratch_service.get_ticket(only_id)
    assert persisted is not None and persisted["status"] == "active"
    assert "Persisted across quit_application" in persisted["content_html"]

    split_info = session_service.get_split_view_session()
    saved_primary_ids = json.loads(split_info["primary_scratchpad_ids"])
    assert only_id in saved_primary_ids
    assert fresh_id in saved_primary_ids


# ---------------------------------------------------------------------------
# Pass B: 4-Pane Directory, Detached Split Picker & Dual-Pane Dock-Back
# ---------------------------------------------------------------------------


def test_build_four_pane_directory_excludes_archived_and_groups_four_slots():
    active_list = [
        {"id": 1, "ticket_number": "INC-101", "client_name": "Acme", "title": "Left 1", "status": "active"},
        {"id": 2, "ticket_number": "INC-102", "client_name": "Beta", "title": "Left 2", "status": "active"},
        {"id": 3, "ticket_number": "INC-103", "client_name": "Gamma", "title": "Split 1", "status": "active"},
        {"id": 4, "ticket_number": "INC-104", "client_name": "Delta", "title": "Detached L", "status": "active"},
        {"id": 5, "ticket_number": "INC-105", "client_name": "Epsilon", "title": "Detached S", "status": "active"},
        {"id": 6, "ticket_number": "INC-106", "client_name": "Zeta", "title": "Backlog", "status": "active"},
        {"id": 99, "ticket_number": "INC-999", "client_name": "Old", "title": "History Item", "status": "archived"},
    ]
    directory = TicketPlacementManager.build_four_pane_directory(
        active_scratchpads=active_list,
        main_left_ids=[1, 2],
        main_left_active_id=2,
        main_split_ids=[3],
        main_split_active_id=3,
        main_split_open=True,
        detached_left_ids=[4],
        detached_left_active_id=4,
        detached_split_ids=[5],
        detached_split_active_id=5,
        dirty_ids={2, 5},
    )
    assert [e.scratchpad_id for e in directory[MAIN_LEFT]] == [1, 2]
    assert directory[MAIN_LEFT][0].is_pane_active is False
    assert directory[MAIN_LEFT][1].is_pane_active is True
    assert directory[MAIN_LEFT][1].is_dirty is True

    assert [e.scratchpad_id for e in directory[MAIN_SPLIT]] == [3]
    assert directory[MAIN_SPLIT][0].is_pane_active is True

    assert [e.scratchpad_id for e in directory[DETACHED_LEFT]] == [4]
    assert [e.scratchpad_id for e in directory[DETACHED_SPLIT]] == [5]
    assert directory[DETACHED_SPLIT][0].is_dirty is True
    assert [e.scratchpad_id for e in directory[UNASSIGNED]] == [6]

    # History ticket (99) is never present in any section
    all_ids = {e.scratchpad_id for sec in directory.values() for e in sec}
    assert 99 not in all_ids


def test_ctrl_shift_n_detaches_ticket_syncs_main_active_bar_and_stopwatch(isolated_main_window, qapp):
    win, scratch_service, _session_service = isolated_main_window
    win.show()
    qapp.processEvents()

    t0_id = win.tab_widget.get_scratchpad_id_at(0)
    scratch_service.update_metadata(t0_id, "INC-100", "Alpha Corp", "Remaining Main Ticket")
    win.tab_widget.update_tab_title(0, "INC-100", "Alpha Corp", "Remaining Main Ticket", 0)

    win.create_new_tab()
    qapp.processEvents()
    win.tab_widget.setCurrentIndex(0)
    qapp.processEvents()
    t1_id = win.tab_widget.get_scratchpad_id_at(1)
    scratch_service.update_metadata(t1_id, "INC-245", "Contoso", "Detached Stopwatch Ticket")
    scratch_service.update_elapsed_time(t1_id, 14700)  # 245 minutes
    win.tab_widget.update_tab_title(1, "INC-245", "Contoso", "Detached Stopwatch Ticket", 14700)
    win.tab_widget.setCurrentIndex(1)
    qapp.processEvents()
    assert "INC-245" in win.lbl_active_info.text()

    # Trigger Ctrl+Shift+N from the active editor
    active_ed = win.tab_widget.get_current_editor()
    assert active_ed is not None
    active_ed.setFocus()
    QTest.keyClick(
        active_ed,
        Qt.Key.Key_N,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    qapp.processEvents()

    detached = win._detached_window
    assert detached is not None and detached.isVisible()
    assert detached.get_detached_left_ids() == [t1_id]

    # Main T-Notes immediately updates its bottom Active Ticket bar and stopwatch to t0_id
    assert "INC-100" in win.lbl_active_info.text()
    assert "INC-245" not in win.lbl_active_info.text()
    assert win.toolbar.stopwatch.current_scratchpad_id == t0_id

    # Detached window displays INC-245 and syncs stopwatch + tab title (245m)
    assert "INC-245" in detached.lbl_active_info.text()
    assert detached.toolbar.stopwatch.current_scratchpad_id == t1_id
    assert detached.toolbar.stopwatch.elapsed_seconds == 14700
    assert "04:05:00" in detached.toolbar.stopwatch.lbl_time.text()
    assert "(245m)" in detached.tab_widget.tabText(0)

    # Advance detached stopwatch by 60s -> tab title updates to (246m) and persists on dock-back
    for _ in range(60):
        detached.toolbar.stopwatch._seconds += 1
    detached.toolbar.stopwatch._update_display()
    detached._on_stopwatch_time_updated(t1_id, 14760)
    qapp.processEvents()
    assert "(246m)" in detached.tab_widget.tabText(0)

    detached.btn_dock_back.click()
    qapp.processEvents()
    assert scratch_service.get_ticket(t1_id)["elapsed_seconds"] == 14760


def test_detached_inline_split_picker_four_concurrent_panes_and_origin_dock_back(isolated_main_window, qapp):
    win, scratch_service, _session_service = isolated_main_window
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    # Create an archived ticket to confirm InlineTicketPickerPanel strictly excludes History
    arch = scratch_service.create_ticket(ticket_number="INC-9999", client_name="OldCo", title="Archived")
    scratch_service.archive_ticket(arch["id"])

    # Build 4+ active tickets across main_left and main_split
    win.create_new_tab()
    win.create_new_tab()
    win.create_new_tab()
    qapp.processEvents()
    assert win.tab_widget.count() == 4
    t_ids = [win.tab_widget.get_scratchpad_id_at(i) for i in range(4)]

    # Open Main Split with t_ids[2] -> main_left becomes [t0, t1, t3]; move index 2 (t3) -> [t0, t1] | [t2, t3]
    win.open_split_view(target_scratchpad_id=t_ids[2])
    win._move_tab_between_panes(win.tab_widget, win.secondary_tab_widget, 2)
    win.secondary_tab_widget.setCurrentIndex(1)  # make t_ids[3] active in main_split
    qapp.processEvents()

    # Detach t_ids[0] (from main_left) -> opens Detached Left
    win.tab_widget.setCurrentIndex(0)
    detached = win.detach_active_ticket()
    qapp.processEvents()
    assert detached is not None
    assert detached.tab_widget.count() == 1
    t0_meta = scratch_service.get_ticket(t_ids[0])
    assert t0_meta["ticket_number"] in detached.lbl_active_info.text()

    # Clicking bottom-left ◫ opens InlineTicketPickerPanel inside left_pane_stack (NO modal/popup dialog)
    detached.btn_toggle_split.click()
    qapp.processEvents()
    assert QApplication.activeModalWidget() is None
    assert detached.is_picker_open is True
    assert not detached.left_pane_stack.isHidden()
    picker = detached.left_pane_stack.currentWidget()
    assert isinstance(picker, InlineTicketPickerPanel)

    row_texts = [picker.list_widget.item(i).text() for i in range(picker.list_widget.count())]
    assert any("Main Window — Left Pane" in txt for txt in row_texts)
    assert any("Main Window — Split Pane" in txt for txt in row_texts)
    assert any("★ Active • Main Split" in txt for txt in row_texts)
    assert any("★ Active • Main Left" in txt for txt in row_texts)
    assert not any("INC-9999" in txt for txt in row_texts)

    # Filter picker for t_ids[3]'s ticket and pick it into Detached Split
    t3_meta = scratch_service.get_ticket(t_ids[3])
    picker.search_input.setText(t3_meta["ticket_number"])
    selectable_items = [
        picker.list_widget.item(i)
        for i in range(picker.list_widget.count())
        if picker.list_widget.item(i).data(Qt.ItemDataRole.UserRole) is not None
    ]
    assert len(selectable_items) == 1
    assert selectable_items[0].data(Qt.ItemDataRole.UserRole) == t_ids[3]
    picker._on_item_activated(selectable_items[0])
    qapp.processEvents()

    # Now left_pane_stack swapped to secondary_tab_widget and all 4 panes hold distinct active tickets:
    # main_left=[t1], main_split=[t2], detached_left=[t0], detached_split=[t3]
    assert detached.is_picker_open is False
    assert detached.is_split_open is True
    assert detached.left_pane_stack.currentWidget() is detached.secondary_tab_widget
    assert detached.get_detached_left_ids() == [t_ids[0]]
    assert detached.get_detached_split_ids() == [t_ids[3]]
    assert win.tab_widget.get_scratchpad_id_at(0) == t_ids[1]
    assert win.secondary_tab_widget.get_scratchpad_id_at(0) == t_ids[2]
    assert t3_meta["ticket_number"] in detached.lbl_active_info.text()

    # Edit in Detached Split and close its tab (X) -> docks ONLY t3 back to main_split and collapses left_pane_stack
    det_split_ed = detached.secondary_tab_widget.get_current_editor()
    assert det_split_ed is not None and det_split_ed.scratchpad_id == t_ids[3]
    det_split_ed.textCursor().insertText("Split pane edit ")
    qapp.processEvents()

    detached.secondary_tab_widget.tab_close_prompted.emit(0)
    qapp.processEvents()
    assert detached.is_split_open is False
    assert detached.left_pane_stack.isHidden() is True
    assert detached.get_detached_left_ids() == [t_ids[0]]
    assert [
        win.secondary_tab_widget.get_scratchpad_id_at(i)
        for i in range(win.secondary_tab_widget.count())
    ] == [t_ids[2], t_ids[3]]
    assert "Split pane edit" in scratch_service.get_ticket(t_ids[3])["content_html"]

    # Re-open inline picker and cancel with ✕ -> collapses cleanly without moving any ticket
    detached.btn_toggle_split.click()
    qapp.processEvents()
    assert detached.is_picker_open is True
    detached.ticket_picker_panel.btn_cancel.click()
    qapp.processEvents()
    assert detached.is_picker_open is False
    assert detached.left_pane_stack.isHidden() is True

    # Put t3 back into Detached Split and close DetachedTicketWindow via X -> both return to respective original panes
    assert win.move_ticket_to_detached_split(t_ids[3]) is True
    qapp.processEvents()
    assert detached.get_detached_left_ids() == [t_ids[0]]
    assert detached.get_detached_split_ids() == [t_ids[3]]

    detached.close()
    qapp.processEvents()
    assert [win.tab_widget.get_scratchpad_id_at(i) for i in range(win.tab_widget.count())] == [t_ids[0], t_ids[1]]
    assert [
        win.secondary_tab_widget.get_scratchpad_id_at(i)
        for i in range(win.secondary_tab_widget.count())
    ] == [t_ids[2], t_ids[3]]
    for tid in t_ids:
        assert scratch_service.get_ticket(tid)["status"] == "active"


def test_detached_m365_bottom_bar_parity(isolated_main_window, qapp):
    """DetachedTicketWindow mirrors Main T-Notes M365 bottom bar: no Categories button, 👉 Active Ticket toggle."""
    win, _scratch, _session = isolated_main_window
    tid = win.tab_widget.get_scratchpad_id_at(0)
    detached = win.detach_active_ticket(tid)
    assert detached is not None
    qapp.processEvents()

    assert not hasattr(detached, "btn_m365_categories")
    assert detached.btn_m365_active_ticket.text() == "👉"
    assert detached.btn_m365_active_ticket.isVisible() is False

    assert detached.show_m365_workspace() is True
    qapp.processEvents()
    launcher = detached.m365_workspace
    assert launcher is not None
    assert detached.btn_toggle_split.isVisible() is False
    assert detached.btn_toggle_drawer.isVisible() is True
    assert detached.btn_toggle_drawer.isEnabled() is True
    assert detached.btn_toggle_drawer.text() == "🕰️"
    assert detached.btn_companies.isVisible() is True
    assert detached.btn_companies.text() == "🏢"
    assert detached.btn_dock_back.isVisible() is True
    assert detached.btn_dock_back.text() == "↩"
    assert detached.btn_m365_active_ticket.isVisible() is True
    assert detached.btn_m365_active_ticket.text() == "👉"
    assert (
        detached.btn_status_hud.x()
        < detached.btn_m365.x()
        < detached.btn_toggle_drawer.x()
        < detached.btn_companies.x()
        < detached.btn_dock_back.x()
        < detached.btn_m365_active_ticket.x()
    )
    assert detached.btn_m365_active_ticket.isChecked() is True

    # Status messages must not re-show hidden Split button in M365 mode
    detached.status_bar.showMessage("Temp M365 notice", 1000)
    qapp.processEvents()
    assert detached.btn_toggle_split.isVisible() is False
    assert detached.btn_toggle_drawer.isVisible() is True
    assert detached.btn_companies.isVisible() is True
    assert detached.btn_dock_back.isVisible() is True
    assert detached.btn_m365_active_ticket.isVisible() is True

    # Clicking 👉 collapses/expands the right Active Ticket sidebar bidirectionally
    detached.btn_m365_active_ticket.click()
    qapp.processEvents()
    assert launcher.ticket_sidebar.isHidden() is True
    assert launcher.ticket_panel_toggle.isChecked() is False

    launcher.ticket_panel_toggle.setChecked(True)
    qapp.processEvents()
    assert detached.btn_m365_active_ticket.isChecked() is True
    assert launcher.ticket_sidebar.isVisible() is True

    # Returning to Notes hides 👉 and restores normal bottom-bar controls
    detached.show_notes_workspace()
    qapp.processEvents()
    assert detached.btn_m365_active_ticket.isVisible() is False
    assert detached.btn_toggle_split.isVisible() is True
    assert detached.btn_toggle_drawer.isVisible() is True
    assert detached.btn_companies.isVisible() is True
    assert detached.btn_dock_back.isVisible() is True


def test_detached_modules_contain_no_sqlite3_or_raw_sql():
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bPRAGMA\s+\w+",
        re.IGNORECASE | re.DOTALL,
    )
    for rel_path in (
        "src/core/ticket_placement.py",
        "src/core/m365_execution_guard.py",
        "src/core/global_shortcuts.py",
        "src/ui/detached_window.py",
        "src/ui/components/template_menu.py",
        "src/ui/components/window_chrome.py",
        "src/ui/components/custom_title_bar.py",
        "src/ui/main_window.py",
    ):
        source = (root / rel_path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"sqlite3 imported in {rel_path}"
            elif isinstance(node, ast.ImportFrom):
                assert node.module != "sqlite3", f"sqlite3 imported in {rel_path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), f"Raw SQL string in {rel_path}: {node.value[:80]!r}"


def test_detached_shortcut_parity_and_no_alt_f8_collision(isolated_main_window, qapp):
    from PySide6.QtGui import QShortcut

    mw, _scratch_service, _session_service = isolated_main_window
    mw.show()
    mw.create_new_tab()
    qapp.processEvents()
    detached = mw.detach_active_ticket()
    assert detached is not None
    detached.show()
    detached.raise_()
    detached.activateWindow()
    QTest.qWait(50)
    ed = detached.get_active_editor()
    assert ed is not None
    ed.setFocus()
    qapp.processEvents()

    # WindowShortcut parity for Ctrl+, and Ctrl+K on DetachedTicketWindow
    det_shortcuts = {
        sc.key().toString(): sc.context()
        for sc in detached.findChildren(QShortcut)
        if sc.isEnabled()
    }
    assert det_shortcuts.get("Ctrl+,") == Qt.ShortcutContext.WindowShortcut
    assert det_shortcuts.get("Ctrl+K") == Qt.ShortcutContext.WindowShortcut
    assert mw.workspace_shortcut.context() == Qt.ShortcutContext.WindowShortcut

    # Pressing Alt+F8 inside Detached toggles Detached M365 with zero ambiguous collisions
    ambiguous = []
    for sc in mw.findChildren(QShortcut) + detached.findChildren(QShortcut):
        sc.activatedAmbiguously.connect(lambda k=sc.key().toString(): ambiguous.append(k))
    QTest.keyClick(ed, Qt.Key_F8, Qt.AltModifier)
    qapp.processEvents()
    assert ambiguous == []
    assert detached.is_m365_workspace is True
    assert mw.is_m365_workspace is False

    detached.show_notes_workspace()
    qapp.processEvents()
    assert detached.is_m365_workspace is False


def test_detached_toolbar_responsive_fit_narrow_and_wide(isolated_main_window, qapp):
    mw, _scratch_service, _session_service = isolated_main_window
    mw.show()
    mw.create_new_tab()
    qapp.processEvents()
    detached = mw.detach_active_ticket()
    assert detached is not None
    detached.show()
    qapp.processEvents()

    for width in (700, 800):
        detached.resize(width, 750)
        qapp.processEvents()
        for tb in (detached.toolbar, detached.toolbar.secondary_toolbar):
            for act in tb.actions():
                if not act.isVisible() or act.isSeparator():
                    continue
                wg = tb.widgetForAction(act)
                assert wg is not None and wg.isVisible(), (width, act.text())
                assert tb.rect().contains(wg.geometry()), (width, wg.geometry(), tb.rect())
        assert detached.toolbar.btn_row2_more.isVisible() is True

    detached.resize(1100, 750)
    qapp.processEvents()
    assert detached.toolbar.btn_row2_more.isVisible() is False
    assert detached.toolbar.btn_pii_scrubber.isVisible() is True


def test_detached_duplicate_and_split_pane_menu_parity(isolated_main_window, qapp, monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage
    from src.ui.components.iridescent_glass_menu import IridescentGlassMenu

    mw, _scratch_service, _session_service = isolated_main_window
    mw.show()
    mw.create_new_tab()
    qapp.processEvents()
    detached = mw.detach_active_ticket()
    assert detached is not None
    orig_ed = detached.get_active_editor()
    assert orig_ed is not None
    orig_id = orig_ed.scratchpad_id
    orig_ed.insertPlainText("Detached duplicate payload")
    img = QImage(16, 16, QImage.Format_RGB32)
    img.fill(0x224466)
    orig_ed.insert_embedded_image(img)
    mw._execute_save(orig_id)
    orig_images = mw.image_service.repo.get_images_for_scratchpad(orig_id)
    assert orig_images

    # Capture context menu actions without blocking on exec()
    captured_actions = []

    def fake_exec(self, _pos):
        captured_actions.extend(a.text() for a in self.actions() if a.text())
        return None

    monkeypatch.setattr(IridescentGlassMenu, "exec", fake_exec)
    detached._on_detached_tab_context_menu(detached.tab_widget, 0, QPoint(0, 0))
    assert any("Duplicate Ticket Note" in t for t in captured_actions)
    assert any("Split Sidebar" in t or "Split Pane" in t for t in captured_actions)

    # Duplicate into Detached Left and confirm images & single-owner placement
    new_ticket = mw._duplicate_detached_editor(orig_ed, pane_slot=DETACHED_LEFT)
    assert new_ticket is not None
    new_id = new_ticket["id"]
    assert new_id in detached.get_detached_left_ids()
    assert mw.placement_manager.get_slot(new_id) == DETACHED_LEFT
    assert mw.image_service.repo.get_images_for_scratchpad(new_id) == orig_images

    # Context menu now offers "Move to Split Pane (Left)" since Detached Left has > 1 tab
    captured_actions.clear()
    detached._on_detached_tab_context_menu(detached.tab_widget, 0, QPoint(0, 0))
    assert any("Move to Split Pane (Left)" in t for t in captured_actions)

    # Move duplicated ticket to Detached Split and back to Detached Left
    assert detached._move_tab_between_detached_panes(detached.tab_widget, detached.tab_widget.count() - 1) is True
    assert new_id in detached.get_detached_split_ids()
    assert mw.placement_manager.get_slot(new_id) == DETACHED_SPLIT

    captured_actions.clear()
    detached._on_detached_tab_context_menu(detached.secondary_tab_widget, 0, QPoint(0, 0))
    assert any("Move to Right Pane" in t for t in captured_actions)

    assert detached._move_tab_between_detached_panes(detached.secondary_tab_widget, 0) is True
    assert new_id in detached.get_detached_left_ids()
    assert mw.placement_manager.get_slot(new_id) == DETACHED_LEFT
