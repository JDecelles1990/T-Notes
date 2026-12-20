"""Tests for Backspace/Delete removal of Word-style horizontal dividers and <hr> rules."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextFormat
from PySide6.QtTest import QTest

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


DIVIDER_TRIGGERS = [
    ("---", ("border-bottom:1px", "#64748b", "border-bottom-style:solid")),
    ("===", ("border-bottom:3px", "#818cf8", "border-bottom-style:double")),
    ("***", ("border-bottom:2px", "#f472b6", "border-bottom-style:dotted")),
    ("___", ("border-bottom:3px", "#38bdf8", "border-bottom-style:solid")),
]


@pytest.fixture
def editor(qapp):
    ed = TechPadEditor(1, ImageService(None))
    ed.resize(700, 450)
    ed.show()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


@pytest.fixture
def isolated_main_window(qapp, tmp_path):
    db_file = tmp_path / "divider_parity_test.db"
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


def _assert_no_divider_artifacts(editor: TechPadEditor) -> None:
    """Asserts neither divider tables nor <hr> block properties exist anywhere in editor."""
    lower_html = editor.toHtml().lower()
    assert "<table" not in lower_html
    assert "border-bottom" not in lower_html
    blk = editor.document().begin()
    while blk.isValid():
        assert not TechPadEditor._is_divider_block(blk)
        assert not blk.blockFormat().hasProperty(
            QTextFormat.Property.BlockTrailingHorizontalRulerWidth
        )
        blk = blk.next()


def _find_first_divider_block(editor: TechPadEditor):
    blk = editor.document().begin()
    while blk.isValid():
        if TechPadEditor._is_divider_block(blk):
            return blk
        blk = blk.next()
    return None


def _count_divider_blocks(editor: TechPadEditor) -> int:
    count = 0
    blk = editor.document().begin()
    while blk.isValid():
        if TechPadEditor._is_divider_block(blk):
            count += 1
        blk = blk.next()
    return count


def _insert_header_divider_footer(editor: TechPadEditor, qapp, trigger: str) -> None:
    editor.setFocus()
    QTest.keyClicks(editor, "Header line")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, trigger)
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "Footer line")
    qapp.processEvents()


# ---------------------------------------------------------------------------
# 1. Backspace after divider (---, ===, ***, ___)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("trigger,expected_tokens", DIVIDER_TRIGGERS)
def test_backspace_at_start_of_line_after_divider_removes_divider_and_undoes_in_one_step(
    editor, qapp, trigger, expected_tokens
):
    _insert_header_divider_footer(editor, qapp, trigger)
    assert _count_divider_blocks(editor) == 1

    # Place caret at column 0 of "Footer line"
    footer_blk = editor.document().lastBlock()
    assert footer_blk.text() == "Footer line"
    cur = editor.textCursor()
    cur.setPosition(footer_blk.position())
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Header line\nFooter line"
    assert editor.textCursor().block().text() == "Footer line"
    assert editor.textCursor().atBlockStart()

    # Single Ctrl+Z restores the exact divider intact
    editor.undo()
    qapp.processEvents()
    restored_html = editor.toHtml().lower()
    for token in expected_tokens:
        assert token in restored_html
    assert _count_divider_blocks(editor) == 1
    assert "Header line" in editor.toPlainText()
    assert "Footer line" in editor.toPlainText()


# ---------------------------------------------------------------------------
# 2. Delete before divider (---, ===, ***, ___)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("trigger,expected_tokens", DIVIDER_TRIGGERS)
def test_delete_at_end_of_line_before_divider_removes_divider_and_undoes_in_one_step(
    editor, qapp, trigger, expected_tokens
):
    _insert_header_divider_footer(editor, qapp, trigger)
    assert _count_divider_blocks(editor) == 1

    # Place caret at end of "Header line"
    header_blk = editor.document().firstBlock()
    assert header_blk.text() == "Header line"
    cur = editor.textCursor()
    cur.setPosition(header_blk.position() + len(header_blk.text()))
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Delete)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Header line\nFooter line"
    assert editor.textCursor().block().text() == "Header line"
    assert editor.textCursor().atBlockEnd()

    # Single Ctrl+Z restores the exact divider intact
    editor.undo()
    qapp.processEvents()
    restored_html = editor.toHtml().lower()
    for token in expected_tokens:
        assert token in restored_html
    assert _count_divider_blocks(editor) == 1


# ---------------------------------------------------------------------------
# 3. Caret directly ON divider block
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("trigger,expected_tokens", DIVIDER_TRIGGERS[:3])
@pytest.mark.parametrize("key", [Qt.Key_Backspace, Qt.Key_Delete])
def test_backspace_and_delete_directly_on_divider_block(
    editor, qapp, trigger, expected_tokens, key
):
    _insert_header_divider_footer(editor, qapp, trigger)
    div_blk = _find_first_divider_block(editor)
    assert div_blk is not None

    cur = editor.textCursor()
    cur.setPosition(div_blk.position())
    editor.setTextCursor(cur)

    QTest.keyClick(editor, key)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Header line\nFooter line"

    editor.undo()
    qapp.processEvents()
    for token in expected_tokens:
        assert token in editor.toHtml().lower()
    assert _count_divider_blocks(editor) == 1


# ---------------------------------------------------------------------------
# 4. Edge cases: top, bottom, only block, consecutive, selection, <hr>, reload
# ---------------------------------------------------------------------------


def test_divider_at_top_of_document_backspace_and_delete(editor, qapp):
    editor.setFocus()
    QTest.keyClicks(editor, "---")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "First real paragraph")
    qapp.processEvents()

    # Backspace from start of "First real paragraph"
    last_blk = editor.document().lastBlock()
    cur = editor.textCursor()
    cur.setPosition(last_blk.position())
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "First real paragraph"
    assert editor.textCursor().position() == 0

    editor.undo()
    qapp.processEvents()
    assert _count_divider_blocks(editor) == 1

    # Delete directly while caret is on the top divider block
    div_blk = _find_first_divider_block(editor)
    assert div_blk is not None
    cur = editor.textCursor()
    cur.setPosition(div_blk.position())
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Delete)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "First real paragraph"
    assert editor.textCursor().position() == 0


def test_divider_at_bottom_of_document_delete_and_backspace(editor, qapp):
    editor.setFocus()
    QTest.keyClicks(editor, "Last real paragraph")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "===")
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()

    # Delete from end of "Last real paragraph"
    first_blk = editor.document().firstBlock()
    cur = editor.textCursor()
    cur.setPosition(first_blk.position() + len(first_blk.text()))
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Delete)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Last real paragraph"
    assert editor.textCursor().position() == len("Last real paragraph")

    editor.undo()
    qapp.processEvents()
    assert _count_divider_blocks(editor) == 1

    # Backspace directly on the bottom divider block
    div_blk = _find_first_divider_block(editor)
    assert div_blk is not None
    cur = editor.textCursor()
    cur.setPosition(div_blk.position())
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Last real paragraph"
    assert editor.textCursor().position() == len("Last real paragraph")


def test_divider_as_only_block_in_document(editor, qapp):
    editor.setFocus()
    QTest.keyClicks(editor, "***")
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()
    assert _count_divider_blocks(editor) == 1

    # Caret lands right below the divider; Backspace clears back to empty paragraph
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == ""
    assert editor.document().blockCount() == 1
    assert editor.textCursor().position() == 0

    editor.undo()
    qapp.processEvents()
    assert _count_divider_blocks(editor) == 1

    # Also test Delete directly when loaded via raw HTML with only a divider table
    editor.setHtml(TechPadEditor._build_auto_divider_html("="))
    div_blk = _find_first_divider_block(editor)
    assert div_blk is not None
    cur = editor.textCursor()
    cur.setPosition(div_blk.position())
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Delete)
    qapp.processEvents()
    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == ""


def test_consecutive_dividers_removed_one_per_keypress(editor, qapp):
    editor.setFocus()
    QTest.keyClicks(editor, "Top")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "---")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "===")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "Bottom")
    qapp.processEvents()
    assert _count_divider_blocks(editor) == 2

    # First Backspace from start of "Bottom" removes only the === divider
    cur = editor.textCursor()
    cur.setPosition(editor.document().lastBlock().position())
    editor.setTextCursor(cur)
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()

    assert _count_divider_blocks(editor) == 1
    assert "border-bottom-style:double" not in editor.toHtml().lower()
    assert "border-bottom-style:solid" in editor.toHtml().lower()
    assert "Top" in editor.toPlainText()
    assert "Bottom" in editor.toPlainText()

    # Second Backspace removes the --- divider
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()
    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Top\nBottom"

    # Also verify Delete from end of "Top" removes one per keypress on reloaded consecutive dividers
    editor.undo()
    editor.undo()
    qapp.processEvents()
    reloaded = TechPadEditor(2, ImageService(None))
    reloaded.resize(700, 450)
    reloaded.show()
    reloaded.setHtml(TechPadEditor.sanitize_layout_html(editor.toHtml()))
    qapp.processEvents()
    try:
        assert _count_divider_blocks(reloaded) == 2
        first_blk = reloaded.document().firstBlock()
        c = reloaded.textCursor()
        c.setPosition(first_blk.position() + len(first_blk.text()))
        reloaded.setTextCursor(c)

        QTest.keyClick(reloaded, Qt.Key_Delete)
        qapp.processEvents()
        assert _count_divider_blocks(reloaded) == 1

        QTest.keyClick(reloaded, Qt.Key_Delete)
        qapp.processEvents()
        _assert_no_divider_artifacts(reloaded)
        assert reloaded.toPlainText() == "Top\nBottom"
    finally:
        reloaded.close()
        reloaded.deleteLater()


@pytest.mark.parametrize("key", [Qt.Key_Backspace, Qt.Key_Delete])
def test_selection_spanning_divider_leaves_zero_ghost_formatting(editor, qapp, key):
    _insert_header_divider_footer(editor, qapp, "---")
    first_blk = editor.document().firstBlock()
    last_blk = editor.document().lastBlock()

    cur = editor.textCursor()
    cur.setPosition(first_blk.position() + 3)  # "Hea|der line"
    cur.setPosition(last_blk.position() + 3, QTextCursor.KeepAnchor)  # "Foo|ter line"
    editor.setTextCursor(cur)

    QTest.keyClick(editor, key)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Heater line"

    # Also test selection spanning an HTML <hr> block
    editor.setHtml("<p>Above</p><hr/><p>Below</p>")
    c = editor.textCursor()
    c.setPosition(3)
    c.setPosition(9, QTextCursor.KeepAnchor)
    editor.setTextCursor(c)

    QTest.keyClick(editor, key)
    qapp.processEvents()
    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Abolow"


def test_html_hr_divider_backspace_and_delete_clear_block_property(editor, qapp):
    editor.setHtml("<p>Above HR</p><hr/><p>Below HR</p>")
    assert _count_divider_blocks(editor) == 1

    # Backspace from start of "Below HR"
    last_blk = editor.document().lastBlock()
    cur = editor.textCursor()
    cur.setPosition(last_blk.position())
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Above HR\nBelow HR"
    assert editor.textCursor().block().text() == "Below HR"

    editor.undo()
    qapp.processEvents()
    assert _count_divider_blocks(editor) == 1

    # Delete from end of "Above HR"
    first_blk = editor.document().firstBlock()
    cur = editor.textCursor()
    cur.setPosition(first_blk.position() + len(first_blk.text()))
    editor.setTextCursor(cur)

    QTest.keyClick(editor, Qt.Key_Delete)
    qapp.processEvents()

    _assert_no_divider_artifacts(editor)
    assert editor.toPlainText() == "Above HR\nBelow HR"
    assert editor.textCursor().block().text() == "Above HR"


@pytest.mark.parametrize("trigger,expected_tokens", DIVIDER_TRIGGERS[:3])
def test_round_trip_reloaded_divider_erased_cleanly_by_backspace_and_delete(
    editor, qapp, tmp_path, trigger, expected_tokens
):
    _insert_header_divider_footer(editor, qapp, trigger)
    db_mgr = DatabaseManager(tmp_path / "roundtrip_divider.db")
    init_database(db_mgr)
    img_svc = ImageService(ImageRepository(db_mgr))
    scratch_svc = ScratchpadService(ScratchpadRepository(db_mgr), img_svc)
    ticket = scratch_svc.create_ticket(ticket_number="INC-500", title="Divider Roundtrip")
    scratch_svc.save_content(ticket["id"], editor.toHtml(), editor.in_memory_images)
    stored = scratch_svc.get_ticket(ticket["id"])
    assert stored is not None

    reloaded = TechPadEditor(ticket["id"], img_svc)
    reloaded.resize(700, 450)
    reloaded.show()
    reloaded.load_content(stored["content_html"])
    qapp.processEvents()
    try:
        for token in expected_tokens:
            assert token in reloaded.toHtml().lower()
        assert _count_divider_blocks(reloaded) == 1

        # 1. Backspace at col 0 of "Footer line"
        footer_blk = reloaded.document().lastBlock()
        cur = reloaded.textCursor()
        cur.setPosition(footer_blk.position())
        reloaded.setTextCursor(cur)

        QTest.keyClick(reloaded, Qt.Key_Backspace)
        qapp.processEvents()

        _assert_no_divider_artifacts(reloaded)
        assert reloaded.toPlainText() == "Header line\nFooter line"
        assert reloaded.textCursor().block().text() == "Footer line"

        reloaded.undo()
        qapp.processEvents()
        assert _count_divider_blocks(reloaded) == 1

        # 2. Delete at end of "Header line"
        header_blk = reloaded.document().firstBlock()
        cur = reloaded.textCursor()
        cur.setPosition(header_blk.position() + len(header_blk.text()))
        reloaded.setTextCursor(cur)

        QTest.keyClick(reloaded, Qt.Key_Delete)
        qapp.processEvents()

        _assert_no_divider_artifacts(reloaded)
        assert reloaded.toPlainText() == "Header line\nFooter line"
        assert reloaded.textCursor().block().text() == "Header line"
    finally:
        reloaded.close()
        reloaded.deleteLater()
        db_mgr.close()


# ---------------------------------------------------------------------------
# 5. No-regression checks: normal paragraphs, task://toggle, https:// links
# ---------------------------------------------------------------------------


def test_no_regression_paragraphs_checklists_and_links(editor, qapp):
    editor.setFocus()

    # Normal paragraph Backspace & Delete
    QTest.keyClicks(editor, "Alpha")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, "Beta")
    qapp.processEvents()
    cur = editor.textCursor()
    cur.setPosition(editor.document().lastBlock().position())
    editor.setTextCursor(cur)
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()
    assert editor.toPlainText() == "AlphaBeta"

    cur = editor.textCursor()
    cur.setPosition(5)
    editor.setTextCursor(cur)
    QTest.keyClick(editor, Qt.Key_Delete)
    qapp.processEvents()
    assert editor.toPlainText() == "Alphaeta"

    # Interactive task://toggle checklist creation, Enter continuation, and Backspace
    editor.clear()
    QTest.keyClicks(editor, "[] Verify DNS")
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()
    assert 'href="task://toggle"' in editor.toHtml()
    assert editor.toPlainText().count("[ ]") == 2

    # Backspace inside checklist text deletes one character without breaking checklist
    QTest.keyClicks(editor, "Check")
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()
    assert "Chec" in editor.toPlainText()
    assert 'href="task://toggle"' in editor.toHtml()

    # Auto-linked https:// URL + Backspace/Delete without link bleed
    editor.clear()
    QTest.keyClicks(editor, "Visit https://portal.azure.com ")
    QTest.keyClicks(editor, "now")
    qapp.processEvents()
    assert 'href="https://portal.azure.com"' in editor.toHtml()
    assert not editor.currentCharFormat().isAnchor()
    QTest.keyClick(editor, Qt.Key_Backspace)
    qapp.processEvents()
    assert editor.toPlainText() == "Visit https://portal.azure.com no"


# ---------------------------------------------------------------------------
# 6. Detached Window 1:1 Parity (Main + Detached, Single + Split View)
# ---------------------------------------------------------------------------


def _assert_editor_divider_parity(ed: TechPadEditor, qapp) -> None:
    for trigger, _tokens in DIVIDER_TRIGGERS[:3]:
        ed.clear()
        ed.setFocus()
        qapp.processEvents()
        _insert_header_divider_footer(ed, qapp, trigger)
        assert _count_divider_blocks(ed) == 1

        # Backspace after divider
        cur = ed.textCursor()
        cur.setPosition(ed.document().lastBlock().position())
        ed.setTextCursor(cur)
        QTest.keyClick(ed, Qt.Key_Backspace)
        qapp.processEvents()
        _assert_no_divider_artifacts(ed)
        assert ed.toPlainText() == "Header line\nFooter line"

        # Single-step undo restores divider
        ed.undo()
        qapp.processEvents()
        assert _count_divider_blocks(ed) == 1

        # Delete before divider
        first_blk = ed.document().firstBlock()
        cur = ed.textCursor()
        cur.setPosition(first_blk.position() + len(first_blk.text()))
        ed.setTextCursor(cur)
        QTest.keyClick(ed, Qt.Key_Delete)
        qapp.processEvents()
        _assert_no_divider_artifacts(ed)
        assert ed.toPlainText() == "Header line\nFooter line"

        ed.undo()
        qapp.processEvents()
        assert _count_divider_blocks(ed) == 1


def test_detached_window_and_main_split_view_divider_deletion_parity(isolated_main_window, qapp):
    win = isolated_main_window
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    # Create 4 active tickets for Main Left, Main Split, Detached Left, Detached Split
    win.create_new_tab()
    win.create_new_tab()
    win.create_new_tab()
    qapp.processEvents()
    t_ids = [win.tab_widget.get_scratchpad_id_at(i) for i in range(4)]

    win.open_split_view(target_scratchpad_id=t_ids[1])
    detached = win.detach_active_ticket(t_ids[2])
    assert isinstance(detached, DetachedTicketWindow)
    assert win.move_ticket_to_detached_split(t_ids[3]) is True
    qapp.processEvents()

    main_left_ed = win.tab_widget.get_current_editor()
    main_split_ed = win.secondary_tab_widget.get_current_editor()
    det_left_ed = detached.tab_widget.get_current_editor()
    det_split_ed = detached.secondary_tab_widget.get_current_editor()

    assert main_left_ed is not None
    assert main_split_ed is not None
    assert det_left_ed is not None
    assert det_split_ed is not None

    for ed in (main_left_ed, main_split_ed, det_left_ed, det_split_ed):
        _assert_editor_divider_parity(ed, qapp)


# ---------------------------------------------------------------------------
# 7. Layer Integrity AST Check (zero sqlite3 imports or raw SQL in editor.py)
# ---------------------------------------------------------------------------


def test_editor_layer_integrity_no_sqlite_or_raw_sql():
    editor_path = Path(__file__).resolve().parents[1] / "src" / "ui" / "components" / "editor.py"
    source = editor_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(editor_path))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("sqlite3")
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("sqlite3")

    raw_sql_pattern = re.compile(
        r"\b(?:SELECT\s+.+\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|PRAGMA\s+\w+)\b",
        re.IGNORECASE,
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not raw_sql_pattern.search(node.value), f"Unexpected SQL string in editor.py: {node.value!r}"
