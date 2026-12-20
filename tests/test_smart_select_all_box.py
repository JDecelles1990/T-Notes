"""Tests for 2-stage Ctrl+A smart selection (Box Text First -> Whole Ticket on 2nd Press)."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextFormat, QTextFrameFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.core.smart_select import compute_next_select_all_action
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.editor import TechPadEditor
from src.ui.detached_window import DetachedTicketWindow
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# Fixtures & Helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def editor(qapp):
    ed = TechPadEditor(1, ImageService(None))
    ed.resize(780, 520)
    ed.show()
    ed.setFocus()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


@pytest.fixture
def isolated_main_window(qapp, tmp_path):
    db_file = tmp_path / "smart_select_parity.db"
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
    yield win
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        manager.close()


def _press_ctrl_a(widget, qapp) -> None:
    QTest.keyClick(widget, Qt.Key_A, Qt.ControlModifier)
    qapp.processEvents()


def _find_rounded_box(ed: TechPadEditor):
    blk = ed.document().begin()
    while blk.isValid():
        tbl = QTextCursor(blk).currentTable()
        if tbl is not None and TechPadEditor._find_rounded_box_on_table(tbl) is not None:
            return tbl
        blk = blk.next()
    return None


def _insert_rounded_box_ticket(ed: TechPadEditor) -> tuple[int, int]:
    """Builds 'Above\\n[Rounded Box: BoxLine1 / BoxLine2]\\nBelow' and returns (box_start, box_end)."""
    ed.clear()
    ed.setPlainText("Above text\nBoxLine1\nBoxLine2\nBelow text")
    c = ed.textCursor()
    start = len("Above text\n")
    end = start + len("BoxLine1\nBoxLine2")
    c.setPosition(start)
    c.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    ed.setTextCursor(c)
    assert ed.wrap_selection_in_rounded_box() is True
    tbl = _find_rounded_box(ed)
    assert tbl is not None
    cell = tbl.cellAt(0, 0)
    return cell.firstPosition(), cell.lastPosition()


def _find_cli_blocks(ed: TechPadEditor) -> list:
    blocks = []
    blk = ed.document().begin()
    while blk.isValid():
        bf = blk.blockFormat()
        if (
            bf.hasProperty(QTextFormat.Property.BackgroundBrush)
            and bf.background().color().name().lower() == TechPadEditor.CLI_CODE_BG_HEX
        ):
            blocks.append(blk)
        blk = blk.next()
    return blocks


def _insert_cli_box_ticket(ed: TechPadEditor) -> list:
    """Builds 'Above text\\n[CLI Box: Get-Process / Get-Service]\\nBelow text' via _insert_code_block."""
    ed.clear()
    ed.setPlainText("Above text\nGet-Process\nGet-Service\nBelow text")
    c = ed.textCursor()
    start = len("Above text\n")
    end = start + len("Get-Process\nGet-Service")
    c.setPosition(start)
    c.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    ed.setTextCursor(c)
    ed._insert_code_block()
    cli_blocks = _find_cli_blocks(ed)
    assert cli_blocks
    return cli_blocks


# ---------------------------------------------------------------------------
# 1. Pure-Python Resolver Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sel_start", "sel_end", "box_span", "expected"),
    [
        # Outside box
        (0, 0, None, "select_all"),
        (3, 8, None, "select_all"),
        # Empty / degenerate box (never stall)
        (10, 10, (10, 10), "select_all"),
        (10, 10, (15, 10), "select_all"),
        # Caret inside non-empty box (no selection)
        (10, 10, (10, 25), "select_box"),
        (15, 15, (10, 25), "select_box"),
        (25, 25, (10, 25), "select_box"),
        # Partial selection inside box
        (12, 18, (10, 25), "select_box"),
        (18, 12, (10, 25), "select_box"),  # reversed anchor/pos
        # Full box already selected (2nd press -> select_all)
        (10, 25, (10, 25), "select_all"),
        (25, 10, (10, 25), "select_all"),
        # Selection extending outside box boundaries
        (9, 20, (10, 25), "select_all"),
        (12, 26, (10, 25), "select_all"),
        (5, 30, (10, 25), "select_all"),
    ],
)
def test_compute_next_select_all_action(sel_start, sel_end, box_span, expected):
    assert compute_next_select_all_action(sel_start, sel_end, box_span) == expected


# ---------------------------------------------------------------------------
# 2. Native Qt Editor Tests (All Box Types)
# ---------------------------------------------------------------------------


def test_rounded_box_two_stage_ctrl_a_backspace_undo_and_copy(editor, qapp):
    box_start, _box_end = _insert_rounded_box_ticket(editor)

    # Place caret inside box
    cur = QTextCursor(editor.document())
    cur.setPosition(box_start + 2)
    editor.setTextCursor(cur)
    editor.setFocus()
    qapp.processEvents()

    # 1st Ctrl+A -> selects ONLY box text
    _press_ctrl_a(editor, qapp)
    sel_text = editor.textCursor().selectedText()
    assert "BoxLine1" in sel_text
    assert "BoxLine2" in sel_text
    assert "Above text" not in sel_text
    assert "Below text" not in sel_text

    # Ctrl+C copies only box text
    QTest.keyClick(editor, Qt.Key_C, Qt.ControlModifier)
    qapp.processEvents()
    clip = QApplication.clipboard().text()
    assert "BoxLine1" in clip
    assert "Above text" not in clip
    assert "Below text" not in clip

    # Backspace clears box text while preserving the box itself
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()
    tbl_after = _find_rounded_box(editor)
    assert tbl_after is not None
    cell_after = tbl_after.cellAt(0, 0)
    assert cell_after.firstPosition() == cell_after.lastPosition()

    # Ctrl+Z restores box text cleanly
    QTest.keyClick(editor, Qt.Key_Z, Qt.ControlModifier)
    qapp.processEvents()
    assert "BoxLine1" in editor.toPlainText()
    assert "BoxLine2" in editor.toPlainText()

    # Put caret back inside restored box -> 1st Ctrl+A box, 2nd Ctrl+A entire ticket
    tbl_restored = _find_rounded_box(editor)
    assert tbl_restored is not None
    cur = QTextCursor(editor.document())
    cur.setPosition(tbl_restored.cellAt(0, 0).firstPosition())
    editor.setTextCursor(cur)
    _press_ctrl_a(editor, qapp)
    assert "Above text" not in editor.textCursor().selectedText()
    assert "BoxLine1" in editor.textCursor().selectedText()

    _press_ctrl_a(editor, qapp)
    full_sel = editor.textCursor().selectedText()
    assert "Above text" in full_sel
    assert "BoxLine1" in full_sel
    assert "BoxLine2" in full_sel
    assert "Below text" in full_sel


def test_rounded_box_outside_caret_empty_box_and_crossing_selection(editor, qapp):
    box_start, box_end = _insert_rounded_box_ticket(editor)

    # Caret outside box -> 1st Ctrl+A selects whole ticket immediately
    cur = QTextCursor(editor.document())
    cur.setPosition(0)
    editor.setTextCursor(cur)
    _press_ctrl_a(editor, qapp)
    full_sel = editor.textCursor().selectedText()
    assert "Above text" in full_sel
    assert "BoxLine1" in full_sel
    assert "Below text" in full_sel

    # Selection spanning from outside into box -> 1st Ctrl+A selects whole ticket immediately
    cur = QTextCursor(editor.document())
    cur.setPosition(0)
    cur.setPosition(box_start + 3, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cur)
    _press_ctrl_a(editor, qapp)
    assert "Below text" in editor.textCursor().selectedText()

    # Empty box -> 1st Ctrl+A selects whole ticket immediately (never stalls)
    cur = QTextCursor(editor.document())
    cur.setPosition(box_start)
    cur.setPosition(box_end, QTextCursor.MoveMode.KeepAnchor)
    cur.removeSelectedText()
    editor.setTextCursor(cur)
    tbl = _find_rounded_box(editor)
    assert tbl is not None
    assert tbl.cellAt(0, 0).firstPosition() == tbl.cellAt(0, 0).lastPosition()
    _press_ctrl_a(editor, qapp)
    empty_sel = editor.textCursor().selectedText()
    assert "Above text" in empty_sel
    assert "Below text" in empty_sel


def test_cli_code_block_two_stage_ctrl_a_backspace_undo_and_empty(editor, qapp):
    cli_blocks = _insert_cli_box_ticket(editor)
    assert len(cli_blocks) >= 1

    # Also test pressing Enter inside CLI code block to create multi-block contiguous run
    cur = QTextCursor(editor.document())
    cur.setPosition(cli_blocks[-1].position() + len(cli_blocks[-1].text()))
    editor.setTextCursor(cur)
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "Get-EventLog")
    qapp.processEvents()

    cli_blocks = _find_cli_blocks(editor)
    assert len(cli_blocks) >= 2

    # Place caret in the middle of CLI code block
    cur = QTextCursor(editor.document())
    cur.setPosition(cli_blocks[0].position() + 2)
    editor.setTextCursor(cur)
    editor.setFocus()
    qapp.processEvents()

    # 1st Ctrl+A -> selects ONLY CLI code text
    _press_ctrl_a(editor, qapp)
    sel_text = editor.textCursor().selectedText()
    assert "Get-Process" in sel_text
    assert "Get-Service" in sel_text
    assert "Get-EventLog" in sel_text
    assert "Above text" not in sel_text
    assert "Below text" not in sel_text

    # 2nd Ctrl+A -> selects entire ticket
    _press_ctrl_a(editor, qapp)
    full_sel = editor.textCursor().selectedText()
    assert "Above text" in full_sel
    assert "Get-Process" in full_sel
    assert "Get-EventLog" in full_sel
    assert "Below text" in full_sel

    # Clear inside CLI block via Backspace -> box background survives, empty CLI block doesn't stall
    cur = QTextCursor(editor.document())
    cur.setPosition(cli_blocks[0].position())
    editor.setTextCursor(cur)
    _press_ctrl_a(editor, qapp)
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()
    empty_cli = _find_cli_blocks(editor)
    assert empty_cli
    assert empty_cli[0].text() == ""

    # 1st Ctrl+A in empty CLI block -> whole ticket immediately
    _press_ctrl_a(editor, qapp)
    assert "Above text" in editor.textCursor().selectedText()
    assert "Below text" in editor.textCursor().selectedText()

    # Ctrl+Z restores CLI block content
    QTest.keyClick(editor, Qt.Key_Z, Qt.ControlModifier)
    qapp.processEvents()
    assert "Get-Process" in editor.toPlainText()
    assert "Get-EventLog" in editor.toPlainText()


def test_nested_qtextframe_two_stage_and_empty_frame(editor, qapp):
    editor.setPlainText("Header line\n")
    cur = editor.textCursor()
    cur.movePosition(QTextCursor.MoveOperation.End)
    frame_fmt = QTextFrameFormat()
    frame_fmt.setBorder(1.0)
    frame = cur.insertFrame(frame_fmt)
    cur.insertText("FrameLine1\nFrameLine2")
    after = QTextCursor(editor.document())
    after.setPosition(frame.lastPosition() + 1)
    after.insertText("\nFooter line")

    # Caret inside frame -> 1st Ctrl+A selects frame text, 2nd Ctrl+A selects entire ticket
    inside = QTextCursor(editor.document())
    inside.setPosition(frame.firstPosition() + 2)
    editor.setTextCursor(inside)
    editor.setFocus()
    qapp.processEvents()

    _press_ctrl_a(editor, qapp)
    sel_text = editor.textCursor().selectedText()
    assert "FrameLine1" in sel_text
    assert "FrameLine2" in sel_text
    assert "Header line" not in sel_text
    assert "Footer line" not in sel_text

    _press_ctrl_a(editor, qapp)
    full_sel = editor.textCursor().selectedText()
    assert "Header line" in full_sel
    assert "FrameLine1" in full_sel
    assert "Footer line" in full_sel

    # Empty nested frame -> 1st Ctrl+A selects whole ticket immediately
    clear_cur = QTextCursor(editor.document())
    clear_cur.setPosition(frame.firstPosition())
    clear_cur.setPosition(frame.lastPosition(), QTextCursor.MoveMode.KeepAnchor)
    clear_cur.removeSelectedText()
    editor.setTextCursor(clear_cur)
    _press_ctrl_a(editor, qapp)
    assert "Header line" in editor.textCursor().selectedText()
    assert "Footer line" in editor.textCursor().selectedText()


def test_sqlite_html_round_trip_for_rounded_box_and_cli_block(editor, qapp):
    # Rounded box round-trip
    _insert_rounded_box_ticket(editor)
    saved_rounded_html = TechPadEditor.sanitize_layout_html(editor.toHtml())

    reloaded = TechPadEditor(2, ImageService(None))
    reloaded.resize(780, 520)
    reloaded.show()
    reloaded.setFocus()
    try:
        reloaded.setHtml(saved_rounded_html)
        qapp.processEvents()
        tbl = _find_rounded_box(reloaded)
        assert tbl is not None
        cur = QTextCursor(reloaded.document())
        cur.setPosition(tbl.cellAt(0, 0).firstPosition() + 1)
        reloaded.setTextCursor(cur)

        _press_ctrl_a(reloaded, qapp)
        assert "BoxLine1" in reloaded.textCursor().selectedText()
        assert "Above text" not in reloaded.textCursor().selectedText()
        assert "Below text" not in reloaded.textCursor().selectedText()

        _press_ctrl_a(reloaded, qapp)
        assert "Above text" in reloaded.textCursor().selectedText()
        assert "Below text" in reloaded.textCursor().selectedText()

        # CLI code block round-trip via load_content() (with image_service=None so no DB repo needed)
        _insert_cli_box_ticket(editor)
        saved_cli_html = editor.toHtml()
        reloaded.image_service = None
        reloaded.load_content(saved_cli_html)
        qapp.processEvents()
        cli_blocks = _find_cli_blocks(reloaded)
        assert cli_blocks
        cur = QTextCursor(reloaded.document())
        cur.setPosition(cli_blocks[0].position() + 1)
        reloaded.setTextCursor(cur)

        _press_ctrl_a(reloaded, qapp)
        assert "Get-Process" in reloaded.textCursor().selectedText()
        assert "Get-Service" in reloaded.textCursor().selectedText()
        assert "Above text" not in reloaded.textCursor().selectedText()
        assert "Below text" not in reloaded.textCursor().selectedText()

        _press_ctrl_a(reloaded, qapp)
        assert "Above text" in reloaded.textCursor().selectedText()
        assert "Below text" in reloaded.textCursor().selectedText()
    finally:
        reloaded.close()
        reloaded.deleteLater()


# ---------------------------------------------------------------------------
# 3. Detached Window & Split View 1:1 Parity Tests
# ---------------------------------------------------------------------------


def test_detached_window_and_split_view_two_stage_ctrl_a_parity(isolated_main_window, qapp):
    win = isolated_main_window
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    win.create_new_tab()
    qapp.processEvents()
    ids = [win.tab_widget.get_scratchpad_id_at(i) for i in range(win.tab_widget.count())]

    detached = win.detach_active_ticket(ids[1])
    assert isinstance(detached, DetachedTicketWindow)
    detached.show()
    qapp.processEvents()

    main_ed = win.tab_widget.get_current_editor()
    assert main_ed is not None
    main_ed.setPlainText("Main ticket untouched")

    det_ed = detached.get_active_editor()
    assert det_ed is not None
    box_start, _box_end = _insert_rounded_box_ticket(det_ed)
    cur = QTextCursor(det_ed.document())
    cur.setPosition(box_start + 1)
    det_ed.setTextCursor(cur)
    det_ed.setFocus()
    qapp.processEvents()

    # 1st Ctrl+A inside DetachedTicketWindow -> selects ONLY box text
    _press_ctrl_a(det_ed, qapp)
    sel_text = det_ed.textCursor().selectedText()
    assert "BoxLine1" in sel_text
    assert "BoxLine2" in sel_text
    assert "Above text" not in sel_text
    assert "Below text" not in sel_text

    # 2nd Ctrl+A inside DetachedTicketWindow -> selects ENTIRE detached ticket
    _press_ctrl_a(det_ed, qapp)
    full_sel = det_ed.textCursor().selectedText()
    assert "Above text" in full_sel
    assert "BoxLine1" in full_sel
    assert "Below text" in full_sel

    # Main T-Notes editor remained completely unaffected
    assert main_ed.toPlainText() == "Main ticket untouched"
    assert not main_ed.textCursor().hasSelection()

    # Also verify CLI code block works inside DetachedTicketWindow
    cli_blocks = _insert_cli_box_ticket(det_ed)
    cur = QTextCursor(det_ed.document())
    cur.setPosition(cli_blocks[0].position() + 1)
    det_ed.setTextCursor(cur)
    _press_ctrl_a(det_ed, qapp)
    assert "Get-Process" in det_ed.textCursor().selectedText()
    assert "Above text" not in det_ed.textCursor().selectedText()
    _press_ctrl_a(det_ed, qapp)
    assert "Above text" in det_ed.textCursor().selectedText()
    assert "Below text" in det_ed.textCursor().selectedText()


# ---------------------------------------------------------------------------
# 4. Layer Integrity AST Check
# ---------------------------------------------------------------------------


def test_layer_integrity_zero_sqlite_pyside_or_raw_sql():
    repo_root = Path(__file__).resolve().parents[1]
    smart_select_path = repo_root / "src" / "core" / "smart_select.py"
    editor_path = repo_root / "src" / "ui" / "components" / "editor.py"

    raw_sql_pattern = re.compile(
        r"\b(?:SELECT\s+.+\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|PRAGMA\s+\w+)\b",
        re.IGNORECASE,
    )

    for path in (smart_select_path, editor_path):
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlite3"), f"sqlite3 import in {path}"
                    if path == smart_select_path:
                        assert not alias.name.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith("sqlite3"), f"sqlite3 import in {path}"
                if path == smart_select_path:
                    assert not mod.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_pattern.search(node.value), f"Raw SQL in {path}: {node.value!r}"
