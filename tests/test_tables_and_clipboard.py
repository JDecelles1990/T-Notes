"""Tests for Rich Tables (⊞ picker, navigation, editing, smart Ctrl+A, two-way clipboard & parity)."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtGui import QImage, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.core.table_clipboard import (
    ParsedTable,
    build_empty_table,
    parse_and_sanitize_html_table,
    parse_plain_text_table,
    render_external_html_table,
    render_markdown_table,
    render_tnotes_table_html,
    render_tsv_table,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.html_export_service import HtmlExportService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.editor import TechPadEditor
from src.ui.components.table_grid_picker import TableGridPickerPopup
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
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


@pytest.fixture
def isolated_main_window(qapp, tmp_path):
    db_file = tmp_path / "tables_parity.db"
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


def _find_first_data_table(ed: TechPadEditor):
    blk = ed.document().begin()
    while blk.isValid():
        tbl = QTextCursor(blk).currentTable()
        if tbl is not None and TechPadEditor._is_data_table(tbl):
            return tbl
        blk = blk.next()
    return None


def _count_data_tables(ed: TechPadEditor) -> int:
    seen: set[int] = set()
    blk = ed.document().begin()
    while blk.isValid():
        tbl = QTextCursor(blk).currentTable()
        if tbl is not None and TechPadEditor._is_data_table(tbl):
            seen.add(tbl.firstPosition())
        blk = blk.next()
    return len(seen)


def _find_menu_action(menu, text_substring: str):
    for act in menu.actions():
        sub = act.menu()
        if text_substring in act.text():
            return act
        if sub is not None:
            found = _find_menu_action(sub, text_substring)
            if found is not None:
                return found
    return None


def _set_cell_text(ed: TechPadEditor, tbl, row: int, col: int, text: str) -> None:
    cell = tbl.cellAt(row, col)
    c = cell.firstCursorPosition()
    c.setPosition(cell.lastPosition(), QTextCursor.KeepAnchor)
    c.insertText(text)


def _get_cell_text(ed: TechPadEditor, tbl, row: int, col: int) -> str:
    cell = tbl.cellAt(row, col)
    c = QTextCursor(ed.document())
    c.setPosition(cell.firstPosition())
    c.setPosition(cell.lastPosition(), QTextCursor.KeepAnchor)
    return c.selectedText().replace("\u2029", "\n").replace("\xa0", " ").strip()


def _table_viewport_pos(ed: TechPadEditor, tbl, row: int = 0, col: int = 0) -> QPoint:
    c = tbl.cellAt(row, col).firstCursorPosition()
    return ed.cursorRect(c).center()


# ---------------------------------------------------------------------------
# 1. Pure-Python Unit Tests (src/core/table_clipboard.py)
# ---------------------------------------------------------------------------


def test_parse_excel_cf_html_table_strips_light_bg_black_text_and_mso_styles():
    excel_html = (
        "Version:0.9\n"
        "<html><head><style>.xl65 {mso-number-format:'@'; background:white; color:black;}</style></head>"
        "<body><!--StartFragment-->"
        '<table style="border-collapse:collapse; mso-yfti-tbllook:1184; background-color:#ffffff;">'
        "<colgroup><col width=120><col width=180></colgroup>"
        '<tr><th style="background:white; color:black; mso-pattern:auto;">User</th>'
        '<th style="background:#ffffff; color:#000000;">Portal Link</th></tr>'
        '<tr><td class="xl65" style="background-color:white; color:black;"><b>Alice</b></td>'
        '<td style="background:#fff; color:#000;"><a href="https://portal.azure.com" style="color:black;">Azure</a></td>'
        '<td style="color:red;">Extra</td></tr>'
        '<tr><td colspan="2">Span Note</td></tr>'
        "</table><!--EndFragment--></body></html>"
    )
    parsed = parse_and_sanitize_html_table(excel_html)
    assert isinstance(parsed, ParsedTable)
    assert parsed.has_header is True
    assert parsed.col_count == 3
    assert len(parsed.rows) == 3
    assert parsed.rows[0] == ["User", "Portal Link", ""]
    assert parsed.rows[1] == ["Alice", "Azure", "Extra"]
    assert parsed.rows[2] == ["Span Note", "", ""]

    assert "<b>Alice</b>" in parsed.html_rows[1][0]
    assert 'href="https://portal.azure.com"' in parsed.html_rows[1][1]
    assert "mso-" not in "".join(sum(parsed.html_rows, [])).lower()
    assert "background:white" not in "".join(sum(parsed.html_rows, [])).lower()
    assert "color:black" not in "".join(sum(parsed.html_rows, [])).lower()

    dark_html = render_tnotes_table_html(parsed)
    assert 'data-tnotes-table="1"' in dark_html
    assert "#111827" in dark_html
    assert "#1E293B" in dark_html
    assert "#38F9FF" in dark_html


def test_parse_word_msonormaltable_html_and_reject_single_cell_layout_table():
    word_html = (
        '<table class="MsoNormalTable" border="0" style="mso-cellspacing:0in;">'
        '<thead><tr><td><p style="mso-margin-top-alt:auto;"><span>Service</span></p></td>'
        "<td><p>Status</p></td></tr></thead>"
        '<tbody><tr><td><p>Exchange</p></td><td><p><b>OK</b></p></td></tr>'
        '<tr><td><p><a href="javascript:alert(1)">BadLink</a></p></td><td><p>Checked</p></td></tr></tbody>'
        "</table>"
    )
    parsed = parse_and_sanitize_html_table(word_html)
    assert parsed is not None
    assert parsed.has_header is True
    assert parsed.col_count == 2
    assert parsed.rows == [
        ["Service", "Status"],
        ["Exchange", "OK"],
        ["BadLink", "Checked"],
    ]
    assert "javascript:" not in parsed.html_rows[2][0].lower()

    # Empty layout wrapper (< 2 cells, no data-tnotes-table) is skipped
    assert parse_and_sanitize_html_table("<table><tr><td>Single wrapper cell</td></tr></table>") is None


def test_parse_tsv_and_markdown_pipe_tables_and_ignore_prose():
    tsv = "Ticket\tOwner\tStatus\nINC-101\tAlice\tOpen\nINC-102\tBob\tResolved"
    parsed_tsv = parse_plain_text_table(tsv)
    assert parsed_tsv is not None
    assert parsed_tsv.has_header is False
    assert parsed_tsv.col_count == 3
    assert parsed_tsv.rows == [
        ["Ticket", "Owner", "Status"],
        ["INC-101", "Alice", "Open"],
        ["INC-102", "Bob", "Resolved"],
    ]

    md = "| Key | Value |\n| :--- | ---: |\n| A \\| B | 42 |\n| C | 99 |"
    parsed_md = parse_plain_text_table(md)
    assert parsed_md is not None
    assert parsed_md.has_header is True
    assert parsed_md.col_count == 2
    assert parsed_md.rows == [
        ["Key", "Value"],
        ["A | B", "42"],
        ["C", "99"],
    ]

    # Single-line text, plain prose, and indented code must return None
    assert parse_plain_text_table("Just one line with\ta tab") is None
    assert parse_plain_text_table("Line one of notes.\nLine two of notes.") is None
    assert parse_plain_text_table("\tif True:\n\t\treturn 1") is None


def test_external_html_tsv_and_markdown_renderers():
    rows = [
        ["Host", "Notes"],
        ["srv-01", "Line 1\nLine 2 | check"],
    ]
    ext_html = render_external_html_table(
        rows,
        has_header=True,
        html_rows=[
            ['<span style="color:#38F9FF;">Host</span>', "Notes"],
            ['<span style="color:#F1F5F9;"><b>srv-01</b></span>', "Line 1<br>Line 2 | check"],
        ],
    )
    assert "#FFFFFF" in ext_html
    assert "#F1F5F9" in ext_html
    assert "#1E293B" in ext_html
    assert "#38F9FF" not in ext_html
    assert "<b>srv-01</b>" in ext_html

    tsv_out = render_tsv_table(rows)
    assert tsv_out == "Host\tNotes\nsrv-01\tLine 1 Line 2 | check"

    md_out = render_markdown_table(rows)
    assert md_out == "| Host | Notes |\n| --- | --- |\n| srv-01 | Line 1<br>Line 2 \\| check |"


# ---------------------------------------------------------------------------
# 2. Native Qt Editor Tests
# ---------------------------------------------------------------------------


def test_grid_picker_popup_and_ctrl_alt_shift_t_insertion_with_single_undo(editor, qapp):
    popup = TableGridPickerPopup(editor)
    chosen: list[tuple[int, int, bool]] = []
    popup.table_configured.connect(lambda r, c, h: chosen.append((r, c, h)))
    popup.grid_canvas.set_highlight(3, 4)
    assert popup.size_label.text() == "3 x 4 Table"
    assert popup.has_header is True
    popup.select_dimensions(3, 4)
    assert chosen == [(3, 4, True)]

    tbl = editor.insert_table(3, 4, has_header=True)
    qapp.processEvents()
    assert tbl is not None
    assert tbl.rows() == 3
    assert tbl.columns() == 4
    # Editable paragraph exists after the table
    after_pos = tbl.lastPosition() + 1
    probe = QTextCursor(editor.document())
    probe.setPosition(min(after_pos, editor.document().characterCount() - 1))
    assert probe.currentTable() is None
    # Caret placed inside cell (0, 0)
    assert editor.textCursor().currentTable() is not None
    assert editor.textCursor().currentTable().cellAt(editor.textCursor()).row() == 0
    assert editor.textCursor().currentTable().cellAt(editor.textCursor()).column() == 0

    # Single Ctrl+Z removes entire table cleanly
    editor.undo()
    qapp.processEvents()
    assert _count_data_tables(editor) == 0

    # Shortcut Ctrl+Alt+Shift+T inserts default 3x3 table with header row
    editor.setFocus()
    QTest.keyClick(
        editor,
        Qt.Key_T,
        Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier,
    )
    qapp.processEvents()
    tbl2 = _find_first_data_table(editor)
    assert tbl2 is not None
    assert tbl2.rows() == 3
    assert tbl2.columns() == 3
    assert TechPadEditor._is_header_row(tbl2) is True


def test_tab_shift_tab_auto_row_append_and_enter_in_table(editor, qapp):
    tbl = editor.insert_table(2, 2, has_header=True)
    assert tbl is not None
    editor.setFocus()
    qapp.processEvents()

    # Tab moves (0,0) -> (0,1) -> (1,0) -> (1,1)
    for expected_r, expected_c in ((0, 1), (1, 0), (1, 1)):
        QTest.keyClick(editor, Qt.Key_Tab)
        qapp.processEvents()
        cur_tbl = editor.textCursor().currentTable()
        cell = cur_tbl.cellAt(editor.textCursor())
        assert (cell.row(), cell.column()) == (expected_r, expected_c)

    # Tab in bottom-right cell appends a styled new row and focuses (2, 0)
    QTest.keyClick(editor, Qt.Key_Tab)
    qapp.processEvents()
    assert tbl.rows() == 3
    cell = tbl.cellAt(editor.textCursor())
    assert (cell.row(), cell.column()) == (2, 0)
    assert tbl.cellAt(2, 0).format().toTableCellFormat().bottomBorder() >= 1.0
    assert tbl.cellAt(2, 1).format().toTableCellFormat().bottomBorder() >= 1.0

    # Shift+Tab moves back to (1, 1)
    QTest.keyClick(editor, Qt.Key_Tab, Qt.ShiftModifier)
    qapp.processEvents()
    cell = tbl.cellAt(editor.textCursor())
    assert (cell.row(), cell.column()) == (1, 1)

    # Enter stays inside current cell cleanly
    QTest.keyClicks(editor, "LineA")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "LineB")
    qapp.processEvents()
    assert tbl.rows() == 3
    cell_after_enter = tbl.cellAt(editor.textCursor())
    assert (cell_after_enter.row(), cell_after_enter.column()) == (1, 1)
    assert "LineA" in _get_cell_text(editor, tbl, 1, 1)
    assert "LineB" in _get_cell_text(editor, tbl, 1, 1)

    # Shift+Tab stops cleanly at (0, 0)
    for _ in range(6):
        QTest.keyClick(editor, Qt.Key_Tab, Qt.ShiftModifier)
    qapp.processEvents()
    cell_top = tbl.cellAt(editor.textCursor())
    assert (cell_top.row(), cell_top.column()) == (0, 0)


def test_context_menu_table_submenu_mutations_and_copy(editor, qapp):
    tbl = editor.insert_table(2, 2, has_header=True)
    assert tbl is not None
    _set_cell_text(editor, tbl, 0, 0, "Name")
    _set_cell_text(editor, tbl, 0, 1, "Role")
    _set_cell_text(editor, tbl, 1, 0, "Alice")
    _set_cell_text(editor, tbl, 1, 1, "Admin")

    pos = _table_viewport_pos(editor, tbl, 1, 0)
    menu = editor.create_custom_context_menu(pos)
    try:
        assert _find_menu_action(menu, "⊞ Table") is not None
        _find_menu_action(menu, "Insert Row Below").trigger()
        qapp.processEvents()
        assert tbl.rows() == 3

        _find_menu_action(menu, "Insert Row Above").trigger()
        qapp.processEvents()
        assert tbl.rows() == 4

        _find_menu_action(menu, "Insert Column Right").trigger()
        qapp.processEvents()
        assert tbl.columns() == 3

        _find_menu_action(menu, "Insert Column Left").trigger()
        qapp.processEvents()
        assert tbl.columns() == 4

        _find_menu_action(menu, "Delete Column").trigger()
        qapp.processEvents()
        assert tbl.columns() == 3

        _find_menu_action(menu, "Delete Row").trigger()
        qapp.processEvents()
        assert tbl.rows() == 3

        # Copy Table (Excel / Word)
        _find_menu_action(menu, "Copy Table (Excel / Word)").trigger()
        qapp.processEvents()
        mime = QApplication.clipboard().mimeData()
        assert "#FFFFFF" in mime.html()
        assert "#1E293B" in mime.html()
        assert mime.text() == "Name\t\tRole\nAlice\t\tAdmin\n\t\t"

        # Copy Table as Markdown
        _find_menu_action(menu, "Copy Table as Markdown").trigger()
        qapp.processEvents()
        md_clip = QApplication.clipboard().text()
        assert md_clip.startswith("| Name |  | Role |")
        assert "| --- | --- | --- |" in md_clip

        # Delete Table cleanly
        _find_menu_action(menu, "Delete Table").trigger()
        qapp.processEvents()
        assert _count_data_tables(editor) == 0
    finally:
        menu.deleteLater()


def test_table_round_trip_reload_including_single_column_data_table(editor, qapp):
    tbl = editor.insert_table(2, 1, has_header=True)
    assert tbl is not None
    _set_cell_text(editor, tbl, 0, 0, "SingleCol")
    _set_cell_text(editor, tbl, 1, 0, "Item 1")
    saved_html = TechPadEditor.sanitize_layout_html(editor.toHtml())

    reloaded = TechPadEditor(2, ImageService(None))
    reloaded.resize(780, 520)
    reloaded.show()
    reloaded.setHtml(saved_html)
    qapp.processEvents()
    try:
        rt = _find_first_data_table(reloaded)
        assert rt is not None
        assert rt.rows() == 2
        assert rt.columns() == 1
        assert _get_cell_text(reloaded, rt, 0, 0) == "SingleCol"
        assert _get_cell_text(reloaded, rt, 1, 0) == "Item 1"

        # Tab navigation & context menu still work after reload
        reloaded.setTextCursor(rt.cellAt(0, 0).firstCursorPosition())
        reloaded.setFocus()
        QTest.keyClick(reloaded, Qt.Key_Tab)
        qapp.processEvents()
        assert rt.cellAt(reloaded.textCursor()).row() == 1
        menu = reloaded.create_custom_context_menu(_table_viewport_pos(reloaded, rt, 1, 0))
        try:
            assert _find_menu_action(menu, "⊞ Table") is not None
        finally:
            menu.deleteLater()
    finally:
        reloaded.close()
        reloaded.deleteLater()


def test_three_stage_ctrl_a_in_data_table_and_two_stage_in_cli_code_box(editor, qapp):
    editor.setPlainText("Intro note")
    cur = editor.textCursor()
    cur.movePosition(QTextCursor.End)
    cur.insertBlock()
    editor.setTextCursor(cur)

    tbl = editor.insert_table(2, 2, has_header=True)
    assert tbl is not None
    _set_cell_text(editor, tbl, 0, 0, "H1")
    _set_cell_text(editor, tbl, 0, 1, "H2")
    _set_cell_text(editor, tbl, 1, 0, "CellText")
    _set_cell_text(editor, tbl, 1, 1, "Other")

    # Place caret inside (1, 0)
    editor.setTextCursor(tbl.cellAt(1, 0).firstCursorPosition())
    editor.setFocus()
    qapp.processEvents()

    # 1st Ctrl+A -> active cell
    QTest.keyClick(editor, Qt.Key_A, Qt.ControlModifier)
    qapp.processEvents()
    assert editor.textCursor().selectedText() == "CellText"

    # 2nd Ctrl+A -> entire table
    QTest.keyClick(editor, Qt.Key_A, Qt.ControlModifier)
    qapp.processEvents()
    first_r, num_r, first_c, num_c = editor.textCursor().selectedTableCells()
    assert (first_r, num_r, first_c, num_c) == (0, 2, 0, 2)

    # 3rd Ctrl+A -> entire ticket
    QTest.keyClick(editor, Qt.Key_A, Qt.ControlModifier)
    qapp.processEvents()
    sel_all = editor.textCursor().selectedText()
    assert "Intro note" in sel_all
    assert "CellText" in sel_all

    # 2-stage Ctrl+A inside 1x1 rounded box / CLI box
    editor.clear()
    editor.setPlainText("Outside before")
    c = editor.textCursor()
    c.movePosition(QTextCursor.End)
    c.insertBlock()
    c.insertText("InnerBoxCode")
    c.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
    editor.setTextCursor(c)
    assert editor.wrap_selection_in_rounded_box() is True
    qapp.processEvents()

    QTest.keyClick(editor, Qt.Key_A, Qt.ControlModifier)
    qapp.processEvents()
    assert editor.textCursor().selectedText() == "InnerBoxCode"

    QTest.keyClick(editor, Qt.Key_A, Qt.ControlModifier)
    qapp.processEvents()
    assert "Outside before" in editor.textCursor().selectedText()
    assert "InnerBoxCode" in editor.textCursor().selectedText()


def test_paste_interop_excel_tsv_markdown_plain_bypass_and_outbound_copy(editor, qapp):
    # 1. Excel CF_HTML table paste
    excel_mime = QMimeData()
    excel_mime.setHtml(
        "<!--StartFragment-->"
        '<table><tr><th style="background:white;color:black;">ColA</th><th>ColB</th></tr>'
        '<tr><td style="background:#fff;color:#000;">Val1</td><td>Val2</td></tr></table>'
        "<!--EndFragment-->"
    )
    editor.insertFromMimeData(excel_mime)
    qapp.processEvents()
    tbl = _find_first_data_table(editor)
    assert tbl is not None
    assert (tbl.rows(), tbl.columns()) == (2, 2)
    assert _get_cell_text(editor, tbl, 0, 0) == "ColA"
    assert _get_cell_text(editor, tbl, 1, 1) == "Val2"
    assert not editor.currentCharFormat().isAnchor()

    # Outbound copy of whole selected table -> light-mode HTML + TSV
    sel = QTextCursor(editor.document())
    sel.setPosition(tbl.firstPosition())
    sel.setPosition(tbl.lastPosition(), QTextCursor.KeepAnchor)
    editor.setTextCursor(sel)
    out_mime = editor.createMimeDataFromSelection()
    assert "#FFFFFF" in out_mime.html()
    assert "#1E293B" in out_mime.html()
    assert out_mime.text() == "ColA\tColB\nVal1\tVal2"

    # Partial single-cell selection delegates to standard copy (no <table> wrapper)
    cell = tbl.cellAt(1, 0)
    partial = QTextCursor(editor.document())
    partial.setPosition(cell.firstPosition())
    partial.setPosition(cell.firstPosition() + 2, QTextCursor.KeepAnchor)
    editor.setTextCursor(partial)
    partial_mime = editor.createMimeDataFromSelection()
    assert partial_mime.text() == "Va"
    assert "<table" not in partial_mime.html().lower()

    # 2. TSV paste
    editor.clear()
    tsv_mime = QMimeData()
    tsv_mime.setText("User\tIP\nalice\t10.0.0.1\nbob\t10.0.0.2")
    editor.insertFromMimeData(tsv_mime)
    qapp.processEvents()
    t_tsv = _find_first_data_table(editor)
    assert t_tsv is not None and (t_tsv.rows(), t_tsv.columns()) == (3, 2)

    # 3. Markdown pipe table paste
    editor.clear()
    md_mime = QMimeData()
    md_mime.setText("| Step | Result |\n| --- | --- |\n| DNS | PASS |")
    editor.insertFromMimeData(md_mime)
    qapp.processEvents()
    t_md = _find_first_data_table(editor)
    assert t_md is not None and (t_md.rows(), t_md.columns()) == (2, 2)
    assert _get_cell_text(editor, t_md, 1, 1) == "PASS"

    # 4. Ctrl+Shift+V bypasses table conversion and pastes raw plain text
    editor.clear()
    QApplication.clipboard().setText("A\tB\n1\t2")
    editor.setFocus()
    QTest.keyClick(editor, Qt.Key_V, Qt.ControlModifier | Qt.ShiftModifier)
    qapp.processEvents()
    assert _count_data_tables(editor) == 0
    assert "A\tB" in editor.toPlainText()

    # 5. Image paste does not regress
    editor.clear()
    img = QImage(32, 32, QImage.Format_ARGB32)
    img.fill(0xFF00AAFF)
    img_mime = QMimeData()
    img_mime.setImageData(img)
    editor.insertFromMimeData(img_mime)
    qapp.processEvents()
    assert len(editor.in_memory_images) == 1


def test_html_export_service_remaps_dark_table_colors_for_light_mode():
    dark_table = render_tnotes_table_html(
        ParsedTable(
            rows=[["Header", "Value"], ["Row1", "Data"]],
            html_rows=[["Header", "Value"], ["Row1", "Data"]],
            has_header=True,
            col_count=2,
        )
    )
    light_html = HtmlExportService.sanitize_html_for_light_mode(dark_table)
    assert "#38f9ff" not in light_html.lower()
    assert "#111827" not in light_html.lower()
    assert "#1e293b" in light_html.lower()
    assert "#f1f5f9" in light_html.lower()


# ---------------------------------------------------------------------------
# 3. Detached Window 1:1 Parity Test
# ---------------------------------------------------------------------------


def test_detached_window_table_toolbar_shortcut_navigation_and_clipboard_parity(isolated_main_window, qapp):
    win = isolated_main_window
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    win.create_new_tab()
    qapp.processEvents()
    ids = [win.tab_widget.get_scratchpad_id_at(i) for i in range(win.tab_widget.count())]
    assert win.toolbar.btn_table.text() == "⊞"

    detached = win.detach_active_ticket(ids[1])
    assert isinstance(detached, DetachedTicketWindow)
    qapp.processEvents()
    main_ed = win.tab_widget.get_current_editor()
    assert main_ed is not None
    assert detached.toolbar.btn_table.text() == "⊞"
    assert detached.toolbar.btn_table.toolTip() == "Insert Table (Ctrl+Alt+Shift+T)"

    det_ed = detached.get_active_editor()
    assert det_ed is not None
    det_ed.setFocus()
    qapp.processEvents()

    # Ctrl+Alt+Shift+T inserts 3x3 table in DetachedTicketWindow only
    QTest.keyClick(
        det_ed,
        Qt.Key_T,
        Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier,
    )
    qapp.processEvents()
    det_tbl = _find_first_data_table(det_ed)
    assert det_tbl is not None
    assert (det_tbl.rows(), det_tbl.columns()) == (3, 3)
    assert _count_data_tables(main_ed) == 0

    # Tab through to bottom-right cell and auto-append row 4
    for _ in range(9):
        QTest.keyClick(det_ed, Qt.Key_Tab)
    qapp.processEvents()
    assert det_tbl.rows() == 4

    # Right-click ⊞ Table submenu present
    menu = det_ed.create_custom_context_menu(_table_viewport_pos(det_ed, det_tbl, 0, 0))
    try:
        assert _find_menu_action(menu, "⊞ Table") is not None
        assert _find_menu_action(menu, "Copy Table (Excel / Word)") is not None
    finally:
        menu.deleteLater()

    # Paste TSV & copy back as light-mode HTML + TSV inside DetachedTicketWindow
    det_ed.clear()
    m = QMimeData()
    m.setText("Col1\tCol2\nX\tY")
    det_ed.insertFromMimeData(m)
    qapp.processEvents()
    pasted_tbl = _find_first_data_table(det_ed)
    assert pasted_tbl is not None
    sel = QTextCursor(det_ed.document())
    sel.setPosition(pasted_tbl.firstPosition())
    sel.setPosition(pasted_tbl.lastPosition(), QTextCursor.KeepAnchor)
    det_ed.setTextCursor(sel)
    out = det_ed.createMimeDataFromSelection()
    assert "#FFFFFF" in out.html()
    assert out.text() == "Col1\tCol2\nX\tY"


# ---------------------------------------------------------------------------
# 4. Layer Integrity AST Check
# ---------------------------------------------------------------------------


def test_layer_integrity_zero_sqlite_or_raw_sql():
    repo_root = Path(__file__).resolve().parents[1]
    targets = [
        repo_root / "src" / "core" / "table_clipboard.py",
        repo_root / "src" / "ui" / "components" / "table_grid_picker.py",
        repo_root / "src" / "ui" / "components" / "editor.py",
        repo_root / "src" / "ui" / "main_window.py",
        repo_root / "src" / "ui" / "detached_window.py",
    ]
    raw_sql_pattern = re.compile(
        r"\b(?:SELECT\s+.+\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|PRAGMA\s+\w+)\b",
        re.IGNORECASE,
    )
    for path in targets:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlite3"), f"sqlite3 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("sqlite3"), f"sqlite3 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_pattern.search(node.value), f"Raw SQL in {path}: {node.value!r}"
