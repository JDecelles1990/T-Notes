"""Tests for Pass A single-process DetachedTicketWindow and neighbor-anchored placement."""

import ast
import json
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt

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
from src.ui.detached_window import DetachedTicketWindow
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


def test_detached_window_flags_theme_isolation_and_dock_on_tab_and_window_close(isolated_main_window, qapp):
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
    win_type = detached.windowFlags() & Qt.WindowType.WindowType_Mask
    assert win_type == Qt.WindowType.Window
    assert win_type != Qt.WindowType.Tool
    assert win_type != Qt.WindowType.Popup
    assert detached.objectName() == "DetachedTicketWindow"
    assert "#DCE3EC" in detached.styleSheet() or "#dce3ec" in detached.styleSheet().lower()
    assert "#EEF2F7" in detached.styleSheet() or "#eef2f7" in detached.styleSheet().lower()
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


def test_detached_split_picker_four_concurrent_panes_and_origin_dock_back(isolated_main_window, qapp):
    win, scratch_service, _session_service = isolated_main_window
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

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
    assert "Detached Left" in detached.lbl_location_badge.text()

    # Open 4-Pane Picker dialog cleanly (without modal blocking), verify Main Split & Main Left active pills
    picker = detached.create_split_picker_dialog()
    row_texts = [picker.list_widget.item(i).text() for i in range(picker.list_widget.count())]
    assert any("Main Window — Left Pane" in txt for txt in row_texts)
    assert any("Main Window — Split Pane" in txt for txt in row_texts)
    assert any("★ Active • Main Split" in txt for txt in row_texts)
    assert any("★ Active • Main Left" in txt for txt in row_texts)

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

    # Now all 4 panes hold distinct single-owner active tickets simultaneously:
    # main_left=[t1], main_split=[t2], detached_left=[t0], detached_split=[t3]
    assert detached.is_split_open is True
    assert detached.get_detached_left_ids() == [t_ids[0]]
    assert detached.get_detached_split_ids() == [t_ids[3]]
    assert win.tab_widget.get_scratchpad_id_at(0) == t_ids[1]
    assert win.secondary_tab_widget.get_scratchpad_id_at(0) == t_ids[2]
    assert "Detached Split • from Main Split" in detached.lbl_location_badge.text()

    # Edit in Detached Split and close its tab (X) -> docks ONLY t3 back to main_split and collapses detached_split
    det_split_ed = detached.secondary_tab_widget.get_current_editor()
    assert det_split_ed is not None and det_split_ed.scratchpad_id == t_ids[3]
    det_split_ed.textCursor().insertText("Split pane edit ")
    qapp.processEvents()

    detached.secondary_tab_widget.tab_close_prompted.emit(0)
    qapp.processEvents()
    assert detached.is_split_open is False
    assert detached.get_detached_left_ids() == [t_ids[0]]
    assert [
        win.secondary_tab_widget.get_scratchpad_id_at(i)
        for i in range(win.secondary_tab_widget.count())
    ] == [t_ids[2], t_ids[3]]
    assert "Split pane edit" in scratch_service.get_ticket(t_ids[3])["content_html"]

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


def test_detached_modules_contain_no_sqlite3_or_raw_sql():
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bPRAGMA\s+\w+",
        re.IGNORECASE | re.DOTALL,
    )
    for rel_path in ("src/core/ticket_placement.py", "src/ui/detached_window.py"):
        source = (root / rel_path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3"
            elif isinstance(node, ast.ImportFrom):
                assert node.module != "sqlite3"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value)
